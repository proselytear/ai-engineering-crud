"""Контроль PUT на исходном наборе и после добавления проверки API в A."""
import unittest

from delivery.testing import control


class BodyControl(unittest.TestCase):
    def test_optional_api_probe_becomes_required_when_present(self):
        baseline = {control.UNIT_BODY: "body после PUT ==> expected: <  строка  > but was: <строка>",
                    control.PROPERTY_BODY: "expected: < > but was: <>"}
        extended = {**baseline, control.API_BODY: 'JSON path "$.body" expected:<  update > but was:<update>'}
        for failures in (baseline, extended):
            control.verify_control(set(failures), set(failures), failures)
        for executed, failed in ((set(baseline), baseline),
                                 (set(extended), baseline),
                                 (set(extended), {**extended, control.API_BODY: "wrong title"}),
                                 (set(extended), {**extended, ("NotesApiTest", "other"): "500"})):
            with self.subTest(failed=failed), self.assertRaises(SystemExit):
                control.verify_control(set(extended), executed, failed)
