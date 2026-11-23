# -*- coding: utf-8 -*-
"""统一分类口径与统计。所有推送脚本共用同一套定义，避免图标/口径不一致。"""
import datetime

import config
import tasks as T

# 六类统一图标与标签
ICONS = {
    "done": "✅", "early": "🎉", "undone": "⏳",
    "overdue": "🔴", "due": "⏰", "start": "▶️", "next": "📅",
}
LABELS = {
    "done": "按期完成", "early": "提前完成", "undone": "未完成",
    "overdue": "逾期", "due": "今天到期", "start": "今天开始", "next": "下周到期",
}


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


# ---------------------------------------------------------------- 分类
def daily_groups(tasks, today=None):
    """日报：今日完成（按期/提前）/ 逾期 / 今天到期。互斥优先级 逾期>今天到期。"""
    today = today or datetime.date.today()
    g = {"done": [], "early": [], "overdue": [], "due": []}
    for t in tasks:
        if t["done"]:
            if t["completed_at"] == today:
                g["early" if is_early(t) else "done"].append(line(t, icon("early" if is_early(t) else "done") + " "))
        else:
            od = T.overdue_days(t, today)
            if od:
                g["overdue"].append(line(t, "%s 逾期%d天 " % (icon("overdue"), od), str(t["due"])))
            elif t["due"] == today:
                g["due"].append(line(t, icon("due") + " "))
    return g


def daily_counts(tasks, today=None):
    """日报统计：按期完成 / 提前完成 / 逾期 / 今天到期 / 今天开始。"""
    today = today or datetime.date.today()
    g = daily_groups(tasks, today)
    undone = [t for t in tasks if not t["done"]]
    start = [t for t in undone if t["start"] == today and t["due"] != today
             and not (t["due"] and t["due"] < today)]
    return {
        "done": len(g["done"]), "early": len(g["early"]),
        "overdue": len(g["overdue"]), "due": len(g["due"]), "start": len(start),
    }


def brief_groups(tasks, today=None):
    """开工单：逾期 / 今天到期 / 今天开始 / 已提前完成。"""
    today = today or datetime.date.today()
    g = {"overdue": [], "due": [], "start": [], "early": []}
    for t in tasks:
        if t["done"]:
            if is_early(t) and t["completed_at"] == today:
                g["early"].append(line(t, icon("early") + " 提前完成 "))
            continue
        od = T.overdue_days(t, today)
        if od:
            g["overdue"].append(line(t, "%s 逾期%d天 " % (icon("overdue"), od), str(t["due"])))
        elif t["due"] == today:
            g["due"].append(line(t, icon("due") + " 今天到期 "))
        elif t["start"] == today:
            g["start"].append(line(t, icon("start") + " 今天开始 "))
    return g


def weekly_v2_groups(tasks, today=None):
    """周报 v2：总体进度 + 本周完成(按期/提前) + 本周到期未完成 + 逾期遗留 + 下周到期。"""
    today = today or datetime.date.today()
    mon, fri, nmon, nfri = T.week_bounds(today)
    total = len(tasks)
    done_all = sum(1 for t in tasks if t["done"])
    done_week, undone_week, overdue, nxt = [], [], [], []
    for t in tasks:
        d = t["due"]
        if t["done"]:
            if t["completed_at"] and mon <= t["completed_at"] <= fri:
                done_week.append(line(t, icon("early" if is_early(t) else "done") + " ", t["module"]))
        else:
            if d and d < mon:
                overdue.append(line(t, icon("overdue") + " ", str(d)))
            elif d and mon <= d <= fri:
                undone_week.append(line(t, icon("undone") + " ", str(d)))
            elif d and nmon <= d <= nfri:
                nxt.append(line(t, icon("next") + " ", str(d)))
    early_n = sum(1 for t in tasks if t["done"] and t["completed_at"] and mon <= t["completed_at"] <= fri and is_early(t))
    progress = {
        "total": total, "done": done_all, "undone": total - done_all,
        "pct": round(100.0 * done_all / total) if total else 0,
        "week_done": len(done_week), "week_early": early_n,
        "week_undone": len(undone_week), "overdue": len(overdue), "next": len(nxt),
        "bounds": (mon, fri, nmon, nfri),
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
