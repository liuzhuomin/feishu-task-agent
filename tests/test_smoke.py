# -*- coding: utf-8 -*-
"""冒烟测试：不依赖飞书，验证纯逻辑模块。运行：python -m unittest discover -s tests"""
import datetime
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src", "fta"))

import cards  # noqa: E402
import classify as K  # noqa: E402
import config  # noqa: E402
import miniyaml  # noqa: E402
import prd  # noqa: E402
import reminders  # noqa: E402
import workcal  # noqa: E402

D = datetime.date


def task(summary, done=False, due=None, start=None, completed=None, members=None, module="M"):
    return {
        "guid": "g-" + summary, "summary": summary, "status": "done" if done else "todo",
        "done": done, "completed_at": completed, "due": due, "start": start,
        "members": members or [], "module": module, "url": "http://x",
    }


class TestMiniYaml(unittest.TestCase):
    def test_basic(self):
        text = """project:
  name: demo
  users:
    A: ou_1
modules:
  - name: m1
    tasks:
      - summary: t1
        owner: A
      - summary: t2
        owner: A
"""
        d = miniyaml.loads(text)
        self.assertEqual(d["project"]["name"], "demo")
        self.assertEqual(d["project"]["users"]["A"], "ou_1")
        self.assertEqual(len(d["modules"]), 1)
        self.assertEqual(len(d["modules"][0]["tasks"]), 2)
        self.assertEqual(d["modules"][0]["tasks"][0]["owner"], "A")

    def test_inline_list_and_block(self):
        d = miniyaml.loads('a: [x, y]\nb: |\n  line1\n  line2\n')
        self.assertEqual(d["a"], ["x", "y"])
        self.assertIn("line1", d["b"])


class TestWorkcal(unittest.TestCase):
    """工作日历：周末 / 法定节假日 / 调休补班三类都要对。"""

    def test_weekend(self):
        self.assertTrue(workcal.is_workday(D(2026, 11, 20)))       # 周五
        self.assertFalse(workcal.is_workday(D(2026, 11, 21)))      # 周六
        self.assertFalse(workcal.is_workday(D(2026, 11, 22)))      # 周日

    def test_holiday(self):
        self.assertTrue(workcal.is_workday(D(2026, 9, 30)))        # 国庆前最后一天
        self.assertFalse(workcal.is_workday(D(2026, 10, 1)))       # 国庆
        self.assertFalse(workcal.is_workday(D(2026, 10, 7)))       # 国庆最后一天
        self.assertTrue(workcal.is_workday(D(2026, 10, 8)))        # 节后第一天

    def test_makeup_workday(self):
        """调休补班日落在周末，但算工作日 —— 优先级高于周末判断。"""
        self.assertEqual(D(2026, 10, 10).weekday(), 5)             # 周六
        self.assertTrue(workcal.is_workday(D(2026, 10, 10)))
        self.assertTrue(workcal.is_workday(D(2026, 9, 20)))        # 周日补班

    def test_overdue_workdays(self):
        # 周五到期、周一查看 = 1 个工作日，不是自然日的 3
        self.assertEqual(workcal.overdue_workdays(D(2026, 11, 20), D(2026, 11, 23)), 1)
        # 当天到期 = 0
        self.assertEqual(workcal.overdue_workdays(D(2026, 11, 24), D(2026, 11, 24)), 0)
        # 未来到期 = 0
        self.assertEqual(workcal.overdue_workdays(D(2026, 11, 30), D(2026, 11, 24)), 0)
        # 跨越国庆：9-30 到期，10-08 查看 = 1
        self.assertEqual(workcal.overdue_workdays(D(2026, 9, 30), D(2026, 10, 8)), 1)

    def test_last_run_workday_of_week(self):
        # 普通周：周五就是最后一个会跑的工作日
        self.assertEqual(workcal.last_run_workday_of_week(D(2026, 11, 27)), D(2026, 11, 27))
        # 国庆周：10-01 起放假，最后一个会跑的是 9-30（周三）
        self.assertEqual(workcal.last_run_workday_of_week(D(2026, 10, 1)), D(2026, 9, 30))
        self.assertTrue(workcal.is_last_run_workday_of_week(D(2026, 9, 30)))
        self.assertFalse(workcal.is_last_run_workday_of_week(D(2026, 9, 29)))


