using System;
using System.Collections.Generic;
using UnityEngine;
using TeamCherry.NestedFadeGroup;
using HarmonyLib;

namespace HornetCrest;

/// <summary>
/// Draws the three HUD layers on top of the game's own HUD.
///
/// Resource state stays separate; all decoration shares the native HUD's parent and appearance:
///
///   permanent base   one image per crest tier; it only changes when the crest is upgraded and
///                    damage never takes it back down
///   silk-mother      the real 96-frame recording, read at the frame the current combo tier ends on
///   hunter charge    eight blades, four inner and four outer, lit up to the current combo tier
///
/// The health row, the silk orb and the silk bar keep drawing themselves; the artwork carried here
/// has those regions cut out of it, so nothing is double-drawn and no real resource is faked.
///
/// Placement is derived from the live silk orb rather than hard-coded: the asset's orb centre is
/// mapped onto the orb's world position and the asset's orb radius sets the scale, so the rig
/// follows the HUD wherever the game puts it. The result still depends on the orb's measured size,
/// which is why the scale and offset stay adjustable at runtime.
/// </summary>
internal sealed class HunterHudRig : MonoBehaviour
{
    /// <summary>Extra multiplier on the scale derived from the live orb.</summary>
    internal static float ScaleMultiplier = 1f;

    /// <summary>World-space nudge applied after alignment, for calibrating by eye.</summary>
    internal static Vector2 WorldOffset = Vector2.zero;

    /// <summary>Hide the game's own crest ring while one of the three tiers is worn.</summary>
    internal static bool HideVanillaRing = true;

    /// <summary>
    /// Pins the silk orb's radius in world units instead of measuring it. Zero means measure.
    ///
    /// The orb has no renderer of its own, so its size is inferred from whatever the HUD draws
    /// around it, and that inference is the one part of the placement the prefab cannot settle.
    /// This is the override for when the measurement comes out wrong.
    /// </summary>
    internal static float OrbRadiusOverride;

    /// <summary>Master switch, so the rig can be compared against the vanilla HUD.</summary>
    internal static bool Enabled = true;
    internal static float RecordingDelta = -1f;

    private const string RootName = "HornetCrestHud";

    private GameObject? _root;
    private SpriteRenderer? _baseRenderer;
    private SpriteRenderer? _growthRenderer;
    private HudShatterEffects? _shatter;
    private readonly HudEvolutionTrack _evolution = new();
    private PlayerData? _player;
    private float _animationClock;
    private float _nativeAlpha;
    private bool _followOrbEntrance = true;
    private bool _diagnosticEvolution;

    private void Awake()
    {
        ComboStages.Damaged += OnDamage;
        ComboStages.Cleared += OnComboClear;
        HudAnimationEvents.Upgraded += OnUpgrade;
    }

    private void OnComboClear()
    {
        _shatter?.Clear();
        _growthTarget = -1;
    }

    private void OnDamage(int lost)
    {
        if (_root != null && _root.activeInHierarchy && _nativeAlpha > .001f)
            _shatter?.Emit(lost);
    }

    private void OnUpgrade(PlayerData player, int tier)
    {
        // An upgrade of an unequipped crest must not replay later when merely equipping it.
        if (!Enabled || (int)CrestTiers.Current != tier) return;
        if (_player != player) { _player = player; _evolution.Snap(tier - 1); }
        _evolution.Upgrade(tier);
        Plugin.Log($"hud evolution: upgrade event {tier}, target={_evolution.Target}");
    }

    internal void PreviewEvolution(int from, int target)
    {
        _diagnosticEvolution = true;
        _evolution.Snap(from);
        _evolution.Upgrade(target);
    }

    internal void EndPreview()
    {
        _diagnosticEvolution = false;
        _evolution.Snap((int)CrestTiers.Current);
    }
    private readonly SpriteRenderer?[] _bladeRenderers = new SpriteRenderer?[8];

    private int _lastStage = -1;
    private CrestTier _lastTier = CrestTier.None;

