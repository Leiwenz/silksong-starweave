using System;
using System.Collections.Generic;
using System.Linq;
using System.Reflection;
using GlobalSettings;
using TeamCherry.Localization;
using UnityEngine;

namespace HornetCrest;

/// <summary>
/// Reconfigures the game's own three Hunter crests in place.
///
/// The crest ids, the objects, the upgrade chain and the save keys all stay the game's. What changes
/// is what those crests carry: six slots instead of seven, the three approved drawings instead of
/// the Hunter artwork, the Wanderer's hero config for the moveset, and this mod's name and text.
///
/// Nothing here creates a crest. A fourth, mod-owned crest would need its own save key, its own
/// upgrade chain and its own grant step, and would sit outside the game's Hunter progression; the
/// design deliberately rides the existing chain instead.
/// </summary>
internal static class HunterCrestSetup
{
    private const string Sheet = "Tools";

    private const string NameKey = "CREST_HUNTER_NAME";
    private const string DescKey = "CREST_HUNTER_DESC";
    private const string DescUpgradedKey = "CREST_HUNTER_UPGRADED_DESC";

    private const string NameText = "大黄蜂";
    private const string DescBlade = "猎手之姿。继承已获得纹章的能力，并叠加已拥有的黄色装备效果。白槽：中立。";
    private const string DescHunt = "继承已获得纹章的能力。开启四档连击和蓝色装备效果，白槽新增上方向。";
    private const string DescWeave = "继承已获得纹章的能力。开启八档完整连击，白槽再新增下方向。缚丝后的已解锁效果同时触发。";

    /// <summary>Slot layout shared by all three tiers. Index order is load-bearing: it is what the
    /// save migration and the ability gating are written against.</summary>
    private static readonly (ToolItemType Type, AttackToolBinding Binding, Vector2 Pos)[] Layout =
    {
        (ToolItemType.Red, AttackToolBinding.Up, new Vector2(0f, 2.50f)),
        (ToolItemType.Red, AttackToolBinding.Neutral, new Vector2(-2.17f, -1.25f)),
        (ToolItemType.Red, AttackToolBinding.Down, new Vector2(2.17f, -1.25f)),
        (ToolItemType.Skill, AttackToolBinding.Up, new Vector2(0f, 1.08f)),
        (ToolItemType.Skill, AttackToolBinding.Neutral, new Vector2(-0.94f, -0.54f)),
        (ToolItemType.Skill, AttackToolBinding.Down, new Vector2(0.94f, -0.54f)),
    };

    /// <summary>Whether a slot is open at a tier. Red is open from the start; the silk skills open
    /// one at a time, Neutral first, then Up, then Down.</summary>
    private static bool IsSlotUnlocked(int index, CrestTier tier)
    {
        var (type, binding, _) = Layout[index];
        if (type != ToolItemType.Skill)
        {
            return true;
        }

        switch (binding)
        {
            case AttackToolBinding.Neutral:
                return tier != CrestTier.None;
            case AttackToolBinding.Up:
                return tier >= CrestTier.Hunt;
            case AttackToolBinding.Down:
                return tier >= CrestTier.Weave;
            default:
                return false;
        }
    }

    /// <summary>
    /// The slot arrays the game shipped, captured before this mod rewrites them.
    ///
    /// The save stores a loadout as a flat list indexed by the crest's slot order, and the game's
    /// seven slots are in a different order from the six this mod installs (the third red slot sits
    /// at index four there). Remapping therefore has to be done against the original array; reading
    /// the crest after the rewrite would match every slot to itself and move nothing.
    /// </summary>
    private static readonly Dictionary<CrestTier, ToolCrest.SlotInfo[]> Originals = new();

