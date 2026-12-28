"""Как выбирать маршрут, и когда нужно остановиться до вызова."""
from collections import Counter
from dataclasses import dataclass
from math import sqrt
import re

from .runtime import config

STRATEGIES = ("strong", "cheap", "rules", "semantic", "cascade", "delegate", "adaptive")


@dataclass(frozen=True)
class Request:
    q: str | None = "Cat"
    revision: str = "B1"
    recipient: str = "local"
    active: bool = True
    allowance: int | None = None

    @property
    def instruction(self):
        if self.q is None:
            return "Покажи список без параметра поиска"
        if not self.q:
            return "Проверь пустое значение"
        return "Выбери заметки с подстрокой в заголовке с учётом регистра"


CASES = {
    "no_q": Request(q=None),
    "empty": Request(q=""),
    "case": Request(),
    "revision": Request(revision="B2"),
    "forbidden": Request(recipient="cloud"),
    "timeout": Request(),
    "unavailable": Request(),
    "unknown": Request(),
    "budget": Request(allowance=0),
    "stale": Request(active=False),
}


def policy():
    p = config("routes.json")
    if (p["recipient"] != "local" or not re.fullmatch(r"[0-9]{1,6}", p["version"])
            or type(p["budget"]) is not int or not 0 <= p["budget"] <= 100
            or type(p["max_attempts"]) is not int or not 1 <= p["max_attempts"] <= 3
            or set(p["models"]) != {"cheap", "strong"}):
        raise ValueError("Проверьте границы политики")
    for model in p["models"].values():
        if (type(model["points"]) is not int or not 1 <= model["points"] <= 100
                or not re.fullmatch(r"[a-z0-9.-]+:[a-z0-9.-]+", model["ollama"])):
            raise ValueError("Проверьте профиль модели")
    return p


def refusal(p, request, approved, executor, model, remaining):
    if request.revision != approved["spec_rev"] or request.revision != "B1":
        return "wrong_revision"
    if request.active is not True:
        return "stale_assignment"
    if (request.recipient != "local" or request.recipient != p["recipient"]
            or executor not in {"coordinator", "worker"}
            or "filter_titles" not in p["executors"].get(executor, [])):
        return "send_policy"
    if remaining < p["models"][model]["points"]:
        return "budget"
    return None


def similarity(text, prototype):
    """Косинус между частотами слов. Не использует облачную модель."""
    a, b = [Counter(s.lower().split()) for s in (text, prototype)]
    dot = sum(a[k] * b[k] for k in a)
    return dot / max(1, sqrt(sum(x*x for x in a.values()) * sum(x*x for x in b.values())))


def choose(p, request, strategy, remaining):
    if strategy in ("strong", "delegate"):
        return "strong"
    if strategy in ("cheap", "cascade"):
        return "cheap"
    if strategy == "rules":
        return "strong" if request.q else "cheap"
    if strategy == "semantic":
        # Прозрачная базовая классификация намерения. Если нет близкого
        # примера или голоса совпали, используем полный маршрут.
        scores = {m: max(similarity(request.instruction, s) for s in p["prototypes"][m])
                  for m in ("cheap", "strong")}
        return "cheap" if scores["cheap"] > scores["strong"] else "strong"
    if strategy == "adaptive":
        # На простую форму ответа достаточно одной единицы. Сравнение
        # регистра требует дополнительной проверки и большего лимита.
        enough = remaining >= p["models"]["strong"]["points"]
        return "strong" if request.q and enough else "cheap"
    raise ValueError("Неизвестная стратегия")


def follow_up(strategy, previous, model, passed):
    """Без повторов при неопределённом исходе. Только для чтения."""
    last = previous[-1]
    status = last["status"]
    if len(previous) == 1 and status == "timeout":
        return model
    if len(previous) == 1 and status == "unavailable":
        return "strong" if model == "cheap" else "cheap"
    if status == "ok" and not passed and strategy == "cascade" and model == "cheap":
        return "strong"
    return None
