using Mono.Cecil;
using System.Text.Json;
using System.Security.Cryptography;
using Mono.Cecil.Cil;
var game = args.Length > 0 ? args[0] : Environment.GetEnvironmentVariable("SILKSONG_GAME_ROOT")
    ?? throw new ArgumentException("Pass the game directory or set SILKSONG_GAME_ROOT.");
var data = Path.Combine(game, "Hollow Knight Silksong_Data");
var plugins = args.Length > 1 ? args[1] : Path.Combine(game, "BepInEx/plugins");
using var targetDoc = JsonDocument.Parse(File.ReadAllBytes("BuildTarget.json"));
var target = targetDoc.RootElement;
string Target(string key) => target.GetProperty(key).GetString()!;
string Hash(string path) { using var input = File.OpenRead(path); return Convert.ToHexString(SHA256.HashData(input)); }
var hcVersion = Target("HornetCrestVersion");
var patchVersion = Target("MiyabiVersion");
int checks = 0;
void Check(bool ok, string label) { if (!ok) throw new Exception(label); checks++; Console.WriteLine("PASS " + label); }
Check(Hash("ReferenceData/sources.json") == Target("ReferenceHash"), "Reviewed reference manifest");
using var sourceDoc = JsonDocument.Parse(File.ReadAllBytes("ReferenceData/sources.json"));
var source = sourceDoc.RootElement;
Check(new[] { "GameVersion", "UnityVersion", "GameAssemblyHash" }.All(k => source.GetProperty(k).GetString() == Target(k)),
      "Extracted game, engine and assembly match build target");
foreach (var (key, directory) in new[] { ("Inputs", data), ("Outputs", "ReferenceData") })
{
    var entries = source.GetProperty(key).EnumerateObject().ToArray();
    foreach (var entry in entries)
        if (Hash(Path.Combine(directory, entry.Name)) != entry.Value.GetString())
            throw new InvalidDataException($"Regenerate the reference snapshot: {entry.Name} changed.");
    Check(entries.Length > 0, $"{entries.Length} verified reference {key}");
}
Check(Hash("Source/Resources/NativeHUD.png") == source.GetProperty("NativeHUD").GetString(),
      "HUD matches the pixel-verified extraction");
using var resolver = new DefaultAssemblyResolver();
resolver.AddSearchDirectory(Path.Combine(game, "BepInEx/core"));
resolver.AddSearchDirectory(Path.Combine(data, "Managed"));
AssemblyDefinition PluginAssembly(string name) => AssemblyDefinition.ReadAssembly(Path.Combine(plugins, name), new ReaderParameters { AssemblyResolver = resolver });
using var customizer = PluginAssembly("Customizer/Customizer.dll");
var getPacks = customizer.MainModule.Types.Single(t=>t.FullName=="Customizer.Customizer").Methods.Single(m=>m.Name=="GetTexturePacks");
Check(getPacks.IsStatic && getPacks.Parameters.Count==1 && getPacks.Parameters[0].ParameterType.FullName=="System.Collections.Generic.List`1<tk2dSpriteCollectionData>","Customizer hook signature");
using var hc = PluginAssembly("chenkehan-HornetCrest/HornetCrest.dll");
Check(hc.Name.Version == new Version(hcVersion + ".0"), "HornetCrest assembly " + hcVersion);
var entrypoint = hc.MainModule.Types.Single(t => t.Name == "HornetCrestPlugin");
var metadata = entrypoint.CustomAttributes.Single(a => a.AttributeType.Name == "BepInPlugin");
Check(metadata.ConstructorArguments[0].Value.ToString() == "io.github.chenkehan.hornetcrest" &&
      metadata.ConstructorArguments[2].Value.ToString() == hcVersion, "HornetCrest loader ID and version");
var dash = hc.MainModule.Types.Single(t => t.Name == "InheritedSpellEffects").Methods.Single(m => m.Name == "TryDash");
Check(dash.IsStatic && dash.ReturnType.Name == "Boolean" && dash.Parameters.Count == 1 &&
      dash.Parameters[0].ParameterType.Name == "HeroController" && dash.Parameters[0].Name == "hero",
      "Replacement dash postfix parameter and return signature");
