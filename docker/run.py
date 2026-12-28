"""Entry points for the student working tree, independent of the host toolchain."""
from argparse import ArgumentParser
from http.client import HTTPConnection, HTTPException
import json
from pathlib import Path
import shutil
from subprocess import CalledProcessError, PIPE, check_output, run
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
APP, COURSE = ROOT / "app", ROOT / "course"
PYTHON = (sys.executable, "-B")
MAVEN = ("sh", "mvnw", "-B", "-ntp")
TESTS = {
    "test-unit": "NotesUnitTest",
    "test-integration": "NotesIntegrationTest",
    "test-e2e": "NotesE2ETest",
    "test-architecture": "NotesArchitectureTest",
    "test-property": "NotesPropertyTest",
}


def command(cwd, *args):
    print("+", cwd.name, *args, flush=True)
    run(args, cwd=cwd, check=True)


def doctor():
    for executable, flag in [("git", "--version"), ("python3", "--version"),
                             ("java", "-version"), ("javac", "-version"), ("k6", "version")]:
        command(ROOT, executable, flag)
    command(ROOT, "git", "rev-parse", "--short", "HEAD")
    for folder in [COURSE, APP, Path.home()]:
        with TemporaryDirectory(dir=folder):
            pass
    checks = run([*PYTHON, "course.py", "verify"], cwd=COURSE, stdout=PIPE, text=True)
    if checks.returncode:
        print(checks.stdout)
        sys.exit(checks.returncode)
    print("OK. Вижу Git, исходники, каталог решений и кеш. Сервер проверяет smoke.")


def smoke():
    conn = HTTPConnection("app", 8080, timeout=5)
    try:
        conn.request("GET", "/notes")
        response = conn.getresponse()
        data = json.load(response)
        if response.status != 200 or not isinstance(data, list):
            raise ValueError("ожидался список")
    except (OSError, ValueError, HTTPException) as exc:
        sys.exit(f"Нет ожидаемого ответа Notes. Выполните docker compose up -d --build --wait. {exc}")
    finally:
        conn.close()
    print(f"GET /notes 200, записей {len(data)}")


def first_note():
    """Создать одну учебную запись и запросить ровно её, не трогая другие заметки."""
    conn = HTTPConnection("app", 8080, timeout=5)
    try:
        payload = json.dumps({"title": "  ", "body": "draft"})
        print("POST /notes", payload)
        conn.request("POST", "/notes", payload, {"Content-Type": "application/json"})
        response = conn.getresponse()
        note = json.load(response)
        print("POST", response.status, json.dumps(note, ensure_ascii=False))
        if response.status != 201 or not isinstance(note, dict) or type(note.get("id")) is not int:
            sys.exit("Нет подтверждения создания с номером. Сравните текущую версию с исходной.")
        path = f"/notes/{note['id']}"
        conn.request("GET", path)
        response = conn.getresponse()
        result = json.load(response)
        print("GET", path, response.status, json.dumps(result, ensure_ascii=False))
        if (response.status != 200 or not isinstance(result, dict)
                or result.get("id") != note["id"] or type(result.get("title")) is not str):
            sys.exit("Не удалось подтвердить чтение той же заметки с текстовым заголовком.")
        print("Длина title при чтении:", len(result["title"]))
    except (OSError, ValueError, HTTPException) as exc:
        sys.exit(f"Проверьте docker compose ps и версию приложения. {exc}")
    finally:
        conn.close()


def ci():
    # Mirrors .github/workflows/check.yml. The two reference suites require START.
    command(ROOT, *PYTHON, "-m", "unittest", "observability.test_signals", "observability.test_routes")
    checks = run([*PYTHON, "course.py", "verify"], cwd=COURSE, stdout=PIPE, text=True)
    if checks.returncode:
        print(checks.stdout)
        sys.exit(checks.returncode)
    command(COURSE, *PYTHON, "rehearse.py")
    command(COURSE, *PYTHON, "-m", "unittest", "notes_demo.test_runtime",
            "notes_demo.test_routing", "pipeline_test", "units.m09.test_compatible")
    for folder in ("checks", "delivery/governance"):
        command(COURSE, *PYTHON, "-m", "unittest", "discover", "-s", folder)
    command(COURSE, *PYTHON, "pipeline.py", "check", "--mcp", "--retrieve", "--memory")
    with TemporaryDirectory() as tmp:
        practice = Path(tmp, "course")
        practice.mkdir()
        start = check_output([*PYTHON, "reference/restore.py", "START"], cwd=APP, text=True)
        shutil.move(start.strip(), practice.parent / "app")
        for folder in ("delivery", "notes_demo"):
            shutil.copytree(COURSE / folder, practice / folder)
        for folder in ("delivery/agents", "delivery/risk"):
            command(practice, *PYTHON, "-m", "unittest", "discover", "-s", folder)
    command(APP, *PYTHON, "-m", "unittest", "test_artifact")
    command(APP, *MAVEN, "clean", "verify")


def release():
    command(APP, *PYTHON, "artifact.py")
    command(APP, *PYTHON, "artifact.py", "--check", "target/artifact.json")
    digest = json.loads((APP / "target/artifact.json").read_text())["sha256"]
    demo = [*PYTHON, "delivery/governance/rollout.py", "demo", "--sha256", digest]
    command(COURSE, *demo)
    result = run([*demo, "--bad-metric"], cwd=COURSE, stdout=PIPE, text=True)
    print(result.stdout)
    events = [json.loads(line) for line in result.stdout.splitlines()]
    if (result.returncode != 2 or not events or events[-1].get("step") != "rolled_back"
            or events[-1].get("sha256") != digest
            or events[-1].get("verified_title") != "stable"
            or not any(e.get("step") == "stop" and e.get("sampled") == 2
                       and "404" in e.get("reason", "") for e in events)):
        sys.exit("Нет подтверждения отката после контрольного отказа.")


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=[*TESTS, "test", "test-mutation", "test-load",
                                           "doctor", "smoke", "first-note", "ci", "verify", "release-check"])
    task = parser.parse_args().action
    if task in TESTS:
        command(APP, *MAVEN, "test", "-Dtest=" + TESTS[task])
    elif task == "test":
        command(APP, *MAVEN, "clean", "verify")
    elif task == "test-mutation":
        command(APP, *MAVEN, "clean", "test-compile", "org.pitest:pitest-maven:mutationCoverage")
    elif task == "test-load":
        command(COURSE, *PYTHON, "delivery/testing/load.py")
    elif task == "doctor":
        doctor()
    elif task == "first-note":
        first_note()
    elif task == "smoke":
        smoke()
    elif task == "release-check":
        release()
    else:
        ci()
        if task == "verify":
            command(COURSE, *PYTHON, "delivery/testing/load.py")


if __name__ == "__main__":
    try:
        main()
    except CalledProcessError as error:
        sys.exit(error.returncode)
    except OSError as error:
        sys.exit(f"Операция остановлена. {error}")
