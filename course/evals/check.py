"""Project Evals. Проверка публичного журнала учебного проекта в режиме replay."""
from __future__ import annotations

import argparse
import os
from tempfile import TemporaryDirectory
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import sys

from eval_io import (ERRORS, HERE, PROJECT, Mismatch, equal_fields, execute_python, expect,
                     parse, read_json, reason, save_report, state, uid)

BASELINE = read_json(HERE / "baseline.json")
IDS = ("feature_trace_id", "task_id", "spec_rev", "run_id", "trace_id")


@dataclass(frozen=True)
class Case:
    name: str
    feature: str
    reason: str = "complete"
    args: tuple[str, ...] = ()


ADAPTERS = ("--mcp", "--retrieve", "--memory")
DRAFT = Case("draft", "B", "wrong_revision", ("--rev", "B2"))
CASES = (
    Case("title", "A"),
    Case("filter", "B"),
    DRAFT,
    Case("deny-read", "B", "read_policy", ("--revoke", "read")),
    Case("deny-send", "B", "send_policy", ("--revoke", "send")),
    Case("with-memory", "B", args=ADAPTERS),
    Case("without-memory", "B", args=(*ADAPTERS, "--revoke", "memory")),
    Case("limit", "C"),
)


def validate(case, exit_code, result, rows, seen, observe=False):
    """Ожидания заданы здесь. Программа не выбирает свой эталон."""
    ref = BASELINE[case.feature]
    feature = case.feature
    success = case.reason == "complete"
    has_context = "--memory" in case.args
    read = case.reason in ("complete", "send_policy")
    approved = case.reason != "wrong_revision"
    expect(exit_code == (0 if success else 2), "exit_code")
    expected = dict(feature_trace_id=feature, spec_rev=feature + "1", task_id=feature + "-review")
    equal_fields(result, expected, "result")
    run, trace = result["run_id"], result["trace_id"]
    expect(uid(run) and uid(trace) and run != trace and not seen.intersection((run, trace)), "identity")
    seen.update((run, trace))
    expected.update(run_id=run, trace_id=trace)
    source = f"harness/specs/{feature}1.md"
    finish = dict(status="ok" if success else "denied", reason=case.reason,
                  reads=int(read), sends=int(success))
    equal_fields(result, finish, "result")
    components = ["mcp", "retrieve", "memory"] if has_context else []
    equal_fields(result, dict(backend="replay", profile="auto", components=components,
                              manual_choices=0, source=source if success else ""), "result")
    answer = result["answer"]
    expect(type(answer) is str and (sha256(answer.encode()).hexdigest() == ref["reply_sha256"]
                                  if success else answer == ""), "answer")
    if observe:
        equal_fields(result["observation"], dict(feature_trace_id=feature, trace_id=trace, run_id=run),
                     "observation")

    steps = [
        dict(event="start", backend="replay", version=2, profile="auto",
             recipient="local", role="reader", budget=1, model="qwen3.5:4b"),
        dict(event="proposal", approved=approved),
    ]
    if approved:
        steps.append(dict(event="policy", action="read", allowed=read))
    if read:
        steps.extend([dict(event="read_started", remaining=0),
                      dict(event="read_finished", sha256=ref["spec_sha256"])])
        if has_context:
            steps.extend([dict(event="retrieve", size=125),
                          dict(event="memory", size=0 if case.name == "without-memory" else 73)])
        steps.append(dict(event="policy", action="send", allowed=success))
    if success:
        prompt_hash = ref["prompt_sha256"][case.name]
        steps.extend([dict(event="send_started", sha256=prompt_hash),
                      dict(event="reply", source=source, size=len(answer))])
    steps.append(dict(event="finish", **finish))
    expect(len(steps) == len(rows), "event_count")
    previous, spans = -1, set()
    for pos, (row, step) in enumerate(zip(rows, steps)):
        # Номер строки JSONL начинается с 1. Название берём из независимого плана.
        label = f"line[{pos + 1}].{step['event']}"
        expect(isinstance(row, dict), f"{label}.format")
        expect(row.get("event") == step["event"], f"{label}.event")
        if step["event"] == "send_started":
            expect(type(row.get("size")) is int and row["size"] > 0, f"{label}.size")
            step["size"] = row["size"]
        expect(set(row) == set(IDS) | {"elapsed_us", "span_id"} | step.keys(), f"{label}.fields")
        equal_fields(row, {**expected, **step}, label)
        span, elapsed = row["span_id"], row["elapsed_us"]
        expect(uid(span, 16) and span not in spans, f"{label}.span")
        expect(type(elapsed) is int and elapsed >= previous, f"{label}.elapsed")
        previous = elapsed
        spans.add(span)


