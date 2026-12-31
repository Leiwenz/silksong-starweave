using UnityEngine;

namespace HornetCrest;

/// <summary>A pair of fine tapered filaments and a small spool whose arc tracks remaining silk.</summary>
internal sealed class StarWake
{
    private readonly GameObject _root;
    private readonly Material _mat;
    private readonly LineRenderer[] _threads = new LineRenderer[3];
    private const int Points=23;
    private readonly Vector3[] _positions=new Vector3[Points];
    private readonly float _z;
    private readonly float _start;
    internal StarWake(HeroController hero)
    {
        _z=hero.transform.position.z-.04f;
        _start=Time.time;
        _root=new GameObject("HornetCrest Star Step"){layer=hero.gameObject.layer};
        var body=hero.GetComponent<Renderer>();
        var guide=_root.AddComponent<SpriteRenderer>();
        guide.enabled=false;
        _mat=new Material(guide.sharedMaterial){name="Star Step Thread", hideFlags=HideFlags.DontSave};
        for (int i=0;i<_threads.Length;i++)
        {
            var child=new GameObject(i==2?"Spool":"Thread"){layer=hero.gameObject.layer};
            child.transform.SetParent(_root.transform,false);
            var line=child.AddComponent<LineRenderer>();
            line.sharedMaterial=_mat;
            line.positionCount=Points;
            line.numCapVertices=2;
            line.numCornerVertices=1;
            line.useWorldSpace=true;
            line.sortingLayerID=body!=null?body.sortingLayerID:0;
            line.sortingOrder=body!=null?body.sortingOrder+1:1;
            line.widthCurve = i==2 ? AnimationCurve.Linear(0,.038f,1,.067f) :
                new AnimationCurve(new Keyframe(0,.016f),new Keyframe(.22f,.075f),new Keyframe(.60f,.035f),new Keyframe(1,0));
            _threads[i]=line;
        }
    }

    internal void Draw(Vector3 pos,Vector2 aim,float ratio,float fade)
    {
        if (_root==null) return;
        if (!_root.activeSelf) _root.SetActive(true);
        pos.z=_z;
        var forward=(Vector3)aim;
        var side=new Vector3(-aim.y,aim.x,0);
        float tone = VfxSettings.Mode switch { VisualMode.Low=>.46f, VisualMode.Soft=>.78f, _=>.95f };
        float alpha=tone*Mathf.Clamp01(fade);
        float phase=(Time.time-_start)*13f;
        Color head=Color.Lerp(new Color(1,.46f,.29f),new Color(.5f,.97f,1),Mathf.Clamp01(ratio*3.8f));
        head.a=alpha;
        for (int n=0;n<2;n++)
        {
            float flip=n==0?1f:-1f;
            var line=_threads[n];
            line.startColor=head;
            line.endColor=new Color(.32f,.42f,.93f,0);
            for (int k=0;k<Points;k++)
            {
                float t=(float)k/(Points-1);
                float curl=Mathf.Sin(t*Mathf.PI)*(.65f + .17f*Mathf.Sin(phase+t*6f));
                float wave=.35f * t * Mathf.Sin(phase*.6f-5f*t);
                _positions[k]=pos+forward*(.5f-t*3.7f)+side*(wave+flip*(.1f+curl)*Mathf.Cos(t*3.7f));
            }
            line.SetPositions(_positions);
        }
        var arc=_threads[2];
        arc.startColor=head;
        arc.endColor=new Color(1f,.94f,.83f,alpha);
        for (int k=0;k<Points;k++)
        {
            float a=(-.8f+1.6f*ratio*k/(Points-1))*Mathf.PI;
            _positions[k]=pos+new Vector3(.53f*Mathf.Sin(a),1.34f+.18f*Mathf.Cos(a));
        }
        arc.SetPositions(_positions);
    }
    internal void Hide(){if(_root!=null && _root.activeSelf)_root.SetActive(false);}
    internal void Release()
    {
        if(_root!=null) Object.Destroy(_root);
        if(_mat!=null) Object.Destroy(_mat);
    }
}
