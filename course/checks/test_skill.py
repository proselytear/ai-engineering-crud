"""Проверка фактического запроса М11 независимо от эталонной инструкции."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


class SkillSelection(unittest.TestCase):
    def test_change_student_skill_then_restore_manual_choice(self):
        source = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as work:
            notes = Path(work) / "course"
            for name in ("notes_demo", "units/m11"):
                shutil.copytree(source / name, notes / name,
                                ignore=shutil.ignore_patterns("__pycache__", ".work"))
            start = notes / "notes_demo/start"
            marker = "Сопоставь пустой q с отсутствующим q."
            with (start / "review.md").open("a", encoding="utf-8") as file:
                file.write("\n" + marker + "\n")
            rules = start / "rules.py"
            base = "from notes_demo.rules import allow_read, allow_send\n"
            manual = base + (
                "def select(approved, requested):\n"
                "    return requested if requested == approved['spec_rev'] else None\n"
            )
            for stage, body in (("v1", manual), ("v2", base + "from notes_demo.rules import select\n"),
                                ("v1", manual)):
                rules.write_text(body, encoding="utf-8")
                for flags in ([], ["--student", stage]):
                    with self.subTest(stage=stage, flags=flags):
                        output = subprocess.check_output(
                            [sys.executable, "-B", "units/m11/lab.py", *flags, "--compare", "B"],
                            cwd=notes, timeout=30, encoding="utf-8")
                        self.assertEqual(marker in output, bool(flags))
