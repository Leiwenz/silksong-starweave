using System.Reflection;
using System.Security.Cryptography;
using System.Text.Json;
using Mono.Cecil;
using Mono.Cecil.Cil;

// Read the shipped assembly. Do not initialize BepInEx or start the game.
// Full-only fixes can change HornetCrestVersion while this release stays unchanged.
// Pin this independently of both the project version and the BepInEx attribute.
const string StandaloneVersion = "0.3.1";
if (args.Length != 3) throw new ArgumentException("Expected plugin, target manifest, game installation.");
using var target = JsonDocument.Parse(File.ReadAllBytes(args[1]));
using var plugin = AssemblyDefinition.ReadAssembly(args[0]);
var module = plugin.MainModule;
var entry = module.GetType("HornetCrest.Plugin");
var gameVersion = target.RootElement.GetProperty("GameVersion").GetString();
int count = 0;
void Check(bool condition, string message)
{
    if (!condition)
    {
        Console.Error.WriteLine($"FAIL {count+1:D2} {message}");
        Environment.Exit(1);
    }
    Console.WriteLine($"PASS {++count:D2} {message}");
}
string Metadata(string attribute, int index) => entry.CustomAttributes
    .Single(a => a.AttributeType.FullName == "BepInEx." + attribute).ConstructorArguments[index].Value.ToString();
var methods = module.GetTypes().SelectMany(t => t.Methods).Where(m => m.HasBody).ToArray();
var instructions = methods.SelectMany(m => m.Body.Instructions).ToArray();
bool Calls(string type, string name) => instructions.Any(i =>
    i.Operand is MethodReference m && m.DeclaringType.Name == type && m.Name == name);
Check(plugin.Name.Name == "StarWeave" && entry.BaseType.FullName == "BepInEx.BaseUnityPlugin" &&
      Metadata("BepInPlugin", 0) == "io.github.leiwenz.starweave", "one standalone BepInEx plugin identity");
Check(Metadata("BepInPlugin", 2) == StandaloneVersion &&
      plugin.Name.Version == new Version(StandaloneVersion + ".0"),
      $"standalone assembly and BepInEx plugin match release {StandaloneVersion}");
var gameBytes = File.ReadAllBytes(Path.Combine(args[2], "Hollow Knight Silksong_Data", "Managed", "Assembly-CSharp.dll"));
Check(entry.Fields.Single(f => f.Name == "GameVersion").Constant.ToString() == gameVersion &&
      Convert.ToHexString(SHA256.HashData(gameBytes)) == target.RootElement.GetProperty("GameAssemblyHash").GetString(),
      "game version and native assembly hash match the build target");
Check(Metadata("BepInIncompatibility", 0) == "io.github.chenkehan.hornetcrest" &&
      Calls("Harmony", "HasAnyPatches"), "full plugin and duplicate shared hooks excluded");
Check(!entry.CustomAttributes.Any(a => a.AttributeType.FullName == "BepInEx.BepInDependency"),
    "no required player plugins");
Check(module.Resources.Count == 0, "no embedded artwork, binaries or game resources");
var permitted = new HashSet<string> { "netstandard", "BepInEx", "0Harmony", "Assembly-CSharp" };
Check(module.AssemblyReferences.All(a => permitted.Contains(a.Name) || a.Name.StartsWith("UnityEngine.")),
    "runtime requires only game, engine and BepInEx assemblies");
var permittedTypes = new HashSet<string> { "Plugin", "CrestTier", "CrestTiers", "VfxSettings", "VfxNotice",
    "VisualMode", "StarWeaveSystem", "StarCombat", "StarMeter", "StarPattern", "StarSilk" };
Check(permittedTypes.SetEquals(module.Types.Where(t => t.Namespace == "HornetCrest").Select(t => t.Name)),
    "only combat, crest selection and visual feedback types included");
Check(!instructions.Any(i => (i.OpCode.Code is Code.Stfld or Code.Stsfld) && i.Operand is FieldReference field &&
    (field.DeclaringType.Name is "PlayerData" or "HeroController" or "HeroControllerStates" or "HealthManager")),
    "no direct progression, hero-state or enemy-health writes");
Check(Calls("StarWeaveSystem", "Install") && Calls("StarWeaveSystem", "Tick") && Calls("StarWeaveSystem", "Uninstall") &&
      Calls("StarCombat", "Tick") && Calls("StarCombat", "Clear"), "shared setup, update and teardown wired");
Check(Calls("VfxSettings", "Poll") && Calls("VfxSettings", "Notify") && Calls("StarSilk", "Draw"),
    "feedback and procedural visuals wired");
Check(!module.GetTypeReferences().Any(t => t.Name is "Rigidbody2D" or "Rigidbody" or "CharacterController") &&
      !methods.Any(m => m.Name == "FixedUpdate") && !instructions.Any(i => i.Operand is string name && name == "FixedUpdate"),
      "no rigidbody access or player physics hooks");
