using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using BepInEx;
using BepInEx.Bootstrap;
using HarmonyLib;
using UnityEngine;
using Object = UnityEngine.Object;

namespace MiyabiHornetCrestCompat;

[BepInPlugin(Id, "Miyabi + HornetCrest Visual Compatibility", "1.1.0")]
[BepInDependency("customizer")]
[BepInDependency("io.github.chenkehan.hornetcrest", "0.3.0")]
public sealed class Plugin : BaseUnityPlugin
{
    public const string Id = "io.github.chenkehan.miyabi.hornetcrest.compat";
    private static Plugin? self;
    private readonly Dictionary<tk2dSpriteCollectionData, Texture2D[]> originals = new();
    private Texture2D? nativeHud;
    private readonly Dictionary<Material, Material> nativeMaterials = new();
    private readonly HashSet<tk2dSpriteCollectionData> repaired = new();
    private readonly MaterialPropertyBlock block = new();
    private static readonly int MainTex = Shader.PropertyToID("_MainTex");

    private void Awake()
    {
        var pack = Path.Combine(Application.dataPath, "Mods", "Customizer", "XJY-Zycl_dhth");
        if (!File.Exists(Path.Combine(pack, "active.txt")))
        { Logger.LogWarning("Miyabi pack is inactive; compatibility patch disabled."); return; }
        var hc = Chainloader.PluginInfos["io.github.chenkehan.hornetcrest"];
        if (hc.Metadata.Version != new Version(0, 3, 0))
        { Logger.LogWarning("This compatibility patch targets HornetCrest 0.3.0 only; disabled."); return; }
        var customizer = Chainloader.PluginInfos["customizer"].Instance.GetType();
        var load = AccessTools.Method(customizer, "GetTexturePacks");
        var rail = hc.Instance.GetType().Assembly.GetType("HornetCrest.NativeHudRail");
        var refresh = rail == null ? null : AccessTools.Method(rail, "Refresh");
        if (load == null || refresh == null)
        { Logger.LogError("Expected compatibility targets are absent; patch disabled."); return; }
        self = this;
        using (var input = typeof(Plugin).Assembly.GetManifestResourceStream("MiyabiCompat.NativeHUD.png"))
        using (var bytes = new MemoryStream())
        {
            if (input == null) { Logger.LogError("Native HUD resource missing; patch disabled."); return; }
            input.CopyTo(bytes);
            nativeHud = new Texture2D(2, 2, TextureFormat.RGBA32, false);
            nativeHud.name = "MiyabiCompat_NativeHUD_11033502";
            if (!ImageConversion.LoadImage(nativeHud, bytes.ToArray()) || nativeHud.width != 4096 || nativeHud.height != 4096)
            { Logger.LogError("Native HUD resource invalid; patch disabled."); return; }
            nativeHud.filterMode = FilterMode.Bilinear;
            nativeHud.wrapMode = TextureWrapMode.Clamp;
            Object.DontDestroyOnLoad(nativeHud);
            Logger.LogInfo("Verified native HUD PNG loaded: 4096x4096.");
        }
        var harmony = new Harmony(Id);
        harmony.Patch(load, new HarmonyMethod(typeof(Plugin), nameof(BeforeSkin)),
            new HarmonyMethod(typeof(Plugin), nameof(AfterSkin)));
        harmony.Patch(refresh, postfix: new HarmonyMethod(typeof(Plugin), nameof(AfterRing)));
        DashSprint.Install(harmony, hc.Instance.GetType().Assembly, this, Logger);
        TauntParry.Install(harmony, hc.Instance.GetType().Assembly, this, Logger);
        Logger.LogInfo("Visual compatibility enabled. Health, silk rail and combo animation logic retained.");
    }

    // Map the verified bundled native atlas to this HUD collection. Unity's source atlas is
    // not CPU-readable, so Object.Instantiate(Texture2D) must never be used here.
    private static void BeforeSkin(List<tk2dSpriteCollectionData> __0)
    {
        if (self == null) return;
        foreach (var c in __0)
        {
            if (c == null || c.name != "HUD Cln") continue;
            try { self.Capture(c.inst); }
            catch (Exception e) { self.Logger.LogError("Native HUD capture failed: " + e); }
        }
    }

    private void Capture(tk2dSpriteCollectionData c)
    {
        if (originals.ContainsKey(c)) return;
        if (nativeHud == null) return;
        var textures = new Texture2D[c.materials.Length];
        for (int i = 0; i < textures.Length; i++)
        {
            textures[i] = nativeHud;
        }
        originals.Add(c, textures);
        Logger.LogInfo("Assigned verified native HUD atlas for silk orb: " + c.name);
    }

    private static void AfterSkin(List<tk2dSpriteCollectionData> __0)
    {
        if (self == null) return;
        foreach (var c in __0)
        {
            if (c == null) continue;
            try { self.Repair(c.inst); }
            catch (Exception e) { self.Logger.LogError("Visual repair failed for " + c.name + ": " + e); }
        }
    }

