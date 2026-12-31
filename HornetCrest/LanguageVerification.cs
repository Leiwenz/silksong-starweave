using System;
using System.Linq;
using HarmonyLib;
using TeamCherry.Localization;

namespace HornetCrest;

internal static class LanguageVerification
{
    internal static void Run()
    {
        var sheets = Language._currentEntrySheets;
        if (sheets == null || !sheets.TryGetValue("Tools", out var tools))
            throw new InvalidOperationException("Language sheets not ready");
        var keys = new[] { "CREST_HUNTER_NAME", "CREST_HUNTER_DESC", "CREST_HUNTER_UPGRADED_DESC" };
        var originals = keys.ToDictionary(key => key, key => tools.TryGetValue(key, out var value) ? value : null);
        var passed = 0;
        try
        {
            // Model the native language reload replacing all three modified entries, then
            // exercise the exact callback installed on Language.DoSwitch.
            foreach (var key in keys) tools[key] = "native language reload";
            AccessTools.Method(typeof(CrestGatePatches), "DoSwitchPostfix").Invoke(null, null);
            foreach (var key in keys)
            {
                var ok = tools[key] == originals[key] && tools[key] != "native language reload";
                if (ok) passed++;
                Plugin.Log("language " + (ok ? "PASS " : "FAIL ") + key);
            }
            Plugin.Log($"language verification completed: {passed}/3");
        }
        finally
        {
            foreach (var key in keys)
                if (originals[key] == null) tools.Remove(key); else tools[key] = originals[key];
        }
    }
}
