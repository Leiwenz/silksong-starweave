using UnityEngine;

namespace HornetCrest;

// Only the optical layers listed below are reshaped. No particle, animation,
// damage sprite, parent node or collider is rescaled.
internal sealed class LocalGlow
{
    private readonly SpriteRenderer _sprite;
    private readonly float _diameter, _delay;
    private readonly bool _screen;
    private Material? _native, _copy;
    private Vector3 _nativeScale, _appliedScale;
    private bool _scaled;
    private readonly bool _bloom;
    private Sprite? _originalSprite;
    private Vector3 _originalPosition, _placedPosition;
    private bool _placed;
    internal bool IsRadial => _bloom && _sprite.sprite == GlowDisc.Sprite;
    private float _started;
    internal static int Localized, ScreenLayers;
    private static Shader? _screenShader;
    internal static void LearnScreen(SpriteRenderer r)
    {
        if (_screenShader!=null || r.sharedMaterial==null) return;
        var shader=r.sharedMaterial.shader;
        if (shader!=null && shader.name=="Sprites/Screen" && shader.isSupported) _screenShader=shader;
    }
    private static Shader? ScreenShader()
    {
        if (_screenShader!=null) return _screenShader;
        foreach(var shader in Resources.FindObjectsOfTypeAll<Shader>())
            if (shader.name=="Sprites/Screen" && shader.isSupported) return _screenShader=shader;
        return null;
    }
    internal float Diameter => _diameter;
    internal bool Active => _copy != null;
    internal static LocalGlow? For(SpriteRenderer r, string root)
    {
        if (r.transform.childCount != 0 || r.GetComponent<Collider2D>() != null || r.GetComponent<Collider>() != null) return null;
        return r.name switch {
            "Shaman Rune Camera Bloom" => new LocalGlow(r, 9f, root=="Inherited Silk Storm" ? .06f : .09f, true),
            "white_glow" => new LocalGlow(r, 7f, .045f, true),
            "glow" when root.StartsWith("crest_reaper") => new LocalGlow(r, 11f, .03f, true),
            "Rage Burst Effect (1)" => new LocalGlow(r, 14f, 0f, true),
            "Rage Burst Effect" => new LocalGlow(r, 11f, 0f, true),
            _ => null
        };
    }
    private LocalGlow(SpriteRenderer sprite,float diameter,float delay,bool screen)
    { _sprite=sprite; _diameter=diameter; _delay=delay; _screen=screen; _bloom=sprite.name=="Shaman Rune Camera Bloom"; }

    internal void Apply()
    {
        if (_sprite == null || _sprite.sprite == null) return;
        if (_copy != null && _sprite.sharedMaterial != _copy) Restore();
        if (_copy == null)
        {
            _native = _sprite.sharedMaterial;
            if (_native == null || !_native.HasProperty("_Color")) return;
            _copy = new Material(_native);
            // Screen blending compresses overlapping highlights without a blanket RGB multiplier.
            if (_screen)
            {
                var screen = ScreenShader();
                if (screen != null && screen.isSupported) { _copy.shader=screen; ScreenLayers++; }
            }
            if (_bloom)
            {
                // Full-screen overlays have opaque rectangular edges. A feathered disc
                // preserves the animated tint while following the rune rather than the camera.
                if (_copy.shader==_native.shader && GlowDisc.DefaultShader!=null) _copy.shader=GlowDisc.DefaultShader;
                _copy.renderQueue=-1;
            }
            _sprite.sharedMaterial = _copy;
            _started = Time.time;
            Localized++;
        }
        if (_native == null) return;
        float t = Mathf.Clamp01((Time.time - _started - _delay)/.052f);
        Color tint = _native.GetColor("_Color");
        tint.a *= Mathf.SmoothStep(0,1,t);
        _copy.SetColor("_Color",tint);
        // Recompute from the animation's scale, never from last frame's reduced value.
        var tr = _sprite.transform;
        if (_bloom)
        {
            if (_sprite.sprite!=GlowDisc.Sprite) _originalSprite=_sprite.sprite;
            _sprite.sprite=GlowDisc.Sprite;
            if (!_placed || tr.localPosition!=_placedPosition) _originalPosition=tr.localPosition;
            _placedPosition=new Vector3(0f,0f,_originalPosition.z);
            tr.localPosition=_placedPosition;
            _placed=true;
        }
        if (!_scaled || tr.localScale != _appliedScale) _nativeScale=tr.localScale;
        var size = _sprite.sprite.bounds.size;
        var parent = tr.parent;
        var x = tr.localRotation * Vector3.right * (size.x*_nativeScale.x);
        var y = tr.localRotation * Vector3.up * (size.y*_nativeScale.y);
        var extent = Mathf.Max((parent==null?x:parent.TransformVector(x)).magnitude,
                               (parent==null?y:parent.TransformVector(y)).magnitude);
        var factor = Mathf.Min(1f,_diameter/Mathf.Max(.001f,extent));
        _appliedScale = new Vector3(_nativeScale.x*factor,_nativeScale.y*factor,_nativeScale.z);
        tr.localScale = _appliedScale;
        _scaled = true;
    }
    internal void Restore()
    {
        if (_sprite != null)
        {
            if (_placed)
            {
                if (_sprite.sprite==GlowDisc.Sprite) _sprite.sprite=_originalSprite;
                if (_sprite.transform.localPosition==_placedPosition) _sprite.transform.localPosition=_originalPosition;
                _placed=false; _originalSprite=null;
            }
            if (_scaled && _sprite.transform.localScale==_appliedScale) _sprite.transform.localScale=_nativeScale;
            if (_copy!=null && _sprite.sharedMaterial==_copy) _sprite.sharedMaterial=_native;
        }
        if (_copy!=null) Object.Destroy(_copy);
        _copy=null; _native=null; _scaled=false;
    }
}