var calls=hc.MainModule.GetMemberReferences().OfType<MethodReference>().ToArray();
Check(calls.Any(m=>m.DeclaringType.Name=="CollectableUIMsg" && m.Name=="Spawn" && m.Parameters.Count==3 && m.Parameters[1].ParameterType.Name=="UIMsgPopupBaseBase"),"1.1 pickup popup signature");
Check(calls.Any(m=>m.DeclaringType.Name=="InventoryItemToolManager" && m.Name=="CanChangeEquips" && m.Parameters.Count==3 && m.Parameters[2].ParameterType.Name=="LocalisedString"),"1.1 tool toggle signature");
Check(calls.Any(m=>m.DeclaringType.Name=="StatusVignette" && m.Name=="GetInstance"),"1.1 active vignette selection");
var mode=hc.MainModule.Types.Single(t=>t.FullName=="HornetCrest.VisualMode");
Check(mode.Fields.Where(f=>f.IsLiteral).Select(f=>f.Name).SequenceEqual(new[]{"Soft","Original","Low"}),"All three visual modes");
var optical=hc.MainModule.Types.Single(t=>t.Name=="LocalGlow");
var opticalRefs=optical.Methods.Where(m=>m.HasBody).SelectMany(m=>m.Body.Instructions).Select(i=>i.Operand).OfType<MethodReference>().ToArray();
Check(!opticalRefs.Any(m=>m.DeclaringType.Name.Contains("ParticleSystem") || m.DeclaringType.Name.Contains("Damage") || m.DeclaringType.Name=="PlayerData"),"Glow pass has no particle, damage or save calls");
Check(opticalRefs.Any(m=>m.Name=="set_shader") && opticalRefs.Any(m=>m.Name=="SmoothStep"),"Optical shader and time envelope present");
var settings=hc.MainModule.Types.Single(t=>t.Name=="VfxSettings");
Check(settings.Methods.Single(m=>m.Name=="Poll").Body.Instructions.Any(i=>i.Operand is MethodReference mr&&mr.Name=="GetKeyDown"),"Visual mode hotkey polled");
var rail = hc.MainModule.Types.Single(t=>t.FullName=="HornetCrest.NativeHudRail");
var refresh=rail.Methods.Single(m=>m.Name=="Refresh");
Check(!refresh.IsStatic && refresh.Parameters.Select(p=>p.ParameterType.Name).SequenceEqual(new[]{"Vector3","Single","Boolean","Single"}),
      "HornetCrest ring hook exists uniquely with expected signature");
foreach(var field in new[]{("_ring","System.Boolean"),("_renderer","UnityEngine.MeshRenderer"),("_emptySprite","tk2dSprite")})
 Check(rail.Fields.Any(f=>f.Name==field.Item1 && f.FieldType.FullName==field.Item2),"Harmony private field binding "+field.Item1);
using var tk = AssemblyDefinition.ReadAssembly(Path.Combine(game,"Hollow Knight Silksong_Data/Managed/TeamCherry.TK2D.dll"));
var definition=tk.MainModule.Types.Single(t=>t.Name=="tk2dSpriteDefinition");
using var patch = PluginAssembly("MiyabiHornetCrestCompat.dll");
var bindingCount = RuntimeBindings.Check(hc, patch);
Check(bindingCount > 0, $"Resolved {bindingCount} distinct literal Harmony member names in compiled plugins");
var plug=patch.MainModule.Types.Single(t=>t.Name=="Plugin");
Check(plug.CustomAttributes.Single(a=>a.AttributeType.Name=="BepInPlugin").ConstructorArguments[2].Value.ToString()==patchVersion,"Miyabi plugin version matches assembly");
Check(plug.CustomAttributes.Any(a=>a.AttributeType.Name=="BepInDependency" && a.ConstructorArguments.Count==2 && a.ConstructorArguments[0].Value.ToString()=="io.github.chenkehan.hornetcrest" && a.ConstructorArguments[1].Value.ToString()==hcVersion),"Miyabi plugin requires HornetCrest " + hcVersion);
var awake = plug.Methods.Single(m => m.Name == "Awake").Body.Instructions;
var guard = awake.Single(i => i.OpCode.Code == Code.Newobj && i.Operand is MethodReference m && m.DeclaringType.FullName == "System.Version" && m.Parameters.Count == 3);
int Ldc(Instruction i) => i.OpCode.Code switch
{
    >= Code.Ldc_I4_0 and <= Code.Ldc_I4_8 => (int)i.OpCode.Code - (int)Code.Ldc_I4_0,
    Code.Ldc_I4 or Code.Ldc_I4_S => Convert.ToInt32(i.Operand),
    _ => throw new InvalidDataException("Unexpected version guard instruction")
};
Check(new Version(Ldc(guard.Previous.Previous.Previous), Ldc(guard.Previous.Previous), Ldc(guard.Previous)).ToString() == hcVersion,
      "Runtime guard accepts the same HornetCrest version");
