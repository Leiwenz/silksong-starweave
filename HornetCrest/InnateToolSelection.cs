using HarmonyLib;

namespace HornetCrest;

/// <summary>Native inventory confirmation toggles inherited tools without adding physical slots.</summary>
internal static class InnateToolSelection
{
    internal static bool Supports(ToolItemType type) => CrestGatePatches.InnateToolEffects &&
        CrestTiers.IsWorn && CrestTiers.GrantsInnateColor(type);

    internal static bool IsDisabled(ToolItem tool) => PlayerData.instance != null &&
        CrestInheritance.Get(PlayerData.instance).DisabledTools.Contains(tool.name);

    internal static void SetEnabled(ToolItem tool, bool enabled)
    {
        var data = CrestInheritance.Get(PlayerData.instance);
        lock (data)
        {
            var disabled = data.DisabledTools;
            if (enabled) disabled.Remove(tool.name);
            else if (!disabled.Contains(tool.name)) disabled.Add(tool.name);
        }
        ToolItemManager.SendEquippedChangedEvent(true);
    }

    internal static void Install(Harmony harmony)
    {
        harmony.Patch(AccessTools.Method(typeof(InventoryItemTool), "DoPress"),
            prefix: new HarmonyMethod(typeof(InnateToolSelection), nameof(Press)));
        harmony.Patch(AccessTools.Method(typeof(InventoryItemToolManager), "CrestHasSlot"),
            postfix: new HarmonyMethod(typeof(InnateToolSelection), nameof(Available)));
    }

    private static void Available(ToolItemType type, ref bool __result) => __result |= Supports(type);

    private static bool Press(InventoryItemTool __instance, ref bool __result)
    {
        var tool = __instance.ItemData;
        if (tool == null || !Supports(tool.Type)) return true;
        var manager = __instance.GetComponentInParent<InventoryItemToolManager>(true);
        if (manager == null || manager.EquipState != InventoryItemToolManager.EquipStates.None) return true;
        __result = false;
        if (!tool.IsUnlockedNotHidden || !manager.CanChangeEquips(tool.Type, InventoryItemToolManager.CanChangeEquipsTypes.Regular,
            msgTextOverride: default))
            return false;
        SetEnabled(tool, IsDisabled(tool));
        manager.RefreshTools(false, false);
        manager.SetDisplay(__instance);
        Plugin.Log($"innate tool selected: {tool.name} enabled={!IsDisabled(tool)}");
        __result = true;
        return false;
    }
}