    private List<Renderer>? _hiddenRing;
    private bool _ringHidden;
    private readonly Dictionary<Renderer, bool> _ringStates = new();
    private string _lastPlacement = string.Empty;
    private Renderer? _orbRenderer;
    private BindOrbHudFrame? _nativeFrame;
    private tk2dBaseSprite? _frameSprite;
    private tk2dSpriteAnimator? _frameAnimator;
    private NestedFadeGroupBase? _frameFade;
    private NativeHudRail? _rail;
    private NativeHudRail? _emptyRing;
    private readonly List<NestedFadeGroupSpriteRenderer> _fadeLayers = new();
    private static readonly System.Reflection.FieldInfo FrameActive = AccessTools.Field(typeof(BindOrbHudFrame), "isActive");
    private tk2dBaseSprite? _orbSprite;
    private tk2dSpriteAnimator? _orbAnimator;
    private Vector3[]? _orbReferencePoints;
    private float _growthFrame;
    private float _growthFrom;
    private float _growthStarted;
    private float _growthDuration;
    private int _growthTarget = -1;

    private float _retryAt;
    private void LateUpdate()
    {
        if (Time.unscaledTime < _retryAt) return;
        try
        {
            Tick();
        }
        catch (Exception e)
        {
            _retryAt = Time.unscaledTime + 5f;
            Plugin.LogError($"hud rig: {e}");
        }
    }

    private void Tick()
    {
        var tier = CrestTiers.Current;
        if (_player != PlayerData.instance)
        {
            _player = PlayerData.instance;
            _evolution.Snap((int)tier);
            OnComboClear();
        }
        if (!Enabled || tier == CrestTier.None)
        {
            _evolution.Snap((int)tier);
        }
        var worn = Enabled && tier != CrestTier.None;

        if (!worn)
        {
            SetVisible(false);
            RestoreRing();
            if (_rail != null) _rail.gameObject.SetActive(false);
            if (_emptyRing != null) _emptyRing.gameObject.SetActive(false);
            _lastStage = -1;
            _lastTier = CrestTier.None;
            _growthTarget = -1;
            _shatter?.Clear();
            return;
        }

        if (!HudArt.EnsureBuilt() || !HudAnimationAssets.EnsureBuilt() || !EnsureRig())
        {
            return;
        }

        // The native frame owns appearance and disappearance; resources can exist before it appears.
        if (_nativeFrame == null || !_nativeFrame.isActiveAndEnabled || !HudCanvas.IsVisible ||
            !(bool)FrameActive.GetValue(_nativeFrame))
        {
            SetVisible(false);
            _followOrbEntrance = true;
            if (_rail != null) _rail.gameObject.SetActive(false);
            if (_emptyRing != null) _emptyRing.gameObject.SetActive(false);
            return;
        }
        SetVisible(true);
        Place();

        var delta = GameManager.instance != null && GameManager.instance.isPaused ? 0f : Time.deltaTime;
        if (RecordingDelta >= 0f) delta = RecordingDelta;
        // HUD appearance owns the clock as well as opacity: hidden frames consume no animation.
        var ready = NativeAlpha() > .001f;
        if (!ready) delta = 0f;
        _animationClock += delta;
        var stage = Mathf.Clamp(ComboStages.Stage, 0, 8);
        _lastStage = stage;

        if (tier != _lastTier)
        {
            _growthTarget = -1;
            _shatter?.Clear();
            _lastTier = tier;
            if (!_diagnosticEvolution && !_evolution.Playing) _evolution.Snap((int)tier);
            Plugin.Log($"hud: base for {tier}");
        }

        _evolution.Tick(delta);
        if (_baseRenderer != null)
        {
            if (_evolution.Playing)
                _baseRenderer.sprite = HudAnimationAssets.Evolutions[_evolution.Target - 2][_evolution.Frame];
            else ApplyBase(_diagnosticEvolution ? (CrestTier)_evolution.Tier : tier);
            _baseRenderer.enabled = true;
        }
        ApplyGrowth(stage);
        ApplyBlades(stage);
        ManageRing();
        SyncFade();
        _shatter?.Tick(delta, _nativeAlpha);
        if (_rail != null)
        {
            _rail.gameObject.SetActive(HideVanillaRing);
            _rail.Refresh(OrbBounds().center, OrbBounds().extents.y, HideVanillaRing);
        }
        if (_emptyRing != null)
        {
            _emptyRing.gameObject.SetActive(HideVanillaRing);
            _emptyRing.Refresh(OrbBounds().center, OrbBounds().extents.y, HideVanillaRing, _nativeAlpha);
        }
    }

