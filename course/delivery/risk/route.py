"""Выбрать маршрут для двух коммитов Git в текущем репозитории."""
import argparse
from base64 import b64decode
import json
from pathlib import Path
from string import hexdigits
import subprocess
from tempfile import TemporaryDirectory

PARSER = Path(__file__).resolve().with_name("SourceMethods.java")
JAVA = "app/src/main/java/notes/"
CONTROLLER = JAVA + "NotesController.java"
LABEL = JAVA + "ChangeRisk.java"
POLICY = (".github/", ".harness/", "course/notes_demo/specs/", "course/notes_demo/decisions.json", "course/delivery/risk/", "course/delivery/agents/",
          "course/delivery/testing/", "course/delivery/governance/")
ROUTES = ("auto", "manual", "block")


def git(*args):
    return subprocess.run(["git", "--no-replace-objects", *args], check=True,
                          capture_output=True, timeout=30).stdout


def check_commit(sha, name):
    if len(sha) not in (40, 64) or any(c not in hexdigits for c in sha):
        raise ValueError(f"{name} требует полный SHA коммита")
    try:
        resolved = git("rev-parse", "--verify", sha + "^{commit}").decode().strip()
    except subprocess.CalledProcessError:
        resolved = None
    if resolved != sha.lower():
        raise ValueError(f"Коммит {name} недоступен")


def diff(base, head):
    if git("rev-parse", "--show-prefix").strip():
        raise ValueError("Запустите команду из корня репозитория")
    check_commit(base, "base")
    check_commit(head, "head")
    try:
        git("merge-base", "--is-ancestor", base, head)
    except subprocess.CalledProcessError as exc:
        raise ValueError("Не подтверждено, что base является предком head") from exc
    # Без обнаружения переименований видим оба пути. NUL не теряет пробелы и переносы.
    raw = git("diff", "--raw", "--no-abbrev", "--no-renames", "--no-ext-diff", "--no-color",
              "--no-textconv", "--ignore-submodules=none", "-z", base, head, "--")
    fields = raw.decode("utf-8").split("\0")
    for pos in range(0, len(fields) - 1, 2):
        old_mode, new_mode, old_id, new_id, status = fields[pos][1:].split()
        yield fields[pos + 1], old_mode, new_mode, old_id, new_id, status


def compare(old_id, new_id):
    # Кандидат не попадает в classpath. Оба исходника читаем прямо из объектов Git.
    with TemporaryDirectory() as work:
        classpath = Path(work).resolve() / "empty"
        classpath.mkdir()
        for name, oid in (("Base.java", old_id), ("Head.java", new_id)):
            if int(git("cat-file", "-s", oid)) > 1_000_000:
                raise ValueError("Контроллер превышает лимит в 1 МБ")
            (Path(work) / name).write_bytes(git("cat-file", "blob", oid))
        try:
            run = subprocess.run(["java", "-Dfile.encoding=UTF-8", "--class-path", str(classpath), "--source", "17",
                                  str(PARSER), "Base.java", "Head.java"],
                                 cwd=work, capture_output=True, timeout=30, check=True)
        except (OSError, subprocess.SubprocessError) as exc:
            raise ValueError("Ошибка разбора Java. Проверьте синтаксис обеих версий и JDK 17+") from exc
        return run.stdout.decode("ascii").splitlines()


def method_change(line):
    key, before, after, nested = line.split("\t")
    method = b64decode(key, validate=True).decode("utf-8")
    levels = {before, after}
    if levels - {"LOW", "HIGH", "UNKNOWN", "ABSENT"} or nested not in {"true", "false"}:
        raise ValueError("Неизвестный ответ анализатора методов")
    risk = "HIGH" if "HIGH" in levels else ("LOW" if levels == {"LOW"} else "UNKNOWN")
    if "ABSENT" in levels:
        route, why = "manual", "Метод добавлен, удалён или изменил сигнатуру"
    elif after == "UNKNOWN" and before != "UNKNOWN":
        route, why = "block", "Метка риска снята или перестала распознаваться"
    elif before == "HIGH" and after == "LOW":
        route, why = "block", "Риск понижен с HIGH до LOW"
    elif "UNKNOWN" in levels:
        route, why = "manual", "Метка не определена в одной из версий"
    elif nested != "false":
        route, why = "manual", "В методе есть локальный или анонимный класс"
    elif risk == "HIGH":
        route, why = "manual", "Уровень HIGH хотя бы в одной версии"
    else:
        route, why = "auto", "Уровень LOW в обеих версиях"
    return dict(path=CONTROLLER, method=method, before=before, after=after,
                risk=risk, route=route, reason=f"{method} · {why}")


def changes(base, head):
    for path, old_mode, new_mode, old_id, new_id, status in diff(base, head):
        if path == LABEL or path.startswith(POLICY):
            yield dict(path=path, route="block", reason=f"Изменена политика выпуска · {path}")
        elif path != CONTROLLER:
            yield dict(path=path, route="manual", reason=f"Файл вне области анализа · {path}")
        elif status in {"A", "D"}:
            yield dict(path=path, route="manual", reason="Контроллер добавлен или удалён")
        elif status != "M" or old_mode != "100644" or new_mode != "100644":
            yield dict(path=path, route="block", reason="Неожиданный тип или режим контроллера")
        elif not git("ls-tree", base, "--", LABEL).startswith(b"100644 blob "):
            yield dict(path=path, route="block", reason="В базе нет определения ChangeRisk")
        else:
            lines = compare(old_id, new_id)
            if not lines or "OUTSIDE" in lines:
                yield dict(path=path, route="manual", reason="Есть изменения вне тел методов")
            for line in lines:
                if line != "OUTSIDE":
                    yield method_change(line)


def decide(base, head):
    try:
        items = list(changes(base, head))
    except (OSError, subprocess.SubprocessError):
        items = [dict(route="block", reason="Не удалось проверить историю или объекты Git")]
    except ValueError as exc:
        items = [dict(route="block", reason=str(exc))]
    if not items:
        items = [dict(route="block", reason="Между коммитами нет изменений")]
    return dict(base=base, head=head,
                route=max((item["route"] for item in items), key=ROUTES.index),
                reasons=[item["reason"] for item in items], changes=items)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("base")
    cli.add_argument("head")
    args = cli.parse_args()
    print(json.dumps(decide(args.base, args.head), indent=2, ensure_ascii=False))
