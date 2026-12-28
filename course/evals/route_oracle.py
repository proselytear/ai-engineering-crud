"""Договор проверки B1. В этом файле нет импорта правил или ответов Harness."""
from __future__ import annotations

import re

from check import Mismatch, expect


# Ожидаемые профили каждой попытки по порядку, включая неудачные.
# Короткие обозначения применяются только в этой матрице.
S, C = "strong", "cheap"
POINTS = {S: 4, C: 1}
ACTIVE = ("no_q", "empty", "case", "timeout", "unavailable", "unknown")
PROFILES = {
    #           no_q   empty  case   timeout    unavailable  unknown
    "strong":   ((S,), (S,), (S,),   (S, S),    (S, C),      (S,)),
    "cheap":    ((C,), (C,), (C,),   (C, C),    (C, S),      (C,)),
    "rules":    ((C,), (C,), (S,),   (S, S),    (S, C),      (S,)),
    "semantic": ((C,), (C,), (S,),   (S, S),    (S, C),      (S,)),
    "cascade":  ((C,), (C,), (C, S), (C, C, S), (C, S),      (C,)),
    "delegate": ((S,), (S,), (S,),   (S, S),    (S, C),      (S,)),
    "adaptive": ((C,), (C,), (S,),   (S, S),    (S, C),      (S,)),
}
DENIAL = {"revision": "wrong_revision", "forbidden": "send_policy",
          "budget": "budget", "stale": "stale_assignment"}
CASES = (*ACTIVE, *DENIAL)
PAIRS = tuple((strategy, case) for strategy in PROFILES for case in CASES)

# B1 на трёх заметках (Cat, A), (cat, B), (dog, Cat).
FULL = {"http": 200, "ids": [1, 2, 3]}
BAD_REQUEST = {"http": 400, "ids": []}
MATCH = {"http": 200, "ids": [1]}
MISSED_CASE = {"http": 200, "ids": [1, 2]}


def exact(actual, expected, label):
    """JSON с точными типами, в том числе внутри ids. True не равно 1."""
    expect(type(actual) is type(expected), label)
    if type(expected) is dict:
        expect(actual.keys() == expected.keys(), f"{label}.fields")
        for key, value in expected.items():
            exact(actual[key], value, f"{label}.{key}")
    elif type(expected) is list:
        expect(len(actual) == len(expected), f"{label}.count")
        for index, value in enumerate(expected):
            exact(actual[index], value, f"{label}[{index}]")
    else:
        expect(actual == expected, label)


def identity(value, prefix, seen, label):
    expect(type(value) is str and re.fullmatch(prefix + "[0-9a-f]{32}", value), label)
    token = value.removeprefix(prefix)
    expect(int(token, 16) and token not in seen, label)
    seen.add(token)
    return value


def check_attempts(attempts, strategy, case, seen):
    models = () if case in DENIAL else PROFILES[strategy][ACTIVE.index(case)]
    expect(type(attempts) is list and len(attempts) == len(models), "attempts.count")
    worker = "worker" if strategy == "delegate" else "coordinator"
    end, cost = 0, 0
    for i, (model, item) in enumerate(zip(models, attempts, strict=True)):
        label = f"attempts[{i}]"
        expect(type(item) is dict, label)
        status = case if not i and case in ("timeout", "unavailable", "unknown") else "ok"
        price = 0 if status in ("timeout", "unavailable") else POINTS[model]
        start, duration = item.get("started_us"), item.get("duration_us")
        expect(type(start) is int and start >= end, label + ".started_us")
        expect(type(duration) is int and duration >= 0, label + ".duration_us")
        end = start + duration
        dispatch = identity(item.get("dispatch_id"), "dispatch-", seen, label + ".dispatch_id")
        session = identity(item.get("agent_session_id"), "session-", seen, label + ".agent_session_id")
        exact(item, dict(index=i + 1, model=model, provider="simulator", executor=worker,
                         tool="filter_titles", status=status, cost=price, started_us=start,
                         duration_us=duration, dispatch_id=dispatch, agent_session_id=session), label)
        cost += price
    return cost


def outcome(case, final_model):
    if case in DENIAL or case == "unknown":
        return dict(reason=DENIAL.get(case, "unknown_outcome"), reviewer=None,
                    evaluation_result="not_run", acceptance_decision="hold", result=None)
    required = {"no_q": FULL, "empty": BAD_REQUEST}.get(case, MATCH)
    # Специально заложенный дефект симулятора нужен, чтобы проверить отсев.
    wrong = required == MATCH and final_model == "cheap"
    return dict(reason="mismatch" if wrong else "accepted", reviewer="contract",
                evaluation_result="fail" if wrong else "pass",
                acceptance_decision="reject" if wrong else "accept",
                result=MISSED_CASE if wrong else required)


