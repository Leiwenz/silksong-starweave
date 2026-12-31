using System.Reflection.Metadata;
using System.Reflection.PortableExecutable;
using System.Security.Cryptography;
using System.Text.Json;
using System.Xml;
using System.Xml.Linq;

if (args.Length is < 3 or > 4 || (args.Length == 4 && args[3] != "--check"))
{
    Console.Error.WriteLine("Usage: ImportLocalArt <source-tree> <HornetCrest.dll> <MiyabiHornetCrestCompat.dll> [--check]");
    return 2;
}

try
{
    string root = Path.GetFullPath(args[0]);
    GuardPath(root);
    for (var parent = new DirectoryInfo(root); parent != null; parent = parent.Parent)
        if (File.Exists(Path.Combine(parent.FullName, "Hollow Knight Silksong.exe")))
            throw new IOException("Choose a source tree outside the game installation.");
    using var manifest = typeof(Program).Assembly.GetManifestResourceStream("AllowedResources.json")!;
    var allowed = JsonSerializer.Deserialize<Dictionary<string, Fingerprint>>(manifest)!;
    var plan = new List<Import>();
    var hornet = ReadPlugin(root, args[1], "HornetCrest", "HornetCrest/HornetCrest.csproj", "HornetCrest.", allowed, plan);
    var miyabi = ReadPlugin(root, args[2], "MiyabiHornetCrestCompat", "Source/MiyabiCompat.csproj", "MiyabiCompat.", allowed, plan);
    if ((hornet, miyabi) is not (("0.2.3.0", "1.0.5.0") or ("0.3.0.0", "1.1.0.0") or ("0.3.1.0", "1.1.1.0")))
        throw new InvalidDataException($"Unsupported plugin pair {hornet} / {miyabi}.");
    if (plan.Count != 19 || plan.Count != allowed.Count)
        throw new InvalidDataException("Whitelist and project resource counts differ.");

    // Resolve all conflicts before creating any directory or file.
    var missing = new List<Import>();
    foreach (var entry in plan)
    {
        GuardPath(entry.Path);
        if (Directory.Exists(entry.Path)) throw new IOException($"Directory at {entry.Label}.");
        if (!File.Exists(entry.Path)) { missing.Add(entry); continue; }
        using var existing = File.OpenRead(entry.Path);
        if (existing.Length != entry.Bytes.Length || !SHA256.HashData(existing).SequenceEqual(entry.Digest))
            throw new IOException($"Different existing resource at {entry.Label}. No resources written.");
    }
    Console.WriteLine($"Verified {hornet} / {miyabi} and {plan.Count} resource hashes. Already present: {plan.Count - missing.Count}.");
    if (args.Length == 4)
    {
        Console.WriteLine($"Check only. Would create {missing.Count} files.");
        return 0;
    }
    foreach (var entry in missing)
    {
        GuardPath(entry.Path);
        var folder = Path.GetDirectoryName(entry.Path)!;
        Directory.CreateDirectory(folder);
        GuardPath(folder);
        string temp = Path.Combine(folder, Path.GetRandomFileName());
        using (var output = new FileStream(temp, FileMode.CreateNew, FileAccess.Write, FileShare.None))
            output.Write(entry.Bytes);
        try
        {
            GuardPath(entry.Path);
            File.Move(temp, entry.Path, overwrite: false);
        }
        finally
        {
            if (File.Exists(temp)) File.Delete(temp);
        }
    }
    Console.WriteLine($"Imported {missing.Count} resources. No existing files replaced.");
    return 0;
}
catch (Exception e)
{
    Console.Error.WriteLine("Import stopped. " + e.Message);
    return 1;
}

