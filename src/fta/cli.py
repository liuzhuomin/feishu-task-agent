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
import lark_client as L  # noqa: E402
import miniyaml  # noqa: E402
import notify  # noqa: E402
import planner  # noqa: E402
import prd  # noqa: E402
import push  # noqa: E402
import reminders  # noqa: E402
import sync  # noqa: E402
import tasks as T  # noqa: E402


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
    # 非工作日不推送（dry 除外）
    if not a.dry and not notify.is_workday(today):
        print("今天非工作日，跳过推送")
        return 0
    # 需要同步表的场景先同步（dry 不写表）
    sink = push.SCENE_SYNC.get(scene)
    if sink:
        r = sync.write_table(sink, T.load_leaves(), today, dry=a.dry)
        print("同步表：%s %s" % (sink, r["rows"]))
    ck, summary, size = push.BUILDERS[scene](today)
    print("摘要：%s" % summary)
    print("卡片：%d B" % size)
    if a.dry:
        md = [e["content"] for e in ck["body"]["elements"] if e.get("tag") == "markdown"][0]
        print("---- 卡片正文 ----\n%s" % md)
        return 0
    targets = notify.scene_targets(scene, a.to_me)
    if notify.is_assignee(scene) and not a.to_me:
        # 按负责人归档，一人一条
        by = notify.assignee_map(T.load_leaves())
        ok_n = 0
        for uid, items in by.items():
            one = push.BUILDERS[scene](today)[0] if scene == "morning" else ck
            ok_n += notify.report(scene, [(uid, uid[:12], "user")], one)
        print("发送：%d/%d 成功" % (ok_n, len(by)))
    else:
        ok_n = notify.report(scene, targets, ck)
        print("发送：%d/%d 成功" % (ok_n, len(targets)))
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
        p = g.add_parser(scene); p.add_argument("--dry", action="store_true"); p.add_argument("--to-me", action="store_true"); p.set_defaults(func=_push, scene=scene)

    p = sub.add_parser("panel", help="收件人配置面板"); p.add_argument("--port", type=int, default=8765); p.set_defaults(func=_panel)
    return ap


def main():
    ap = build_parser()
    a = ap.parse_args()
    if not hasattr(a, "func"):
        ap.print_help()
        return 0
    return a.func(a) or 0


if __name__ == "__main__":
    sys.exit(main())
