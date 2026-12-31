using System;
using System.Linq;
using BepInEx.Configuration;
using GlobalEnums;
using HarmonyLib;
using UnityEngine;
using UnityEngine.SceneManagement;

namespace HornetCrest;

// Direct access through a partial class avoids invoking any native patch or game process.
internal static partial class StarCombat
{
    private static int _checks;
    private static readonly ConfigFile Options = new();
    private static HeroController Player = new GameObject().Add<HeroController>();

    private static void Check(bool ok, string description)
    {
        if (!ok || _faulted) throw new InvalidOperationException(description + " " + Describe());
        Console.WriteLine($"PASS {++_checks:D2} {description}");
    }

    private static void Fresh(CrestTier tier = CrestTier.Weave)
    {
        Clear();
        Player = new GameObject().Add<HeroController>();
        CrestTiers.Current = tier;
        Physics2D.Hits = [];
        Physics2D.Bodies = [];
        Time.time += 1;
        StarWeaveSystem.Tick(Player);
    }

    private static void Fill()
    {
        for (int i = 0; i < 3; ++i)
        {
            int credited = 0;
            _meter.Reward(ref credited, false, Time.time);
        }
        if (_meter.Knots != 3) throw new InvalidOperationException("Test setup expected three knots");
    }

    private static void Attack(AttackDirection direction = AttackDirection.normal)
    {
        Player.cState.attackCount++;
        AfterSwing(Player, direction);
    }

    private static void Step(float seconds = .02f)
    {
        Time.time += seconds;
        Time.deltaTime = seconds;
        StarWeaveSystem.Tick(Player);
    }

    private static GameObject Enemy(PhysLayers layer = PhysLayers.ENEMIES)
    {
        var go = new GameObject(layer);
        go.Add<DamageHero>();
        go.Add<HealthManager>();
        go.Add<Collider2D>().bounds = new Bounds(new(2, .12f));
        return go;
    }

    private static int Incoming(GameObject source, int amount = 1, HazardType type = HazardType.ENEMY,
        DamagePropertyFlags flags = DamagePropertyFlags.None)
    {
        Guard(Player, source, ref amount, type, flags);
        return amount;
    }

    private static void OptionsAndOwner()
    {
        var enabled = Options.Bind("StarWeave", "Enabled", false);
        var toggle = Options.Bind("StarWeave", "ToggleKey", KeyCode.Custom);
        var guard = Options.Bind("StarCombat", "AutoGuard", false);
        StarWeaveSystem.Install(Options);
        Fresh();
        Check(Harmony.Patches == 3 && _tier == CrestTier.None && !enabled.Value && !guard.Value,
            "install honors existing disabled combat and auto-guard values in config double");
        Input.Pressed = KeyCode.F7;
        Step();
        Check(_tier == CrestTier.None, "remapped toggle ignores F7");
        Application.isFocused = false;
        Input.Pressed = KeyCode.Custom;
        Step();
        Check(!enabled.Value, "unfocused application ignores toggle");
        Application.isFocused = true;
        Step();
        Input.Pressed = KeyCode.None;
        Fill();
        var foe = Enemy();
        Check(enabled.Value && Incoming(foe) == 1 && _meter.Knots == 3, "disabled auto-guard retains full knots");
        Attack(AttackDirection.upward);
        Check(_live == 7 && _meter.Knots == 0, "disabled guard leaves the seven-needle fan available");
        Input.Pressed = KeyCode.Custom;
        Step();
        Check(!enabled.Value && _live == 0 && _meter.ReadyAt == 0 && _swing == null, "disabling clears active combat state");
        toggle.Value = KeyCode.None;
        Step();
        Check(!enabled.Value, "None binding disables toggling");
        Input.Pressed = KeyCode.None;
        enabled.Value = guard.Value = true;

        Fresh();
        Fill();
        Attack();
        Player.paused = true;
        var previous = _swings;
        Attack();
        Check(Incoming(foe) == 1 && _meter.Knots == 3 && _swings == previous, "paused guards and attacks are rejected");
        Player.paused = false;
        SceneManager.Room++;
        Check(Incoming(foe) == 1, "stale room rejected before next tick");
        Step();
        Check(_live == 0 && _meter.Knots == 0 && _swings == previous, "room change clears needles and knots, totals persist");
        Fill();
        Player.playerData = new PlayerData();
        Check(Incoming(foe) == 1, "new player identity cannot use earlier knots");
        Step();
        Check(_meter.Knots == 0, "player identity refresh clears meter");
        Fill();
        CrestTiers.Current = CrestTier.Hunt;
        Check(Incoming(foe) == 1, "tier swap immediately invalidates previous charge");
        Step();
        Check(_meter.Knots == 0, "tier change clears charge");
        Fill();
        CrestTiers.Current = CrestTier.None;
        Step();
        Attack();
        Check(_tier == CrestTier.None && _live == 0 && _meter.Knots == 0, "unequipped Hunter cannot fire");
        Fresh();
        Fill();
        InteractManager.BlockingInteractable = new object();
        Step();
        InteractManager.BlockingInteractable = null;
        Check(_tier == CrestTier.None && _meter.Knots == 0, "blocking interaction clears state");
        Fresh();
        Fill();
        Player.cState.isInCutsceneMovement = true;
        Step();
        Check(_tier == CrestTier.None && _meter.Knots == 0, "cutscene clears state");
    }

