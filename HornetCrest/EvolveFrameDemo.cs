using System;
using System.Collections;
using System.Collections.Generic;
using UnityEngine;
using UnityEngine.InputSystem;

namespace HornetCrest;

/// <summary>
/// Demo rig for the game's "HUD Frame Evolve" outer frame - the rings that open around the silk
/// spool during the Silk Mother's execution sequence.
///
/// The real object (Bind Orb/Evolved) sits under a HudCamera branch the game force-closes outside
/// that cutscene, so its controller never instantiates. Cloning it onto the spool - a node that is
/// always live - gives a working Animator that drives the very same artwork, which is what this
/// component does. Nothing is reimplemented: the clips, sprites and states are the game's own.
///
/// Keys: F8 plays the full 1..12 opening, F9 toggles the finished frame on and off.
/// </summary>
internal sealed class EvolveFrameDemo : MonoBehaviour
{
    private const int StageCount = 12;

    private GameObject? _source;
    private GameObject? _clone;
    private Animator? _animator;
    private float[] _durations = new float[StageCount + 1];

    private bool _playing;
    private int _stage;
    private float _stageElapsed;
    private bool _announced;
    private bool _autoScheduled;
    /// <summary>Playback speed for the whole sequence; 1 is the game's own timing.</summary>
    private float _speed = 1f;

    private static EvolveFrameDemo? _instance;

    /// <summary>Play the sequence once automatically shortly after the hero appears.</summary>
    internal bool AutoPlay { get; set; } = true;

    /// <summary>Play the sequence on every bind. This is the trigger the player already has.</summary>
    internal bool PlayOnBind { get; set; } = true;

    /// <summary>
    /// Keep the Evolve object's own "Fake Health" counter. Off by default: that counter belongs to
    /// the Silk Mother cutscene, where it stands in for the health row, and over a live HUD it just
    /// paints a second, differently patterned mask among the player's own.
    /// </summary>
    internal bool IncludeFakeHealth { get; set; }

    /// <summary>
    /// Playback speed for the whole sequence; 1 is the game's own timing. Kept in the plugin config
    /// so the value the player tunes survives a restart.
    /// </summary>
    internal float Speed
    {
        get => _speed;
        set
        {
            _speed = Mathf.Clamp(value, 0.05f, 8f);
            SaveSpeed?.Invoke(_speed);
        }
    }

    /// <summary>Set by the plugin so a speed change is written back to the config file.</summary>
    internal static Action<float>? SaveSpeed;

    /// <summary>Set by the plugin to push the configured defaults in.</summary>
    internal void Configure(float speed, bool playOnBind, bool autoPlay, bool includeFakeHealth)
    {
        _speed = Mathf.Clamp(speed, 0.05f, 8f);
        PlayOnBind = playOnBind;
        AutoPlay = autoPlay;
        IncludeFakeHealth = includeFakeHealth;
    }

    private void Awake()
    {
        _instance = this;
    }

    private void OnDestroy()
    {
        if (_instance == this)
        {
            _instance = null;
        }
    }

    /// <summary>
    /// Called from the BindCompleted patch. Binding is the one input this crest always receives -
    /// no hotkey, no window focus and no file channel needed - which makes it the honest way to
    /// show what a triggered Evolve frame would feel like.
    /// </summary>
    internal static void NotifyBound()
    {
        var demo = _instance;
        if (demo == null || !demo.PlayOnBind)
        {
            return;
        }

        Plugin.Log("evodemo: bind completed, playing the Evolve frame");
        demo.Play();
    }

    /// <summary>
    /// Plays the sequence once, unprompted, a few seconds after the hero shows up. The demo has to
    /// be visible even if the hotkeys never reach the plugin (a window that is not focused receives
    /// no key events at all), so this is the trigger that cannot fail.
    /// </summary>
    internal void ScheduleAutoDemo()
    {
        if (_autoScheduled)
        {
            return;
        }

        _autoScheduled = true;
        StartCoroutine(AutoDemo());
    }

    private IEnumerator AutoDemo()
    {
        Plugin.Log("evodemo: auto demo armed, playing in 5s");
        yield return new WaitForSecondsRealtime(5f);

        if (!AutoPlay)
        {
            Plugin.Log("evodemo: auto demo cancelled (AutoPlay off)");
            yield break;
        }

        Play();
    }

