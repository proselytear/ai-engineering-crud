"""Small OTLP/HTTP adapter for the local Notes lab. Network I/O is opt-in."""
from __future__ import annotations

from http.client import HTTPConnection, HTTPException
import json
from pathlib import Path
import re
from urllib.parse import urlencode

GRAFANA = 'http://127.0.0.1:13000'
SERVICE = 'notes-harness'
EVENTS = {'start', 'proposal', 'policy', 'read_started', 'read_finished',
          'retrieve', 'memory', 'send_started', 'reply', 'failure', 'finish'}
IDS = ('feature_trace_id', 'run_id', 'trace_id', 'task_id', 'spec_rev')


def _require(ok, message):
    if not ok:
        raise RuntimeError(message)


def _ident(value, size):
    return isinstance(value, str) and re.fullmatch('[a-f0-9]{%s}' % size, value) and int(value, 16)


def _attrs(fields):
    def value(x):
        if type(x) is bool:
            return {'boolValue': x}
        if type(x) is int:
            return {'intValue': str(x)}
        return {'stringValue': x}
    return [{'key': k, 'value': value(v)} for k, v in fields.items()]


def _validate(rows, result):
    _require(len(rows) >= 2 and rows[0]['event'] == 'start' and rows[-1]['event'] == 'finish',
             'Нужен завершённый запуск от start до finish')
    first, last = rows[0], rows[-1]
    ids = {k: first[k] for k in IDS}
    _require(_ident(ids['trace_id'], 32) and _ident(ids['run_id'], 32),
             'Проверьте trace_id и run_id')
    _require(re.fullmatch(r'[A-Z][A-Za-z0-9_.:-]{0,47}', ids['feature_trace_id'])
             and re.fullmatch(r'[A-Za-z0-9_.:-]{1,120}', ids['task_id'])
             and re.fullmatch(r'[A-Z][0-9]{1,6}', ids['spec_rev']), 'Неподходящие метки запуска')
    _require(first['backend'] in {'custom', 'ollama', 'replay'}
             and last['status'] in {'ok', 'denied', 'error'}
             and re.fullmatch('[a-z_]{1,48}', last['reason']), 'Неизвестный ответ notes_demo')
    if result is not None:
        for k in (*IDS, 'status', 'reason', 'reads', 'sends'):
            _require(result[k] == last[k], 'Результат и журнал расходятся по ' + k)
    spans, elapsed = set(), -1
    for i, row in enumerate(rows):
        _require(all(row[k] == ids[k] for k in IDS), 'Смешаны события разных запусков')
        _require(row['event'] in EVENTS and (i == 0 or row['event'] != 'start')
                 and (i == len(rows)-1 or row['event'] != 'finish'), 'Неверное событие')
        sid = row['span_id']
        _require(_ident(sid, 16) and sid not in spans, 'Повтор или ошибка в span_id')
        spans.add(sid)
        _require(type(row['elapsed_us']) is int and elapsed <= row['elapsed_us'] < 86_400_000_000,
                 'Проверьте порядок событий и единицы времени')
        elapsed = row['elapsed_us']
    for k in ('sends', 'reads'):
        _require(type(last[k]) is int and 0 <= last[k] <= len(rows), 'Неверный счётчик ' + k)
    _check_actions(rows)
    return ids


def _check_actions(rows):
    """Обязательные события проверяем до отправки любого сигнала."""
    end = rows[-1]
    names = [row['event'] for row in rows]
    _require(names.count('read_started') == end['reads'], 'Расходится число чтений')
    _require(names.count('send_started') == end['sends'], 'Расходится число отправок')
    for i, name in enumerate(names):
        if name not in ('read_started', 'send_started'):
            continue
        action = name.removesuffix('_started')
        policy = rows[i-1]
        _require(policy['event'] == 'policy' and policy.get('action') == action
                 and policy.get('allowed') is True, 'Нет разрешения на ' + action)
        if action == 'read':
            _require(i >= 2 and names[i-2] == 'proposal' and rows[i-2].get('approved') is True,
                     'Нет принятого предложения перед чтением')
    if end['status'] != 'error':
        _require(names.count('read_finished') == end['reads'], 'Нет результата чтения')
        _require(names.count('reply') == end['sends'], 'Нет ответа получателя')
    if end['reason'] == 'wrong_revision':
        _require(names[-2] == 'proposal' and rows[-2].get('approved') is False,
                 'Нет отклонённого предложения')
    if end['reason'] == 'send_policy':
        # У живого клиента есть дополнительный запрет передачи вне local.
        local_only = rows[0]['backend'] == 'ollama' and rows[0].get('recipient') != 'local'
        _require(names[-2] == 'policy' and rows[-2].get('action') == 'send'
                 and (rows[-2].get('allowed') is False or local_only)
                 and not end['sends'], 'Нет решения перед отказом в передаче')


