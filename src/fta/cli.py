# -*- coding: utf-8 -*-
"""统一命令行入口：fta <group> <command> [options]。"""
import argparse
import datetime
import json
import os
import sys

# 允许从任意 cwd 运行：把 src 加入路径
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import cards  # noqa: E402
import classify  # noqa: E402
import config  # noqa: E402
import focus  # noqa: E402
import lark_client as L  # noqa: E402
import miniyaml  # noqa: E402
import notify  # noqa: E402
import planner  # noqa: E402
import prd  # noqa: E402
import push  # noqa: E402
import reminders  # noqa: E402
import sync  # noqa: E402
import tasks as T  # noqa: E402
import workcal  # noqa: E402


def _doctor(_a):
    s = config.load_settings()
    if not s:
        print("✗ 缺少 config/settings.yaml（请从 settings.example.yaml 复制）")
        return 1
    print("✓ 配置已加载")
    print("  lark-cli:", s["feishu"]["cli"])
    d, raw = L.cli(["auth", "status"])
    print("  认证:", "OK" if L.ok(d) else "失败 " + L.trim(raw, 120))
    r = config.load_recipients()
    print("  收件人场景:", len([k for k in r if not k.startswith("_")]))
    if not r:
        print("  ⚠ 缺少 config/recipients.json（请从示例复制）")
    return 0


def _doc_index(a):
    idx = prd.build_index(a.source)
    p = prd.save_index(idx, a.out)
    print("源：%s ｜ 标题 %d ｜ 已保存 %s" % (a.source, len(idx["headings"]), p))
    if a.find:
        hit = prd.resolve(idx, a.find)
        print("解析：%s" % ((hit["crumb"] + " → " + hit["url"]) if hit else "未命中"))


def _doc_plan(a):
    idx = prd.build_index(a.source)
    s = config.load_settings() or {}
    plan = prd.draft_plan(idx, s.get("project", {}))
    path = planner.save_plan(plan, a.out)
    n_mod = len(plan["modules"])
    n_task = sum(len(m["tasks"]) for m in plan["modules"])
    print("草案：%d 模块 / %d 任务 → %s%s" % (n_mod, n_task, path, "（dry，未落盘）" if a.dry else ""))
    if a.dry:
        print(json.dumps(plan, ensure_ascii=False, indent=2)[:3000])


def _plan_apply(a):
    planner.apply_plan(a.plan, dry=a.dry, only=a.only)


def _remind_setup(a):
    r = reminders.setup_due_reminders(a.version, a.minutes, a.dry, a.remove)
    act = "已清除" if a.remove else "已挂载"
    print("截止前提醒：目标 %d 条%s，分钟数 %d%s"
          % (r["total"], "" if a.dry else "，" + act, a.minutes, "（dry）" if a.dry else ""))


def _remind_scan(a):
    buckets = reminders.scan(a.version, tuple(a.days))
    for n, items in sorted(buckets.items()):
        print("截止后第 %d 天未完成：%d 条" % (n, len(items)))
        for t in items[:10]:
            print("  · %s ｜ %s" % (t["summary"], t["module"]))


