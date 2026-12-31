using System.Collections.Generic;
using System.Linq;
using GlobalSettings;
using HarmonyLib;
using UnityEngine;

namespace HornetCrest;

internal static class CrestAbilityNotices
{
    private sealed class Notice
    {
        internal PlayerData Player = null!;
        internal ToolCrest Crest = null!;
        internal float ReadyAt;
    }
    private static readonly List<Notice> Pending = new();
    private static float _nextAt;

    internal static string Description(string id) => id switch
    {
        "Wanderer" => "继承漫游者攻击动作与攻速。\n灵丝充足时获得原版概率暴击。",
        "Reaper" => "继承收割者攻击范围。\n缚丝后获得收割者的灵丝收割效果。",
        "Warrior" => "缚丝后进入野兽狂怒，\n获得原版增伤与攻击回血效果。\n缚丝时间按获得顺序设为 0.75 秒。",
        "Toolmaster" => "继承机械师蓄力攻击。\n解锁随时制物，保留原版资源消耗。",
        "Witch" => "缚丝后获得根须反击与命中回血。\n缚丝时间按获得顺序再缩短 33%。",
        "Spell" => "继承萨满剑气与原版法术增伤。\n缚丝附加灵丝风暴和符文之怒，\n冲刺替换为丝刃冲刺。\n附加法术和替换冲刺不额外耗丝。",
        "Hunter" => "黄色装备效果；中立白槽。\n初始采用猎人攻击。",
        "Hunter_v2" => "新增蓝色装备效果与四档连击。\n白槽新增上方向，共 2 个。",
        "Hunter_v3" => "解锁八档完整连击。\n白槽新增下方向，共 3 个。",
        _ => string.Empty
    };

    internal static string Title(ToolCrest crest) => CrestTiers.FromId(crest.name) != CrestTier.None
        ? "纹章进化：" + crest.DisplayName : "能力继承：" + crest.DisplayName;

    internal static void Install(Harmony harmony)
    {
        harmony.Patch(AccessTools.Method(typeof(ToolCrestUIMsg), "Setup"),
            postfix: new HarmonyMethod(typeof(CrestAbilityNotices), nameof(Setup)));
        harmony.Patch(AccessTools.Method(typeof(CollectableUIMsg), "UpdateDisplay"),
            prefix: new HarmonyMethod(typeof(CrestAbilityNotices), nameof(RestorePickup)));
    }

    private static void RestorePickup(CollectableUIMsg __instance) =>
        __instance.GetComponent<AbilityNoticeLayout>()?.Restore();

    private static void Setup(ToolCrestUIMsg __instance, ToolCrest crest)
    {
        var description = Description(crest.name);
        if (string.IsNullOrEmpty(description)) return;
        if (__instance.descText != null)
        {
            __instance.descText.text = description;
            __instance.descText.enableAutoSizing = true;
            __instance.descText.fontSizeMin = __instance.descText.fontSize * .72f;
            __instance.descText.fontSizeMax = __instance.descText.fontSize;
        }
        if (__instance.equipText != null) __instance.equipText.text = "已获得能力可在猎人形态下叠加生效";
        Pending.RemoveAll(n => n.Player == PlayerData.instance && n.Crest == crest);
    }

    internal static void Acquired(ToolCrest crest)
    {
        if (crest.name == "Hunter" || string.IsNullOrEmpty(Description(crest.name))) return;
        if (Pending.Any(n => n.Player == PlayerData.instance && n.Crest == crest)) return;
        Pending.Add(new Notice { Player = PlayerData.instance, Crest = crest, ReadyAt = Time.unscaledTime + 2f });
    }

    internal static CollectableUIMsg? Preview(ToolCrest crest)
    {
        var message = CollectableUIMsg.Spawn(new UIMsgDisplay
        {
            Name = Title(crest) + "\n" + Description(crest.name),
            Icon = crest.CrestSprite, IconScale = .3f, RepresentingObject = crest
        }, replacing: (UIMsgPopupBaseBase?)null, forceReplacingEffect: false);
        if (message != null)
        {
            var layout = message.GetComponent<AbilityNoticeLayout>() ?? message.gameObject.AddComponent<AbilityNoticeLayout>();
            layout.Capture(message);
            message.waitTime = 8f;
            // Native pickup messages strip newlines; these ability summaries need a bounded,
            // multiline text area while retaining the original icon, font and fade animation.
            message.nameText.text = Title(crest) + "\n" + Description(crest.name);
            message.nameText.rectTransform.sizeDelta = new Vector2(12f, 4.5f);
            message.nameText.enableWordWrapping = true;
            message.nameText.enableAutoSizing = true;
            message.nameText.fontSizeMin = message.nameText.fontSize * .7f;
            message.nameText.fontSizeMax = message.nameText.fontSize;
            message.layoutGroup.ForceUpdateLayoutNoCanvas();
        }
        return message;
    }

    internal static void Tick()
    {
        Pending.RemoveAll(n => n.Player != PlayerData.instance || n.Crest == null);
        if (Pending.Count == 0 || Time.unscaledTime < _nextAt || Time.unscaledTime < Pending[0].ReadyAt) return;
        var hero = HeroController.instance;
        if (hero == null || !hero.isGameplayScene || !HudCanvas.IsVisible || GameManager.instance.isPaused ||
            CollectableItemPickup.IsPickupPaused || hero.controlReqlinquished || hero.cState.dead || Time.timeScale <= 0f) return;
        if (Preview(Pending[0].Crest) == null) return;
        Pending.RemoveAt(0);
        _nextAt = Time.unscaledTime + 8.7f;
    }
}

/// <summary>Return pooled pickup messages to their normal layout before reuse.</summary>
internal sealed class AbilityNoticeLayout : MonoBehaviour
{
    private CollectableUIMsg? _message;
    private Vector2 _size;
    private float _font, _min, _max, _wait;
    private bool _wrap, _auto;
    internal void Capture(CollectableUIMsg message)
    {
        Restore();
        _message = message;
        var text = message.nameText;
        _size = text.rectTransform.sizeDelta;
        _font = text.fontSize; _min = text.fontSizeMin; _max = text.fontSizeMax;
        _wrap = text.enableWordWrapping; _auto = text.enableAutoSizing; _wait = message.waitTime;
    }
    internal void Restore()
    {
        if (_message == null) return;
        var text = _message.nameText;
        text.rectTransform.sizeDelta = _size;
        text.enableWordWrapping = _wrap; text.enableAutoSizing = _auto;
        text.fontSize = _font; text.fontSizeMin = _min; text.fontSizeMax = _max;
        _message.waitTime = _wait;
        _message = null;
    }
    private void OnDisable() => Restore();
}
