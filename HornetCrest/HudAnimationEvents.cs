using System;

namespace HornetCrest;

internal static class HudAnimationEvents
{
    internal static event Action<PlayerData, int>? Upgraded;
    internal static void NotifyUpgrade(PlayerData player, int tier) => Upgraded?.Invoke(player, tier);
}
