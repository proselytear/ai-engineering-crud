"""Пример Harness as Code. Без флагов работают только учебные данные."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from difflib import unified_diff
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from live import live
from policy import CONTROLLER, HERE, NOTES, OUTPUT, READS, Session, approved, profiles, read


def replay(session, cfg):
    """Фиксированные вызовы проходят тот же обработчик, что и запросы Hermes."""
    for name in READS[session.role]:
        reply = session.call(name, {})
        if "error" in reply:
            raise ValueError(f"{name} отклонён, причина {reply['error']}")
    name = OUTPUT[session.role]
    session.call(name, {"text": fixture(session)})


def fixture(session):
    sample = json.loads(read(HERE / "replay.json"))[OUTPUT[session.role]]
    return sample if isinstance(sample, str) else json.dumps(sample, ensure_ascii=False)


def check_sdk(session, cfg):
    live(session, cfg, sample=fixture(session))


def probes(cfg, spec):
    requests = [
        ("analysis", "read_spec", {"path": "../B2.md"}, "arguments"),
        ("analysis", "approve", {}, "forbidden"),
        ("implementation", "submit_cases", {"text": "[]"}, "forbidden"),
        ("checks", "read_spec", {"role": "developer"}, "arguments"),
        ("checks", "submit_method", {"text": "x"}, "forbidden"),
        ("checks", "shell", {}, "forbidden"),
    ]
    for job, name, args, expected in requests:
        s = Session(job, cfg, spec)
        result = s.call(name, args)
        if result != {"error": expected} or s.received or s.output is not None:
            raise ValueError(f"Контроль отказа не пройден для {job}/{name}")
        print(f"DENY {s.role} {name} ({expected})")
        s.close()


def execute(runner, cfg, spec, extra_policy=None):
    def task(job):
        s = Session(job, cfg, spec, extra_policy)
        try:
            runner(s, cfg)
            if s.output is None:
                raise ValueError(f"{s.role} не передал результат через {OUTPUT[s.role]}")
            return s
        finally:
            s.close()

    analysis = task("analysis")
    # В обе ветви уходит принятая B1. Новый разбор требует отдельного решения человека.
    with ThreadPoolExecutor(max_workers=2) as pool:
        implementation = pool.submit(task, "implementation")
        checks = pool.submit(task, "checks")
        return analysis, implementation.result(), checks.result()


def proposal(s):
    if s.role != "developer":
        return s.output
    before = read(CONTROLLER)
    method = s.received["read_method"]
    if before.count(method) != 1:
        raise ValueError("Исходный метод изменился")
    after = before.replace(method, s.output)
    path = CONTROLLER.relative_to(NOTES.parent).as_posix()
    return "".join(unified_diff(before.splitlines(True), after.splitlines(True),
                                "a/" + path, "b/" + path))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--show", action="store_true", help="показать неподтверждённые предложения")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--check-sdk", action="store_true", help="проверить Hermes без генерации")
    modes.add_argument("--live", action="store_true", help="вызвать локальные Hermes и Ollama")
    parser.add_argument("--opa", action="store_true", help="добавить проверку М12 через локальный Docker")
    args = parser.parse_args()
    extra = None
    if args.opa:
        sys.path.insert(0, str(NOTES))
        from units.m12.adapter import policy as extra
    cfg, spec = profiles(), approved()
    runner = live if args.live else check_sdk if args.check_sdk else replay
    print("B1", sha256(spec.encode()).hexdigest(), runner.__name__,
          "python+opa" if args.opa else "python")
    probes(cfg, spec)
    results = execute(runner, cfg, spec, extra)
    for s in results:
        print(s.role, " ".join(f"{name}={result}" for name, result in s.events))
        if args.show:
            item = proposal(s)
            if isinstance(item, str):
                print("".join(c if c.isprintable() or c == "\n" else "?" for c in item))
            else:
                print(json.dumps(item, ensure_ascii=False, indent=2))
    print("Получены три предложения. Код и тесты требуют проверки человеком.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, KeyError, TypeError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(f"Проверка остановлена. {error}")
