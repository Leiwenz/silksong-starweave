"""Source-only review. No game assemblies, configuration, archive, save or runtime are opened."""
from pathlib import Path
import json
import re
from xml.etree import ElementTree as XML

ROOT = Path(__file__).resolve().parents[3]


def text(name):
    return (ROOT / name).read_text(encoding="utf-8-sig")


def version(name):
    return XML.fromstring(text(name)).findtext(".//Version")


def main():
    checks = []

    def check(ok, label):
        if not ok:
            raise ValueError(label)
        checks.append(label)

    def has(source, *pieces):
        return all(s in source for s in pieces)

    hc = {f.stem: re.sub(r"//[^\n]*", "", f.read_text(encoding="utf-8-sig"))
          for f in (ROOT / "HornetCrest").glob("*.cs")}
    mi = text("Source/Plugin.cs")
    taunt = text("Source/TauntParry.cs")
    dash = text("Source/DashSprint.cs")
    portable = text("RunLab/Standalone/Plugin.cs")
    target = json.loads(text("BuildTarget.json"))
    full, compat = version("HornetCrest/Directory.Build.props"), version("Source/MiyabiCompat.csproj")
    standalone = version("RunLab/Standalone/StarWeave.csproj")
    check((full, compat) == (target["HornetCrestVersion"], target["MiyabiVersion"]), "paired build target")
    check(has(mi, f'"{compat}")]', f'"io.github.chenkehan.hornetcrest", "{full}")]',
              "hc.Metadata.Version != new Version(" + full.replace(".", ", ") + ")"), "exact plugin dependency and gate")
    check(has(portable, f'"StarWeave", "{standalone}"', f'GameVersion = "{target["GameVersion"]}"',
              "BepInIncompatibility(FullId)", "Harmony.HasAnyPatches(SharedPatches)"), "standalone guard")
    tier = hc["CrestTier"]
    names = dict(re.findall(r'const string (\w+Id) = "([^"]+)";', tier))
    mapped = {names[name]: rank for name, rank in re.findall(r"case (\w+Id):\s*return CrestTier\.(\w+);", tier)}
    expected = {"Hunter": "Blade", "Hunter_v2": "Hunt", "Hunter_v3": "Weave"}
    check(mapped == expected and re.search(r"default:\s*return CrestTier\.None;", tier), "full Hunter-only mapping")
    check(dict(re.findall(r'"([^"]+)" => CrestTier\.(\w+)', portable)) == expected and
          "_ => CrestTier.None" in portable, "standalone Hunter-only mapping")
    inheritance = hc["CrestInheritance"]
    ids = tuple(re.findall(r'"(\w+)"', re.search(r"Supported\s*=\s*\{([^}]+)\}", inheritance)[1]))
    check(ids == ("Wanderer", "Reaper", "Warrior", "Toolmaster", "Witch", "Spell"), "recorded inheritance IDs")
    check(has(inheritance, "foreach (var id in Supported)", "!Supported.Contains(id)", ".Where(Supported.Contains)"),
          "prepare, acquire and deserialize gates")
    check(has(inheritance, "Has(string id) => CrestTiers.IsWorn && Owned(id)", "GetData(id).IsUnlocked == true"),
          "ownership query is distinct from recorded inheritance")
    gates = hc["CrestGatePatches"]
    check(has(gates, "CrestInheritance.Acquired(__instance.name)", "if (crest.IsEquipped)",
              "if (crest == Gameplay.SpellCrest)", "if (crest == Gameplay.WandererCrest)"),
          "native equip result retained alongside explicitly registered passives")
    runtime = "\n".join((*hc.values(), mi, taunt, dash, portable))
    calls = re.findall(r'CrestInheritance\.Has\(([^)]+)\)', runtime)
    check(set(calls) == {f'"{x}"' for x in ids}, "all direct inheritance consumers use six known IDs")
    check("Seafarer" not in runtime and "seafarer_slash_hook" not in runtime, "no dedicated Seafarer consumer")
    check(has(hc["CrestAbilityNotices"], "_ => string.Empty", "string.IsNullOrEmpty(Description(crest.name))"),
          "unsupported pickup notice skipped")
    check(has(hc["HunterCrestSetup"], "Gameplay.HunterCrest3", 'LegacyId = "HornetCrest"',
              "player.CurrentCrestID == LegacyId") and "tier != CrestTier.None" in hc["CrestSlotGates"],
          "legacy migration and Hunter slot scope")
    check(has(hc["InheritedMoveset"], "if (!CrestTiers.IsWorn)", "SwordQiProjectile.Uninstall()",
              'CrestInheritance.Has("Wanderer")', 'CrestInheritance.Has("Toolmaster")',
              "ReferenceEquals(g.Config, pair.Key.heroConfig)"), "move selection and release ownership")
    check(has(hc["StarCombat"], "tier == CrestTier.None", "Clear();", "_tier == CrestTiers.Current",
              "hero.cState.attackCount == _lastAttack"), "counter and tier guard")
    check(has(hc["HornetCrestPlugin"], "ComboStages.PushMeter(hc);", "ComboStages.Clear();") and
          "CurrentMeterHits = CrestTiers.IsWorn ? (Stage * HitsPerTier) + Progress : 0" in hc["ComboStage"],
          "Hunter meter is cleared when not worn")
    check("SwordQiSequenceGuard.Attach(clone)" in hc["SwordQiProjectile"] and
          "Physics2D.IgnoreCollision(wave, target.Box, true)" in hc["SwordQiSequenceGuard"], "wave pair filter")
    check(has(hc["HunterHudRig"], "if (!worn)", "RestoreRing();", "_emptyRing.gameObject.SetActive(false)",
              "_ringStates.TryGetValue"), "native ring restoration")
    check(has(hc["LocalGlow"], 'shader.name=="Sprites/Screen"', "shader.isSupported",
              'Shader.Find("Sprites/Default")', "GetComponent<Collider2D>()", 'HasProperty("_Color")'),
          "loaded screen shader and bloom fallback")
    check(has(hc["AbilityVfx"], "mode == VisualMode.Original", "mode == VisualMode.Soft", "OnDisable() => Restore()")
          and has(hc["StarCombatSilk"], "VisualMode.Low", "VisualMode.Original"), "separate visual mode routes")
    project = text("RunLab/Standalone/StarWeave.csproj")
    check(has(project, "StarCombat*.cs", "StarWeaveSystem.cs", "VfxSettings.cs") and
          not any(item in project for item in ("LocalGlow", "HunterHudRig", "TauntParry", "SwordQiProjectile")),
          "standalone project excludes full-only visual and action modules")
    check(has(mi, '"HUD Cln"', '"Hornet_Soul_Orb_Fill"', '"soulorb_flash"', 'Shader.PropertyToID("_MainTex")',
              '"HornetCrest.NativeHudRail"', "____emptySprite", "____renderer"), "Miyabi HUD targets")
    chain = ['"active.txt"', "hc.Metadata.Version !=", "if (load == null || refresh == null)",
             "nativeHud.width != 4096", "DashSprint.Install(", "TauntParry.Install("]
    check([mi.index(s) for s in chain] == sorted(mi.index(s) for s in chain), "visual requirements precede both hooks")
    check(has(taunt, 'fsm.Name != "Silk Specials"', 'context.Ready && inherited("Spell")',
              '"Taunt Check"', '"Taunt Antic Rings"', '"Taunt Cost"', "!(a is TakeSilk)",
              'State(fsm, "Parry Stance")'), "Taunt gate and single native cost path")
    check(has(dash, "SilkChargeEnd", "hero.CanSprint()", "input.inputActions.Dash.IsPressed", 'SendEvent("TRY SPRINT")')
          and '!CrestInheritance.Has("Spell")' in hc["InheritedSpellEffects"], "conditional native sprint handoff")
    check(has(hc["StarWeaveSystem"], "StarCombat.Clear()", "Harmony.UnpatchID(Id)") and
          "if (_installed) return;" in hc["StarCombat"], "separate shutdown and gameplay clearing")
    check(has(text("Build.ps1"), "GameAssemblyHash", "No files installed.") and
          has(text("package.py"), "GameAssemblyHash", "ReferenceHash", "Test-Path -LiteralPath $config"),
          "build and packaging checks are separate from installation")
    verify = text("Verification/Program.cs")
    check(has(verify, 'Edge("Taunt Check","SPECIAL","Special Challenge")', '"Taunt Cost"',
              "Native success/interruption cleanup", "Harmony private field binding"),
          "verification source covers native challenge and HUD prerequisites")
    importer = text("RunLab/ImportLocalArt/Program.cs")
    accepts = f'("{full}.0", "{compat}.0")' in importer
    print(f"PASS {len(checks)} source checks. Target {target['GameVersion']} full {full}/{compat} standalone {standalone}.")
    print("Recorded IDs:", ", ".join(ids))
    print("Current full pair listed as a local-art input:", accepts)
    print("No game, shader, HUD or combat runtime validation was performed.")


if __name__ == "__main__":
    main()