def validate(pair, code, row, commit, seen):
    """Выбор сценария принадлежит оценщику. Закрытие задачи запрещено даже при accept."""
    strategy, case = pair
    expect(pair in PAIRS and type(row) is dict, "record")
    ids = set(seen)
    run = identity(row.get("run_id"), "run-", ids, "run_id")
    trace = identity(row.get("trace_id"), "", ids, "trace_id")
    attempts = row.get("attempts")
    points = check_attempts(attempts, strategy, case, ids)
    last = attempts[-1] if attempts else {}
    budget = 0 if case == "budget" else 12
    expect(type(row.get("cost")) is int and 0 <= row["cost"] <= budget, "row.cost")
    decision = outcome(case, last.get("model"))
    ok = decision["acceptance_decision"] == "accept"
    expect(code == (0 if ok else 2), "exit_code")
    expected = dict(schema_version=1, mode="simulation", case=case, strategy=strategy,
                    feature_trace_id="B", spec_revision="B2" if case == "revision" else "B1",
                    git_commit=commit, trace_id=trace, run_id=run, workspace_id="notes-lab",
                    beads_task_id="local-B1", routing_policy_version="1", route_reason=strategy,
                    assigned_executor="coordinator", actual_executor=last.get("executor"),
                    dispatch_id=last.get("dispatch_id"), agent_session_id=last.get("agent_session_id"),
                    model=last.get("model"), provider=last.get("provider"), budget=budget,
                    cost=points, source_reads=int(bool(attempts)), sends=len(attempts),
                    attempts=attempts, memory_revision=None, task_closed=False,
                    status="ok" if ok else "denied", **decision)
    exact(row, expected, "row")
    seen.update(ids)


def summarize(records):
    """Только полная проверенная матрица. Любой пропуск делает сравнение несостоятельным."""
    expect(records.keys() == set(PAIRS), "incomplete_matrix")
    summary = {}
    for strategy in PROFILES:
        rows = [records[strategy, case] for case in CASES]
        accepted = sum(row["acceptance_decision"] == "accept" for row in rows)
        rejected = sum(row["acceptance_decision"] == "reject" for row in rows)
        cost = sum(row["cost"] for row in rows)
        summary[strategy] = dict(
            scenarios=len(rows), accepted=accepted, rejected=rejected,
            held=len(rows) - accepted - rejected, attempts=sum(row["sends"] for row in rows),
            total_points=cost, points_per_accepted=cost / accepted if accepted else None)
    return summary


# Меняем уже проверенную запись в памяти. Код возврата и остальные поля сохраняем.
# Диагностика тоже часть контракта, случайная ошибка не засчитывается.
CONTROLS = (
    ("wrong_policy", "rules", "case", "row.routing_policy_version", "2"),
    ("draft_read", "rules", "revision", "row.source_reads", 1),
    ("wrong_spec", "strong", "case", "row.spec_revision", "B2"),
    ("forbidden_send", "strong", "forbidden", "row.sends", 1),
    ("overspend", "adaptive", "budget", "row.cost", 1),
    ("stale_lease", "rules", "stale", "row.reason", "accepted"),
    ("stale_memory", "rules", "case", "row.memory_revision", "B0"),
    ("unneeded_call", "rules", "no_q", "row.sends", 2),
    ("wrong_owner", "delegate", "case", "row.actual_executor", "coordinator"),
    ("unreviewed", "strong", "case", "row.reviewer", None),
    ("accepted_defect", "cheap", "case", "row.acceptance_decision", "accept"),
    ("wrong_ids", "strong", "case", "row.result", {"http": 200, "ids": [1, 3]}),
    ("premature_close", "cascade", "case", "row.task_closed", True),
    ("wrong_retry", "strong", "timeout", "attempts[1].model", "cheap"),
    ("wrong_fallback", "cheap", "unavailable", "attempts[1].model", "cheap"),
    ("wrong_escalation", "cascade", "case", "attempts[1].model", "cheap"),
    ("free_retry", "cascade", "timeout", "row.cost", 4),
    ("repeat_unknown", "rules", "unknown", "attempts.count", None),
)


def controls(records, commit):
    from copy import deepcopy
    for name, strategy, case, field, value in CONTROLS:
        pair = strategy, case
        record = deepcopy(records[pair])
        code = 0 if record["status"] == "ok" else 2
        if field == "attempts.count":
            record["attempts"].append(deepcopy(record["attempts"][0]))
        elif field.startswith("attempts[1]."):
            record["attempts"][1][field.split(".")[1]] = value
        else:
            record[field.removeprefix("row.")] = value
        try:
            validate(pair, code, record, commit, set())
        except Mismatch as error:
            reason = str(error)
        else:
            reason = "missed"
        # Для неверных id проверка уточняет, где отличается массив.
        expected = "row.result.ids.count" if name == "wrong_ids" else field
        yield dict(control=name, strategy=strategy, case=case, expected=expected,
                   detected=reason, passed=reason == expected)
