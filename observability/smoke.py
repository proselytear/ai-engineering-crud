"""Replay a real Notes success and denial; read all three signals through Grafana."""
from __future__ import annotations

import base64
from http.client import HTTPConnection, HTTPException
import json
from pathlib import Path
import re
import sys
import time
from urllib.parse import urlencode

from . import GRAFANA, SERVICE, export_run
from . import _require as check

ROOT = Path(__file__).resolve().parents[1]


def api(path, **params):
    conn = HTTPConnection('127.0.0.1', 13000, timeout=4)
    try:
        conn.request('GET', '/api/' + path + ('?' + urlencode(params) if params else ''),
                     headers={'Accept': 'application/json'})
        response = conn.getresponse()
        check(response.status == 200, f'{path} HTTP {response.status}')
        body = response.read()
        return None if path.endswith('/ready') else json.loads(body)
    finally:
        conn.close()


def source(name, path, **params):
    return api('datasources/proxy/uid/notes-' + name + '/' + path, **params)


def wait(test, seconds=100):
    deadline = time.monotonic() + seconds
    while True:
        try:
            return test()
        except (HTTPException, OSError, ValueError, RuntimeError) as err:
            if time.monotonic() >= deadline:
                raise RuntimeError(f'Тайм-аут проверки. {err}') from None
            time.sleep(2)


def ready():
    definition = api('dashboards/uid/notes-harness')
    check('panels' in definition['dashboard'], 'Не загружена панель Notes')
    detail = api('dashboards/uid/notes-run')
    check(detail['dashboard']['panels'][0]['type'] == 'traces', 'Нет панели запуска в Grafana')
    link = api('datasources/uid/notes-loki')['jsonData']['derivedFields'][0]['url']
    check(link.startswith('/d/notes-run/trace?var-trace_id=${__value.raw}'), 'Ссылка из Loki ведёт вне панели запуска')
    source('tempo', 'ready')
    source('loki', 'ready')
    check(source('mimir', 'api/v1/query', query='vector(1)')['status'] == 'success',
          'Не готов Mimir')
    return definition


def search_id(value):
    # Tempo's search response may omit leading zeroes of a 128-bit Trace ID.
    check(isinstance(value, str) and re.fullmatch(r'[0-9a-fA-F]{1,32}', value)
          and int(value, 16) != 0, 'Недопустимый Trace ID из поиска Tempo')
    return value.lower().zfill(32)


def read_trace(result):
    trace_id = result['trace_id']
    raw = source('tempo', 'api/traces/' + trace_id)
    spans = [s for batch in raw['batches'] for scope in batch['scopeSpans'] for s in scope['spans']]
    roots = [s for s in spans if s['name'] == 'harness.run']
    check(len(roots) == 1, 'Нужен один корневой интервал')
    root = roots[0]
    attributes = {a['key']: a['value'].get('stringValue') for a in root['attributes']}
    for field in ('feature_trace_id', 'run_id', 'spec_rev', 'status', 'reason'):
        check(attributes[field] == result[field], 'Tempo не совпадает с журналом по ' + field)
    # Tempo's query API represents byte arrays as base64, unlike OTLP/JSON.
    for s in spans:
        check(base64.b64decode(s['traceId']).hex() == trace_id, 'Посторонняя трасса')
        if s != root:
            check(s['parentSpanId'] == root['spanId'], 'Оторванный интервал')
    names = sorted(s['name'] for s in spans)
    expected = ['harness.run', 'model.replay', 'spec.read'] if result['status'] == 'ok' else ['harness.run']
    check(names == expected, f'Неожиданная структура попытки {trace_id}')
    q = ('{ resource.service.name = "notes-harness" && span.feature_trace_id = "B" '
         '&& name = "harness.run" && span.run_id = "' + result['run_id'] + '" }')
    now = int(time.time())
    found = source('tempo', 'api/search', q=q, start=now-600, end=now+1)
    check(trace_id in {search_id(t['traceID']) for t in found['traces']},
          'Поиск TraceQL пока не видит feature_trace_id и run_id')
    return names


