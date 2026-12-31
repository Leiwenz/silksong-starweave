using System;
using BepInEx.Configuration;
using HarmonyLib;
using UnityEngine;
using UnityEngine.SceneManagement;
using GlobalEnums;

namespace HornetCrest;

internal static class StarStep
{
    private const string Id = "io.github.chenkehan.hornetcrest.star";
    private static ConfigEntry<bool>? _enabled, _step;
    private static ConfigEntry<KeyCode>? _shortcut, _padButton, _toggle;
    private static HeroController? _owner;
    private static PlayerData? _profile;
    private static CrestTier _tier;
    private static int _scene, _starts, _credits;
    private static bool _ready, _holding, _faulted, _cloak, _wings;
    private static Vector2 _aim, _facing;
    private static StarSkein _line;
    private static StarWake? _trail;
    private static float _lastAction, _path, _lastAimY;

    internal static string Describe() =>
        $"step={(_faulted ? "fault" : _tier.ToString())} left={_line.Left:0.00}/{_line.Limit:0.00} flying={_line.Taut} launches={_starts} catches={_credits} path={_path:0.0}";

    internal static void Install(ConfigFile file)
    {
        try
        {
            _enabled = file.Bind("StarWeave","Enabled",true,"织星总开关。关闭后保留旧有纹章能力与原来的成长。");
            _step = file.Bind("StarWeave","SilkStep",true,"启用牵星。按住快捷键，方向操控。落地、攀墙或打中敌人可以续丝。");
            _shortcut = file.Bind("StarWeave","StepKey",KeyCode.LeftShift,"牵星按键。可改成不与自定义动作冲突的按键，None 关闭。");
            _padButton = file.Bind("StarWeave","StepButton",KeyCode.JoystickButton9,"手柄牵星键。右摇杆可单独瞄准，None 关闭。");
            _toggle = file.Bind("StarWeave","ToggleKey",KeyCode.F7,"开关本次新增的织星能力。");
            var harmony = new Harmony(Id);
            StarCombat.Install(harmony,file);
            harmony.Patch(AccessTools.Method(typeof(HeroController),"FixedUpdate"),
                postfix:new HarmonyMethod(typeof(StarStep),nameof(PhysicsStep)));
            _ready = true;
            Plugin.Log($"star weave enabled={_enabled.Value}, step={_shortcut.Value}, pad={_padButton.Value}");
        }
        catch (Exception e)
        {
            Harmony.UnpatchID(Id);
            Plugin.LogError("star weave install failed, retaining the base crest: " + e);
        }
    }

    private static bool Held(KeyCode key) => key != KeyCode.None && Application.isFocused && Input.GetKey(key);

    internal static void Tick(HeroController? h)
    {
        if (!_ready) return;
        try
        {
            if (_toggle != null && _toggle.Value != KeyCode.None && Application.isFocused && Input.GetKeyDown(_toggle.Value))
            {
                _enabled!.Value = !_enabled.Value;
                VfxSettings.Notify(_enabled.Value ? "织星  ·  开启" : "织星  ·  关闭");
            }
            bool active = _enabled!.Value;
            StarCombat.Tick(h,active);
            var tier = active && !_faulted && _step!.Value ? CrestTiers.Current : CrestTier.None;
            if (tier == CrestTier.None || h == null || !h.isActiveAndEnabled || !h.isGameplayScene ||
                h.cState == null || h.cState.dead || h.playerData == null || h.playerData.health <= 0)
            {
                if (_tier != CrestTier.None) Detach();
                return;
            }
            var p = h.playerData;
            int scene = SceneManager.GetActiveScene().handle;
            if (h != _owner || !ReferenceEquals(p,_profile) || _tier != tier || scene != _scene ||
                _cloak != p.hasBrolly || _wings != p.hasDoubleJump)
            {
                Detach();
                _owner=h; _profile=p; _tier=tier; _scene=scene; _cloak=p.hasBrolly; _wings=p.hasDoubleJump;
                _line.Reset((int)tier,_cloak,_wings);
            }
            if (h.IsPaused() || Time.timeScale <= 0 || !h.CanInput() || h.controlReqlinquished)
            {
                _holding = false;
                _trail?.Hide();
                return;
            }
            var actions = GameManager.instance?.inputHandler?.inputActions;
            if (actions == null) { _holding = false; return; }
            _holding = Held(_shortcut!.Value) || Held(_padButton!.Value) || actions.Evade.IsPressed;
            if (_holding)
            {
                _aim = new Vector2(actions.RsRight.Value - actions.RsLeft.Value, actions.RsUp.Value - actions.RsDown.Value);
                if (_aim.sqrMagnitude < .14f)
                    _aim = new Vector2(actions.Right.Value - actions.Left.Value, actions.Up.Value - actions.Down.Value);
                if (_aim.sqrMagnitude < .06f)
                    _aim = h.cState.onGround ? Vector2.up : Vector2.zero;
                else _aim = Vector2.ClampMagnitude(_aim,1f);
            }
            if (_line.Taut) _lastAction=Time.time;
            if (_line.Taut || (_trail != null && Time.time - _lastAction < .22f))
            {
                _trail ??= new StarWake(h);
                _trail.Draw(h.transform.position, _facing,_line.Ratio,_line.Taut ? 1f : 1f - (Time.time - _lastAction)/.22f);
            }
            else _trail?.Hide();
        }
        catch (Exception e) { Fault(e); }
    }