var writes=plug.Methods.Single(m=>m.Name=="CopyVisual").Body.Instructions.Where(i=>i.OpCode.Code==Mono.Cecil.Cil.Code.Stfld).Select(i=>((FieldReference)i.Operand).Name).ToArray();
Check(writes.Length > 0 && writes.All(n=>definition.Fields.Any(f=>f.Name==n)),"All visual fields exist in installed TK2D");
Check(!writes.Any(n=>n.Contains("collider",StringComparison.OrdinalIgnoreCase)||n=="attachPoints"||n=="name"),"Original collider metadata, attachments and sprite names preserved");
Check(!plug.Methods.SelectMany(m=>m.HasBody?m.Body.Instructions:Enumerable.Empty<Mono.Cecil.Cil.Instruction>()).Any(i=>i.Operand is MemberReference mr && mr.DeclaringType != null && (mr.DeclaringType.FullName.Contains("PlayerData")||mr.DeclaringType.FullName.Contains("tk2dSpriteAnimationClip"))),"No save data or animation-clip modification references");
using var frames=JsonDocument.Parse(File.ReadAllText("ReferenceData/bind-frames.json"));
var rows=frames.RootElement.EnumerateArray().ToArray();
Check(Enumerable.Range(0,5).All(i=>rows.Any(r=>r.GetProperty("sprite").GetString()=="Hornet_Focus_Air"+i.ToString("D4")&&r.GetProperty("alphaBox").ValueKind==JsonValueKind.Array && r.GetProperty("skin").GetBoolean())),"Current skin focus donor poses are visible");
var poses=new[]{6,8,9,10,11,12,13,14};
foreach(var p in poses) Check(rows.Any(r=>r.GetProperty("sprite").GetString()=="intro_bind_stand"+p.ToString("D4")&&r.GetProperty("alphaBox").ValueKind==JsonValueKind.Array),"Nontransparent donor pose "+p);
Check(rows.Any(r=>r.GetProperty("sprite").GetString()=="warrior_rage_bind0003"&&r.GetProperty("alphaBox").ValueKind==JsonValueKind.Array),"Nontransparent rage donor");
foreach(var prefix in new[]{"Reserve_Bind_Ground","Reserve_Bind_Air"})
 Check(Enumerable.Range(0,8).All(p=>rows.Any(r=>r.GetProperty("sprite").GetString()==prefix+p.ToString("D4"))),"All eight target frames: "+prefix);
