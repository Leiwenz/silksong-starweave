"""Offline review of paired SilkPad observations and human-checked images.

No client imports, file access, key generation or menu traversal. Review one
observation at a time, keeping a fresh memory dictionary for each bench visit.
"""
from __future__ import annotations

import json
import math
import re
import sys

OBSERVE = "room near scan bag waters read=Linecaster,Lure,atBench,respawn snap status"
ROD = "Linecaster"
SLOTS = ("f", "uf", "df")
BAITS = ("普通饵", "熔岩饵", "蓝血饵")
_UNLOCK = (None, "haslavalure", "haslocketlure")
_PROTECTED = re.compile(r"ClearSave|Delete|SaveProfile|Options|Remap|Quit|ExitTo|Settings|MainMenu|/pause\b", re.I)
_DANGER = re.compile(r"\b(?:dead|hazard|trans|atk|swim|sprint|hp0/)\b")
_CONTINUE = "/NewPauseMenuScreen/Container/Controls/ContinueButton"
_CLOSED = "Closed"


class _Stop(ValueError):
    pass


def _check(ok, reason):
    if not ok:
        raise _Stop(reason)


def _pair(text):
    x,y = map(float,text.split(","))
    _check(math.isfinite(x) and math.isfinite(y), "角色位置或速度缺失")
    return x,y


def _sample(s, target):
    q,room,near = s["state"],s["room"],s["near"]
    water,bag = s["waters"],s["bag"]
    scene,raw = q["scene"],q["state"].strip()
    _check(scene and not scene.startswith(("Menu_","Pre_Menu","End_Game"))
           and raw.startswith(scene+" PLAYING ") and not _PROTECTED.search(raw)
           and q["autoPaused"] is False, "暂停、设置或不在正常游戏中")
    _check("PauseMenu" not in raw or raw.endswith(_CONTINUE), "暂停页焦点不明")
    _check(q["connected"] is True and q["current"] == q["key"] == ""
           and type(q["remaining"]) is int and q["remaining"] == 0, "输入未释放或已断开")
    _check(type(q["frame"]) is int and q["frame"] >= 0 and isinstance(q["id"],str) and q["id"]
           and q["id"] == s["receipt_id"] == s["view"]["id"], "截图、回执与 status 不属于同一批")
    _check(room["scene"] == near["scene"] == water["scene"] == scene
           and room["state"].strip() == near["status"].strip() == raw and near["here"] == q["xy"],
           "房间、角色或观测批次不一致")
    _check(not _DANGER.search(raw) and not set(q["flags"]).intersection("!SHABJDRVWP2")
           and re.search(r" hp[1-9]\d*/[1-9]\d* ", raw)
           and (" "+q["xy"]+" hp") in raw and math.hypot(*_pair(q["velocity"])) < .25,
           "角色受伤、移动或不稳定")
    crest = bag["CurrentCrestID"]
    _check(isinstance(crest,str) and crest and (" "+crest+" ") in raw, "无法核对当前纹章")
    states = [line.rsplit("|",1)[1].strip() for line in s["fsms"].splitlines()
              if "/Inventory|Inventory Control|" in line]
    _check(len(states)==1 and states[0], "未找到唯一的 Inventory Control 状态")
    page = s["view"]["page"]
    _check(page in ("standing","seated","tools","bait"), "画面不明，不能按菜单键")
    _check((states[0] == _CLOSED) == (page in ("standing","seated")), "背包状态与画面不符")
    if page in ("tools","bait"):
        _check(s["view"].get("stable") is True and
               not re.search(r"opening|closing|transition|loading|fade", states[0],re.I),
               "工具页还未稳定或缺少画面确认")
    else:
        _check(raw.endswith(_CONTINUE) or re.search(r" (?:ok|lock) (?:g|air)[<>]$",raw),
               "当前还存在未辨明的菜单焦点")
    progress = {k.casefold():v for k,v in s["progress"].items()}
    if page == "standing":
        _check(" ok g" in raw and "G" in q["flags"] and progress.get("atbench") is not True,
               "尚未确认起身且恢复控制")
    else:
        _check(" lock " in raw and progress.get("atbench") is not False, "未确认坐在长椅上")
        _check(progress.get("atbench") is True or (
            progress.get("respawnscene")==scene and str(progress.get("respawnmarkername","")).startswith("RestBench")),
            "缺少长椅观测，需核对坐姿和同房间长椅")
    tools = {}
    for row in bag["tools"]:
        k,owned,equipped = row["name"],row["owned"],row["equipped"]
        _check(isinstance(k,str) and k and k not in tools and type(owned) is bool and type(equipped) is bool
               and (not equipped or owned), "工具明细重复或字段不完整")
        tools[k] = [owned,equipped]
    _check(ROD in tools and tools[ROD][0], "未确认拥有投线器")
    attached = tools.pop(ROD)[1]
    slot = water["slot"]
    _check(slot in (*SLOTS,None,"none") and (slot not in SLOTS or attached), "投线器槽位与背包冲突")
    lure = progress.get("linecastertoolstate")
    _check(type(lure) is int and lure in range(3), "缺少有效的 LinecasterToolState")
    for n in (lure,target):
        if n:
            _check(progress.get(_UNLOCK[n]) is True, "未确认取得"+BAITS[n])
    return dict(scene=scene,frame=q["frame"],id=q["id"],xy=list(_pair(q["xy"])),crest=crest,
                tools=tools,attached=attached,slot=slot,lure=lure,inventory=states[0],page=page)


