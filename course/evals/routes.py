"""Проверка семи стратегий на одинаковых входах B1. Внешние модели не используются."""
from __future__ import annotations

import argparse
from hashlib import sha256
import sys

from check import BASELINE, project_argument, project_versions
from eval_io import ERRORS, Mismatch, execute_python, expect, parse, reason, save_report
from route_oracle import PAIRS, controls, summarize, validate


def preflight(root):
    spec = (root / "course/notes_demo/specs/B1.md").read_bytes()
    expect(sha256(spec).hexdigest() == BASELINE["B"]["spec_sha256"], "B1.sha256")
    return project_versions(root)


def execute(root, pair):
    strategy, case = pair
    proc = execute_python(root / "course", "-m", "notes_demo.routing", "--case", case,
                          "--strategy", strategy, "--backend", "simulation", timeout=10)
    expect(proc.returncode in (0, 2), "process")
    expect(len(proc.stdout) <= 65536, "record_size")
    return proc.returncode, parse(proc.stdout)


def evaluate(root, versions, negative):
    records, failures, seen = {}, [], set()
    commit = versions["project"]["commit"]
    for pair in PAIRS:
        try:
            code, record = execute(root, pair)
            validate(pair, code, record, commit, seen)
            records[pair] = record
            continue
        except ERRORS as error:
            failure = reason(error)
        failures.append(dict(strategy=pair[0], case=pair[1], failed_check=failure))
        print("FAIL", *pair, failure)

    expect(preflight(root) == versions, "version_changed")
    result = dict(suite="project-routes", mode="simulation", versions=versions, passed=len(records),
                  total=len(PAIRS), failures=failures, records=list(records.values()))
    print(f"{len(records)}/{len(PAIRS)} simulation B1")
    if failures:
        return result, 1

    result["summary"] = summarize(records)
    print("strategy     accept reject hold calls points points/accept")
    for strategy, s in result["summary"].items():
        ratio = s["points_per_accepted"]
        price = f"{ratio:.2f}" if ratio is not None else "n/a"
        print(f"{strategy:12} {s['accepted']:6} {s['rejected']:6} {s['held']:4} "
              f"{s['attempts']:5} {s['total_points']:6} {price:>13}")
    if negative:
        checks = list(controls(records, commit))
        result["negative_controls"] = checks
        for test in checks:
            print("DETECTED" if test["passed"] else "FAIL", test["control"], test["detected"])
        count = sum(test["passed"] for test in checks)
        print(f"{count}/{len(checks)} negative controls")
        return result, int(count != len(checks))
    return result, 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    project_argument(parser)
    parser.add_argument("--negative-controls", action="store_true", help="Проверить и сам оценщик")
    args = parser.parse_args()
    root = args.project.resolve()
    try:
        versions = preflight(root)
        for name, info in versions.items():
            if info["dirty"]:
                print(f"В {name} есть незаписанные правки. Коммит описывает только часть входа.")
        result, status = evaluate(root, versions, args.negative_controls)
        print(save_report("routes-", result))
        return status
    except ERRORS as error:
        parser.error(f"{reason(error)}. Проверьте версии проекта и Evals.")


if __name__ == "__main__":
    sys.exit(main())
