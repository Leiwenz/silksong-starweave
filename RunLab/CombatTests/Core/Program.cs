using System.Reflection;
using System.Reflection.Emit;
using System.Runtime.Loader;
using HarmonyLib;
using HornetCrest;
using Mono.Cecil;

int checks = 0;
void Verify(bool value, string description)
{
    if (!value) throw new InvalidOperationException(description);
    Console.WriteLine($"PASS {++checks:D2} {description}");
}

StarMeter stars = default;
int credit = 0;
Verify(!stars.Spend(0, false) && !stars.Spend(0, true), "empty meter denies both options");
stars.Reward(ref credit, false, 1f);
for (int i = 0; i < 8; i++) stars.Reward(ref credit, false, 1.05f);
Verify(stars.Knots == 1, "one swing with multiple targets or needles pays once");
stars.Reward(ref credit, true, 1.1f);
stars.Reward(ref credit, true, 1.15f);
Verify(stars.Knots == 2, "only one additional credit for kills");
Verify(!stars.Spend(1.2f, true), "two knots cannot burst");
credit = 0;
stars.Reward(ref credit, true, 1.3f);
Verify(stars.Knots == 3, "capacity holds at three");
Verify(stars.Spend(1.5f, false) && stars.Knots == 0, "guard spends all three");
Verify(!stars.Spend(1.5f, false) && !stars.Spend(1.5f, true), "one payment cannot also power a burst");
credit = 0;
stars.Reward(ref credit, true, 5.99f);
Verify(stars.Knots == 0, "guard blocks charging for 4.5 gameplay seconds");
credit = 0;
stars.Reward(ref credit, true, 6f);
Verify(stars.Knots == 2, "guard recovery ends exactly on time");
credit = 0;
stars.Reward(ref credit, false, 6.5f);
Verify(stars.Spend(7f, true), "active burst can spend full knots");
credit = 0;
stars.Reward(ref credit, true, 7.64f);
Verify(stars.Knots == 0, "burst cannot be instantly refunded");
credit = 0;
stars.Reward(ref credit, true, 7.66f);
Verify(stars.Knots == 2, "burst recovery ends before a second");
credit = 0;
stars.Reward(ref credit, true, 8f);
stars.Expire(19.99f);
Verify(stars.Knots == 3, "effective hits refresh the 12 second window");
Verify(!stars.Spend(20f, false) && stars.Knots == 0, "expired knots cannot guard between frames");
credit = 0;
stars.Reward(ref credit, false, 22f);
stars = default;
Verify(stars.Knots == 0 && stars.ReadyAt == 0, "session reset drops knots and timers");

for (int tier = 1; tier <= 3; tier++)
{
    Verify(StarPattern.Count(tier, false) == (tier == 3 ? 3 : 1), $"tier {tier} normal count");
    Verify(Math.Abs(StarPattern.Multiplier(tier, false, 0) - (1.4f + tier / 5f)) < .0001f,
        $"tier {tier} ordinary needle follows nail damage");
    int count = StarPattern.Count(tier, true);
    Verify(count == 4 + tier && Enumerable.Range(0, count).All(i => StarPattern.Multiplier(tier, true, i) == 1.4f),
        $"tier {tier} burst count and multiplier");
    var arc = Enumerable.Range(0, count).Select(i => StarPattern.Spread(i, count, true)).ToArray();
    Verify(arc.Distinct().Count() == count && arc.All(a => Math.Abs(a) <= 30f),
        $"tier {tier} burst separated inside the fan");
    Verify(arc.Sum() == 0 && arc.All(a => arc.Contains(-a)), $"tier {tier} burst is symmetrical");
}
Verify(StarPattern.Multiplier(3, false, 1) == .5f && StarPattern.Multiplier(3, false, 2) == .5f &&
    StarPattern.Spread(1, 3, false) == -StarPattern.Spread(2, 3, false), "final tier has two lighter symmetric flankers");

// Resolve the installed managed types for metadata and the pure transpiler only.
// No process launch, Harmony.Patch, native Unity calls or save access.
string managed = Path.Combine(args[0], "Hollow Knight Silksong_Data", "Managed");
string core = Path.Combine(args[0], "BepInEx", "core");
string compiled = Path.GetFullPath("Compile/bin/Release/netstandard2.1/CombatCompile.dll");
AssemblyLoadContext.Default.Resolving += (ctx, name) =>
{
    foreach (var dir in new[] { core, managed })
    {
        var dependency = Path.Combine(dir, name.Name + ".dll");
        if (File.Exists(dependency)) return ctx.LoadFromAssemblyPath(dependency);
    }
    return null;
};
string gamePath = Path.Combine(managed, "Assembly-CSharp.dll");
using var gameIl = AssemblyDefinition.ReadAssembly(gamePath);
using var modIl = AssemblyDefinition.ReadAssembly(compiled);
var hc = gameIl.MainModule.GetType("HeroController");
var attack = hc.Methods.Single(m => m.Name == "Attack" && m.Parameters.Count == 1);
var take = hc.Methods.Single(m => m.Name == "TakeDamage" && m.Parameters.Count == 6);
Verify(attack.Parameters[0].ParameterType.FullName == "GlobalEnums.AttackDirection" &&
    attack.Body.Instructions.Any(i => i.Operand is MethodReference { Name: "StartSlash" }) &&
    attack.Body.Instructions.Any(i => i.Operand is MethodReference { Name: "IncrementAttackCounter" }),
    "real controller attack handles direction, counter and slash");
