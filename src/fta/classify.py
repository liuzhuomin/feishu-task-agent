# -*- coding: utf-8 -*-
"""统一分类口径与统计。所有推送脚本共用同一套定义，避免图标/口径不一致。

三条硬规则（踩过坑才定下来的，改动前先读 docs/PITFALLS.md）：
  1. 统计行的每个数字，正文里必须有一个对应分块。数字有、列表没有 = bug。
  2. 分组必须严格互斥。一条任务只能落进一类，否则统计和列表对不上。
  3. 逾期天数一律按「工作日」，走 workcal.overdue_workdays，不用自然日差。
"""
import datetime

import config
import tasks as T
import workcal

# 六类统一图标与标签
ICONS = {
    "done": "✅", "early": "🎉", "undone": "⏳",
    "overdue": "🔴", "due": "⏰", "start": "▶️", "next": "📅",
}
LABELS = {
    "done": "完成", "early": "提前完成", "undone": "未完成",
    "overdue": "逾期", "due": "今天到期", "start": "今天开始", "next": "下周到期",
}

ESCALATE_AT = 3          # 逾期满 N 个工作日加 ⚠️


def icon(k):
    return ICONS.get(k, "")


def label(k):
    return "%s %s" % (ICONS.get(k, ""), LABELS.get(k, k))


def is_early(t):
    return bool(t["done"] and t["completed_at"] and t["due"] and t["completed_at"] < t["due"])


def line(t, prefix="", date_hint=None):
    owners = " ".join("<at id=%s></at>" % u for u in t["members"])
    tail = "（%s）" % date_hint if date_hint else ""
    return "%s[%s](%s)%s %s" % (prefix, t["summary"], t["url"], tail, owners)


def overdue_tag(days, escalate=True):
    """逾期标签文案，如「🔴 逾期4个工作日 ⚠️」。"""
    warn = " ⚠️" if escalate and days >= ESCALATE_AT else ""
    return "%s逾期%d个工作日%s " % (icon("overdue"), days, warn)


# ---------------------------------------------------------------- 日报
def daily_groups(tasks, today=None):
    """日报四类（严格互斥，优先级 逾期 > 今天到期 > 今天开始）。

    完成只看「今天完成」，不再区分按期/提前：当天完成的都算完成，
    否则统计行会多出一个正文里没有对应列表的数字。
    """
    today = today or datetime.date.today()
    g = {"done": [], "overdue": [], "due": [], "start": []}
    for t in tasks:
        if t["done"]:
            if t["completed_at"] == today:
                g["done"].append(line(t, icon("done") + " "))
            continue
        od = T.overdue_days(t, today)
        if od:
            g["overdue"].append(line(t, overdue_tag(od), date_hint=str(t["due"])))
        elif t["due"] == today:
            g["due"].append(line(t, icon("due") + " "))
        elif t["start"] == today:
            g["start"].append(line(t, icon("start") + " "))
    g["overdue"].sort(key=lambda s: -_days_of(s))
    return g


def _days_of(text):
    """从「🔴逾期4个工作日」里抠出数字，用于排序。"""
    n, buf = 0, ""
    for ch in text:
        if ch.isdigit():
            buf += ch
        elif buf:
            n, buf = int(buf), ""
            break
    return int(buf) if buf else n


def daily_counts(tasks, today=None):
    """日报统计：直接按分组长度计数，保证数字 == 列表条数。"""
    g = daily_groups(tasks, today)
    return {k: len(v) for k, v in g.items()}


# ---------------------------------------------------------------- 开工单
def brief_groups(tasks, today=None):
    """开工单三类（逾期 / 今天到期 / 今天开始）。

    没有「提前完成」：09:00 跑的时候今天几乎不可能有已完成任务，
    按负责人分发时已完成任务也会被跳过，那个块永远显示（无）。
    """
    today = today or datetime.date.today()
    g = {"overdue": [], "due": [], "start": []}
    for t in tasks:
        if t["done"]:
            continue
        od = T.overdue_days(t, today)
        if od:
            g["overdue"].append(line(t, overdue_tag(od), date_hint=str(t["due"])))
        elif t["due"] == today:
            g["due"].append(line(t, icon("due") + " "))
        elif t["start"] == today:
            g["start"].append(line(t, icon("start") + " "))
    g["overdue"].sort(key=lambda s: -_days_of(s))
    return g


# ---------------------------------------------------------------- 周报
def weekly_v2_groups(tasks, today=None):
    """周报：总体进度 + 本周完成 + 本周到期未完成 + 逾期遗留 + 下周到期。

    区间刻意含周末（[本周一, 下周一)、[下周一, 下下周一)）。只取到周五的话，
    周五之后到期的任务三个分支都不命中，会静默从周报里消失。
    """
    today = today or datetime.date.today()
    mon, _fri, nmon, nfri = T.week_bounds(today)
    week_end = nmon - datetime.timedelta(days=1)      # 本周日
    next_end = nfri + datetime.timedelta(days=2)      # 下周日
    total = len(tasks)
    done_all = sum(1 for t in tasks if t["done"])
    done_week, undone_week, overdue, nxt = [], [], [], []
    for t in tasks:
        d = t["due"]
        if t["done"]:
            if t["completed_at"] and mon <= t["completed_at"] <= week_end:
                done_week.append(line(t, icon("early" if is_early(t) else "done") + " ", t["module"]))
        else:
            if d and d < mon:
                od = workcal.overdue_workdays(d, today)
                overdue.append(line(t, overdue_tag(od), date_hint=str(d)))
            elif d and mon <= d <= week_end:
                undone_week.append(line(t, icon("undone") + " ", str(d)))
            elif d and nmon <= d <= next_end:
                nxt.append(line(t, icon("next") + " ", str(d)))
    early_n = sum(1 for t in tasks if t["done"] and t["completed_at"]
                  and mon <= t["completed_at"] <= week_end and is_early(t))
    progress = {
        "total": total, "done": done_all, "undone": total - done_all,
        "pct": round(100.0 * done_all / total) if total else 0,
        "week_done": len(done_week), "week_early": early_n,
        "week_undone": len(undone_week), "overdue": len(overdue), "next": len(nxt),
        "bounds": (mon, week_end, nmon, next_end),
    }
    return {"done": done_week, "undone": undone_week, "overdue": overdue,
            "next": nxt, "progress": progress}


def progress_bar(pct, width=20):
    filled = int(round(width * pct / 100.0))
    return "`" + "█" * filled + "░" * (width - filled) + " %d%%`" % pct


# ---------------------------------------------------------------- 体积降级
def card_bytes(card):
    import json
    return len(json.dumps(card, ensure_ascii=False).encode("utf-8"))


def trim_groups(groups, order=None):
    """按每类限量 + 总量封顶裁剪，返回 (裁剪后列表, 隐藏数映射)。"""
    s = config.load_settings() or {}
    cc = s.get("cards", {})
    per = int(cc.get("per_group_limit", 10))
    total_cap = int(cc.get("total_lines_limit", 40))
    order = order or list(groups.keys())
    trimmed, hidden = [], {}
    used = 0
    for k in order:
        rows = groups.get(k) or []
        take = min(len(rows), per, max(0, total_cap - used))
        trimmed.append((k, rows[:take]))
        hidden[k] = len(rows) - take
        used += take
    return trimmed, hidden
