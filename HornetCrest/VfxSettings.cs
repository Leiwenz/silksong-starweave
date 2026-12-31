using BepInEx.Configuration;
using UnityEngine;

namespace HornetCrest;

internal enum VisualMode { Soft, Original, Low }

internal static class VfxSettings
{
    private static ConfigEntry<VisualMode>? _mode;
    private static ConfigEntry<KeyCode>? _key;
    private static VisualMode? _test;
    private static VfxNotice? _notice;
    internal static VisualMode Mode => _test ?? _mode?.Value ?? VisualMode.Soft;
    internal static void Preview(VisualMode? value) => _test = value;

    internal static void Init(ConfigFile file)
    {
        _mode = file.Bind("Visuals", "Mode", VisualMode.Soft,
            "Soft = 柔光，Original = 原版特效，Low = 低刺激。只改变大黄蜂纹章的视觉效果。");
        _key = file.Bind("Visuals", "CycleKey", KeyCode.F6, "切换特效模式，设为 None 可关闭快捷键。");
        Plugin.Log($"visuals: {Mode} key={_key.Value}");
    }

    internal static void Poll()
    {
        if (_test.HasValue || _key == null || _key.Value == KeyCode.None || !Application.isFocused) return;
        if (Input.GetKeyDown(_key.Value)) Cycle();
    }

    internal static void Cycle()
    {
        if (_mode == null) return;
        _mode.Value = Mode switch { VisualMode.Soft => VisualMode.Original, VisualMode.Original => VisualMode.Low, _ => VisualMode.Soft };
        Plugin.Log($"visuals switched: {Mode}");
        Notify("纹章特效  ·  " + (Mode switch { VisualMode.Original => "原版", VisualMode.Low => "低刺激", _ => "柔光" }));
    }

    internal static void Notify(string text)
    {
        if (_notice == null)
        {
            var obj = new GameObject("HornetCrest Visual Notice");
            Object.DontDestroyOnLoad(obj);
            _notice = obj.AddComponent<VfxNotice>();
        }
        _notice.Show(text);
    }
}

internal sealed class VfxNotice : MonoBehaviour
{
    private GUIStyle? _style;
    private Font? _font;
    private float _until;
    private string _text = "";
    internal void Show(string text)
    {
        _text = text;
        _until = Time.unscaledTime + 1.6f;
        enabled = true;
    }
    private void OnGUI()
    {
        if (Time.unscaledTime >= _until) { enabled = false; return; }
        if (Event.current.type != EventType.Repaint) return;
        if (_style == null)
        {
            _font = Font.CreateDynamicFontFromOSFont(new[]{"Microsoft YaHei","SimHei","Arial"},24);
            _style = new GUIStyle(GUI.skin.box){ alignment=TextAnchor.MiddleCenter, font=_font };
            _style.normal.textColor = Color.white;
        }
        var scale = Mathf.Clamp(Screen.height/1080f, .75f, 2f);
        _style.fontSize = Mathf.RoundToInt(21*scale);
        var saved = GUI.color;
        GUI.color = new Color(1,1,1,Mathf.Clamp01((_until-Time.unscaledTime)*4));
        GUI.Box(new Rect(Screen.width-265*scale,32*scale,235*scale,53*scale),_text,_style);
        GUI.color = saved;
    }
    private void OnDestroy(){ if(_font!=null) Destroy(_font); }
}
