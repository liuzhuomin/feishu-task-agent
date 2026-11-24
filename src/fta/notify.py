# -*- coding: utf-8 -*-
"""发送层：读取收件人配置，支持固定收件人 / 按负责人，发送卡片。

收件人取法分两个函数，别混用：
  scene_targets(scene)   宽松，assignee 模式返回空，由调用方处理
  require_targets(scene) 严格，配置缺失 / mode 不对 / targets 为空 一律报错

为什么要严格版：原来是 `scene_targets(...) or [默认收件人]` 的写法，配置读坏时
会静默换成一批完全不同的收件人 —— 日志显示发送成功，实际上该收到的人一个没收到。
配置读不出来本身就是错误，应该立刻失败让人发现。
"""
import datetime

import config
import lark_client as L
import workcal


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


def require_targets(scene, to_me=False):
    """严格取固定收件人。任何配置异常都抛 SystemExit，拒绝发送。"""
    s = config.load_settings() or {}
    if to_me:
        return [(s.get("feishu", {}).get("self_open_id", ""), "自测(预览)", "user")]
    cfg = (config.load_recipients().get(scene) or {})
    if not cfg:
        raise SystemExit("收件人配置缺失：recipients.json 里没有 %r 这一项，拒绝发送" % scene)
    mode = cfg.get("mode")
    if mode != "fixed":
        raise SystemExit("收件人配置异常：%r 的 mode=%r，本场景要求 fixed，拒绝发送"
                         % (scene, mode))
    targets = [(t.get("id"), t.get("name", ""), t.get("type", "user"))
               for t in cfg.get("targets") or [] if t.get("id")]
    if not targets:
        raise SystemExit("收件人配置异常：%r 的 targets 为空，拒绝发送" % scene)
    return targets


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
    """法定工作日判定：周末 + 法定节假日 + 调休补班日（走 calendar_cn.json）。

    settings.schedule.skip_holidays 置 false 可退回「只看周一到周五」的粗口径。
    """
    s = config.load_settings() or {}
    if not (s.get("schedule", {}) or {}).get("skip_holidays", True):
        return True
    return workcal.is_workday(day or datetime.date.today())


def is_last_run_workday_of_week(day=None):
    """今天是否本周最后一个会跑的工作日（周报触发判定）。

    周报 rrule 覆盖周三到周五，真正发不发由这里决定：周五放假就提前到周四，
    国庆那种周五、周四都放的周会提前到周三，避免整周周报丢失。
    """
    return workcal.is_last_run_workday_of_week(day or datetime.date.today())
