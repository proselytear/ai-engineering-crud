"""Проверки связей внутри Notes без соседних репозиториев и локальных сервисов."""
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

COURSE = Path(__file__).resolve().parents[1]
ROOT = COURSE.parent
DEMO = COURSE / "notes_demo"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


class NotesProject(unittest.TestCase):
    def test_project_and_exercise_share_the_approved_b1(self):
        contract = read(ROOT / ".harness/project.json")
        self.assertEqual(contract["project_id"], "notes")
        feature = contract["features"]["HE-100"]
        decision = read(DEMO / "decisions.json")["B"]
        self.assertEqual(feature["revision"], decision["spec_rev"])
        self.assertTrue(feature["approved"])
        self.assertEqual(decision["source"], "harness/specs/B1.md")
        document = DEMO / "specs/B1.md"
        self.assertEqual(sha256(document.read_bytes()).hexdigest(), decision["sha256"])
        self.assertEqual(feature["inputs"], [{
            "path": document.relative_to(ROOT).as_posix(), "sha256": decision["sha256"],
        }])

    def test_cheaper_profile_is_available_within_the_same_budget(self):
        project = read(ROOT / ".harness/project.json")
        item = project["features"]["HE-100"]
        policy = project["policy"]
        self.assertEqual(item["model"], "standard")
        self.assertEqual(item["routing"]["strategy"], "economy")
        self.assertEqual(set(item["routing"]["candidates"]), {"standard", "light"})
        for name in item["routing"]["candidates"]:
            profile = project["models"][name]
            self.assertIn(name, policy["allowed_models"])
            self.assertEqual(profile["provider"], "offline")
            self.assertLessEqual(profile["cost"], policy["budget"])
        self.assertLess(project["models"]["light"]["cost"], project["models"]["standard"]["cost"])

    def test_local_commands_resolve_within_the_crud_tree(self):
        for command in (["course.py", "doctor"], ["-m", "notes_demo", "run", "--feature", "B"],
                        ["-m", "notes_demo.routing", "--case", "case", "--strategy", "strong"]):
            with self.subTest(command=command):
                # Сохраняем учебный журнал только во временной копии.
                with tempfile.TemporaryDirectory() as work:
                    args = command + (["--work", work] if "run" in command else [])
                    output = subprocess.check_output([sys.executable, "-B", *args], cwd=COURSE,
                                                     timeout=20, encoding="utf-8")
                    if "run" in command:
                        report = json.loads(output)
                        self.assertEqual((report["source"], report["reads"], report["sends"]),
                                         ("harness/specs/B1.md", 1, 1))
                    if "notes_demo.routing" in command:
                        self.assertEqual(json.loads(output)["git_commit"], subprocess.check_output(
                            ["git", "rev-parse", "HEAD"], cwd=ROOT, timeout=5, text=True).strip())

    def test_links_in_tracked_guides_stay_inside_project(self):
        names = subprocess.check_output(["git", "ls-files", "-z", "--", "*.md"], cwd=ROOT, timeout=10)
        for name in names.decode("utf-8").split("\0"):
            if not name:
                continue
            document = ROOT / name
            for link in re.findall(r"\]\(([^ )\n]+)\)", document.read_text(encoding="utf-8")):
                if "://" in link or link.startswith(("mailto:", "#")):
                    continue
                target = (document.parent / link.split("#", 1)[0]).resolve()
                with self.subTest(file=name, link=link):
                    self.assertTrue(target.is_relative_to(ROOT) and target.exists())


if __name__ == "__main__":
    unittest.main()
