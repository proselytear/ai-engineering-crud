"""Независимые пары коммитов во временном репозитории. Запускаем настоящий CLI."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

if __package__:
    from .route import CONTROLLER, LABEL
else:
    from route import CONTROLLER, LABEL

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
SOURCE = (ROOT / CONTROLLER).read_text(encoding="utf-8")
DEFINITION = (ROOT / LABEL).read_text(encoding="utf-8")
LOW = "    @ChangeRisk(ChangeRisk.Level.LOW)\n"
HIGH = "    @ChangeRisk(ChangeRisk.Level.HIGH)\n"


def edit(source, old, new):
    if old not in source:
        raise ValueError(f"В примере не найден фрагмент {old!r}")
    return source.replace(old, new, 1)


def low(source):
    return edit(source, "return List.copyOf(notes.values());",
                "List<Note> snapshot = List.copyOf(notes.values());\n        return snapshot;")


def high(source):
    return edit(source, "if (notes.remove(id) == null) {",
                "Note removed = notes.remove(id);\n        if (removed == null) {")


def examples():
    unlabelled = edit(SOURCE, LOW, "")
    yield "LOW", SOURCE, low(SOURCE), "auto"
    yield "HIGH", SOURCE, high(SOURCE), "manual"
    yield "UNKNOWN", unlabelled, low(unlabelled), "manual"
    yield "REMOVED", SOURCE, low(unlabelled), "block"
    yield "DOWNGRADE", SOURCE, edit(SOURCE, HIGH, LOW), "block"
    yield "MIXED", SOURCE, high(low(SOURCE)), "manual"


class Sample:
    def __init__(self, path):
        self.path = Path(path)
        # Не наследуем индекс, рабочее дерево и настройки из вызывающего Git hook.
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
        self.git("init", "--quiet")

    def git(self, *args):
        return subprocess.check_output(
            ["git", "-c", "user.name=Demo", "-c", "user.email=demo@example.invalid", *args],
            env=self.env, cwd=self.path, timeout=15, text=True).strip()

    def snapshot(self, source, parent=None, extra=None):
        files = {CONTROLLER: source, LABEL: DEFINITION, **(extra or {})}
        for name, value in files.items():
            dest = self.path / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(value, encoding="utf-8")
        self.git("add", "--", *files)
        parents = ["-p", parent] if parent else []
        return self.git("commit-tree", self.git("write-tree"), *parents, "-m", "Sample")

    def run(self, base, head):
        output = subprocess.check_output(
            [sys.executable, "-B", str(HERE / "route.py"), base, head],
            env=self.env, cwd=self.path, timeout=60)
        return json.loads(output.decode("utf-8"))


def evaluate(before, after, extra=None):
    with TemporaryDirectory() as work:
        sample = Sample(work)
        base = sample.snapshot(before)
        head = sample.snapshot(after, base, extra)
        return sample.run(base, head)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--json", action="store_true", help="Показать полные решения")
    results = {}
    ok = True
    args = cli.parse_args()
    for name, before, after, expected in examples():
        report = evaluate(before, after)
        results[name] = report
        ok = ok and report["route"] == expected
        if not args.json:
            print(f"{name:10} {report['route']:7}", " · ".join(report["reasons"]))
    if args.json:
        print(json.dumps(results, ensure_ascii=False, indent=2))
    raise SystemExit(0 if ok else 1)
