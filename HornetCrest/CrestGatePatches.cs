using System;
using System.Collections.Generic;
using System.Linq;
using System.Reflection;
using System.Reflection.Emit;
using GlobalSettings;
using HarmonyLib;
using TeamCherry.Localization;

namespace HornetCrest;

/// <summary>
/// Supplies the two inherited passives.
///
/// The game decides "does the hero have the Beast/Reaper bind behaviour" and "does the combo
/// meter count" by reference-testing the equipped crest inside a handful of methods
/// (<c>Gameplay.WarriorCrest.IsEquipped</c> and friends). Rather than rewriting those methods,
/// a stack-neutral transpiler swaps the <c>ToolCrest.IsEquipped</c> getter call for a helper that
/// also answers true when our crest is equipped and the queried crest is one we inherit from.
///
/// Only the listed methods are rewritten, so the inventory and HUD keep telling the truth about
/// which crest is actually equipped.
/// </summary>
internal static class CrestGatePatches
{
    /// <summary>
    /// Give the crest every blue and yellow tool's effect. On by default; the crest has no blue or
    /// yellow slots, so without this those two colours would do nothing at all.
    /// </summary>
    internal static bool InnateToolEffects = true;

    private static Harmony? _harmony;

    public static void Install()
    {
        _harmony = new Harmony("io.github.chenkehan.hornetcrest.gates");
        TryPatch(AccessTools.Method(typeof(GameManager), "SetLoadedGameData", new[] { typeof(SaveGameData), typeof(int) }),
            postfix: new HarmonyMethod(typeof(CrestGatePatches), nameof(LoadedSavePostfix)));
        TryPatch(AccessTools.Method(typeof(ToolItemManager), "TryReplenishTools"),
            new HarmonyMethod(AccessTools.Method(typeof(CrestGatePatches), nameof(ReplenishToolsTranspiler))));

        TryPatch(AccessTools.Method(typeof(ToolCrest), "Unlock"),
            prefix: new HarmonyMethod(AccessTools.Method(typeof(CrestGatePatches), nameof(CrestUnlockPrefix))),
            postfix: new HarmonyMethod(AccessTools.Method(typeof(CrestGatePatches), nameof(CrestUnlockPostfix))));
        TryPatch(AccessTools.Method(typeof(HeroController), "ResetAllCrestStateMinimal"),
            prefix: new HarmonyMethod(AccessTools.Method(typeof(CrestGatePatches), nameof(ResetAllPrefix))));

        TryPatch(AccessTools.Method(typeof(HeroController), "OnDestroy", Type.EmptyTypes),
            prefix: new HarmonyMethod(typeof(InheritedMoveset), nameof(InheritedMoveset.ReleaseHero)));
        InheritancePatches.Install(_harmony);

        // The game decides "does the Beast / Reaper bind behaviour apply" and "does the combo meter
        // count" by reference-testing the equipped crest, so a stack-neutral transpiler answers
        // those questions for the tier that is actually worn.
        //
        // Two different answers are needed. The combo counter has to run from 阶段一 onwards so the
        // four-tier HUD has something to show, while the combo damage must stay off at 阶段一, so
        // counting and damage are given separate replacements rather than one shared rule.
        var bindTranspiler = new HarmonyMethod(AccessTools.Method(typeof(CrestGatePatches), nameof(ReplaceGatesOnly)));
        var comboTranspiler = new HarmonyMethod(AccessTools.Method(typeof(CrestGatePatches), nameof(ReplaceForCombo)));

        // Bind -> Beast fury (heal on hit) and Reaper silk payout. Both blocks sit in this method.
        // The postfix then fires the Witch's root counter, which on the real Witch crest is started
        // by a bind state machine we cannot reach from here.
        TryPatch(
            AccessTools.Method(typeof(HeroController), "BindCompleted"),
            bindTranspiler,
            new HarmonyMethod(AccessTools.Method(typeof(CrestGatePatches), nameof(BindCompletedPostfix))));

        // Combo meter increment + the rage/combo interaction fix.
        TryPatch(
            AccessTools.Method(typeof(HeroController), "NailHitEnemy"),
            comboTranspiler,
            new HarmonyMethod(AccessTools.Method(typeof(CrestGatePatches), nameof(NailHitEnemyPostfix))));

        // Combo damage. This patch carries the ladder as well as the gate: every multiplier the
        // game would read is replaced with this mod's value for the tier the combo has reached, and
        // the thresholds are dropped to one so the branch fires whenever a tier is charged.
        TryPatch(
            AccessTools.Method(typeof(DamageEnemies), "DoDamage", new[] { typeof(UnityEngine.GameObject), typeof(bool) }),
            new HarmonyMethod(AccessTools.Method(typeof(CrestGatePatches), nameof(ReplaceGatesAndComboValues))));

        // Losing a tier instead of the whole meter. The vanilla reset zeroes the counter on any
        // damage; the design keeps every tier already banked and only drops the newest one.
        TryPatch(
            AccessTools.Method(typeof(HeroController), "ResetHunterUpgCrestState"),
            prefix: new HarmonyMethod(AccessTools.Method(typeof(CrestGatePatches), nameof(ResetHunterUpgCrestStatePrefix))));

        // Oversized combo damage flash for the fully upgraded combo.
        TryPatch(
            AccessTools.Method(typeof(HealthManager), "TakeDamage", new[] { typeof(HitInstance) }),
            bindTranspiler);

        // The combo meter only runs inside the upgraded-Hunter HUD frame routine. Without this the
        // passive would work invisibly; with it the HUD shows the meter (on the Hunter frame art).
        TryPatch(
            AccessTools.Method(typeof(BindOrbHudFrame), "DoChangeFrame", new[] { typeof(bool), typeof(bool) }),
            bindTranspiler);

        // Re-add our crest text after a language switch rebuilds the sheet dictionary.
        TryPatch(
            AccessTools.Method(typeof(Language), "DoSwitch", new[] { typeof(LanguageCode) }),
            postfix: new HarmonyMethod(AccessTools.Method(typeof(CrestGatePatches), nameof(DoSwitchPostfix))));

        // The save-slot profile screen parses the save's crest id into its own CrestTypes enum to
        // pick a spool icon. Our id is not in that enum, so it would log an error and leave the
        // previous icon in place; show the Wanderer spool, which is the art our crest is built from.
        TryPatch(
            AccessTools.Method(typeof(SaveProfileHealthBar), "ShowHealth"),
            prefix: new HarmonyMethod(AccessTools.Method(typeof(CrestGatePatches), nameof(ShowHealthPrefix))));

        // Register the crest the moment the game builds its crest list, instead of a few frames
        // later from our Update loop. Without this the save's CurrentCrestID (our crest) cannot be
        // resolved for the first frames of a load and the game logs "Could not load crest".
        TryPatch(
            AccessTools.Method(typeof(ToolItemManager), "Awake"),
            postfix: new HarmonyMethod(AccessTools.Method(typeof(CrestGatePatches), nameof(ToolItemManagerAwakePostfix))));

        // Beast fury drives the "Rage Idle" hero animation, which only exists in the Beast animation
        // library. Our crest runs on the Wanderer library, so every frame in fury re-requested the
        // missing clip and spammed the log until the game locked up. Suppressing just the animation
        // side keeps the gameplay half of fury (heal on hit, +25% damage, rage timer).
        TryPatch(
            AccessTools.Method(typeof(HeroAnimationController), "IsInRage", Type.EmptyTypes),
            prefix: new HarmonyMethod(AccessTools.Method(typeof(CrestGatePatches), nameof(IsInRagePrefix))));

        // Every tool effect in the game reads ToolItem.IsEquipped, which funnels into this one call.
        // Forcing its answer is what makes the crest carry the blue and yellow tools' effects
        // without those tools taking up a slot.
        TryPatch(
            AccessTools.Method(typeof(ToolItemManager), nameof(ToolItemManager.IsToolEquipped),
                new[] { typeof(ToolItem), typeof(ToolEquippedReadSource) }),
            postfix: new HarmonyMethod(AccessTools.Method(typeof(CrestGatePatches), nameof(IsToolEquippedPostfix))));

        // Wear the crest from the very start of a new game.
        TryPatch(
            AccessTools.Method(typeof(GameManager), nameof(GameManager.StartNewGame)),
            postfix: new HarmonyMethod(AccessTools.Method(typeof(CrestGatePatches), nameof(StartNewGamePostfix))));
    }

