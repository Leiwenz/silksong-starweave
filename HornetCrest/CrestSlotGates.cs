using HarmonyLib;

namespace HornetCrest;

internal static class CrestSlotGates
{
    internal static bool IsTierLocked(InventoryToolCrestSlot slot)
    {
        var crest = slot.Crest?.CrestData;
        var tier = crest == null ? CrestTier.None : CrestTiers.FromId(crest.name);
        return tier != CrestTier.None && slot.Type == ToolItemType.Skill &&
            (slot.SlotIndex == 3 && tier < CrestTier.Hunt || slot.SlotIndex == 5 && tier < CrestTier.Weave);
    }
    internal static void Install(Harmony harmony)
    {
        harmony.Patch(AccessTools.PropertyGetter(typeof(InventoryToolCrestSlot), "IsLocked"),
            postfix: new HarmonyMethod(typeof(CrestSlotGates), nameof(Locked)));
        harmony.Patch(AccessTools.Method(typeof(InventoryToolCrestSlot), "Submit"),
            prefix: new HarmonyMethod(typeof(CrestSlotGates), nameof(Submit)));
    }
    private static void Locked(InventoryToolCrestSlot __instance, ref bool __result)
    { if (IsTierLocked(__instance)) __result = true; }
    private static bool Submit(InventoryToolCrestSlot __instance, ref bool __result)
    {
        if (!IsTierLocked(__instance)) return true;
        __result = false;
        return false;
    }
}
