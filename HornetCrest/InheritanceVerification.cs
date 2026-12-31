using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using GlobalSettings;
using HarmonyLib;
using HutongGames.PlayMaker.Actions;
using UnityEngine;

namespace HornetCrest;

internal static class InheritanceVerification
{
    private static bool _running;
    internal static IEnumerator NoticePreview(string id)
    {
        var msg = CrestAbilityNotices.Preview(ToolItemManager.GetCrestByName(id));
        if (msg == null) yield break;
        yield return new WaitForSecondsRealtime(1f);
        Plugin.Log($"notice preview: bounds={msg.nameText.rectTransform.rect} font={msg.nameText.fontSize} text={msg.nameText.text}");
        HunterHudRig.Capture();
        File.Copy(Path.Combine(Plugin.ShotDir, "codex-hud-capture.png"), Path.Combine(Plugin.ShotDir, "notice-preview.png"), true);
    }
    internal static IEnumerator OpenInventory()
    {
        if (GameManager.instance.isPaused)
        {
            UIManager.instance.TogglePauseGame();
            yield return new WaitForSecondsRealtime(.8f);
        }
        InventoryPaneList.SetNextOpen("Tools");
        foreach (var fsm in Resources.FindObjectsOfTypeAll<PlayMakerFSM>().Where(f => f.gameObject.scene.IsValid() && f.FsmName == "Inventory Control"))
        {
            Plugin.Log($"inventory state={fsm.ActiveStateName} active={fsm.gameObject.activeInHierarchy}");
            foreach (var state in fsm.FsmStates)
                Plugin.Log($"inventory state {state.Name}: {string.Join(",", state.Transitions.Select(t => t.EventName + "->" + t.ToState))} actions={string.Join(",", state.Actions.Select(a => a.GetType().Name))}");
            var listener = fsm.FsmStates.First(s => s.Name == fsm.ActiveStateName).Actions.OfType<ListenForInventory>().FirstOrDefault();
            if (listener != null) { fsm.SendEvent(listener.wasPressed.Name); Plugin.Log("inventory input event sent"); }
        }
    }
    internal static IEnumerator ToolToggles()
    {
        if (_running || HeroController.instance == null || !HeroController.instance.isGameplayScene || !CrestTiers.IsWorn) yield break;
        _running = true;
        var player = PlayerData.instance;
        var disabled = new List<string>(CrestInheritance.Get(player).DisabledTools);
        var bench = player.atBench;
        var silk = player.silk;
        var states = ToolItemManager.GetAllTools().Where(t => t != null).ToDictionary(t => t, t => t.SavedData);
        void Check(bool ok, string text) { if (!ok) throw new Exception("tool toggle failed: " + text); Plugin.Log("tool toggle PASS " + text); }
        try
        {
            foreach (var manager in Resources.FindObjectsOfTypeAll<InventoryItemToolManager>())
                if (manager.gameObject.scene.IsValid()) manager.UpdateList();
            foreach (var type in new[] { ToolItemType.Yellow, ToolItemType.Blue })
            {
                var item = Resources.FindObjectsOfTypeAll<InventoryItemTool>().First(i => i.ItemData != null &&
                    i.ToolType == type && i.ItemData.IsUnlockedNotHidden && i.GetComponentInParent<InventoryItemToolManager>(true) != null && i.gameObject.scene.IsValid());
                var tool = item.ItemData;
                var manager = item.GetComponentInParent<InventoryItemToolManager>(true);
                player.atBench = true;
                InnateToolSelection.SetEnabled(tool, true);
                Check(tool.IsEquippedHud, "initially equipped " + tool.name);
                Check(item.Submit(), "native inventory confirm unequips " + tool.name);
                Check(!tool.IsEquipped && !tool.IsEquippedHud, "gameplay and inventory disabled " + tool.name);
                var save = SaveDataUtility.DeserializeSaveData<PlayerData>(SaveDataUtility.SerializeSaveData(player));
                Check(CrestInheritance.Get(save).DisabledTools.Contains(tool.name), "unequipped selection survives save " + tool.name);
                Check(item.Submit() && tool.IsEquippedHud, "native inventory confirm re-equips " + tool.name);
                Check(manager.EquipState == InventoryItemToolManager.EquipStates.None, "no slot placement mode " + tool.name);
                yield return null;
            }
            var reserve = ToolItemManager.GetAllTools().First(t => t.name == "Reserve Bind");
            InnateToolSelection.SetEnabled(reserve, false);
            Check(!CrestGatePatches.ReplenishmentTools(new List<ToolItem>()).Contains(reserve), "unequipped reserve excluded from replenishment");
            var independent = SaveDataUtility.DeserializeSaveData<PlayerData>("{}");
            Check(CrestInheritance.Get(independent).DisabledTools.Count == 0, "new save defaults independent");
            Plugin.Log("tool toggle verification completed");
        }
        finally
        {
            CrestInheritance.Get(player).DisabledTools = disabled;
            player.atBench = bench;
            foreach (var pair in states) pair.Key.SavedData = pair.Value;
            ToolItemManager.SendEquippedChangedEvent(true);
            player.silk = silk;
            foreach (var manager in Resources.FindObjectsOfTypeAll<InventoryItemToolManager>())
                if (manager.gameObject.scene.IsValid() && manager.crestList != null) manager.RefreshTools(false, false);
            _running = false;
        }
    }
    internal static IEnumerator Craft()
    {
        if (_running || HeroController.instance == null || !HeroController.instance.isGameplayScene || !CrestTiers.IsWorn || !HudCanvas.IsVisible) yield break;
        _running = true;
        var hero = HeroController.instance; var p = PlayerData.instance;
        var silk = p.silk; var shards = p.ShellShards; var hp = p.health;
        var equippedSlots = p.ToolEquips.GetData(p.CurrentCrestID).Slots;
        var originalSlot = equippedSlots[0];
        var tools = ToolItemManager.GetAllTools().Where(t => t != null).ToDictionary(t => t, t => t.SavedData);
        var bind = hero.GetComponents<PlayMakerFSM>().First(f => f.FsmName == "Bind");
        void Check(bool ok, string text) { if (!ok) throw new Exception("craft check failed: " + text); Plugin.Log("craft PASS " + text); }
        try
        {
            CrestInheritance.DiagnosticOwned = new HashSet<string>();
            foreach (var state in new[] { "Can Quick Craft?", "Quick Craft?" })
                Check(!bind.FsmStates.First(s => s.Name == state).Actions.OfType<CheckIfCrestEquipped>().Single().IsTrue,
                    "unowned Mechanic blocked at " + state);
            CrestInheritance.DiagnosticOwned.Add("Toolmaster");
            foreach (var state in new[] { "Can Quick Craft?", "Quick Craft?" })
                Check(bind.FsmStates.First(s => s.Name == state).Actions.OfType<CheckIfCrestEquipped>().Single().IsTrue,
                    "acquired Mechanic allowed at " + state);
            yield return null;
            var tool = ToolItemManager.GetAllTools().First(t => t != null && t.IsUnlockedNotHidden && t.Type == ToolItemType.Red && t.ReplenishResource == ToolItem.ReplenishResources.Shard &&
                t.ReplenishUsage == ToolItem.ReplenishUsages.Percentage && t.BaseStorageAmount > 1);
            equippedSlots[0] = new ToolCrestsData.SlotData { EquippedTool = tool.name, IsUnlocked = true };
            ToolItemManager.SendEquippedChangedEvent(true);
            var data = tool.SavedData; data.AmountLeft = 0; tool.SavedData = data;
            p.silk = 9; p.ShellShards = 100;
            Check(ToolItemManager.TryReplenishTools(false, ToolItemManager.ReplenishMethod.QuickCraft), "native material eligibility");
            hero.RelinquishControlNotVelocity(); hero.StopAnimationControl();
            bind.FsmVariables.FindFsmBool("Was Up Pressed").Value = true;
            bind.FsmVariables.FindFsmBool("On Ground").Value = hero.cState.onGround;
            bind.FsmVariables.FindFsmInt("Current Silk Cost").Value = 9;
            bind.SetState("Quick Craft?");
            yield return new WaitForSecondsRealtime(.15f);
            var clip = hero.GetComponent<tk2dSpriteAnimator>().CurrentClip?.name;
            Check(clip != null && clip.StartsWith("Quick Craft"), "native quick crafting animation: " + clip);
            yield return new WaitForSecondsRealtime(2f);
            Check(tool.SavedData.AmountLeft > 0, "tool actually replenished " + tool.name + "=" + tool.SavedData.AmountLeft);
            Check(p.ShellShards < 100, "native shards consumed: " + (100 - p.ShellShards));
            Check(p.silk < 9, "native silk consumed");
            Check(bind.ActiveStateName == "Idle", "craft returns to Idle");
            Plugin.Log("craft verification completed");
        }
        finally
        {
            bind.SetState("Cancel All");
            equippedSlots[0] = originalSlot;
            foreach (var pair in tools) pair.Key.SavedData = pair.Value;
            p.silk = silk; p.ShellShards = shards; p.health = hp;
            CrestInheritance.DiagnosticOwned = null;
            hero.RegainControl(); hero.StartAnimationControl(); hero.AffectedByGravity(true);
            InheritedMoveset.Update(hero); ToolItemManager.ReportAllBoundAttackToolsUpdated();
            _running = false;
        }
    }
    internal static IEnumerator EmptyHud()
    {
        if (_running || HeroController.instance == null || PlayerData.instance == null) yield break;
        _running = true;
        var p = PlayerData.instance; var silk = p.silk;
        try
        {
            foreach (var amount in new[] { 0, 1, 8, 9, silk })
            {
                p.silk = amount;
                GameCameras.instance.silkSpool.RefreshSilk();
                yield return new WaitForSecondsRealtime(.9f);
                var rig = Resources.FindObjectsOfTypeAll<HunterHudRig>().FirstOrDefault();
                Plugin.Log($"empty hud silk={amount}: {rig?.Describe()}");
                HunterHudRig.Capture();
                File.Copy(Path.Combine(Plugin.ShotDir, "codex-hud-capture.png"), Path.Combine(Plugin.ShotDir, $"silk-{amount}.png"), true);
            }
        }
        finally { p.silk = silk; GameCameras.instance.silkSpool.RefreshSilk(); _running = false; }
    }

