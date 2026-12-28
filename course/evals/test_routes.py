"""Общий контракт для семи стратегий и проверки самого оценщика."""
from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
import json
import unittest
from unittest.mock import patch

from eval_io import PROJECT, Mismatch, parse
import route_oracle as oracle
import routes


class Routing(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.versions = routes.preflight(PROJECT)
        cls.commit = cls.versions["project"]["commit"]
        cls.captures = {pair: routes.execute(PROJECT, pair) for pair in oracle.PAIRS}
        if routes.preflight(PROJECT) != cls.versions:
            raise Mismatch("version_changed")
        cls.rows = {k: v[1] for k, v in cls.captures.items()}

    def test_all_pairs_have_unique_ids_and_expected_outcomes(self):
        self.assertEqual(len(self.rows), 70)
        seen = set()
        for pair, (code, row) in self.captures.items():
            with self.subTest(pair=pair):
                oracle.validate(pair, code, row, self.commit, seen)

    def test_wrong_version_code_or_task_is_rejected(self):
        pair = "strong", "case"
        code, row = self.captures[pair]
        for field, value in (("beads_task_id", "another"), ("feature_trace_id", "C"),
                             ("workspace_id", "elsewhere"), ("spec_revision", "B2"),
                             ("git_commit", "f" * 40), ("strategy", "delegate"),
                             ("task_closed", 0), ("trace_id", "0" * 32),
                             ("assigned_executor", "worker"), ("mode", "hermes")):
            with self.subTest(field=field), self.assertRaises(Mismatch):
                oracle.validate(pair, code, dict(row, **{field: value}), self.commit, set())
        with self.assertRaisesRegex(Mismatch, "exit_code"):
            oracle.validate(pair, 2, row, self.commit, set())
        with self.assertRaisesRegex(Mismatch, "row.case"):
            oracle.validate(("strong", "empty"), code, row, self.commit, set())

    def test_repeated_id(self):
        pair = "strong", "case"
        seen = set()
        oracle.validate(pair, *self.captures[pair], self.commit, seen)
        with self.assertRaisesRegex(Mismatch, "run_id"):
            oracle.validate(pair, *self.captures[pair], self.commit, seen)

    def test_records_are_strict_and_do_not_echo_unknown_fields(self):
        pair = "strong", "case"
        code, row = self.captures[pair]
        for result in ({"http": 200, "ids": [True]}, {"http": 200.0, "ids": [1]},
                       {"http": 200, "ids": [1], "private": "do not print"}):
            with self.subTest(result=result), self.assertRaises(Mismatch) as failure:
                oracle.validate(pair, code, dict(row, result=result), self.commit, set())
            self.assertNotIn("private", str(failure.exception))
            self.assertNotIn("do not print", str(failure.exception))
        with self.assertRaisesRegex(Mismatch, "duplicate_field"):
            parse('{"attempts":[{"cost":1,"cost":2}]}')
        for key in ("memory_revision", "attempts", "task_closed"):
            altered = dict(row)
            del altered[key]
            with self.subTest(key=key), self.assertRaises(Mismatch):
                oracle.validate(pair, code, altered, self.commit, set())

    def test_crossed_attempts_and_bill_are_rejected(self):
        pair = "cascade", "timeout"
        code, row = self.captures[pair]
        first, second, third = row["attempts"]
        for field, value in (("dispatch_id", first["dispatch_id"]),
                             ("agent_session_id", second["agent_session_id"]),
                             ("cost", 0), ("provider", "external"), ("index", 1),
                             ("executor", "worker"), ("tool", "other"),
                             ("started_us", -1), ("duration_us", True)):
            altered = [first, second, dict(third, **{field: value})]
            with self.subTest(field=field), self.assertRaises(Mismatch):
                oracle.validate(pair, code, dict(row, attempts=altered), self.commit, set())
        for field in ("dispatch_id", "agent_session_id"):
            with self.subTest(field=field), self.assertRaises(Mismatch):
                oracle.validate(pair, code, dict(row, **{field: first[field]}), self.commit, set())
        overlap = [dict(first, duration_us=second["started_us"] + 1), second, third]
        with self.assertRaisesRegex(Mismatch, "started_us"):
            oracle.validate(pair, code, dict(row, attempts=overlap), self.commit, set())

    def test_suite_detects_every_control_without_altering_originals(self):
        unchanged = deepcopy(self.rows)
        results = list(oracle.controls(self.rows, self.commit))
        self.assertEqual(len({result["control"] for result in results}), 18)
        self.assertEqual([x for x in results if not x["passed"]], [])
        self.assertEqual(self.rows, unchanged)

    def test_aggregate_charges_unknown_and_rejected_attempts(self):
        summary = oracle.summarize(self.rows)
        self.assertEqual(summary["cascade"], dict(scenarios=10, accepted=5, rejected=0, held=5,
                         attempts=10, total_points=17, points_per_accepted=3.4))
        self.assertEqual(summary["strong"]["total_points"], 21)
        self.assertEqual(summary["cheap"]["accepted"], 3)
        rows = {k: dict(v, acceptance_decision="hold") for k, v in self.rows.items()}
        self.assertIsNone(oracle.summarize(rows)["strong"]["points_per_accepted"])
        del rows["cheap", "unknown"]
        with self.assertRaisesRegex(Mismatch, "incomplete_matrix"):
            oracle.summarize(rows)

    def test_one_broken_result_blocks_comparison(self):
        def replay(root, pair):
            code, record = self.captures[pair]
            if pair == ("rules", "case"):
                return code, dict(record, prompt="never echo")
            return code, record

        with patch.object(routes, "execute", replay), patch.object(routes, "preflight",
                     return_value=self.versions), redirect_stdout(StringIO()) as output:
            result, code = routes.evaluate(PROJECT, self.versions, True)
        self.assertEqual((code, result["passed"]), (1, 69))
        self.assertNotIn("summary", result)
        self.assertNotIn("negative_controls", result)
        self.assertNotIn("never echo", json.dumps(result) + output.getvalue())


if __name__ == "__main__":
    unittest.main()