    private float NativeAlpha()
    {
        var alpha = _frameFade != null ? _frameFade.AlphaTotal : _frameSprite?.color.a ?? 0f;
        // The orb's fill goes transparent when silk is below the bind cost. Its alpha is NOT
        // the frame alpha. Only borrow its entrance animation during the HUD's initial reveal.
        if (PlayerData.instance == null || PlayerData.instance.silk < 9) _followOrbEntrance = false;
        var appear = 1f;
        var clip = _frameAnimator == null ? null : _frameAnimator.CurrentClip;
        if (clip != null && clip.frames.Length > 1)
        {
            var name = clip.name.ToLowerInvariant();
            var progress = Mathf.Clamp01((float)_frameAnimator!.CurrentFrame / (clip.frames.Length - 1));
            if (name.Contains("disappear")) appear = 1f - progress;
            else if (name.Contains("appear")) appear = progress;
        }
        var orbClip = _orbAnimator == null ? null : _orbAnimator.CurrentClip;
        if (_followOrbEntrance && orbClip != null && orbClip.frames.Length > 1)
        {
            var name = orbClip.name.ToLowerInvariant();
            var progress = Mathf.Clamp01((float)_orbAnimator!.CurrentFrame / (orbClip.frames.Length - 1));
            if (name.Contains("up") || name.Contains("appear"))
            {
                appear = Mathf.Min(appear, progress);
                if (progress >= 1f) _followOrbEntrance = false;
            }
            else _followOrbEntrance = false;
        }
        return Mathf.Clamp01(alpha * appear);
    }

    private void SyncFade()
    {
        _nativeAlpha = NativeAlpha();
        foreach (var fade in _fadeLayers)
        {
            if (fade == null) continue;
            var renderer = fade.GetComponent<SpriteRenderer>();
            var enabled = renderer.enabled;
            fade.AlphaSelf = enabled ? _nativeAlpha : 0f;
            fade.SetParent(null!);
            fade.UpdateAndRefresh(true);
            renderer.enabled = enabled && _nativeAlpha > 0.001f;
        }
    }

    private void SetVisible(bool visible)
    {
        if (_root != null && _root.activeSelf != visible)
        {
            _root.SetActive(visible);
        }
    }

    // --------------------------------------------------------------- placement

    /// <summary>
    /// Aligns the composition with the live silk orb and applies the adjustable nudge.
    ///
    /// The asset's y axis runs downwards and a Unity texture rect runs upwards, so every position
    /// taken from the assets has its y negated here. Doing that in one place is what keeps the three
    /// layers registered to each other.
    /// </summary>
    private void Place()
    {
        var anchor = FindOrb(out var orbRadius);
        if (anchor == null)
        {
            return;
        }

        var scale = orbRadius / HudArt.OrbRadiusPx * ScaleMultiplier;
        if (scale <= 0.0001f)
        {
            return;
        }

        // tk2d meshes have an offset origin. Bind Orb's transform is not the visible orb centre.
        var orb = OrbBounds().center;
        var origin = new Vector3(
            orb.x - (HudArt.OrbCentre.x * scale) + WorldOffset.x,
            orb.y + (HudArt.OrbCentre.y * scale) + WorldOffset.y,
            orb.z);

        _root!.transform.position = origin;

        // The world rotation is pinned, not the local one. The rig hangs off the HUD's spool node,
        // and whatever rotation that chain carries would otherwise be applied on top of the
        // composition: the orb would still land in the right place while every part of the artwork
        // around it swung off to one side, which is exactly how a correct anchor reads as crooked.
        _root.transform.rotation = Quaternion.identity;

        // SpriteRenderer uses the transform hierarchy directly; Canvas.scaleFactor is not another multiplier.
        var parentScale = _root.transform.parent == null ? Vector3.one : _root.transform.parent.lossyScale;
        if (Mathf.Abs(parentScale.x) < 0.0001f || Mathf.Abs(parentScale.y) < 0.0001f)
        {
            SetVisible(false);
            return;
        }
        var local = scale / parentScale.x;
        _root.transform.localScale = new Vector3(local, scale / parentScale.y, 1f);

        var placement = $"orb=({orb.x:0.###},{orb.y:0.###}) r={orbRadius:0.###} scale={scale:0.#####} " +
                        $"parentScale={parentScale} local={local:0.#####} " +
                        $"origin=({origin.x:0.###},{origin.y:0.###})";
        if (Plugin.DiagnosticsEnabled && placement != _lastPlacement)
        {
            _lastPlacement = placement;
            Plugin.Log("hud placement: " + placement);
        }
    }