static string ReadPlugin(string root, string dll, string assemblyName, string project, string prefix,
                         Dictionary<string, Fingerprint> allowed, List<Import> plan)
{
    // Read project declarations as data. Neither MSBuild nor the input DLL runs.
    string projectPath = Path.Combine(root, project);
    GuardPath(projectPath);
    using var xml = XmlReader.Create(projectPath, new XmlReaderSettings {
        DtdProcessing = DtdProcessing.Prohibit, XmlResolver = null, MaxCharactersInDocument = 1_000_000
    });
    var declarations = XDocument.Load(xml).Descendants("EmbeddedResource").ToDictionary(
        node => (string?)node.Attribute("LogicalName") ?? "",
        node => ((string?)node.Attribute("Include") ?? "").Replace('\\', '/'), StringComparer.Ordinal);
    var wanted = allowed.Where(p => p.Key.StartsWith(prefix, StringComparison.Ordinal)).ToArray();
    if (wanted.Length == 0 || declarations.Count != wanted.Length)
        throw new InvalidDataException($"{project}: expected {wanted.Length} explicit resource declarations.");

    using var file = File.OpenRead(dll);
    if (file.Length is <= 0 or > 64 * 1024 * 1024) throw new InvalidDataException("Unexpected plugin size.");
    using var pe = new PEReader(file);
    if (!pe.HasMetadata || pe.PEHeaders.CorHeader is not { } header)
        throw new InvalidDataException("Expected a managed plugin DLL.");
    var metadata = pe.GetMetadataReader();
    var identity = metadata.GetAssemblyDefinition();
    if (metadata.GetString(identity.Name) != assemblyName)
        throw new InvalidDataException($"Expected the {assemblyName} plugin.");
    var resources = metadata.ManifestResources.Select(metadata.GetManifestResource)
        .ToDictionary(r => metadata.GetString(r.Name), StringComparer.Ordinal);
    var directory = header.ResourcesDirectory;
    var section = pe.GetSectionData(directory.RelativeVirtualAddress);
    if (directory.Size <= 0 || directory.Size > section.Length)
        throw new InvalidDataException("Invalid managed resource directory.");

    foreach (var (key, spec) in wanted)
    {
        // Only a leaf from the compiled-in allowlist can become an output path.
        string leaf = key[prefix.Length..];
        if (leaf != Path.GetFileName(leaf) || leaf.IndexOfAny([':', '\\', '/']) >= 0 ||
            Path.GetExtension(leaf) is not (".png" or ".json") ||
            !declarations.TryGetValue(key, out string? include) || include != "Resources/" + leaf)
            throw new InvalidDataException($"Unexpected declaration for {key} in {project}.");
        if (!resources.TryGetValue(key, out var resource) || !resource.Implementation.IsNil)
            throw new InvalidDataException($"Expected embedded resource {key}.");
        int offset = checked((int)resource.Offset);
        if (offset < 0 || offset > directory.Size - sizeof(int) - spec.Length)
            throw new InvalidDataException($"Out-of-bounds resource {key}.");
        var reader = section.GetReader(offset, sizeof(int) + spec.Length);
        if (reader.ReadInt32() != spec.Length) throw new InvalidDataException($"Incorrect length for {key}.");
        var bytes = reader.ReadBytes(spec.Length);
        var digest = SHA256.HashData(bytes);
        if (Convert.ToHexString(digest) != spec.SHA256) throw new InvalidDataException($"SHA-256 mismatch for {key}.");
        string output = Path.Combine(Path.GetDirectoryName(projectPath)!, "Resources", leaf);
        plan.Add(new Import(output, key, bytes, digest));
    }
    return identity.Version.ToString();
}

static void GuardPath(string path)
{
    var full = Path.GetFullPath(path);
    if (OperatingSystem.IsWindows() && (full.StartsWith(@"\\") || full.AsSpan(2).Contains(':')))
        throw new IOException("Choose a local filesystem path without device names or streams.");
    for (string? p = full; p != null; p = Path.GetDirectoryName(p))
    {
        try
        {
            if ((File.GetAttributes(p) & FileAttributes.ReparsePoint) != 0)
                throw new IOException("Links and junctions in the source tree path are not supported.");
        }
        catch (FileNotFoundException) { }
        catch (DirectoryNotFoundException) { }
    }
}

internal sealed record Fingerprint(int Length, string SHA256);
internal sealed record Import(string Path, string Label, byte[] Bytes, byte[] Digest);
