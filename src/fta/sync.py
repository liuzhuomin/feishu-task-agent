# -*- coding: utf-8 -*-
"""Base 同步表：把分类口径的全量明细写入多维表，供卡片查看按钮跳转。

日报和周报的「分类」选项故意分开维护：日报去掉了「提前完成」（当天完成统一算完成，
再拆一个提前完成会让统计行比列表多一项）；周报保留它，因为周维度复盘时提前完成是
正向指标。两套 label 分别对应两张表各自的单选选项，写错选项会整体写表失败。
"""
import datetime

import config
import lark_client as L

DAILY_LABELS = {
    "done": "✅ 完成", "overdue": "🔴 逾期", "due": "⏰ 今天到期",
    "start": "▶️ 今天开始", "undone": "⏳ 未完成",
}
WEEKLY_LABELS = {
    "done": "✅ 按期完成", "early": "🎉 提前完成", "undone": "⏳ 未完成",
    "overdue": "🔴 逾期", "next": "⏰ 下周到期",
}
CAT_LABEL = WEEKLY_LABELS      # 兼容旧引用


def _table(kind):
    s = config.load_settings() or {}
    return (s.get("feishu", {}).get("base", {}).get("tables") or {}).get(kind, "")


def daily_category(t, today):
    """日报四类（互斥，优先级 完成 > 逾期 > 今天到期 > 今天开始），未命中返回 undone。

    与 classify.daily_groups 严格同口径：卡片上的数字与同步表行数必须能对上。
    """
    if t["done"]:
        return "done" if t["completed_at"] == today else "undone"
    import tasks as T
    od = T.overdue_days(t, today)
    if od:
        return "overdue"
    if t["due"] == today:
        return "due"
    if t["start"] == today:
        return "start"
    return "undone"


def weekly_category(t, today):
    """周报分类：本周完成 / 本周到期未完成 / 逾期遗留 / 下周到期，未命中返回 None。

    区间用 [本周一, 下周一) 和 [下周一, 下下周一)，刻意含周末 —— 只取到周五会让
    周五之后到期的任务三个分支都不命中，静默消失。
    """
    import classify as C
    import tasks as T
    mon, _fri, nmon, nfri = T.week_bounds(today)
    week_end = nmon - datetime.timedelta(days=1)
    next_end = nfri + datetime.timedelta(days=2)
    d = t["due"]
    if t["done"]:
        if t["completed_at"] and mon <= t["completed_at"] <= week_end:
            return "early" if C.is_early(t) else "done"
        return None
    if d and mon <= d <= week_end:
        return "undone"
    if d and d < mon:
        return "overdue"
    if d and nmon <= d <= next_end:
        return "next"
    return None


def _rows(tasks, kind, today):
    """按场景口径给每个叶子任务打分类。"""
    out = []
    for t in tasks:
        if kind == "daily":
            out.append((t, daily_category(t, today)))
        else:
            cat = weekly_category(t, today)
            if cat:
                out.append((t, cat))
    return out


def write_table(kind, tasks, today=None, dry=False):
    """清空并全量写入目标表；返回写入行数。未配置表则跳过。"""
    today = today or datetime.date.today()
    table = _table(kind)
    rows = _rows(tasks, kind, today)
    if dry or not table:
        return {"table": table, "rows": len(rows), "written": 0, "skipped": not bool(table)}
    # 逐条写入（示意：按 lark-cli base +record-batch-create；字段映射来自配置）
    s = config.load_settings() or {}
    token = (s.get("feishu", {}).get("base", {}) or {}).get("token", "")
    stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    labels = DAILY_LABELS if kind == "daily" else WEEKLY_LABELS
    payload = []
    for t, cat in rows:
        payload.append({
            "任务名": t["summary"],
            "分类": labels.get(cat, cat),
            "截止日": str(t["due"] or ""),
            "完成日": str(t["completed_at"] or ""),
            "所属模块": t["module"],
            "任务链接": t["url"],
            "同步时间": stamp,
        })
    # 分批写，留待各项目按实际字段名映射；此处仅给出可运行的写入框架
    for i in range(0, len(payload), 100):
        batch = payload[i:i + 100]
        data, raw = L.cli(["base", "+record-batch-create", "--base-token", token,
                           "--table-id", table], data={"records": [{"fields": r} for r in batch]})
        if not L.ok(data):
            raise RuntimeError("写入同步表失败：" + L.trim(raw, 300))
    return {"table": table, "rows": len(rows), "written": len(payload), "skipped": False}