    /// <summary>
    /// The live silk orb, with the radius the composition should match.
    ///
    /// The orb itself carries no renderer, so its size is inferred in order of how much the
    /// candidates can be trusted: the configured override first, then any live renderer whose
    /// sprite is named for the orb, then the centre of the game's own Evolve frame, which is drawn
    /// around the orb and therefore shares its centre and roughly its size. Taking whichever child
    /// happens to be widest was the earlier attempt and it settled on a combo bar, which put the
    /// whole composition at the wrong scale.
    /// </summary>
    private Transform? FindOrb(out float radius)
    {
        radius = 0f;

        if (_orbRenderer == null)
        {
            var root = FindLiveNamed("Bind Orb");
            _orbRenderer = root == null ? null : root.Find("Orb")?.GetComponent<Renderer>();
            _orbSprite = _orbRenderer == null ? null : _orbRenderer.GetComponent<tk2dBaseSprite>();
            _orbReferencePoints = null;
            var animator = _orbRenderer == null ? null : _orbRenderer.GetComponent<tk2dSpriteAnimator>();
            _orbAnimator = animator;
            var clip = animator == null ? null : animator.DefaultClip;
            if (clip != null && clip.frames.Length > 0)
            {
                var frame = clip.frames[clip.frames.Length - 1];
                _orbReferencePoints = frame.spriteCollection.spriteDefinitions[frame.spriteId].positions;
                Plugin.Log($"hud orb: clip={clip.name} frames={clip.frames.Length} spriteScale={_orbSprite?.scale} " +
                           $"definition={frame.spriteCollection.spriteDefinitions[frame.spriteId].name}");
            }
        }
        if (_orbRenderer == null)
        {
            return null;
        }
        var bounds = OrbBounds();
        radius = OrbRadiusOverride > 0.0001f
            ? OrbRadiusOverride : Mathf.Min(bounds.extents.x, bounds.extents.y);
        return radius > 0.0001f ? _orbRenderer.transform.parent : null;
    }

    private Bounds OrbBounds()
    {
        // A stable idle mesh avoids resizing all decorations during refill/squash animations.
        if (_orbSprite != null && _orbReferencePoints != null && _orbReferencePoints.Length > 0)
        {
            var t = _orbSprite.transform;
            var bounds = new Bounds(t.TransformPoint(Vector3.Scale(_orbReferencePoints[0], _orbSprite.scale)), Vector3.zero);
            foreach (var p in _orbReferencePoints) bounds.Encapsulate(t.TransformPoint(Vector3.Scale(p, _orbSprite.scale)));
            return bounds;
        }
        return _orbRenderer!.bounds;
    }

    internal void FollowEntranceForVerification() => _followOrbEntrance = true;

    internal static string Capture(string? outputPath = null, int width = 0, int height = 0)
    {
        var camera = Array.Find(Camera.allCameras, c => c.name == "HudCamera");
        if (camera == null) return "hud capture: no camera";
        var target = RenderTexture.GetTemporary(Screen.width, Screen.height, 24);
        var oldTarget = camera.targetTexture;
        var oldActive = RenderTexture.active;
        var oldFlags = camera.clearFlags;
        var oldBackground = camera.backgroundColor;
        Texture2D? image = null;
        try
        {
            camera.targetTexture = target;
            camera.clearFlags = CameraClearFlags.SolidColor;
            camera.backgroundColor = Color.black;
            camera.Render();
            RenderTexture.active = target;
            width = width <= 0 ? Screen.width : Mathf.Min(width, Screen.width);
            height = height <= 0 ? Screen.height : Mathf.Min(height, Screen.height);
            image = new Texture2D(width, height, TextureFormat.RGBA32, false);
            image.ReadPixels(new Rect(0, Screen.height - height, width, height), 0, 0);
            image.Apply();
            var path = outputPath ?? System.IO.Path.Combine(Plugin.ShotDir, "codex-hud-capture.png");
            System.IO.Directory.CreateDirectory(System.IO.Path.GetDirectoryName(System.IO.Path.GetFullPath(path))!);
            System.IO.File.WriteAllBytes(path, image.EncodeToPNG());
            return "hud capture: " + path;
        }
        finally
        {
            camera.targetTexture = oldTarget;
            camera.clearFlags = oldFlags;
            camera.backgroundColor = oldBackground;
            RenderTexture.active = oldActive;
            RenderTexture.ReleaseTemporary(target);
            if (image != null) Destroy(image);
        }
    }

