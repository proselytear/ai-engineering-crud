"""Small offline regression suite. No network connection or model needed."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from . import _packets, _emit, export_run
from .smoke import ROOT, search_id

sys.path.insert(0, str(ROOT / 'course'))
from notes_demo import Hooks, run


class Signals(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.work = folder.name

    def trace(self, **kw):
        r = run(work=self.work, **kw)
        path = Path(r['log'])
        rows = [json.loads(line) for line in path.read_text().splitlines()]
        packets = _packets(rows, path.stat().st_mtime_ns, r)
        return r, rows, packets, packets['traces']['resourceSpans'][0]['scopeSpans'][0]['spans']

    def test_tempo_search_preserves_identity(self):
        trace = '0' * 3 + 'b' * 29
        self.assertEqual(search_id(trace), trace)
        self.assertEqual(search_id(trace.lstrip('0')), trace)
        self.assertNotEqual(search_id('b' * 30), trace)
        for invalid in (None, '', '0', 'b' * 33, 'no-trace'):
            with self.assertRaises(RuntimeError):
                search_id(invalid)

    def test_skip_contents(self):
        marker = 'fixture-that-must-never-be-exported'
        result, rows, packets, spans = self.trace(hooks=Hooks(model=lambda req: marker))
        self.assertEqual(result['answer'], marker)
        rows[1]['private'] = marker
        self.assertNotIn(marker, json.dumps(_packets(rows, 1_800_000_000_000_000_000)))
        self.assertEqual([s['name'] for s in spans], ['harness.run', 'spec.read', 'model.custom'])
        for key in ('feature_trace_id', 'task_id', 'run_id', 'trace_id', result['run_id']):
            self.assertNotIn(key, json.dumps(packets['metrics']))

    def test_denial_and_outgoing_denial(self):
        for rev, outcome in ((dict(proposals=['B2']), ['harness.run']),
                             (dict(recipient='external'), ['harness.run', 'spec.read'])):
            result, _, _, spans = self.trace(**rev)
            self.assertEqual(result['status'], 'denied')
            self.assertEqual(result['sends'], 0)
            self.assertEqual([s['name'] for s in spans], outcome)

    def test_error_closes_child(self):
        def fail(req):
            raise OSError('fixture-error-detail')
        _, _, packets, spans = self.trace(hooks=Hooks(model=fail))
        self.assertNotIn('fixture-error-detail', json.dumps(packets))
        self.assertEqual(spans[-1]['status']['code'], 2)
        for span in spans:
            self.assertGreaterEqual(int(span['endTimeUnixNano']), int(span['startTimeUnixNano']))

    def test_export_links_match_provisioned_dashboards(self):
        result, _, _, _ = self.trace()
        with patch('observability._emit'):
            links = export_run(result)
        for field, dashboard, key in (('grafana_url', 'notes', 'feature_trace_id'),
                                      ('trace_url', 'trace', 'trace_id')):
            path = Path(__file__).parent / 'dashboards' / (dashboard + '.json')
            uid = json.loads(path.read_text(encoding='utf-8'))['uid']
            url = urlsplit(links[field])
            self.assertEqual(url.path, f'/d/{uid}/{dashboard}')
            self.assertEqual(parse_qs(url.query), {'var-' + key: [result[key]]})

    def test_invalid_export_sends_nothing(self):
        result, rows, _, _ = self.trace()
        with patch('observability._emit') as emit:
            with self.assertRaises(RuntimeError):
                export_run(dict(result, trace_id='f' * 32))
            Path(result['log']).write_text('\n'.join(json.dumps(r) for r in rows[:-1]))
            with self.assertRaises(RuntimeError):
                export_run(result)
            emit.assert_not_called()

    def test_mixed_events_and_time_order(self):
        _, rows, _, _ = self.trace()
        for changes in (dict(trace_id='0' * 32),dict(elapsed_us=-1),dict(span_id=rows[0]['span_id'])):
            bad = [rows[0], dict(rows[1], **changes), *rows[2:]]
            with self.assertRaises(RuntimeError):
                _packets(bad, 1_800_000_000_000_000_000)

    def test_missing_action_evidence_prevents_all_exports(self):
        for kwargs in ({}, dict(proposals=['B2']), dict(recipient='external')):
            result, rows, _, _ = self.trace(**kwargs)
            for i, row in enumerate(rows):
                with self.subTest(reason=result['reason'], event=row['event'], index=i):
                    incomplete = rows[:i] + rows[i+1:]
                    Path(result['log']).write_text('\n'.join(map(json.dumps, incomplete)))
                    with patch('observability._emit') as emit:
                        with self.assertRaises(RuntimeError):
                            export_run(result)
                        emit.assert_not_called()

    def test_failure_after_read_starts_has_no_read_finished(self):
        def timeout(_):
            raise TimeoutError
        result, _, _, spans = self.trace(hooks=Hooks(read=timeout))
        self.assertEqual('read_error', result['reason'])
        self.assertEqual(spans[-1]['status']['code'], 2)

    def test_partial_delivery_not_success(self):
        with patch('observability.HTTPConnection') as conn:
            reply = conn.return_value.getresponse.return_value
            reply.status = 200
            reply.read.return_value = b'{"partialSuccess":{"rejectedSpans":"1"}}'
            with self.assertRaises(RuntimeError):
                _emit('traces', {})
            conn.return_value.close.assert_called_once()

    def test_loopback_no_redirect(self):
        with patch('observability.HTTPConnection') as conn:
            conn.return_value.getresponse.return_value.status = 307
            with self.assertRaises(RuntimeError):
                _emit('logs', {})
            conn.assert_called_once_with('127.0.0.1', 14318, timeout=5)
            conn.return_value.request.assert_called_once()


if __name__ == '__main__':
    unittest.main()
