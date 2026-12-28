"""Проверки правил без сети и процессов Spring. Полный прогон описан в README."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

if __package__:
    from . import guard, rollout
else:
    import guard
    import rollout


BASE, HEAD, POLICY = "a" * 40, "b" * 40, "c" * 40


def decision():
    item = dict(path=guard.CONTROLLER, method="list()", before="LOW", after="LOW",
                risk="LOW", route="auto", reason="low")
    return dict(base=BASE, head=HEAD, route="auto", changes=[item], reasons=["low"])


def validate(report, contract="B1"):
    return guard.validate(report, BASE, HEAD, POLICY, contract)


class GuardTest(unittest.TestCase):
    def test_agreed_contract(self):
        self.assertEqual(len(guard.approved_spec()), 64)
        self.assertEqual(validate(decision())["route"], "auto")

    def test_block_cannot_be_approved_and_manual_beats_auto(self):
        report = decision()
        report["changes"].append(dict(route="manual", reason="other"))
        report["reasons"].append("other")
        with self.assertRaises(ValueError):
            validate(report)
        report["route"] = "manual"
        self.assertEqual(validate(report)["route"], "manual")
        report["changes"][1]["route"] = report["route"] = "block"
        with self.assertRaises(ValueError):
            validate(report)

    def test_rejects_bad_inputs(self):
        for bad in [dict(base=HEAD), dict(head=BASE), dict(route="release"),
                    dict(changes=[]), dict(reasons=[])]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                validate({**decision(), **bad})
        with self.assertRaises(ValueError):
            validate(decision(), "B2")

    def test_auto_requires_both_labels(self):
        for key in ["before", "after", "risk", "path"]:
            report = decision()
            report["changes"][0][key] = "HIGH"
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate(report)

    def test_artifact_mismatch_stops_before_execution(self):
        with TemporaryDirectory() as work, patch.object(rollout.subprocess, "Popen") as run:
            file = Path(work) / "app.jar"
            file.write_bytes(b"unexpected")
            with self.assertRaises(ValueError), rollout.serve("stage", file, "0" * 64):
                self.fail("JAR admitted")
            run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
