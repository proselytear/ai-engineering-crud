"""Интеграционные проверки двух снимков Git с настоящим javac."""
from tempfile import TemporaryDirectory
import unittest

if __package__:
    from .demo import CONTROLLER, HIGH, LABEL, LOW, SOURCE, Sample, edit, evaluate, examples, low
else:
    from demo import CONTROLLER, HIGH, LABEL, LOW, SOURCE, Sample, edit, evaluate, examples, low


class RouteTest(unittest.TestCase):
    def test_examples(self):
        for name, before, after, expected in examples():
            with self.subTest(name=name):
                report = evaluate(before, after)
                self.assertEqual(report["route"], expected, report)
                self.assertTrue(report["reasons"])
                self.assertNotEqual(report["base"], report["head"])
                methods = [c for c in report["changes"] if "method" in c]
                if name == "MIXED":
                    self.assertEqual([c["risk"] for c in methods], ["LOW", "HIGH"])
                if name == "DOWNGRADE":
                    self.assertEqual(methods[0]["before"], "HIGH")
                    self.assertEqual(methods[0]["after"], "LOW")
                    self.assertEqual(methods[0]["risk"], "HIGH")

    def test_uses_committed_blobs_without_checking_out_candidate(self):
        with TemporaryDirectory() as work:
            repo = Sample(work)
            base = repo.snapshot(SOURCE)
            head = repo.snapshot(low(SOURCE), base)
            file = repo.path / CONTROLLER
            file.write_text("invalid Java", encoding="utf-8")
            report = repo.run(base, head)
            self.assertEqual((report["base"], report["head"]), (base, head))
            self.assertEqual(report["route"], "auto", report)
            self.assertEqual(file.read_text(encoding="utf-8"), "invalid Java")

    def test_missing_non_ancestor_empty_or_symbolic_revision(self):
        with TemporaryDirectory() as work:
            repo = Sample(work)
            base = repo.snapshot(SOURCE)
            head = repo.snapshot(low(SOURCE), base)
            for pair in [(base, base), ("0" * 40, head), (base, "0" * 40),
                         ("main", head), (base[:7], head), (head, base)]:
                with self.subTest(pair=pair):
                    self.assertEqual(repo.run(*pair)["route"], "block")

    def test_policy_paths(self):
        for path in [LABEL, ".github/workflows/release.yml", ".harness/project.json",
                     "course/notes_demo/specs/B1.md", "course/notes_demo/decisions.json", "course/delivery/risk/route.py",
                     "course/delivery/agents/task.md", "course/delivery/governance/rule.json",
                     "course/delivery/testing/control.py"]:
            with self.subTest(path=path):
                report = evaluate(SOURCE, SOURCE, {path: "changed"})
                self.assertEqual(report["route"], "block", report)

    def test_unknown_file_beats_low(self):
        path = "another file\nwith a newline.txt"
        report = evaluate(SOURCE, low(SOURCE), {path: "other"})
        self.assertEqual(report["route"], "manual", report)
        self.assertIn(path, [c["path"] for c in report["changes"]])

    def test_mode_change_is_not_auto(self):
        with TemporaryDirectory() as work:
            repo = Sample(work)
            base = repo.snapshot(SOURCE)
            repo.git("update-index", "--chmod=+x", CONTROLLER)
            head = repo.git("commit-tree", repo.git("write-tree"), "-p", base, "-m", "Mode")
            self.assertEqual(repo.run(base, head)["route"], "block")

    def test_policy_beats_high_and_unknown(self):
        report = evaluate(SOURCE, edit(SOURCE, LOW, HIGH),
                          {"course/delivery/risk/route.py": "changed", "extra.txt": "more"})
        self.assertEqual(report["route"], "block", report)
        self.assertEqual({c["route"] for c in report["changes"]}, {"block", "manual"})

    def test_outside_body_beats_low(self):
        after = edit(low(SOURCE), "AtomicLong(1)", "AtomicLong(2)")
        report = evaluate(SOURCE, after)
        self.assertEqual(report["route"], "manual", report)
        self.assertEqual({c["route"] for c in report["changes"]}, {"auto", "manual"})

    def test_new_label_cannot_approve_itself(self):
        report = evaluate(edit(SOURCE, LOW, ""), low(SOURCE))
        self.assertEqual(report["route"], "manual", report)

    def test_string_and_comment_do_not_set_risk(self):
        source = edit(SOURCE, LOW, "    // " + LOW)
        after = edit(source, "return List.copyOf", 'String s = "@ChangeRisk(ChangeRisk.Level.LOW)"; return List.copyOf')
        report = evaluate(source, after)
        self.assertEqual(report["route"], "manual", report)
        self.assertEqual(report["changes"][0]["after"], "UNKNOWN")

    def test_two_overloads_on_one_line(self):
        source = ("package notes; class NotesController { "
                  "@ChangeRisk(ChangeRisk.Level.LOW) int f(){return 1;} "
                  "@ChangeRisk(ChangeRisk.Level.HIGH) int f(long n){return 2;} }")
        report = evaluate(source, edit(source, "return 2;", "return 3;"))
        self.assertEqual(report["route"], "manual", report)
        self.assertEqual([c["method"] for c in report["changes"]], ["f(long)"])

    def test_local_class_cannot_hide_a_method(self):
        after = edit(SOURCE, "return List.copyOf", "class Local { void run(){} } return List.copyOf")
        report = evaluate(SOURCE, after)
        self.assertEqual(report["route"], "manual", report)

    def test_rename_keeps_evidence_from_both_sides(self):
        after = edit(SOURCE, "void delete(", "void remove(")
        report = evaluate(SOURCE, after)
        self.assertEqual(report["route"], "manual", report)
        self.assertEqual([(c["before"], c["after"]) for c in report["changes"] if "method" in c],
                         [("HIGH", "ABSENT"), ("ABSENT", "HIGH")])

    def test_malformed_java_is_blocked_on_either_side(self):
        bad = edit(SOURCE, "return List.copyOf", "return = List.copyOf")
        for before, after in [(SOURCE, bad), (bad, SOURCE)]:
            report = evaluate(before, after)
            self.assertEqual(report["route"], "block", report)


if __name__ == "__main__":
    unittest.main()
