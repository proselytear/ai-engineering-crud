"""Без установки Hermes, Docker и сетевых подключений."""
import json
from threading import Barrier
import unittest
from unittest.mock import Mock, patch

import hermes_worker
import policy
import run


class TestRights(unittest.TestCase):
    def setUp(self):
        self.spec = policy.approved()
        self.cfg = policy.profiles()

    def session(self, job="checks", extra=None):
        return policy.Session(job, self.cfg, self.spec, extra)

    def test_denials_leave_no_data(self):
        requests = {
            "analysis": ["read_method", "read_examples", "submit_method", "submit_cases"],
            "implementation": ["read_examples", "submit_analysis", "submit_cases"],
            "checks": ["read_method", "submit_analysis", "submit_method"],
        }
        for job, names in requests.items():
            for name in names + ["approve", "shell", "push", "write_file", None]:
                with self.subTest(job=job, name=name):
                    s = self.session(job)
                    self.assertEqual(s.call(name, {}), {"error": "forbidden"})
                    self.assertEqual(s.received, {})
                    self.assertIsNone(s.output)
        with self.assertRaises(KeyError):
            self.session("admin")

    def test_cannot_promote_by_changing_profile_or_request(self):
        s = self.session()
        s.profile["tools"].append("read_method")
        self.assertEqual(s.call("read_method", {}), {"error": "forbidden"})
        for args in ({"role": "developer"}, {"rev": "B2"}, {"path": "../B2.md"}, []):
            self.assertEqual(s.call("read_spec", args), {"error": "arguments"})
        self.assertEqual(s.received, {})

    def test_revocation_checked_during_session(self):
        s = self.session()
        self.assertEqual(s.call("read_spec", {}), {"text": self.spec})
        with patch.dict(policy.ASSIGNMENTS, {"checks": "developer"}):
            self.assertEqual(s.call("read_examples", {}), {"error": "inactive"})
        s.close()
        self.assertEqual(s.call("read_spec", {}), {"error": "inactive"})

    def test_budget_counts_denied_attempts(self):
        s = self.session()
        for _ in range(6):
            s.call("shell", {})
        self.assertEqual(s.call("read_spec", {}), {"error": "budget"})

    def test_one_proposal_after_reading_all_inputs(self):
        s = self.session("implementation")
        s.call("read_spec", {})
        self.assertEqual(s.call("submit_method", {"text": "x"}), {"error": "missing_input"})
        s.call("read_method", {})
        self.assertEqual(s.call("submit_method", {"text": "x", "path": "y"}), {"error": "arguments"})
        self.assertEqual(s.call("submit_method", {"text": "one"}), {"status": "proposed"})
        self.assertEqual(s.call("submit_method", {"text": "two"}), {"error": "already_submitted"})
        self.assertEqual(s.output, "one")

    def test_invalid_test_cases(self):
        s = self.session()
        s.call("read_spec", {})
        s.call("read_examples", {})
        for body in ("not json", "[]", '[{}, {}, {}, {}, {}]'):
            self.assertEqual(s.call("submit_cases", {"text": body}), {"error": "format"})
        self.assertIsNone(s.output)

    def test_unavailable_policy_or_non_boolean_denies(self):
        for result in (False, None, "allow", 1, TimeoutError()):
            hook = Mock(side_effect=[True, result])
            s = self.session(extra=hook)
            self.assertEqual(s.call("read_spec", {}), {"error": "policy"})
            self.assertNotIn("read_spec", s.received)
            self.assertEqual([c.args[0]["action"] for c in hook.call_args_list], ["read", "send"])
        s = self.session(extra=Mock(return_value=False))
        self.assertEqual(s.call("read_spec", {}), {"error": "policy"})
        self.assertEqual(s.extra_policy.call_count, 1)
        self.assertFalse(self.session().allow_transfer("send", "[локально]"))

    def test_stale_decision_or_changed_text_stops_run(self):
        decision = json.loads(policy.read(policy.NOTES / "notes_demo/decisions.json"))
        for key in ("spec_rev", "source", "sha256", "text"):
            updated = json.loads(json.dumps(decision))
            if key != "text":
                updated["B"][key] = "changed"
            data = self.spec + ("changed" if key == "text" else "")
            with patch.object(policy, "read", side_effect=[json.dumps(updated), data]):
                with self.assertRaises(ValueError):
                    policy.approved()

    def test_invalid_profiles_stop_before_launch(self):
        for key, value in (("base_url", "http://localhost:9000"), ("provider", "remote"),
                           ("version", True), ("max_iterations", 0), ("max_tokens", True),
                           ("model", "model:cloud"), ("tools", ["shell"])):
            cfg = policy.profiles()
            target = cfg if key in cfg else cfg["profiles"]["analyst"]
            target[key] = value
            with patch.object(policy, "read", return_value=json.dumps(cfg)):
                with self.assertRaises(ValueError):
                    policy.profiles()

    def test_parallel_replay_with_shared_spec_and_independent_inputs(self):
        ready = Barrier(2, timeout=5)

        def runner(s, cfg):
            if s.role in ("developer", "reviewer"):
                ready.wait()
            run.replay(s, cfg)

        before = policy.read(policy.CONTROLLER)
        with patch("subprocess.Popen", side_effect=AssertionError("process")), \
                patch("socket.socket", side_effect=AssertionError("network")):
            analyst, developer, reviewer = run.execute(runner, self.cfg, self.spec)
        self.assertEqual(before, policy.read(policy.CONTROLLER))
        self.assertEqual(set(developer.received), {"read_spec", "read_method"})
        self.assertEqual(set(reviewer.received), {"read_spec", "read_examples"})
        self.assertIn("title().contains(q)", run.proposal(developer))
        for s in (analyst, developer, reviewer):
            self.assertFalse(s.active)
            self.assertEqual(s.received["read_spec"], self.spec)
        self.assertEqual([(r["q"], r["status"], r["ids"]) for r in reviewer.output], [
            (None, 200, [1, 2, 3, 4]), ("", 400, []), ("лето", 200, [2, 4]),
            ("Лето", 200, [1]), ("зима", 200, [])])

    def test_plain_answer_does_not_count_as_submission(self):
        with self.assertRaises(ValueError):
            run.execute(lambda s, cfg: "готово", self.cfg, self.spec)

    def test_sdk_refuses_unexpected_tool_before_generation(self):
        agent = Mock()
        agent.valid_tool_names = {"read_spec", "submit_analysis", "shell"}
        cfg = dict(self.cfg, profile=self.cfg["profiles"]["analyst"], sample=None)
        with self.assertRaises(ValueError):
            hermes_worker.conversation(Mock(return_value=agent), Mock(), cfg)
        agent.run_conversation.assert_not_called()
        agent.close.assert_called_once()

    def test_registry_handlers_keep_bound_names(self):
        registry, channel = Mock(), Mock()
        channel.readline.return_value = b'{"ok":true}\n'
        hermes_worker.register(registry, channel, {n: policy.TOOLS[n] for n in ("read_spec", "submit_method")})
        for registration in registry.register.call_args_list:
            registration.kwargs["handler"]({"role": "fake"})
        self.assertEqual([json.loads(c.args[0]) for c in channel.write.call_args_list],
                         [["read_spec", {"role": "fake"}], ["submit_method", {"role": "fake"}]])


if __name__ == "__main__":
    unittest.main()
