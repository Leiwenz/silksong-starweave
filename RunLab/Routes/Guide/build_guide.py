"""仅以 Routes 与 Atlas 的离线表重建五钟索引。运行时无需执行此脚本。"""
from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROUTES = HERE.parent
ATLAS = ROUTES.parent / "Atlas"


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def main():
    with (ROUTES / "route-bells.tsv").open(encoding="utf-8-sig") as f:
        route = list(csv.DictReader(f, delimiter="\t"))
    if len(route) != 184 or any(int(r["ordinal"]) != i for i, r in enumerate(route, 1)):
        raise ValueError("五钟路线编号已经变更，需复核进度规则")
    if not all(a["target"] == b["scene"] for a, b in zip(route, route[1:])):
        raise ValueError("路线衔接中断")
    scenes = sorted({row["scene"] for row in route})
    target = HERE / "bells.json"
    required = [ATLAS / name for name in ("platforms.py", "rooms.json", "layers.json", "special.json")]
    required.extend(ATLAS / "terrain" / (scene + ".json") for scene in scenes)
    if not all(p.is_file() for p in required):
        # 公开版保留预生成的门前站台，缺少地形时不可用空数据覆盖它们。
        if not target.is_file():
            raise ValueError("缺少完整 Atlas 数据和预生成的 bells.json，请使用附带索引的离线包")
        packaged = read(target)
        ids = [(v["scene"], v["exit"], v["to"], v["gate"]) for v in packaged["steps"]]
        if ids != [(v["scene"], v["exit"], v["target"], v["entry"]) for v in route]:
            raise ValueError("预生成路线与当前表格不一致，需要完整数据重建")
        print(f"未附完整 Atlas 地形，已核对预生成的 {len(route)} 步路线，保留原 bells.json。")
        return
    # 只用已导出的地形，禁用刷新和游戏资源扫描。
    sys.path.insert(0, str(ATLAS))
    try:
        import platforms as pf
    finally:
        sys.path.pop(0)
    if Path(pf.__file__).resolve() != (ATLAS / "platforms.py").resolve():
        raise ValueError("找不到离线 Atlas 平台模型")
    rooms = read(ATLAS / "rooms.json")
    layers = read(ATLAS / "layers.json")
    special = read(ATLAS / "special.json")
    compact, studio = {}, {}
    for k in scenes:
        room = rooms[k]
        clear = ATLAS / "clearance" / (k + ".json")
        terrain = read(ATLAS / "terrain" / (k + ".json"))
        geo = pf.Geometry(terrain, read(clear) if clear.is_file() else {},
                          dict(room, special=special.get(k, [])), normal_world=True)
        gates = []
        for g in room["gates"]:
            if g["target"] not in rooms:
                continue
            gate = dict(name=g["name"], xy=[g["x"], g["y"]], to=g["target"],
                        gate=g["entry"], door=g["door"])
            if g.get("box"):
                gate["box"] = g["box"]
            pair = [a for a in rooms[g["target"]]["gates"] if a["name"] == g["entry"]]
            if len(pair) == 1:
                gate["arrival"] = [pair[0]["x"], pair[0]["y"]]
            if not g["door"]:
                try:
                    gate["approach"] = pf.gate_target(geo, g["name"])
                except ValueError:
                    pass
            gates.append(gate)
        benches = sorted({(p["x"], p["y"]) for p in room["points"] if p["kind"] == "bench"})
        controls = [[p["name"], p["x"], p["y"]] for p in room["points"] if p["kind"] == "switch"]
        extra = [u["target"] for u in layers.get(k, {}).get("layers", [])
                 if u.get("target") and ("boss" in u["target"].lower() or "_caravan" in u["target"])]
        compact[k] = dict(gates=gates, floors=pf.diagnostics(geo)["platforms"], benches=benches,
                          controls=controls, checkedGeometry=clear.is_file(), extra=extra)
    for r in route:
        n = int(r["ordinal"])
        scene = r["scene"]
        if r["exit"] != "variable":
            candidates = [g for g in compact[scene]["gates"] if (g["name"], g["to"], g["gate"]) ==
                          (r["exit"], r["target"], r["entry"])]
            if len(candidates) != 1 or "arrival" not in candidates[0]:
                raise ValueError(f"第 {n} 步在 Atlas 中没有唯一可核对的门")
            g = candidates[0]
            if max(abs(a - float(r[b])) for a, b in zip(g["xy"], ("x", "y"))) > .025:
                raise ValueError(f"第 {n} 步离线门坐标不一致")
        studio[n] = dict(scene=scene, section=r["section"], exit=r["exit"],
                         to=r["target"], gate=r["entry"], text=r["advice"])
    db = dict(revision=33502, steps=list(studio.values()), rooms=compact)
    target.write_text(json.dumps(db, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    counts = Counter("剧情" if r["exit"] == "variable" else "门" for r in route)
    print(f"五钟路线 {len(route)} 步，{len(compact)} 个主房间，"
          f"{counts['门']} 个出口和目标入口已核对，{counts['剧情']} 段剧情")


if __name__ == "__main__":
    main()