    /// <summary>
    /// The live object with this name. The prefab asset comes back from the same search, shares the
    /// name and even reports the same local transform, so the copy whose parent chain is running is
    /// the only usable one.
    /// </summary>
    private static Transform? FindLiveNamed(string name)
    {
        foreach (var go in Resources.FindObjectsOfTypeAll<GameObject>())
        {
            if (go == null || go.name != name || !go.scene.IsValid())
            {
                continue;
            }

            if (go.activeInHierarchy)
            {
                return go.transform;
            }
        }

        return null;
    }

    /// <summary>
    /// Reports every candidate anchor with its world position and size.
    ///
    /// The placement is derived from the live silk orb, and which child of "Bind Orb" that is cannot
    /// be settled by reading the prefab, so it is measured in the running game.
    /// </summary>
    internal static string Probe()
    {
        var lines = new System.Collections.Generic.List<string>
        {
            $"hud probe: screen={Screen.width}x{Screen.height} " +
            $"art={HudArt.Describe()}",
        };

        var cameras = Camera.allCameras;
        foreach (var camera in cameras)
        {
            lines.Add($"camera {PathOf(camera.transform)} ortho={camera.orthographic} " +
                      $"size={camera.orthographicSize:0.###} mask={camera.cullingMask} " +
                      $"pixels={camera.pixelRect} target={(camera.targetTexture == null ? "screen" : camera.targetTexture.name)}");
        }

        var seen = new HashSet<int>();
        foreach (var name in new[] { "Bind Orb", "Spool" })
        {
            var node = FindLiveNamed(name);
            if (node == null)
            {
                lines.Add($"{name}: no live instance");
                continue;
            }

            lines.Add($"{name}: world={Vec(node.position)} activeInHierarchy={node.gameObject.activeInHierarchy} " +
                      $"children={node.childCount}");

            foreach (var camera in cameras)
            {
                if ((camera.cullingMask & (1 << node.gameObject.layer)) != 0)
                {
                    lines.Add($"    anchor camera={camera.name} screen={ScreenPoint(camera, node.position)}");
                }
            }

            foreach (var renderer in node.GetComponentsInChildren<Renderer>(true))
            {
                if (renderer == null || !seen.Add(renderer.GetInstanceID()))
                {
                    continue;
                }

                var spriteRenderer = renderer as SpriteRenderer;
                var b = renderer.bounds;
                lines.Add($"    {PathOf(renderer.transform)} active={renderer.gameObject.activeInHierarchy} " +
                          $"enabled={renderer.enabled} type={renderer.GetType().Name} objectLayer={renderer.gameObject.layer} " +
                          $"sprite={(spriteRenderer?.sprite == null ? "<null>" : spriteRenderer.sprite.name)} " +
                          $"world={Vec(b.center)} size=({b.size.x:0.###},{b.size.y:0.###}) " +
                          $"sorting={renderer.sortingLayerName}:{renderer.sortingOrder}");
                if (!renderer.enabled || !renderer.gameObject.activeInHierarchy)
                {
                    continue;
                }

                foreach (var camera in cameras)
                {
                    if ((camera.cullingMask & (1 << renderer.gameObject.layer)) != 0)
                    {
                        lines.Add($"        camera={camera.name} centre={ScreenPoint(camera, b.center)} " +
                                  $"min={ScreenPoint(camera, b.min)} max={ScreenPoint(camera, b.max)}");
                    }
                }
            }
        }

        return string.Join("\n", lines);
    }

    private static string ScreenPoint(Camera camera, Vector3 world)
    {
        var point = camera.WorldToScreenPoint(world);
        // Screenshots use a top-left origin; keep depth to expose points behind the camera.
        point.y = Screen.height - point.y;
        return Vec(point);
    }

    private static string Vec(Vector3 v) => $"({v.x:0.###},{v.y:0.###},{v.z:0.###})";

    private static string PathOf(Transform t)
    {
        var parts = new System.Collections.Generic.List<string>();
        while (t != null)
        {
            parts.Add(t.name);
            t = t.parent;
        }

        parts.Reverse();
        return string.Join("/", parts);
    }

    // ------------------------------------------------------------------ layers

    private void ApplyBase(CrestTier tier)
    {
        var index = (int)tier - 1;
        if (_baseRenderer == null || index < 0 || index >= HudArt.Bases.Length)
        {
            return;
        }

        _baseRenderer.sprite = HudArt.Bases[index];

        // Layers are created switched off, so a layer that is given its sprite has to be switched
        // on in the same place. Setting only the sprite left the whole base invisible while every
        // report still said the object was active.
        _baseRenderer.enabled = true;
    }