    private static void Shield()
    {
        Fresh();
        Fill();
        var enemy = Enemy();
        var source = enemy.GetComponent<DamageHero>();
        var start = _guards;
        void Rejected(int dealt, int expected, string label) =>
            Check(dealt == expected && _guards == start && _meter.Knots == 3, label);
        Rejected(Incoming(enemy, 0), 0, "zero damage");
        Rejected(Incoming(enemy, 5), 5, "damage above four");
        Rejected(Incoming(enemy, 2, HazardType.SPIKES), 2, "terrain hazard");
        Rejected(Incoming(enemy, flags: DamagePropertyFlags.Special), 1, "flagged damage");
        Rejected(Incoming(null!), 1, "missing damage source");
        Rejected(Incoming(new GameObject()), 1, "missing DamageHero component");
        Rejected(Incoming(Enemy(PhysLayers.INTERACTIVE_OBJECT)), 1, "noncombat layer");
        source.damagePropertyFlags = DamagePropertyFlags.Self;
        Rejected(Incoming(enemy), 1, "self-damage source");
        source.damagePropertyFlags = DamagePropertyFlags.None;
        source.damageDealt = 5;
        Rejected(Incoming(enemy), 1, "source above four even when incoming value was lowered");
        source.damageDealt = 1;
        Player.takeNoDamage = true;
        Rejected(Incoming(enemy), 1, "no-damage state");
        Player.takeNoDamage = false;
        Player.damageMode = DamageMode.OTHER;
        Rejected(Incoming(enemy), 1, "nonstandard damage mode");
        Player.damageMode = DamageMode.FULL_DAMAGE;
        BossSceneController.IsBossScene = true;
        BossSceneController.Instance.BossLevel = 2;
        Rejected(Incoming(enemy), 1, "boss difficulty tier two");
        BossSceneController.IsBossScene = false;
        Time.time = _meter.ExpiresAt;
        Check(Incoming(enemy) == 1 && _meter.Knots == 0 && _guards == start, "expiration is enforced even between ticks");
        foreach (var layer in new[] { PhysLayers.ENEMIES, PhysLayers.ENEMY_ATTACK, PhysLayers.PROJECTILES })
        {
            Fresh();
            Fill();
            var attacker = Enemy(layer);
            Check(Incoming(attacker, 4) == 0 && _meter.Knots == 0 && _meter.ReadyAt == Time.time + 4.5f,
                $"four-point guard consumes three knots on {layer}");
            var before = _bursts;
            Attack(AttackDirection.upward);
            Check(Incoming(attacker, 1) == 1 && _bursts == before && _live == 3, "guard cannot double-spend into another guard or burst");
        }
        Fresh();
        Fill();
        Attack(AttackDirection.upward);
        Check(Incoming(enemy) == 1 && _meter.ReadyAt == Time.time + .65f, "fan consumes the guard payment before damage");
    }

    private static void Blade(GameObject enemy, GameObject blade, int hpLoss, bool first = true)
    {
        var body = enemy.GetComponent<HealthManager>();
        BeforeBladeHit(body, new HitInstance { Source = blade, AttackType = AttackTypes.Nail, IsFirstHit = first }, out var pending);
        body.Hit(new HitInstance { DamageDealt = hpLoss });
        AfterBladeHit(pending);
    }

