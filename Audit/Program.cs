using Mono.Cecil;
using System.Security.Cryptography;

if (args.Length is < 1 or > 3) throw new ArgumentException("Expected <game> [plugins] [previous-managed-directory].");
var managed = Path.Combine(args[0], "Hollow Knight Silksong_Data", "Managed");
var plugins = args.Length > 1 ? args[1] : Path.Combine(args[0], "BepInEx/plugins");
using var resolver = new DefaultAssemblyResolver();
// The compile-time publicized copies must never satisfy a runtime reference.
foreach (var dir in resolver.GetSearchDirectories()) resolver.RemoveSearchDirectory(dir);
resolver.AddSearchDirectory(managed);
resolver.AddSearchDirectory(Path.Combine(args[0], "BepInEx/core"));
resolver.AddSearchDirectory(plugins);
foreach (var dir in Directory.EnumerateDirectories(plugins, "*", SearchOption.AllDirectories))
    resolver.AddSearchDirectory(dir);

int errors = 0;
var seen = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
foreach (var dll in Directory.EnumerateFiles(plugins, "*.dll", SearchOption.AllDirectories).Order())
{
    using var assembly = AssemblyDefinition.ReadAssembly(dll, new ReaderParameters { AssemblyResolver = resolver });
    if (!seen.Add(assembly.Name.Name))
    {
        Console.WriteLine($"Duplicate assembly {assembly.Name.Name}: {dll}");
        errors++;
    }
    int count = 0;
    var module = assembly.MainModule;
    foreach (var member in module.GetMemberReferences().Concat<MemberReference>(module.GetTypeReferences()))
    {
        var scope = member.DeclaringType?.Scope?.Name ?? (member as TypeReference)?.Scope?.Name ?? "";
        if (member.DeclaringType is ArrayType && member.Name is "Get" or "Set" or ".ctor" or "Address") continue;
        if (scope is "mscorlib" or "netstandard" || scope.StartsWith("System")) continue;
        count++;
        try
        {
            var actual = member.Resolve();
            if (actual == null || (actual is MethodDefinition m && member is MethodReference mr && m.HasThis != mr.HasThis))
            {
                Console.WriteLine($"Missing or changed [{scope}] {member}");
                errors++;
            }
        }
        catch (Exception ex)
        {
            Console.WriteLine($"Error [{scope}] {member} {ex.Message}");
            errors++;
        }
    }
    Console.WriteLine($"{assembly.Name.Name} {assembly.Name.Version} checked {count} references");
}
if (seen.Count == 0) throw new InvalidOperationException("No plugin assemblies to audit.");
Console.WriteLine($"Unresolved: {errors}");

if (args.Length == 3)
{
    // Informational comparison includes nonpublic members used by Harmony.
    // The plugin checks above determine whether a changed member was referenced.
    foreach (var name in new[] { "Assembly-CSharp.dll", "PlayMaker.dll", "TeamCherry.Localization.dll",
                                  "TeamCherry.SharedUtils.dll", "TeamCherry.TK2D.dll" })
    {
        var before = Path.Combine(args[2], name);
        var after = Path.Combine(managed, name);
        var beforeHash = Convert.ToHexString(SHA256.HashData(File.ReadAllBytes(before)));
        var afterHash = Convert.ToHexString(SHA256.HashData(File.ReadAllBytes(after)));
        Console.WriteLine($"{name} {beforeHash} -> {afterHash}");
        if (beforeHash == afterHash) continue;
        var oldMembers = Signatures(before);
        var newMembers = Signatures(after);
        var removed = oldMembers.Except(newMembers).Order().ToArray();
        var added = newMembers.Except(oldMembers).Order().ToArray();
        Console.WriteLine($"  Metadata differences: -{removed.Length} +{added.Length}");
        foreach (var member in removed) Console.WriteLine($"  - {member}");
        foreach (var member in added) Console.WriteLine($"  + {member}");
    }
}
return errors == 0 ? 0 : 1;

static HashSet<string> Signatures(string path)
{
    using var assembly = AssemblyDefinition.ReadAssembly(path);
    var result = new HashSet<string>();
    foreach (var type in assembly.MainModule.GetTypes())
    {
        result.Add($"{type.Attributes} {type.FullName} : {type.BaseType?.FullName}");
        foreach (var field in type.Fields) result.Add($"{field.Attributes} {field.FullName}");
        foreach (var method in type.Methods) result.Add($"{method.Attributes} {method.FullName}");
    }
    return result;
}