    internal static IEnumerator Effects()
    {
        if (_running || HeroController.instance == null || !HeroController.instance.isGameplayScene || !CrestTiers.IsWorn) yield break;
        _running = true;
        var hero = HeroController.instance; var p = PlayerData.instance;
        var silk = p.silk; var hp = p.health; var position = hero.transform.position;
        var warrior = hero.warriorState; var reaper = hero.reaperState;
        var stage = ComboStages.Stage; var progress = ComboStages.Progress;
        var bind = hero.GetComponents<PlayMakerFSM>().First(f => f.FsmName == "Bind");
        var specials = hero.GetComponents<PlayMakerFSM>().First(f => f.FsmName == "Silk Specials");
        var arts = hero.GetComponents<PlayMakerFSM>().First(f => f.FsmName == "Nail Arts");
        void Check(bool ok, string text) { if (!ok) throw new Exception("effects check failed: " + text); Plugin.Log("effects PASS " + text); }
        try
        {
            CrestInheritance.DiagnosticOwned = new HashSet<string>(CrestInheritance.Supported);
            CrestInheritance.DiagnosticOrder = new List<string>(CrestInheritance.Supported);
            yield return null;
            hero.BindCompleted();
            Check(hero.WarriorState.IsInRageMode && hero.ReaperState.IsInReaperMode, "Beast + Reaper simultaneous");
            var witch = hero.GetComponentInChildren<WitchBindEffects>(true);
            Check(witch != null && witch.gameObject.activeInHierarchy, "Witch roots simultaneous");
            Check(InheritedSpellEffects.CastCount > 0 && GameObject.Find("Inherited Silk Storm") != null, "both Shaman spell effects simultaneous");
            Check(p.silk == silk, "attached spells cost zero silk");
            yield return null;
            var rune = GameObject.Find("Inherited Silk Storm").GetComponentsInChildren<HeroShamanRuneEffect>(true).First(r => r.damager != null);
            rune.Refresh();
            var boosted = rune.damager.DamageMultiplier;
            Check(Mathf.Abs(boosted - rune.initialDamageMult * Gameplay.SpellCrestRuneDamageMult) < .0001f,
                "Shaman native spell multiplier=" + Gameplay.SpellCrestRuneDamageMult);
            CrestInheritance.DiagnosticOwned.Remove("Spell"); rune.Refresh();
            Check(Mathf.Abs(rune.damager.DamageMultiplier - rune.initialDamageMult) < .0001f, "unowned Shaman has no spell bonus");
            Check(!InheritedSpellEffects.TryDash(hero), "unowned Shaman cannot replace dash");
            CrestInheritance.DiagnosticOwned.Add("Spell"); rune.Refresh(); rune.Refresh();
            Check(Mathf.Abs(rune.damager.DamageMultiplier - boosted) < .0001f, "spell bonus does not accumulate on refresh");
            p.health = Mathf.Max(1, p.maxHealth - 2);
            var before = p.health;
            AccessTools.Method(typeof(WitchBindEffects), "OnDamagedEnemy").Invoke(witch, null);
            Check(p.health == before + 1, "Witch hit heals one mask");
            p.health = hp;
            yield return new WaitForSecondsRealtime(.9f);
            Check(GameObject.Find("Inherited Silk Storm") == null, "storm lifetime cleanup");
            var timeAction = bind.FsmStates.First(s => s.Name == "Set Normal").Actions.OfType<SetFloatValue>().First(a => a.floatVariable.Name == "Bind Time");
            timeAction.OnEnter();
            Check(Mathf.Abs(timeAction.floatVariable.Value - .5025f) < .0001f, "native bind action applies acquisition order");
            var craftGate = bind.FsmStates.First(s => s.Name == "Can Quick Craft?").Actions.OfType<CheckIfCrestEquipped>().First();
            Check(craftGate.IsTrue, "Mechanic quick crafting branch enabled");
            var gates = arts.FsmStates.First(s => s.Name == "Antic Type").Actions.OfType<CheckIfCrestEquipped>().ToArray();
            Check(gates.Single(a => (a.Crest.Value as ToolCrest)?.name == "Toolmaster").IsTrue &&
                !gates.Single(a => (a.Crest.Value as ToolCrest)?.name == "Wanderer").IsTrue, "Mechanic charge selected with Wanderer basic attacks");
            hero.RelinquishControlNotVelocity(); hero.StopAnimationControl();
            arts.SetState("Get Charge Slash");
            yield return new WaitForSecondsRealtime(.15f);
            Plugin.Log("effects charge mid: " + arts.ActiveStateName + " clip=" + hero.GetComponent<tk2dSpriteAnimator>().CurrentClip?.name);
            yield return new WaitForSecondsRealtime(1.8f);
            Check(arts.ActiveStateName == "Inactive", "Mechanic charge animation returns control");
            hero.transform.position = position;
            Check(InheritedSpellEffects.TryDash(hero), "Shaman replaces dash with native Silk Charge");
            yield return new WaitForSecondsRealtime(.13f);
            Plugin.Log("effects dash mid: " + specials.ActiveStateName + " clip=" + hero.GetComponent<tk2dSpriteAnimator>().CurrentClip?.name);
            yield return new WaitForSecondsRealtime(1.5f);
            Check(specials.ActiveStateName == "Idle", "Silk Charge returns to Idle");
            Check(p.silk == silk, "replacement dash costs zero silk");
            Plugin.Log("effects verification completed");
        }
        finally
        {
            p.silk = silk; p.health = hp; hero.transform.position = position;
            DiagnosticState.Restore(hero, warrior, reaper);
            specials.SendEvent("CANCEL"); arts.SetState("Regain Full Control");
            hero.RegainControl(); hero.StartAnimationControl(); hero.AffectedByGravity(true);
            CrestTiers.DiagnosticTier = null;
            CrestInheritance.DiagnosticOwned = null; CrestInheritance.DiagnosticOrder = null;
            InheritedMoveset.Update(hero); ComboStages.RestoreDiagnosticState(stage, progress); _running = false;
        }
    }

