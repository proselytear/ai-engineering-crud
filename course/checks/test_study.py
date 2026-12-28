"""Exercise the student entry point without needing Docker or an existing notebook."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
STUDY = "docker compose run --rm study"


class StudyHints(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        self.cwd = root / "course"
        for name in ("course/course.py", "course/route.json", "docker/study.py",
                     "course/units/m06/kit.py", "course/units/m10/lab.py",
                     "course/units/m10/hermes_worker.py", "course/units/m10/record.json",
                     "course/notes_demo/decisions.json", "course/notes_demo/specs/B1.md",
                     "course/notes_demo/specs/B2.md"):
            (root / name).parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(ROOT / name, root / name)

    def cli(self, *args, script="../docker/study.py", code=0):
        env = os.environ.copy()
        env.pop("NOTES_STUDY", None)
        result = subprocess.run([sys.executable, "-B", script, *args], cwd=self.cwd,
                                env=env, text=True, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, timeout=15)
        self.assertEqual(result.returncode, code, result.stdout)
        return result.stdout

    def test_personal_and_sample_start(self):
        output = self.cli("start", "m08", code=1)
        self.assertIn(f"{STUDY} check m07", output)
        self.assertIn(f"{STUDY} start m08 --from-sample", output)
        output = self.cli("start", "m08", "--from-sample")
        self.assertNotIn("python3", output)
        self.assertIn("сервер не нужен", output)
        self.assertIn("course/units/m08/README.md", output)
        self.assertIn("course/.work/m08/decision.md", output)
        local = self.cli("start", "m08", "--from-sample", script="course.py")
        self.assertNotIn("python3 reference/restore.py", local)
        self.assertIn("inputs m08", local)

    def test_next_workspace_and_exact_student_quote(self):
        self.cli("start", "m10", "--from-sample")
        quote = "В первом сообщении было python3 course.py check m02"
        (self.cwd / ".work/m10/decision.md").write_text(
            "## Прогноз\nx\n## Наблюдение\ny\n## Решение\nz\n## Передача\n" + quote,
            encoding="utf-8")
        output = self.cli("check", "m10")
        self.assertIn("подключите Harness", output)
        self.assertIn("ai-course/workspace", output)
        self.assertIn(f"{STUDY} start m11", output)
        self.assertIn(quote, self.cli("start", "m11"))

    def test_setup_instructions_before_live_calls(self):
        self.assertIn(f"{STUDY} start m06",
                      self.cli("init", script="units/m06/kit.py", code=2))
        output = self.cli("demo", "m10", "--live", "missing", code=1)
        self.assertIn(f"{STUDY} start m10", output)
        self.assertNotIn("python3", output)


if __name__ == "__main__":
    unittest.main()