class TestClassify(unittest.TestCase):
    def test_daily_four_groups_exclusive(self):
        """日报四类严格互斥：一条任务只能落进一类。"""
        today = D(2026, 11, 24)
        ts = [
            task("done", done=True, completed=today, due=today),
            task("overdue", due=D(2026, 11, 20)),
            task("due", due=today),
            task("start", due=D(2026, 11, 30), start=today),
        ]
        g = K.daily_groups(ts, today)
        self.assertEqual(len(g["done"]), 1)
        self.assertEqual(len(g["overdue"]), 1)
        self.assertEqual(len(g["due"]), 1)
        self.assertEqual(len(g["start"]), 1)
        self.assertNotIn("early", g)          # 日报不再拆提前完成
        ct = K.daily_counts(ts, today)
        # 关键不变式：统计数字必须等于列表条数
        for k, rows in g.items():
            self.assertEqual(ct[k], len(rows), "统计与列表不一致：%s" % k)

    def test_daily_no_start_group_bug(self):
        """回归：曾经统计里有「今天开始」数字，但正文没有对应分组。"""
        today = D(2026, 11, 24)
        ts = [task("start", due=D(2026, 12, 1), start=today)]
        g = K.daily_groups(ts, today)
        self.assertIn("start", g)
        self.assertEqual(len(g["start"]), 1)

    def test_overdue_text_uses_workdays(self):
        today = D(2026, 11, 24)
        g = K.daily_groups([task("overdue", due=D(2026, 11, 20))], today)
        self.assertTrue(g["overdue"])
        self.assertIn("工作日", g["overdue"][0])

    def test_escalation_mark(self):
        """逾期满 3 个工作日带 ⚠️。"""
        today = D(2026, 11, 24)
        g = K.brief_groups([task("long", due=D(2026, 11, 18))], today)
        self.assertIn("⚠️", g["overdue"][0])

    def test_brief_three_groups(self):
        """开工单三类，无提前完成块。"""
        today = D(2026, 11, 24)
        g = K.brief_groups([task("x", done=True, completed=today, due=today)], today)
        self.assertNotIn("early", g)
        self.assertEqual(sum(len(v) for v in g.values()), 0)

    def test_weekly_covers_weekend(self):
        """回归：截止日落在周六/周日的任务不能被静默丢掉。"""
        today = D(2026, 11, 24)           # 周二，本周 11-23 ~ 11-29
        ts = [task("sat", due=D(2026, 11, 28)), task("sun", due=D(2026, 11, 29))]
        g = K.weekly_v2_groups(ts, today)
        self.assertEqual(len(g["undone"]), 2)

    def test_weekly_next_week_window(self):
        today = D(2026, 11, 24)
        ts = [task("n", due=D(2026, 12, 6))]        # 下周日
        g = K.weekly_v2_groups(ts, today)
        self.assertEqual(len(g["next"]), 1)

    def test_progress_bar(self):
        self.assertIn("50%", K.progress_bar(50, width=10))

    def test_card_size(self):
        ck = cards.card("t", "s", "blue", ["hello"])
        self.assertGreater(K.card_bytes(ck), 0)


class TestReminders(unittest.TestCase):
    """D+1 / D+3：阈值 + 状态去重，覆盖长假与改期。"""

    def setUp(self):
        self._tmp = tempfile.mkdtemp()
        self._old = config.WORK_DIR
        config.WORK_DIR = self._tmp
        os.makedirs(self._tmp, exist_ok=True)
        if os.path.exists(reminders._state_path()):
            os.remove(reminders._state_path())

    def tearDown(self):
        config.WORK_DIR = self._old

    def test_friday_due_monday_hits_d1(self):
        ts = [task("a", due=D(2026, 11, 20))]
        d1, d3 = reminders.pick(ts, D(2026, 11, 23))
        self.assertEqual(len(d1), 1)
        self.assertEqual(d3, [])
        self.assertEqual(d1[0][1], 1)

    def test_long_holiday_does_not_lose_d3(self):
        """回归：旧实现 k in (4,5) 硬编码，春节 9 天假后 k=8 会永久漏发。

        k >= 3 只出 D+3、不再补 D+1，避免节后两条一起轰炸。
        """
        ts = [task("a", due=D(2026, 9, 25))]
        d1, d3 = reminders.pick(ts, D(2026, 10, 8))
        self.assertEqual(d1, [])
        self.assertEqual(len(d3), 1)
        self.assertGreaterEqual(d3[0][1], 3)

    def test_d1_then_d3_once(self):
        ts = [task("a", due=D(2026, 11, 20))]
        d1, _d3 = reminders.pick(ts, D(2026, 11, 23))
        reminders.mark(d1, "d1", D(2026, 11, 23))
        # 同一天重跑：不重复
        d1b, _ = reminders.pick(ts, D(2026, 11, 23))
        self.assertEqual(d1b, [])
        # 到 k=3：出 D+3
        _d1, d3 = reminders.pick(ts, D(2026, 11, 25))
        self.assertEqual(len(d3), 1)

    def test_reschedule_resets_state(self):
        ts = [task("a", due=D(2026, 11, 20))]
        d1, _ = reminders.pick(ts, D(2026, 11, 23))
        reminders.mark(d1, "d1", D(2026, 11, 23))
        # 改期到 11-28 后再逾期，应重新提醒
        ts2 = [task("a", due=D(2026, 11, 28))]
        d1b, _ = reminders.pick(ts2, D(2026, 12, 1))
        self.assertEqual(len(d1b), 1)

    def test_done_task_ignored(self):
        ts = [task("a", done=True, due=D(2026, 11, 1))]
        d1, d3 = reminders.pick(ts, D(2026, 11, 24))
        self.assertEqual((d1, d3), ([], []))


class TestPrd(unittest.TestCase):
    def test_markdown_index(self):
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            "examples", "sample_prd.md")
        idx = prd.index_from_markdown(path)
        self.assertTrue(any(h["text"] == "需求概述" for h in idx["headings"]))
        hit = prd.resolve(idx, "产品需求 › 需求澄清")
        self.assertIsNotNone(hit)
        plan = prd.draft_plan(idx, {"release_start": "2026-01-01", "release_buffer": "2026-01-10"})
        self.assertGreater(len(plan["modules"]), 0)


if __name__ == "__main__":
    unittest.main()
