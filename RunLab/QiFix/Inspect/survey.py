"""Read-only asset preflight. Print interface facts, never raw assets or solution data."""
from pathlib import Path
from collections import Counter
import hashlib
import sys
import warnings

import UnityPy
from UnityPy.exceptions import UnityVersionFallbackWarning

data = Path(sys.argv[1]) / "Hollow Knight Silksong_Data"
base = data / "StreamingAssets/aa/StandaloneWindows64"
actual = hashlib.sha256((data / "Managed/Assembly-CSharp.dll").read_bytes()).hexdigest().upper()
if actual != "38B721584AC2B205BF0771A55DEF07F93C1E6270E1CC2927EAB078DE803A2139":
    raise ValueError("Review the updated assemblies before relying on this survey")
warnings.filterwarnings("ignore", category=UnityVersionFallbackWarning)
UnityPy.config.FALLBACK_UNITY_VERSION = "6000.0.61f1"
scripts = {o.path_id: o.read() for o in UnityPy.load(str(next(base.glob("*monoscripts.bundle")))).objects
           if o.type.name == "MonoScript"}
order = {s.m_ClassName: s.m_ExecutionOrder for s in scripts.values()}
for name in ("NailSlashTravel", "NailSlash", "tk2dSpriteAnimator", "DamageEnemies"):
    print(name, "script order", order[name])
    if order[name] >= 30000:
        raise ValueError("Recheck clone filter execution order")


def survey(path, kind):
    env = UnityPy.load(str(path))
    asset = max(env.assets, key=lambda a: len(a.objects))

    def load(ref):
        return asset.objects[ref["m_PathID"]].read_typetree()

    def label(obj):
        if obj.type.name != "MonoBehaviour":
            return obj.type.name
        sid = asset.script_types[obj.serialized_type.script_type_index].local_identifier_in_file
        return scripts[sid].m_ClassName if sid in scripts else ""

    def components(go):
        return [(label(asset.objects[e["component"]["m_PathID"]]), e["component"]) for e in go["m_Component"]]

    def attack_colliders(go):
        for name, ref in components(go):
            if name.endswith("Collider2D") and go["m_Layer"] == 17:
                yield go["m_Name"], name
            if name == "Transform":
                for child in load(ref)["m_Children"]:
                    yield from attack_colliders(load(load(child)["m_GameObject"]))

    found = Counter()
    for obj in asset.objects.values():
        if label(obj) != kind:
            continue
        tree = obj.read_typetree()
        if kind == "HitSequence":
            for item in tree["hitTargets"]:
                go = load(load(item["Target"])["m_GameObject"])
                parts = components(go)
                boxes = [load(ref) for name, ref in parts if name == "BoxCollider2D"]
                if (go["m_Layer"] != 19 or not any(name == "HitRigidbody2D" for name, _ in parts)
                        or len(boxes) != 1 or not boxes[0]["m_IsTrigger"] or not boxes[0]["m_Enabled"]):
                    raise ValueError("A sequence target no longer matches the supported collider layout")
                found["direct trigger receiver"] += 1
        else:
            go = load(tree["m_GameObject"])
            name = go["m_Name"]
            if name in ("Slash", "AltSlash", "UpSlash", "DownSlash", "WallSlash"):
                colliders = list(attack_colliders(go))
                if (name, "PolygonCollider2D") not in colliders:
                    raise ValueError("Missing wave collider")
                print(name, "HERO_ATTACK colliders:", colliders)
                found[name] += 1
    print(kind, dict(found))
    return found


receivers = survey(next(base.rglob("bay_island_test.bundle")), "HitSequence")
waves = survey(base / "heroloading_assets_all.bundle", "NailSlashTravel")
if receivers["direct trigger receiver"] != 4 or len(waves) != 5 or any(c != 1 for c in waves.values()):
    raise ValueError("Wrong number of receiver or wave types")
print("PASS native scene and attack asset preflight")
