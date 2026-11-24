# -*- coding: utf-8 -*-
"""中国法定工作日日历（周末 + 法定节假日 + 调休补班）。

为什么要单独做一层：项目管理的「逾期几天」如果按自然日算，周五到期、周一查看
就会显示「逾期 3 天」，但实际只欠 1 个工作日；春节后更夸张，9-30 到期的任务
节后第一天看显示「逾期 8 天」。团队会把 1 天的拖欠误判成 8 天。

数据源：calendar_cn.json（逐年追加国务院办公厅公布的安排）。
口径：
  - 工作日 = 非周末且非法定节假日，或落在调休补班日（周末但要上班）。
  - 未收录的年份降级为「只跳过周六日」，并在 stderr 告警一次，不抛异常 ——
    宁可算得粗一点，也不能因为缺配置让整条推送链路崩掉或全部按工作日算。

对外函数：
  is_workday(d)                    是否工作日
  prev_workday(d)                  严格早于 d 的上一个工作日
  next_workday(d)                  严格晚于 d 的下一个工作日
  workdays_between(a, b)           (a, b] 内的工作日数
  overdue_workdays(due, today)     逾期工作日数
  last_run_workday_of_week(d)      本周 MO~FR 里最后一个工作日
  is_last_run_workday_of_week(d)   今天是否就是本周最后会跑的工作日（周报触发）

自检：python -m fta.workcal [YYYY-MM-DD ...]
"""
import datetime
import json
import os
import sys
from functools import lru_cache

HERE = os.path.dirname(os.path.abspath(__file__))
PATH = os.path.join(HERE, "calendar_cn.json")

_WARNED = set()


def _expand(a, b):
    d, e = datetime.date.fromisoformat(a), datetime.date.fromisoformat(b)
    while d <= e:
        yield d
        d += datetime.timedelta(days=1)


def _load():
    holidays, workdays, covered, meta = set(), set(), {}, {}
    if not os.path.exists(PATH):
        return holidays, workdays, covered, meta
    with open(PATH, encoding="utf-8") as f:
        raw = json.load(f)
    for year, cfg in (raw.get("years") or {}).items():
        covered[int(year)] = True
        meta[int(year)] = cfg.get("source") or ""
        for a, b in cfg.get("holidays") or []:
            holidays.update(_expand(a, b))
        for w in cfg.get("workdays") or []:
            workdays.add(datetime.date.fromisoformat(w))
    return holidays, workdays, covered, meta


HOLIDAYS, WORKDAYS, COVERED, SOURCE = _load()


def covered_years():
    return sorted(COVERED)


def covered(d):
    """该日期所在年份是否有官方数据。"""
    return d.year in COVERED


@lru_cache(maxsize=None)
def is_workday(d):
    if d in WORKDAYS:          # 调休补班日优先，哪怕落在周末
        return True
    if d in HOLIDAYS:
        return False
    if d.year not in COVERED and d.year not in _WARNED:
        _WARNED.add(d.year)
        sys.stderr.write(
            "[workcal] 警告：%d 年节假日数据未收录，已降级为仅跳过周六日。"
            "请在 calendar_cn.json 补充该年安排。\n" % d.year)
    return d.weekday() < 5


def is_holiday(d):
    return not is_workday(d)


def prev_workday(d):
    """严格早于 d 的上一个工作日。"""
    x = d - datetime.timedelta(days=1)
    for _ in range(400):
        if is_workday(x):
            return x
        x -= datetime.timedelta(days=1)
    return d


def next_workday(d):
    """严格晚于 d 的下一个工作日。"""
    x = d + datetime.timedelta(days=1)
    for _ in range(400):
        if is_workday(x):
            return x
        x += datetime.timedelta(days=1)
    return d


def workdays_between(a, b):
    """(a, b] 内的工作日数；b <= a 或任一为空返回 0。"""
    if not a or not b or b <= a:
        return 0
    n, d = 0, a + datetime.timedelta(days=1)
    while d <= b:
        if is_workday(d):
            n += 1
        d += datetime.timedelta(days=1)
    return n


def overdue_workdays(due, today):
    """逾期工作日数：截止日之后到今天之间的工作日数。

    周五到期、周一查看 = 1（只欠周一这一天），而不是自然日的 3。
    截止日当天为 0；未来到期也为 0。
    """
    return workdays_between(due, today)


def last_run_workday_of_week(d):
    """本周（周一~周五）里最后一个工作日 —— 定时任务实际会跑的最后一天。

    只在本周 MO~FR 内查找，不看调休补班的周末，因为定时任务的 rrule
    只覆盖周一到周五。周五放假则回退到周四，周四也放假再回退。
    整周 MO~FR 全部放假时返回 None（该周不出周报）。
    """
    mon = d - datetime.timedelta(days=d.weekday())
    for i in range(4, -1, -1):
        x = mon + datetime.timedelta(days=i)
        if is_workday(x):
            return x
    return None


def is_last_run_workday_of_week(d):
    return last_run_workday_of_week(d) == d


def weekday_cn(d):
    return "一二三四五六日"[d.weekday()]


def describe(d):
    return "%s（周%s，%s）" % (d, weekday_cn(d), "工作日" if is_workday(d) else "非工作日")


if __name__ == "__main__":
    args = sys.argv[1:]
    if args:
        for s in args:
            d = datetime.date.fromisoformat(s)
            print("%s 周%s 工作日=%-5s 上一工作日=%s 本周最后运行日=%s"
                  % (d, weekday_cn(d), is_workday(d),
                     prev_workday(d), last_run_workday_of_week(d)))
    else:
        print("已收录年份:", covered_years())
        for y, src in sorted(SOURCE.items()):
            print("  %d  %s" % (y, src))
        print("法定节假日共 %d 天｜调休补班日共 %d 天" % (len(HOLIDAYS), len(WORKDAYS)))
        for w in sorted(WORKDAYS):
            print("   补班", w, "周" + weekday_cn(w))
