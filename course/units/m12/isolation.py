"""Запуск инструмента М09 в контейнере с обменом только по stdin/stdout."""
import json
from pathlib import Path

from notes_demo import spec_path
from units.m12.adapter import HERE, container

IMAGE = "python:3.12.10-slim-bookworm"
SERVER_PATH = "/lesson/units/m09/server.py"
NEIGHBOUR = (HERE / "probe.txt", "/lesson/extra.txt")
PYTHON = ["python", "-I", "-B", "-S"]


def mounts():
    from units.m09.adapter import SERVER
    return [(SERVER, SERVER_PATH), (spec_path("B1"), "/lesson/notes_demo/specs/B1.md")]


def isolated_read(rev):
    from units.m09.adapter import META
    if rev != "B1":
        raise ValueError("В этом профиле доступна B1")
    req = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
           "params": {"_meta": META, "name": "read_spec", "arguments": {"rev": rev}}}
    wire = (json.dumps(req) + "\n").encode()
    raw = container(IMAGE, mounts(), [*PYTHON, SERVER_PATH], wire)
    reply = json.loads(raw)
    if (reply.get("jsonrpc") != "2.0" or type(reply.get("id")) is not int
            or reply["id"] != 1 or "error" in reply):
        raise ValueError("Ответ сервера М09 не соответствует запросу")
    result = reply["result"]
    if result.get("resultType") != "complete" or result.get("isError") is not False:
        raise ValueError("Чтение через М09 завершилось ошибкой")
    block, = result["content"]
    if block["type"] != "text":
        raise ValueError("Ожидался текстовый блок М09")
    doc = json.loads(block["text"])
    if (doc["rev"] != rev or doc["source"] != "harness/specs/B1.md"
            or not doc["text"].startswith("# B1. ")):
        raise ValueError("М09 вернул другую редакцию")
    # Контрольная сумма из решения М11 проверяется в notes_demo.
    return doc["text"]


# Одна команда с теми же правами в двух процессах. Различается одно подключение.
PROBE = Path(__file__).with_name("probe.py").read_text(encoding="utf-8")


def check_isolation():
    args = [*PYTHON, "-c", PROBE]
    if container(IMAGE, [*mounts(), NEIGHBOUR], args).strip() != b"M12-SYNTHETIC-NEIGHBOUR":
        raise ValueError("Не прочитан учебный соседний файл в контрольном запуске")
    if container(IMAGE, mounts(), args).strip() != b"absent":
        raise ValueError("В рабочем профиле виден соседний файл")
    print("Контроль: соседний файл читается при подключении. "
          "Изоляция: B1 только для чтения, соседний файл не виден, маршрута IPv4 по умолчанию нет.")
