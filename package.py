"""Build the two-plugin manager from the original 0.2.1 package and a verified stage."""
from pathlib import Path
import hashlib
import json
import shutil
import sys

ROOT = Path(__file__).resolve().parent
BINARIES = (
    "chenkehan-HornetCrest/HornetCrest.dll",
    "chenkehan-HornetCrest/HornetCrest.pdb",
    "MiyabiHornetCrestCompat.dll",
)


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest().upper()


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def validate(old, game, stage, target):
    asm = game / "Hollow Knight Silksong_Data/Managed/Assembly-CSharp.dll"
    if sha(asm) != target["GameAssemblyHash"]:
        raise ValueError("Unexpected game assembly. Recheck APIs and assets before packaging.")
    if sha(ROOT / "ReferenceData/sources.json") != target["ReferenceHash"]:
        raise ValueError("Reference snapshot has changed since review.")
    receipt = read_json(stage / "release.json")
    hashes = {name: sha(stage / name) for name in BINARIES}
    if receipt != {"Target": target, "Files": hashes}:
        raise ValueError("Staged files or target changed. Re-run Build.ps1.")
    # The original loader and save utility are the only payload inputs besides
    # the verified build and the default configuration. Never copy a whole worktree.
    manifest = old / "payload/manifest.json"
    if sha(manifest) != "D878DA362E653F368FF778AB4297FA1DCA0FA93892FD61A24BD1C2425CAA8CED":
        raise ValueError("Expected the original HornetCrest 0.2.1 payload manifest.")
    entries = read_json(manifest)["Files"]
    for entry in entries:
        if sha(old / "payload" / entry["Path"]) != entry["Hash"]:
            raise ValueError("Changed 0.2.1 input: " + entry["Path"])
    return entries


def manager(old, target):
    text = (old / "管理模组.ps1").read_text(encoding="utf-8-sig")

    def replace_once(before, after):
        nonlocal text
        if text.count(before) != 1:
            raise ValueError(f"Unexpected manager template: {before}")
        text = text.replace(before, after)

    replace_once("1.0.30000", target["GameVersion"])
    replace_once("    $oldPlugins=@()", """    $compat=Join-Path $modGame 'BepInEx/plugins/MiyabiHornetCrestCompat.dll'
    $symbols=Join-Path $modGame 'BepInEx/plugins/chenkehan-HornetCrest/HornetCrest.pdb'
    $oldPlugins=@()""")
    replace_once("if ($name -eq 'HornetCrest')", """if ($name -eq 'MiyabiHornetCrestCompat' -and (FullPath $file.FullName) -ne (FullPath $compat)) { throw '存在其他位置的星见雅兼容补丁，请先核对插件目录。' }
            if ($name -eq 'HornetCrest')""")
    replace_once("        AddChange $config (Join-Path $modPackage 'payload/default.cfg')", """        AddChange $symbols (Join-Path $modPackage 'payload/HornetCrest.pdb')
        if ((Test-Path -LiteralPath $compat) -or (Test-Path -LiteralPath (Join-Path $modGame 'Hollow Knight Silksong_Data/Mods/Customizer/XJY-Zycl_dhth/active.txt'))) {
            AddChange $compat (Join-Path $modPackage 'payload/MiyabiHornetCrestCompat.dll')
        }
        if (!(Test-Path -LiteralPath $config)) { AddChange $config (Join-Path $modPackage 'payload/default.cfg') }""")
    replace_once("        if (Test-Path -LiteralPath $config) { AddChange $config '' }",
                 "        foreach ($p in @($compat,$symbols,$config)) { if (Test-Path -LiteralPath $p) { AddChange $p '' } }")
    replace_once("if ($Mode -eq 'Install' -or $Mode -eq 'Uninstall') {", "if ($Mode -in @('Install','Uninstall','Restore')) {")
    return (text.replace("模组已卸载", "纹章及配套补丁已卸载").replace("其他模组不受影响", "星见雅皮肤文件及加载器保留")
                .replace("诊断功能默认关闭", "已有配置保留"))


def main(old, game, pkg):
    target = read_json(ROOT / "BuildTarget.json")
    stage = ROOT / "stage"
    entries = validate(old, game, stage, target)
    script = manager(old, target)
    if pkg.exists() and any(pkg.iterdir()):
        raise ValueError("Choose an empty output directory to avoid stale files.")
    dest = pkg / "payload"
    dest.mkdir(parents=True)
    for entry in entries:
        path = entry["Path"]
        if path == "HornetCrest.dll":
            continue
        (dest / path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(old / "payload" / path, dest / path)
    shutil.copytree(old / "第三方说明", pkg / "第三方说明")
    for filename in ("安装.cmd", "卸载.cmd", "撤销上次操作.cmd", "Manage.ps1"):
        shutil.copy2(old / filename, pkg)
    for name in BINARIES:
        shutil.copy2(stage / name, dest)
    (pkg / "管理模组.ps1").write_text(script, encoding="utf-8-sig")
    cfg = dest / "default.cfg"
    defaults = cfg.read_text(encoding="utf-8-sig").replace("v0.2.0", "v" + target["HornetCrestVersion"])
    cfg.write_text(defaults.rstrip() + "\n\n[Visuals]\n\nMode = Soft\nCycleKey = F6\n", encoding="utf-8")
    files = [{"Path": f.relative_to(dest).as_posix(), "Hash": sha(f)} for f in sorted(dest.rglob("*")) if f.is_file()]
    manifest = {"Version": target["HornetCrestVersion"], "MiyabiVersion": target["MiyabiVersion"],
                "GameAssemblyHash": target["GameAssemblyHash"], "GameVersion": target["GameVersion"],
                "SteamBuild": target["SteamBuild"], "UnityVersion": target["UnityVersion"], "Files": files}
    (dest / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print("Manifest payload files:", len(files))


if __name__ == "__main__":
    if len(sys.argv) != 4:
        raise SystemExit("Usage: package.py <HornetCrest-0.2.1> <game root> <empty output directory>")
    main(*map(Path, sys.argv[1:]))