    private static void StartNewGamePostfix() => CrestFactory.NoteNewGame();

    private static void LoadedSavePostfix()
    {
        // Crest assets survive a return to the title screen. Migrate each PlayerData
        // before its hero is configured, even when EnsureSetup has already run.
        HunterCrestSetup.MigrateLegacyCrestId();
        HunterCrestSetup.MigrateSaveData();
        ComboStages.Clear();
    }

    /// <summary>
    /// Reports the blue and yellow tools as equipped while this crest is worn, so their effects apply
    /// without occupying a slot.
    ///
    /// Both read sources have to be covered: most effects ask IsEquipped, but several ask
    /// IsEquippedHud instead (the flea charm's silk skill cost, the shell satchel's storage cap,
    /// the moss creeps, multibind). The HUD's own tool row is not affected either way - ToolHudIcon
    /// draws from GetBoundAttackTool, which only ever returns the tools sitting in this crest's red
    /// slots.
    /// </summary>
    private static void IsToolEquippedPostfix(ToolItem tool, ToolEquippedReadSource readSource, ref bool __result)
    {
        if (tool != null && InnateToolSelection.Supports(tool.Type) && InnateToolSelection.IsDisabled(tool))
        {
            __result = false;
            return;
        }
        if (__result || tool == null || !InnateToolEffects || !CrestTiers.IsWorn)
        {
            return;
        }

        // Leave the game's own cutscene and disabled states alone.
        if (ToolItemManager.IsCursed)
        {
            return;
        }

        var state = ToolItemManager.ActiveState;
        if (state == ToolsActiveStates.Disabled)
        {
            return;
        }

        // During a cutscene the Active read is meant to be false while the HUD read stays true.
        if (state == ToolsActiveStates.Cutscene && readSource == ToolEquippedReadSource.Active)
        {
            return;
        }

        if (!CrestTiers.GrantsInnateColor(tool.Type))
        {
            return;
        }
        // User-approved: these two effects are innate only when owned. Their native charge
        // checks/consumption still apply, and MaintainInnateTools must never refill them.
        if (UsesNativeCharges(tool))
        {
            __result = tool.IsUnlocked;
            return;
        }
        if (IsExcluded(tool)) return;

        // Below the final tier the effect only reaches tools the player already owns. Ownership is
        // read here and never written, so collection progress stays the player's.
        if (!CrestTiers.GrantsUnownedTools && !tool.IsUnlocked)
        {
            return;
        }

        __result = true;
    }

