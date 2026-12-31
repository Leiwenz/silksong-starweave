"""Build an offline standalone copy, preserving the working tree's dist and caches.

Requires .NET 10, Windows PowerShell and an existing offline test-game copy.
Only the isolated copy's Managed and BepInEx/core DLLs are accepted. Build
outputs are retained under this test's ignored .work directory.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import tempfile
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
STANDALONE = Path("RunLab/Standalone")
MANAGED = Path("Hollow Knight Silksong_Data/Managed")
CORE = Path("BepInEx/core")
EXPECTED_VERSION = "0.3.1"
ASSEMBLY = "Assembly-CSharp.dll"
PLUGIN_FILES = ("Build.ps1", "BuildTools.csproj", "Plugin.cs", "README.md", "StarWeave.csproj", "Verify.cs")
SHARED = ("StarCombat.cs", "StarCombatFlight.cs", "StarCombatRules.cs", "StarCombatSilk.cs",
          "StarWeaveSystem.cs", "VfxSettings.cs")


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()


def check(condition: bool, note: str) -> None:
    if not condition:
        raise AssertionError(note)
    print(f"PASS {note}", flush=True)


def require_plain(path: Path) -> None:
    info = path.lstat()
    if getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError(f"Linked input rejected: {path.name}")
    if stat.S_ISREG(info.st_mode) and info.st_nlink != 1:
        raise ValueError(f"Hard-linked input rejected: {path.name}")


def copy_refs(game: Path, copy: Path) -> None:
    if game.name.casefold() != "test-game":
        raise ValueError("The input must be an isolated test-game directory.")
    for parent in reversed((game, *game.parents)):
        require_plain(parent)
    for sub in (MANAGED, CORE):
        for parent in (game / sub.parts[0], game / sub):
            require_plain(parent)
        destination = copy / sub
        destination.mkdir(parents=True)
        for file in (game / sub).glob("*.dll"):
            require_plain(file)
            shutil.copyfile(file, destination / file.name)


def copy_project(target: Path) -> None:
    files = [Path("BuildTarget.json"), Path("BuildRefs/Program.cs"), Path("Audit/Program.cs")]
    files += [STANDALONE / name for name in PLUGIN_FILES]
    files += [Path("HornetCrest") / name for name in SHARED]
    for rel in files:
        destination = target / rel
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / rel, destination)


def run(args: list, cwd: Path, env: dict, expected: str | None = None) -> str:
    result = subprocess.run([str(item) for item in args], cwd=cwd, env=env, capture_output=True,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=180)
    raw = result.stdout + result.stderr
    try:
        output = raw.decode("utf-8")
    except UnicodeDecodeError:
        output = raw.decode("mbcs", errors="replace")
    ok = result.returncode == 0 if expected is None else result.returncode != 0 and expected in output
    if not ok:
        raise RuntimeError(f"Unexpected result {result.returncode}, expected {expected or 'success'}\n{output[-3000:]}")
    return output


def fingerprint() -> dict[str, str]:
    protected = [ROOT / "BuildTarget.json", *(ROOT / STANDALONE / "dist").glob("*")]
    return {str(path.relative_to(ROOT)): sha(path) for path in protected if path.is_file()}


def verify_offline(game: Path, dotnet: Path, shell: Path) -> None:
    cache = HERE / ".work"
    cache.mkdir(exist_ok=True)
    require_plain(cache)
    out = Path(tempfile.mkdtemp(prefix="standalone-", dir=cache))
    source = out / "source"
    fixture = out / "test-game"
    temp = out / "temp"
    temp.mkdir()
    original = fingerprint()
    copy_project(source)
    copy_refs(game, fixture)
    standalone = source / STANDALONE
    work = standalone / ".work"
    dist = standalone / "dist"
    target = source / "BuildTarget.json"
    manifest = json.loads(target.read_text(encoding="utf-8-sig"))
    check(sha(fixture / MANAGED / ASSEMBLY) == manifest["GameAssemblyHash"], "isolated native DLL hash matches root target")
    check(not list(fixture.rglob("*.exe")) and not (fixture / "BepInEx/plugins").exists(), "fixture contains references only")
    # A PowerShell 7 module path can hide Get-FileHash from a Windows PowerShell child.
    env = {key: value for key, value in os.environ.items()
           if key.upper() not in {"SILKSONG_GAME_ROOT", "PSMODULEPATH"}}
    env.update({key: str(temp) for key in ("APPDATA", "LOCALAPPDATA", "TEMP", "TMP", "DOTNET_CLI_HOME")})
    env.update(DOTNET_CLI_TELEMETRY_OPTOUT="1", DOTNET_NOLOGO="1", DOTNET_SKIP_FIRST_TIME_EXPERIENCE="1",
               DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE="1", DOTNET_GENERATE_ASPNET_CERTIFICATE="false",
               DOTNET_CLI_UI_LANGUAGE="en-US",
               NUGET_PACKAGES=str(temp / "packages"), NUGET_HTTP_CACHE_PATH=str(temp / "http"),
               NUGET_SCRATCH=str(temp / "scratch"), UseSharedCompilation="false", MSBUILDDISABLENODEREUSE="1",
               DOTNET_CLI_DO_NOT_USE_MSBUILD_SERVER="1")
    # Some .NET 10 SDKs leave netstandard2.1 in the pre-existing local package cache.
    ref_pack = Path("netstandard.library.ref/2.1.0")
    package_cache = Path(os.environ.get("NUGET_PACKAGES") or Path.home() / ".nuget/packages")
    if (package_cache / ref_pack).is_dir():
        shutil.copytree(package_cache / ref_pack, temp / "packages" / ref_pack)
    build = [shell, "-NoProfile", "-NonInteractive", "-File", standalone / "Build.ps1",
             "-GameRoot", fixture, "-Dotnet", dotnet]
    result = run(build, source, env)
    check("Unresolved: 0" in result and "Standalone checks passed: 27." in result,
          "full isolated build and 27 production checks pass with zero unresolved references")
    print(f"Full manifest {manifest['HornetCrestVersion']} / standalone {EXPECTED_VERSION}", flush=True)
    dll = dist / "StarWeave.dll"
    with ZipFile(dist / f"StarWeave-{EXPECTED_VERSION}.zip") as bundle:
        plugin = "BepInEx/plugins/StarWeave/StarWeave.dll"
        check(sorted(bundle.namelist()) == sorted([plugin, "README.md"]) and
              bundle.read(plugin) == dll.read_bytes() and bundle.read("README.md") == (standalone / "README.md").read_bytes(),
              "isolated ZIP contains the verified DLL and README only")
    print(f"Isolated DLL SHA256 {sha(dll)}", flush=True)
    published = ROOT / STANDALONE / "dist/StarWeave.dll"
    if published.is_file():
        check(sha(dll) == sha(published), "verifier-only change leaves published plugin bytes unchanged")
    baseline = ROOT / "BuildRefs/refs"
    if (baseline / ASSEMBLY).is_file():
        names = [ASSEMBLY, "PlayMaker.dll", "TeamCherry.Localization.dll", "TeamCherry.SharedUtils.dll", "TeamCherry.TK2D.dll"]
        check(all(sha(work / "BuildRefs/refs" / name) == sha(baseline / name) for name in names),
              "all five isolated compiler references match existing BuildRefs")

    verifier = work / "Verify/StarWeave.Verify.dll"

    def altered(label: str, **changes) -> Path:
        path = out / f"{label}.json"
        path.write_text(json.dumps({**manifest, **changes}), encoding="utf-8")
        return path

    def verify(binary: Path, target_file: Path, failure: str | None = None) -> str:
        return run([dotnet, verifier, binary, target_file, fixture], work, env, failure)

    check("Standalone checks passed: 27." in verify(dll, altered("future-full", HornetCrestVersion="9.8.7")),
          "full-only version changes are independent")
    verify(dll, altered("wrong-game", GameVersion="0.0.0"), "FAIL 03 game version and native assembly hash")
    print("PASS wrong native version rejected", flush=True)
    wrong_hash = altered("wrong-hash", GameAssemblyHash="0" * 64)
    verify(dll, wrong_hash, "FAIL 03 game version and native assembly hash")
    print("PASS wrong native hash rejected by standalone verifier", flush=True)

    # Each invalid plugin is built from source in this run's private scratch tree.
    # Its declared plugin version and the assembly revision can vary independently.
    for case, attribute, version in (
        ("attribute", "0.3.2", "0.3.1.0"),
        ("revision", "0.3.1", "0.3.1.1"),
        ("both-match-full", "0.3.2", "0.3.2.0"),
    ):
        project = out / case
        copy_project(project)
        folder = project / STANDALONE
        altered_plugin = folder / "Plugin.cs"
        code = altered_plugin.read_text(encoding="utf-8-sig")
        old = f'[BepInPlugin(Id, "StarWeave", "{EXPECTED_VERSION}")]'
        if code.count(old) != 1:
            raise ValueError("Review test expected a single pinned BepInPlugin version")
        altered_plugin.write_text(code.replace(old, f'[BepInPlugin(Id, "StarWeave", "{attribute}")]'), encoding="utf-8")
        shutil.copytree(work / "BuildRefs/refs", folder / ".work/BuildRefs/refs")
        output = project / "output"
        run([dotnet, "build", folder / "StarWeave.csproj", "-c", "Release", "-o", output,
             "--artifacts-path", project / "artifacts", "--configfile", work / "NuGet.Config",
             "-p:NuGetAudit=false", f"-p:GameRoot={fixture}", f"-p:AssemblyVersion={version}"], project, env)
        verify(output / "StarWeave.dll", target, "FAIL 02 standalone assembly and BepInEx plugin")
        print(f"PASS invalid {case} version rejected", flush=True)

    # The original pre-build guard must reject a wrong native target before emitting a DLL.
    negative = out / "invalid-hash-build"
    copy_project(negative)
    shutil.copyfile(wrong_hash, negative / "BuildTarget.json")
    bad_build = [shell, "-NoProfile", "-NonInteractive", "-File", negative / STANDALONE / "Build.ps1",
                 "-GameRoot", fixture, "-Dotnet", dotnet]
    run(bad_build, negative, env, "Expected Silksong")
    check(not (negative / STANDALONE / "dist").exists(), "existing pre-build hash check rejects mismatched target")
    check(original == fingerprint(), "original root target and published dist retain their fingerprints")
    print(f"Offline checks completed. Scratch directory {out.name} retained.", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--isolated-game", type=Path, required=True)
    parser.add_argument("--dotnet", type=Path, default=Path.home() / ".dotnet/dotnet.exe")
    parser.add_argument("--shell", type=Path, default=Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe")
    opts = parser.parse_args()
    verify_offline(opts.isolated_game.absolute(), opts.dotnet.absolute(), opts.shell.absolute())
