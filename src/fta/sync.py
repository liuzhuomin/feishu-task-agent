# -*- coding: utf-8 -*-
"""Base 同步表：把分类口径的全量明细写入多维表，供卡片查看按钮跳转。"""
import datetime

import config
import lark_client as L

CAT_LABEL = {
    "done": "按期完成", "early": "提前完成", "undone": "未完成",
    "overdue": "逾期", "due": "今天到期", "start": "今天开始", "next": "下周到期",
}


def _table(kind):
    s = config.load_settings() or {}
    return (s.get("feishu", {}).get("base", {}).get("tables") or {}).get(kind, "")


def _rows(tasks, kind, today):
    """按场景口径给每个叶子任务打分类。"""
    import classify as C
    import tasks as T
    out = []
    for t in tasks:
        cat = None
        if kind == "daily":
            if t["done"]:
                if t["completed_at"] == today:
                    cat = "early" if C.is_early(t) else "done"
            else:
                od = T.overdue_days(t, today)
                if od:
                    cat = "overdue"
                elif t["due"] == today:
                    cat = "due"
                elif t["start"] == today:
                    cat = "start"
                else:
                    cat = "undone"
        else:  # weekly v2
            mon, fri, nmon, nfri = T.week_bounds(today)
            d = t["due"]
            if t["done"]:
                if t["completed_at"] and mon <= t["completed_at"] <= fri:
                    cat = "early" if C.is_early(t) else "done"
            else:
                if d and d < mon:
                    cat = "overdue"
                elif d and mon <= d <= fri:
                    cat = "undone"
                elif d and nmon <= d <= nfri:
                    cat = "next"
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
    payload = []
    for t, cat in rows:
        payload.append({
            "任务名": t["summary"],
            "分类": CAT_LABEL[cat],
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