Verify(take.Parameters.Select(p => p.ParameterType.FullName).SequenceEqual(new[]
{
    "UnityEngine.GameObject", "GlobalEnums.CollisionSide", "System.Int32", "GlobalEnums.HazardType",
    "GlobalEnums.DamagePropertyFlags", "System.Boolean"
}), "guard arguments match the installed six-parameter damage call");
var calls = take.Body.Instructions.Select(i => i.Operand).OfType<MethodReference>().Select(m => m.Name).ToList();
int pearlIndex = calls.IndexOf("ApplyDeepPearl");
Verify(pearlIndex > 0 && calls.Count(n => n == "ApplyDeepPearl") == 1,
    "exactly one native pearl anchor in TakeDamage");
Verify(new[] { "CanTakeDamage", "WillDoBellBindHit", "GetLuckyDiceShieldThreshold" }.All(n =>
    calls.IndexOf(n) >= 0 && calls.IndexOf(n) < pearlIndex) && calls.IndexOf("TakeHealth") > pearlIndex &&
    calls.IndexOf("StartRecoil") > pearlIndex, "guard follows immunity, Bell Bind and dice, before damage and recoil");
var pearlCall = take.Body.Instructions.Single(i => i.Operand is MethodReference { Name: "ApplyDeepPearl" });
Verify(pearlCall.Previous.Previous.Operand is ParameterDefinition { Index: 2 },
    "native call has a managed reference to the actual damage argument");
var methods = modIl.MainModule.Types.Where(t => t.Name.StartsWith("StarCombat") || t.Name is "StarSilk" or "StarMeter")
    .SelectMany(t => t.Methods).Where(m => m.HasBody).ToArray();
var modInstructions = methods.SelectMany(m => m.Body.Instructions).ToArray();
var nativeCalls = modInstructions.Select(i => i.Operand).OfType<MethodReference>().ToArray();
Verify(nativeCalls.Any(m => m.DeclaringType.Name == "HealthManager" && m.Name == "Hit") &&
    !nativeCalls.Any(m => m.Name is "Die" or "TakeDamage" or "StartInvulnerable" or "StartSlash" or "Attack"),
    "only standard Hit is used, no death, invulnerability or recursive strike calls");
Verify(!modInstructions.Any(i => i.OpCode.Code is Mono.Cecil.Cil.Code.Stfld or Mono.Cecil.Cil.Code.Stsfld &&
    i.Operand is FieldReference f && f.DeclaringType.Name is "PlayerData" or "HeroController" or "HealthManager"),
    "no direct writes to player progression, hero state or enemy health");
Verify(nativeCalls.Any(m => m.Name == "CircleCast") && nativeCalls.Any(m => m.Name == "OverlapCircle") &&
    !nativeCalls.Any(m => m.Name.StartsWith("FindObjectsOfType")), "bounded swept contacts and local target search");

var game = Assembly.LoadFrom(gamePath);
var plugin = Assembly.LoadFrom(compiled);
var controller = game.GetType("HeroController", true)!;
var pearl = controller.GetMethod("ApplyDeepPearl")!;
var combat = plugin.GetType("HornetCrest.StarCombat", true)!;
var transpiler = combat.GetMethod("GuardBeforePearl", BindingFlags.Static | BindingFlags.NonPublic)!;
var marker = new DynamicMethod("test", typeof(void), Type.EmptyTypes).GetILGenerator().DefineLabel();
var original = new CodeInstruction(OpCodes.Call, pearl);
original.labels.Add(marker);
var edited = ((IEnumerable<CodeInstruction>)transpiler.Invoke(null, new object[] { new[] { original } })!).ToArray();
Verify(edited.Length == 7 && edited[0].labels.Contains(marker) && edited[^1].Calls(pearl),
    "executed production transpiler preserves native pearl call and its incoming label");
Verify(edited.Select(i => i.opcode).SequenceEqual(new[] { OpCodes.Ldarg_0, OpCodes.Ldarg_1, OpCodes.Ldarga_S,
    OpCodes.Ldarg_S, OpCodes.Ldarg_S, OpCodes.Call, OpCodes.Call }) && (byte)edited[2].operand == 3 &&
    (byte)edited[3].operand == 4 && (byte)edited[4].operand == 5, "guard injection loads amount by reference and keeps flags");
var guard = (MethodInfo)edited[5].operand;
Verify(guard.Name == "Guard" && guard.ReturnType == typeof(void) && guard.GetParameters().Select(p =>
    p.ParameterType.FullName).SequenceEqual(new[] { "HeroController", "UnityEngine.GameObject", "System.Int32&",
        "GlobalEnums.HazardType", "GlobalEnums.DamagePropertyFlags" }), "injected call signature is stack neutral");
Console.WriteLine($"Combat verification passed ({checks} assertions).");
