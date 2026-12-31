using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text;
using BepInEx;
using GlobalSettings;
using TeamCherry.Localization;
using UnityEngine;

namespace HornetCrest;

/// <summary>
/// Entry point. Installs the gate patches, builds the "大黄蜂" crest once a save is loaded, keeps
/// the Reaper attack reach applied while that crest is equipped, and exposes a small file-based
/// command channel plus a data dump (synthetic keyboard input never reaches the game, so the
/// channel is how this build is driven and verified).
/// </summary>
[BepInAutoPlugin(id: "io.github.chenkehan.hornetcrest")]
public partial class HornetCrestPlugin : BaseUnityPlugin
{
    private static readonly string CommandPath = Path.Combine(Plugin.DumpDir, "command.txt");

    /// <summary>How the down attacks inherit the Reaper reach (see <see cref="DownAttackMode"/>).</summary>
    internal static DownAttackMode DownRange;

    /// <summary>Stretch each slash sprite so its drawn size covers the transferred hitbox.</summary>
    internal static bool MatchVisualToHitbox = true;

    /// <summary>Give the swings the Shaman's forward travel, turning them into flying waves.</summary>
    internal static bool ShamanSwordQi = true;

    /// <summary>Multiplier on the Shaman's travel distance. 0 keeps the attack at the Reaper's reach.</summary>
    internal static float SwordQiTravelScale;

    private bool _patchesInstalled;
    private bool _menuDumped;
    private bool _gameplayDumped;
    private int _lastHeroId = -1;
    private float _nextPoll;
    private float _nextInnateRestock;
    private float _nextConfigNudge;
    private int _configNudges;
    private bool _configGaveUp;

    /// <summary>How many times the stale hero config may be nudged before the mod gives up.</summary>
    private const int MaxConfigNudges = 5;

    /// <summary>
    /// The hero config the worn tier should be running. It comes from the crest object itself rather
    /// than being assumed, so a tier that failed to resolve shows up as stale instead of being
    /// compared against the wrong target.
    /// </summary>
    private static HeroControllerConfig? OurHeroConfig =>
        HunterCrestSetup.CrestFor(CrestTiers.Current)?.HeroConfig;

    private bool _setupApplied;
    private ToolCrest? _configuredCrest;
    private PlayerData? _migratedFor;
    private CrestTier _lastTier = CrestTier.None;
    private string _lastCommand = string.Empty;
    private EvolveFrameDemo? _evolveDemo;
    private float _evolveSpeed = 1.5f;

    /// <summary>The F8/F9 demo rig for the Evolve outer frame, created on first use.</summary>
    private EvolveFrameDemo EvolveDemo => _evolveDemo ??= gameObject.AddComponent<EvolveFrameDemo>();

    private HunterHudRig? _hudRig;

    /// <summary>The three-layer HUD rig, created on first use.</summary>
    private HunterHudRig HudRig => _hudRig ??= gameObject.AddComponent<HunterHudRig>();

    private System.Collections.IEnumerator VerifyHud()
    {
        var frame = UnityEngine.Object.FindObjectOfType<BindOrbHudFrame>();
        if (frame == null || HeroController.instance == null) yield break;
        var fade = frame.GetComponent<TeamCherry.NestedFadeGroup.NestedFadeGroupBase>();
        var frameSprite = frame.GetComponent<tk2dBaseSprite>();
        var savedColor = frameSprite.color;
        var savedAlpha = fade == null ? 1f : fade.AlphaSelf;
        frame.Disappeared();
        yield return new WaitForEndOfFrame();
        Plugin.Log("hud verify hidden: " + HudRig.Describe());
        frame.AlreadyAppeared();
        if (fade != null) fade.AlphaSelf = 0.25f;
        else frameSprite.color = new Color(savedColor.r, savedColor.g, savedColor.b, 0.25f);
        yield return new WaitForEndOfFrame();
        Plugin.Log("hud verify fade: " + HudRig.Describe());
        if (fade != null) fade.AlphaSelf = savedAlpha;
        else frameSprite.color = savedColor;
        yield return new WaitForEndOfFrame();
        var orbAnimator = frame.transform.Find("Orb")?.GetComponent<tk2dSpriteAnimator>();
        if (orbAnimator != null)
        {
            HudRig.FollowEntranceForVerification();
            orbAnimator.Play("Bind Orb Up");
            for (var i = 0; i < 8; i++)
            {
                yield return new WaitForSecondsRealtime(0.025f);
                Plugin.Log("hud verify orb: " + HudRig.Describe());
            }
        }
        frame.Disappeared();
        yield return new WaitForEndOfFrame();
        frame.FirstAppear();
        for (var i = 0; i < 12; i++)
        {
            yield return new WaitForSecondsRealtime(0.08f);
            Plugin.Log("hud verify appear: " + HudRig.Describe());
        }
        ComboStages.Clear();
        for (var i = 0; i < 6; i++) ComboStages.RegisterHit();
        for (var i = 0; i < 5; i++)
        {
            yield return new WaitForSecondsRealtime(0.08f);
            Plugin.Log("hud verify growing: " + HudRig.Describe());
        }
        for (var i = 0; i < 42; i++) ComboStages.RegisterHit();
        yield return new WaitForSecondsRealtime(1.4f);
        Plugin.Log("hud verify full: " + HudRig.Describe());
        Plugin.Log(HunterHudRig.Capture());
        System.IO.File.Copy(System.IO.Path.Combine(Plugin.ShotDir, "codex-hud-capture.png"),
            System.IO.Path.Combine(Plugin.ShotDir, "codex-hud-eight.png"), true);
        HeroController.instance.ResetHunterUpgCrestState();
        yield return new WaitForEndOfFrame();
        Plugin.Log("hud verify damage: " + ComboStages.Describe() + " | " + HudRig.Describe());
        yield return new WaitForSecondsRealtime(0.6f);
        Plugin.Log(HunterHudRig.Capture());
        System.IO.File.Copy(System.IO.Path.Combine(Plugin.ShotDir, "codex-hud-capture.png"),
            System.IO.Path.Combine(Plugin.ShotDir, "codex-hud-seven.png"), true);
        ComboStages.Clear();
        ComboStages.PushMeter(HeroController.instance);
    }

    private bool _verifyingAnimations;
    private System.Collections.IEnumerator VerifyAnimations()
    {
        if (_verifyingAnimations || !CrestTiers.IsWorn) yield break;
        _verifyingAnimations = true;
        var oldStage = ComboStages.Stage;
        var oldProgress = ComboStages.Progress;
        var oldScale = Time.timeScale;
        var frame = UnityEngine.Object.FindObjectOfType<BindOrbHudFrame>();
        var oldActive = frame != null && (bool)HarmonyLib.AccessTools.Field(typeof(BindOrbHudFrame), "isActive").GetValue(frame);
        var dir = Path.Combine(Plugin.ShotDir, "animation-check");
        Directory.CreateDirectory(dir);
        void Capture(string name)
        {
            HunterHudRig.Capture();
            File.Copy(Path.Combine(Plugin.ShotDir, "codex-hud-capture.png"), Path.Combine(dir, name + ".png"), true);
        }
        try
        {
            ComboStages.Clear();
            yield return new WaitForSecondsRealtime(.15f);
            for (var tier = 1; tier <= ComboStages.Cap; tier++)
            {
                for (var h = 0; h < ComboStages.HitsPerTier; h++) ComboStages.RegisterHit();
                for (var f = 0; f < 6; f++)
                {
                    yield return new WaitForSecondsRealtime(.09f);
                    Capture($"growth-{tier:00}-{f:00}");
                }
            }
            yield return new WaitForSecondsRealtime(.5f);
            Capture("full");
            HeroController.instance.ResetHunterUpgCrestState();
            for (var f = 0; f < 14; f++)
            {
                if (f == 2 || f == 4) HeroController.instance.ResetHunterUpgCrestState();
                yield return new WaitForSecondsRealtime(.06f);
                Capture($"shatter-{f:00}");
                Plugin.Log("animation check shatter: " + HudRig.Describe());
            }
            ComboStages.Clear();
            yield return new WaitForEndOfFrame();
            Plugin.Log("animation check reset: " + HudRig.Describe());
            for (var tier = 1; tier < 3; tier++)
            {
                HudRig.PreviewEvolution(tier, tier + 1);
                for (var f = 0; f < 31; f++)
                {
                    yield return new WaitForSecondsRealtime(.1f);
                    Capture($"evolution-{tier}-{f:00}");
                }
                Plugin.Log("animation check evolution: " + HudRig.Describe());
            }
            HudRig.PreviewEvolution(1, 3);
            yield return new WaitForSecondsRealtime(.2f);
            Time.timeScale = 0f;
            Plugin.Log("animation check pause before: " + HudRig.Describe());
            yield return new WaitForSecondsRealtime(.3f);
            Plugin.Log("animation check pause after: " + HudRig.Describe());
            Time.timeScale = oldScale;
            if (frame != null)
            {
                frame.Disappeared();
                yield return new WaitForEndOfFrame();
                Plugin.Log("animation check hidden before: " + HudRig.Describe());
                yield return new WaitForSecondsRealtime(.3f);
                Plugin.Log("animation check hidden after: " + HudRig.Describe());
                frame.AlreadyAppeared();
            }
            HudRig.EndPreview();
            Plugin.Log("animation check completed: " + dir);
        }
        finally
        {
            Time.timeScale = oldScale;
            HudRig.EndPreview();
            ComboStages.RestoreDiagnosticState(oldStage, oldProgress);
            if (frame != null && !oldActive) frame.Disappeared();
            _verifyingAnimations = false;
        }
    }