    /// <summary>The slot colours this crest absorbs; red and skill keep their slots.</summary>
    internal static bool IsInnateType(ToolItemType type) =>
        type == ToolItemType.Blue || type == ToolItemType.Yellow;

    internal static bool UsesNativeCharges(ToolItem tool) =>
        string.Equals(tool.name, "Reserve Bind", StringComparison.OrdinalIgnoreCase) ||
        string.Equals(tool.name, "Bell Bind", StringComparison.OrdinalIgnoreCase);

    internal static List<ToolItem> ReplenishmentTools(List<ToolItem> original)
    {
        if (!InnateToolEffects || !CrestTiers.IsWorn) return original;
        var tools = original == null ? new List<ToolItem>() : new List<ToolItem>(original);
        foreach (var tool in ToolItemManager.GetAllTools())
            if (tool != null && UsesNativeCharges(tool) && tool.IsUnlocked &&
                CrestTiers.GrantsInnateColor(tool.Type) && !InnateToolSelection.IsDisabled(tool) && !tools.Contains(tool)) tools.Add(tool);
        return tools;
    }

    private static IEnumerable<CodeInstruction> ReplenishToolsTranspiler(IEnumerable<CodeInstruction> instructions)
    {
        var original = AccessTools.Method(typeof(ToolItemManager), "GetCurrentEquippedTools");
        var replacement = AccessTools.Method(typeof(CrestGatePatches), nameof(ReplenishmentTools));
        var count = 0;
        foreach (var instruction in instructions)
        {
            yield return instruction;
            if (instruction.Calls(original))
            {
                yield return new CodeInstruction(OpCodes.Call, replacement);
                count++;
            }
        }
        Plugin.Log($"native charges: replenishment list replacements={count}");
    }

