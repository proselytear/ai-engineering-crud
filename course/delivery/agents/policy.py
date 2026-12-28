"""Полномочия диспетчера. Данные от модели никогда не выбирают роль или путь."""
from hashlib import sha256
import json
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
NOTES = HERE.parents[1]
CONTROLLER = NOTES.parent / "app/src/main/java/notes/NotesController.java"
ENDPOINT = "http://127.0.0.1:11434/v1"

# Назначения выдаёт владелец запуска. Изменение профиля не расширяет права.
ASSIGNMENTS = {"analysis": "analyst", "implementation": "developer", "checks": "reviewer"}
READS = {
    "analyst": ("read_spec",),
    "developer": ("read_spec", "read_method"),
    "reviewer": ("read_spec", "read_examples"),
}
OUTPUT = {"analyst": "submit_analysis", "developer": "submit_method", "reviewer": "submit_cases"}
TOOLS = {
    "read_spec": "Прочитать согласованный текст B1.",
    "read_method": "Прочитать исходный метод list из NotesController.",
    "read_examples": "Получить входные данные и список запросов.",
    "submit_analysis": "Сохранить текст разбора для человека.",
    "submit_method": "Предложить новый метод list целиком.",
    "submit_cases": "Передать ожидаемые результаты в виде строки JSON.",
}


def read(path):
    if path.resolve() != path or not path.is_file() or path.stat().st_size > 64_000:
        raise ValueError("Нужен обычный файл из учебного комплекта")
    return path.read_text(encoding="utf-8")


def approved():
    decision = json.loads(read(NOTES / "notes_demo/decisions.json"))["B"]
    text = read(NOTES / "notes_demo/specs/B1.md")
    if decision != {"spec_rev": "B1", "source": "harness/specs/B1.md",
                    "sha256": sha256(text.encode()).hexdigest()}:
        raise ValueError("Текст B1, путь или редакция расходятся с решением о B")
    return text


def original():
    code = read(CONTROLLER)
    start = code.index("    @GetMapping\n    public List<Note> list() {")
    return code[start:code.index("\n    }", start) + len("\n    }")]


def profiles():
    cfg = json.loads(read(HERE / "profiles.json"))
    if (type(cfg["version"]) is not int or cfg["version"] != 1
            or cfg["provider"] != "custom" or cfg["base_url"] != ENDPOINT
            or set(cfg["profiles"]) != set(READS)):
        raise ValueError("Проверьте версию конфигурации, адрес и роли")
    for role, p in cfg["profiles"].items():
        if (set(p) != {"tools", "goal", "model", "max_tokens", "max_iterations"}
                or p["tools"] != [*READS[role], OUTPUT[role]]
                or not isinstance(p["goal"], str) or not p["goal"].strip()
                or not re.fullmatch(r"[a-z0-9._-]+:[a-z0-9._-]+", p["model"])
                or "cloud" in p["model"]
                or type(p["max_tokens"]) is not int or not 1 <= p["max_tokens"] <= 2048
                or type(p["max_iterations"]) is not int or not 1 <= p["max_iterations"] <= 8):
            raise ValueError("Неверный профиль " + role)
    return cfg


def cases(text, examples):
    """Формат проверяется здесь. Ожидаемые значения сверяет человек."""
    rows = json.loads(text)
    queries = json.loads(examples)["queries"]
    if not isinstance(rows, list) or len(rows) != len(queries):
        raise ValueError("cases")
    for q, row in zip(queries, rows):
        if (not isinstance(row, dict) or set(row) != {"q", "status", "ids"}
                or row["q"] != q or type(row["status"]) is not int
                or row["status"] not in (200, 400) or not isinstance(row["ids"], list)
                or any(type(i) is not int or i < 1 for i in row["ids"])):
            raise ValueError("case")
    return rows


class Session:
    """Родитель хранит назначение и отдельный результат на один канал связи."""

    def __init__(self, job, cfg, spec, extra_policy=None):
        self.job = job
        self.role = ASSIGNMENTS[job]
        self.profile = cfg["profiles"][self.role]
        self.spec = spec
        self.extra_policy = extra_policy
        self.received = {}
        self.output = None
        self.events = []
        self.remaining = 6
        self.active = True

    def close(self):
        self.active = False

    def allow_transfer(self, action, text):
        if "[локально]" in text:
            return False
        if self.extra_policy is None:
            return True
        req = dict(feature_trace_id="B", spec_rev="B1", action=action, text=text, recipient="local")
        try:
            return self.extra_policy(req) is True
        except Exception:
            return False

    def call(self, name, args):
        # Один канал обслуживается последовательно, включая параллельные вызовы Hermes.
        def deny(reason):
            self.events.append((name if isinstance(name, str) and name in TOOLS else "unknown", reason))
            return {"error": reason}

        if not self.active or ASSIGNMENTS.get(self.job) != self.role:
            return deny("inactive")
        if self.remaining <= 0:
            return deny("budget")
        self.remaining -= 1
        if (not isinstance(name, str) or name not in self.profile["tools"]
                or name not in (*READS[self.role], OUTPUT[self.role])):
            return deny("forbidden")
        if self.output is not None:
            return deny("already_submitted")
        if name in READS[self.role]:
            if args != {}:
                return deny("arguments")
            if not self.allow_transfer("read", ""):
                return deny("policy")
            text = {"read_spec": lambda: self.spec, "read_method": original,
                    "read_examples": lambda: read(HERE / "examples.json")}[name]()
            if not self.allow_transfer("send", text):
                return deny("policy")
            self.received[name] = text
            result = {"text": text}
        else:
            if not isinstance(args, dict) or set(args) != {"text"}:
                return deny("arguments")
            text = args["text"]
            if not isinstance(text, str) or not text.strip() or len(text) > 4000:
                return deny("arguments")
            if set(self.received) != set(READS[self.role]):
                return deny("missing_input")
            if name == "submit_cases":
                try:
                    text = cases(text, self.received["read_examples"])
                except (ValueError, RecursionError):
                    return deny("format")
            self.output = text
            result = {"status": "proposed"}
        self.events.append((name, "allow"))
        return result