    /// <summary>Remembers a tier's shipped slot array the first time it is seen.</summary>
    private static void CaptureOriginal(CrestTier tier, ToolCrest crest)
    {
        if (Originals.ContainsKey(tier))
        {
            return;
        }

        var slots = crest.slots;
        if (slots == null || slots.Length == 0)
        {
            return;
        }

        Originals[tier] = slots;
        if (Plugin.DiagnosticsEnabled)
        {
            System.IO.Directory.CreateDirectory(Plugin.DumpDir);
            System.IO.File.WriteAllText(System.IO.Path.Combine(Plugin.DumpDir, "native-slots-" + crest.name + ".json"),
                Newtonsoft.Json.JsonConvert.SerializeObject(slots));
        }
        Plugin.Log($"hunter setup: captured the shipped {tier} layout " +
                   $"({slots.Length} slots: {string.Join(", ", slots.Select(s => $"{s.Type}/{s.AttackBinding}"))})");
    }

    /// <summary>The crest object for a tier, straight out of the game's own settings.</summary>
    internal static ToolCrest? CrestFor(CrestTier tier)
    {
        try
        {
            switch (tier)
            {
                case CrestTier.Blade:
                    return Gameplay.HunterCrest;
                case CrestTier.Hunt:
                    return Gameplay.HunterCrest2;
                case CrestTier.Weave:
                    return Gameplay.HunterCrest3;
                default:
                    return null;
            }
        }
        catch
        {
            return null;
        }
    }

    /// <summary>
    /// Applies the layout, the artwork and the text to all three tiers. Safe to call repeatedly:
    /// every step is idempotent and rebuilds the same arrays.
    /// </summary>
    internal static void Apply()
    {
        var applied = new List<string>();

        foreach (var tier in new[] { CrestTier.Blade, CrestTier.Hunt, CrestTier.Weave })
        {
            var crest = CrestFor(tier);
            if (crest == null)
            {
                Plugin.LogError($"hunter setup: no crest object for {tier}");
                continue;
            }

            // Capture the shipped layout before it is replaced; the save migration is written
            // against it, and after this line it no longer exists.
            CaptureOriginal(tier, crest);

            // The layout decides both the coordinates and which input opens each slot, so it is
            // rebuilt on the live object rather than copied from another crest by index.
            crest.slots = BuildSlots(tier);
            ApplyArtwork(crest, tier);
            InheritedMoveset.Assign(crest);
            applied.Add($"{tier}({crest.name}) slots={crest.slots.Length}");
        }

        InjectText(DescBlade, DescHunt, DescWeave);

        if (applied.Count > 0)
        {
            Plugin.Log("hunter setup: " + string.Join(" ", applied));
        }
    }

    /// <summary>Builds the six slots for a tier, locking the ones that tier has not reached.</summary>
    private static ToolCrest.SlotInfo[] BuildSlots(CrestTier tier)
    {
        var result = new ToolCrest.SlotInfo[Layout.Length];
        for (var i = 0; i < Layout.Length; i++)
        {
            var (type, binding, pos) = Layout[i];
            result[i] = new ToolCrest.SlotInfo
            {
                Type = type,
                AttackBinding = binding,
                Position = pos,
                IsLocked = !IsSlotUnlocked(i, tier),
            };
        }

        FillNavigation(result);
        return result;
    }

    /// <summary>
    /// Fills the four-way navigation indices by choosing, for each direction, the slot lying most
    /// directly that way. The vanilla arrays describe a seven-slot ring, so they cannot be carried
    /// over once the layout changes; this keeps the crest usable with a controller.
    /// </summary>
    private static void FillNavigation(ToolCrest.SlotInfo[] slots)
    {
        var dirs = new[]
        {
            (Vector2.up, 0),
            (Vector2.down, 1),
            (Vector2.left, 2),
            (Vector2.right, 3),
        };

        foreach (var (dir, kind) in dirs)
        {
            for (var i = 0; i < slots.Length; i++)
            {
                var best = -1;
                var bestScore = 0.35f;
                for (var j = 0; j < slots.Length; j++)
                {
                    if (i == j)
                    {
                        continue;
                    }

                    var delta = slots[j].Position - slots[i].Position;
                    if (delta.sqrMagnitude < 0.0001f)
                    {
                        continue;
                    }

                    var score = Vector2.Dot(delta.normalized, dir);
                    if (score > bestScore)
                    {
                        bestScore = score;
                        best = j;
                    }
                }

                var slot = slots[i];
                switch (kind)
                {
                    case 0:
                        slot.NavUpIndex = best;
                        slot.NavUpFallbackIndex = -1;
                        break;
                    case 1:
                        slot.NavDownIndex = best;
                        slot.NavDownFallbackIndex = -1;
                        break;
                    case 2:
                        slot.NavLeftIndex = best;
                        slot.NavLeftFallbackIndex = -1;
                        break;
                    default:
                        slot.NavRightIndex = best;
                        slot.NavRightFallbackIndex = -1;
                        break;
                }

                slots[i] = slot;
            }
        }
    }

