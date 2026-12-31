using System;
using System.IO;
using System.Reflection;
using UnityEngine;

namespace HornetCrest;

internal static class HudAnimationAssets
{
    #pragma warning disable CS0649 // Populated by JSON deserialization from embedded manifest.
    [Serializable] internal sealed class Point { public float x; public float y; }
    [Serializable] internal sealed class Piece { public int x; public int y; public int width; public int height; }
    [Serializable] internal sealed class LossGroup { public Piece[] pieces = Array.Empty<Piece>(); public Point[] anchors = Array.Empty<Point>(); }
    [Serializable] internal sealed class Manifest
    {
        public int[] endFrames = Array.Empty<int>();
        public float[] frameTimes = Array.Empty<float>();
        public LossGroup[] lossGroups = Array.Empty<LossGroup>();
        public int evolutionFps;
        public int evolutionFrames;
    }

    #pragma warning restore CS0649

    internal static Manifest Data { get; private set; } = new();
    internal static Sprite[][] Evolutions { get; private set; } = Array.Empty<Sprite[]>();
    internal static Sprite[][] LossPieces { get; private set; } = Array.Empty<Sprite[]>();
    internal static Sprite[] Particles { get; private set; } = Array.Empty<Sprite>();
    internal static Sprite[] LostBlades { get; private set; } = Array.Empty<Sprite>();
    internal static Sprite Mask { get; private set; } = null!;
    internal static Sprite Crack { get; private set; } = null!;
    private static bool _built;

    internal static bool EnsureBuilt()
    {
        if (_built) return true;
        using var stream = Assembly.GetExecutingAssembly().GetManifestResourceStream("HornetCrest.hud_animation.json");
        if (stream == null) throw new InvalidDataException("Missing HUD animation manifest");
        using var reader = new StreamReader(stream);
        Data = Newtonsoft.Json.JsonConvert.DeserializeObject<Manifest>(reader.ReadToEnd()) ?? throw new InvalidDataException("Empty animation manifest");
        if (Data.endFrames.Length != 9 || Data.frameTimes.Length != 96 || Data.lossGroups.Length != 8 ||
            Data.evolutionFrames != 72 || Data.evolutionFps != 24)
            throw new InvalidDataException("Unexpected HUD animation mapping");
        for (var i = 0; i < 9; i++)
            if (Data.endFrames[i] != ComboStages.EndFrameIndices[i])
                throw new InvalidDataException("HUD/combo stage mapping mismatch");

        Evolutions = new Sprite[2][];
        for (var transition = 0; transition < 2; transition++)
        {
            var texture = Load($"hud_evolution_{transition + 1}.png", 1792, 2016);
            Evolutions[transition] = new Sprite[72];
            for (var frame = 0; frame < 72; frame++)
                Evolutions[transition][frame] = Slice(texture,
                    new Rect(frame % 8 * 224, (8 - frame / 8) * 224, 224, 224),
                    new Vector2(0, 1), $"evolution_{transition + 1}_{frame:00}");
        }

        LossPieces = new Sprite[8][];
        for (var tier = 0; tier < 8; tier++)
        {
            var tile = HudArt.LossTiers[tier];
            var pieces = Data.lossGroups[tier].pieces;
            LossPieces[tier] = new Sprite[pieces.Length];
            for (var p = 0; p < pieces.Length; p++)
            {
                var r = pieces[p];
                LossPieces[tier][p] = Slice(tile.texture,
                    new Rect(tile.rect.x + r.x, tile.rect.y + 411 - r.y - r.height, r.width, r.height),
                    new Vector2(0.5f, 0.5f), $"loss_{tier + 1}_piece_{p}");
            }
        }
        var bladeTexture = Load("hud_lost_blades.png", 1760, 240);
        LostBlades = new Sprite[8];
        for (var i = 0; i < 8; i++)
            LostBlades[i] = Slice(bladeTexture, new Rect(i * 220, 0, 220, 240), new Vector2(0, 1), $"lost_blade_{i}");
        var shards = Load("hud_tool_fragment.png", 23, 92);
        Particles = new Sprite[4];
        for (var i = 0; i < 4; i++)
            Particles[i] = Slice(shards, new Rect(0, (3 - i) * 23, 23, 23), new Vector2(0.5f, 0.5f), $"particle_{i}");
        var mask = Load("hud_protected_mask.png", 700, 411);
        Mask = Slice(mask, new Rect(0, 0, 700, 411), new Vector2(0, 1), "protected_mask");
        var crack = Load("hud_crack.png", 16, 16);
        Crack = Slice(crack, new Rect(0, 0, 16, 16), new Vector2(0.5f, 0.5f), "crack");
        _built = true;
        Plugin.Log("hud animations: 2x72 evolution frames, 8 exact loss partitions, 4 native particle sprites");
        return true;
    }

    private static Texture2D Load(string name, int width, int height)
    {
        var texture = CrestArt.LoadTexture("HornetCrest." + name, out var note);
        if (texture == null || texture.width != width || texture.height != height)
            throw new InvalidDataException($"{name}: {note}, expected {width}x{height}");
        return texture;
    }

    private static Sprite Slice(Texture2D texture, Rect rect, Vector2 pivot, string name)
    {
        var sprite = Sprite.Create(texture, rect, pivot, 1f, 0, SpriteMeshType.FullRect);
        sprite.name = "HornetCrest_" + name;
        return sprite;
    }

    internal static float GrowthDuration(int previous, int target) => Mathf.Clamp(
        Data.frameTimes[Data.endFrames[target]] - Data.frameTimes[Data.endFrames[previous]], 0.22f, 1.2f);
}
