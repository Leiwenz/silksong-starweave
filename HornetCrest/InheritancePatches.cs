using System;
using System.Collections.Generic;
using System.Reflection;
using System.Reflection.Emit;
using GlobalSettings;
using HarmonyLib;
using HutongGames.PlayMaker;
using HutongGames.PlayMaker.Actions;
using UnityEngine;

namespace HornetCrest;

internal static class InheritancePatches
{
    internal static void Install(Harmony harmony)
    {
        CrestInheritance.InstallSave(harmony);
        InnateToolSelection.Install(harmony);
        CrestSlotGates.Install(harmony);
        CrestAbilityNotices.Install(harmony);
        AbilityVfx.Install(harmony);
        harmony.Patch(AccessTools.Method(typeof(HealthManager), "TakeDamage", new[] { typeof(HitInstance) }),
            transpiler: new HarmonyMethod(typeof(InheritancePatches), nameof(ReaperPayoutGate)));
        harmony.Patch(AccessTools.Method(typeof(HeroController), "CanNailCharge"),
            transpiler: new HarmonyMethod(typeof(InheritancePatches), nameof(ChargeUnlock)));
        harmony.Patch(AccessTools.PropertyGetter(typeof(HeroController), "IsWandererLucky"),
            transpiler: new HarmonyMethod(typeof(InheritancePatches), nameof(InheritedGates)));
        harmony.Patch(AccessTools.Method(typeof(HeroShamanRuneEffect), "Refresh"),
            transpiler: new HarmonyMethod(typeof(InheritancePatches), nameof(InheritedGates)));
        harmony.Patch(AccessTools.Method(typeof(HeroController), "IsArchitectCrestEquipped"),
            postfix: new HarmonyMethod(typeof(InheritancePatches), nameof(Architect)));
        harmony.Patch(AccessTools.PropertyGetter(typeof(CheckIfCrestEquipped), "IsTrue"),
            postfix: new HarmonyMethod(typeof(InheritancePatches), nameof(FsmCrestGate)));
        harmony.Patch(AccessTools.Method(typeof(SetFloatValue), "OnEnter"),
            postfix: new HarmonyMethod(typeof(InheritancePatches), nameof(BindDuration)));
        harmony.Patch(AccessTools.Method(typeof(HeroController), "HeroDash"),
            prefix: new HarmonyMethod(typeof(InheritancePatches), nameof(Dash)));
    }

    private static bool Equipped(ToolBase tool) => tool is ToolCrest crest
        ? CrestGatePatches.IsEquippedOrInherited(crest) : tool != null && tool.IsEquipped;

    private static bool ReaperEquipped(string current, string expected) => current == expected ||
        expected == "Reaper" && CrestInheritance.Has("Reaper");
    private static IEnumerable<CodeInstruction> ReaperPayoutGate(IEnumerable<CodeInstruction> instructions)
    {
        var equality = AccessTools.Method(typeof(string), "op_Equality", new[] { typeof(string), typeof(string) });
        var waiting = false; var count = 0;
        foreach (var instruction in instructions)
        {
            if (instruction.opcode == OpCodes.Ldstr && Equals(instruction.operand, "Reaper")) waiting = true;
            else if (waiting && instruction.Calls(equality))
            {
                instruction.operand = AccessTools.Method(typeof(InheritancePatches), nameof(ReaperEquipped));
                waiting = false; count++;
            }
            yield return instruction;
        }
        if (count != 1) throw new InvalidOperationException("Expected one native Reaper payout identity check, got " + count);
        Plugin.Log("inheritance patched actual Reaper bundle payout");
    }

    private static IEnumerable<CodeInstruction> InheritedGates(IEnumerable<CodeInstruction> instructions, MethodBase __originalMethod)
    {
        var native = AccessTools.PropertyGetter(typeof(ToolCrest), "IsEquipped");
        var baseGetter = AccessTools.PropertyGetter(typeof(ToolBase), "IsEquipped");
        var replacement = AccessTools.Method(typeof(InheritancePatches), nameof(Equipped));
        var matches = 0;
        foreach (var instruction in instructions)
        {
            if (instruction.Calls(native) || instruction.Calls(baseGetter))
            { instruction.opcode = OpCodes.Call; instruction.operand = replacement; matches++; }
            yield return instruction;
        }
        if (matches == 0) throw new InvalidOperationException("Missing inherited crest gate in " + __originalMethod.Name);
        Plugin.Log($"inheritance patched {__originalMethod.DeclaringType?.Name}.{__originalMethod.Name}: {matches} gates");
    }

    private static bool CanCharge(PlayerData player) => player.hasChargeSlash || CrestInheritance.Has("Toolmaster");
    private static IEnumerable<CodeInstruction> ChargeUnlock(IEnumerable<CodeInstruction> instructions)
    {
        var field = AccessTools.Field(typeof(PlayerData), "hasChargeSlash");
        foreach (var i in instructions)
        {
            if (i.opcode == OpCodes.Ldfld && Equals(i.operand, field))
            { i.opcode = OpCodes.Call; i.operand = AccessTools.Method(typeof(InheritancePatches), nameof(CanCharge)); }
            yield return i;
        }
    }

    private static void Architect(ref bool __result) => __result |= CrestInheritance.Has("Toolmaster");

    private static void FsmCrestGate(CheckIfCrestEquipped __instance, ref bool __result)
    {
        if (!CrestTiers.IsWorn || HeroController.instance == null ||
            __instance.Owner != HeroController.instance.gameObject) return;
        var id = (__instance.Crest.Value as ToolCrest)?.name;
        var fsm = __instance.Fsm.Name;
        // Only inherit the intended branches. Bind's mutually exclusive Witch/Beast routes
        // would replace normal healing and prevent the remaining effects from stacking.
        if (fsm == "Bind" && (__instance.State.Name == "Can Quick Craft?" ||
            __instance.State.Name == "Quick Craft?") && id == "Toolmaster")
            __result = CrestInheritance.Has("Toolmaster");
        else if (fsm == "Nail Arts")
        {
            if (id == "Toolmaster") __result = CrestInheritance.Has("Toolmaster");
            else if (id == "Wanderer") __result = !CrestInheritance.Has("Toolmaster") && CrestInheritance.Has("Wanderer");
        }
    }

    private static void BindDuration(SetFloatValue __instance)
    {
        if (!CrestTiers.IsWorn || __instance.Owner != HeroController.instance?.gameObject ||
            __instance.Fsm.Name != "Bind" || __instance.floatVariable.Name != "Bind Time") return;
        // Evaluate acquisition order on a fresh base once. Native Quickbind applies its own
        // multiplier afterwards, so it stacks without accumulating every frame.
        __instance.floatVariable.Value = CrestInheritance.BindSeconds(__instance.floatValue.Value);
    }

    private static bool Dash(HeroController __instance, bool startAlreadyDashing)
    {
        if (!CrestInheritance.Has("Spell") || startAlreadyDashing) return true;
        return !InheritedSpellEffects.TryDash(__instance);
    }
}
