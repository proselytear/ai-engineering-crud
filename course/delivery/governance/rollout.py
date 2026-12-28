"""Локальная репетиция поставки одного JAR. Внешних целей и команд деплоя нет."""
import argparse
from contextlib import contextmanager
from hashlib import sha256
from http.client import HTTPConnection, HTTPException
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

EXAMPLE = Path(__file__).resolve().parents[3] / "app/target/notes-api-1.0.0.jar"


def event(step, **values):
    print(json.dumps({"step": step, **values}, ensure_ascii=False), flush=True)


def check(condition, message):
    if not condition:
        raise ValueError(message)


def digest(jar):
    return sha256(jar.read_bytes()).hexdigest()


class Instance:
    def __init__(self, process, port, context):
        self.process, self.port, self.context = process, port, context

    def request(self, suffix="", payload=None, expected=200):
        check(self.process.poll() is None, "Экземпляр остановился")
        connection = HTTPConnection("127.0.0.1", self.port, timeout=4)
        try:
            path = self.context + "/notes" + suffix
            if payload is None:
                connection.request("GET", path)
            else:
                connection.request("POST", path, json.dumps(payload).encode(),
                                   {"Content-Type": "application/json"})
            response = connection.getresponse()
            body = response.read(64_000)
            check(response.status == expected, f"GET/POST /notes{suffix} · ожидали {expected}, получен {response.status}")
            return json.loads(body) if expected != 400 else None
        finally:
            connection.close()


@contextmanager
def serve(name, jar, expected):
    with TemporaryDirectory(prefix="notes-" + name + "-") as folder:
        root = Path(folder)
        shutil.copyfile(jar, root / "application.jar")
        actual = digest(root / "application.jar")
        check(actual == expected, f"{name} · SHA-256 копии не совпадает с ожидаемым")
        context = "/" + secrets.token_hex(12)
        command = ["java", "-jar", "application.jar", "--server.address=127.0.0.1",
                   "--server.port=0", "--spring.output.ansi.enabled=never",
                   "--server.servlet.context-path=" + context]
        env = {k: os.environ[k] for k in ("PATH", "JAVA_HOME", "LANG") if k in os.environ}
        env["HOME"] = str(root)
        log = root / "server.log"
        with log.open("wb") as stream:
            process = subprocess.Popen(command, cwd=root, env=env, stdin=subprocess.DEVNULL,
                                       stdout=stream, stderr=subprocess.STDOUT)
            try:
                deadline = time.monotonic() + 45
                while process.poll() is None and time.monotonic() < deadline:
                    match = re.search(r"Tomcat started on port (\d+) \(http\) with context path '"
                                      + context + "'", log.read_text(encoding="utf-8", errors="replace"))
                    if match:
                        server = Instance(process, int(match[1]), context)
                        check(server.request() == [], "При запуске ожидался пустой список")
                        event("ready", instance=name, port=server.port, sha256=actual)
                        yield server
                        return
                    time.sleep(0.1)
                raise ValueError(f"{name} · нет готовности собственного процесса")
            finally:
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=8)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait()


def stage(jar, expected, contract):
    with serve("staging", jar, expected) as server:
        titles = ["My Git", "git", "Notes", "GitHub"]
        for title in titles:
            server.request(payload={"title": title, "body": "Git"}, expected=201)
        check([n["title"] for n in server.request()] == titles, "Список без фильтра изменился")
        if contract == "B1":
            check([n["id"] for n in server.request("?q=Git")] == [1, 4],
                  "B1 · ожидались id 1 и 4 по title с учётом регистра")
            server.request("?q=", expected=400)
        event("staging_passed", contract=contract, sha256=expected)


def seed(server, name):
    created = server.request(payload={"title": name, "body": ""}, expected=201)
    check(created["id"] == 1, "Некорректный id после записи")


def probe(server, name, bad=False):
    note = server.request("/99999" if bad else "/1")
    check(note["title"] == name, f"Ответил неожиданный экземпляр вместо {name}")


def canary(jar, expected, previous, previous_digest, bad_metric):
    with serve("stable", previous, previous_digest) as stable:
        seed(stable, "stable")
        probe(stable, "stable")
        sampled = 0
        try:
            with serve("canary", jar, expected) as candidate:
                seed(candidate, "canary")
                event("window", candidate_percent=20, probes=10, allowed_errors=0)
                for i in range(1, 11):
                    if i % 5 == 0:
                        sampled += 1
                        probe(candidate, "canary", bad=bad_metric and sampled == 2)
                    else:
                        probe(stable, "stable")
                # После повышения доли следующая проверка идёт только кандидату.
                probe(candidate, "canary")
                event("promoted", candidate_percent=100, sampled=sampled, errors=0, sha256=expected)
                return 0
        except (OSError, ValueError, HTTPException, KeyError, TypeError) as exc:
            # Здесь процесс кандидата уже остановлен. Успех отката требует ответа stable.
            event("stop", reason=str(exc), sampled=sampled, errors=1)
            probe(stable, "stable")
            event("rolled_back", candidate_percent=0, stable_percent=100,
                  verified_title="stable", sha256=previous_digest)
            return 2


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=["demo", "staging", "canary"])
    parser.add_argument("--jar", type=Path, default=EXAMPLE)
    parser.add_argument("--sha256")
    parser.add_argument("--contract", choices=["starter", "B1"], default="starter")
    parser.add_argument("--previous", type=Path)
    parser.add_argument("--previous-sha256")
    parser.add_argument("--bad-metric", action="store_true")
    args = parser.parse_args()
    if args.phase != "demo" and not args.sha256:
        parser.error("Нужен заранее вычисленный --sha256")
    if bool(args.previous) != bool(args.previous_sha256):
        parser.error("Для предыдущей версии нужны --previous и --previous-sha256 вместе")
    if args.phase == "staging" and args.bad_metric:
        parser.error("Плохая метрика относится к canary")
    actual = digest(args.jar)
    expected = args.sha256 if args.sha256 is not None else actual
    check(actual == expected, "SHA-256 артефакта не совпадает")
    if args.phase != "canary":
        stage(args.jar, expected, args.contract)
    if args.phase != "staging":
        event("baseline", same_jar=args.previous is None)
        return canary(args.jar, expected, args.previous or args.jar,
                      args.previous_sha256 or expected, args.bad_metric)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, HTTPException, KeyError, TypeError) as error:
        event("blocked", reason=str(error))
        sys.exit(1)
