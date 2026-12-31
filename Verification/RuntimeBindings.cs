using Mono.Cecil;
using Mono.Cecil.Cil;

// A normal MemberRef audit cannot see Harmony's string-based member lookup.
// Recognize the emitted typeof(T), "member" arguments, then resolve them
// against the unmodified runtime assemblies. Dynamically selected types and
// names have their own explicit checks in Program.cs.
internal static class RuntimeBindings
{
    public static int Check(params AssemblyDefinition[] plugins)
    {
        var checkedMembers = new HashSet<string>();
        foreach (var plugin in plugins)
        foreach (var method in plugin.MainModule.GetTypes().SelectMany(t => t.Methods).Where(m => m.HasBody))
        {
            TypeReference type = null;
            string member = null;
            foreach (var i in method.Body.Instructions)
            {
                if (i.OpCode.Code == Code.Ldstr && i.Previous?.Operand is MethodReference { Name: "GetTypeFromHandle" } &&
                    i.Previous.Previous?.Operand is TypeReference owner)
                {
                    type = owner;
                    member = (string)i.Operand;
                }
                if (i.Operand is not MethodReference call || call.DeclaringType.FullName != "HarmonyLib.AccessTools")
                    continue;
                if (type != null && call.Name is "Method" or "Field" or "PropertyGetter")
                {
                    var key = $"{type.FullName}.{member} ({call.Name})";
                    if (checkedMembers.Add(key) && !Exists(type, member, call.Name))
                        throw new MissingMemberException(key + " required by " + method.FullName);
                }
                type = null;
                member = null;
            }
        }
        return checkedMembers.Count;
    }

    private static bool Exists(TypeReference type, string member, string lookup)
    {
        while (type != null)
        {
            var definition = type.Resolve() ?? throw new TypeLoadException(type.FullName);
            if (lookup switch
            {
                "Field" => definition.Fields.Any(f => f.Name == member),
                "PropertyGetter" => definition.Properties.Any(p => p.Name == member && p.GetMethod != null),
                _ => definition.Methods.Any(m => m.Name == member)
            }) return true;
            type = definition.BaseType;
        }
        return false;
    }
}
