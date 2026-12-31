using System.Collections.Generic;
using UnityEngine;

namespace HornetCrest;

/// <summary>Preserves native animated rail or central empty orb frame with its real texture.</summary>
internal sealed class NativeHudRail : MonoBehaviour
{
    private MeshFilter? _source;
    private Renderer? _sourceRenderer;
    private MeshRenderer? _renderer;
    private Mesh? _mesh;
    private readonly List<Vector3> _vertices = new();
    private readonly List<Vector2> _uv = new();
    private readonly List<Color> _colors = new();
    private readonly List<int> _triangles = new();
    private readonly List<Vertex> _clipped = new();
    private readonly List<Vertex> _scratch = new();
    private readonly List<Vector3> _sourceVertices = new();
    private readonly List<Vector2> _sourceUv = new();
    private readonly List<Color> _sourceColors = new();
    private readonly List<int> _sourceIndices = new();
    private bool _ring;
    private tk2dSprite? _emptySprite;
    private tk2dBaseSprite? _frameSprite;
    private readonly MaterialPropertyBlock _properties = new();

    private struct Vertex
    {
        internal Vector3 Position;
        internal Vector2 Uv;
        internal Color Color;
        internal static Vertex Lerp(Vertex a, Vertex b, float t) => new()
        {
            Position = Vector3.Lerp(a.Position, b.Position, t),
            Uv = Vector2.Lerp(a.Uv, b.Uv, t),
            Color = Color.Lerp(a.Color, b.Color, t),
        };
    }

    internal void Initialize(BindOrbHudFrame source, bool ring = false)
    {
        _ring = ring;
        _source = source.GetComponent<MeshFilter>();
        _sourceRenderer = source.GetComponent<Renderer>();
        if (ring)
        {
            // Use the plain Hunter spool selected by the user, independent of crest tier.
            var idle = source.GetComponent<tk2dSpriteAnimator>().GetClipByName(source.defaultFrameAnims.Idle);
            var frame = idle.frames[idle.frames.Length - 1];
            var original = new GameObject("Native Hunter Empty Spool");
            original.layer = gameObject.layer;
            original.transform.SetParent(transform, false);
            _emptySprite = original.AddComponent<tk2dSprite>();
            _emptySprite.SetSprite(frame.spriteCollection, frame.spriteId);
            _frameSprite = source.GetComponent<tk2dBaseSprite>();
            _source = original.GetComponent<MeshFilter>();
            original.GetComponent<Renderer>().enabled = false;
        }
        _renderer = gameObject.AddComponent<MeshRenderer>();
        _mesh = new Mesh { name = ring ? "HornetCrest_native_empty_ring" : "HornetCrest_native_rail" };
        _mesh.MarkDynamic();
        gameObject.AddComponent<MeshFilter>().sharedMesh = _mesh;
    }

    internal void Refresh(Vector3 orbCentre, float radius, bool visible, float alpha = 1f)
    {
        if (_renderer == null || _sourceRenderer == null || _source == null || _mesh == null) return;
        _renderer.enabled = visible && _source.gameObject.activeInHierarchy;
        if (_emptySprite != null && _frameSprite != null)
        {
            _emptySprite.scale = _frameSprite.scale;
            var tint = _frameSprite.color; tint.a = alpha;
            _emptySprite.color = tint;
        }
        var sourceMesh = _source.sharedMesh;
        if (!_renderer.enabled || sourceMesh == null) return;

        // Clip the actual animated mesh, retaining UVs/materials and the native rail animation.
        var cut = _source.transform.InverseTransformPoint(orbCentre + Vector3.right * radius * 0.9f).x;
        sourceMesh.GetVertices(_sourceVertices); sourceMesh.GetUVs(0, _sourceUv);
        sourceMesh.GetColors(_sourceColors); sourceMesh.GetTriangles(_sourceIndices, 0);
        var vertices = _sourceVertices; var uv = _sourceUv;
        var colors = _sourceColors; var indices = _sourceIndices;
        _vertices.Clear(); _uv.Clear(); _colors.Clear(); _triangles.Clear();
        for (var i = 0; i + 2 < indices.Count; i += 3)
        {
            _clipped.Clear();
            Vertex Get(int index) => new() { Position = vertices[index], Uv = uv[index],
                Color = colors.Count == vertices.Count ? colors[index] : Color.white };
            for (var k = 0; k < 3; k++) _clipped.Add(Get(indices[i + k]));
            if (_ring)
            {
                // Keep the plain empty spool above the custom armour, just below native fill.
                for (var side = 0; side < 32 && _clipped.Count > 0; side++)
                {
                    var angle = side * Mathf.PI * 2f / 32;
                    var normal = new Vector3(Mathf.Cos(angle), Mathf.Sin(angle), 0);
                    var localNormal = _source.transform.localToWorldMatrix.transpose.MultiplyVector(-normal);
                    Clip(localNormal, radius * 1.22f - Vector3.Dot(_source.transform.position - orbCentre, normal));
                }
            }
            else Clip(Vector3.right, -cut);
            var start = _vertices.Count;
            foreach (var v in _clipped) { _vertices.Add(v.Position); _uv.Add(v.Uv); _colors.Add(v.Color); }
            for (var k = 1; k + 1 < _clipped.Count; k++)
            { _triangles.Add(start); _triangles.Add(start + k); _triangles.Add(start + k + 1); }
        }
        _mesh.Clear();
        _mesh.SetVertices(_vertices); _mesh.SetUVs(0, _uv); _mesh.SetColors(_colors);
        _mesh.SetTriangles(_triangles, 0); _mesh.RecalculateBounds();
        _renderer.sharedMaterial = _emptySprite != null ? _emptySprite.GetComponent<Renderer>().sharedMaterial : _sourceRenderer.sharedMaterial;
        _renderer.sortingLayerID = _sourceRenderer.sortingLayerID;
        _renderer.sortingOrder = _sourceRenderer.sortingOrder;
        _sourceRenderer.GetPropertyBlock(_properties);
        _renderer.SetPropertyBlock(_properties);
    }

    private void Clip(Vector3 normal, float offset)
    {
        if (_clipped.Count == 0) return;
        _scratch.Clear();
        var previous = _clipped[_clipped.Count - 1];
        var last = Vector3.Dot(previous.Position, normal) + offset;
        foreach (var current in _clipped)
        {
            var next = Vector3.Dot(current.Position, normal) + offset;
            if ((next >= 0f) != (last >= 0f))
                _scratch.Add(Vertex.Lerp(previous, current, last / (last - next)));
            if (next >= 0f) _scratch.Add(current);
            previous = current; last = next;
        }
        _clipped.Clear(); _clipped.AddRange(_scratch);
    }

    private void OnDestroy() { if (_mesh != null) Destroy(_mesh); }
}