    /// <summary>Legacy exclusion list. Reserve/Bell Bind now grant owned effects, but remain
    /// permanently excluded from automatic restocking regardless of the diagnostic switch.</summary>
    private static string[] InnateExclusions =
    {
        "Reserve Bind",
        "Bell Bind",
    };

    /// <summary>Whether the exclusion list is honoured. Off only for testing the causal link.</summary>
    internal static bool InnateExclusionsEnabled = true;

    /// <summary>Adds a tool to the innate exclusion list at runtime.</summary>
    internal static void AddInnateExclusion(string toolName)
    {
        if (InnateExclusions.Contains(toolName))
        {
            Plugin.Log($"innate: '{toolName}' is already excluded");
            return;
        }

        InnateExclusions = InnateExclusions.Append(toolName).ToArray();
        Plugin.Log($"innate: excluded '{toolName}'; list is now [{string.Join(", ", InnateExclusions)}]");
    }

    private static bool IsExcluded(ToolItem tool)
    {
        if (!InnateExclusionsEnabled)
        {
            return false;
        }

        var name = tool.name;
        return InnateExclusions.Any(excluded =>
            string.Equals(name, excluded, StringComparison.OrdinalIgnoreCase));
    }

    /// <summary>
    /// Keeps the innate tools stocked. Being equipped is not enough for several of them: the
    /// fractured mask only saves you while its own use counter is above zero, and a tool nobody
    /// picked up has that counter at zero. Refilling is therefore part of owning the effect, not a
    /// separate gift - it is what makes the mask work at all.
    /// </summary>
    internal static void MaintainInnateTools()
    {
        if (!InnateToolEffects || !CrestTiers.IsWorn)
        {
            return;
        }

        var player = PlayerData.instance;
        if (player == null)
        {
            return;
        }

        foreach (var tool in ToolItemManager.GetAllTools())
        {
            if (tool == null || !CrestTiers.GrantsInnateColor(tool.Type) || UsesNativeCharges(tool) || IsExcluded(tool) || InnateToolSelection.IsDisabled(tool))
            {
                continue;
            }

            // The same ownership gate the effect itself uses, so a tier that does not reach unowned
            // tools does not quietly restock them either.
            if (!CrestTiers.GrantsUnownedTools && !tool.IsUnlocked)
            {
                continue;
            }

            try
            {
                var storage = ToolItemManager.GetToolStorageAmount(tool);
                if (storage <= 0)
                {
                    continue;
                }

                var data = tool.SavedData;
                if (data.AmountLeft >= storage)
                {
                    continue;
                }

                data.AmountLeft = storage;
                tool.SavedData = data;
            }
            catch (Exception e)
            {
                Plugin.Log($"innate tools: restocking '{tool.name}' failed: {e.Message}");
            }
        }
    }

    /// <summary>Lists how many tools the crest would grant, for verification.</summary>
    internal static string DescribeInnateTools()
    {
        var all = ToolItemManager.GetAllTools().Where(t => t != null).ToArray();
        var counts = all
            .GroupBy(t => t.Type)
            .OrderBy(g => g.Key.ToString())
            .Select(g => $"{g.Key}={g.Count()}(innate {g.Count(t => IsInnateType(t.Type))})");

        // Show a few by name so the patch can be seen working rather than inferred from a total.
        var sample = all
            .Where(t => IsInnateType(t.Type))
            .OrderBy(t => t.Type.ToString())
            .ThenBy(t => t.name)
            .Take(6)
            .Select(t => $"{t.name}({t.Type}) eq={t.IsEquipped} hud={t.IsEquippedHud} uses={t.SavedData.AmountLeft}");

        // The excluded ones always get reported, since whether they are really off is the whole point.
        var excluded = all
            .Where(t => IsInnateType(t.Type) && IsExcluded(t))
            .Select(t => $"{t.name} eq={t.IsEquipped} hud={t.IsEquippedHud} " +
                        $"uses={t.SavedData.AmountLeft}/{ToolItemManager.GetToolStorageAmount(t)}");

        // The fractured mask is the one the player noticed missing, so always report it by name.
        var mask = Gameplay.FracturedMaskTool;
        var maskLine = mask == null
            ? "fracturedMask=<null>"
            : $"fracturedMask eq={mask.IsEquipped} hud={mask.IsEquippedHud} " +
              $"uses={mask.SavedData.AmountLeft}/{ToolItemManager.GetToolStorageAmount(mask)} " +
              $"unlocked={mask.IsUnlocked}";

        return $"innate tool effects={InnateToolEffects} worn={CrestTiers.IsWorn} tier={CrestTiers.Current} " +
               $"exclusions={(InnateExclusionsEnabled ? string.Join("/", InnateExclusions) : "<disabled>")} " +
               $"| tools by type: {string.Join(" ", counts)} " +
               $"| {maskLine} " +
               $"| names: {string.Join(", ", all.Where(t => IsInnateType(t.Type)).Select(t => t.name))} " +
               $"| excluded: {string.Join("; ", excluded)} " +
               $"| sample: {string.Join("; ", sample)}";
    }