    private void Repair(tk2dSpriteCollectionData c)
    {
        if (repaired.Contains(c) && c.name != "HUD Cln") return;
        int count = 0;
        var defs = c.spriteDefinitions;
        var byName = defs.GroupBy(d => d.name).ToDictionary(g => g.Key, g => g.First());
        var changed = new HashSet<tk2dSpriteDefinition>();
        if (c.name == "Knight")
        {
            // Reuse eight visible Miyabi binding poses with their original UV orientation,
            // scale and pivot. Animation clips, FPS, events and original target colliders remain intact.
            int[] poses = { 6, 8, 9, 10, 11, 12, 13, 14 };
            for (int i = 0; i < poses.Length; i++)
            {
                var source = byName["intro_bind_stand" + poses[i].ToString("D4")];
                foreach (var prefix in new[] { "Reserve_Bind_Ground", "Reserve_Bind_Air" })
                {
                    var target = byName[prefix + i.ToString("D4")];
                    CopyVisual(target, source); changed.Add(target); count++;
                }
            }
            // Twirl binding uses separate focus_* frames, not Reserve_Bind or any frame
            // containing "bind". Preserve each target's geometry/colliders and original timing.
            for (int i = 1; i <= 7; i++)
            {
                var target = byName["focus_twirl_intro" + i.ToString("D4")];
                var source = byName["Hornet_Focus_Air" + Math.Min(i - 1, 4).ToString("D4")];
                CopyVisual(target, source); changed.Add(target); count++;
            }
        }
        else if (c.name == "Hornet CrestWeapon Warrior Cln")
        {
            // Frame 1 still contains Hornet; frame 2 is completely transparent in skin 2.0.
            // Hold the first valid Miyabi rage-binding pose through those two startup frames.
            var source = byName["warrior_rage_bind0003"];
            foreach (var n in new[] { "warrior_rage_bind0001", "warrior_rage_bind0002" })
            { CopyVisual(byName[n], source); changed.Add(byName[n]); count++; }
        }
        else if (c.name == "HUD Cln")
        {
            if (!originals.TryGetValue(c, out var textures)) return;
            foreach (var d in defs)
            {
                // Deliberately exclude all health and silk-meter definitions, including the spool rod/cap.
                if (!d.name.StartsWith("Hornet_Soul_Orb_Fill", StringComparison.Ordinal) &&
                    !d.name.StartsWith("soulorb_flash", StringComparison.Ordinal)) continue;
                d.materialInst = NativeMaterial(c.materialInsts[d.materialId], textures[d.materialId]);
                changed.Add(d); count++;
            }
        }
        else return;
        repaired.Add(c);
        // Refresh an already visible affected sprite once; future animation frames use the fixed definitions.
        foreach (var sprite in Resources.FindObjectsOfTypeAll<tk2dBaseSprite>())
            if (sprite.Collection != null && sprite.Collection.inst == c &&
                sprite.spriteId >= 0 && sprite.spriteId < defs.Length && changed.Contains(defs[sprite.spriteId]))
                sprite.ForceBuild();
        Logger.LogInfo("Repaired " + c.name + ": " + count + " visual frames.");
    }

    private static void CopyVisual(tk2dSpriteDefinition target, tk2dSpriteDefinition source)
    {
        target.positions = source.positions;
        target.normals = source.normals;
        target.tangents = source.tangents;
        target.uvs = source.uvs;
        target.normalizedUvs = source.normalizedUvs;
        target.indices = source.indices;
        target.boundsData = source.boundsData;
        target.untrimmedBoundsData = source.untrimmedBoundsData;
        target.texelSize = source.texelSize;
        target.flipped = source.flipped;
        target.complexGeometry = source.complexGeometry;
        target.material = source.material;
        target.materialInst = source.materialInst;
        target.materialId = source.materialId;
    }

    private Material NativeMaterial(Material source, Texture2D texture)
    {
        if (!nativeMaterials.TryGetValue(source, out var material))
        {
            material = new Material(source) { name = "MiyabiCompat_NativeOrb", mainTexture = texture };
            Object.DontDestroyOnLoad(material);
            nativeMaterials.Add(source, material);
        }
        return material;
    }

    // This runs after HornetCrest clips its empty ring. Its separate silk rail renderer,
    // growth atlas, blades, shatter particles and evolution coroutine are never modified.
    private static void AfterRing(bool ____ring, MeshRenderer ____renderer, tk2dSprite ____emptySprite)
    {
        if (self == null || !____ring || ____renderer == null || ____emptySprite == null) return;
        var c = ____emptySprite.Collection;
        if (c == null || !self.originals.TryGetValue(c.inst, out var textures)) return;
        var d = ____emptySprite.CurrentSprite;
        if (d.materialId < 0 || d.materialId >= textures.Length) return;
        var texture = textures[d.materialId];
        var source = ____emptySprite.GetComponent<Renderer>().sharedMaterial;
        if (source == null) return;
        ____renderer.sharedMaterial = self.NativeMaterial(source, texture);
        ____renderer.GetPropertyBlock(self.block);
        self.block.SetTexture(MainTex, texture);
        ____renderer.SetPropertyBlock(self.block);
    }
}
