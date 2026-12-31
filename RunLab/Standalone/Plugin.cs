using System;
using BepInEx;
using BepInEx.Bootstrap;
using BepInEx.Logging;
using HarmonyLib;
using UnityEngine;

namespace HornetCrest;

// Read the equipped vanilla crest only. No inheritance, migration or save hooks.
internal enum CrestTier { None, Blade, Hunt, Weave }

internal static class CrestTiers
{
    internal static CrestTier Current => FromId(PlayerData.instance?.CurrentCrestID);
    internal static CrestTier FromId(string? id) => id switch
    {
        "Hunter" => CrestTier.Blade,
        "Hunter_v2" => CrestTier.Hunt,
        "Hunter_v3" => CrestTier.Weave,
        _ => CrestTier.None
    };
}

[BepInPlugin(Id, "StarWeave", "0.3.1")]
[BepInIncompatibility(FullId)]
public sealed class Plugin : BaseUnityPlugin
{
    private const string Id = "io.github.leiwenz.starweave";
    private const string FullId = "io.github.chenkehan.hornetcrest";
    private const string SharedPatches = FullId + ".star";
    private const string GameVersion = "1.1.33502";
    private static ManualLogSource? _log;
    private bool _active;

    internal static void Log(string text) => _log?.LogInfo(text);
    internal static void LogError(string text) => _log?.LogError(text);

    private void Awake()
    {
        if (Application.version != GameVersion)
        {
            Logger.LogWarning($"StarWeave requires Silksong {GameVersion}. Detected {Application.version}. Skipping.");
            enabled = false;
            return;
        }
        if (Chainloader.PluginInfos.ContainsKey(FullId) || Harmony.HasAnyPatches(SharedPatches))
        {
            Logger.LogWarning("HornetCrest or its StarWeave hooks are already present. Skipping standalone.");
            enabled = false;
            return;
        }
        _log = Logger;
        try
        {
            VfxSettings.Init(Config);
            StarWeaveSystem.Install(Config);
            if (!Harmony.HasAnyPatches(SharedPatches))
                throw new InvalidOperationException("StarWeave hooks did not install.");
            _active = true;
            Log($"StarWeave standalone {Info.Metadata.Version} ready on {Application.version}");
        }
        catch (Exception error)
        {
            LogError("Standalone setup failed: " + error);
            DisableHooks();
        }
    }

    private void Update()
    {
        if (!_active) return;
        try
        {
            VfxSettings.Poll();
            StarWeaveSystem.Tick(HeroController.instance);
        }
        catch (Exception error)
        {
            LogError("Standalone stopped: " + error);
            DisableHooks();
        }
    }

    private void DisableHooks()
    {
        _active = false;
        enabled = false;
        try { StarWeaveSystem.Uninstall(); }
        finally
        {
            _log = null;
        }
    }

    private void OnDestroy()
    {
        if (_active) DisableHooks();
    }
}
