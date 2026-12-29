"""Regression tests for the study notebook. Run from course with python3 -B test_journal.py."""
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import course
import diagnostics


class Journal(unittest.TestCase):
    def setUp(self):
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        stack.enter_context(patch.object(course, "WORK", self.root / ".work"))
        stack.enter_context(patch.object(course, "lab"))
        stack.enter_context(contextlib.redirect_stdout(io.StringIO()))

    def write(self, unit, mode=None, **options):
        course.start(unit, **options)
        course.note(unit).write_text("".join(f"## {key}\n{key} {unit}\n" for key in course.FIELDS),
                                     encoding="utf-8")
        course.check(unit, mode)

    def test_forecast_before_disclosing_m07(self):
        reminder = course.ROUTE["m08"]["resume"]
        self.assertIn("прогноз", reminder)
        with contextlib.redirect_stdout(io.StringIO()) as output:
            course.doctor("m08")
        self.assertLess(output.getvalue().index(reminder), output.getvalue().index("start m08 --from-sample"))
        with contextlib.redirect_stdout(io.StringIO()) as output:
            self.write("m07", sample=True)
        self.assertLess(output.getvalue().index(reminder), output.getvalue().index("start m08"))
        with contextlib.redirect_stdout(io.StringIO()) as output:
            course.doctor("m08")
        self.assertLess(output.getvalue().index(reminder), output.getvalue().index("start m08"))
        self.assertNotIn("Передача m07", output.getvalue())
        self.assertFalse(course.note("m08").exists())
        for action in (course.inputs, course.start):
            with contextlib.redirect_stdout(io.StringIO()) as output:
                action("m08")
            self.assertLess(output.getvalue().index(reminder), output.getvalue().index("Передача m07"))

    def test_old_question_keeps_existing_record_and_receipt(self):
        with patch.dict(course.ROUTE["m17"], question="Заголовок прошлой версии"):
            course.start("m17", sample=True)
            path = course.note("m17")
            text = course.read(path)
            for key in course.FIELDS:
                text = text.replace(f"## {key}\n", f"## {key}\nМой текст\n")
            path.write_text(text, encoding="utf-8")
            course.check("m17", "mixed")
        receipt = course.current("m17")
        self.assertIsNotNone(receipt)
        self.assertNotIn(course.ROUTE["m17"]["question"], text)
        course.start("m17")
        self.assertEqual(course.read(path), text)
        self.assertEqual(course.current("m17"), receipt)

    def test_existing_mode_and_mode_switch(self):
        self.write("intro", "mixed")
        self.write("m01")
        course.check("intro")
        self.assertEqual(course.current("intro")["mode"], "mixed")
        self.assertEqual(course.current("m01")["mode"], "record")
        with contextlib.redirect_stdout(io.StringIO()) as output:
            course.check("intro", "live")
            course.inputs("m01")
        self.assertIn("mixed сменится на live", output.getvalue())
        self.assertIn("передача изменилась", output.getvalue())
        self.assertIsNone(course.current("m01"))

    def test_sample_to_personal_and_restoration(self):
        self.write("m01", sample=True)
        self.write("m02")
        self.assertIn("вход из m01", course.progress("m02"))
        self.write("intro", "mixed")
        course.start("m01")
        self.assertEqual(course.current("m01")["parent"], "sample")
        extra = course.note("m01").with_name("experiment.txt")
        extra.write_text("test", encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()) as output:
            course.inputs("m01")
            course.retry("m01", previous=True)
        self.assertIn("Передача intro", output.getvalue())
        self.assertIn("--restore", output.getvalue())
        saved, = (course.WORK / ".history" / "m01").iterdir()
        self.assertEqual(course.read(saved / extra.name), "test")
        self.assertEqual(course.saved_parent("m01"), "intro")
        self.assertIsNone(course.current("m02"))
        self.write("m01", "live")
        self.assertFalse(course.current("m01")["example"])
        course.retry("m01", restore=saved.name)
        self.assertTrue(course.current("m02")["example"])
        self.assertEqual(course.read(extra), "test")
        older, = (course.WORK / ".history" / "m01").iterdir()
        self.assertEqual(json.loads(course.read(older / "receipt.json"))["mode"], "live")

    def test_recovery_code_survives_damaged_active_note(self):
        self.write("m01", sample=True)
        course.retry("m01", sample=True)
        saved, = (course.WORK / ".history" / "m01").iterdir()
        course.note("m01").write_bytes(b"\xd0")
        with contextlib.redirect_stdout(io.StringIO()) as output:
            course.inputs("m01")
        self.assertIn("UTF-8", output.getvalue())
        self.assertIn(f"--restore {saved.name}", output.getvalue())
        course.retry("m01", restore=saved.name)
        self.assertTrue(course.current("m01")["example"])

    def test_samples_and_route_guide_match(self):
        guide = course.read(course.ROOT / "ROUTE.md")
        for unit, step in course.ROUTE.items():
            section = guide.split(f"\n## {unit}\n", 1)[1].split("\n## ", 1)[0]
            for key in ("entry", "handoff", "question", "resume"):
                self.assertIn(step[key], section, unit)
        with contextlib.redirect_stdout(io.StringIO()) as output:
            course.start("m06", sample=True)
        self.assertIn("units/m06/request.md", output.getvalue())
        self.assertNotIn("restore.py", output.getvalue())

    def test_explicit_m18_and_immediate_parent_have_different_meanings(self):
        self.write("m18", sample=True)
        self.write("u02", sample=True)
        with self.assertRaises(ValueError):
            course.retry("u02", previous=True)
        course.retry("u02", from_m18=True)
        self.assertEqual(course.saved_parent("u02"), "m18")
        self.write("u01")
        course.retry("u02", previous=True)
        self.assertEqual(course.saved_parent("u02"), "u01")

    def test_invalid_archive_or_unavailable_parent_preserves_everything(self):
        self.write("m01", sample=True)
        before = course.current("m01")
        for options in ({}, {"previous": True}, {"from_m18": True}, {"restore": "../other"},
                        {"restore": "f" * 12}, {"previous": True, "sample": True}):
            with self.assertRaises(ValueError):
                course.retry("m01", **options)
            self.assertEqual(course.current("m01"), before)
        self.assertFalse((course.WORK / ".history").exists())

    def test_rename_error_rolls_back(self):
        self.write("intro")
        before = course.current("intro")
        original = Path.rename

        def rename(path, dest):
            if path.name == "new":
                raise OSError("unavailable")
            return original(path, dest)

        with patch.object(Path, "rename", rename), self.assertRaises(OSError):
            course.retry("intro", previous=True)
        self.assertEqual(course.current("intro"), before)

    def test_all_steps_without_creating_a_notebook(self):
        mounts = self.root / "mounts"
        mounts.mkdir()
        with patch.object(diagnostics, "MOUNTS", mounts), patch.object(course, "IN_STUDY", True):
            course.doctor("intro")
            with self.assertRaisesRegex(ValueError, "init --module m11"):
                course.doctor("m11")
            (mounts / "harness.yaml").write_text("services:\n  harness:\n", encoding="utf-8")
            course.doctor("m11")
            with self.assertRaisesRegex(ValueError, "init --module m17"):
                course.doctor("m17")
            (mounts / "evals.yaml").write_text("services:\n  eval-platform:\n", encoding="utf-8")
            for unit in course.UNITS:
                course.doctor(unit)
        self.assertFalse(course.WORK.exists())
        course.lab.assert_not_called()


if __name__ == "__main__":
    unittest.main()
