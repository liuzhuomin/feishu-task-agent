# -*- coding: utf-8 -*-
"""临时需求插入与改排期：不重建整期计划，只做局部增量变更。

三类操作：
- add    ：临时插入一条需求（模块下加叶子，自动继承模块字段/负责人/关注人）。
- move   ：改某任务的起止日期（按天，全天任务 UTC 零点时间戳）。
- cancel ：取消/完成某任务（置灰并 commenting 说明原因）。

所有操作都记录到 work/changes.jsonl 作为审计日志；--dry 预演不落库。
"""
import datetime
import json
import os

import config
import lark_client as L

LOG = "changes.jsonl"


def _ts(iso):
    y, m, d = map(int, iso.split("-"))
    return str(int(datetime.datetime(y, m, d, tzinfo=datetime.timezone.utc).timestamp() * 1000))


def _append_log(entry):
    path = config.workdir(LOG)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def _users():
    s = config.load_settings() or {}
    return dict((s.get("project", {}).get("users") or {}))


def _members(names, followers):
    users = _users()
    out, seen = [], set()
    for n in names or []:
        uid = users.get(n)
        if uid and uid not in seen:
            seen.add(uid)
            out.append({"id": uid, "role": "assignee", "type": "user"})
    for n in followers or []:
        uid = users.get(n)
        if uid and uid not in seen:
            seen.add(uid)
            out.append({"id": uid, "role": "follower", "type": "user"})
    return out


def _find(summary):
    t = L.find_task(summary)
    if not t:
        raise RuntimeError("找不到任务：%s" % summary)
    return t


def add_task(module_summary, title, owner, start, due, summary=None,
             desc="", pri=None, followers=None, dry=False):
    """在某个版本模块（或其分组）下临时插入一条叶子任务。"""
    module = _find(module_summary)
    parent = module.get("guid")
    # 若命中其实是分组，直接用它当父；若命中模块，尝试找「产品｜需求与验收」分组承载临时需求
    children = L.subtasks(parent)
    bucket = next((c for c in children if "临时" in (c.get("summary") or "")
                   or "需求" in (c.get("summary") or "")), None)
    if children and not bucket:
        bucket = children[0]
    if bucket:
        parent = bucket.get("guid")
    s = config.load_settings() or {}
    proj = s.get("project", {})
    payload = {
        "summary": summary or title,
        "description": desc or ("临时需求：%s\n起止 %s → %s（按天）" % (title, start, due)),
        "start": {"is_all_day": True, "timestamp": _ts(start)},
        "due": {"is_all_day": True, "timestamp": _ts(due)},
        "members": _members([owner], followers or ["马文丰"]),
        "mode": 1,
        "reminders": [{"relative_fire_minute": 330}],
    }
    if dry:
        print("[dry] 临时任务：%s → %s（父 %s）" % (payload["summary"], owner, parent))
        return None
    guid, raw = L.create(parent=parent, **payload)
    if not guid:
        raise RuntimeError("建临时任务失败：" + L.trim(raw, 300))
    # 继承模块字段（版本号/功能模块/归档/进度/优先级/终端/客户端）
    tl = (s.get("feishu", {}).get("tasklist") or {}).get("guid")
    if tl:
        cf = L.custom_fields(tl)
        wanted = {}
        mapping = {"版本号": proj.get("version"), "功能模块": proj.get("feature"),
                   "归档": proj.get("archive"), "进度": proj.get("progress"),
                   "优先级": pri or proj.get("priority")}
        for name, val in mapping.items():
            f = cf.get(name)
            if f and val in (f.get("options") or {}):
                wanted[name] = val
        payload_fields = L.field_payload(cf, wanted)
        if payload_fields:
            L.write_custom_fields(guid, tl, None, payload_fields)
    L.sleep()
    _append_log({"op": "add", "module": module_summary, "title": title,
                 "owner": owner, "start": start, "due": due, "guid": guid,
                 "at": datetime.datetime.now().isoformat(timespec="seconds")})
    print("新增临时任务 %s → %s（%s → %s）" % (payload["summary"], owner, start, due))
    return guid


def reschedule(summary_match, start=None, due=None, dry=False):
    """改任务起止日期。start/due 至少一个。"""
    t = _find(summary_match)
    guid = t["guid"]
    fields = {}
    if start:
        fields["start"] = {"is_all_day": True, "timestamp": _ts(start)}
    if due:
        fields["due"] = {"is_all_day": True, "timestamp": _ts(due)}
    if not fields:
        raise RuntimeError("start / due 至少给一个")
    if dry:
        print("[dry] 改期：%s → %s" % (t["summary"], fields))
        return None
    ok, raw = L.patch(guid, fields, list(fields))
    if not ok:
        raise RuntimeError("改期失败：" + L.trim(raw, 300))
    # 改期后提醒状态自动重置（reminders.py 已按 due 比对）
    _append_log({"op": "reschedule", "summary": t["summary"], "start": start,
                 "due": due, "guid": guid,
                 "at": datetime.datetime.now().isoformat(timespec="seconds")})
    print("改期 %s：%s → %s" % (t["summary"], start or "不变", due or "不变"))
    return guid


def cancel_task(summary_match, reason="", dry=False):
    """完成任务并留评论说明原因（排期取消/需求撤销）。"""
    t = _find(summary_match)
    if dry:
        print("[dry] 取消：%s（%s）" % (t["summary"], reason))
        return None
    if reason:
        L.comment(t["guid"], "⛔ 排期取消：" + reason)
    ok, raw = L.complete(t["guid"])
    if not ok:
        raise RuntimeError("完成任务失败：" + L.trim(raw, 300))
    _append_log({"op": "cancel", "summary": t["summary"], "reason": reason,
                 "guid": t["guid"],
                 "at": datetime.datetime.now().isoformat(timespec="seconds")})
    print("已取消 %s" % t["summary"])
    return t["guid"]
