# -*- coding: utf-8 -*-
"""每日聚焦：在「今天到期且未完成」的任务详情页发评论并 @ 负责人。

数据源必须是任务 API（tasks.load_leaves），不能用多维表格视图 —— 视图里的
「截止时间 / 已完成」是同步时刻的快照，同步任务一停就会全错：给昨天已完成的
任务发催办、改期后 @ 错人、今天到期的反而漏催。这类错误一次就够毁掉提醒的
可信度，所以口径与日报「⏰ 今天到期」强制同一份。

去重：work/focus.json 记录当天已催过的 guid，重跑不会重复 @。
用法：fta push focus [--dry] [--test N]
"""
import datetime
import json
import os
import sys

import config
import lark_client as L
import tasks as T

TEMPLATE = "<at id={open_id}></at> 【每日聚焦】任务「{node}」今日截止仍未完成，请尽快推进。"
STATE_NAME = "focus.json"


def _state_path():
    return config.workdir(STATE_NAME)


def load_state():
    p = _state_path()
    if not os.path.exists(p):
        return {}
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f) or {}
    except (ValueError, OSError):
        return {}


def save_state(st):
    p = _state_path()
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False, indent=1)
    os.replace(tmp, p)


def collect(today=None):
    """今天到期且未完成的任务（与日报「⏰ 今天到期」同一口径）。"""
    today = today or datetime.date.today()
    return [t for t in T.load_leaves() if not t["done"] and t["due"] == today]


def run(today=None, dry=False, only=None):
    """执行催办。返回 (计划数, 成功数, 跳过数, 失败数)。"""
    today = today or datetime.date.today()
    tasks = collect(today)
    sent = set(load_state().get(today.isoformat()) or [])
    plan = ok = skip = fail = 0
    for i, t in enumerate(tasks):
        if only is not None and i != only:
            continue
        plan += 1
        if dry:
            print("[dry] %s → %s" % (t["summary"][:40], ",".join(t["members"])))
            continue
        if t["guid"] in sent:
            skip += 1
            print("skip（今天已催过）%s" % t["summary"][:30])
            continue
        all_ok = True
        for uid in t["members"]:
            content = TEMPLATE.format(open_id=uid, node=t["summary"])
            d, raw = L.cli(["task", "+comment", "--task-id", t["guid"],
                            "--content", content])
            if not L.ok(d):
                all_ok = False
                print("fail %s → %s" % (t["summary"][:30], L.trim(raw, 120)))
            L.sleep(0.05)
        if all_ok:
            ok += 1
            sent.add(t["guid"])
            print("ok  %s" % t["summary"][:36])
        else:
            fail += 1
    if not dry:
        save_state({today.isoformat(): sorted(sent)})   # 只留当天，自动清理
    return plan, ok, skip, fail


def main(argv=None):
    argv = argv if argv is not None else sys.argv[1:]
    dry = "--dry" in argv
    only = int(argv[argv.index("--test") + 1]) - 1 if "--test" in argv else None
    today = datetime.date.today()
    plan, ok, skip, fail = run(today, dry, only)
    print("计划 %d｜成功 %d｜跳过 %d｜失败 %d" % (plan, ok, skip, fail))
    return 0 if fail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