def _check_layout(view, now, run):
    """Use caller-labelled red slots. Null means a visibly empty unlocked slot."""
    slots = view.get("red")
    _check(view.get("complete_red") is True and isinstance(slots,dict) and slots,
           "需要确认全部已解锁红槽的占用情况")
    occupied = set()
    for key,name in slots.items():
        _check(isinstance(key,str) and key, "缺少可复核的槽位标识")
        if name is None:
            continue
        _check(isinstance(name,str) and name not in occupied and
               (name == ROD or now["tools"].get(name)==[True,True]), "红槽物品与背包不符")
        occupied.add(name)
    _check((ROD in occupied)==now["attached"], "投线器图标与装备状态不一致")
    old = run.setdefault("red",dict(slots))
    expected = dict(old)
    if run.get("equip_at") and now["attached"]:
        expected[run["equip_at"]] = ROD
    _check(slots == expected, "红槽占用或位置发生预期外变化")
    return slots


def _next(now, view, run, target):
    page,attached,lure = now["page"],now["attached"],now["lure"]
    prev = run.get("previous")
    if prev:
        _check(now["scene"] == prev["scene"] and now["id"]!=prev["id"] and now["frame"]>prev["frame"],
               "发生换房或重复使用旧批次")
        _check(math.dist(now["xy"],prev["xy"]) <= 2.0, "角色离开了长椅附近")
        _check(prev["crest"] == now["crest"] and prev["tools"] == now["tools"],
               "纹章或其他工具发生变化，停止操作并保留现场")
        pending = run.pop("pending",None)
        expected_attached = True if pending=="equip" else prev["attached"]
        expected_lure = target if pending=="bait" else prev["lure"]
        _check(attached==expected_attached and lure==expected_lure,
               "投线器或鱼饵变更未按预期生效，不重复确认")
        if pending:
            _check(page in ("tools","bait"), "变更后需在工具页复核红槽")
    else:
        _check(page in ("standing","seated"), "先记录操作前的纹章和全部装备")
    if now["slot"] in SLOTS:
        _check(run.setdefault("binding",now["slot"]) == now["slot"], "原投线器绑定位置改变")
    if page in ("tools","bait"):
        _check(run.get("opened") and prev["page"] in ("seated","tools","bait"),
               "未经过本轮长椅确认或出现意外菜单")
        slots = _check_layout(view,now,run)
        if not attached:
            _check(page=="tools", "投线器尚未装备，不确认鱼饵")
            _check(None in slots.values(), "没有已确认的空红槽，不替换其他工具")
            key = view.get("slot")
            if key not in slots or slots[key] is not None or view.get("tool")!=ROD or view.get("intent")!="equip":
                return "INSPECT_SLOT","核对空红槽、投线器名称和装备提示，不确认其他工具"
            run["equip_at"],run["pending"] = key,"equip"
            return "CHECK_EQUIP","仅该空槽符合条件，确认一次后必须复核全部红槽"
        if lure!=target:
            if (page!="bait" or view.get("tool")!=ROD or view.get("intent")!="bait"
                    or slots.get(view.get("slot"))!=ROD
                    or type(view.get("focus_lure")) is not int or view["focus_lure"]!=target):
                return "INSPECT_BAIT","只核对已装备投线器的"+BAITS[target]+"选项"
            run["pending"] = "bait"
            return "CHECK_BAIT","仅当前鱼饵符合条件，确认一次后复核实际装备和红槽"
        return "LEAVE_TOOLS","工具与鱼饵已核对，按画面提示退出工具页并起身"
    if page=="seated":
        if attached and lure==target:
            return "STAND","当前无需改装，起身后复核实际工具绑定"
        _check(not run.get("opened"), "已建议打开工具页，未确认切页，不重复操作")
        run["opened"] = True
        return "OPEN_TOOLS","可单独核对工具页入口，下一批必须包含菜单画面"
    if not attached or lure!=target:
        return "NEED_BENCH","在同一处长椅坐稳后重新观察"
    if now["slot"] is None and not run.get("waited"):
        run["waited"] = True
        return "REFRESH","绑定可能仍在更新，只重新观察一次"
    _check(now["slot"] in SLOTS, "起身后仍未确认实际绑定")
    return "READY","投线器已绑定，当前为"+BAITS[lure]


def review(s, memory):
    """Return a non-executable recommendation. No key is sent or returned."""
    try:
        target = memory.get("lure",0)
        _check(type(target) is int and target in range(3), "目标鱼饵编号必须为 0、1 或 2")
        run = memory.setdefault("tackle",{"target":target})
        if "stop" in run:
            return dict(stage="STOP",reason=run["stop"])
        _check(run["target"]==target, "同一轮不能更换目标")
        now = _sample(s,target)
        stage,reason = _next(now,s["view"],run,target)
        run["previous"] = now
        return dict(stage=stage,reason=reason,crest=now["crest"],attached=now["attached"],
                    slot=now["slot"],lure=now["lure"],inventory=now["inventory"])
    except _Stop as exc:
        reason = str(exc)
    except (KeyError,AttributeError,ValueError,TypeError,IndexError,OverflowError):
        reason = "本批观测或画面标注不完整，不能判断菜单"
    if isinstance(memory,dict) and isinstance(memory.get("tackle"),dict):
        memory["tackle"]["stop"] = reason
    return dict(stage="STOP",reason=reason)


if __name__ == "__main__":
    packet = json.load(sys.stdin)
    memory = {"lure":packet.get("lure",0)}
    for sample in packet["samples"]:
        result = review(sample,memory)
        print(json.dumps(result,ensure_ascii=False))
        if result["stage"] in ("STOP","READY"):
            break