    /// <summary>
    /// The crest list is built here, which makes this the earliest point the three tiers can be
    /// reconfigured. Doing it now rather than from the update loop means a save that is already
    /// wearing one of them resolves on the very first frames of a load.
    ///
    /// This used to register the standalone crest this mod used to own. That crest no longer exists:
    /// the three tiers are the game's own objects, so nothing has to be added to the list.
    /// </summary>
    private static void ToolItemManagerAwakePostfix()
    {
        HunterCrestSetup.Apply();
    }

    private static void ShowHealthPrefix(ref string crestId)
    {
        if (crestId == CrestFactory.Id)
        {
            crestId = "Wanderer";
        }
    }

    private static void BindCompletedPostfix(HeroController __instance)
    {
        try
        {
            if (!CrestTiers.IsWorn)
            {
                return;
            }

            // 阶段三 binding: the Beast's fury comes from the game's own bind block (the transpiler
            // answers for WarriorCrest at that tier), the Reaper payout from 阶段二, and the Witch's
            // root counter has no crest check of its own so it is fired from here.
            if (CrestTiers.HasWitchCounter)
            {
                WitchCounter.Trigger(__instance);
            }

            if (CrestInheritance.Has("Spell")) InheritedSpellEffects.Trigger(__instance);


        }
        catch (Exception e)
        {
            Plugin.LogError($"BindCompletedPostfix: {e.Message}");
        }
    }

    /// <summary>
    /// Replaces the game's counter reset with a one-tier step-down.
    ///
    /// The game zeroes the whole combo meter whenever the hero is damaged. The design keeps every
    /// tier already banked and gives up only the newest one, so the reset is suppressed while a
    /// tier is charged and this mod's step-down runs instead. With nothing charged the vanilla
    /// reset is left to run, which keeps the meter consistent with an empty combo.
    /// </summary>
    private static void CrestUnlockPrefix(ToolCrest __instance, out bool __state) => __state = __instance.IsUnlocked;

    private static void CrestUnlockPostfix(ToolCrest __instance, bool __state)
    {
        if (!__state && __instance.IsUnlocked) CrestAbilityNotices.Acquired(__instance);
        if (!__state && __instance.IsUnlocked) CrestInheritance.Acquired(__instance.name);
        var tier = (int)CrestTiers.FromId(__instance.name);
        if (!__state && __instance.IsUnlocked && tier >= 2 && PlayerData.instance != null)
            HudAnimationEvents.NotifyUpgrade(PlayerData.instance, tier);
    }

    private static void ResetAllPrefix(bool clearHunterState)
    {
        // Equipment/rest/scene resets are not damage and must not generate a break burst.
        if (clearHunterState && CrestTiers.IsWorn) ComboStages.Clear();
    }

    private static bool ResetHunterUpgCrestStatePrefix(HeroController __instance)
    {
        try
        {
            if (!CrestTiers.IsWorn)
            {
                return true;
            }

            if (ComboStages.RegisterDamage())
            {
                Plugin.Log($"combo: damage took one tier -> {ComboStages.Describe()}");
            }

            ComboStages.PushMeter(__instance);
        }
        catch (Exception e)
        {
            Plugin.LogError($"combo step-down failed: {e.Message}");
        }

        // False skips the vanilla full reset.
        return false;
    }

    private static bool IsInRagePrefix(ref bool __result)
    {
        // Only 阶段三 has fury at all, so the animation suppression only has to apply there.
        if (!CrestTiers.HasFury)
        {
            return true;
        }

        __result = false;
        return false;
    }

