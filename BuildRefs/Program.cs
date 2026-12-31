using Mono.Cecil;
using System.Security.Cryptography;
using System.Text.Json;

if (args.Length != 1) throw new ArgumentException("Pass the installed game root.");
var managed = Path.Combine(args[0], "Hollow Knight Silksong_Data", "Managed");
var dest = Directory.CreateDirectory("BuildRefs/refs").FullName;
using var target = JsonDocument.Parse(File.ReadAllBytes("BuildTarget.json"));
var expected = target.RootElement.GetProperty("GameAssemblyHash").GetString();
var files = new[] { "Assembly-CSharp.dll", "TeamCherry.TK2D.dll", "TeamCherry.Localization.dll",
                    "TeamCherry.SharedUtils.dll", "PlayMaker.dll" };
if (Directory.EnumerateFiles(dest, "*.dll").Any(p => !files.Contains(Path.GetFileName(p))))
    throw new InvalidOperationException("Unexpected compiler reference DLL in BuildRefs/refs.");

using var resolver = new DefaultAssemblyResolver();
resolver.AddSearchDirectory(managed);
foreach (var filename in files)
{
    // Read the exact bytes being publicized, never a previous build's compiler copy.
    var bytes = File.ReadAllBytes(Path.Combine(managed, filename));
    var hash = Convert.ToHexString(SHA256.HashData(bytes));
    if (filename == "Assembly-CSharp.dll" && hash != expected)
        throw new InvalidOperationException("Recheck game APIs before generating references.");
    using var input = new MemoryStream(bytes, writable: false);
    using var assembly = AssemblyDefinition.ReadAssembly(input, new ReaderParameters { AssemblyResolver = resolver });
    if (assembly.Name.Name != Path.GetFileNameWithoutExtension(filename))
        throw new InvalidOperationException("Unexpected assembly identity: " + filename);
    foreach (var type in assembly.MainModule.GetTypes())
    {
        if (type.Name == "<Module>") continue;
        if (type.IsNested) type.IsNestedPublic = true;
        else type.IsPublic = true;
        foreach (var field in type.Fields)
            if (!field.IsCompilerControlled && !field.Name.StartsWith("<") && !type.Events.Any(e => e.Name == field.Name))
                field.IsPublic = true;
        foreach (var method in type.Methods)
            if (!method.IsCompilerControlled && !method.Name.StartsWith("<") && method.Name != ".cctor")
                method.IsPublic = true;
    }
    assembly.Write(Path.Combine(dest, filename));
    Console.WriteLine($"Compiler reference {filename} from {hash}");
}