def read_logs(result):
    q = ('{service_name="notes-harness"} | feature_trace_id="B" | trace_id="'
         + result['trace_id'] + '"')
    log = source('loki', 'loki/api/v1/query_range', query=q, limit=100)
    rows = [json.loads(v[1]) for stream in log['data']['result'] for v in stream['values']]
    finals = [r for r in rows if r['event'] == 'finish']
    check(len(finals) == 1, 'Loki не нашёл единственное событие finish')
    for field in ('run_id', 'trace_id', 'feature_trace_id', 'status', 'reason', 'reads', 'sends'):
        check(finals[0][field] == result[field], 'Loki не совпадает с журналом по ' + field)
    check(sum(r['event'] == 'send_started' for r in rows) == result['sends'],
          'Число отправок расходится с журналом Loki')
    return len(rows)


def read_metrics(result):
    # A gauge describes the latest sample of a series. Use the actual sample time
    # to avoid accepting an old value just because it has the same numeric value.
    finish = Path(result['log']).stat().st_mtime_ns / 1e9
    labels = '{job="' + SERVICE + '",backend="replay",status="' + result['status'] + '"}'
    out = {}
    for key in ('completed_unixtime', 'reads', 'sends', 'duration_seconds'):
        query = f'last_over_time(notes_last_{key}{labels}[10m])'
        rows = source('mimir', 'api/v1/query', query=query)['data']['result']
        check(len(rows) == 1, 'Mimir ожидает одну серию на результат и режим')
        check(set(rows[0]['metric']) <= {'__name__', 'job', 'status', 'backend'},
              'Обнаружено неожиданное измерение метрик')
        out[key] = float(rows[0]['value'][1])
    check(abs(out['completed_unixtime'] - finish) < .001,
          'Mimir ещё не видит эту попытку либо пришёл параллельный запуск с теми же метками')
    check(out['reads'] == result['reads'] and out['sends'] == result['sends'],
          'Проверьте счётчики Mimir')
    check(out['duration_seconds'] >= 0, 'Отрицательное время')
    return out


def smoke():
    sys.path.insert(0, str(ROOT / 'course'))
    from pipeline import Profile, execute

    definition = wait(ready)
    evidence = ROOT / '.work' / 'observability'
    reports = []
    for rev, expected in ((None, 'ok'), ('B2', 'denied')):
        result = execute(Profile(), 'B', rev=rev, work=evidence)
        check(result['status'] == expected, 'Неожиданное решение notes_demo')
        reports.append((result, export_run(result)))

    first, second = [r for r, _ in reports]
    check(first['feature_trace_id'] == second['feature_trace_id'] == 'B', 'Не совпадают фичи')
    for field in ('trace_id', 'run_id'):
        check(first[field] != second[field], 'Совпали идентификаторы попыток')
    check(first['sends'] == 1 and second['sends'] == second['reads'] == 0
          and second['reason'] == 'wrong_revision', 'Ожидался отказ до чтения и отправки')

    verified = []
    for result, ids in reports:
        data = dict(**ids, status=result['status'], reason=result['reason'],
                    spans=wait(lambda: read_trace(result)),
                    logs=wait(lambda: read_logs(result)),
                    metrics=wait(lambda: read_metrics(result)))
        verified.append(data)
        print(data['status'], data['reason'], 'trace_id=' + data['trace_id'],
              'spans=' + str(len(data['spans'])), 'log_records=' + str(data['logs']),
              'sends=' + str(int(data['metrics']['sends'])))
        print(data['trace_url'])
    file = evidence / (first['run_id'] + '.verified.json')
    file.write_text(json.dumps(verified, indent=2) + '\n', encoding='utf-8')
    print(GRAFANA + definition['meta']['url'] + '?var-feature_trace_id=B')
    print('Проверено', file.relative_to(ROOT))


if __name__ == '__main__':
    try:
        smoke()
    except RuntimeError as err:
        raise SystemExit(str(err)) from None