Check(!instructions.Any(i => i.Operand is MethodReference m &&
    (m.Name is "set_velocity" or "set_linearVelocity" or "set_gravityScale" or "MovePosition" or "AddForce")) &&
    !instructions.Any(i => i.Operand is MethodReference m && m.DeclaringType.Name == "HeroController" &&
        m.Name != "get_instance" && m.Name != "IsPaused"), "no player movement commands or velocity writes");
Check(methods.Where(m => m.DeclaringType.Name != "StarSilk").All(m => !m.Body.Instructions.Any(i =>
       i.Operand is MethodReference dst && dst.DeclaringType.Name == "Transform" &&
       (dst.Name.StartsWith("set_") || dst.Name.StartsWith("Set") || dst.Name == "Translate"))),
    "transform writes limited to visual effects");
var patchCalls = methods.SelectMany(m => m.Body.Instructions.Where(i => i.Operand is MethodReference
    { Name: "Patch", DeclaringType.Name: "Harmony" }).Select(_ => m)).ToArray();
Check(patchCalls.Length == 3 && patchCalls.All(m => m.DeclaringType.Name == "StarCombat" && m.Name == "Install"),
    "only three combat patches, no standalone movement patch");
var settings = new HashSet<string> { "Enabled", "ToggleKey", "AutoGuard", "Mode", "CycleKey" };
Check(instructions.Count(i => i.Operand is MethodReference { Name: "Bind", DeclaringType.Name: "ConfigFile" }) ==
    settings.Count && settings.IsSubsetOf(instructions.Select(i => i.Operand).OfType<string>()) &&
    !Calls("Input", "GetKey") && !Calls("Input", "GetAxis"), "only combat and visual settings, no held movement key");
Check(Calls("HealthManager", "Hit") && Calls("Physics2D", "CircleCast") &&
      !Calls("HealthManager", "Die") && !Calls("HealthManager", "TakeDamage"),
      "swept collision and normal enemy Hit path");
using var gameStream = new MemoryStream(gameBytes, writable: false);
using var game = AssemblyDefinition.ReadAssembly(gameStream);
var hero = game.MainModule.GetType("HeroController");
Check(hero.Methods.Single(m => m.Name == "Attack").Parameters.Single().ParameterType.Name == "AttackDirection" &&
    game.MainModule.GetType("HealthManager").Methods.Single(m => m.Name == "Hit").Parameters.Single().ParameterType.Name == "HitInstance",
    "swing and enemy hit parameters match installed metadata");
Check(hero.Methods.Single(m => m.Name == "TakeDamage").Body.Instructions.Count(i =>
    i.Operand is MethodReference { Name: "ApplyDeepPearl" }) == 1, "one native guard insertion point");

// Execute the built plugin's pure functions only. No Unity objects are created.
var assembly = Assembly.LoadFrom(Path.GetFullPath(args[0]));
var tiers = assembly.GetType("HornetCrest.CrestTiers", true);
var lookup = tiers.GetMethod("FromId", BindingFlags.NonPublic | BindingFlags.Static);
int Tier(string value) => Convert.ToInt32(lookup.Invoke(null, new object[] { value }));
Check(Tier("Hunter") == 1 && Tier("Hunter_v2") == 2 && Tier("Hunter_v3") == 3, "all three worn Hunter IDs");
Check(Tier(null) == 0 && Tier("Wanderer") == 0 && Tier("Hunter_v4") == 0 && Tier("Hunter2") == 0,
    "missing, other and unknown crests disabled");
var pattern = assembly.GetType("HornetCrest.StarPattern", true);
var projectiles = pattern.GetMethod("Count", BindingFlags.Static | BindingFlags.NonPublic);
int Needles(int tier, bool burst) => (int)projectiles.Invoke(null, new object[] { tier, burst });
Check(Needles(1, false) == 1 && Needles(2, false) == 1 && Needles(3, false) == 3, "normal needle counts");
Check(Needles(1, true) == 5 && Needles(2, true) == 6 && Needles(3, true) == 7, "charged fan sizes");
var meter = assembly.GetType("HornetCrest.StarMeter", true);
var state = Activator.CreateInstance(meter);
const BindingFlags hidden = BindingFlags.Instance | BindingFlags.NonPublic;
object Invoke(string method, params object[] values) => meter.GetMethod(method, hidden).Invoke(state, values);
int Knots() => (int)meter.GetProperty("Knots", hidden).GetValue(state);
var first = new object[] { 0, false, 1f };
Invoke("Reward", first);
Invoke("Reward", first);
Check(Knots() == 1, "multiple hits from one swing cannot fill the meter");
Invoke("Reward", 0, true, 2f);
Check(Knots() == 3 && (bool)Invoke("Spend", 2.1f, false) && !(bool)Invoke("Spend", 2.1f, true),
    "kill credit, shield and burst are mutually exclusive");
Invoke("Reward", 0, true, 3f);
Check(Knots() == 0, "guard charging cooldown");
Invoke("Reward", 0, true, 7f);
Invoke("Reward", 0, false, 8f);
Check((bool)Invoke("Spend", 8.1f, true) && Knots() == 0, "active fan consumes all knots");
Console.WriteLine($"Standalone checks passed: {count}. Game was not launched.");
