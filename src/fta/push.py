# -*- coding: utf-8 -*-
"""推送卡片构建：日报 / 周报 / 开工单。每个函数返回 (card, 摘要文本, 字节数)。

编排原则：统计行的顺序和正文分块顺序必须一致，且一一对应。
读者扫一眼统计行，往下就能按同样顺序找到明细，不用来回对照。
"""
import datetime

import cards as C
import classify as K
import config
import sync
import tasks as T
import workcal


def _scope(tasks, uid=None):
    """按负责人裁剪任务集：开工单/日报按人分发时，每人只能看到自己的任务。"""
    if not uid:
        return tasks
    return [t for t in tasks if uid in t["members"]]


def _buttons(sync_kind):
    s = config.load_settings() or {}
    base = s.get("feishu", {}).get("base", {}) or {}
    token, domain = base.get("token", ""), base.get("domain", "")
    table = (base.get("tables") or {}).get("sync_" + sync_kind, "")
    view = (base.get("views") or {}).get(sync_kind, "")
    if not (token and table):
        return None
    url = "%s/base/%s?table=%s&view=%s" % (domain, token, table, view)
    return [("查看完整清单", url, True)]


def daily(today=None, uid=None):
    """日报：完成 / 逾期 / 今天到期 / 今天开始（四类互斥，无提前完成）。"""
    today = today or datetime.date.today()
    ts = _scope(T.load_leaves(), uid)
    g = K.daily_groups(ts, today)
    ct = K.daily_counts(ts, today)
    stat = ("**%s %d**　%s %d　%s %d　%s %d"
            % (K.label("done"), ct["done"], K.label("overdue"), ct["overdue"],
               K.label("due"), ct["due"], K.label("start"), ct["start"]))
    order = ["done", "overdue", "due", "start"]
    titles = {k: K.label(k) for k in order}
    trimmed, hidden = K.trim_groups(g, order)
    md = [stat, ""] + C.render_groups(trimmed, hidden, titles)
    md.append(C.note("逾期按工作日计（跳过周末与法定节假日）｜列表限量，完整清单点按钮查看"))
    ck = C.card("每日任务日报", str(today), "blue", md, _buttons("daily"))
    return ck, stat, C.assert_size(ck)


def weekly(today=None, uid=None):
    """周报：总体进度 + 本周统计 + 逾期遗留 + 本周完成 + 本周未完成 + 下周到期。

    统计行的顺序和分块顺序完全一致：逾期 → 完成 → 未完成 → 下周到期。
    「本周未完成」单独成块，保证统计行里的数字在正文里找得到。
    """
    today = today or datetime.date.today()
    ts = _scope(T.load_leaves(), uid)
    g = K.weekly_v2_groups(ts, today)
    p = g["progress"]
    mon, week_end, nmon, next_end = p["bounds"]
    done_total = p["week_done"]
    early_note = "（🎉 提前 %d）" % p["week_early"] if p["week_early"] else ""
    stat = ("%s %d　%s %d%s　%s %d　%s %d"
            % (K.label("overdue"), p["overdue"],
               K.label("done"), done_total, early_note,
               K.label("undone"), p["week_undone"],
               K.label("next"), p["next"]))
    overview = ("%s 总体进度 %d%%（%d/%d）"
                % (K.icon("done"), p["pct"], p["done"], p["total"]))
    md = ["**总体项目进度**", K.progress_bar(p["pct"]), "",
          "**本周任务统计**（%s ~ %s）" % (mon, week_end),
          stat,
          C.note("完成按完成日归周，未完成与逾期按截止日；历史完成不计入本周"),
          ""]
    order = ["overdue", "done", "undone", "next"]
    titles = {
        "overdue": "%s 逾期遗留 · 跨周挂账" % K.icon("overdue"),
        "done": "✅ 本周完成",
        "undone": "⏳ 本周未完成",
        "next": "%s 下周到期" % K.icon("next"),
    }
    trimmed, hidden = K.trim_groups(
        {"overdue": g["overdue"], "done": g["done"],
         "undone": g["undone"], "next": g["next"]}, order)
    md += C.render_groups(trimmed, hidden, titles)
    md.append(C.note("列表限量展示，完整清单点按钮查看"))
    ck = C.card("每周迭代周报", "本周 %s ~ %s" % (mon, week_end), "blue", md, _buttons("weekly"))
    return ck, "%s｜%s" % (overview, stat), C.assert_size(ck)


def morning(today=None, uid=None):
    """开工单：逾期 / 今天到期 / 今天开始（三类，无提前完成）。"""
    today = today or datetime.date.today()
    ts = _scope(T.load_leaves(), uid)
    g = K.brief_groups(ts, today)
    total = sum(len(v) for v in g.values())
    stat = ("**今日要处理 %d 项**　%s %d｜%s %d｜%s %d"
            % (total, K.label("overdue"), len(g["overdue"]), K.label("due"), len(g["due"]),
               K.label("start"), len(g["start"])))
    order = ["overdue", "due", "start"]
    titles = {k: K.label(k) for k in order}
    trimmed, hidden = K.trim_groups(g, order)
    md = [stat, ""] + C.render_groups(trimmed, hidden, titles)
    md.append(C.note("每条任务后 @ 负责人｜逾期满 %d 个工作日标 ⚠️" % K.ESCALATE_AT))
    ck = C.card("早间开工单", str(today), "orange", md)
    return ck, stat, C.assert_size(ck)


BUILDERS = {"daily": daily, "weekly": weekly, "morning": morning}
SCENE_SYNC = {"daily": "daily", "weekly": "weekly"}


# ---------------------------------------------------------------- 逾期私信
def remind_d1(t, today, k):
    """D+1 温和提醒（单条任务私信给负责人）。"""
    md = [
        "%s 【[%s](%s)】截止日 %s 已过，逾期 %d 个工作日仍未完成。"
        "请更新进度或重新排期，避免阻塞下游。"
        % (K.icon("overdue"), t["summary"], t["url"], t["due"], k),
        "",
        C.note("数据源：飞书任务 API 实时数据｜工作日 09:00 扫描"),
    ]
    ck = C.card("任务已过截止日（次日提醒）",
                "%s 周%s 09:00" % (today, workcal.weekday_cn(today)), "orange", md,
                [("打开这条任务", t["url"], True)])
    return ck, C.assert_size(ck)


def remind_d3(t, today, k):
    """D+3 升级提醒（红色，逐条私信给负责人）。"""
    md = [
        "%s 【[%s](%s)】已逾期 **%d 个工作日**，仍未完成。"
        % (K.icon("overdue"), t["summary"], t["url"], k),
        "",
        "截止日 %s ｜ 请今日同步阻塞点，或与项目负责人确认是否调整排期。" % t["due"],
        "",
        C.note("数据源：飞书任务 API 实时数据｜工作日 09:00 扫描"),
    ]
    ck = C.card("逾期升级提醒（D+3）",
                "%s 周%s 09:00" % (today, workcal.weekday_cn(today)), "red", md,
                [("打开这条任务", t["url"], True)])
    return ck, C.assert_size(ck)