bool Frame(string group, string sprite) => rows.Count(r => r.GetProperty("collection").GetString() == group && r.GetProperty("sprite").GetString() == sprite) == 1;
Check(Enumerable.Range(1, 7).All(i => Frame("Knight", $"focus_twirl_intro{i:D4}")), "All seven twirl target frames");
Check(Enumerable.Range(1, 2).All(i => Frame("Hornet CrestWeapon Warrior Cln", $"warrior_rage_bind{i:D4}")), "Both rage startup frames");
using var hud=JsonDocument.Parse(File.ReadAllText("ReferenceData/hud-sprites.json"));
var orb=hud.RootElement.GetProperty("spriteDefinitions").EnumerateArray().Where(s=>s.GetProperty("name").GetString().StartsWith("Hornet_Soul_Orb_Fill")||s.GetProperty("name").GetString().StartsWith("soulorb_flash")).ToArray();
Check(orb.Length==10 && orb.Count(o => o.GetProperty("name").GetString().StartsWith("Hornet_Soul_Orb_Fill")) == 6,"Exact six orb fill and four flash definitions targeted");
Check(patch.Name.Version == new Version(patchVersion + ".0"), "Miyabi release " + patchVersion);
var resource=(EmbeddedResource)patch.MainModule.Resources.Single(r=>r.Name=="MiyabiCompat.NativeHUD.png");
Check(resource.GetResourceData().SequenceEqual(File.ReadAllBytes("Source/Resources/NativeHUD.png")),"Verified native HUD PNG embedded byte-for-byte");
using var gameAsm=AssemblyDefinition.ReadAssembly(Path.Combine(game,"Hollow Knight Silksong_Data/Managed/Assembly-CSharp.dll"));
Check(Hash(gameAsm.MainModule.FileName) == Target("GameAssemblyHash"), "Windows Steam " + Target("GameVersion") + " game assembly");
var hero=gameAsm.MainModule.Types.Single(t=>t.Name=="HeroController");
Check(hero.Methods.Any(m=>m.Name=="SilkChargeEnd"&&m.IsPublic&&m.Parameters.Count==0),"Actual SilkChargeEnd hook signature");
Check(hero.Fields.Any(f=>f.Name=="inputHandler"&&f.FieldType.Name=="InputHandler"),"Private input field exists");
Check(new[] { "rageModeEffect", "reaperModeEffect", "airDashed", "dashQueueSteps", "startWithDash" }.All(n => hero.Fields.Any(f => f.Name == n)),
      "Hero visual and dash reflection targets");
var heroConfig = gameAsm.MainModule.Types.Single(t => t.Name == "HeroControllerConfig");
Check(new[] { "canNailCharge", "chargeSlashRecoils", "chargeSlashLungeSpeed", "chargeSlashLungeDeceleration", "chargeSlashChain", "heroAnimOverrideLib" }
    .All(n => heroConfig.Fields.Any(f => f.Name == n)), "Inherited charge attack configuration fields");
bool Signature(string type, string name, params string[] parameters) => gameAsm.MainModule.Types.Where(t => t.Name == type)
    .SelectMany(t => t.Methods).Count(m => m.Name == name && m.Parameters.Select(p => p.ParameterType.Name).SequenceEqual(parameters)) == 1;
Check(Signature("GameManager", "SetLoadedGameData", "SaveGameData", "Int32") && Signature("HeroController", "OnDestroy"),
      "Save-load and hero cleanup overloads");
Check(Signature("DamageEnemies", "DoDamage", "GameObject", "Boolean") && Signature("HealthManager", "TakeDamage", "HitInstance"),
      "Combo and inheritance damage method overloads");
Check(Signature("BindOrbHudFrame", "DoChangeFrame", "Boolean", "Boolean") &&
      Signature("ToolItemManager", "IsToolEquipped", "ToolItem", "ToolEquippedReadSource"), "HUD and innate tool method overloads");