    private System.Collections.IEnumerator VerifyNativeTools()
    {
        foreach (var tool in ToolItemManager.GetAllTools().Where(t => t != null && CrestGatePatches.UsesNativeCharges(t)))
        {
            var original = tool.SavedData;
            Plugin.Log($"native tool before: {tool.name} type={tool.Type} owned={tool.IsUnlocked} " +
                $"eq={tool.IsEquipped} hud={tool.IsEquippedHud} uses={original.AmountLeft} " +
                $"auto={tool.IsAutoReplenished()} resource={tool.ReplenishResource} usage={tool.ReplenishUsage}");
            if (!tool.IsUnlocked) continue;
            try
            {
                if (original.AmountLeft > 0 && tool.BaseStorageAmount > 0)
                {
                    tool.CustomUsage(1);
                    Plugin.Log($"native tool consumed: {tool.name} {original.AmountLeft}->{tool.SavedData.AmountLeft}");
                }
                var data = original;
                data.AmountLeft = 0;
                tool.SavedData = data;
                CrestGatePatches.MaintainInnateTools();
                yield return new WaitForSecondsRealtime(1.2f);
                var queued = CrestGatePatches.ReplenishmentTools(new List<ToolItem>()).Contains(tool);
                Plugin.Log($"native tool empty: {tool.name} uses={tool.SavedData.AmountLeft} " +
                    $"refillQueued={queued} eq={tool.IsEquipped} hud={tool.IsEquippedHud}");
                ToolItemManager.TryReplenishTools(false, ToolItemManager.ReplenishMethod.BenchSilent);
                Plugin.Log($"native tool dry refill: {tool.name} uses={tool.SavedData.AmountLeft}");
            }
            finally { tool.SavedData = original; }
            Plugin.Log($"native tool restored: {tool.name} uses={tool.SavedData.AmountLeft}");
        }
    }

