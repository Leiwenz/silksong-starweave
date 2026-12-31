"""Read the installed data only. Run with UnityPy + Pillow; promote current/ after review."""
import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path
import re
import warnings

from PIL import Image
import UnityPy
from UnityPy.exceptions import UnityVersionFallbackWarning

ROOT = Path(__file__).resolve().parent
FSM_NAMES = {"Silk Specials", "Sprint"}
SKIN_GROUPS = {"Knight", "Hornet CrestWeapon Warrior Cln", "HUD Cln"}
# Match dependency CABs by their actual names in the parent bundle. File indices
# move between releases. Missing or renamed dependencies require a fresh review.
DEPENDENCIES = (
    "*_monoscripts", "localpoolprefabs_assets_shared", "sfxstatic_assets_shared",
    "globalpoolprefabs_assets_all", "herosfxstatic_assets_all", "camerashake",
    "herodynamic_assets_all", "sfxdynamic_assets_shared", "vibrationstatic_assets_vibrationdataasset",
    "audioobjects_assets_all", "crestitems", "toolitems", "localpoolprefabspatch_assets_shared",
    "sfxstatic_assets_areaant", "audiocuesdynamic_assets_shared",
)


def sha(file):
    with file.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest().upper()


def external_refs(item):
    if isinstance(item, dict):
        if item.get("m_FileID") and item.get("m_PathID"):
            yield item["m_FileID"], item["m_PathID"]
        for value in item.values():
            yield from external_refs(value)
    elif isinstance(item, list):
        for value in item:
            yield from external_refs(value)


def compare(old, new, key=""):
    if old == new:
        return
    if isinstance(old, dict) and isinstance(new, dict) and old.keys() == new.keys():
        for k in old:
            yield from compare(old[k], new[k], k)
    elif isinstance(old, list) and isinstance(new, list) and len(old) == len(new):
        for a, b in zip(old, new):
            yield from compare(a, b, key)
    else:
        yield key, old, new


def extract_fsms(base, inputs):
    fsms = {}
    refs = Counter()
    indices = {}
    for bundle in sorted(base.glob("fsmtemplates*.bundle")):
        for obj in UnityPy.load(str(bundle)).objects:
            if obj.type.name != "MonoBehaviour":
                continue
            tree = obj.read_typetree()
            name = tree.get("fsm", {}).get("name")
            if name not in FSM_NAMES:
                continue
            if name in fsms:
                raise ValueError(f"Duplicate FSM {name} in {bundle.name}")
            inputs.add(bundle)
            fsms[name] = tree
            for file_id, path_id in external_refs(tree):
                cab = obj.assets_file.externals[file_id - 1].path.split("/")[-1]
                refs[cab, path_id] += 1
                indices[cab] = file_id
            print(name, bundle.name, len(tree["fsm"]["states"]), "states")
    if set(fsms) != FSM_NAMES:
        raise ValueError(f"FSMs found: {list(fsms)}")

    resolved = {}
    for pattern in DEPENDENCIES:
        for bundle in sorted(base.rglob(pattern + ".bundle")):
            for asset in UnityPy.load(str(bundle)).assets:
                cab = asset.name
                if cab not in indices:
                    continue
                targets = {pid for name, pid in refs if name == cab}
                missing = targets - set(asset.objects)
                if missing or cab in resolved:
                    raise ValueError(f"Missing objects {missing} or duplicate CAB {cab} in {bundle}")
                inputs.add(bundle)
                resolved[cab] = bundle.name
                print(f"  m_FileID {indices[cab]:2}: {len(targets):2} targets in {bundle.name}")
    if missing_cabs := set(indices) - set(resolved):
        raise ValueError(f"Missing FSM dependencies: {missing_cabs}")
    print("Resolved", refs.total(), "external references to", len(refs), "unique objects")
    return fsms, {"References": refs.total(), "UniqueObjects": len(refs), "Bundles": len(resolved)}