var nativeFinish=hero.Methods.Single(m=>m.Name=="FinishedDashing");
Check(nativeFinish.Body.Instructions.Any(i=>i.OpCode.Code==Mono.Cecil.Cil.Code.Ldstr&&(string)i.Operand=="TRY SPRINT"),"Handoff uses actual native dash-end event");
using var sprintJson=JsonDocument.Parse(File.ReadAllText("ReferenceData/Sprint-fsm.json"));
var sprintStates=sprintJson.RootElement.GetProperty("fsm").GetProperty("states").EnumerateArray().ToArray();
Check(new[]{"Idle","Dashed"}.All(n=>sprintStates.Single(s=>s.GetProperty("name").GetString()==n).GetProperty("transitions").EnumerateArray().Any(t=>t.GetProperty("fsmEvent").GetProperty("name").GetString()=="TRY SPRINT")),"Allowed sprint states handle requested event");
using var specialJson=JsonDocument.Parse(File.ReadAllText("ReferenceData/Silk Specials-fsm.json"));
var ending=specialJson.RootElement.GetProperty("fsm").GetProperty("states").EnumerateArray().Single(s=>s.GetProperty("name").GetString()=="Silk Charge End").GetProperty("actionData").GetProperty("fsmStringParams").EnumerateArray().Select(x=>x.GetProperty("value").GetString()).ToList();
Check(new[]{"RegainControl", "StartAnimationControlToIdle"}.All(n => ending.IndexOf(n) >= 0 && ending.IndexOf(n) < ending.IndexOf("SilkChargeEnd")),"Sprint hook follows actual control and animation cleanup");
var states=specialJson.RootElement.GetProperty("fsm").GetProperty("states").EnumerateArray().ToDictionary(s=>s.GetProperty("name").GetString()!);
JsonElement Data(string n)=>states[n].GetProperty("actionData");
string[] Actions(string n)=>Data(n).GetProperty("actionNames").EnumerateArray().Select(x=>x.GetString()!.Split('.').Last()).ToArray();
string[] Strings(string n)=>Data(n).GetProperty("fsmStringParams").EnumerateArray().Select(x=>x.GetProperty("value").GetString()!).ToArray();
string[] Objects(string n)=>Data(n).GetProperty("fsmOwnerDefaultParams").EnumerateArray().Select(x=>x.GetProperty("gameObject").GetProperty("name").GetString()!).ToArray();
bool Edge(string n,string ev,string to)=>states[n].GetProperty("transitions").EnumerateArray().Any(t=>t.GetProperty("fsmEvent").GetProperty("name").GetString()==ev&&t.GetProperty("toState").GetString()==to);
Check(Edge("Silk Charge End","FINISHED","Check Init") && states.ContainsKey("Idle"), "Silk charge returns to a valid dash handoff state");
Check(Edge("Taunt Check","SPECIAL","Special Challenge") && Edge("Taunt Check","ON GROUND","Silk Check"), "Separate native challenge and grounded Taunt routes");
Check(Edge("Voice Type","BEAST","Beast") && Edge("Beast","FINISHED","Taunt Antic") && Edge("Voice Type","FINISHED","Standard"), "Native Beast and standard Taunt voice routes");
Check(Edge("Taunt Antic Rings","FINISHED","Taunt Rings") && Actions("Taunt Antic Rings").Contains("PlayRandomAudioClipTable") &&
      Actions("Taunt End").Count(a => a == "PlayRandomAudioClipTable") == 1, "Ring voice and unique Taunt tail sound");
var cost = specialJson.RootElement.GetProperty("fsm").GetProperty("variables").GetProperty("intVariables")
    .EnumerateArray().Single(v => v.GetProperty("name").GetString() == "Taunt Cost");
var payment = Data("Silk Taunt");
var amountBytes = payment.GetProperty("byteData").EnumerateArray()
    .Skip(payment.GetProperty("paramDataPos")[1].GetInt32()).Take(payment.GetProperty("paramByteDataSize")[1].GetInt32()).Select(x => x.GetByte()).ToArray();
// This build serializes FsmInt as a four-byte integer, a useVariable byte and its UTF-8 variable name.
Check(cost.GetProperty("value").GetInt32() == 1 && Actions("Silk Taunt")[0] == "TakeSilk" && payment.GetProperty("actionEnabled")[0].GetInt32() == 1 &&
      payment.GetProperty("paramName")[1].GetString() == "amount" && amountBytes.Length > 5 && amountBytes[4] == 1 &&
      System.Text.Encoding.UTF8.GetString(amountBytes.AsSpan(5)) == "Taunt Cost", "Enabled Taunt payment uses the native one-silk cost variable");
