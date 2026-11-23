# -*- coding: utf-8 -*-
"""发送层：读取收件人配置，支持固定收件人 / 按负责人，发送卡片。"""
import datetime

import config
import lark_client as L


def scene_targets(scene, to_me=False):
    """返回 [(id, name, type)]。to_me 时强制发自测人。assignee 模式返回空。"""
    s = config.load_settings() or {}
    if to_me:
        return [(s.get("feishu", {}).get("self_open_id", ""), "自测(预览)", "user")]
    cfg = (config.load_recipients().get(scene) or {})
    if cfg.get("mode") != "fixed":
        return []
    return [(t.get("id"), t.get("name", ""), t.get("type", "user"))
            for t in cfg.get("targets") or [] if t.get("id")]


def is_assignee(scene):
    return ((config.load_recipients().get(scene) or {}).get("mode") == "assignee")


def assignee_map(tasks):
    """按负责人 open_id 聚合任务。"""
    out = {}
    for t in tasks:
        for uid in t["members"]:
            out.setdefault(uid, []).append(t)
    return out


def send(card, receiver, receive_type="user"):
    return L.send_message(card, receiver, receive_type)


def report(scene, targets, card_obj):
    """遍历收件人发送并打印结果。"""
    ok_n = 0
    for uid, name, typ in targets:
        d, raw = send(card_obj, uid, typ)
        good = L.ok(d)
        ok_n += int(good)
        tag = typ[0].upper()
        print("→ %s(%s%s): %s" % (name, tag, uid[:12], "OK" if good else "FAIL " + L.trim(raw, 120)))
    return ok_n


def is_workday(day=None):
    s = config.load_settings() or {}
    wd = s.get("schedule", {}).get("workdays", [1, 2, 3, 4, 5])
    return (day or datetime.date.today()).isoweekday() in wd