// A single smooth, localized pulse replaces the global bind exposure jump
// and white flash events. Repeated triggers share the same light.
internal sealed class CrestPulse : MonoBehaviour
{
    private static CrestPulse? _current;
    private SpriteRenderer _ring = null!;

    private Transform _anchor = null!;
    private float _start;
    internal static int Played;
    internal static void Play(HeroController? hero)
    {
        if (hero == null || VfxSettings.Mode != VisualMode.Soft) return;
        if (_current == null)
        {
            var go=new GameObject("HornetCrest Local Flash");
            go.layer=hero.gameObject.layer;
            _current=go.AddComponent<CrestPulse>();
            _current.Build(hero);
        }
        if (!_current.enabled || _current._anchor!=hero.transform)
        {
            _current._anchor=hero.transform;
            _current._start=Time.time;
            _current.enabled=true;
            Played++;
        }
    }
    private void Build(HeroController hero)
    {
        _ring=gameObject.AddComponent<SpriteRenderer>();
        _ring.sprite=GlowDisc.Sprite;
        var body=hero.GetComponent<Renderer>();
        if(body!=null){ _ring.sortingLayerID=body.sortingLayerID; _ring.sortingOrder=body.sortingOrder-1; }
        _ring.enabled=false;
        enabled=false;
    }
    private void LateUpdate()
    {
        var age=Time.time-_start;
        if (_anchor==null || !CrestTiers.IsWorn || VfxSettings.Mode!=VisualMode.Soft || age>=.215f)
        { _ring.enabled=false; enabled=false; return; }
        transform.position=_anchor.position+new Vector3(0,.35f,.015f);
        transform.localScale=Vector3.one*Mathf.SmoothStep(.62f,1.12f,age/.215f);
        var a=Mathf.SmoothStep(0,1,age/.055f)*(1-Mathf.SmoothStep(0,1,(age-.055f)/.16f));
        _ring.color=new Color(.87f,.96f,1f,.38f*a);
        _ring.enabled=true;
    }
    private void OnDestroy()
    {
        if (ReferenceEquals(_current,this)) _current=null;
    }
}

internal static class GlowDisc
{
    private static Sprite? _sprite;
    internal static Shader DefaultShader => Shader.Find("Sprites/Default");
    internal static Sprite Sprite
    {
        get
        {
            if (_sprite!=null) return _sprite;
            var map=new Texture2D(128,128,TextureFormat.RGBA32,false)
            {wrapMode=TextureWrapMode.Clamp,filterMode=FilterMode.Bilinear,hideFlags=HideFlags.HideAndDontSave};
            var pixels=new Color32[128*128];
            for(int y=0;y<128;y++) for(int x=0;x<128;x++)
            {
                var radius=new Vector2(x-63.5f,y-63.5f).magnitude/63.5f;
                var a=Mathf.Clamp01(1f-radius*radius);
                pixels[y*128+x]=new Color32(255,255,255,(byte)(255*a*a*a));
            }
            map.SetPixels32(pixels); map.Apply(false,true);
            _sprite=UnityEngine.Sprite.Create(map,new Rect(0,0,128,128),new Vector2(.5f,.5f),16f,0,SpriteMeshType.FullRect);
            _sprite.hideFlags=HideFlags.HideAndDontSave;
            _sprite.name="HornetCrest radial light";
            return _sprite;
        }
    }
}