    private void ApplyGrowth(int stage)
    {
        if (_growthRenderer == null || HudArt.GrowthFrames.Length == 0)
        {
            return;
        }

        var target = ComboStages.GrowthFrameIndex;
        if (_growthTarget < 0 || target < _growthTarget)
        {
            // Loading/equipping initializes immediately; damage removes only the lost tier.
            _growthFrame = target;
            _growthFrom = target;
            _growthTarget = target;
            _growthDuration = 0f;
        }
        else if (target != _growthTarget)
        {
            _growthFrom = _growthFrame;
            _growthStarted = _animationClock;
            _growthDuration = Mathf.Clamp(HudAnimationAssets.Data.frameTimes[target] -
                HudAnimationAssets.Data.frameTimes[Mathf.Clamp(Mathf.RoundToInt(_growthFrom), 0, 95)], .22f, 1.2f);
            _growthTarget = target;
        }
        var times = HudAnimationAssets.Data.frameTimes;
        var from = Mathf.Clamp(Mathf.RoundToInt(_growthFrom), 0, 95);
        var time = Mathf.Lerp(times[from], times[_growthTarget], GrowthProgress);
        var sampled = from;
        while (sampled < _growthTarget && times[sampled + 1] <= time) sampled++;
        _growthFrame = sampled;
        var frame = Mathf.Clamp(Mathf.RoundToInt(_growthFrame), 0, HudArt.GrowthFrames.Length - 1);
        _growthRenderer.sprite = HudArt.GrowthFrames[frame];
        _growthRenderer.enabled = true;
    }

    private float GrowthProgress => _growthDuration <= 0f ? 1f :
        Mathf.Clamp01((_animationClock - _growthStarted) / _growthDuration);

    private void ApplyBlades(int stage)
    {
        var cap = CrestTiers.ComboTierCap;
        for (var i = 0; i < _bladeRenderers.Length; i++)
        {
            var renderer = _bladeRenderers[i];
            if (renderer == null || i >= HudArt.Blades.Length)
            {
                continue;
            }


            // Outer blades only exist at the final tier, so a lower tier never lights them even if
            // its stage counter somehow reached that far.
            var exists = i < cap;
            var lit = exists && i < stage;
            var charging = exists && i == stage && ComboStages.HitsInTier > 0;

            renderer.enabled = lit || charging;
            renderer.color = Color.white;

            // The atlas keeps each blade root fixed; source frame boundaries drive every blade,
            // including multiple tiers gained before an earlier growth has finished.
            var bladeProgress = Mathf.InverseLerp(ComboStages.EndFrameIndices[i], ComboStages.EndFrameIndices[i + 1], _growthFrame);
            var portion = lit ? 1f - Mathf.Pow(1f - bladeProgress, 3f)
                : ComboStages.TierFill;
            renderer.sprite = HudArt.BladeAt(i, Mathf.Max(0.1f, portion));
            renderer.color = charging ? new Color(0.8f, 0.85f, 0.9f, 0.7f) : Color.white;
            renderer.transform.localScale = Vector3.one;
        }
    }

    // ------------------------------------------------------------------- setup

