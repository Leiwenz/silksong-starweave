using System;
using BepInEx.Configuration;
using HarmonyLib;
using UnityEngine;

namespace HornetCrest;

/// <summary>Lifecycle for the combat extension. Movement stays under the game's own controls.</summary>
internal static class StarWeaveSystem
{
    private const string Id = "io.github.chenkehan.hornetcrest.star";
    private static ConfigEntry<bool>? _enabled;
    private static ConfigEntry<KeyCode>? _toggle;
    private static bool _ready;
    internal static void Install(ConfigFile file)
    {
        if (_ready) return;
        try
        {
            _enabled = file.Bind("StarWeave","Enabled",true,"织星攻防总开关。保留原纹章成长和已有技能，移动方式完全沿用游戏。");
            _toggle = file.Bind("StarWeave","ToggleKey",KeyCode.F7,"开关织星梭针、星结、齐射和护盾。");
            StarCombat.Install(new Harmony(Id),file);
            _ready=true;
            Plugin.Log($"star weave enabled={_enabled.Value}, native movement");
        }
        catch(Exception e)
        {
            Harmony.UnpatchID(Id);
            Plugin.LogError("star combat install failed, retaining base crest: "+e);
        }
    }

    internal static void Tick(HeroController? hero)
    {
        if (!_ready) return;
        if (_toggle!=null && _toggle.Value!=KeyCode.None && Application.isFocused && Input.GetKeyDown(_toggle.Value))
        {
            _enabled!.Value=!_enabled.Value;
            VfxSettings.Notify(_enabled.Value ? "织星  ·  开启" : "织星  ·  关闭");
        }
        StarCombat.Tick(hero,_enabled!.Value);
    }

    internal static string Describe() => StarCombat.Describe();

    internal static void Uninstall()
    {
        if (!_ready) return;
        _ready=false;
        StarCombat.Clear();
        Harmony.UnpatchID(Id);
    }
}
