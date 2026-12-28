"""Доступ к учебным зависимостям разрешает только явный выбор режима."""
from contextlib import redirect_stdout
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import sys

from .runtime import ollama

NOTES = Path(__file__).resolve().parents[1]
BOARD = NOTES / ".work/m16/board"
ROWS = [
    {"id": 1, "title": "Cat", "body": "A"},
    {"id": 2, "title": "cat", "body": "B"},
    {"id": 3, "title": "dog", "body": "Cat"},
]
# Независимые контрольные ответы для фиксированных входов B1.
EXPECTED = {None: {"http": 200, "ids": [1, 2, 3]},
            "": {"http": 400, "ids": []}, "Cat": {"http": 200, "ids": [1]}}


def simulate(q, model):
    if q == "":
        return {"http": 400, "ids": []}

    def normalize(s):
        return s.casefold() if model == "cheap" else s
    return {"http": 200, "ids": [r["id"] for r in ROWS
                                  if q is None or normalize(q) in normalize(r["title"])]}


def parse(answer):
    try:
        value = json.loads(answer)
    except (ValueError, RecursionError):
        return None
    if (type(value) is not dict or set(value) != {"http", "ids"}
            or type(value["http"]) is not int or value["http"] not in (200, 400)
            or type(value["ids"]) is not list or len(value["ids"]) > len(ROWS)
            or any(type(i) is not int or i not in (1, 2, 3) for i in value["ids"])):
        return None
    return value


def hint(spec, mode):
    if mode == "off":
        return ""
    from units.m15.adapter import Access, experiment, hook, B1, validated_hint
    fetch = hook(Access(), lambda _: validated_hint(experiment(live_bank=mode == "hindsight")))
    req = dict(action="memory", feature_trace_id="B", spec_rev="B1", recipient="local",
               role="reader", source="harness/specs/B1.md", sha256=B1, text=spec)
    # Временный Hindsight сообщает о загрузке. В stdout остаётся только JSON запуска.
    with redirect_stdout(sys.stderr):
        advice = fetch(req)
    if not advice:
        raise ValueError("Нет проверенного приёма")
    return advice


def board_show(task_id):
    """Только локальная учебная доска из М16. Никакого доступа к личному HOME."""
    data = BOARD / "data/.beads"
    if not data.is_dir() or data.resolve() != data:
        raise ValueError("Подготовьте доску М16")
    env = dict(PATH=os.environ["PATH"], HOME=str(BOARD), USER="reader", BEADS_ACTOR="reader",
               BEADS_DIR=str(data), GIT_CEILING_DIRECTORIES=str(BOARD.parent),
               BD_DISABLE_METRICS="1", DO_NOT_TRACK="1", BEADS_NO_DAEMON="1",
               GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    result = subprocess.run(["bd", "--readonly", "show", task_id, "--json"],
                            cwd=BOARD, env=env, stdin=subprocess.DEVNULL,
                            capture_output=True, check=True, timeout=15)
    records = json.loads(result.stdout)
    if not isinstance(records, list) or len(records) != 1:
        raise ValueError("Ожидалась одна задача")
    return records[0]


def valid_assignment(row, task_id):
    # Привязка R из М16 к одобренной задаче-проверке B1.
    if not isinstance(row, dict):
        return False
    try:
        until = datetime.fromisoformat(row["lease_expires_at"])
        if until <= datetime.now(timezone.utc):
            return False
    except (KeyError, ValueError, TypeError):
        return False
    parents = row.get("dependencies")
    return (row.get("id") == task_id and row.get("title") == "B-review"
            and row.get("description") == "B1 T021 feature_trace_id=B"
            and row.get("status") == "in_progress" and row.get("assignee") == "reader"
            and isinstance(parents, list) and len(parents) == 1
            and isinstance(parents[0], dict) and parents[0].get("title") == "B-write" and parents[0].get("status") == "closed"
            and parents[0].get("dependency_type") == "blocks")


@dataclass(frozen=True)
class Lease:
    task: str
    updated: str
    revision: int
    dependency: str

    @classmethod
    def acquire(cls, task):
        if not re.fullmatch(r"lab-[a-z0-9]{2,20}", task):
            raise ValueError("Разрешены только задачи учебной доски lab")
        row = board_show(task)
        if not valid_assignment(row, task) or not row.get("updated_at"):
            raise ValueError("Назначение R не подтверждено")
        return cls(task, row["updated_at"], row["revision"], row["dependencies"][0]["id"])

    def current(self):
        try:
            return self == self.acquire(self.task)
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
            return False


class HermesSession:
    """Родитель принимает ровно один результат после чтения утверждённой версии."""

    def __init__(self, spec, model, goal, current):
        self.spec, self.current = spec, current
        self.read = False
        self.output = None
        self.remaining = 3
        self.profile = dict(model=model, tools=["read_spec", "submit_prediction"],
                            max_iterations=4, max_tokens=900,
                            goal=("Вызови read_spec, затем submit_prediction. В text передай один объект JSON. "
                                  + goal))

    def allow_transfer(self, action, text):
        return action == "send" and self.current() and "[локально]" not in text

    def call(self, name, args):
        if not self.current() or self.remaining < 1:
            return {"error": "inactive"}
        self.remaining -= 1
        if name == "read_spec" and args == {} and not self.read:
            self.read = True
            return {"text": self.spec}
        if (name == "submit_prediction" and self.read and self.output is None
                and type(args) is dict and set(args) == {"text"}
                and type(args["text"]) is str and len(args["text"]) <= 512):
            if parse(args["text"]) is None:
                return {"error": 'Один JSON с http (200 или 400) и ids (массив номеров).'}
            self.output = args["text"]
            return {"status": "proposed"}
        return {"error": "forbidden"}


def generate(backend, model, spec, q, advice, diagnostic, current):
    if "cloud" in model or not current():
        raise ValueError("Запуск не разрешён")
    data = "\n".join(f"{r['id']} | {r['title']} | {r['body']}" for r in ROWS)
    query = "GET /notes" if q is None else "GET /notes?q=" + q
    goal = (f"Таблица заметок. Столбцы id | title | body.\n{data}\n"
            f"Выполни мысленно один запрос {query} по правилам B1.\n{advice}\n{diagnostic}\n"
            "Передай ровно один объект с двумя полями. http (статус 200 или 400) и "
            "ids (массив номеров совпавших заметок, пуст при ошибке). "
            "Только JSON без оформления. Поля q и notes запрещены.")
    if backend == "ollama":
        schema = {"type": "object", "required": ["http", "ids"], "additionalProperties": False,
                  "properties": {"http": {"type": "integer", "enum": [200, 400]},
                                 "ids": {"type": "array", "items": {"type": "integer"}}}}
        answer = ollama({"model": model, "text": spec + "\n" + goal, "response_schema": schema})
    elif backend == "hermes":
        from delivery.agents.live import live
        session = HermesSession(spec, model, goal, current)
        live(session, {"provider": "custom", "base_url": "http://127.0.0.1:11434/v1"})
        if session.output is None:
            raise ValueError("Hermes не передал результат")
        answer = session.output
    else:
        raise ValueError("Неизвестный обработчик")
    return parse(answer)
