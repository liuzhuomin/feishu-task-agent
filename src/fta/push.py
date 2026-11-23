# -*- coding: utf-8 -*-
"""推送卡片构建：日报 / 周报 / 开工单。每个函数返回 (card, 摘要文本, 字节数)。"""
import datetime

import cards as C
import classify as K
import config
import notify as N
import sync
import tasks as T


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


def daily(today=None):
    today = today or datetime.date.today()
    ts = T.load_leaves()
    g = K.daily_groups(ts, today)
    ct = K.daily_counts(ts, today)
    stat = ("**%s %d**（其中 %s %d）　%s %d　%s %d　%s %d"
            % (K.label("done"), ct["done"], K.label("early"), ct["early"],
               K.label("overdue"), ct["overdue"], K.label("due"), ct["due"],
               K.label("start"), ct["start"]))
    titles = {k: K.label(k) for k in ("done", "early", "overdue", "due")}
    trimmed, hidden = K.trim_groups(g, ["done", "early", "overdue", "due"])
    md = [stat, ""] + C.render_groups(trimmed, hidden, titles)
    md.append(C.note("完成=今日按期完成｜提前=完成日早于截止日｜列表限量，完整清单点按钮查看"))
    ck = C.card("每日任务日报", str(today), "blue", md, _buttons("daily"))
    return ck, stat, C.assert_size(ck)


def weekly(today=None):
    today = today or datetime.date.today()
    ts = T.load_leaves()
    g = K.weekly_v2_groups(ts, today)
    p = g["progress"]
    mon, fri, nmon, nfri = p["bounds"]
    overview = ("%s 总体进度 %d%%（%d/%d）｜本周完成 %d（提前 %d）｜未完成 %d｜逾期遗留 %d｜下周到期 %d"
                % (K.icon("done"), p["pct"], p["done"], p["total"], p["week_done"],
                   p["week_early"], p["week_undone"], p["overdue"], p["next"]))
    md = ["**总体项目进度**", K.progress_bar(p["pct"]), "",
          "**本周任务统计**", overview,
          "%s %s~%s" % (K.icon("next"), mon, fri), ""]
    titles = {"overdue": K.label("overdue"), "done": K.label("done"), "next": K.label("next")}
    trimmed, hidden = K.trim_groups(
        {"overdue": g["overdue"], "done": g["done"], "next": g["next"]},
        ["overdue", "done", "next"])
    md += C.render_groups(trimmed, hidden, titles)
    md.append(C.note("本周完成按完成日归周；历史完成不混入｜完整清单点按钮查看"))
    ck = C.card("每周迭代周报", "本周 %s ~ %s" % (mon, fri), "blue", md, _buttons("weekly"))
    return ck, overview, C.assert_size(ck)


def morning(today=None):
    today = today or datetime.date.today()
    ts = T.load_leaves()
    g = K.brief_groups(ts, today)
    total = sum(len(v) for v in g.values())
    stat = ("**今日要处理 %d 项**　%s %d｜%s %d｜%s %d｜%s %d"
            % (total, K.label("overdue"), len(g["overdue"]), K.label("due"), len(g["due"]),
               K.label("start"), len(g["start"]), K.label("early"), len(g["early"])))
    titles = {k: K.label(k) for k in ("overdue", "due", "start", "early")}
    trimmed, hidden = K.trim_groups(g, ["overdue", "due", "start", "early"])
    md = [stat, ""] + C.render_groups(trimmed, hidden, titles)
    ck = C.card("早间开工单", str(today), "orange", md)
    return ck, stat, C.assert_size(ck)


BUILDERS = {"daily": daily, "weekly": weekly, "morning": morning}
SCENE_SYNC = {"daily": "daily", "weekly": "weekly"}
