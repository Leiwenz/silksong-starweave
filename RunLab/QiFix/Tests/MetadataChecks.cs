using Mono.Cecil;
using Mono.Cecil.Cil;
using System.Security.Cryptography;

internal static class MetadataChecks
{
    public static void Run(string gameRoot, string candidate, Action<bool, string> check)
    {
        var managed = Path.Combine(gameRoot, "Hollow Knight Silksong_Data", "Managed");
        var gameFile = Path.Combine(managed, "Assembly-CSharp.dll");
        check(Convert.ToHexString(SHA256.HashData(File.ReadAllBytes(gameFile))) ==
            "38B721584AC2B205BF0771A55DEF07F93C1E6270E1CC2927EAB078DE803A2139", "Actual game assembly 1.1.33502");
        using var resolver = new DefaultAssemblyResolver();
        resolver.AddSearchDirectory(managed);
        resolver.AddSearchDirectory(Path.Combine(gameRoot, "BepInEx/core"));
        var options = new ReaderParameters { AssemblyResolver = resolver };
        using var asm = AssemblyDefinition.ReadAssembly(gameFile, options);
        var sequence = asm.MainModule.Types.Single(t => t.Name == "HitSequence");
        var entries = sequence.Fields.Single(f => f.Name == "hitTargets");
        var target = entries.FieldType.GetElementType().Resolve().Fields.Single(f => f.Name == "Target");
        check(entries.FieldType is ArrayType && target.FieldType.Name == "HitRigidbody2D", "Serialized sequence membership fields verified");
        var layers = asm.MainModule.Types.Single(t => t.Name == "PhysLayers");
        check(Convert.ToInt32(layers.Fields.Single(f => f.Name == "HERO_ATTACK").Constant) == 17 &&
            Convert.ToInt32(layers.Fields.Single(f => f.Name == "INTERACTIVE_OBJECT").Constant) == 19, "Real attack and interactive layer indices verified");
        var travel = asm.MainModule.Types.Single(t => t.Name == "NailSlashTravel");
        check(travel.Methods.Single(m => m.Name == "FixedUpdate").Body.Instructions.Any(i =>
            i.Operand is MethodReference { Name: "SetCollidersActive" }), "Native travel can reopen colliders during FixedUpdate");
        using var built = AssemblyDefinition.ReadAssembly(candidate, options);
        var guard = built.MainModule.Types.Single(t => t.Name == "SwordQiSequenceGuard");
        var fire = built.MainModule.Types.Single(t => t.Name == "SwordQiProjectile").Methods.Single(m => m.Name == "Fire");
        var calls = fire.Body.Instructions.Select(i => i.Operand).OfType<MethodReference>().ToList();
        check(calls.Count(m => m.Name == "StartSlash") == 1 && calls.Count(m => m.Name == "Attach") == 1 &&
              calls.FindIndex(m => m.Name == "StartSlash") < calls.FindLastIndex(m => m.Name == "Destroy") &&
              calls.FindLastIndex(m => m.Name == "Destroy") < calls.FindIndex(m => m.Name == "Attach"),
              "Compiled injection follows the native attack and scheduled clone cleanup");
        var il = guard.Methods.Concat(guard.NestedTypes.SelectMany(t => t.Methods)).Where(m => m.HasBody)
            .SelectMany(m => m.Body.Instructions).ToArray();
        var fieldWrites = il.Where(i => i.OpCode.Code is Code.Stfld or Code.Stsfld).Select(i => ((FieldReference)i.Operand).DeclaringType).ToArray();
        check(fieldWrites.All(t => t.Name == guard.Name || t.DeclaringType?.Name == guard.Name),
            "Guard stores fields only on its own types");
        var methods = il.Select(i => i.Operand).OfType<MethodReference>().ToArray();
        var forbidden = new[] {"HitInstance", "HitTaker", "DamageEnemies", "HitSequence", "PlayerData",
            "HealthManager", "GameManager", "SteamUserStats", "SaveGameData", "PlayMakerFSM", "Harmony"};
        check(!methods.Any(m => forbidden.Contains(m.DeclaringType.Name) || m.Name.StartsWith("set_") ||
              m.Name is "SetValue" or "Invoke" or "SendMessage" or "PreventDamage" or "Hit"),
              "No native puzzle, hit, game-state, method-patching, reflective write or progress calls");
        check(il.Where(i => i.OpCode.Code == Code.Ldstr).Select(i => (string)i.Operand).Order()
            .SequenceEqual(new[] { "hitTargets", "Target" }.Order()), "Only membership names reflected, no progress fields or scene-name tests");
        var dependencies = methods.Where(m => m.DeclaringType.Scope.Name is "Assembly-CSharp" or "UnityEngine.CoreModule" or "UnityEngine.Physics2DModule").ToArray();
        check(dependencies.Any(m => m.Name == "IgnoreCollision") && dependencies.All(m => m.Resolve() != null),
              "All guard game and physics API method references resolve against original runtime libraries");
    }
}
