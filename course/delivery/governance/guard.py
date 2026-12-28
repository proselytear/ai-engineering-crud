"""Проверка результата из отдельной доверенной копии перед выбором задания."""
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys

NOTES = Path(__file__).resolve().parents[2]
CONTROLLER = "app/src/main/java/notes/NotesController.java"
ROUTES = ("auto", "manual", "block")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def approved_spec():
    raw = (NOTES / "notes_demo/specs/B1.md").read_bytes()
    digest = sha256(raw).hexdigest()
    rule = json.loads((NOTES / "notes_demo/decisions.json").read_text(encoding="utf-8"))["B"]
    require(rule == dict(spec_rev="B1", source="harness/specs/B1.md", sha256=digest),
            "Согласование B1 не соответствует доверенному тексту")
    return digest


def validate(report, base, head, trusted, contract):
    for sha in (base, head, trusted):
        require(re.fullmatch(r"[a-f0-9]{40}", sha), "Ожидается полный SHA GitHub")
    require(base != head and report["base"] == base and report["head"] == head,
            "Решение получено для другой пары коммитов")
    require(contract in ("starter", "B1"), "Выберите известный контракт")
    items = report["changes"]
    require(isinstance(items, list) and items, "Нет подтверждённых изменений")
    require(report["reasons"] == [item["reason"] for item in items], "Причины решения расходятся")
    for item in items:
        require(item["route"] in ROUTES, "Неизвестный маршрут")
        if item["route"] == "auto":
            require(item["path"] == CONTROLLER and item["method"] and
                    item["before"] == item["after"] == item["risk"] == "LOW",
                    "Нет подтверждения LOW в обеих версиях метода")
    route = max((item["route"] for item in items), key=ROUTES.index)
    require(report["route"] == route, "Нарушен приоритет маршрутов")
    require(route != "block", "Маршрут block запрещает продолжение")
    return dict(route=route, base=base, trusted=trusted, contract=contract)


def main():
    report = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    digest = approved_spec()
    with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as summary:
        print(f"Approved B1 SHA-256 `{digest}`", file=summary)
        # В путях и сигнатурах может быть произвольный текст кандидата.
        print("\n    " + json.dumps(report, ensure_ascii=False)[:32000], file=summary)
    outputs = validate(report, os.environ["BASE"], os.environ["GITHUB_SHA"],
                       os.environ["TRUSTED"], os.environ["CONTRACT"])
    with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as result:
        for name, value in outputs.items():
            print(f"{name}={value}", file=result)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, TypeError, OSError) as exc:
        sys.exit(f"Поставка остановлена. {exc}")