def _push(a):
    scene = a.scene
    if scene not in push.BUILDERS:
        print("未知场景：%s" % scene)
        return 1
    today = datetime.date.today()
    # 非工作日不推送（dry / --force 除外）
    if not a.dry and not getattr(a, "force", False) and not notify.is_workday(today):
        print("今天非工作日（%s），跳过推送" % workcal.describe(today))
        return 0
    # 周报只在「本周最后一个会跑的工作日」发：周五放假会自动提前到周四/周三
    if (scene == "weekly" and not a.dry and not getattr(a, "force", False)
            and not notify.is_last_run_workday_of_week(today)):
        last = workcal.last_run_workday_of_week(today)
        print("今天不是本周最后一个工作日（本周最后为 %s），跳过周报" % last)
        return 0
    # 需要同步表的场景先同步（dry 不写表）
    sink = push.SCENE_SYNC.get(scene)
    if sink:
        r = sync.write_table(sink, T.load_leaves(), today, dry=a.dry)
        print("同步表：%s %s 行" % (sink, r["rows"]))
    ck, summary, size = push.BUILDERS[scene](today)
    print("摘要：%s" % summary)
    print("卡片：%d B" % size)
    if a.dry:
        md = [e["content"] for e in ck["body"]["elements"] if e.get("tag") == "markdown"][0]
        print("---- 卡片正文 ----\n%s" % md)
        return 0
    # assignee 模式：按负责人一人一条，卡片只含本人任务（不泄露他人排期）
    if notify.is_assignee(scene) and not a.to_me:
        by = notify.assignee_map(T.load_leaves())
        ok_n = 0
        for uid in by:
            one, _s, _b = push.BUILDERS[scene](today, uid)
            ok_n += notify.report(scene, [(uid, uid[:12], "user")], one)
        print("发送：%d/%d 成功（按负责人分发）" % (ok_n, len(by)))
        return 0 if ok_n == len(by) else 1
    try:
        targets = notify.require_targets(scene, a.to_me)
    except SystemExit as e:
        print("✗ %s" % e)
        return 1
    print("收件人：%s" % "、".join(n for _i, n, _t in targets))
    ok_n = notify.report(scene, targets, ck)
    print("发送：%d/%d 成功" % (ok_n, len(targets)))
    return 0 if ok_n == len(targets) else 1


def _push_focus(a):
    """每日聚焦：今天到期未完成的任务，在任务评论里 @ 负责人。"""
    today = datetime.date.today()
    if not a.dry and not getattr(a, "force", False) and not notify.is_workday(today):
        print("今天非工作日（%s），跳过每日聚焦" % workcal.describe(today))
        return 0
    n = len(focus.collect(today))
    print("今日到期未完成 %d 项（数据源：任务 API 实时）" % n)
    plan, ok, skip, fail = focus.run(today, a.dry, getattr(a, "test", None))
    print("计划 %d｜成功 %d｜跳过 %d｜失败 %d" % (plan, ok, skip, fail))
    return 0 if fail == 0 else 1


def _push_remind(a):
    """逾期提醒 D+1 / D+3：按工作日阈值命中，逐条私信给任务负责人。"""
    today = datetime.date.today()
    stage = a.stage
    if not a.dry and not getattr(a, "force", False) and not notify.is_workday(today):
        print("今天非工作日（%s），跳过 %s" % (workcal.describe(today), stage))
        return 0
    tasks = T.load_leaves()
    d1, d3 = reminders.pick(tasks, today)
    hits = d1 if stage == "d1" else d3
    print("%s 命中 %d 项（逾期工作日阈值 %s）" % (stage.upper(), len(hits), "1" if stage == "d1" else "3"))
    if not hits:
        print("无命中任务，结束")
        return 0
    if a.dry:
        for t, k in hits:
            print("  [dry] k=%d  %s  %s" % (k, t["summary"][:40], ",".join(u[:12] for u in t["members"])))
        print("状态未变更")
        return 0
    builder = push.remind_d1 if stage == "d1" else push.remind_d3
    done = []
    for t, k in hits:
        ck, _n = builder(t, today, k)
        all_ok = True
        for uid in t["members"]:
            d, raw = notify.send(ck, uid, "user")
            good = L.ok(d)
            all_ok = all_ok and good
            print("→ %s(%s): %s" % (t["summary"][:24], uid[:12],
                                    "OK" if good else "FAIL " + L.trim(raw, 120)))
        if all_ok:
            done.append((t, k))
    reminders.mark(done, stage, today)
    reminders.prune(tasks)
    print("已标记 %s 已发 %d / %d 项" % (stage.upper(), len(done), len(hits)))
    return 0 if len(done) == len(hits) else 1