    internal static IEnumerator Run()
    {
        if (_running || HeroController.instance == null || !HeroController.instance.isGameplayScene || !CrestTiers.IsWorn) yield break;
        _running = true;
        var hero = HeroController.instance;
        var checks = 0;
        void Check(bool passed, string message)
        {
            if (!passed) throw new InvalidOperationException("inheritance check failed: " + message);
            checks++; Plugin.Log("inheritance PASS " + message);
        }
        try
        {
            var copy = new PlayerData();
            CrestInheritance.Get(copy).Order.AddRange(new[] { "Witch", "Warrior" });
            var json = SaveDataUtility.SerializeSaveData(copy);
            Check(json.Contains("hornetCrestInheritanceV1"), "order serialized by native save");
            var roundtrip = SaveDataUtility.DeserializeSaveData<PlayerData>(json);
            Check(CrestInheritance.Get(roundtrip).Order.SequenceEqual(new[] { "Witch", "Warrior" }), "order survives native save roundtrip");
            var second = SaveDataUtility.DeserializeSaveData<PlayerData>("{}");
            Check(CrestInheritance.Get(second).Order.Count == 0, "different saves have independent orders");
            CrestInheritance.DiagnosticOwned = new HashSet<string>(new[] { "Warrior", "Witch" });
            CrestInheritance.DiagnosticOrder = new List<string> { "Warrior", "Witch" };
            Check(Mathf.Abs(CrestInheritance.BindSeconds(1.2f) - .5025f) < .0001f, "Beast then Witch = 0.5025s");
            CrestInheritance.DiagnosticOrder.Reverse();
            Check(Mathf.Abs(CrestInheritance.BindSeconds(1.2f) - .75f) < .0001f, "Witch then Beast = 0.75s");
            CrestInheritance.DiagnosticOwned.Remove("Warrior");
            Check(Mathf.Abs(CrestInheritance.BindSeconds(1.2f) - .804f) < .0001f, "Witch only = 0.804s");
            foreach (var tier in new[] { CrestTier.Blade, CrestTier.Hunt, CrestTier.Weave })
            {
                CrestTiers.DiagnosticTier = tier;
                var count = (int)tier;
                var slots = HunterCrestSetup.CrestFor(tier)!.slots;
                Check(slots.Count(x => x.Type == ToolItemType.Skill && !x.IsLocked) == count, $"tier {count} has {count} white slots");
                Check(CrestTiers.ComboTierCap == (count == 1 ? 0 : count == 2 ? 4 : 8), $"tier {count} combo cap");
                var testRoot = new GameObject("Tier slot verification");
                testRoot.SetActive(false);
                try
                {
                    var crestUi = testRoot.AddComponent<InventoryToolCrest>();
                    AccessTools.PropertySetter(typeof(InventoryToolCrest), "CrestData").Invoke(crestUi,
                        new object[] { HunterCrestSetup.CrestFor(tier)! });
                    var slotUi = testRoot.AddComponent<InventoryToolCrestSlot>();
                    foreach (var index in new[] { 3, 4, 5 })
                    {
                        AccessTools.Field(typeof(InventoryToolCrestSlot), "slotInfo").SetValue(slotUi, slots[index]);
                        slotUi.SetCrestInfo(crestUi, index, () => new ToolCrestsData.SlotData { IsUnlocked = true });
                        Check(slotUi.IsLocked == slots[index].IsLocked, $"tier {count} slot {index} ignores stale unlock flag");
                        if (slots[index].IsLocked) Check(!slotUi.Submit(), $"tier {count} slot {index} blocks native submit");
                    }
                }
                finally { UnityEngine.Object.Destroy(testRoot); }
            }
            CrestTiers.DiagnosticTier = null;
            var oldSilk = PlayerData.instance.silk;
            try
            {
                CrestInheritance.DiagnosticOwned = new HashSet<string> { "Wanderer" };
                PlayerData.instance.silk = 8; Check(!hero.IsWandererLucky, "native critical disabled below 9 silk");
                PlayerData.instance.silk = 9;
                Plugin.Log($"critical diagnostic: maggoted={hero.cState.isMaggoted} playerMatches={ReferenceEquals(hero.playerData, PlayerData.instance)} heroSilk={hero.playerData.silk} worn={CrestTiers.IsWorn} gate={CrestGatePatches.IsEquippedOrInherited(Gameplay.WandererCrest)}");
                Check(hero.IsWandererLucky == !hero.cState.isMaggoted, "acquired Wanderer at 9 silk preserves native status restriction");
                CrestInheritance.DiagnosticOwned.Clear(); Check(!hero.IsWandererLucky, "unowned Wanderer cannot critical");
            }
            finally { PlayerData.instance.silk = oldSilk; }
            CrestInheritance.DiagnosticOrder = new List<string>(CrestInheritance.Supported);
            for (var mask = 0; mask < 64; mask++)
            {
                CrestInheritance.DiagnosticOwned = new HashSet<string>(CrestInheritance.Supported.Where((_, i) => (mask & 1 << i) != 0));
                if (CrestTiers.HasReaperReach != ((mask & 2) != 0) || CrestTiers.HasReaperSilk != ((mask & 2) != 0) ||
                    CrestTiers.HasFury != ((mask & 4) != 0) || CrestTiers.HasWitchCounter != ((mask & 16) != 0) ||
                    CrestTiers.HasSwordQi != ((mask & 32) != 0)) throw new Exception("ownership mask " + mask);
            }
            Check(true, "64 acquisition combinations independent from permanent tier");
            foreach (var ids in new[] { Array.Empty<string>(), new[] { "Wanderer" }, new[] { "Toolmaster" }, new[] { "Wanderer", "Toolmaster" } })
            {
                CrestInheritance.DiagnosticOwned = new HashSet<string>(ids);
                yield return null;
                InheritedMoveset.Update(hero);
                var group = InheritedMoveset.Current!;
                Check(group != null && hero.Config == group.Config, "moveset selected " + string.Join("+", ids));
                Check(group!.ChargeSlash != null, "charge object available " + group.Config.name);
                Plugin.Log($"inheritance config {group.Config.name} cooldown={group.Config.AttackCooldownTime} lunge={group.Config.ChargeSlashLungeSpeed} root={group.ActiveRoot.activeInHierarchy}");
            }
            CrestInheritance.DiagnosticOwned = new HashSet<string>();
            var before = InheritedSpellEffects.CastCount;
            InheritedSpellEffects.Trigger(hero);
            Check(InheritedSpellEffects.CastCount == before, "no Shaman means no attached spells");
            Plugin.Log($"inheritance checks complete: {checks}");
        }
        finally
        {
            CrestTiers.DiagnosticTier = null;
            CrestInheritance.DiagnosticOwned = null; CrestInheritance.DiagnosticOrder = null;
            _running = false; InheritedMoveset.Update(hero);
        }
    }
}
