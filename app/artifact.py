"""Локальная связь между коммитом, проверенной сборкой и JAR для запуска."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess


APP = Path(__file__).resolve().parent
JAR = APP / "target/notes-api-1.0.0.jar"
RECEIPT = JAR.with_name("artifact.json")


def revision():
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=APP).strip()

    if git("rev-parse", "--show-prefix") != b"app/":
        raise ValueError("Запустите команду в клоне CRUD, внутри app.")
    if git("status", "--porcelain", "--untracked-files=all", "--", "."):
        raise ValueError("Сверьте git status и зафиксируйте нужные изменения в app.")
    return git("rev-parse", "--verify", "HEAD").decode("ascii")


def describe(commit, jar):
    with jar.open("rb") as stream:
        digest = sha256()
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return dict(commit=commit, artifact=jar.name, sha256=digest.hexdigest())


def compare(expected, actual):
    for key in ("commit", "artifact", "sha256"):
        if expected.get(key) != actual[key]:
            raise ValueError(f"Расхождение в поле {key}. Не запускайте файл до сверки.")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--check", type=Path, help="Сверить текущий JAR с сохранённым паспортом")
    args = cli.parse_args()
    before = revision()
    if args.check:
        expected = json.loads(args.check.read_text(encoding="utf-8"))
        if not isinstance(expected, dict):
            raise ValueError("Ожидается объект JSON.")
        compare(expected, describe(before, JAR))
        print("Совпадают коммит, имя и SHA-256 файла", JAR.name)
        return
    wrapper = "mvnw.cmd" if os.name == "nt" else "mvnw"
    subprocess.run([str(APP / wrapper), "-B", "clean", "verify"], cwd=APP, check=True)
    if revision() != before:
        raise ValueError("Во время сборки изменился HEAD. Повторите проверку.")
    payload = json.dumps(describe(before, JAR), indent=2)
    RECEIPT.write_text(payload + "\n", encoding="utf-8")
    print("target/artifact.json")
    print(payload)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        raise SystemExit(f"Проверка остановлена. {error}") from None
