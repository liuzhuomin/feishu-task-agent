# -*- coding: utf-8 -*-
"""版本提醒：批量挂截止前原生提醒；扫描逾期 D+N（工作日口径 + 状态去重）。

判定不用「自然日 == N 天」：定时任务只在工作日跑，截止日是周六的任务，
D+1 应该周日发（不跑），周一再算已经是 D+2，永远命中不了。长假更严重 ——
春节 9 天假后 k 可能直接跳到 8~10，写死的 k in (4,5) 补发逻辑全部落空。

改成「阈值 + 已发状态」：
    k = workcal.overdue_workdays(due, today)
    D+1：k >= 1 且本排期没发过 D+1
    D+3：k >= 3 且本排期没发过 D+3
    k >= 3 只发 D+3，并顺带标记 D+1，避免节后两条一起轰炸

状态文件：work/reminders.json
    {"<guid>": {"due": "2026-11-20", "d1": "2026-11-23", "d3": "2026-11-25"}}
  - 截止日变更（重新排期）→ 自动重置，重新走 D+1/D+3
  - 任务已完成 → 自动清理
"""
import datetime
import json
import os

import config
import lark_client as L
import workcal

STATE_NAME = "reminders.json"


def _state_path():
    return config.workdir(STATE_NAME)


def load_state():
    p = _state_path()
    if not os.path.exists(p):
        return {}
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f) or {}
    except (ValueError, OSError):
        return {}


def save_state(st):
    p = _state_path()
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False, indent=1, sort_keys=True)
    os.replace(tmp, p)


def _rec(st, t):
    """取出该任务当前排期的记录；截止日变了就重置。"""
    g = t.get("guid")
    rec = st.get(g) or {}
    if rec.get("due") != str(t.get("due")):
        rec = {"due": str(t.get("due"))}
    return g, rec


def version_leaves(version, prefixes=None):
    """按版本筛选叶子任务：summary 或 module 命中版本标记。"""
    import tasks as T
    leaves = T.load_leaves(prefixes)
    if not version:
        return leaves
    return [t for t in leaves if version in t["summary"] or version in t["module"]]


def pick(tasks, today=None):
    """返回 (d1, d3)，元素为 (task, k)。只读状态，不改文件。"""
    today = today or datetime.date.today()
    st = load_state()
    d1, d3 = [], []
    for t in tasks:
        if t.get("done") or not t.get("due"):
            continue
        k = workcal.overdue_workdays(t["due"], today)
        if k < 1:
            continue
        _, rec = _rec(st, t)
        if k >= 3:
            if not rec.get("d3"):
                d3.append((t, k))
        elif not rec.get("d1"):
            d1.append((t, k))
    return d1, d3


def mark(results, stage, today=None):
    """发送成功后落状态。results 为 [(task, k)]，stage ∈ {d1, d3}。"""
    today = today or datetime.date.today()
    st = load_state()
    for t, _k in results:
        g, rec = _rec(st, t)
        rec[stage] = today.isoformat()
        if stage == "d3":
            rec.setdefault("d1", today.isoformat())
        st[g] = rec
    save_state(st)


def prune(tasks):
    """清掉已完成 / 已不存在的任务状态。"""
    st = load_state()
    alive = {t.get("guid") for t in tasks if not t.get("done")}
    drop = [g for g in st if g not in alive]
    if drop:
        for g in drop:
            st.pop(g, None)
        save_state(st)
    return len(drop)


# ---------------------------------------------------------------- 兼容旧入口
def setup_due_reminders(version=None, minutes=60, dry=False, remove=False):
    leaves = version_leaves(version)
    targets = [t for t in leaves if not t["done"] and t["due"]]
    acted = 0
    for t in targets:
        if dry:
            continue
        if remove:
            L.clear_reminders(t["guid"])
        else:
            L.set_reminder(t["guid"], minutes)
        acted += 1
        L.sleep(0.05)
    return {"total": len(targets), "acted": acted, "minutes": minutes}


def scan(version=None, days=(1, 3), today=None):
    """按工作日阈值扫描（不再是「恰好 N 天」）。返回 {k: [task]}，k 为阈值档位。"""
    today = today or datetime.date.today()
    leaves = version_leaves(version)
    buckets = {n: [] for n in days}
    for t in leaves:
        if t["done"] or not t["due"]:
            continue
        k = workcal.overdue_workdays(t["due"], today)
        for n in sorted(days, reverse=True):
            if k >= n:
                buckets[n].append(t)
                break
    return buckets