def extract_sprites(base, skin, inputs):
    rows = []
    hud = None
    seen = set()
    for bundle in [base / "hud_assets_all.bundle", *sorted(base.glob("herocollections*.bundle"))]:
        for asset in UnityPy.load(str(bundle)).assets:
            for obj in asset.objects.values():
                if obj.type.name != "MonoBehaviour":
                    continue
                tree = obj.read_typetree()
                if "spriteDefinitions" not in tree:
                    continue
                name = asset.objects[tree["m_GameObject"]["m_PathID"]].read().m_Name
                if name not in SKIN_GROUPS:
                    continue
                if name in seen:
                    raise ValueError(f"Duplicate sprite collection {name}")
                inputs.add(bundle)
                seen.add(name)
                textures = []
                for ptr in tree["textures"]:
                    tx = asset.objects[ptr["m_PathID"]].read()
                    path = skin / name / (tx.m_Name + ".png")
                    inputs.add(path)
                    with Image.open(path) as source:
                        if source.size != (tx.m_Width, tx.m_Height):
                            raise ValueError(f"Wrong skin dimensions for {path}")
                        print(name, tx.m_Name, source.size)
                        if name == "HUD Cln":
                            if hud is not None or source.size != (4096, 4096):
                                raise ValueError("Unexpected HUD atlas count or size")
                            with Image.open(ROOT / "Source/Resources/NativeHUD.png") as native:
                                if native.size != source.size or tx.image.convert("RGBA").tobytes() != native.convert("RGBA").tobytes():
                                    raise ValueError("NativeHUD.png differs from the current game HUD")
                            hud = tree
                            print("Native HUD pixel match: True")
                        else:
                            textures.append(source.convert("RGBA"))
                if name == "HUD Cln":
                    continue
                for sprite in tree["spriteDefinitions"]:
                    if not any(s in sprite["name"].lower() for s in ("bind", "heal", "focus_twirl", "hornet_focus_air")):
                        continue
                    mi = sprite.get("materialId", 0)
                    uv = sprite["uvs"]
                    if not uv:
                        continue
                    image = textures[mi]
                    w, h = image.size
                    box = (round(min(u["x"] for u in uv) * w), round((1 - max(u["y"] for u in uv)) * h),
                           round(max(u["x"] for u in uv) * w), round((1 - min(u["y"] for u in uv)) * h))
                    rows.append(dict(collection=name, sprite=sprite["name"], material=mi, box=box,
                                     skin=True, alphaBox=image.crop(box).getchannel("A").getbbox()))
    if seen != SKIN_GROUPS or not rows or hud is None:
        raise ValueError(f"Incomplete sprite scan: {seen}")
    return hud, rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path, help="Game installation or Hollow Knight Silksong_Data directory")
    destination = parser.add_mutually_exclusive_group()
    destination.add_argument("--output", type=Path, default=ROOT / "current")
    destination.add_argument("--reference", action="store_const", dest="output", const=ROOT / "ReferenceData",
                             help="Write the reviewed snapshot to ReferenceData if all hashes match")
    parser.add_argument("--baseline", type=Path, default=ROOT / "ReferenceData")
    args = parser.parse_args()
    data = args.data.resolve()
    if (data / "Hollow Knight Silksong_Data").is_dir():
        data = data / "Hollow Knight Silksong_Data"
    output = args.output.resolve()
    installation = data.parent if (data.parent / "Hollow Knight Silksong.exe").is_file() else data
    if output.is_relative_to(installation):
        raise ValueError("Choose a destination outside the game installation.")
    base = data / "StreamingAssets/aa/StandaloneWindows64"
    skin = data / "Mods/Customizer/XJY-Zycl_dhth"
    managers = data / "globalgamemanagers"
    assembly = data / "Managed/Assembly-CSharp.dll"
    inputs = {managers, assembly, skin / "active.txt"}
    env = UnityPy.load(str(managers))
    settings, = [obj for obj in env.objects if obj.type.name == "PlayerSettings"]
    game, = re.findall(rb"\d+\.\d+\.\d{4,}", settings.get_raw_data())
    unity = settings.assets_file.unity_version
    if not unity or unity == "0.0.0":
        raise ValueError("Cannot determine Unity version from globalgamemanagers")
    print("Game", game.decode(), "Unity", unity, "Assembly-CSharp", sha(assembly))
    # Many release bundles carry 0.0.0. Use this installation's engine metadata.
    UnityPy.config.FALLBACK_UNITY_VERSION = unity
    warnings.filterwarnings("ignore", category=UnityVersionFallbackWarning)
    fsms, stats = extract_fsms(base, inputs)
    hud, rows = extract_sprites(base, skin, inputs)
    documents = {name + "-fsm.json": tree for name, tree in fsms.items()}
    documents.update({"hud-sprites.json": hud, "bind-frames.json": rows})
    payload = {name: json.dumps(value, indent=2).encode() for name, value in documents.items()}
    for name, encoded in payload.items():
        old = args.baseline / name
        if not old.exists():
            continue
        changes = list(compare(json.loads(old.read_bytes()), json.loads(encoded)))
        print(name, "changes:", len(changes), dict(Counter(k for k, _, _ in changes)))
        shifts = Counter((a, b) for k, a, b in changes if k == "m_FileID")
        if shifts:
            print("  m_FileID remaps (before, after):", dict(sorted(shifts.items())))
    manifest = {
        "GameVersion": game.decode(), "UnityVersion": unity, "GameAssemblyHash": sha(assembly),
        "Inputs": {f.relative_to(data).as_posix(): sha(f) for f in sorted(inputs)},
        "NativeHUD": sha(ROOT / "Source/Resources/NativeHUD.png"),
        "ExternalObjects": stats,
        "Outputs": {n: hashlib.sha256(v).hexdigest().upper() for n, v in payload.items()},
    }
    payload["sources.json"] = json.dumps(manifest, indent=2).encode()
    if output == (ROOT / "ReferenceData").resolve():
        target = json.loads((ROOT / "BuildTarget.json").read_bytes())
        observed = hashlib.sha256(payload["sources.json"]).hexdigest().upper()
        if observed != target["ReferenceHash"]:
            raise ValueError(f"Reference hash {observed} differs from the reviewed build. "
                             "Run without --reference to inspect current/ first.")
    output.mkdir(parents=True, exist_ok=True)
    for name in payload:
        path = output / name
        if path.is_symlink() or (path.exists() and (not path.is_file() or path.stat().st_nlink > 1)):
            raise ValueError(f"Unexpected output path: {path}")
    for name, content in payload.items():
        (output / name).write_bytes(content)
    print(f"Written {len(payload)} files to {output}")


if __name__ == "__main__":
    main()
