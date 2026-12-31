using System.Reflection;
using System.Text.Json;
using HornetCrest;
using UnityEngine;
using UnityEngine.SceneManagement;
using GlobalEnums;
using UO = UnityEngine.Object;

int checks = 0;
void Check(bool ok, string label)
{
    if (!ok) throw new InvalidOperationException(label);
    checks++;
    Console.WriteLine("PASS " + label);
}

var update = typeof(SwordQiSequenceGuard).GetMethod("FixedUpdate", BindingFlags.Instance | BindingFlags.NonPublic)!;
void Step(GameObject item) => update.Invoke(item.GetComponent<SwordQiSequenceGuard>(), null);
bool Ignores(Collider2D a, Collider2D b) => Physics2D.GetIgnoreCollision(a, b);

(HitRigidbody2D Body, BoxCollider2D Box) Target(PhysLayers layer = PhysLayers.INTERACTIVE_OBJECT, bool trigger = true)
{
    var go = new GameObject(layer);
    var box = go.AddComponent<BoxCollider2D>();
    box.isTrigger = trigger;
    return (go.AddComponent<HitRigidbody2D>(), box);
}

using var proof = JsonDocument.Parse(File.ReadAllBytes(args[0]));
var hits = proof.RootElement.GetProperty("hits").EnumerateArray().ToArray();
Check(hits.Length == 2 && hits.All(h => h.GetProperty("first").GetBoolean()) &&
    hits.All(h => h.GetProperty("target").GetString() == "chime A") &&
    hits[0].GetProperty("src").GetString() == "Slash" && hits[1].GetProperty("src").GetString() == "HornetCrestSwordQi" &&
    hits[1].GetProperty("frame").GetInt32() - hits[0].GetProperty("frame").GetInt32() == 10,
    "Captured duplicate at +10 frames from distinct melee and extra wave sources");
var emitters = new HeroController.ConfigGroup();
var template = new HeroController.ConfigGroup();
template.NormalSlashObject.transform.localPosition = 7;
template.NormalSlashObject.transform.localScale = 9;
var melee = emitters.NormalSlashObject.GetComponent<Collider2D>()!;
GameObject Fire(string direction = "normal")
{
    int initial = UO.Clones;
    AttackRangeTransfer.GetObject(emitters, direction).GetComponent<NailSlash>()!.StartSlash();
    if (UO.Clones != initial + 1) throw new Exception("Expected one additional wave");
    return UO.LastClone!;
}

SwordQiProjectile.Install(emitters, template);
var ordinary = Fire();
Check(ordinary.GetComponent<SwordQiSequenceGuard>() == null && Physics2D.Writes == 0, "No guard or collision change in ordinary scene");
Fire();
Check(UO.Scans == 1, "No repeated discovery per attack in same scene");
var chimes = Enumerable.Range(0, 4).Select(_ => Target()).ToArray();
var looseBell = Target();
var sameLayerProp = Target();
var enemy = Target(PhysLayers.ENEMIES);
var disabledBell = Target();
disabledBell.Body.isActiveAndEnabled = false;
var solid = Target(trigger: false);
var sequence = new GameObject(PhysLayers.INTERACTIVE_OBJECT).AddComponent<HitSequence>();
var unready = new GameObject(PhysLayers.INTERACTIVE_OBJECT).AddComponent<HitSequence>();
sequence.Declare(chimes[0].Body, chimes[1].Body, chimes[2].Body, chimes[3].Body,
    chimes[0].Body, null, disabledBell.Body, enemy.Body, solid.Body);
UO.Current = [sequence, unready];
SceneManager.Active++;
var wave = Fire();
var body = wave.GetComponent<Collider2D>()!;
var filler = wave.Children[0].GetComponent<Collider2D>()!;
var tink = wave.Children[1].GetComponent<Collider2D>()!;
Check(wave.GetComponent<SwordQiSequenceGuard>() != null && UO.Scans == 2, "Active room change refreshes the sequence lookup");
Check(wave.name == "HornetCrestSwordQi" && wave.GetComponent<NailSlash>()!.Starts == 1 &&
      wave.DestroyTime == 2 && wave.transform.localPosition == 7 && wave.transform.localScale == 9,
      "Emitted clone name, timing, position and scale unchanged");