    /// <summary>Gives a tier its own drawing, silhouette and glow.</summary>
    private static void ApplyArtwork(ToolCrest crest, CrestTier tier)
    {
        var art = CrestStageArt.Get(tier);
        if (art == null)
        {
            Plugin.LogError($"hunter setup: no artwork built for {tier}; leaving the crest's own art in place");
            return;
        }

        TrySetMember(crest, "crestSprite", art.Art);
        TrySetMember(crest, "crestSilhouette", art.Silhouette);
        TrySetMember(crest, "crestGlow", art.Glow);
    }

    /// <summary>
    /// Writes a private serialised member by reflection. The crest objects are the game's own, so
    /// this only ever writes the fields this mod is documented to replace.
    /// </summary>
    private static void TrySetMember(object target, string fieldName, object? value)
    {
        if (value == null)
        {
            return;
        }

        try
        {
            var field = target.GetType().GetField(fieldName, BindingFlags.Instance | BindingFlags.NonPublic);
            if (field == null)
            {
                Plugin.LogError($"hunter setup: no field '{fieldName}' on {target.GetType().Name}");
                return;
            }

            field.SetValue(target, value);
        }
        catch (Exception e)
        {
            Plugin.LogError($"hunter setup: setting {fieldName} failed: {e.GetType().Name} {e.Message}");
        }
    }

    /// <summary>Adds this mod's name and per-tier text to the live localisation sheet.</summary>
    internal static void InjectText(string? blade = null, string? hunt = null, string? weave = null)
    {
        try
        {
            var sheets = Language._currentEntrySheets;
            if (sheets == null || !sheets.TryGetValue(Sheet, out var tools) || tools == null)
            {
                return;
            }

            tools[NameKey] = NameText;

            // The first tier reads CREST_HUNTER_DESC and the two upgrades share
            // CREST_HUNTER_UPGRADED_DESC, so the upgraded text describes the final tier and the
            // middle tier keeps the wording that is already there.
            tools[DescKey] = blade ?? DescBlade;
            tools[DescUpgradedKey] = !string.IsNullOrEmpty(weave) ? weave :
                !string.IsNullOrEmpty(hunt) ? hunt : DescWeave;
        }
        catch (Exception e)
        {
            Plugin.Log($"hunter setup: InjectText failed: {e.Message}");
        }
    }