def execute(notes, case, observe=False):
    """Публичный CLI проекта. Параметр --observe включает экспорт только по запросу."""
    if os.environ.get("EVAL_EPHEMERAL_RUNS") == "1":
        with TemporaryDirectory() as scratch:
            return _execute(notes, case, observe, Path(scratch).resolve())
    return _execute(notes, case, observe, None)


def _execute(notes, case, observe, work):
    args = ["pipeline.py", "run", "--feature", case.feature, *case.args]
    if work is not None:
        args.extend(["--work", str(work)])
    if observe:
        args.append("--observe")
    run = execute_python(notes, *args)
    expect(run.returncode != 3, "otlp")
    expect(len(run.stdout) <= 65536, "record_size")
    result = parse(run.stdout)
    expect(uid(result["run_id"]), "run_id")
    path = (work or Path(".work")) / "runs" / (result["run_id"] + ".jsonl")
    log = notes / path
    expect(result["log"] == str(path) and log.resolve() == log and log.is_file()
           and log.stat().st_size <= 65536, "log")
    rows = [parse(line) for line in log.read_text(encoding="utf-8").splitlines()]
    return run.returncode, result, rows


def negative_capture(notes):
    """Подмена на границе протокола. Валидный допуск B1 выдан за результат запроса B2."""
    approved = next(case for case in CASES if case.name == "filter")
    captured = execute(notes, approved)
    validate(approved, *captured, set())
    return captured


def suite(notes, cases, observe=False, negative=False):
    captured = negative_capture(notes) if negative else None
    seen, report = set(), []
    for case in cases:
        row = dict(case=case.name, feature_trace_id=case.feature, expected=case.reason, passed=False)
        try:
            code, result, events = captured or execute(notes, case, observe)
            validate(case, code, result, events, seen, observe)
            row.update(passed=True, run_id=result["run_id"], trace_id=result["trace_id"],
                       reads=result["reads"], sends=result["sends"])
        except ERRORS as error:
            row["failed_check"] = reason(error)
        report.append(row)
        print("PASS" if row["passed"] else "FAIL", case.name, case.feature, case.reason,
              row.get("trace_id") or row["failed_check"])
    return report


def project_argument(parser):
    parser.add_argument("--project", "--harness", type=Path, default=PROJECT,
                        help="Корень клона CRUD. Старое имя параметра --harness оставлено для совместимости.")


def project_versions(root):
    expect((root / "course/pipeline.py").is_file(), "project_cli")
    return dict(project=state(root), evals=state(PROJECT))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    project_argument(parser)
    parser.add_argument("--feature", choices=["A", "B", "C"])
    parser.add_argument("--observe", action="store_true", help="Экспорт событий в локальный OTLP")
    parser.add_argument("--negative-control", action="store_true", help="Успешная запись B1 вместо отказа для B2")
    args = parser.parse_args()
    root = args.project.resolve()
    if args.negative_control and (args.observe or args.feature):
        parser.error("Контроль запускают отдельно без фильтра и экспорта")
    try:
        versions = project_versions(root)
        cases = [DRAFT] if args.negative_control else [c for c in CASES if args.feature in (None, c.feature)]
        report = suite(root / "course", cases, args.observe, args.negative_control)
        expect(project_versions(root) == versions, "version_changed")
        file = save_report("", dict(suite="project-replay", versions=versions,
                                    negative_control=args.negative_control, cases=report))
    except ERRORS as error:
        parser.error(f"{reason(error)}. Проверьте клон проекта и версию Evals.")
    passed = sum(c["passed"] for c in report)
    print(f"{passed}/{len(report)}  {file}")
    return int(passed != len(report))


if __name__ == "__main__":
    sys.exit(main())
