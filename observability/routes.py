"""Одна трасса на решение, дочерний спан на каждую попытку маршрута."""
import json
from collections import Counter
from time import time_ns
from uuid import uuid4

from . import _attrs, _emit


# Смена произвольных пользовательских тегов модели не создаёт новые ряды.
MODEL_LABELS = {"cheap", "strong", "qwen3.5:0.8b", "qwen3.5:4b"}


def measurements(row, end, duration_ns, cpu_ns):
    """По одной точке на завершённый запуск и набор меток, без повторного опроса."""
    labels = {k: row[k] for k in ("strategy", "mode")}
    attempts = row["attempts"]

    def point(value, **extra):
        return dict(timeUnixNano=str(end), asDouble=float(value), attributes=_attrs({**labels, **extra}))

    def gauge(key, points):
        return dict(name="notes_route_" + key, gauge={"dataPoints": points})

    for key in ("cost", "sends"):
        yield gauge("last_" + key, [point(row[key], status=row["status"])])
    # При статусе ok только несовпадение с контрактом может вызвать следующий шаг.
    # Повтор после тайм-аута и резервная модель при недоступности сюда не входят.
    escalated = row["strategy"] == "cascade" and any(x["status"] == "ok" for x in attempts[:-1])
    yield gauge("run_count", [point(1)])
    yield gauge("accepted", [point(row["acceptance_decision"] == "accept")])
    yield gauge("escalated", [point(escalated)])
    yield gauge("attempts", [point(len(attempts))])
    yield gauge("points", [point(row["cost"])])
    if duration_ns is not None:
        yield gauge("duration_seconds", [point(duration_ns / 1e9)])
    if cpu_ns is not None:
        yield gauge("cpu_seconds", [point(cpu_ns / 1e9)])
    # Два обращения к одной модели за запуск имеют одну временную метку.
    # Сложим их здесь, иначе хранилище получит две точки с одинаковым ключом.
    counts, durations = Counter(), Counter()
    for x in attempts:
        model = x["model"] if x["model"] in MODEL_LABELS else "other"
        counts[model] += 1
        durations[model] += x["duration_us"]
    if counts:
        yield gauge("model_attempts", [point(n, model=m) for m, n in counts.items()])
        yield gauge("model_seconds", [point(us / 1e6, model=m) for m, us in durations.items()])


def packets(row, end, *, duration_ns=None, cpu_ns=None):
    # Принимаем данные непосредственно от run(), без чтения недоверенных журналов.
    common = {k: row[k] for k in ("feature_trace_id", "trace_id", "run_id", "strategy",
                                  "mode", "spec_revision", "routing_policy_version")}
    final = {k: row[k] for k in ("status", "reason", "evaluation_result", "acceptance_decision",
                                 "cost", "budget", "sends", "assigned_executor", "route_reason",
                                 "git_commit", "beads_task_id", "workspace_id")}
    spans, logs = [], []
    parent = uuid4().hex[:16]
    duration = max((x["started_us"] + x["duration_us"] for x in row["attempts"]), default=0)
    base = end - max(1, duration * 1000, duration_ns or 0)

    def signal(name, span_id, start, finish, data, child=False):
        span = dict(name=name, traceId=common["trace_id"], spanId=span_id, kind=1,
                    startTimeUnixNano=str(start), endTimeUnixNano=str(finish),
                    attributes=_attrs({**common, **data}))
        if child:
            span["parentSpanId"] = parent
        spans.append(span)
        text = json.dumps(dict(event=name, **common, **data), separators=(",", ":"))
        logs.append(dict(timeUnixNano=str(finish), observedTimeUnixNano=str(end), flags=1,
                         traceId=common["trace_id"], spanId=span_id, body={"stringValue": text},
                         attributes=_attrs({"feature_trace_id": common["feature_trace_id"]})))

    signal("route.finish", parent, base, end, final)
    for x in row["attempts"]:
        data = {k: x[k] for k in ("index", "executor", "model", "provider", "tool", "cost",
                                  "dispatch_id", "agent_session_id", "status")}
        data["measurement"] = "simulation" if row["mode"] == "simulation" else "adapter"
        data["duration_us"] = x["duration_us"]
        start = base + x["started_us"] * 1000
        signal("route.attempt", uuid4().hex[:16], start, start + x["duration_us"] * 1000, data, True)
    metrics = list(measurements(row, end, duration_ns, cpu_ns))

    def packet(resource, scope, field, contents):
        return {resource: [{"resource": {"attributes": _attrs({"service.name": "notes-routing"})},
                            scope: [{"scope": {"name": "notes.routing"}, field: contents}]}]}
    return {"traces": packet("resourceSpans", "scopeSpans", "spans", spans),
            "logs": packet("resourceLogs", "scopeLogs", "logRecords", logs),
            "metrics": packet("resourceMetrics", "scopeMetrics", "metrics", metrics)}


def export(row, *, end=None, duration_ns=None, cpu_ns=None):
    for signal, payload in packets(row, end or time_ns(), duration_ns=duration_ns, cpu_ns=cpu_ns).items():
        _emit(signal, payload)
