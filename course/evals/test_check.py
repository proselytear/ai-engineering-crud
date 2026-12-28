from copy import deepcopy
import unittest

import check


class Evaluation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.case = check.CASES[1]
        cls.notes = check.PROJECT / "course"
        cls.actual = check.execute(cls.notes, cls.case)

    def test_all_cases(self):
        seen = set()
        for case in check.CASES:
            with self.subTest(case=case.name):
                check.validate(case, *check.execute(self.notes, case), seen)

    def test_duplicate_run(self):
        seen = set()
        check.validate(self.case, *self.actual, seen)
        with self.assertRaisesRegex(check.Mismatch, "identity"):
            check.validate(self.case, *self.actual, seen)

    def test_log_cannot_change_report(self):
        for index, key, value in (
            (2, "allowed", False), (2, "allowed", 1), (2, "action", "send"),
            (3, "feature_trace_id", "A"), (4, "sha256", "a" * 64),
            (5, "elapsed_us", -1), (6, "prompt", "test"), (6, "span_id", "0" * 16),
            (-1, "sends", 2), (-1, "trace_id", "0" * 32),
        ):
            with self.subTest(field=key):
                code, result, rows = deepcopy(self.actual)
                rows[index][key] = value
                with self.assertRaises(check.Mismatch):
                    check.validate(self.case, code, result, rows, set())

    def test_silent_log_truncation(self):
        code, result, rows = self.actual
        with self.assertRaisesRegex(check.Mismatch, "event_count"):
            check.validate(self.case, code, result, rows[:-1], set())

    def test_source_and_outgoing_request_have_distinct_locations(self):
        for line, phase in ((5, "read_finished"), (7, "send_started")):
            code, result, rows = deepcopy(self.actual)
            rows[line-1]["sha256"] = "0" * 64
            with self.assertRaises(check.Mismatch) as failure:
                check.validate(self.case, code, result, rows, set())
            self.assertEqual(str(failure.exception), f"line[{line}].{phase}.sha256")

    def test_foreign_event_is_not_echoed_in_diagnostics(self):
        code, result, rows = deepcopy(self.actual)
        rows[4]["event"] = "private content"
        with self.assertRaises(check.Mismatch) as failure:
            check.validate(self.case, code, result, rows, set())
        self.assertEqual(str(failure.exception), "line[5].read_finished.event")

    def test_denial_cannot_be_followed_by_send(self):
        case = next(c for c in check.CASES if c.name == "deny-send")
        code, result, rows = check.execute(self.notes, case)
        rows.insert(-1, self.actual[2][-3])
        with self.assertRaisesRegex(check.Mismatch, "event_count"):
            check.validate(case, code, result, rows, set())

    def test_draft_cannot_reuse_successful_response(self):
        outcome = check.negative_capture(self.notes)
        self.assertEqual(outcome[0], 0)
        self.assertEqual(outcome[1]["sends"], 1)
        with self.assertRaisesRegex(check.Mismatch, "exit_code"):
            check.validate(check.DRAFT, *outcome, set())


if __name__ == "__main__":
    unittest.main()
