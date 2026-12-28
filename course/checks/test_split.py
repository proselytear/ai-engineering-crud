"""Проверка М16 на отдельном дереве ревью и с чужим репозиторием."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

NOTES = Path(__file__).resolve().parents[1]


class Split(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        home = Path(temp.name).resolve()
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                        GIT_CEILING_DIRECTORIES=str(home), HOME=str(home), USERPROFILE=str(home))
        self.crud = home / "ai-engineering-crud"
        self.notes = self.crud / "course"
        self.other = home / "other"
        self.other.mkdir()
        (self.other / "file").write_text("other", encoding="utf-8")
        self.work = self.notes / ".work/m16"
        self.work.mkdir(parents=True)
        self.inspection = self.work / "inspection"
        for name in ("pipeline.py", "notes_demo/__init__.py", "notes_demo/runtime.py", "notes_demo/rules.py",
                     "notes_demo/specs/B1.md", "notes_demo/review.md", "notes_demo/profiles.json",
                     "notes_demo/cases.json", "notes_demo/decisions.json", "units/m16/packet.py",
                     "units/m16/lab.py"):
            (self.notes / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(NOTES / name, self.notes / name)
        java = self.crud / "app/src/main/java/notes/NotesController.java"
        java.parent.mkdir(parents=True)
        java.write_text("// snapshot\n", encoding="utf-8")
        for root in (self.crud, self.other):
            self.git(root, "init", "-q")
            self.git(root, "add", ".")
            self.git(root, "commit", "-qm", "Fixture")
        self.base = self.git(self.crud, "rev-parse", "HEAD")
        self.git(self.crud, "worktree", "add", "--detach", str(self.inspection), self.base)
        java.write_text("// uncommitted\n", encoding="utf-8")
        (self.work / "reason.txt").write_text("Выбор", encoding="utf-8")

    def git(self, root, *args):
        return subprocess.check_output(
            ["git", "-c", "user.name=Test", "-c", "user.email=class@example.invalid",
             "-C", str(root), *args], env=self.env, text=True, stderr=subprocess.PIPE, timeout=10).strip()

    def cli(self, file, *args, expected=0):
        proc = subprocess.run([sys.executable, "-B", "units/m16/" + file + ".py", *args],
                              env=self.env, cwd=self.notes, capture_output=True, timeout=15, text=True)
        self.assertEqual(proc.returncode, expected, proc.stderr)
        return proc.stdout.strip()

    def record(self, role):
        uid = self.cli("packet", role, self.base)
        prompt = (self.work / uid / "prompt.txt").read_text(encoding="utf-8")
        self.assertIn("// snapshot", prompt)
        self.assertNotIn("// uncommitted", prompt)
        (self.work / uid / "answer.md").write_text("Учебная фиксация.", encoding="utf-8")
        self.cli("packet", "record", uid)
        return uid

    def test_accept_only_one_pair_of_commits(self):
        own = self.record("self")
        review = self.record("review")
        self.cli("lab", "--pair", self.base, own, review)
        self.git(self.notes, "commit", "--allow-empty", "-qm", "New rules")
        self.cli("lab", "--pair", self.base, own, self.record("review"), expected=1)

    def test_wrong_repository(self):
        self.cli("packet", "self", self.git(self.other, "rev-parse", "HEAD"), expected=1)
        self.git(self.crud, "worktree", "remove", str(self.inspection))
        self.git(self.other, "worktree", "add", "--detach", str(self.inspection), "HEAD")
        self.cli("packet", "review", self.git(self.other, "rev-parse", "HEAD"), expected=1)

    def test_assignment_after_reissue(self):
        own, stale = self.record("self"), self.record("review")
        current = self.record("review")
        path = self.work / "assignment.json"
        grant = dict(feature_trace_id="B", spec_rev="B1", commit=self.base,
                     harness_commit=self.git(self.notes, "rev-parse", "HEAD"),
                     runs={"B-self": own, "B-review": current})
        path.write_text(json.dumps(grant), encoding="utf-8")
        pair = ["--pair", self.base, own]
        check = ["--assignment", str(path)]
        # Целостность старого отчёта сама по себе не доказывает актуальность.
        self.assertIn("передач инженеру 1", self.cli("lab", *pair, stale))
        self.assertIn("передач инженеру 0", self.cli("lab", *pair, stale, *check, expected=2))
        self.assertIn("передач инженеру 1", self.cli("lab", *pair, current, *check))
        for field, value in (("commit", "a" * 40), ("harness_commit", "b" * 40),
                             ("spec_rev", "B2"), ("feature_trace_id", "A"), ("runs", {})):
            with self.subTest(field=field):
                path.write_text(json.dumps({**grant, field: value}), encoding="utf-8")
                self.assertIn("передач инженеру 0", self.cli("lab", *pair, current, *check, expected=2))
        self.cli("lab", *check, expected=2)
        path.write_text("{", encoding="utf-8")
        self.cli("lab", *pair, current, *check, expected=1)


if __name__ == "__main__":
    unittest.main()