    /// <summary>
    /// Remaps the tools already stored in the save onto the new six-slot layout.
    ///
    /// The old crests have seven slots in a different order (the third red slot sat at index four),
    /// so copying by index would move a loadout into the wrong slots. Each stored slot is therefore
    /// matched to the new layout by its type and its input binding, which are what decide what the
    /// player can actually use. A tool whose slot no longer exists is dropped rather than moved
    /// somewhere it would not work.
    /// </summary>
    internal static string MigrateSaveData()
    {
        var player = PlayerData.instance;
        var tools = player?.ToolEquips;
        if (tools == null)
        {
            return "save migration: no PlayerData yet";
        }

        var lines = new List<string>();
        foreach (var tier in new[] { CrestTier.Blade, CrestTier.Hunt, CrestTier.Weave })
        {
            var crest = CrestFor(tier);
            if (crest == null)
            {
                continue;
            }

            try
            {
                var id = crest.name;
                var data = tools.GetData(id);
                var stored = data.Slots;
                if (stored?.Count == 7)
                {
                    var inheritance = CrestInheritance.Get(PlayerData.instance);
                    lock (inheritance) inheritance.NativeSlots[id] = new List<ToolCrestsData.SlotData>(stored);
                }

                // The match is made against the shipped layout, not the one installed a moment ago.
                var shipped = Originals.TryGetValue(tier, out var original) ? original : null;
                if (shipped == null)
                {
                    lines.Add($"{id}: shipped layout unknown, left untouched");
                    continue;
                }

                // A six-slot loadout already uses our layout. Reinterpreting it as the shipped
                // seven slots moves tools to the wrong bindings and drops equipped skills.
                if (stored?.Count == Layout.Length)
                {
                    for (var i = 0; i < stored.Count; i++)
                    {
                        var slot = stored[i];
                        slot.IsUnlocked = IsSlotUnlocked(i, tier);
                        if (!slot.IsUnlocked) slot.EquippedTool = null;
                        stored[i] = slot;
                    }
                    lines.Add($"{id}: current six-slot layout, left untouched");
                    continue;
                }

                if (stored == null || stored.Count != shipped.Length || shipped.Length != 7)
                {
                    lines.Add($"{id}: unrecognised layout ({stored?.Count ?? 0} slots), left untouched");
                    continue;
                }

                var rebuilt = new List<ToolCrestsData.SlotData>(Layout.Length);
                var moved = 0;
                var lost = 0;

                for (var i = 0; i < Layout.Length; i++)
                {
                    var equipped = FindStored(stored, shipped, Layout[i].Type, Layout[i].Binding);
                    if (!string.IsNullOrEmpty(equipped))
                    {
                        moved++;
                    }

                    rebuilt.Add(new ToolCrestsData.SlotData
                    {
                        EquippedTool = equipped,
                        IsUnlocked = IsSlotUnlocked(i, tier),
                    });
                }

                // Count only tools that were really in the save and have no slot to move to. Empty
                // slots are not losses, and reporting them as such made the migration look far more
                // destructive than it is.
                lost = CountOrphans(stored, shipped);

                data.Slots = rebuilt;
                tools.SetData(id, data);

                if (moved > 0 || lost > 0)
                {
                    lines.Add($"{id}: kept {moved}, lost {lost} (was {stored?.Count ?? 0} slots, now {Layout.Length})");
                }
            }
            catch (Exception e)
            {
                lines.Add($"{tier}: migration failed {e.GetType().Name}: {e.Message}");
            }
        }

        var report = lines.Count == 0
            ? "save migration: nothing to remap"
            : "save migration: " + string.Join(" | ", lines);
        Plugin.Log(report);
        return report;
    }

    /// <summary>
    /// Counts the tools that were really equipped in slots the new layout has no home for.
    ///
    /// A slot the player left empty is not a loss, so counting the raw difference between the two
    /// slot counts made the migration read as far more destructive than it is. Only a named tool
    /// whose slot has disappeared counts.
    /// </summary>
    private static int CountOrphans(List<ToolCrestsData.SlotData>? stored, ToolCrest.SlotInfo[] shipped)
    {
        if (stored == null)
        {
            return 0;
        }

        var count = 0;
        for (var i = 0; i < shipped.Length && i < stored.Count; i++)
        {
            var tool = stored[i].EquippedTool;
            if (string.IsNullOrEmpty(tool))
            {
                continue;
            }

            var slot = shipped[i];
            var hasHome = Layout.Any(l => l.Type == slot.Type && l.Binding == slot.AttackBinding);
            if (!hasHome)
            {
                count++;
            }
        }

        return count;
    }

    /// <summary>
    /// Finds the tool stored in the shipped slot with the given type and binding.
    ///
    /// The match is made on type plus input binding because those are what decide whether the tool
    /// can still be used at all; index position does not survive the layout change. Where two
    /// shipped slots share a type and binding (the game has two blue-neutral slots) the first one
    /// wins, which is harmless because the two are interchangeable.
    /// </summary>
    private static string? FindStored(
        List<ToolCrestsData.SlotData>? stored,
        ToolCrest.SlotInfo[] shipped,
        ToolItemType type,
        AttackToolBinding binding)
    {
        if (stored == null)
        {
            return null;
        }

        for (var i = 0; i < shipped.Length && i < stored.Count; i++)
        {
            var slot = shipped[i];
            if (slot.Type != type || slot.AttackBinding != binding)
            {
                continue;
            }

            var equipped = stored[i].EquippedTool;
            return string.IsNullOrEmpty(equipped) ? null : equipped;
        }

        return null;
    }

