"""Проверка решений и границ адаптеров без локальных сервисов."""
from datetime import datetime, timedelta, timezone
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, Mock

from . import route_adapters as adapters
from . import route_policy as rules
from . import routing


class PolicyTest(unittest.TestCase):
    def setUp(self):
        mocked = patch.object(routing, "commit", return_value="a" * 40)
        mocked.start()
        self.addCleanup(mocked.stop)

    def test_matrix_has_no_network_and_stays_within_budget(self):
        trace_ids = set()
        with patch.object(adapters, "generate", side_effect=AssertionError) as generate:
            for case in rules.CASES:
                for strategy in rules.STRATEGIES:
                    with self.subTest(case=case, strategy=strategy):
                        row = routing.run(case, strategy)
                        trace_ids.add(row["trace_id"])
                        self.assertEqual(row["sends"], len(row["attempts"]))
                        self.assertLessEqual(row["sends"], 3)
                        self.assertEqual(row["cost"], sum(x["cost"] for x in row["attempts"]))
                        self.assertLessEqual(row["cost"], row["budget"])
                        self.assertFalse(row["task_closed"])
                        self.assertNotIn("body", json.dumps(row))
            generate.assert_not_called()
        self.assertEqual(len(trace_ids), 70)

    def test_stop_before_source(self):
        with patch.object(routing, "read_spec") as read:
            for case, reason in {"revision": "wrong_revision", "forbidden": "send_policy",
                                 "budget": "budget", "stale": "stale_assignment"}.items():
                row = routing.run(case, "cascade")
                self.assertEqual((row["reason"], row["sends"]), (reason, 0))
            read.assert_not_called()

    def test_mutated_source(self):
        with patch.object(routing, "read_spec", return_value="Draft"):
            row = routing.run("case", "strong")
        self.assertEqual((row["reason"], row["sends"]), ("source_mismatch", 0))

    def test_cascade_and_limits(self):
        row = routing.run("timeout", "cascade")
        self.assertEqual([x["model"] for x in row["attempts"]], ["cheap", "cheap", "strong"])
        self.assertEqual(row["result"], {"http": 200, "ids": [1]})
        self.assertEqual(row["cost"], 5)
        limits = rules.policy()
        with patch.object(rules, "policy", return_value=limits):
            limits["budget"] = 4
            row = routing.run("case", "cascade")
            self.assertEqual((row["reason"], row["sends"]), ("budget", 1))
            self.assertEqual(row["acceptance_decision"], "hold")
            limits["max_attempts"] = 1
            self.assertEqual(routing.run("timeout", "cascade")["reason"], "attempt_limit")
            limits["executors"]["worker"] = []
            self.assertEqual(routing.run("case", "delegate")["reason"], "send_policy")

    def test_semantic_classifier_and_affordability(self):
        p = rules.policy()
        self.assertEqual(rules.choose(p, rules.Request(), "semantic", 4), "strong")
        self.assertEqual(rules.choose(p, rules.Request(q=""), "semantic", 4), "cheap")
        self.assertEqual(rules.choose(p, rules.Request(), "adaptive", 3), "cheap")
        self.assertEqual(rules.choose(p, rules.Request(), "adaptive", 4), "strong")

    def test_unknown_does_not_dispatch_twice(self):
        with patch.object(adapters, "ollama", side_effect=TimeoutError("secret")) as model:
            row = routing.run("case", "cascade", backend="ollama")
        self.assertEqual(row["reason"], "unknown_outcome")
        self.assertEqual(model.call_count, 1)
        self.assertNotIn("secret", json.dumps(row))

    def test_live_paths_do_not_simulate(self):
        with patch.object(adapters, "ollama", side_effect=['{"http":200,"ids":[1,2]}',
                                                           '{"http":200,"ids":[1]}']) as model:
            row = routing.run("case", "cascade", backend="ollama", memory="replay")
        self.assertEqual(row["status"], "ok")
        self.assertEqual(row["memory_revision"], "replay:A-pair")
        self.assertEqual(model.call_count, 2)
        self.assertIn("A-pair", model.call_args_list[0].args[0]["text"])
        self.assertIn("Повторно", model.call_args_list[1].args[0]["text"])
        self.assertNotIn('"title"', json.dumps(row))
        with self.assertRaises(ValueError):
            routing.run("unknown", "delegate", backend="ollama")
        with self.assertRaises(ValueError):
            routing.run("case", "delegate", backend="hermes", memory="replay", task="lab-abc")

    def test_memory_progress_is_not_an_extra_json_line(self):
        from units.m15.adapter import experiment
        def noisy_bank(*, live_bank):
            self.assertTrue(live_bank)
            print("starting")
            return experiment()

        out, err = StringIO(), StringIO()
        with patch("units.m15.adapter.experiment", side_effect=noisy_bank), \
                patch.object(adapters, "ollama", return_value='{"http":200,"ids":[1]}'), \
                redirect_stdout(out), redirect_stderr(err):
            row = routing.run("case", "strong", backend="ollama", memory="hindsight")
        self.assertEqual((row["status"], out.getvalue()), ("ok", ""))
        self.assertIn("starting", err.getvalue())

    def test_hermes_allows_one_proposal_after_read(self):
        access = Mock(return_value=True)
        s = adapters.HermesSession("spec", "example", "goal", access)
        payload = {"text": '{"http":200,"ids":[1]}'}
        self.assertIn("error", s.call("submit_prediction", payload))
        self.assertEqual(s.call("read_spec", {}), {"text": "spec"})
        self.assertEqual(s.call("submit_prediction", payload)["status"], "proposed")
        self.assertIn("error", s.call("submit_prediction", payload))
        t = adapters.HermesSession("spec", "example", "goal", access)
        self.assertIn("error", t.call("read_spec", {"path": "B2"}))
        access.return_value = False
        self.assertIn("error", t.call("read_spec", {}))

    def test_reject_invalid_outputs(self):
        for text in ('{"http":200,"ids":[true]}', '{"http":400,"ids":[],"data":9}',
                     '{"http":200,"ids":[5]}', 'bad', "[]"):
            self.assertIsNone(adapters.parse(text))

    def test_explicit_blank_task_fails_before_read_or_dispatch(self):
        for value in ("", "  ", "\t", False):
            with self.subTest(value=value), patch.object(routing, "read_spec") as read, \
                    patch.object(adapters, "board_show") as board, \
                    patch.object(adapters, "generate") as send:
                with self.assertRaises(ValueError):
                    routing.run("case", "delegate", backend="hermes", task=value)
                read.assert_not_called()
                board.assert_not_called()
                send.assert_not_called()

    def test_cli_blank_task_never_falls_back_to_local_example(self):
        base = ["notes_demo.routing", "--case", "case", "--strategy", "delegate"]
        for flag in (["--task", ""], ["--task="], ["--task", " "]):
            out = StringIO()
            args = base + flag + ["--journal", ".course/routes.jsonl"]
            with self.subTest(flag=flag), patch.object(routing.sys, "argv", args), \
                    patch.object(routing, "append_journal") as append, redirect_stdout(out):
                self.assertEqual(routing.main(), 1)
                self.assertEqual(json.loads(out.getvalue()),
                                 {"status": "error", "reason": "preflight_error"})
                append.assert_not_called()
        out = StringIO()
        with patch.object(routing.sys, "argv", base), redirect_stdout(out):
            self.assertEqual(routing.main(), 0)
        self.assertEqual(json.loads(out.getvalue())["beads_task_id"], "local-B1")

    def test_real_task_source_is_checked_again(self):
        now = datetime.now(timezone.utc)
        record = {"id": "lab-abc", "title": "B-review", "description": "B1 T021 feature_trace_id=B",
                  "status": "in_progress", "assignee": "reader", "revision": 4,
                  "dependencies": [{"id": "lab-def", "title": "B-write", "status": "closed",
                                    "dependency_type": "blocks"}], "updated_at": now.isoformat(),
                  "lease_expires_at": (now + timedelta(minutes=5)).isoformat()}
        for k, v in (("id", "lab-other"), ("assignee", "other"), ("status", "closed"),
                     ("dependencies", []), ("lease_expires_at", now.isoformat())):
            self.assertFalse(adapters.valid_assignment({**record, k: v}, "lab-abc"))
        with patch.object(adapters, "board_show", side_effect=[record] * 3 + [{**record, "revision": 5}]):
            row = routing.run("case", "cascade", task="lab-abc")
        self.assertEqual((row["reason"], row["sends"]), ("stale_assignment", 1))
        self.assertEqual(row["acceptance_decision"], "hold")

    def test_no_journal_escape(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(adapters, "NOTES", Path(folder)):
            routing.append_journal(".work/routes.jsonl", "{}")
            routing.append_journal(".work/routes.jsonl", "{}")
            self.assertEqual((Path(folder) / ".work/routes.jsonl").read_text(), "{}\n{}\n")
            for path in ("README.md", "../routes.jsonl", "/tmp/routes.jsonl", ".work/key.md"):
                with self.assertRaises(ValueError):
                    routing.append_journal(path, "{}")


if __name__ == "__main__":
    unittest.main()
