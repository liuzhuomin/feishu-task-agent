# -*- coding: utf-8 -*-
"""任务树读取与标准化：直接调任务 API，取版本模块下的叶子任务。"""
import datetime

import config
import lark_client as L
import workcal

_CACHE = {"at": None, "data": None}
CACHE_TTL = 60


def _members(t):
    out, seen = [], set()
    for m in t.get("members") or []:
        uid = m.get("id")
        if m.get("role") != "assignee" or not uid or uid in seen:
            continue
        seen.add(uid)
        out.append(uid)
    return out


def _norm(t, module):
    comp = L.to_date(t.get("completed_at"))
    status = t.get("status") or ""
    return {
        "guid": t.get("guid"),
        "summary": (t.get("summary") or "").strip(),
        "status": status,
        "done": status == "done" or bool(comp),
        "completed_at": comp,
        "due": L.to_date((t.get("due") or {}).get("timestamp") if isinstance(t.get("due"), dict) else None),
        "start": L.to_date((t.get("start") or {}).get("timestamp") if isinstance(t.get("start"), dict) else None),
        "members": _members(t),
        "module": module,
        "url": t.get("url") or ("https://applink.feishu.cn/client/todo/detail?guid=" + (t.get("guid") or "")),
    }


def load_leaves(version_prefixes=None, force=False):
    """拉指定版本（顶层 summary 命中任一前缀）下全部叶子任务。"""
    s = config.load_settings() or {}
    prefixes = version_prefixes or s.get("feishu", {}).get("tasklist", {}).get("module_prefixes") or []
    import time
    now = time.time()
    key = tuple(prefixes)
    if (not force and _CACHE["data"] is not None and _CACHE.get("key") == key
            and now - (_CACHE["at"] or 0) < CACHE_TTL):
        return _CACHE["data"]
    tl_guid, _ = L.find_tasklist()
    leaves = []
    for top in L.list_tasks(tl_guid):
        summary = top.get("summary") or ""
        if not any(summary.startswith(p) for p in prefixes):
            continue
        module = summary
        for sub in (L.subtasks(top.get("guid")) or []):
            kids = L.subtasks(sub.get("guid")) or []
            for leaf in (kids if kids else [sub]):
                leaves.append(_norm(leaf, module))
    _CACHE.update(at=now, data=leaves, key=key)
    return leaves


def overdue_days(t, today=None):
    """逾期「工作日」数。完成或未逾期返回 None。

    按工作日而非自然日：周五到期、周一查看 = 1，不是 3。
    """
    today = today or datetime.date.today()
    if t["done"] or not t["due"]:
        return None
    d = workcal.overdue_workdays(t["due"], today)
    return d if d > 0 else None


def week_bounds(today=None):
    today = today or datetime.date.today()
    mon = today - datetime.timedelta(days=today.weekday())
    fri = mon + datetime.timedelta(days=4)
    nmon, nfri = mon + datetime.timedelta(days=7), fri + datetime.timedelta(days=7)
    return mon, fri, nmon, nfri