def _packets(rows, end_ns, result=None):
    """Use event offsets measured by the notes_demo, never simulate stage durations."""
    ids = _validate(rows, result)
    first, last = rows[0], rows[-1]
    base = end_ns - last['elapsed_us'] * 1000
    trace_id, parent = ids['trace_id'], first['span_id']
    status, backend = last['status'], first['backend']
    labels = {'status': status, 'backend': backend}
    meta = {**ids, **labels, 'reason': last['reason'], 'reads': last['reads'], 'sends': last['sends']}
    resource = {'attributes': _attrs({'service.name': SERVICE})}
    scope = {'name': 'notes.journal'}
    root = dict(name='harness.run', kind=1, traceId=trace_id, spanId=parent,
                startTimeUnixNano=str(base), endTimeUnixNano=str(end_ns),
                attributes=_attrs(meta), events=[], status={'code': 2 if status == 'error' else 1})
    spans, logs, opened = [root], [], {}
    starts = {'read_started': 'spec.read', 'send_started': 'model.' + backend}
    ends = {'read_finished': 'read_started', 'reply': 'send_started'}
    for row in rows:
        event = row['event']
        stamp = str(base + row['elapsed_us'] * 1000)
        details = {'event': event}
        if event == 'policy':
            _require(row['action'] in ('read', 'send') and type(row['allowed']) is bool,
                     'Неверное решение политики')
            details.update(action=row['action'], allowed=row['allowed'])
        if event == 'finish':
            details.update(labels, reason=last['reason'], reads=last['reads'], sends=last['sends'])
        if event in starts:
            _require(not opened, 'В журнале Notes обнаружен незавершённый вызов')
            child = dict(name=starts[event], kind=1, traceId=trace_id, spanId=row['span_id'],
                         parentSpanId=parent, startTimeUnixNano=stamp,
                         attributes=_attrs({'feature_trace_id': ids['feature_trace_id']}))
            opened[event] = child
            spans.append(child)
        active = next(iter(opened.values()), root)
        if event in ends:
            _require(ends[event] in opened, 'Завершение вызова без начала')
            opened.pop(ends[event])['endTimeUnixNano'] = stamp
        elif event in ('failure', 'finish') and opened:
            active.update(endTimeUnixNano=stamp, status={'code': 2})
            opened.clear()
        if event not in starts and event not in ends:
            root['events'].append(dict(name=event, timeUnixNano=stamp, attributes=_attrs(details)))
        body = json.dumps({**details, 'feature_trace_id': ids['feature_trace_id'],
                           'trace_id': trace_id, 'run_id': ids['run_id']}, separators=(',', ':'))
        logs.append(dict(timeUnixNano=stamp, observedTimeUnixNano=stamp,
                         traceId=trace_id, spanId=active['spanId'], flags=1,
                         body={'stringValue': body}, attributes=_attrs({'feature_trace_id': ids['feature_trace_id']})))
    metrics = []
    for name, val in [('duration_seconds', last['elapsed_us'] / 1e6),
                      ('sends', last['sends']), ('reads', last['reads']),
                      ('completed_unixtime', end_ns / 1e9)]:
        point = dict(timeUnixNano=str(end_ns), asDouble=float(val), attributes=_attrs(labels))
        metrics.append(dict(name='notes_last_' + name, gauge={'dataPoints': [point]}))
    return {
        'traces': {'resourceSpans': [{'resource': resource, 'scopeSpans': [dict(scope=scope, spans=spans)]}]},
        'logs': {'resourceLogs': [{'resource': resource, 'scopeLogs': [dict(scope=scope, logRecords=logs)]}]},
        'metrics': {'resourceMetrics': [{'resource': resource, 'scopeMetrics': [dict(scope=scope, metrics=metrics)]}]}
    }


def _emit(signal, payload):
    conn = HTTPConnection('127.0.0.1', 14318, timeout=5)
    try:
        conn.request('POST', '/v1/' + signal, json.dumps(payload).encode(),
                     {'Content-Type': 'application/json'})
        res = conn.getresponse()
        _require(res.status == 200, f'Collector отклонил {signal}, HTTP {res.status}')
        reply = json.loads(res.read())
        _require(isinstance(reply, dict) and not reply.get('partialSuccess'),
                 f'Проверьте частичный приём {signal} в Collector')
    except (OSError, HTTPException, ValueError):
        raise RuntimeError(f'Нет подтверждения {signal} от локального Collector на порту 14318') from None
    finally:
        conn.close()


def export_file(path, *, result=None):
    """Export a completed runtime JSONL. The final write time anchors the monotonic offsets."""
    try:
        path = Path(path)
        _require(path.is_file() and not path.is_symlink() and path.stat().st_size <= 2_000_000,
                 'Ожидается обычный журнал Notes до 2 МБ')
        rows = [json.loads(s) for s in path.read_text(encoding='utf-8').splitlines()]
        packets = _packets(rows, path.stat().st_mtime_ns, result)
    except (OSError, KeyError, TypeError, ValueError, AttributeError):
        raise RuntimeError('Проверьте формат журнала Notes и результат запуска') from None
    for signal, payload in packets.items():
        _emit(signal, payload)
    ids = {k: rows[0][k] for k in ('feature_trace_id', 'trace_id', 'run_id')}
    return dict(**ids,
                grafana_url=GRAFANA + '/d/notes-harness/notes?' +
                urlencode({'var-feature_trace_id': ids['feature_trace_id']}),
                trace_url=GRAFANA + '/d/notes-run/trace?' + urlencode({'var-trace_id': ids['trace_id']}))


def export_run(result):
    if not isinstance(result, dict) or not isinstance(result.get('log'), (str, Path)):
        raise RuntimeError('В результате отсутствует путь log')
    return export_file(result['log'], result=result)