    private static void TryPatch(
        MethodBase? target,
        HarmonyMethod? transpiler = null,
        HarmonyMethod? postfix = null,
        HarmonyMethod? prefix = null)
    {
        if (target == null)
        {
            throw new MissingMethodException($"patch target not found: {transpiler?.method?.Name ?? postfix?.method?.Name ?? prefix?.method?.Name}");
        }

        try
        {
            _harmony!.Patch(target, prefix: prefix, transpiler: transpiler, postfix: postfix);
            Plugin.Log($"patched {target.DeclaringType?.Name}.{target.Name}");
        }
        catch (Exception e)
        {
            Plugin.LogError($"patching {target.DeclaringType?.Name}.{target.Name} failed: {e}");
            throw;
        }
    }

    // ------------------------------------------------------------- helper

    /// <summary>
    /// Drop-in replacement for <see cref="ToolCrest.IsEquipped"/>. Keeps the game's own answer and
    /// adds the behaviour the worn tier borrows from another crest.
    ///
    /// The Hunter crests are deliberately absent. At 阶段二 the real Hunter_v2 is equipped and takes
    /// its own branch, and at 阶段三 the real Hunter_v3 does; answering "equipped" for Hunter_v3
    /// while Hunter_v2 is worn is precisely the mismatch that makes one method take two different
    /// tiers' branches at once.
    ///
    /// Beast fury belongs to 阶段三 and the Reaper's silk payout to 阶段二 onwards.
    /// </summary>
    public static bool IsEquippedOrInherited(ToolCrest crest)
    {
        if (crest == null)
        {
            return false;
        }

        if (crest.IsEquipped)
        {
            return true;
        }

        try
        {
            if (crest == Gameplay.WarriorCrest)
            {
                return CrestTiers.HasFury;
            }

            if (crest == Gameplay.ReaperCrest) return CrestTiers.HasReaperSilk;
            if (crest == Gameplay.SpellCrest) return CrestInheritance.Has("Spell");
            if (crest == Gameplay.WandererCrest) return CrestInheritance.Has("Wanderer");
        }
        catch
        {
            return false;
        }

        return false;
    }

    /// <summary>
    /// Drop-in replacement used where the game asks whether the combo meter should count a hit.
    ///
    /// 阶段一 shows the four-tier meter even though it adds no damage, and the game only counts hits
    /// while Hunter_v2 or Hunter_v3 is equipped, so the worn tier answers for both of those here.
    /// The damage code uses <see cref="IsEquippedOrInherited"/> instead, which keeps 阶段一 at no
    /// combo bonus while still letting its meter fill.
    /// </summary>
    public static bool CountsForCombo(ToolCrest crest)
    {
        if (crest == null)
        {
            return false;
        }

        if (crest.IsEquipped)
        {
            return true;
        }

        if (!CrestTiers.IsWorn)
        {
            return false;
        }

        try
        {
            return CrestTiers.HasComboDamage && (crest == Gameplay.HunterCrest2 || crest == Gameplay.HunterCrest3);
        }
        catch
        {
            return false;
        }
    }

    /// <summary>Threshold handed to the game's combo branches; see <see cref="ComboStages"/>.</summary>
    internal static int ComboThreshold() => ComboStages.ThresholdForBranch;

    /// <summary>Multiplier for the tier the combo has reached right now.</summary>
    internal static float ComboMultiplier() => ComboStages.CurrentMultiplier;

    // ------------------------------------------------------------- transpilers

    private static IEnumerable<CodeInstruction> ReplaceGatesOnly(
        IEnumerable<CodeInstruction> instructions, MethodBase __originalMethod) =>
        Replace(instructions, __originalMethod, nameof(IsEquippedOrInherited), replaceComboValues: false);

    private static IEnumerable<CodeInstruction> ReplaceForCombo(
        IEnumerable<CodeInstruction> instructions, MethodBase __originalMethod) =>
        Replace(instructions, __originalMethod, nameof(CountsForCombo), replaceComboValues: false);

    private static IEnumerable<CodeInstruction> ReplaceGatesAndComboValues(
        IEnumerable<CodeInstruction> instructions, MethodBase __originalMethod) =>
        Replace(instructions, __originalMethod, nameof(IsEquippedOrInherited), replaceComboValues: true);