    private void Update()
    {
        if (!_announced)
        {
            _announced = true;
            Plugin.Log($"evodemo: hotkey listener live (F8 play, F9 toggle) legacyInput={LegacyInputAvailable()}");
        }

        if (HotkeyPressed(KeyCode.F8))
        {
            Plugin.Log("evodemo: F8 pressed");
            Play();
        }

        if (HotkeyPressed(KeyCode.F9))
        {
            Plugin.Log("evodemo: F9 pressed");
            TogglePermanent();
        }

        if (!_playing || _animator == null)
        {
            return;
        }

        _stageElapsed += Time.unscaledDeltaTime * Mathf.Max(0.01f, Speed);
        var duration = _stage <= StageCount ? _durations[_stage] : 0.3f;
        if (_stageElapsed < duration && _stage <= StageCount)
        {
            return;
        }

        _stageElapsed = 0f;
        _stage++;
        if (_stage > StageCount)
        {
            End();
            return;
        }

        _animator.Play($"Evolve {_stage}", 0, 0f);
    }

    private static bool LegacyInputAvailable()
    {        try
        {
            _ = Input.anyKey;
            return true;
        }
        catch (System.Exception)
        {
            return false;
        }
    }

    /// <summary>
    /// Reads a hotkey through the legacy Input Manager. This build does not have the new Input
    /// System backend active - touching Keyboard.current there throws, and it never reports a press
    /// (evokeys measured that) - while UnityEngine.Input answers normally, so that is the API used.
    /// The new system is still consulted as a guarded fallback in case a future build flips over.
    /// </summary>
    private static bool HotkeyPressed(KeyCode key)
    {
        try
        {
            if (Input.GetKeyDown(key))
            {
                return true;
            }
        }
        catch (System.Exception)
        {
            // Legacy input disabled in this build; fall through to the new Input System.
        }

        try
        {
            var keyboard = Keyboard.current;
            if (keyboard == null)
            {
                return false;
            }

            var newKey = key switch
            {
                KeyCode.F8 => Key.F8,
                KeyCode.F9 => Key.F9,
                _ => Key.None,
            };
            var control = newKey == Key.None ? null : keyboard[newKey];
            return control != null && control.wasPressedThisFrame;
        }
        catch (System.Exception)
        {
            return false;
        }
    }

    /// <summary>True while the opening sequence is still running.</summary>
    internal bool IsPlaying => _playing;

    /// <summary>Total length of the sequence at the current speed, in seconds.</summary>
    internal float CurrentDuration => TotalSeconds() / Mathf.Max(0.01f, Speed);

    /// <summary>Spawns a clone and opens the frame stage by stage.</summary>
    internal void Play()
    {
        if (!EnsureClone(out var note))
        {
            Plugin.Log($"evodemo: cannot play - {note}");
            return;
        }

        _playing = true;
        _stage = 1;
        _stageElapsed = 0f;

        // The Animator has to run at the same rate the stage timer does. Scaling only the timer, as
        // an earlier version did, advances to the next stage before the current clip has finished -
        // at 1.5x each stage was cut off after two thirds of its motion. Setting both means the
        // sequence is a true speed change and every stage plays in full.
        _animator!.speed = Mathf.Max(0.01f, Speed);
        _animator.Play("Evolve 1", 0, 0f);

        Plugin.Log($"evodemo: playing Evolve 1..{StageCount} at speed {Speed:0.##} " +
                   $"(total {TotalSeconds() / Mathf.Max(0.01f, Speed):0.0}s) {note}");
    }

    /// <summary>Keeps the finished frame up (or takes it down again).</summary>
    internal void TogglePermanent()
    {
        if (_clone != null && !_playing)
        {
            Plugin.Log("evodemo: finished frame off");
            Destroy(_clone);
            _clone = null;
            _animator = null;
            return;
        }

        if (!EnsureClone(out var note))
        {
            Plugin.Log($"evodemo: cannot show the frame - {note}");
            return;
        }

        _playing = false;
        _animator!.Play($"Evolve {StageCount}", 0, 0f);
        Plugin.Log($"evodemo: finished frame on ({note})");
    }

    /// <summary>Removes the clone and stops playback.</summary>
    internal void Stop()
    {
        _playing = false;
        if (_clone != null)
        {
            Destroy(_clone);
        }

        _clone = null;
        _animator = null;
        Plugin.Log("evodemo: stopped and removed");
    }

    /// <summary>Jumps straight to one stage, for looking at a single frame.</summary>
    internal void ShowStage(int stage)
    {
        if (!EnsureClone(out var note))
        {
            Plugin.Log($"evodemo: cannot show stage {stage} - {note}");
            return;
        }

        _playing = false;
        _stage = Mathf.Clamp(stage, 1, StageCount);
        _animator!.Play($"Evolve {_stage}", 0, 0f);
        Plugin.Log($"evodemo: showing stage {_stage} ({note})");
    }