    private bool EnsureRig()
    {
        if (_root != null)
        {
            return true;
        }

        var anchor = FindOrb(out _);
        if (anchor == null)
        {
            return false;
        }

        var parent = anchor;
        _root = new GameObject(RootName);
        _hiddenRing = null;
        _ringStates.Clear();
        _ringHidden = false;
        _lastTier = CrestTier.None;
        _lastStage = -1;
        _growthTarget = -1;
        _fadeLayers.Clear();
        _root.transform.SetParent(parent, false);
        _root.transform.localRotation = Quaternion.identity;

        // Copied from the game's own crest ring so the layers land in the same sorting band, and the
        // object layer is copied with it: the HUD camera renders a culling mask of its own, and a
        // GameObject created with new GameObject() sits on the Default layer, which that camera does
        // not draw. A layer that is never drawn looks exactly like artwork that never appears, at
        // any scale.
        var layerName = "Default";
        var order = 0;
        var objectLayer = anchor.gameObject.layer;
        var frame = UnityEngine.Object.FindObjectOfType<BindOrbHudFrame>();
        _nativeFrame = frame;
        _frameSprite = frame == null ? null : frame.GetComponent<tk2dBaseSprite>();
        _frameAnimator = frame == null ? null : frame.GetComponent<tk2dSpriteAnimator>();
        _frameFade = frame == null ? null : frame.GetComponent<NestedFadeGroupBase>();
        if (_rail != null) Destroy(_rail.gameObject);
        if (_emptyRing != null) Destroy(_emptyRing.gameObject);
        if (frame != null)
        {
            var railObject = new GameObject("HornetCrestNativeRail");
            railObject.layer = frame.gameObject.layer;
            railObject.transform.SetParent(frame.transform, false);
            _rail = railObject.AddComponent<NativeHudRail>();
            _rail.Initialize(frame);
            var ringObject = new GameObject("HornetCrestNativeEmptyRing");
            ringObject.layer = frame.gameObject.layer;
            ringObject.transform.SetParent(frame.transform, false);
            _emptyRing = ringObject.AddComponent<NativeHudRail>();
            _emptyRing.Initialize(frame, true);
        }
        if (frame != null)
        {
            var frameRenderer = frame.GetComponent<Renderer>();
            if (frameRenderer != null)
            {
                layerName = frameRenderer.sortingLayerName;
                order = frameRenderer.sortingOrder - 4;
                objectLayer = frame.gameObject.layer;
            }
        }

        _root.layer = objectLayer;
        Plugin.Log($"hud: rig layer={LayerMask.LayerToName(objectLayer)}({objectLayer}) " +
                   $"sorting={layerName}:{order}");

        // The layers are drawn in the band the game's own crest frame used, which is what puts the
        // real HUD on top of them: the approved composition paints the functional layer last, over
        // the base, and in game that functional layer is the health row, the orb and the silk bar.
        // Drawing above it instead left the base sitting on top of the HUD as loose pieces.
        _baseRenderer = AddLayer("Base", layerName, order);
        _growthRenderer = AddLayer("Growth", layerName, order + 1);
        _shatter = new HudShatterEffects(_root.transform, layerName, order + 2);

        for (var i = 0; i < _bladeRenderers.Length; i++)
        {
            _bladeRenderers[i] = AddLayer($"Blade{i}", layerName, order + 3);
            if (_bladeRenderers[i] != null)
            {
                // The blade sprite is pivoted at the orb centre and baked pointing along +X, so
                // sitting it on the orb and turning it to the blade's own angle is the whole
                // placement. The composition's y runs downwards, so the angle negates here.
                var blade = _bladeRenderers[i]!;
                blade.transform.localPosition = Vector3.zero;
                blade.transform.localRotation = Quaternion.identity;
            }
        }

        Plugin.Log($"hud: rig built under '{parent.name}' sorting={layerName}:{order}");
        return true;
    }

    private SpriteRenderer? AddLayer(string name, string layerName, int order)
    {
        var go = new GameObject(name);
        go.layer = _root!.layer;
        go.transform.SetParent(_root.transform, false);
        var renderer = go.AddComponent<SpriteRenderer>();
        renderer.sortingLayerName = layerName;
        renderer.sortingOrder = order;
        renderer.enabled = false;
        var fade = go.AddComponent<NestedFadeGroupSpriteRenderer>();
        // AlphaTotal of the native frame already includes its ancestors.
        fade.SetParent(null!);
        _fadeLayers.Add(fade);
        return renderer;
    }

    /// <summary>
    /// Takes the game's own crest ring out of the picture while one of the three tiers is worn.
    ///
    /// The base layer is the replacement for that ring, so leaving both up would draw two rings. The
    /// renderer is switched off rather than the object deactivated, which keeps whatever state the
    /// game keeps on the object itself untouched, and it is switched back on the moment none of the
    /// three tiers is worn.
    /// </summary>
    private void ManageRing()
    {
        if (!HideVanillaRing)
        {
            RestoreRing();
            return;
        }

        // The switch-off is re-asserted every frame rather than done once. The game's own HUD
        // routine drives these renderers itself and switches them back on, so a single pass left the
        // vanilla crest base back on screen on the next frame.
        if (_hiddenRing == null || _hiddenRing.Count == 0)
        {
            var collected = new List<Renderer>();
            CollectVanillaBase(collected);
            if (collected.Count == 0)
            {
                return;
            }

            _hiddenRing = collected;
            Plugin.Log($"hud: taking over {collected.Count} vanilla crest base renderer(s): " +
                       string.Join(", ", collected.ConvertAll(r => r.name)));
        }

        foreach (var renderer in _hiddenRing)
        {
            if (renderer != null && !_ringStates.ContainsKey(renderer))
                _ringStates[renderer] = renderer.enabled;
            if (renderer != null && renderer.enabled)
            {
                renderer.enabled = false;
            }
        }

        _ringHidden = true;
    }