    private static void PhysicsStep(HeroController __instance)
    {
        if (_tier == CrestTier.None || _owner != __instance || _faulted) return;
        try
        {
            var h = __instance;
            var s = h.cState;
            if (s == null || !h.CanInput() || h.controlReqlinquished || h.IsInputBlocked() || !h.isGameplayScene ||
                h.hero_state == ActorStates.no_input || h.hero_state == ActorStates.hard_landing ||
                !ReferenceEquals(_profile,h.playerData) || _tier != CrestTiers.Current || _scene != SceneManager.GetActiveScene().handle ||
                s.isInCutsceneMovement || s.isCaptured || s.transitioning || s.dead || s.hazardDeath || s.hazardRespawning ||
                s.recoilFrozen || s.recoiling || s.isFrostDeath || s.isMaggoted || s.swimming || s.inAcid || s.casting ||
                s.isBinding || s.focusing || s.dashing || s.superDashing || s.backDashing || s.airDashing || s.downSpiking ||
                s.isToolThrowing || s.mantling || s.isInCancelableFSMMove || s.spellQuake || s.freezeCharge || s.parrying ||
                s.wallScrambling || s.inWalkZone || s.onConveyor || s.onConveyorV || h.rb2d == null || !h.rb2d.simulated ||
                ToolItemManager.ActiveState == ToolsActiveStates.Cutscene)
            {
                _line.Release();
                return;
            }
            var dt=Time.fixedDeltaTime;
            bool was = _line.Taut;
            bool moving = _line.Pull(_holding,s.onGround,s.wallSliding || s.wallClinging,_aim.y,dt);
            var body=h.rb2d;
            if (!moving)
            {
                // Brake only our ascent. Never suppress a launch from a bounce, updraft or jump.
                if (was && _lastAimY>0f && !s.jumping && !s.doubleJumping && !s.bouncing && !s.inUpdraft &&
                    body.linearVelocity.y>3f && body.linearVelocity.y <= _lastAimY+.5f)
                    body.linearVelocity = new Vector2(body.linearVelocity.x,3f);
                return;
            }
            if (!was) _starts++;
            if (_aim.sqrMagnitude > .01f) _facing = _aim.normalized;
            else if (_facing.sqrMagnitude < .01f) _facing=Vector2.up;
            // A finite pull. Unity retains the same rigid body, collision filters and terrain.
            var speed = 22f + 3f*((int)_tier-1) + (h.playerData.hasDash ? 3f : 0f);
            var velocity = _aim*speed;
            velocity.y -= Physics2D.gravity.y*body.gravityScale*dt;
            if (_aim.sqrMagnitude < .01f) velocity.y -= .85f;
            _lastAimY=velocity.y;
            body.linearVelocity=velocity;
            _path+=dt*_aim.magnitude*speed;
        }
        catch (Exception e) { Fault(e); }
    }
    internal static void OnHit(HeroController hero)
    {
        if (_tier == CrestTier.None || hero != _owner || hero.cState.onGround || hero.IsPaused()) return;
        float before = _line.Left;
        _line.Catch(Time.time);
        if (_line.Left > before) _credits++;
    }
    private static void Fault(Exception e)
    {
        if (!_faulted) Plugin.LogError("star step suspended: "+e);
        _faulted = true;
        Detach();
    }
    private static void Detach()
    {
        _owner=null; _profile=null; _tier=CrestTier.None; _line=default; _holding=false;
        _trail?.Release(); _trail=null; _aim=_facing=Vector2.zero; _lastAimY=0;
    }
    internal static void Uninstall()
    {
        if (!_ready) return;
        _ready=false;
        Detach();
        StarCombat.Clear();
        Harmony.UnpatchID(Id);
    }
}