    private void Awake()
    {
        VfxSettings.Init(Config);
        Plugin.DiagnosticsEnabled = Config.Bind("Diagnostics", "Enabled", false,
            "Enable developer commands, captures and debug hotkeys. Keep disabled for normal play.").Value;

        DownRange = Config.Bind(
            "Range",
            "DownAttackRange",
            DownAttackMode.ClampedToBelow,
            "How the down attacks inherit the Reaper reach. The Reaper's downward move is a dive whose "
            + "hitbox wraps around her body: Off keeps the Wanderer's own down-slash, ClampedToBelow "
            + "takes the Reaper shape but flattens everything above Hornet, RawDive uses it verbatim.").Value;

        MatchVisualToHitbox = Config.Bind(
            "Range",
            "MatchVisualToHitbox",
            true,
            "Stretch each slash sprite so what you see matches the transferred hitbox. Turn off to keep "
            + "the Wanderer's sprite proportions and let the hitbox reach further than the visuals.").Value;

        ShamanSwordQi = Config.Bind(
            "Range",
            "ShamanSwordQi",
            true,
            "Give the swings the Shaman's forward travel so they fly out like energy waves.").Value;

        SwordQiTravelScale = Config.Bind(
            "Range",
            "SwordQiTravelScale",
            0f,
            "Multiplier on the wave's travel distance. 0 (default) keeps the attack at the Reaper's own "
            + "reach, which is what this crest is specified as; raise it to let the swing fly further.").Value;

        // The Evolve frame demo settings live in the config so a tuned speed survives a restart.
        _evolveSpeed = Config.Bind(
            "EvolveFrame",
            "Speed",
            1.5f,
            "Playback speed of the Evolve outer frame sequence. 1 is the game's own timing; the twelve "
            + "stages take 5.2s at 1, so 1.5 plays them in about 3.5s.").Value;

        var evolveOnBind = Config.Bind(
            "EvolveFrame",
            "PlayOnBind",
            false,
            "Play the Evolve frame sequence whenever this crest binds.").Value;

        var evolveAutoPlay = Config.Bind(
            "EvolveFrame",
            "AutoPlayOnLoad",
            false,
            "Play the Evolve frame sequence once, automatically, a few seconds after loading a save.").Value;

        var evolveFakeHealth = Config.Bind(
            "EvolveFrame",
            "IncludeFakeHealth",
            false,
            "Keep the Evolve object's own health counter. It belongs to the Silk Mother cutscene, where "
            + "it replaces the health row; drawn over the live HUD it puts a second, differently "
            + "patterned mask among the player's own, so it stays off.").Value;

        // Each of the three tiers now wears its own drawing, shipped inside this assembly, so the
        // old single-artwork switch has nothing left to choose between. What is left to tune is the
        // combo ladder: the handover carries six hits per tier as a proposal, so it stays settable.
        ComboStages.HitsPerTier = Mathf.Clamp(Config.Bind(
            "Combo",
            "HitsPerTier",
            6,
            "Valid hits needed to fill one combo tier. The handover carries six as a proposal rather "
            + "than a settled number; eight tiers at six hits each means 48 hits for a full charge.").Value, 1, 1000);
        Plugin.Log($"combo: {ComboStages.HitsPerTier} valid hit(s) per tier");

        // The three HUD layers are drawn by this mod, so their placement is derived from the live
        // silk orb at runtime and the remaining error is corrected from here rather than in code.
        HunterHudRig.Enabled = Config.Bind(
            "Hud", "Enabled", true,
            "Draw the three HUD layers (permanent base, silk-mother growth, hunter charge).").Value;
        HunterHudRig.HideVanillaRing = Config.Bind(
            "Hud", "HideVanillaRing", true,
            "Switch the game's own crest ring off while one of the three tiers is worn; the base "
            + "layer is its replacement.").Value;
        HunterHudRig.ScaleMultiplier = Config.Bind(
            "Hud", "Scale", 1f,
            "Extra multiplier on the scale derived from the live silk orb. Raise or lower it if the "
            + "artwork does not match the orb's size.").Value;
        var hudOffsetX = Config.Bind(
            "Hud", "OffsetX", 0f,
            "World-space nudge applied after alignment, for correcting the layer position by eye.").Value;
        var hudOffsetY = Config.Bind(
            "Hud", "OffsetY", 0f,
            "World-space nudge applied after alignment, for correcting the layer position by eye.").Value;
        HunterHudRig.WorldOffset = new Vector2(hudOffsetX, hudOffsetY);
        HunterHudRig.OrbRadiusOverride = Config.Bind(
            "Hud", "OrbRadius", 0f,
            "Pin the silk orb's radius in world units instead of measuring it. Zero measures it. The "
            + "orb has no renderer of its own, so this is the correction for when the measurement "
            + "comes out wrong.").Value;
        Plugin.Log($"hud: enabled={HunterHudRig.Enabled} hideRing={HunterHudRig.HideVanillaRing} " +
                   $"scale={HunterHudRig.ScaleMultiplier:0.###} offset=({hudOffsetX:0.###},{hudOffsetY:0.###}) " +
                   $"orbRadius={(HunterHudRig.OrbRadiusOverride > 0f ? HunterHudRig.OrbRadiusOverride.ToString("0.####") : "auto")}");

        // Create the rig now so its update loop is live even before a crest is worn.
        _ = HudRig;

        // The crest has no blue or yellow slots, so these two colours are carried as innate effects
        // instead. Turning this off leaves the crest with red and skill slots only, and no blue or
        // yellow effects at all.
        var innate = Config.Bind(
            "Crest",
            "InnateBlueYellowTools",
            true,
            "Give the crest every blue and yellow tool's effect without equipping them. It has no blue "
            + "or yellow slots, so with this off those two colours do nothing.").Value;
        CrestGatePatches.InnateToolEffects = innate;
        Plugin.Log($"innate blue/yellow tool effects: {innate}");

        Plugin.Log($"plugin loaded (game {Application.version}) downRange={DownRange} " +
                   $"matchVisual={MatchVisualToHitbox} swordQi={ShamanSwordQi} " +
                   $"qiTravel={SwordQiTravelScale}");
        Logger.LogInfo($"{Name} ({Id}) loaded.");

        try
        {
            CrestGatePatches.Install();
            _patchesInstalled = true;
            StarWeaveSystem.Install(Config);
        }
        catch (Exception e)
        {
            HarmonyLib.Harmony.UnpatchID("io.github.chenkehan.hornetcrest.gates");
            HunterHudRig.Enabled = false;
            Plugin.LogError($"patch install failed: {e}");
        }

        // Hand the configured values to the demo rig and let it write a tuned speed back.
        EvolveFrameDemo.SaveSpeed = speed =>
        {
            try
            {
                Config.Bind("EvolveFrame", "Speed", speed, "Playback speed of the Evolve outer frame sequence.").Value = speed;
                Config.Save();
            }
            catch (Exception e)
            {
                Plugin.LogError($"saving EvolveFrame.Speed failed: {e.Message}");
            }
        };
        if (Plugin.DiagnosticsEnabled) EvolveDemo.Configure(_evolveSpeed, evolveOnBind, evolveAutoPlay, evolveFakeHealth);
        Plugin.Log($"evolve frame: speed={_evolveSpeed:0.##} onBind={evolveOnBind} " +
                   $"autoPlay={evolveAutoPlay} fakeHealth={evolveFakeHealth}");
    }

    private void OnDestroy() => StarWeaveSystem.Uninstall();

    private void Update()
    {
        if (!_patchesInstalled || Time.unscaledTime < _retryAfter) return;
        try { UpdateCore(); }
        catch (Exception e)
        {
            _retryAfter = Time.unscaledTime + 5f;
            Plugin.LogError("update failed (retry in 5 seconds): " + e);
        }
    }
    private float _retryAfter;

    private void UpdateCore()
    {
        // The crest list is built while a save loads and rebuilt when a new game starts, so the
        // three-tier configuration is applied as soon as the objects exist and re-applied whenever
        // the game hands back a different set. Applying is idempotent.
        VfxSettings.Poll();
        EnsureSetup();

        var hc = HeroController.instance;
        StarWeaveSystem.Tick(hc);

        if (hc != null && hc.isGameplayScene)
        {
            if (hc.GetInstanceID() != _lastHeroId)
            {
                _lastHeroId = hc.GetInstanceID();
                AttackRangeTransfer.Invalidate();
                Plugin.Log($"hero instance seen: {hc.gameObject.name}");
            }

        InheritedMoveset.Update(hc);
        CrestAbilityNotices.Tick();
            MaintainCrest(hc);

            // Arm the Evolve demo the first time a hero is seen, so it plays without needing a key.
            if (Plugin.DiagnosticsEnabled) EvolveDemo.ScheduleAutoDemo();

            if (Plugin.DiagnosticsEnabled && !_gameplayDumped)
            {
                _gameplayDumped = true;
                WriteDump("gameplay-dump.txt", hc);
            }
        }
        else if (Plugin.DiagnosticsEnabled && !_menuDumped && Time.unscaledTime > 5f)
        {
            _menuDumped = true;
            WriteDump("menu-dump.txt", null);
        }

        if (Plugin.DiagnosticsEnabled && Time.unscaledTime >= _nextPoll)
        {
            _nextPoll = Time.unscaledTime + 0.5f;
            PollCommand();
        }
    }

    /// <summary>
    /// Applies the three-tier configuration once the crest objects exist, and re-applies it whenever
    /// the game hands back a different set of them. Starting a new game replaces the whole crest
    /// list, so a one-shot latch would leave the fresh copy unconfigured.
    /// </summary>
    private void EnsureSetup()
    {
        var manager = ManagerSingleton<ToolItemManager>.Instance;
        if (manager?.crestList == null)
        {
            return;
        }

        var crest = HunterCrestSetup.CrestFor(CrestTier.Weave);
        if (crest == null)
        {
            return;
        }

        if (_setupApplied && ReferenceEquals(crest, _configuredCrest))
        {
            return;
        }

        HunterCrestSetup.Apply();
        _configuredCrest = crest;
        _setupApplied = true;

        // An older save stores its loadout in the game's seven slots, in a different order from the
        // six installed above, so it is remapped against the layout captured during Apply(). An
        // older save may also still be pointing at the retired standalone crest id.
        HunterCrestSetup.MigrateLegacyCrestId();
        HunterCrestSetup.MigrateSaveData();
    }

    private void MaintainCrest(HeroController hc)
    {
        if (!_patchesInstalled)
        {
            return;
        }

        // Innate blue/yellow tools need restocking or the ones with use counters stop working.
        if (Time.unscaledTime >= _nextInnateRestock)
        {
            _nextInnateRestock = Time.unscaledTime + 1f;
            CrestGatePatches.MaintainInnateTools();
        }

        // The tier is the permanent half of the design, so a change to it starts the combo over.
        var tier = CrestTiers.Current;
        var ours = tier != CrestTier.None;
        if (tier != _lastTier)
        {
            Plugin.Log($"tier changed: {_lastTier} -> {tier}");
            _lastTier = tier;
            ComboStages.Clear();
            ComboStages.PushMeter(hc);
        }

        var player = PlayerData.instance;
        if (player != null && !ReferenceEquals(player, _migratedFor))
        {
            _migratedFor = player;
            HunterCrestSetup.MigrateLegacyCrestId();
            HunterCrestSetup.MigrateSaveData();
            ComboStages.Clear();
        }

        // If the save has our crest equipped before the crest existed, the hero is still running
        // another attack config. Nudge the game into re-resolving it - but only a few times.
        //
        // This used to run every frame. When the crest could not be resolved at all, crestConfig
        // stayed null, the condition stayed true, and the game sat there resetting crest state
        // thousands of times a second instead of playing. A nudge that cannot converge has to give
        // up rather than spin.
        if (ours && hc.crestConfig != OurHeroConfig)
        {
            if (Time.unscaledTime >= _nextConfigNudge && _configNudges < MaxConfigNudges)
            {
                _nextConfigNudge = Time.unscaledTime + 2f;
                _configNudges++;
                hc.ResetAllCrestState();
                Plugin.Log($"hero config was stale for our crest; ResetAllCrestState() called " +
                           $"({_configNudges}/{MaxConfigNudges}, current config='{hc.crestConfig?.name}')");
            }
            else if (_configNudges >= MaxConfigNudges && !_configGaveUp)
            {
                _configGaveUp = true;
                Plugin.LogError($"giving up on the crest config after {MaxConfigNudges} attempts; " +
                                $"current='{hc.crestConfig?.name}' wanted='{OurHeroConfig?.name}' " +
                                $"crestResolved={HunterCrestSetup.CrestFor(tier) != null}");
            }
        }
        else if (ours)
        {
            _configNudges = 0;
            _configGaveUp = false;
        }

        // Reach follows the tier: every one of the three wears it.
        AttackRangeTransfer.Set(CrestTiers.HasReaperReach);

        // The game's own meter is kept in step with this mod's combo so its damage guard and its
        // HUD routines see the tier the player has actually reached.
        ComboStages.PushMeter(hc);
    }

    // ------------------------------------------------------- command channel

    private void PollCommand()
    {
        string raw;
        try
        {
            if (!File.Exists(CommandPath))
            {
                return;
            }

            raw = File.ReadAllText(CommandPath).Trim();
        }
        catch (Exception e)
        {
            Plugin.LogError($"command read failed: {e.Message}");
            return;
        }

        if (raw.Length == 0 || raw == _lastCommand)
        {
            return;
        }

        _lastCommand = raw;
        var core = raw.Split('#')[0].Trim();
        var parts = SplitArgs(core);
        var cmd = parts[0].ToLowerInvariant();
        var args = parts.Skip(1).ToArray();

        try
        {
            switch (cmd)
            {
                case "ping":
                    Plugin.Log("pong");
                    break;

                case "dump":
                    WriteDump("menu-dump.txt", null);
                    WriteDump("gameplay-dump.txt", HeroController.instance);
                    Plugin.Log("dump ok");
                    break;

                case "shot":
                {
                    var name = args.Length > 0 ? args[0] : $"shot-{DateTime.Now:HHmmss}";
                    Directory.CreateDirectory(Plugin.ShotDir);
                    var path = Path.Combine(Plugin.ShotDir, name + ".png");
                    ScreenCapture.CaptureScreenshot(path);
                    Plugin.Log($"screenshot -> {path}");
                    break;
                }

                case "give":
                    Plugin.Log($"crest registered={CrestFactory.Crest != null} equipped={CrestFactory.IsEquipped} " +
                               $"current={PlayerData.instance?.CurrentCrestID}");
                    break;

                case "crest":
                    if (args.Length == 0)
                    {
                        Plugin.Log("crest: missing id");
                        break;
                    }

                    ToolItemManager.SetEquippedCrest(args[0]);
                    Plugin.Log($"SetEquippedCrest({args[0]}) -> CurrentCrestID={PlayerData.instance?.CurrentCrestID}");
                    break;

                case "range":
                    AttackRangeTransfer.LogComparison();
                    break;

                case "probe":
                    Probe();
                    break;

                case "evolve":
                    EvolveProbe.Run();
                    break;

                case "evotree":
                {
                    Plugin.Log("evotree: " + EvolveProbe.DescribeChain(EvolveProbe.FindEvolved()));
                    Plugin.Log("evotree: bind orb children -> " + EvolveProbe.DescribeSiblings());
                    foreach (var line in EvolveProbe.DescribeCameraSubtree().Split('\n'))
                    {
                        if (line.Trim().Length > 0)
                        {
                            Plugin.Log("evotree: " + line.TrimEnd());
                        }
                    }

                    break;
                }

                case "evopreview":
                {
                    // Turns the closed HUD camera chain on, runs one real Evolve state with
                    // screenshots, then restores the chain. Usage: evopreview <1..12> [prefix] [secs]
                    var obj = EvolveProbe.FindEvolved();
                    if (obj == null)
                    {
                        Plugin.Log("evopreview: no 'Evolved' object under 'Bind Orb'");
                        break;
                    }

                    var index = args.Length > 0 ? int.Parse(args[0], CultureInfo.InvariantCulture) : 1;
                    var prefix = args.Length > 1 ? args[1] : $"evoprev{index}";
                    var secs = args.Length > 2
                        ? float.Parse(args[2], CultureInfo.InvariantCulture)
                        : 2.5f;
                    StartCoroutine(EvolveProbe.PreviewState(obj, $"Evolve {index}", prefix, secs));
                    break;
                }

                case "evofsms":
                    foreach (var line in EvolveProbe.DescribeSilkDeathFsms().Split('\n'))
                    {
                        Plugin.Log("evofsms: " + line.TrimEnd());
                    }

                    break;

                case "evogeom":
                {
                    // Compares the original Evolve object's transform chain against a clone's, which
                    // is how a mis-parented clone shows up as a shifted frame.
                    foreach (var line in EvolveProbe.DescribeAllEvolved().Split('\n'))
                    {
                        Plugin.Log("evogeom: " + line.TrimEnd());
                    }

                    var obj = EvolveProbe.FindEvolved();
                    GameObject? temp = null;
                    if (obj != null && args.Length > 0 && args[0] == "clone")
                    {
                        temp = EvolveProbe.MakeClone(out var note);
                        Plugin.Log($"evogeom: clone note = {note}");
                    }

                    foreach (var line in EvolveProbe.DescribeGeometry(obj, temp).Split('\n'))
                    {
                        Plugin.Log("evogeom: " + line.TrimEnd());
                    }

                    if (temp != null)
                    {
                        UnityEngine.Object.Destroy(temp);
                    }

                    break;
                }

                case "evokeys":
                    // Reports which keyboard API this build actually delivers keys through.
                    foreach (var line in KeyProbe.Describe().Split('\n'))
                    {
                        Plugin.Log("evokeys: " + line.TrimEnd());
                    }

                    StartCoroutine(KeyProbe.Watch(args.Length > 0
                        ? float.Parse(args[0], CultureInfo.InvariantCulture)
                        : 20f));
                    break;

                case "crestart":
                    Plugin.Log(CrestFactory.DescribeArtwork());
                    break;

                case "bindvars":
                    // Live bind gating variables, so a free bind is measured rather than inferred.
                    Plugin.Log("bindvars: " + BindFsmProbe.DescribeLive());
                    break;

                case "bindfsm":
                {
                    // Dumps the PlayMaker states that gate binding.
                    var path = Path.Combine(Plugin.DumpDir, "bind-fsm.txt");
                    Directory.CreateDirectory(Plugin.DumpDir);
                    File.WriteAllText(path, BindFsmProbe.Describe(), new UTF8Encoding(false));
                    Plugin.Log($"bindfsm -> {path}");
                    break;
                }

                case "crestdrop":
                    // Reproduces a new game's crest-list reload, to check re-registration works.
                    Plugin.Log("crestdrop: " + CrestFactory.DropFromListForTest());
                    break;

                case "crestcfg":
                {
                    // Everything that decides whether the hero is running our crest's attack config.
                    var h = HeroController.instance;
                    var ours = CrestFactory.Crest;
                    var resolved = ToolItemManager.GetCrestByName(CrestFactory.Id);
                    var wanderer = Gameplay.WandererCrest;
                    Plugin.Log($"crestcfg: currentCrestID={PlayerData.instance?.CurrentCrestID} " +
                               $"oursRegistered={ours != null} inList={resolved != null} " +
                               $"sameObject={resolved != null && ReferenceEquals(resolved, ours)}");
                    Plugin.Log($"crestcfg: oursHeroConfig={ours?.HeroConfig?.name ?? "<null>"} " +
                               $"wandererHeroConfig={wanderer?.HeroConfig?.name ?? "<null>"} " +
                               $"sameHeroConfig={ReferenceEquals(ours?.HeroConfig, wanderer?.HeroConfig)}");
                    Plugin.Log($"crestcfg: hero.crestConfig={h?.crestConfig?.name ?? "<null>"} " +
                               $"matchesOurs={ReferenceEquals(h?.crestConfig, ours?.HeroConfig)} " +
                               $"nudges={_configNudges} gaveUp={_configGaveUp}");
                    Plugin.Log($"crestcfg: crestList=[{string.Join(",", ToolItemManager.GetAllCrests().Select(c => c.name))}]");
                    break;
                }

                case "newgame":
                    // Exercises the new-game equip path without starting a new save.
                    CrestFactory.SimulateNewGame();
                    Plugin.Log($"newgame: pending={CrestFactory.StartingCrestPending} " +
                               $"current={PlayerData.instance?.CurrentCrestID}");
                    break;

                case "innate":
                {
                    // Reports the blue/yellow tools the crest grants innately.
                    //   innate on|off          - the whole grant
                    //   innate excl on|off     - the rule-changing exclusion list (Bell Bind)
                    //   innate incl <name>     - add a tool to the exclusion list
                    if (args.Length > 0 && args[0] == "excl")
                    {
                        CrestGatePatches.InnateExclusionsEnabled = args.Length < 2 || args[1] != "off";
                        Plugin.Log($"innate: exclusions enabled={CrestGatePatches.InnateExclusionsEnabled}");
                    }
                    else if (args.Length > 1 && args[0] == "incl")
                    {
                        CrestGatePatches.AddInnateExclusion(args[1]);
                    }
                    else if (args.Length > 0)
                    {
                        CrestGatePatches.InnateToolEffects = args[0] != "off";
                    }

                    CrestGatePatches.MaintainInnateTools();
                    Plugin.Log(CrestGatePatches.DescribeInnateTools());
                    Plugin.Log("innate: " + BindFsmProbe.DescribeLive());
                    break;
                }

                case "lethal":
                {
                    // Takes a lethal hit so the fractured mask can be seen doing its job.
                    var h = HeroController.instance;
                    var pd = PlayerData.instance;
                    if (h == null || pd == null)
                    {
                        Plugin.Log("lethal: no hero");
                        break;
                    }

                    var mask = Gameplay.FracturedMaskTool;
                    Plugin.Log($"lethal before: health={pd.health}/{pd.CurrentMaxHealth} " +
                               $"maskUses={(mask == null ? -1 : mask.SavedData.AmountLeft)} " +
                               $"maskEquipped={(mask != null && mask.IsEquipped)}");
                    pd.TakeHealth(pd.health + pd.healthBlue + 5, hasBlueHealth: false,
                        allowFracturedMaskBreak: true);
                    Plugin.Log($"lethal after:  health={pd.health}/{pd.CurrentMaxHealth} " +
                               $"maskUses={(mask == null ? -1 : mask.SavedData.AmountLeft)} " +
                               $"dead={pd.health <= 0}");
                    break;
                }

                case "crestgeom":
                    // Measures the live crest pane so the artwork scale can be corrected.
                    foreach (var line in CrestPaneProbe.Describe(CrestArt.WidthPx, CrestArt.HeightPx)
                                 .Split('\n'))
                    {
                        Plugin.Log("crestgeom: " + line.TrimEnd());
                    }

                    break;

                case "evorecord":
                {
                    // Records the whole opening sequence one rendered frame at a time, with real
                    // timestamps, so a GIF can be built from it. Usage: evorecord [prefix]
                    var prefix = args.Length > 0 ? args[0] : "rec";
                    StartCoroutine(EvolveRecorder.Record(EvolveDemo, prefix));
                    break;
                }

                case "evodemo":
                {
                    // Demo rig for the Evolve outer frame: F8 plays 1..12, F9 toggles the finished
                    // frame. Usage: evodemo play|keep|off|stage <n>|speed <x>|auto on|off|info
                    var mode = args.Length > 0 ? args[0].ToLowerInvariant() : "info";
                    switch (mode)
                    {
                        case "play":
                            EvolveDemo.Play();
                            break;

                        case "keep":
                        case "toggle":
                            EvolveDemo.TogglePermanent();
                            break;

                        case "off":
                        case "stop":
                            EvolveDemo.Stop();
                            break;

                        case "stage":
                            EvolveDemo.ShowStage(args.Length > 1
                                ? int.Parse(args[1], CultureInfo.InvariantCulture)
                                : 12);
                            break;

                        case "speed":
                            EvolveDemo.SetSpeed(args.Length > 1
                                ? float.Parse(args[1], CultureInfo.InvariantCulture)
                                : 1f);
                            break;

                        case "auto":
                            EvolveDemo.AutoPlay = args.Length > 1 && args[1] != "off";
                            Plugin.Log($"evodemo: AutoPlay={EvolveDemo.AutoPlay}");
                            break;

                        case "bind":
                            EvolveDemo.PlayOnBind = args.Length > 1 && args[1] != "off";
                            Plugin.Log($"evodemo: PlayOnBind={EvolveDemo.PlayOnBind}");
                            break;

                        case "fakehealth":
                            // The cutscene's own health counter, which duplicates the live HUD row.
                            EvolveDemo.IncludeFakeHealth = args.Length > 1 && args[1] != "off";
                            EvolveDemo.Stop();
                            Plugin.Log($"evodemo: IncludeFakeHealth={EvolveDemo.IncludeFakeHealth} " +
                                       "(clone dropped; run play/keep again)");
                            break;

                        case "keys":
                            // Watches every keyboard API for a while so a real press can be checked.
                            StartCoroutine(KeyProbe.Watch(args.Length > 1
                                ? float.Parse(args[1], CultureInfo.InvariantCulture)
                                : 20f));
                            break;

                        case "bindnow":
                            // Exercises the bind path without actually binding.
                            EvolveFrameDemo.NotifyBound();
                            break;

                        default:
                            Plugin.Log(EvolveDemo.Describe());
                            break;
                    }

                    break;
                }

                case "evohud":
                {
                    // Drives the game's own silk death HUD through its event registers.
                    // Usage: evohud on|final|off [shot-prefix]
                    var obj = EvolveProbe.FindEvolved();
                    if (obj == null)
                    {
                        Plugin.Log("evohud: no 'Evolved' object under 'Bind Orb'");
                        break;
                    }

                    var mode = args.Length > 0 ? args[0] : "on";
                    StartCoroutine(EvolveProbe.DriveHud(obj, mode, args.Length > 1 ? args[1] : null));
                    break;
                }

                case "evoscan":
                {
                    // Walks all twelve Evolve states on one clone with a screenshot each, so the
                    // stages can be told apart from evidence. Usage: evoscan [shot-prefix]
                    var obj = EvolveProbe.FindEvolved();
                    if (obj == null)
                    {
                        Plugin.Log("evoscan: no 'Evolved' object under 'Bind Orb'");
                        break;
                    }

                    StartCoroutine(EvolveProbe.ScanStates(obj, args.Length > 0 ? args[0] : "evoscan"));
                    break;
                }

                case "evofreeze":
                {
                    // Samples one Evolve state at several normalised times with the Animator speed
                    // pinned to zero, so what each stage actually draws is visible in the log.
                    // Usage: evofreeze <1..12> [shot-prefix]
                    var obj = EvolveProbe.FindEvolved();
                    if (obj == null)
                    {
                        Plugin.Log("evofreeze: no 'Evolved' object under 'Bind Orb'");
                        break;
                    }

                    var index = args.Length > 0 ? int.Parse(args[0], CultureInfo.InvariantCulture) : 1;
                    foreach (var line in EvolveProbe.ForceActivateAndPlay(obj, $"Evolve {index}", 0f)
                                 .Split('\n'))
                    {
                        if (line.Trim().Length > 0)
                        {
                            Plugin.Log("evofreeze: " + line.TrimEnd());
                        }
                    }

                    StartCoroutine(EvolveProbe.SampleState(obj, $"Evolve {index}",
                        args.Length > 1 ? args[1] : null));
                    break;
                }

                case "evofx":
                {
                    // Plays one of the game's own "HUD Frame Evolve N" states on the Evolved object
                    // that lives under the bind orb, so the real artwork can be seen and sampled.
                    // Usage: evofx <1..12> [on|off] [shot-prefix]
                    Plugin.Log($"evofx args=[{string.Join("|", args)}]");
                    var obj = EvolveProbe.FindEvolved();
                    if (obj == null)
                    {
                        Plugin.Log("evofx: no 'Evolved' object under 'Bind Orb'");
                        break;
                    }

                    var index = args.Length > 0
                        ? int.Parse(args[0], CultureInfo.InvariantCulture)
                        : 1;
                    var state = $"Evolve {index}";
                    var on = args.Length < 2 || args[1] != "off";

                    Plugin.Log($"evofx: ancestors -> {EvolveProbe.DescribeChain(obj)}");
                    obj.SetActive(on);
                    Plugin.Log($"evofx: '{EvolveProbe.PathOf(obj)}' setActive({on}) -> activeInHierarchy={obj.activeInHierarchy} " +
                               $"animator={EvolveProbe.DescribeAnimator(obj)}");
                    Plugin.Log(EvolveProbe.DescribeSprites(obj, "before"));
                    if (on)
                    {
                        var animator = obj.GetComponent<Animator>();
                        if (animator == null)
                        {
                            Plugin.Log("evofx: object has no Animator");
                            break;
                        }

                        animator.Play(state, 0, 0f);
                        animator.Update(0f);
                        Plugin.Log($"evofx: Play('{state}') -> {EvolveProbe.DescribeAnimator(obj)}");
                        Plugin.Log(EvolveProbe.DescribeSprites(obj, "after-play"));
                        StartCoroutine(EvolveProbe.TraceEvolved(obj, args.Length > 2 ? args[2] : null));
                    }
                    else
                    {
                        Plugin.Log("evofx: switched off; nothing played");
                    }

                    break;
                }

                case "gate":
                    // What the worn tier grants, and what the inherited gates answer for the crests
                    // this mod borrows behaviour from.
                    Plugin.Log($"gate {CrestTiers.Describe()}");
                    Plugin.Log($"gate inherit: warrior={CrestGatePatches.IsEquippedOrInherited(Gameplay.WarriorCrest)} " +
                               $"reaper={CrestGatePatches.IsEquippedOrInherited(Gameplay.ReaperCrest)} " +
                               $"hunter1={CrestGatePatches.IsEquippedOrInherited(Gameplay.HunterCrest)} " +
                               $"hunter2={CrestGatePatches.IsEquippedOrInherited(Gameplay.HunterCrest2)} " +
                               $"hunter3={CrestGatePatches.IsEquippedOrInherited(Gameplay.HunterCrest3)} " +
                               $"wanderer={CrestGatePatches.IsEquippedOrInherited(Gameplay.WandererCrest)}");
                    Plugin.Log($"gate count: hunter2={CrestGatePatches.CountsForCombo(Gameplay.HunterCrest2)} " +
                               $"hunter3={CrestGatePatches.CountsForCombo(Gameplay.HunterCrest3)} " +
                               $"hunter1={CrestGatePatches.CountsForCombo(Gameplay.HunterCrest)}");
                    Plugin.Log($"gate combo: {ComboStages.Describe()} " +
                               $"threshold={CrestGatePatches.ComboThreshold()} " +
                               $"multiplier=x{CrestGatePatches.ComboMultiplier():0.00}");
                    break;

                case "effectcheck":
                    StartCoroutine(InheritanceVerification.Effects());
                    break;
                case "languagecheck":
                    LanguageVerification.Run();
                    break;
                case "lifecyclecheck":
                    StartCoroutine(DiagnosticState.Verify());
                    break;
                case "reapercheck":
                    StartCoroutine(ReaperVerification.Run());
                    break;
                case "auditstate":
                    Plugin.Log($"audit state: rage={HeroController.instance?.warriorState.IsInRageMode} vignette={DiagnosticState.RageVisible()} maskIndicators={DiagnosticState.RageIndicators()}");
                    break;
                case "auditmenu":
                    StartCoroutine(GameManager.instance.ReturnToMainMenu(true));
                    break;
                case "auditmenu-nosave":
                    StartCoroutine(GameManager.instance.ReturnToMainMenu(false));
                    break;
                case "vfxcycle":
                    VfxSettings.Cycle();
                    break;
                case "vfxcheck":
                    StartCoroutine(AbilityVfxVerification.Run());
                    break;
                case "craftcheck":
                    StartCoroutine(InheritanceVerification.Craft());
                    break;
                case "tooltogglecheck":
                    StartCoroutine(InheritanceVerification.ToolToggles());
                    break;
                case "noticepreview":
                    StartCoroutine(InheritanceVerification.NoticePreview(args.Length > 0 ? args[0] : "Spell"));
                    break;
                case "inventoryopen":
                    StartCoroutine(InheritanceVerification.OpenInventory());
                    break;
                case "inheritcheck":
                    StartCoroutine(InheritanceVerification.Run());
                    break;
                case "emptyhud":
                    StartCoroutine(InheritanceVerification.EmptyHud());
                    break;
                case "inheritprobe":
                    File.WriteAllText(Path.Combine(Plugin.DumpDir, "inheritance-probe.txt"), BindFsmProbe.DescribeHero());
                    Plugin.Log("inheritance probe saved");
                    break;
                case "stages":
                    // The whole three-tier configuration in one report.
                    Plugin.Log(HunterCrestSetup.Describe());
                    Plugin.Log(CrestStageArt.Describe());
                    Plugin.Log($"{CrestTiers.Describe()}");
                    Plugin.Log(ComboStages.Describe());
                    Plugin.Log(CrestGatePatches.DescribeInnateTools());
                    break;

                case "hud":
                {
                    // Reports the live HUD placement and lets the alignment be corrected without a
                    // rebuild. Usage: hud [info|on|off|ring on|off|scale <x>|nudge <dx> <dy>]
                    var mode = args.Length > 0 ? args[0].ToLowerInvariant() : "info";
                    switch (mode)
                    {
                        case "on":
                            HunterHudRig.Enabled = true;
                            break;
                        case "hit":
                            HeroController.instance?.ResetHunterUpgCrestState();
                            Plugin.Log("hud hit: " + ComboStages.Describe());
                            break;
                        case "capture":
                            Plugin.Log(HunterHudRig.Capture());
                            break;
                        case "shatterrecord":
                            StartCoroutine(HudShatterRecorder.Record());
                            break;
                        case "animations":
                            StartCoroutine(VerifyAnimations());
                            break;
                        case "verify":
                            StartCoroutine(VerifyHud());
                            break;
                        case "tools":
                            StartCoroutine(VerifyNativeTools());
                            break;
                        case "charge":
                            var count = args.Length > 1 ? Mathf.Clamp(int.Parse(args[1]), 1, 48) : 6;
                            for (var i = 0; i < count; i++) ComboStages.RegisterHit();
                            ComboStages.PushMeter(HeroController.instance);
                            Plugin.Log("hud charge (visual test): " + ComboStages.Describe());
                            break;
                        case "off":
                            HunterHudRig.Enabled = false;
                            break;
                        case "ring":
                            HunterHudRig.HideVanillaRing = args.Length < 2 || args[1] != "off";
                            break;
                        case "scale":
                            if (args.Length > 1)
                            {
                                HunterHudRig.ScaleMultiplier = float.Parse(args[1], CultureInfo.InvariantCulture);
                            }

                            break;
                        case "radius":
                            if (args.Length > 1)
                            {
                                HunterHudRig.OrbRadiusOverride = float.Parse(args[1], CultureInfo.InvariantCulture);
                            }

                            break;
                        case "nudge":
                            if (args.Length > 2)
                            {
                                HunterHudRig.WorldOffset = new Vector2(
                                    float.Parse(args[1], CultureInfo.InvariantCulture),
                                    float.Parse(args[2], CultureInfo.InvariantCulture));
                            }

                            break;
                        case "probe":
                            foreach (var line in HunterHudRig.Probe().Split('\n'))
                            {
                                Plugin.Log("hudprobe: " + line.TrimEnd());
                            }

                            break;
                    }

                    Plugin.Log(HudRig.Describe());
                    break;
                }

                case "bind":
                {
                    // Exercises the patched HeroController.BindCompleted without needing input.
                    var h = HeroController.instance;
                    if (h == null)
                    {
                        Plugin.Log("bind: no hero");
                        break;
                    }

                    Plugin.Log($"bind before: rage={h.warriorState.IsInRageMode} reaper={h.reaperState.IsInReaperMode}");
                    h.BindCompleted();
                    Plugin.Log($"bind after:  rage={h.warriorState.IsInRageMode} " +
                               $"rageTimeLeft={h.warriorState.RageEffectTimeLeft:0.0} " +
                               $"healCount={h.warriorState.RageModeHealCount} " +
                               $"reaper={h.reaperState.IsInReaperMode} " +
                               $"reaperTimeLeft={h.reaperState.ReaperModeDurationLeft:0.0}");
                    break;
                }

                case "combo":
                {
                    // Exercises the patched NailHitEnemy. "plain" uses a non-rage hit, which is the
                    // game's own branch reached through the transpiled gate; otherwise the rage
                    // branch runs and our postfix has to do the counting.
                    var h = HeroController.instance;
                    if (h == null)
                    {
                        Plugin.Log("combo: no hero");
                        break;
                    }

                    var plain = args.Length > 0 && args[0] == "plain";
                    var all = UnityEngine.Object.FindObjectsOfType<HealthManager>(true);
                    var enemy = all.FirstOrDefault(e => e != null && e.gameObject.activeInHierarchy)
                                ?? all.FirstOrDefault(e => e != null);

                    // No enemies loaded (rest area / town): build a throwaway target so the patched
                    // NailHitEnemy path still gets exercised. Kept inactive so it never ticks.
                    GameObject? dummy = null;
                    if (enemy == null)
                    {
                        dummy = new GameObject("HornetCrestTestTarget");
                        dummy.SetActive(false);
                        enemy = dummy.AddComponent<HealthManager>();
                        Plugin.Log("combo: no enemy in scene, using a temporary test target");
                    }

                    try
                    {
                        var before = h.hunterUpgState.CurrentMeterHits;
                        var hit = new HitInstance
                        {
                            RageHit = !plain,
                            SilkGeneration = HitSilkGeneration.Full,
                            AttackType = AttackTypes.Nail,
                            IsFirstHit = true,
                        };
                        h.NailHitEnemy(enemy, hit);
                        Plugin.Log($"combo({(plain ? "plain" : "rage")}): meter {before} -> {h.hunterUpgState.CurrentMeterHits} " +
                                   $"(target={enemy.gameObject.name}, aboveExtra={h.HunterUpgState.IsComboMeterAboveExtra})");
                    }
                    finally
                    {
                        if (dummy != null)
                        {
                            UnityEngine.Object.Destroy(dummy);
                        }
                    }

                    break;
                }

                case "sprites":
                {
                    DumpSprites();
                    break;
                }

                case "swaptest":
                {
                    // Swings, switches crest away and back, swings again, printing the state that
                    // decides whether the second swing can land damage.
                    StartCoroutine(SwapTest());
                    break;
                }

                case "inv":
                {
                    // Opens the inventory straight on the Tools pane so the slot layout can be checked.
                    InventoryPaneList.SetNextOpen("Tools");
                    var ui = UIManager.instance;
                    if (ui == null)
                    {
                        Plugin.Log("inv: UIManager.instance is null");
                        break;
                    }

                    ui.TogglePauseGame();
                    Plugin.Log("inv: TogglePauseGame() + SetNextOpen(Tools)");
                    break;
                }

                case "qishot":
                {
                    // Swings and captures a burst of frames so the wave can be inspected visually.
                    var h = HeroController.instance;
                    var slash = h?.normalSlash;
                    if (slash == null)
                    {
                        Plugin.Log("qishot: no normalSlash on the hero");
                        break;
                    }

                    StartCoroutine(QiShots(slash));
                    break;
                }

                case "swing":
                {
                    // Fires the current attack group's neutral slash without needing input.
                    var h = HeroController.instance;
                    var slash = h?.normalSlash;
                    if (slash == null)
                    {
                        Plugin.Log("swing: no normalSlash on the hero");
                        break;
                    }

                    var driver = slash.GetComponent<SwordQiDriver>();
                    Plugin.Log($"swing: '{slash.gameObject.name}' pos={Vec(slash.transform.localPosition)} " +
                               $"scale={Vec(slash.scale)} active={slash.gameObject.activeInHierarchy} " +
                               $"driver={(driver == null ? "<none>" : driver.Distance.ToString())}");
                    slash.StartSlash();
                    StartCoroutine(TraceSlash(slash));
                    break;
                }

                case "pane":
                {
                    var pane = args.Length > 0 ? args[0] : "Tools";
                    InventoryPaneList.SetNextOpen(pane);
                    Plugin.Log($"SetNextOpen({pane}) -> NextPaneOpen='{InventoryPaneList.NextPaneOpen}'");
                    break;
                }

                case "load":
                {
                    var slot = args.Length > 0 ? int.Parse(args[0], CultureInfo.InvariantCulture) : 1;
                    if (UIManager.instance == null)
                    {
                        Plugin.Log("load: UIManager.instance is null");
                        break;
                    }

                    UIManager.instance.UIContinueGame(slot);
                    Plugin.Log($"UIContinueGame({slot}) invoked");
                    break;
                }

                case "hero":
                {
                    var h = HeroController.instance;
                    Plugin.Log(h == null
                        ? "hero: <null>"
                        : $"hero: scene={h.gameObject.scene.name} gameplay={h.isGameplayScene} " +
                          $"crest={PlayerData.instance?.CurrentCrestID} config={h.crestConfig?.name} " +
                          $"health={PlayerData.instance?.health}/{PlayerData.instance?.CurrentMaxHealth} silk={PlayerData.instance?.silk}");
                    break;
                }

                default:
                    Plugin.Log($"unknown command '{cmd}'");
                    break;
            }
        }
        catch (Exception e)
        {
            Plugin.LogError($"{cmd} threw {e.GetType().Name}: {e}");
        }
    }

    private static string Vec(Vector3 v) => $"({v.x:0.00},{v.y:0.00})";

    /// <summary>Splits a command line so "double quoted" arguments stay in one piece.</summary>
    private static List<string> SplitArgs(string line)
    {
        var result = new List<string>();
        var current = new StringBuilder();
        var inQuotes = false;

        foreach (var ch in line)
        {
            if (ch == '"')
            {
                inQuotes = !inQuotes;
                continue;
            }

            if (!inQuotes && (ch == ' ' || ch == '\t' || ch == '\r' || ch == '\n'))
            {
                if (current.Length > 0)
                {
                    result.Add(current.ToString());
                    current.Clear();
                }

                continue;
            }

            current.Append(ch);
        }

        if (current.Length > 0)
        {
            result.Add(current.ToString());
        }

        if (result.Count == 0)
        {
            result.Add(string.Empty);
        }

        return result;
    }

    /// <summary>
    /// Exports every loaded sprite whose name looks like crest artwork. Game textures are not
    /// readable, so each atlas is blitted into a temporary RenderTexture before the pixels are
    /// read back and cropped to the sprite's rect.
    /// </summary>
    private static void DumpSprites()
    {
        var dir = Path.Combine(Plugin.DumpDir, "sprites");
        Directory.CreateDirectory(dir);

        var seen = new HashSet<string>();
        var written = 0;
        try
        {
            foreach (var sprite in Resources.FindObjectsOfTypeAll<Sprite>())
            {
                if (sprite == null || string.IsNullOrEmpty(sprite.name))
                {
                    continue;
                }

                var name = sprite.name;
                // The ornate HUD ring around the spool is NOT named "crest" - it is the BindOrbHudFrame
                // artwork, so the first pass filtered it out entirely. Match the wider HUD vocabulary.
                var keywords = new[]
                {
                    "crest", "ornate", "frame", "orb", "hud", "spool", "silk", "bind", "mask", "needle",
                };
                var looksLikeCrest = keywords.Any(k => name.IndexOf(k, StringComparison.OrdinalIgnoreCase) >= 0);
                if (!looksLikeCrest || !seen.Add(name))
                {
                    continue;
                }

                var texture = sprite.texture;
                if (texture == null)
                {
                    continue;
                }

                var rect = sprite.textureRect;
                if (rect.width < 1f || rect.height < 1f)
                {
                    continue;
                }

                var rt = RenderTexture.GetTemporary(texture.width, texture.height, 0);
                var previous = RenderTexture.active;
                try
                {
                    Graphics.Blit(texture, rt);
                    RenderTexture.active = rt;

                    var full = new Texture2D(texture.width, texture.height, TextureFormat.RGBA32, false);
                    full.ReadPixels(new Rect(0, 0, texture.width, texture.height), 0, 0);
                    full.Apply();

                    var w = Mathf.RoundToInt(rect.width);
                    var h = Mathf.RoundToInt(rect.height);
                    var x = Mathf.Clamp(Mathf.RoundToInt(rect.x), 0, Mathf.Max(0, texture.width - w));
                    var y = Mathf.Clamp(Mathf.RoundToInt(rect.y), 0, Mathf.Max(0, texture.height - h));

                    var cropped = new Texture2D(w, h, TextureFormat.RGBA32, false);
                    cropped.SetPixels(full.GetPixels(x, y, w, h));
                    cropped.Apply();

                    var safe = string.Join("_", name.Split(Path.GetInvalidFileNameChars()));
                    File.WriteAllBytes(Path.Combine(dir, $"{safe}.png"), cropped.EncodeToPNG());
                    written++;

                    UnityEngine.Object.Destroy(full);
                    UnityEngine.Object.Destroy(cropped);
                }
                finally
                {
                    RenderTexture.active = previous;
                    RenderTexture.ReleaseTemporary(rt);
                }
            }
        }
        catch (Exception e)
        {
            Plugin.LogError($"dump sprites failed: {e}");
        }

        Plugin.Log($"sprites: wrote {written} crest images to {dir}");
    }

    private System.Collections.IEnumerator SwapTest()
    {
        var h = HeroController.instance;
        if (h == null)
        {
            Plugin.Log("swaptest: no hero");
            yield break;
        }

        yield return SwingStep("swing #1 (ours)", h);

        Plugin.Log("swaptest: switching to Spell");
        ToolItemManager.SetEquippedCrest("Spell");
        yield return new WaitForSeconds(1.5f);

        Plugin.Log("swaptest: switching back");
        ToolItemManager.SetEquippedCrest(CrestFactory.Id);
        yield return new WaitForSeconds(1.5f);

        yield return SwingStep("swing #2 (back)", h);
        yield return SwingStep("swing #3 (back)", h);
    }

    private System.Collections.IEnumerator SwingStep(string label, HeroController h)
    {
        var slash = h.normalSlash;
        if (slash == null)
        {
            Plugin.Log($"{label}: no normalSlash");
            yield break;
        }

        var damager = slash.EnemyDamager;
        Plugin.Log($"{label} before: pos={Vec(slash.transform.localPosition)} scale={Vec(slash.scale)} " +
                   $"damaged={damager?.damagedColliders.Count} entered={damager?.enteredColliders.Count} " +
                   $"driver={slash.GetComponent<SwordQiDriver>() != null}");

        slash.StartSlash();
        for (var i = 0; i < 6; i++)
        {
            yield return new WaitForSeconds(0.05f);
        }

        Plugin.Log($"{label} after:  pos={Vec(slash.transform.localPosition)} " +
                   $"damaged={damager?.damagedColliders.Count} entered={damager?.enteredColliders.Count}");
    }

    private System.Collections.IEnumerator QiShots(NailSlash slash)
    {
        Directory.CreateDirectory(Plugin.ShotDir);
        slash.StartSlash();
        for (var i = 0; i < 8; i++)
        {
            ScreenCapture.CaptureScreenshot(Path.Combine(Plugin.ShotDir, $"qi-{i}.png"));
            yield return new WaitForSeconds(0.045f);
        }

        Plugin.Log("qishot: captured 8 frames");
    }

    private System.Collections.IEnumerator TraceSlash(NailSlash slash)
    {
        for (var i = 0; i < 10; i++)
        {
            yield return new WaitForSeconds(0.05f);
            if (slash == null)
            {
                yield break;
            }

            var poly = slash.GetComponent<PolygonCollider2D>();
            var mesh = slash.GetComponent<MeshRenderer>();
            Plugin.Log($"   t={i * 0.05f:0.00} pos={Vec(slash.transform.localPosition)} " +
                       $"collider={(poly != null && poly.enabled)} mesh={(mesh != null && mesh.enabled)} " +
                       $"worldX={slash.transform.position.x:0.00}");
        }
    }

    /// <summary>Confirms private-member access, crest state and reach geometry.</summary>
    private void Probe()
    {
        var hc = HeroController.instance;
        Plugin.Log($"probe: private-field access crestConfig={hc?.crestConfig?.name} configs={hc?.configs?.Length} " +
                   $"hunterMeter={hc?.hunterUpgState.CurrentMeterHits}");

        var crest = CrestFactory.Crest;
        if (crest == null)
        {
            Plugin.Log("probe: crest is <null>");
            return;
        }

        Plugin.Log($"probe: crest name={crest.name} display='{crest.displayName}' desc='{crest.description}' " +
                   $"unlocked={crest.IsUnlocked} slots={crest.slots.Length} " +
                   $"types={string.Join(",", crest.slots.Select(s => s.Type.ToString()))}");
        Plugin.Log($"probe: heroConfig={crest.HeroConfig?.name} (wanderer={Gameplay.WandererCrest?.HeroConfig?.name}) " +
                   $"allCrests={ToolItemManager.GetAllCrests().Count}");

        // The rage heal only fires for objects the game accepts as nail attacks.
        try
        {
            var group = hc?.configs?.FirstOrDefault(g => g?.Config == Gameplay.WandererCrest?.HeroConfig);
            var slash = group?.NormalSlashObject;
            Plugin.Log($"probe: nailAttack tag='{slash?.tag}' accepted={DamageEnemies.IsNailAttackObject(slash)} " +
                       $"(rage heal requires accepted=true while in rage)");
            Plugin.Log($"probe: witchCounter {WitchCounter.Describe()}");
        }
        catch (Exception e)
        {
            Plugin.LogError($"probe nailAttack check: {e.Message}");
        }

        AttackRangeTransfer.LogComparison();
    }

    // ---------------------------------------------------------------- dump

    private void WriteDump(string fileName, HeroController? hc)
    {
        var path = Path.Combine(Plugin.DumpDir, fileName);
        try
        {
            Directory.CreateDirectory(Plugin.DumpDir);
            File.WriteAllText(path, BuildDump(hc), new UTF8Encoding(false));
            Plugin.Log($"dumped {fileName}");
        }
        catch (Exception e)
        {
            Plugin.LogError($"dump {fileName} failed: {e}");
        }
    }

    private static string BuildDump(HeroController? hc)
    {
        var sb = new StringBuilder();
        sb.AppendLine($"dumped at {DateTime.Now:yyyy-MM-dd HH:mm:ss}");
        sb.AppendLine($"phase={(hc == null ? "menu" : "gameplay")}");
        if (hc != null)
        {
            sb.AppendLine($"scene={hc.gameObject.scene.name} gameplay={hc.isGameplayScene}");
            sb.AppendLine($"crestConfig(current)={Tag(hc.crestConfig)}");
        }

        sb.AppendLine($"save.CurrentCrestID={PlayerData.instance?.CurrentCrestID}");
        sb.AppendLine();

        DumpGameplayConstants(sb);
        DumpCrests(sb);
        DumpCrestListInternals(sb);

        if (hc != null)
        {
            DumpGroups(sb, "HERO CONFIG GROUPS (configs)", hc.configs);
            DumpGroups(sb, "HERO SPECIAL CONFIG GROUPS (specialConfigs)", hc.specialConfigs);
            DumpEffects(sb);
            DumpHeroHierarchy(sb, hc, 3);
            DumpAllConfigs(sb, hc);
            DumpHeroState(sb, hc);
        }

        return sb.ToString();
    }

    private static void DumpGameplayConstants(StringBuilder sb)
    {
        sb.AppendLine("=== GAMEPLAY CONSTANTS ===");
        Try(sb, "HunterComboHits", () => Gameplay.HunterComboHits.ToString());
        Try(sb, "HunterComboDamageMult", () => Gameplay.HunterComboDamageMult.ToString());
        Try(sb, "HunterCombo2Hits", () => Gameplay.HunterCombo2Hits.ToString());
        Try(sb, "HunterCombo2DamageMult", () => Gameplay.HunterCombo2DamageMult.ToString());
        Try(sb, "HunterCombo2ExtraDamageMult", () => Gameplay.HunterCombo2ExtraDamageMult.ToString());
        Try(sb, "WarriorDamageMultiplier", () => Gameplay.WarriorDamageMultiplier.ToString());
        Try(sb, "WarriorRageDuration", () => Gameplay.WarriorRageDuration.ToString());
        Try(sb, "ReaperModeDuration", () => Gameplay.ReaperModeDuration.ToString());
        sb.AppendLine();
    }

    private static void DumpCrests(StringBuilder sb)
    {
        List<ToolCrest> crests;
        try
        {
            crests = ToolItemManager.GetAllCrests();
        }
        catch (Exception e)
        {
            sb.AppendLine($"=== CRESTS <error {e.Message}> ===");
            sb.AppendLine();
            return;
        }

        sb.AppendLine($"=== CRESTS ({crests.Count}) ===");
        foreach (var c in crests.Where(c => c != null))
        {
            AppendCrest(sb, c);
        }
    }

    private static void AppendCrest(StringBuilder sb, ToolCrest c)
    {
        sb.AppendLine($"[{c.name}] cls={c.GetType().Name}");
        sb.AppendLine($"    displayName: {Describe(c.displayName)} -> '{SafeToString(c.displayName)}'");
        sb.AppendLine($"    description: {Describe(c.description)} -> '{SafeToString(c.description)}'");
        sb.AppendLine($"    heroConfig={Tag(c.heroConfig)} ({c.heroConfig?.GetType().Name})");
        sb.AppendLine($"    unlocked={c.IsUnlocked} baseVersion={c.IsBaseVersion} hidden={c.isHidden} prev={Tag(c.previousVersion)}");
        sb.AppendLine($"    sprites: crest={Sprite(c.crestSprite)} silhouette={Sprite(c.crestSilhouette)} glow={Sprite(c.crestGlow)}");

        var slots = c.slots;
        sb.AppendLine($"    slots={(slots == null ? "null" : slots.Length.ToString(CultureInfo.InvariantCulture))}");
        if (slots == null)
        {
            return;
        }

        for (var i = 0; i < slots.Length; i++)
        {
            var s = slots[i];
            sb.AppendLine(
                $"      [{i}] type={s.Type} locked={s.IsLocked} pos=({s.Position.x:0.###},{s.Position.y:0.###}) " +
                $"binding={s.AttackBinding} nav=U{s.NavUpIndex}/D{s.NavDownIndex}/L{s.NavLeftIndex}/R{s.NavRightIndex}");
        }

        sb.AppendLine();
    }

    private static void DumpGroups(StringBuilder sb, string title, HeroController.ConfigGroup[]? groups)
    {
        if (groups == null)
        {
            sb.AppendLine($"=== {title}: null ===");
            sb.AppendLine();
            return;
        }

        sb.AppendLine($"=== {title} ({groups.Length}) ===");
        for (var i = 0; i < groups.Length; i++)
        {
            var g = groups[i];
            if (g == null)
            {
                sb.AppendLine($"[{i}] <null>");
                continue;
            }

            sb.AppendLine($"[{i}] config={Tag(g.Config)} cls={g.Config?.GetType().Name}");
            sb.AppendLine($"     activeRoot={PathOf(g.ActiveRoot)} activeSelf={(g.ActiveRoot != null && g.ActiveRoot.activeSelf)}");
            sb.AppendLine($"     objects: normal={PathOf(g.NormalSlashObject)} alt={PathOf(g.AlternateSlashObject)} up={PathOf(g.UpSlashObject)}");
            sb.AppendLine($"              down={PathOf(g.DownSlashObject)} altDown={PathOf(g.AltDownSlashObject)} wall={PathOf(g.WallSlashObject)}");
            sb.AppendLine($"              dashStab={PathOf(g.DashStab)} dashStabAlt={PathOf(g.DashStabAlt)}");

            DumpSlash(sb, "normal", g.NormalSlashObject, g.NormalSlash, g.NormalSlashDamager);
            DumpSlash(sb, "alt", g.AlternateSlashObject, g.AlternateSlash, g.AlternateSlashDamager);
            DumpSlash(sb, "up", g.UpSlashObject, g.UpSlash, g.UpSlashDamager);
            DumpSlash(sb, "down", g.DownSlashObject, g.DownSlash, g.DownSlashDamager);
            DumpSlash(sb, "altDown", g.AltDownSlashObject, g.AltDownSlash, g.AltDownSlashDamager);
            DumpSlash(sb, "wall", g.WallSlashObject, g.WallSlash, g.WallSlashDamager);
            DumpSlash(sb, "dashStab", g.DashStab, null, null);
            DumpSlash(sb, "dashStabAlt", g.DashStabAlt, null, null);
            sb.AppendLine();
        }
    }

    private static void DumpSlash(StringBuilder sb, string label, GameObject? go, NailSlash? slash, DamageEnemies? damager)
    {
        if (go == null)
        {
            return;
        }

        sb.AppendLine($"     -- {label} '{go.name}'");
        if (slash != null)
        {
            sb.AppendLine($"        NailSlash animName='{slash.animName}' scale=({slash.scale.x:0.####},{slash.scale.y:0.####},{slash.scale.z:0.####})");
        }

        var poly = go.GetComponent<PolygonCollider2D>();
        if (poly != null)
        {
            sb.AppendLine($"        polygon points={poly.points.Length} " +
                          string.Join(" ", poly.points.Select(p => $"({p.x:0.##},{p.y:0.##})")));
        }

        var travel = go.GetComponent<NailSlashTravel>();
        if (travel != null)
        {
            sb.AppendLine($"        NailSlashTravel dist={travel.travelDistance} dur={travel.travelDuration} " +
                          $"recoil={travel.recoilDistance} groundedY={travel.groundedYOffset} " +
                          $"impact={travel.impactPrefab?.name} thunker={travel.terrainThunker?.name} " +
                          $"filler={travel.distanceFiller?.name} particles={travel.particles?.name} " +
                          $"bounce={travel.bouncePrefab?.name}");
        }

        if (damager != null)
        {
            sb.AppendLine($"        DamageEnemies damage={damager.damageDealt} useNailDamage={damager.useNailDamage} " +
                          $"nailMult={damager.nailDamageMultiplier} magMult={damager.magnitudeMult} attackType={damager.attackType}");
        }
    }

    private static void DumpEffects(StringBuilder sb)
    {
        sb.AppendLine("=== SHAMAN RUNE EFFECTS (HeroShamanRuneEffect) ===");
        Try(sb, "count", () =>
        {
            var all = UnityEngine.Object.FindObjectsOfType<HeroShamanRuneEffect>(true);
            return all.Length.ToString(CultureInfo.InvariantCulture);
        });
        SafeEach(sb, () => UnityEngine.Object.FindObjectsOfType<HeroShamanRuneEffect>(true)
            .Select(e => $"  on {PathOf(e.gameObject)} rune={e.rune?.name} damager={PathOf(e.damager?.gameObject)} " +
                         $"spawnEffect={e.runeSpawnEffect?.name} delay={e.spawnDelay} mult={e.spawnMult}"));

        sb.AppendLine("=== NAIL SLASH TRAVEL OBJECTS ===");
        SafeEach(sb, () => UnityEngine.Object.FindObjectsOfType<NailSlashTravel>(true)
            .Select(t => $"  on {PathOf(t.gameObject)} dist={t.travelDistance} dur={t.travelDuration} " +
                         $"recoil={t.recoilDistance} impact={t.impactPrefab?.name}"));
        sb.AppendLine();
    }

    private static void SafeEach(StringBuilder sb, Func<IEnumerable<string>> items)
    {
        try
        {
            foreach (var line in items())
            {
                sb.AppendLine(line);
            }
        }
        catch (Exception e)
        {
            sb.AppendLine($"  <error {e.GetType().Name}: {e.Message}>");
        }
    }

    /// <summary>Hero transform tree with component names, for finding per-crest effect objects.</summary>
    private static void DumpHeroHierarchy(StringBuilder sb, HeroController hc, int maxDepth)
    {
        sb.AppendLine($"=== HERO HIERARCHY (depth {maxDepth}) ===");
        Walk(hc.transform, 0, maxDepth, sb);
        sb.AppendLine();
    }

    private static void Walk(Transform t, int depth, int maxDepth, StringBuilder sb)
    {
        if (depth > maxDepth)
        {
            return;
        }

        var components = string.Join(",", t.GetComponents<Component>()
            .Where(c => c != null)
            .Select(c => c.GetType().Name)
            .Where(n => n is not ("Transform" or "MeshFilter" or "MeshRenderer" or "SpriteRenderer" or "AudioSource" or "Animator")));

        sb.AppendLine($"{new string(' ', depth * 2)}{t.name} {(t.gameObject.activeSelf ? "" : "[off]")} {{{components}}}");

        for (var i = 0; i < t.childCount; i++)
        {
            Walk(t.GetChild(i), depth + 1, maxDepth, sb);
        }
    }

    private static void DumpAllConfigs(StringBuilder sb, HeroController? hc)
    {
        var configs = new List<HeroControllerConfig>();
        void Collect(HeroController.ConfigGroup[]? groups)
        {
            if (groups == null)
            {
                return;
            }

            foreach (var g in groups)
            {
                if (g?.Config != null && !configs.Contains(g.Config))
                {
                    configs.Add(g.Config);
                }
            }
        }

        Collect(hc?.configs);
        Collect(hc?.specialConfigs);

        sb.AppendLine($"=== DISTINCT HERO CONFIGS ({configs.Count}) ===");
        foreach (var c in configs)
        {
            sb.AppendLine($"[{Tag(c)}] cls={c.GetType().Name}");
            sb.AppendLine($"    attackDuration={c.AttackDuration} quickAttackSpeedMult={c.QuickAttackSpeedMult} " +
                          $"attackRecovery={c.AttackRecoveryTime} attackCooldown={c.AttackCooldownTime} quickCooldown={c.QuickAttackCooldownTime}");
            sb.AppendLine($"    canBind={c.CanBind} downSlashType={c.DownSlashType} " +
                          $"animLib={(c.heroAnimOverrideLib == null ? "<null>" : c.heroAnimOverrideLib.name)}");
            sb.AppendLine();
        }
    }

    private static void DumpHeroState(StringBuilder sb, HeroController hc)
    {
        sb.AppendLine("=== HERO STATE ===");
        Try(sb, "warriorState.IsInRageMode", () => hc.warriorState.IsInRageMode.ToString());
        Try(sb, "reaperState.IsInReaperMode", () => hc.reaperState.IsInReaperMode.ToString());
        Try(sb, "hunterUpgState.CurrentMeterHits", () => hc.hunterUpgState.CurrentMeterHits.ToString());
        Try(sb, "isWandererLucky", () => hc.IsWandererLucky.ToString());
        Try(sb, "playerData.health/max", () => $"{PlayerData.instance.health}/{PlayerData.instance.CurrentMaxHealth}");
        Try(sb, "playerData.silk", () => PlayerData.instance.silk.ToString());
        sb.AppendLine();
    }

    private static void DumpCrestListInternals(StringBuilder sb)
    {
        sb.AppendLine("=== CREST LIST INTERNALS ===");
        Try(sb, "crestList", () =>
        {
            var list = ManagerSingleton<ToolItemManager>.Instance?.crestList;
            return list == null
                ? "<null>"
                : $"count={list.Count} names=[{string.Join(", ", list.Where(c => c != null).Select(c => c.name))}]";
        });
        sb.AppendLine();
    }

    // ------------------------------------------------------------- helpers

    private static void Try(StringBuilder sb, string label, Func<string> get)
    {
        try
        {
            sb.AppendLine($"  {label} = {get()}");
        }
        catch (Exception e)
        {
            sb.AppendLine($"  {label} = <error {e.GetType().Name}: {e.Message}>");
        }
    }

    private static string Tag(UnityEngine.Object? o)
    {
        return o == null ? "<null>" : $"{o.name}#{o.GetInstanceID()}";
    }

    private static string Sprite(Sprite? s)
    {
        return s == null ? "<null>" : $"{s.name}({s.rect.width}x{s.rect.height})";
    }

    private static string PathOf(GameObject? go)
    {
        if (go == null)
        {
            return "<null>";
        }

        var t = go.transform;
        var parts = new List<string>();
        while (t != null)
        {
            parts.Add(t.name);
            t = t.parent;
        }

        parts.Reverse();
        return string.Join("/", parts);
    }

    private static string Describe(LocalisedString s) => $"sheet='{s.Sheet}' key='{s.Key}'";

    private static string SafeToString(LocalisedString s)
    {
        try
        {
            return s.ToString();
        }
        catch (Exception e)
        {
            return $"<error {e.Message}>";
        }
    }
}