def _cal(a):
    """打印法定工作日判定与逾期工作日数，用于人工核对。"""
    print("已收录年份：%s" % workcal.covered_years())
    for s in a.dates:
        d = datetime.date.fromisoformat(s)
        print("%s 工作日=%-5s 上一工作日=%s 本周最后运行日=%s"
              % (workcal.describe(d), workcal.is_workday(d),
                 workcal.prev_workday(d), workcal.last_run_workday_of_week(d)))
    if a.due:
        due = datetime.date.fromisoformat(a.due)
        today = datetime.date.fromisoformat(a.today) if a.today else datetime.date.today()
        print("逾期工作日数（due=%s → today=%s）= %d"
              % (due, today, workcal.overdue_workdays(due, today)))
    return 0


def _panel(a):
    from panel_server import serve
    serve(a.port)


def build_parser():
    ap = argparse.ArgumentParser(prog="fta", description="feishu-task-agent 飞书项目编排智能体")
    sub = ap.add_subparsers(dest="group")

    sub.add_parser("doctor", help="检查环境与配置").set_defaults(func=_doctor)

    g = sub.add_parser("doc", help="需求文档解析").add_subparsers(dest="cmd")
    p = g.add_parser("index"); p.add_argument("--source", required=True); p.add_argument("--out", default=""); p.add_argument("--find", default=""); p.set_defaults(func=_doc_index)
    p = g.add_parser("plan"); p.add_argument("--source", required=True); p.add_argument("--out", default="work/plan.yaml"); p.add_argument("--dry", action="store_true"); p.set_defaults(func=_doc_plan)

    g = sub.add_parser("plan", help="计划编排").add_subparsers(dest="cmd")
    p = g.add_parser("apply"); p.add_argument("--plan", required=True); p.add_argument("--dry", action="store_true"); p.add_argument("--only", default=""); p.set_defaults(func=_plan_apply)

    g = sub.add_parser("remind", help="版本提醒").add_subparsers(dest="cmd")
    p = g.add_parser("setup"); p.add_argument("--version", default=""); p.add_argument("--minutes", type=int, default=60); p.add_argument("--remove", action="store_true"); p.add_argument("--dry", action="store_true"); p.set_defaults(func=_remind_setup)
    p = g.add_parser("scan"); p.add_argument("--version", default=""); p.add_argument("--days", type=int, nargs="+", default=[1, 3]); p.set_defaults(func=_remind_scan)

    g = sub.add_parser("push", help="推送卡片").add_subparsers(dest="cmd")
    for scene in ("daily", "weekly", "morning"):
        p = g.add_parser(scene, help="%s 卡片" % scene)
        p.add_argument("--dry", action="store_true")
        p.add_argument("--to-me", action="store_true", help="只发给自己，用于预览")
        p.add_argument("--force", action="store_true", help="非工作日也发（人工补发用）")
        p.set_defaults(func=_push, scene=scene)

    p = g.add_parser("focus", help="每日聚焦：任务评论 @ 负责人")
    p.add_argument("--dry", action="store_true")
    p.add_argument("--test", type=int, default=None, help="只催第 N 条，调试用")
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=_push_focus)

    p = g.add_parser("remind", help="逾期私信提醒 D+1 / D+3")
    p.add_argument("--stage", choices=("d1", "d3"), default="d1")
    p.add_argument("--dry", action="store_true")
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=_push_remind)

    p = sub.add_parser("cal", help="法定工作日核对")
    p.add_argument("dates", nargs="*", default=[], help="要核对的日期 YYYY-MM-DD")
    p.add_argument("--due", default="", help="逾期起始日")
    p.add_argument("--today", default="", help="对比日期，默认今天")
    p.set_defaults(func=_cal)

    p = sub.add_parser("panel", help="收件人配置面板"); p.add_argument("--port", type=int, default=8765); p.set_defaults(func=_panel)
    return ap


def main():
    ap = build_parser()
    a = ap.parse_args()
    if not hasattr(a, "func"):
        ap.print_help()
        return 0
    try:
        return a.func(a) or 0
    except RuntimeError as e:
        # 最常见的是 lark-cli 路径没配好，给出可操作的提示而不是裸 traceback
        print("✗ %s" % e)
        print("  先跑 `fta doctor` 检查环境，或确认 config/settings.yaml 的 feishu.cli")
        return 1


if __name__ == "__main__":
    sys.exit(main())