    /// <summary>
    /// Collects the renderers that draw the game's own crest base for the worn tier.
    ///
    /// The search is by name inside the live bind orb rather than by component type, because the
    /// per-tier base art is on plain child objects with no script of their own.
    /// </summary>
    private static void CollectVanillaBase(List<Renderer> into)
    {
        var frame = UnityEngine.Object.FindObjectOfType<BindOrbHudFrame>();
        if (frame != null)
        {
            var frameRenderer = frame.GetComponent<Renderer>();
            if (frameRenderer != null)
            {
                into.Add(frameRenderer);
            }
        }

        var orb = FindLiveNamed("Bind Orb");
        if (orb == null)
        {
            return;
        }

        foreach (var renderer in orb.GetComponentsInChildren<SpriteRenderer>(true))
        {
            if (renderer == null || renderer.sprite == null)
            {
                // Renderers with no sprite draw nothing, so there is nothing to switch off.
                continue;
            }

            var name = renderer.name;
            var isCrestBase = name.StartsWith("Hunter v2 Bar", StringComparison.Ordinal)
                              || name.StartsWith("Hunter v3 Bar", StringComparison.Ordinal)
                              || name.StartsWith("Hunter Bar", StringComparison.Ordinal);

            if (isCrestBase && !into.Contains(renderer))
            {
                into.Add(renderer);
            }
        }
    }

    private void RestoreRing()
    {
        if (!_ringHidden)
        {
            return;
        }

        if (_hiddenRing != null)
        {
            foreach (var renderer in _hiddenRing)
            {
                if (renderer != null)
                {
                    if (_ringStates.TryGetValue(renderer, out var enabled)) renderer.enabled = enabled;
                }
            }
        }

        _hiddenRing = null;
        _ringStates.Clear();
        _ringHidden = false;
    }

    private void OnDestroy()
    {
        ComboStages.Damaged -= OnDamage;
        ComboStages.Cleared -= OnComboClear;
        HudAnimationEvents.Upgraded -= OnUpgrade;
        RestoreRing();
        if (_root != null) Destroy(_root);
        if (_rail != null) Destroy(_rail.gameObject);
        if (_emptyRing != null) Destroy(_emptyRing.gameObject);
    }

    /// <summary>One-line state report for the log.</summary>
    internal string Describe()
    {
        var rig = _root == null ? "<not built>" : $"built under '{( _root.transform.parent == null ? "?" : _root.transform.parent.name)}'";

        // The renderer's own enabled flag is reported, not the object's active state: the two
        // disagree while a layer is switched off, and reporting the wrong one is what hid this.
        string Layer(SpriteRenderer? r) => r == null
            ? "<none>"
            : $"{r.name}:{(r.enabled ? "on" : "off")}:{r.sprite?.name ?? "<null>"}";

        return $"hud rig: enabled={Enabled} visible={_root != null && _root.activeInHierarchy} " +
               $"nativeActive={(_nativeFrame != null && (bool)FrameActive.GetValue(_nativeFrame))} " +
               $"nativeAlpha={_frameFade?.AlphaTotal} artAlpha={_baseRenderer?.color.a} " +
               $"nativeClip={_frameAnimator?.CurrentClip?.name} {rig} placement=[{_lastPlacement}] " +
               $"orbClip={_orbAnimator?.CurrentClip?.name} orbFrame={_orbAnimator?.CurrentFrame} " +
               $"tier={_lastTier} stage={_lastStage} frame={_growthFrame:0.0} ringHidden={_ringHidden} " +
               $"layers=[{Layer(_baseRenderer)} {Layer(_growthRenderer)} shatter={_shatter?.ActiveCount} evolution={_evolution.Tier}->{_evolution.Target}:{_evolution.Frame}] " +
               $"blades={string.Join(",", Array.ConvertAll(_bladeRenderers, r => r != null && r.enabled ? "1" : "0"))} " +
               $"scaleMult={ScaleMultiplier:0.###} offset=({WorldOffset.x:0.###},{WorldOffset.y:0.###}) " +
               $"{HudArt.Describe()}";
    }
}