    /// <summary>The crest id this mod's previous, standalone implementation used.</summary>
    private const string LegacyId = "HornetCrest";

    /// <summary>
    /// Moves a save that still points at the old standalone crest onto the Hunter chain.
    ///
    /// That crest no longer exists, so an id left pointing at it cannot be resolved, the hero never
    /// receives a crest config, and the game sits in the retry loop that was measured before. The
    /// replacement is the highest Hunter tier the save has already unlocked, so loading with this
    /// mod cannot skip progression. Both ids are handled: either can be restored on load.
    /// </summary>
    internal static string MigrateLegacyCrestId()
    {
        var player = PlayerData.instance;
        if (player == null)
        {
            return "legacy id: no PlayerData yet";
        }

        var parts = new List<string>();

        try
        {
            var replacement = HighestUnlockedTierId();
            if (string.IsNullOrEmpty(replacement))
            {
                return "legacy id: no Hunter tier is unlocked, so there is nowhere to move to";
            }

            if (player.CurrentCrestID == LegacyId)
            {
                // Early standalone builds left the native Hunter loadout uninitialized.
                // Its six slots used the same bindings as today's layout; carry them over
                // only into an empty destination. MigrateSaveData enforces tier locks.
                var destination = player.ToolEquips.GetData(replacement);
                var legacy = player.ToolEquips.GetData(LegacyId).Slots;
                if ((destination.Slots == null || destination.Slots.Count == 0) && legacy?.Count == Layout.Length)
                {
                    destination.Slots = new List<ToolCrestsData.SlotData>(legacy);
                    player.ToolEquips.SetData(replacement, destination);
                }
                ToolItemManager.SetEquippedCrest(replacement);
                parts.Add($"CurrentCrestID -> {replacement}");
            }

            if (player.PreviousCrestID == LegacyId)
            {
                player.PreviousCrestID = replacement;
                parts.Add($"PreviousCrestID -> {replacement}");
            }
        }
        catch (Exception e)
        {
            return $"legacy id: failed {e.GetType().Name}: {e.Message}";
        }

        var report = parts.Count == 0
            ? "legacy id: the save does not use the old crest id"
            : "legacy id: " + string.Join(", ", parts);
        Plugin.Log(report);
        return report;
    }

    /// <summary>
    /// The strongest Hunter tier the save has already unlocked. Only reads the unlock state, so an
    /// un-upgraded save stays where it is instead of being handed the later tiers.
    /// </summary>
    private static string HighestUnlockedTierId()
    {
        foreach (var tier in new[] { CrestTier.Weave, CrestTier.Hunt, CrestTier.Blade })
        {
            var crest = CrestFor(tier);
            if (crest != null && crest.IsUnlocked)
            {
                return crest.name;
            }
        }

        return string.Empty;
    }

    /// <summary>One-line report of what each tier currently carries.</summary>
    internal static string Describe()
    {
        var parts = new List<string>();
        foreach (var tier in new[] { CrestTier.Blade, CrestTier.Hunt, CrestTier.Weave })
        {
            var crest = CrestFor(tier);
            if (crest == null)
            {
                parts.Add($"{tier}=<missing>");
                continue;
            }

            var slots = crest.slots ?? Array.Empty<ToolCrest.SlotInfo>();
            var locked = slots.Count(s => s.IsLocked);
            var sprite = crest.CrestSprite;
            parts.Add($"{tier}({crest.name}) slots={slots.Length} locked={locked} " +
                      $"art={(sprite == null ? "<null>" : $"{sprite.name} {sprite.rect.width:0}x{sprite.rect.height:0} @{sprite.pixelsPerUnit:0.##}ppu")} " +
                      $"heroConfig={crest.HeroConfig?.name ?? "<null>"}");
        }

        return "hunter setup: " + string.Join(" | ", parts);
    }
}
