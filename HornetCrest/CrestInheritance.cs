using System;
using System.Collections.Generic;
using System.Linq;
using System.Runtime.CompilerServices;
using GlobalSettings;
using HarmonyLib;
using Newtonsoft.Json;
using Newtonsoft.Json.Serialization;

namespace HornetCrest;

internal sealed class InheritanceData
{
    public int Version = 1;
    public List<string> Order = new();
    public List<string> DisabledTools = new();
    public Dictionary<string, List<ToolCrestsData.SlotData>> NativeSlots = new();
    public bool LegacyMigrated;
}

/// <summary>Acquisition order belongs to PlayerData, and travels with native saves/backups.</summary>
internal static class CrestInheritance
{
    private static readonly ConditionalWeakTable<PlayerData, InheritanceData> Records = new();
    internal static readonly string[] Supported = { "Wanderer", "Reaper", "Warrior", "Toolmaster", "Witch", "Spell" };
    internal static HashSet<string>? DiagnosticOwned;
    internal static List<string>? DiagnosticOrder;
    private static PlayerData? _prepared;
    internal static bool Owned(string id) => DiagnosticOwned != null ? DiagnosticOwned.Contains(id) :
        PlayerData.instance?.ToolEquips?.GetData(id).IsUnlocked == true;
    internal static bool Has(string id) => CrestTiers.IsWorn && Owned(id);
    internal static IReadOnlyList<string> Order => DiagnosticOrder ?? (PlayerData.instance == null ? new List<string>() : Get(PlayerData.instance).Order);
    internal static InheritanceData Get(PlayerData p) => Records.GetValue(p, _ => new InheritanceData());

    internal static void Prepare()
    {
        var p = PlayerData.instance;
        if (p == null || p.ToolEquips == null || ReferenceEquals(p, _prepared)) return;
        _prepared = p;
        var data = Get(p);
        // User supplied this legacy save's otherwise unrecoverable Beast -> Witch order.
        // Other old entries have no noncommutative effect; future acquisitions append precisely.
        lock (data)
        foreach (var id in Supported)
            if (Owned(id) && !data.Order.Contains(id)) data.Order.Add(id);
        data.LegacyMigrated = true;
        Plugin.Log("inheritance loaded: " + Describe());
    }

    internal static void Acquired(string id)
    {
        if (!Supported.Contains(id) || PlayerData.instance == null) return;
        var data = Get(PlayerData.instance);
        lock (data) if (!data.Order.Contains(id)) data.Order.Add(id);
        Plugin.Log("inheritance acquired: " + id + " order=" + string.Join(" > ", data.Order));
    }

    internal static float BindSeconds(float hunterSeconds)
    {
        var seconds = hunterSeconds;
        foreach (var id in Order)
        {
            if (!Owned(id)) continue;
            if (id == "Warrior") seconds = .75f;
            else if (id == "Witch") seconds *= .67f;
        }
        return seconds;
    }

    internal static string Describe() => "owned=" + string.Join(",", Supported.Where(Owned)) +
        " order=" + string.Join(">", Order) + $" bindBase={BindSeconds(1.2f):0.0000}s";

    internal static void InstallSave(Harmony harmony)
    {
        harmony.Patch(AccessTools.Method(typeof(SaveDataUtility), "CreateJsonObjects"),
            postfix: new HarmonyMethod(typeof(CrestInheritance), nameof(AttachSaveContract)));
        // Handles a serializer created before the plugin, without replacing its converters.
        AccessTools.Method(typeof(SaveDataUtility), "CreateJsonObjects").Invoke(null, null);
    }

    private static void AttachSaveContract()
    {
        var serializer = (JsonSerializer)AccessTools.Field(typeof(SaveDataUtility), "_serializer").GetValue(null);
        var contract = (JsonObjectContract)serializer.ContractResolver.ResolveContract(typeof(PlayerData));
        lock (contract)
        {
            const string key = "hornetCrestInheritanceV1";
            if (contract.Properties.GetClosestMatchProperty(key) != null) return;
            contract.Properties.Add(new JsonProperty
            {
                PropertyName = key, PropertyType = typeof(InheritanceData), DeclaringType = typeof(PlayerData),
                Readable = true, Writable = true, ValueProvider = new RecordProvider(),
                DefaultValueHandling = DefaultValueHandling.Include, ObjectCreationHandling = ObjectCreationHandling.Replace
            });
        }
    }

    private sealed class RecordProvider : IValueProvider
    {
        public object GetValue(object target)
        {
            var data = Get((PlayerData)target);
            lock (data) return new InheritanceData { Version = data.Version, LegacyMigrated = data.LegacyMigrated,
                Order = new List<string>(data.Order), DisabledTools = new List<string>(data.DisabledTools),
                NativeSlots = data.NativeSlots.ToDictionary(p => p.Key, p => new List<ToolCrestsData.SlotData>(p.Value)) };
        }
        public void SetValue(object target, object? value)
        {
            if (value is not InheritanceData data) return;
            data.NativeSlots ??= new();
            data.Order = (data.Order ?? new List<string>()).Where(Supported.Contains).Distinct().ToList();
            data.DisabledTools = (data.DisabledTools ?? new List<string>()).Where(s => !string.IsNullOrWhiteSpace(s)).Distinct().ToList();
            var p = (PlayerData)target;
            Records.Remove(p);
            Records.Add(p, data);
        }
    }
}
