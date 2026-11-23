# -*- coding: utf-8 -*-
"""冒烟测试：不依赖飞书，验证纯逻辑模块。运行：python -m unittest discover -s tests"""
import datetime
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src", "fta"))

import cards  # noqa: E402
import classify as K  # noqa: E402
import miniyaml  # noqa: E402
import prd  # noqa: E402


def task(summary, done=False, due=None, start=None, completed=None, members=None, module="M"):
    return {
        "guid": "g", "summary": summary, "status": "done" if done else "todo",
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


class TestClassify(unittest.TestCase):
    def test_daily_groups(self):
        today = datetime.date(2026, 1, 7)
        ts = [
            task("done", done=True, completed=today, due=today),               # 今日按期完成
            task("early", done=True, completed=today, due=datetime.date(2026, 1, 9)),  # 今日完成且早于截止日
            task("overdue", due=datetime.date(2026, 1, 5)),
            task("due", due=today),
        ]
        g = K.daily_groups(ts, today)
        self.assertEqual(len(g["done"]), 1)
        self.assertEqual(len(g["early"]), 1)
        self.assertEqual(len(g["overdue"]), 1)
        self.assertEqual(len(g["due"]), 1)
        ct = K.daily_counts(ts, today)
        self.assertEqual(ct["done"], 1)
        self.assertEqual(ct["early"], 1)

    def test_progress_bar(self):
        self.assertIn("50%", K.progress_bar(50, width=10))

    def test_card_size(self):
        ck = cards.card("t", "s", "blue", ["hello"])
        self.assertGreater(K.card_bytes(ck), 0)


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
