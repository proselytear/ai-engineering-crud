import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "course"))
from notes_demo.routing import run
from .routes import measurements, packets


class RouteSignalsTest(unittest.TestCase):
    def setUp(self):
        stub = patch("notes_demo.routing.commit", return_value="b" * 40)
        stub.start()
        self.addCleanup(stub.stop)

    def samples(self, row, duration_ns=None, cpu_ns=None):
        samples = {}
        for gauge in measurements(row, 10**18, duration_ns, cpu_ns):
            samples[gauge["name"].removeprefix("notes_route_")] = values = {}
            for point in gauge["gauge"]["dataPoints"]:
                labels = {a["key"]: a["value"]["stringValue"] for a in point["attributes"]}
                self.assertEqual(labels["strategy"], row["strategy"])
                self.assertEqual(labels["mode"], row["mode"])
                self.assertLessEqual(set(labels), {"strategy", "mode", "status", "model"})
                key = labels.get("model", "all")
                self.assertNotIn(key, values)
                values[key] = point["asDouble"]
        return samples

    def test_denial_still_counts_as_a_run(self):
        samples = self.samples(run("forbidden", "cascade"))
        self.assertEqual(samples["run_count"], {"all": 1})
        for key in ("accepted", "attempts", "points", "escalated"):
            self.assertEqual(samples[key], {"all": 0})
        for key in ("model_attempts", "model_seconds", "duration_seconds", "cpu_seconds"):
            self.assertNotIn(key, samples)

    def test_retries_and_fallback_are_not_escalations(self):
        for case in ("timeout", "unavailable", "unknown", "no_q"):
            with self.subTest(case=case):
                samples = self.samples(run(case, "strong"))
                self.assertEqual(samples["escalated"], {"all": 0})
        self.assertEqual(self.samples(run("unavailable", "cascade"))["escalated"], {"all": 0})
        samples = self.samples(run("timeout", "cascade"))
        self.assertEqual(samples["escalated"], {"all": 1})
        self.assertEqual(samples["model_attempts"], {"cheap": 2, "strong": 1})
        self.assertEqual(samples["attempts"], {"all": 3})

    def test_measured_times_and_model_buckets(self):
        row = run("case", "cascade")
        for a in row["attempts"]:
            a.update(model="unregistered:1", duration_us=120)
        samples = self.samples(row, 250_000_000, 30_000_000)
        self.assertEqual(samples["duration_seconds"], {"all": .25})
        self.assertEqual(samples["cpu_seconds"], {"all": .03})
        self.assertEqual(samples["model_attempts"], {"other": 2})
        self.assertEqual(samples["model_seconds"], {"other": .00024})
        self.assertEqual(samples["accepted"], {"all": 1})
        self.assertEqual(samples["points"], {"all": 5})

    def test_trace_and_metrics(self):
        for case in ("case", "revision", "unknown"):
            with self.subTest(case=case):
                row = run(case, "cascade")
                row["result"] = {"private": "not for export"}
                data = packets(row, 10**18)
                self.assertNotIn("not for export", json.dumps(data))
                spans = data["traces"]["resourceSpans"][0]["scopeSpans"][0]["spans"]
                self.assertEqual(len(spans), row["sends"] + 1)
                self.assertTrue(all(x["traceId"] == row["trace_id"] for x in spans))
                self.assertTrue(all(x["parentSpanId"] == spans[0]["spanId"] for x in spans[1:]))
                self.assertIn(row["run_id"], json.dumps(data["logs"]))
                self.assertNotIn(row["run_id"], json.dumps(data["metrics"]))
                self.assertNotIn("feature_trace_id", json.dumps(data["metrics"]))
                self.assertIn("notes_route_last_cost", json.dumps(data["metrics"]))

    def test_dashboard_queries(self):
        dashboard = Path(__file__).with_name("dashboards") / "routing.json"
        data = json.loads(dashboard.read_text(encoding="utf-8"))
        self.assertEqual(data["uid"], "notes-routing")
        for panel in data["panels"]:
            self.assertIn("notes-routing", json.dumps(panel["targets"]))

    def test_trace_link_matches_both_services_and_isolates_the_attempt(self):
        import re
        dashboard = Path(__file__).with_name("dashboards") / "trace.json"
        data = json.loads(dashboard.read_text(encoding="utf-8"))
        panel, = [p for p in data["panels"] if p["type"] == "logs"]
        target, = panel["targets"]
        query = target["expr"].replace("${trace_id:regex}", "abc123")
        service, trace = re.fullmatch(r'\{service_name=~"([^"]+)"\} \| trace_id=~"([^"]+)"', query).groups()
        for name in ("notes-harness", "notes-routing"):
            self.assertRegex(name, "^" + service + "$")
        self.assertIsNone(re.fullmatch(service, "notes-routing-debug"))
        self.assertIsNotNone(re.fullmatch(trace, "00abc123"))
        self.assertIsNone(re.fullmatch(trace, "abc124"))
