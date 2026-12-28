"""Проверки исходных условий эксперимента без модели и внешних сервисов."""
import contextlib
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from units.m04 import lab as cards
from units.m10 import lab as agent
from units.m15 import adapter as memory


class Records(unittest.TestCase):
    def test_exact_card_text(self):
        data = cards.recording()
        answer = data["calls"][0]["answer"]
        self.assertIn("\u00ab \u00bb", answer)
        with tempfile.TemporaryDirectory() as tmp, patch.object(cards, "HERE", Path(tmp)):
            data["calls"][0]["answer"] = answer.replace("\u00ab \u00bb", '" "')
            (Path(tmp) / "series.json").write_text(cards.dump(data), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Изменена запись"):
                cards.recording()

    def test_archive_display_only(self):
        row = agent.load(agent.HERE / "record.json")[0]
        original = deepcopy(row)
        with contextlib.redirect_stdout(StringIO()) as display:
            agent.show(row)
        self.assertIn('"Лето"', display.getvalue())
        self.assertEqual(row, original)
        self.assertIn("\u00abЛето\u00bb", row["answer"])
        with self.assertRaises(ValueError):
            agent.inspect(dict(row, goal=agent.GOAL, goal_version=2))

    def test_resume_uses_the_initial_goal(self):
        _, missing, resume = agent.load(agent.HERE / "record.json")
        agent.link(resume, missing)
        current = dict(missing, excerpt=False, goal=agent.GOAL, goal_version=2)
        next_try = dict(resume, excerpt=False, goal=agent.continuation(current), goal_version=2)
        self.assertTrue(next_try["goal"].startswith(current["goal"]))
        self.assertIn('"Лето"', current["goal"])
        agent.link(next_try, current)
        with self.assertRaises(ValueError):
            agent.link(next_try, missing)
        with self.assertRaises(ValueError):
            agent.inspect(dict(current, goal_version=3))
        with self.assertRaises(ValueError):
            agent.inspect(dict(current, goal=missing["goal"]))

    def test_memory_preserves_spaces(self):
        docs = memory.documents()
        self.assertIn('"git" и " git "', docs["A-pair"])
        path = Path(memory.__file__).parent
        with tempfile.TemporaryDirectory() as tmp, patch.object(memory, "__file__", str(Path(tmp) / "adapter.py")):
            archive = "events-v1.json"
            (Path(tmp) / archive).write_bytes((path / archive).read_bytes())
            docs["A-pair"] = docs["A-pair"].replace('" git "', '"git"')
            (Path(tmp) / "events.json").write_text(
                json.dumps(docs, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Изменены учебные события"):
                memory.documents()