Check(Edge("Silk Check","FINISHED","Silk Taunt")&&Edge("Silk Taunt","FINISHED","Voice Type")&&Edge("Standard","FINISHED","Taunt Antic"),"Native silk payment and voice occur before combined gate");
Check(Edge("Silk Check","SILKLESS","Voice Type")&&Strings("Silk Check").Contains("")&&Strings("Silk Taunt").Contains("SilkTaunted"),"Silkless path distinguished by native method marker");
Check(Actions("Silk Taunt").Count(n=>n=="TakeSilk")==1&&Objects("Silk Taunt").Contains("Taunt Thread"),"Native Taunt payment and distinct Taunt Thread binding preserved");
Check(Actions("Parry Start").Count(n=>n=="TakeSilk")==1&&Actions("Parry Start").Count(n=>n=="PlayRandomAudioClipTableV3")==1,"Exact extra payment and competing parry voice targets");
Check(Actions("Parry Start").Contains("BoolTestToGameObject")&&Objects("Parry Start").Contains("Parry Stance Flash")&&Actions("Parry Start").Count(a=>a=="AudioPlayerOneShotSingle")==1,"Native parry thread selector, flash and prepare sound present");
Check(Data("Parry Start").GetProperty("fsmGameObjectParams").EnumerateArray().Any(v=>v.GetProperty("name").GetString()=="Parry Thread")&&Data("Parry Start").GetProperty("fsmGameObjectParams").EnumerateArray().Any(v=>v.GetProperty("name").GetString()=="Parry Thread Zap"),"Both normal and zap Cross Stitch thread objects available");
Check(Edge("Parry Stance","PARRIED","Parry Clash")&&Actions("Parry Clash").Contains("AudioPlayerOneShotSingle")&&Actions("Parry Cross Slash").Contains("AnimatorPlayStateWait"),"Real enemy-triggered counter retains clash sound and native Cross Slash animation");
var reachable=new HashSet<string>();var queue=new Queue<string>();queue.Enqueue("Parry Stance");
while(queue.TryDequeue(out var name)) { if(name=="Special End"||!reachable.Add(name))continue; foreach(var t in states[name].GetProperty("transitions").EnumerateArray())queue.Enqueue(t.GetProperty("toState").GetString()!); }
Check(reachable.All(n=>!Actions(n).Contains("TakeSilk")),"Entire native counter/recovery graph has no hidden second silk deduction");
Check(Objects("Special End").Contains("Taunt Thread")&&new[]{"Taunt Thread","Parry Thread","Parry Thread Zap"}.All(n=>Objects("Cancel All").Contains(n)),"Native success/interruption cleanup covers both thread effects");
Check(Actions("Taunt").Contains("CreateNoiseRect")&&Strings("Taunt").Contains("DID TAUNT")&&Actions("Taunt").Count(n=>n=="AudioPlayerOneShotSingle")==2,"Taunt enemy notification, noise and both audio actions preserved");
Check(Actions("Taunt Rings").Contains("PlayAudioEvent")&&Strings("Taunt Rings").Contains("DID TAUNT POSHANKA")&&Strings("Taunt Rings").Contains("RingTaunted"),"Ring branch retains original ring mechanics and voice");
var inheritance=hc.MainModule.Types.Single(t=>t.FullName=="HornetCrest.CrestInheritance").Methods.Single(m=>m.Name=="Has");
Check(inheritance.IsStatic&&inheritance.Parameters.Single().ParameterType.FullName=="System.String"&&inheritance.Body.Instructions.Any(i=>i.Operand is MethodReference m&&m.Name=="get_IsWorn")&&inheritance.Body.Instructions.Any(i=>i.Operand is MethodReference m&&m.Name=="Owned"),"Inheritance gate requires worn HornetCrest AND acquired crest");
var synergy=patch.MainModule.Types.Single(t=>t.Name=="TauntParry");
Check(synergy.NestedTypes.Single(t=>t.Name=="Gate").Methods.Single(m=>m.Name=="OnEnter").Body.Instructions.Any(i=>i.OpCode.Code==Mono.Cecil.Cil.Code.Ldstr&&(string)i.Operand=="Spell"),"Compiled synergy checks Shaman identity");
Check(synergy.NestedTypes.Single(t=>t.Name=="CommitTaunt").Methods.Single(m=>m.Name=="OnEnter").Body.Instructions.Where(i=>i.Operand is MethodReference).Select(i=>((MethodReference)i.Operand).Name).Contains("SilkTaunted"),"Compiled combined entry commits native Taunt buff");
Console.WriteLine($"Static binary/asset checks: {checks} passed. Static checks only for {Target("GameVersion")}.");
