"""Небольшая нагрузка на свой процесс Notes. Целевой адрес всегда локальный."""
from contextlib import contextmanager
import json
import os
import re
import secrets
import shutil
import subprocess
import time

from isolated import candidate, HERE, copy_of_example


@contextmanager
def local_server(root):
    context = "/load-" + secrets.token_hex(8)
    command = [
        "java", "-jar", "target/notes-api-1.0.0.jar",
        "--server.address=127.0.0.1", "--server.port=0",
        "--server.servlet.context-path=" + context, "--spring.output.ansi.enabled=never",
    ]
    log = root / "startup.log"
    with log.open("wb") as stream:
        process = subprocess.Popen(command, cwd=root, stdout=stream, stderr=subprocess.STDOUT)
        try:
            end = time.monotonic() + 40
            while process.poll() is None and time.monotonic() < end:
                text = log.read_text(encoding="utf-8", errors="replace")
                match = re.search(r"Tomcat started on port (\d+) \(http\) with context path '"
                                  + context + "'", text)
                if match:
                    yield process, {"port": int(match[1]), "context": context}
                    return
                time.sleep(0.1)
            print(log.read_text(encoding="utf-8", errors="replace")[-2000:])
            raise SystemExit("Не удалось подтвердить запуск собственного сервера.")
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=6)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()


def main():
    if not shutil.which("k6"):
        raise SystemExit("Установите k6 и проверьте команду k6 version.")
    with copy_of_example(candidate()) as (root, maven):
        subprocess.run(maven + ["-DskipTests", "package"], cwd=root, check=True, timeout=1800)
        shutil.copy2(HERE / "load.js", root)
        (root / "k6.json").write_text("{}", encoding="utf-8")
        with local_server(root) as (server, instance):
            (root / "instance.json").write_text(json.dumps(instance), encoding="utf-8")
            # Локальные настройки k6 и прокси не должны менять условия опыта.
            env = {key: value for key, value in os.environ.items()
                   if not key.upper().startswith("K6_") and not key.upper().endswith("_PROXY")}
            command = ["k6", "run", "--quiet", "--no-usage-report", "--config", "k6.json", "load.js"]
            if server.poll() is not None:
                raise SystemExit("Сервер остановился до запуска k6.")
            result = subprocess.run(command, cwd=root, env=env, timeout=40)
            if result.returncode or server.poll() is not None:
                raise SystemExit("Прогон не принят. Проверьте запуск, ответы и пороги k6.")


if __name__ == "__main__":
    main()
