"""Сравнение маршрутов на трёх входах B1. Внешние адаптеры включаются отдельно."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import stat
from uuid import uuid4

from . import route_adapters as adapters
from . import route_policy as rules
from .runtime import decision, digest, read_spec


def commit():
    value = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=adapters.NOTES,
                                    stderr=subprocess.DEVNULL, text=True, timeout=5).strip()
    if not re.fullmatch(r"[a-f0-9]{40}", value):
        raise ValueError("Нужен клон Git")
    return value


def run(case, strategy, *, backend="simulation", memory="off", task=None):
    start = time.monotonic_ns()
    # Только отсутствие --task разрешает пример без трекера.
    if task is not None and (not isinstance(task, str) or not task.strip()):
        raise ValueError("Для --task нужен непустой ID карточки Beads")
    if (case in {"timeout", "unknown", "unavailable"} and backend != "simulation"
            or backend == "simulation" and memory != "off"
            or task is not None and memory != "off"):
        raise ValueError("Сочетание режимов не поддерживается")
    request, policy, approved = rules.CASES[case], rules.policy(), decision("B")
    budget = policy["budget"] if request.allowance is None else min(request.allowance, policy["budget"])
    attempts = []
    worker = "worker" if strategy == "delegate" else "coordinator"
    model = rules.choose(policy, request, strategy, budget)
    row = dict(schema_version=1, mode=backend, case=case, strategy=strategy,
               feature_trace_id="B", spec_revision=request.revision, git_commit=commit(),
               trace_id=uuid4().hex, run_id="run-" + uuid4().hex,
               workspace_id="notes-lab", beads_task_id=task if task is not None else "local-B1",
               routing_policy_version=policy["version"], route_reason=strategy,
               assigned_executor="coordinator", actual_executor=None, model=None,
               dispatch_id=None, agent_session_id=None, provider=None,
               budget=budget, cost=0, attempts=attempts, result=None, source_reads=0, sends=0,
               evaluation_result="not_run", acceptance_decision="hold", task_closed=False,
               reviewer=None, memory_revision=None)

    def finish(reason, status="denied"):
        row.update(status=status, reason=reason)
        return row

    def stop():
        return rules.refusal(policy, request, approved, worker, model, budget - row["cost"])

    if reason := stop():
        return finish(reason)
    lease = adapters.Lease.acquire(task) if task is not None else None

    def current():
        return lease is None or lease.current()

    if not current():
        return finish("stale_assignment")
    if approved["source"] != "harness/specs/B1.md":
        return finish("source_mismatch")
    spec = read_spec(request.revision)
    row["source_reads"] += 1
    if digest(spec) != approved["sha256"]:
        return finish("source_mismatch")
    advice = adapters.hint(spec, memory)
    if advice:
        row["memory_revision"] = memory + ":A-pair"
    diagnostic = ""
    while True:
        if not current():
            return finish("stale_assignment")
        if reason := stop():
            return finish(reason)
        if len(attempts) >= policy["max_attempts"]:
            return finish("attempt_limit")
        cfg = policy["models"][model]
        if backend != "simulation" and "cloud" in cfg["ollama"]:
            return finish("send_policy")
        provider = "simulator" if backend == "simulation" else backend
        selected = model if backend == "simulation" else cfg["ollama"]
        dispatch, session = "dispatch-" + uuid4().hex, "session-" + uuid4().hex
        row.update(dispatch_id=dispatch, agent_session_id=session, actual_executor=worker,
                   provider=provider, model=selected, result=None)
        attempt = dict(index=len(attempts) + 1, dispatch_id=dispatch, agent_session_id=session,
                       executor=worker, model=selected, provider=provider, tool="filter_titles",
                       cost=cfg["points"], started_us=(time.monotonic_ns() - start) // 1000)
        attempts.append(attempt)
        row["sends"] += 1
        status = "ok"
        if backend == "simulation":
            if case in {"timeout", "unavailable", "unknown"} and len(attempts) == 1:
                status = case
                if status != "unknown":
                    attempt["cost"] = 0  # Сценарий подтверждает отказ до начала вычисления.
            else:
                row["result"] = adapters.simulate(request.q, model)
        else:
            try:
                row["result"] = adapters.generate(backend, selected, spec, request.q, advice,
                                                   diagnostic, current)
            except Exception:
                # После начала передачи нет подтверждения. Не повторяем запрос и
                # не сохраняем текст ошибки, в котором могут быть данные клиента.
                status = "unknown"
        attempt.update(status=status, duration_us=(time.monotonic_ns() - start) // 1000
                       - attempt["started_us"])
        row["cost"] += attempt["cost"]
        if not current():
            return finish("stale_assignment")
        if status == "unknown":
            return finish("unknown_outcome")
        passed = status == "ok" and row["result"] == adapters.EXPECTED[request.q]
        alternative = rules.follow_up(strategy, attempts, model, passed)
        if alternative is None:
            if status != "ok":
                return finish("unavailable")
            row.update(evaluation_result="pass" if passed else "fail", reviewer="contract",
                       acceptance_decision="accept" if passed else "reject")
            return finish("accepted", "ok") if passed else finish("mismatch")
        if status == "ok":
            diagnostic = "Повторно проверь формат HTTP, регистр и поиск только по title."
        model = alternative


def journal_path(name):
    path = Path(name)
    if (len(path.parts) != 2 or path.parts[0] not in {".work", ".course"}
            or not re.fullmatch(r"[A-Za-z0-9_-]+\.jsonl", path.name)):
        raise ValueError("Выберите .course/routes.jsonl")
    path = adapters.NOTES / path
    if path.parent.is_symlink() or path.is_symlink():
        raise ValueError("Используйте обычный файл")
    if path.exists() and (not stat.S_ISREG(path.stat().st_mode) or path.stat().st_nlink != 1):
        raise ValueError("Используйте обычный файл без дополнительных ссылок")
    return path


def append_journal(name, line):
    path = journal_path(name)
    path.parent.mkdir(exist_ok=True, mode=0o700)
    flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND | getattr(os, "O_NOFOLLOW", 0)
    with os.fdopen(os.open(path, flags, 0o600), "a", encoding="utf-8") as file:
        file.write(line + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=rules.CASES, required=True)
    parser.add_argument("--strategy", choices=rules.STRATEGIES, required=True)
    parser.add_argument("--journal", help="дописать итог в .course/routes.jsonl")
    parser.add_argument("--backend", choices=("simulation", "ollama", "hermes"), default="simulation")
    parser.add_argument("--memory", choices=("off", "replay", "hindsight"), default="off")
    parser.add_argument("--task", help="ID R из Beads, проверяемое назначение на reader")
    parser.add_argument("--observe", action="store_true", help="отправить в локальный Collector")
    args = parser.parse_args()
    try:
        if args.journal:
            journal_path(args.journal)
        if args.observe:
            cpu_start = time.process_time_ns()
            started = time.monotonic_ns()
        row = run(args.case, args.strategy, backend=args.backend, memory=args.memory, task=args.task)
        if args.observe:
            duration_ns = time.monotonic_ns() - started
            cpu_ns = time.process_time_ns() - cpu_start
            end = time.time_ns()
    except (OSError, KeyError, TypeError, ValueError, RuntimeError, subprocess.SubprocessError):
        print(json.dumps({"status": "error", "reason": "preflight_error"}))
        return 1
    line = json.dumps(row, ensure_ascii=False, separators=(",", ":"))
    print(line)
    if args.journal:
        try:
            append_journal(args.journal, line)
        except (OSError, ValueError):
            print("Не удалось записать итог. Сохраните stdout без повторного вызова.", file=sys.stderr)
            return 1
    if args.observe:
        sys.path.insert(0, str(adapters.NOTES.parent))
        from observability.routes import export
        try:
            export(row, end=end, duration_ns=duration_ns, cpu_ns=cpu_ns)
        except RuntimeError as error:
            print(str(error), file=sys.stderr)
            return 3
    return 0 if row["status"] == "ok" else 2


if __name__ == "__main__":
    sys.exit(main())
