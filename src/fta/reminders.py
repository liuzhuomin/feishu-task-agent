# -*- coding: utf-8 -*-
"""版本提醒：批量挂截止前原生提醒；扫描逾期 D+N 与截止次日任务。"""
import datetime

import config
import lark_client as L
import tasks as T


def version_leaves(version, prefixes=None):
    """按版本筛选叶子任务：summary 或 module 命中版本标记。"""
    leaves = T.load_leaves(prefixes)
    if not version:
        return leaves
    return [t for t in leaves if version in t["summary"] or version in t["module"]]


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
    """扫描：截止后恰好 N 天且未完成（次日温和提醒 / 逾期升级）。"""
    today = today or datetime.date.today()
    leaves = version_leaves(version)
    buckets = {n: [] for n in days}
    for t in leaves:
        if t["done"] or not t["due"]:
            continue
        delta = (today - t["due"]).days
        if delta in buckets:
            buckets[delta].append(t)
    return buckets