Check(Physics2D.Writes == 0, "Initial disabled slash and filler ignored safely");
body.isActiveAndEnabled = true;
Step(wave);
Check(chimes.All(t => Ignores(body, t.Box)) && Physics2D.Writes == 4,
      "Only the four distinct active sequence triggers are excluded");
Check(!Ignores(body, enemy.Box) && !Ignores(body, looseBell.Box) && !Ignores(body, sameLayerProp.Box) &&
      !Ignores(body, disabledBell.Box) && !Ignores(body, solid.Box),
      "Enemy, ordinary bell, same-layer prop, disabled body and solid collider retained");
Check(chimes.All(t => !Ignores(melee, t.Box) && !Ignores(tink, t.Box) &&
      !Ignores(template.NormalSlashObject.GetComponent<Collider2D>()!, t.Box)),
      "Melee, clash and original Shaman template untouched");
var replay = hits.Where(h => !Ignores(h.GetProperty("src").GetString() == wave.name ? body : melee, chimes[0].Box)).ToArray();
Check(replay.Length == 1 && replay[0].GetProperty("src").GetString() == "Slash",
      "Simulated pair filter on the two recorded contacts retains only the original Slash");
for (int tick = 0; tick < 12; tick++) Step(wave);
Check(Physics2D.Writes == 4, "Repeated fixed steps do not reapply existing pairs");
filler.isActiveAndEnabled = true;
Step(wave);
Check(chimes.All(t => Ignores(filler, t.Box)) && Physics2D.Writes == 8, "Delayed filler activation covered");
Physics2D.SimulateDisable(body);
Step(wave);
body.isActiveAndEnabled = true;
Step(wave);
Check(chimes.All(t => Ignores(body, t.Box)) && Physics2D.Writes == 12, "Post-travel collider reactivation covered");
Physics2D.SimulateDisable(chimes[0].Box);
Step(wave);
chimes[0].Box.isActiveAndEnabled = true;
Step(wave);
Check(Ignores(body, chimes[0].Box) && Ignores(filler, chimes[0].Box), "Receiver collider reactivation covered");
foreach (var dir in new[] { "normal", "alt", "up", "down", "wall" })
{
    AttackRangeTransfer.GetObject(template, dir).EnabledAtSpawn = true;
    var next = Fire(dir);
    var active = next.GetComponent<Collider2D>()!;
    Check(Ignores(active, chimes[0].Box) && !Ignores(active, enemy.Box) && next.GetComponent<NailSlash>()!.Starts == 1,
          dir + " swing has exactly one normal wave with isolated pair filtering");
}
sequence.isActiveAndEnabled = false;
var paused = Fire();
Check(!Ignores(paused.GetComponent<Collider2D>()!, chimes[0].Box), "Inactive sequence causes no new filters");
sequence.isActiveAndEnabled = true;
Step(paused);
Check(Ignores(paused.GetComponent<Collider2D>()!, chimes[0].Box), "Reactivated sequence on a loaded object covered");
UO.Current = [];
SceneManager.sceneCount++;
Check(Fire().GetComponent<SwordQiSequenceGuard>() == null, "Additive scene-count change invalidates previous targets");
SwordQiProjectile.Uninstall();
int current = UO.Clones;
emitters.NormalSlashObject.GetComponent<NailSlash>()!.StartSlash();
Check(current == UO.Clones, "Uninstall removes wave emitter");
UO.Current = [sequence];
SwordQiProjectile.Install(emitters, template);
Check(Fire().GetComponent<SwordQiSequenceGuard>() != null, "Reinstall in same scene performs a fresh query");
CrestTiers.HasSwordQi = false;
current = UO.Clones;
emitters.NormalSlashObject.GetComponent<NailSlash>()!.StartSlash();
Check(UO.Clones == current, "Native ownership and enable gate still enforced");
Check(typeof(SwordQiSequenceGuard).GetCustomAttribute<DefaultExecutionOrder>()?.Order > 0, "Late FixedUpdate execution order declared");
MetadataChecks.Run(args[1], args[2], Check);
Console.WriteLine($"{checks} offline checks passed. Test doubles and assembly metadata only. No Unity simulation.");