    internal string Describe()
    {
        var state = _clone == null ? "idle (no clone)" : $"clone present playing={_playing} stage={_stage}";
        var info = _clone == null ? string.Empty : " " + EvolveProbe.DescribeAnimator(_clone);
        return $"evodemo: {state} AutoPlay={AutoPlay} PlayOnBind={PlayOnBind} " +
               $"IncludeFakeHealth={IncludeFakeHealth} Speed={Speed:0.##} " +
               $"legacyInput={LegacyInputAvailable()}{info}";
    }

    /// <summary>Sets the playback speed. The Animator is retimed too, so a change mid-play stays
    /// consistent rather than leaving the clips at the old rate.</summary>
    internal void SetSpeed(float speed)
    {
        Speed = Mathf.Clamp(speed, 0.05f, 8f);
        if (_animator != null)
        {
            _animator.speed = Speed;
        }

        Plugin.Log($"evodemo: speed set to {Speed:0.##} (total {(TotalSeconds() / Speed):0.0}s)");
    }

    private float TotalSeconds()
    {
        var total = 0f;
        for (var i = 1; i <= StageCount; i++)
        {
            total += _durations[i];
        }

        return total;
    }

    private void End()
    {
        _playing = false;
        Stop();
        Plugin.Log("evodemo: sequence finished, clone removed");
    }

    /// <summary>
    /// Builds (or rebuilds) the clone under the spool. The camera shake and audio components are
    /// dropped because this is a HUD preview: each clip fires AverageShakeQuick, and the twelve
    /// audio sources would otherwise pile up.
    /// </summary>
    private bool EnsureClone(out string note)
    {
        if (_clone != null)
        {
            note = "reusing clone";
            return true;
        }

        var clone = EvolveProbe.MakeClone(out note, IncludeFakeHealth);
        if (clone == null)
        {
            return false;
        }

        _clone = clone;
        _animator = clone.GetComponent<Animator>();
        if (_animator == null)
        {
            note += " | clone has no Animator";
            Destroy(clone);
            _clone = null;
            return false;
        }

        ReadDurations();

        var frame = UnityEngine.Object.FindObjectOfType<BindOrbHudFrame>();
        if (frame != null)
        {
            var frameRenderer = frame.GetComponent<Renderer>();
            var cloneRenderer = clone.GetComponentInChildren<SpriteRenderer>();
            note += $" | sort frame={(frameRenderer == null ? "<none>" : $"{frameRenderer.sortingLayerName}:{frameRenderer.sortingOrder}")}" +
                    $" clone={(cloneRenderer == null ? "<none>" : $"{cloneRenderer.sortingLayerName}:{cloneRenderer.sortingOrder}")}";
        }

        return true;
    }

    /// <summary>
    /// Makes the clone silent. An AudioSource cannot be destroyed while AudioSourceGamePause still
    /// requires it (Unity refuses and logs an error every frame), so the dependent component goes
    /// first and any source that survives is simply muted.
    /// </summary>
    private static void SilenceAudio(GameObject clone)
    {
        foreach (var pause in clone.GetComponentsInChildren<AudioSourceGamePause>(true))
        {
            Destroy(pause);
        }

        foreach (var source in clone.GetComponentsInChildren<AudioSource>(true))
        {
            source.playOnAwake = false;
            source.Stop();
            source.volume = 0f;
            source.mute = true;
        }
    }

    /// <summary>
    /// Clip lengths come from the controller, because GetCurrentAnimatorStateInfo reports an
    /// infinite length for a state that loops.
    /// </summary>
    private void ReadDurations()
    {
        _durations = new float[StageCount + 1];
        var controller = _animator == null ? null : _animator.runtimeAnimatorController;
        if (controller == null)
        {
            for (var i = 1; i <= StageCount; i++)
            {
                _durations[i] = 0.4f;
            }

            return;
        }

        var byName = new Dictionary<string, float>();
        foreach (var clip in controller.animationClips)
        {
            if (clip != null)
            {
                byName[clip.name] = clip.length;
            }
        }

        var parts = new List<string>();
        for (var i = 1; i <= StageCount; i++)
        {
            var name = $"HUD Frame Evolve {i}";
            _durations[i] = byName.TryGetValue(name, out var length) ? length : 0.4f;
            parts.Add($"{i}:{_durations[i]:0.###}");
        }

        Plugin.Log($"evodemo: clip lengths (s) {string.Join(" ", parts)}");
    }
}