    private static void AttackCases()
    {
        foreach (var tier in new[] { CrestTier.Blade, CrestTier.Hunt, CrestTier.Weave })
        {
            Fresh(tier);
            int n = (int)tier;
            Attack();
            AfterSwing(Player, AttackDirection.normal);
            Check(_live == (n == 3 ? 3 : 1) && Needles[0].Damage == 14 + n * 2, $"{tier} starts one volley per new attack count");
            Fill();
            int oldShots = _shots;
            Attack(AttackDirection.upward);
            Check(_shots - oldShots == 4 + n && _meter.Knots == 0, $"{tier} full upward attack pays for {4+n} shots");
        }
        Fresh();
        Player.cState.wallSliding = true;
        Attack();
        Check(Needles[0].Axis.x == -1, "wall attack reverses horizontal direction");
        var target = Enemy();
        var blade = Player.currentSlashDamager.gameObject;
        Blade(target, new GameObject(), 1);
        Blade(target, blade, 1, false);
        Blade(target, blade, 0);
        Check(_meter.Knots == 0, "other wave, repeat contact and no HP loss do not charge");
        Blade(target, blade, 1);
        Blade(target, blade, 1);
        Check(_meter.Knots == 1, "one blade swing cannot charge twice");
        target.GetComponent<HealthManager>().hp = 1;
        Physics2D.Hits = [new(target.GetComponent<Collider2D>(), .2f)];
        Step();
        Check(_meter.Knots == 2, "same swing projectile kill upgrades blade credit exactly once");
        Fresh();
        Attack();
        Step(.56f);
        Blade(Enemy(), Player.currentSlashDamager.gameObject, 1);
        Check(_meter.Knots == 0, "late contact after blade window is ignored");
        Fresh();
        Fill();
        Attack(AttackDirection.upward);
        var burstTarget = Enemy();
        Physics2D.Hits = [new(burstTarget.GetComponent<Collider2D>(), .2f)];
        Step(.2f);
        Check(_meter.Knots == 0 && burstTarget.GetComponent<HealthManager>().HitCalls == 7, "fan contacts do not recharge knots");
    }

    private static void ContactsAndAim()
    {
        var body = Enemy();
        var actor = body.GetComponent<HealthManager>();
        var collider = body.GetComponent<Collider2D>();
        var terrain = new GameObject(PhysLayers.TERRAIN).Add<Collider2D>();
        void Contact(string label, bool shouldHit, params RaycastHit2D[] contacts)
        {
            Fresh(CrestTier.Blade);
            var before = actor.HitCalls;
            Physics2D.Hits = contacts;
            Attack();
            Step();
            Check(actor.HitCalls == before + (shouldHit ? 1 : 0) && _meter.Knots == (shouldHit ? 1 : 0), label);
        }
        var foe = new RaycastHit2D(collider, .2f);
        var wall = new RaycastHit2D(terrain, .2f);
        Contact("enemy then wall at equal distance stops needle", false, foe, wall);
        Contact("wall then enemy at equal distance stops needle", false, wall, foe);
        Contact("nearer enemy gets a normal hit", true, new RaycastHit2D(terrain, .4f), foe);
        Check(actor.Last.AttackType == AttackTypes.NailBeam && actor.Last.SilkGeneration == HitSilkGeneration.None &&
            actor.Last.IsHeroDamage && actor.Last.DamageDealt == 16, "native Hit receives beam type, scaled damage and no silk generation");
        Contact("saturated sweep fails closed", false, Enumerable.Repeat(foe, Contacts.Length).ToArray());
        actor.Block = true;
        Contact("directional block prevents Hit", false, foe);
        actor.Block = false;
        actor.immuneToBeams = true;
        Contact("beam immunity prevents Hit", false, foe);
        actor.immuneToBeams = false;
        body.GetComponent<DamageHero>().isActiveAndEnabled = false;
        Contact("nonhostile health object is excluded", false, foe);
        body.GetComponent<DamageHero>().isActiveAndEnabled = true;
        body.Add<NPCControlBase>();
        Contact("dialogue NPC is excluded even with damage component", false, foe);
        Fresh();
        var front = Enemy().GetComponent<Collider2D>();
        var back = Enemy().GetComponent<Collider2D>();
        back.bounds = new Bounds(new(-1f, 0));
        Physics2D.Bodies = [back, front];
        Check(Aim(default, new(1, 0), 10, false) == front, "closer enemy behind hero does not take the lock");
        Physics2D.Hits = [wall];
        Check(Aim(default, new(1, 0), 10, false) == null, "terrain blocks the target lock");
        terrain.transform.parent = Player.transform;
        Check(Aim(default, new(1, 0), 10, false) == front, "own attack hierarchy does not block target lock");
    }

    public static void Main()
    {
        OptionsAndOwner();
        Shield();
        AttackCases();
        ContactsAndAim();
        StarWeaveSystem.Uninstall();
        Check(Harmony.Patches == 0 && _owner == null && _live == 0, "uninstall clears state and requests hook removal");
        Console.WriteLine($"RESULT {_checks} assertions passed with synthetic events. No native runtime or game files.");
        // A same-process reload is not supported. Report the observation separately from passing tests.
        StarWeaveSystem.Install(new ConfigFile());
        Console.WriteLine($"OBSERVATION hooks requested after same-process uninstall/install: {Harmony.Patches}/3");
        StarWeaveSystem.Uninstall();
    }
}