    /// <summary>
    /// Swaps the crest tests, and optionally the combo numbers, inside one of the game's methods.
    ///
    /// Every edit is a same-signature static call replacing another same-signature call, so the
    /// stack stays balanced and the method body is otherwise untouched. Both counts are reported
    /// because a transpiler that matches nothing is still reported by Harmony as a success.
    /// </summary>
    private static IEnumerable<CodeInstruction> Replace(
        IEnumerable<CodeInstruction> instructions,
        MethodBase __originalMethod,
        string replacementName,
        bool replaceComboValues)
    {
        var crestGetter = AccessTools.PropertyGetter(typeof(ToolCrest), nameof(ToolCrest.IsEquipped));
        var baseGetter = AccessTools.PropertyGetter(typeof(ToolBase), nameof(ToolBase.IsEquipped));
        var replacement = AccessTools.Method(typeof(CrestGatePatches), replacementName);

        var comboHits = AccessTools.PropertyGetter(typeof(Gameplay), nameof(Gameplay.HunterComboHits));
        var comboMult = AccessTools.PropertyGetter(typeof(Gameplay), nameof(Gameplay.HunterComboDamageMult));
        var combo2Hits = AccessTools.PropertyGetter(typeof(Gameplay), nameof(Gameplay.HunterCombo2Hits));
        var combo2Mult = AccessTools.PropertyGetter(typeof(Gameplay), nameof(Gameplay.HunterCombo2DamageMult));
        var combo2ExtraMult = AccessTools.PropertyGetter(typeof(Gameplay), nameof(Gameplay.HunterCombo2ExtraDamageMult));

        var threshold = AccessTools.Method(typeof(CrestGatePatches), nameof(ComboThreshold));
        var multiplier = AccessTools.Method(typeof(CrestGatePatches), nameof(ComboMultiplier));

        var gates = 0;
        var values = 0;

        foreach (var instruction in instructions)
        {
            if (instruction.Calls(crestGetter) || instruction.Calls(baseGetter))
            {
                instruction.opcode = OpCodes.Call;
                instruction.operand = replacement;
                gates++;
            }
            else if (replaceComboValues && (instruction.Calls(comboHits) || instruction.Calls(combo2Hits)))
            {
                // Both thresholds collapse to one, so a charged tier always fires whichever branch
                // the method reaches; the branch only decides which of the replaced multipliers is
                // used, and both of those now return the same value.
                instruction.opcode = OpCodes.Call;
                instruction.operand = threshold;
                values++;
            }
            else if (replaceComboValues &&
                     (instruction.Calls(comboMult) || instruction.Calls(combo2Mult) || instruction.Calls(combo2ExtraMult)))
            {
                instruction.opcode = OpCodes.Call;
                instruction.operand = multiplier;
                values++;
            }

            yield return instruction;
        }

        Plugin.Log($"transpiler {__originalMethod.DeclaringType?.Name}.{__originalMethod.Name}: " +
                   $"replaced {gates} IsEquipped call(s), {values} combo value(s)");
    }

    // ---------------------------------------------------------- combo fix

    /// <summary>
    /// Counts one valid hit into this mod's own combo model.
    ///
    /// The game's counter only runs for Hunter_v2 and Hunter_v3, and a fury hit takes its other
    /// branch and never reaches the counter at all. Counting here covers every tier and both
    /// branches; the game's own value is then overwritten with this mod's, so nothing is counted
    /// twice.
    /// </summary>
    private static void NailHitEnemyPostfix(HeroController __instance, HealthManager enemyHealth, HitInstance hitInstance)
    {
        try
        {
            if (!CrestTiers.IsWorn)
            {
                return;
            }

            if (__instance.cState.isMaggoted)
            {
                return;
            }

            // A hit only feeds the combo while it yields silk on an enemy that gives silk.
            if (hitInstance.SilkGeneration == HitSilkGeneration.None)
            {
                return;
            }

            if (enemyHealth == null || enemyHealth.DoNotGiveSilk)
            {
                return;
            }

            ComboStages.RegisterHit();
            StarStep.OnHit(__instance);
            ComboStages.PushMeter(__instance);
        }
        catch (Exception e)
        {
            Plugin.LogError($"NailHitEnemyPostfix: {e.Message}");
        }
    }

    private static void DoSwitchPostfix()
    {
        HunterCrestSetup.InjectText();
    }
}
