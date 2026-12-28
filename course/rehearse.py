"""Проверка последовательного маршрута в отдельных локальных клонах Git."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
# Известные наблюдения из контрольных примеров. Код 0 с пустым выводом недостаточен.
EXAMPLES = {
    "intro": "GET вернул '  ', длина 2",
    "m01": "Версия про один пробел",
    "m02": "По нему нельзя судить о PUT",
    "m03": "POST и возможный PUT выглядят одинаково",
    "m04": "обрыв и превышение бюджета отклонены",
    "m05": "Учебная подмена обнаружена. PUT-08",
    "m06": "PUT/400: нет шага в plan.md",
    "m07": "Контроль обнаружен при том же статусе",
    "m08": "На образце проверка различила версии",
    "m09": "Проверка допуска отклонила B2",
    "m10": "B2 не согласована",
    "m11": "Без номера: ok/complete | ручной выбор 0",
    "m12": "другой адресат: allow / deny | read=1 local=0 preview=0 | send_policy",
    "m13": "B1=REVOKED sends=0",
    "m14": "Допуск, отзыв и повторный допуск. B2 закрыта",
    "m15": "Recall after | A-pair",
    "m16": "Два авторских отчёта | передач инженеру 0",
    "m17": "Верный принят, поиск по body отклонён",
    "m18": "Передача проверена на записи",
    "u01": "Для Av метка Y допустима, но ошибочна",
    "u02": "При 128 помещается, при 127 нет",
    "u03": "keep-base",
    "u04": "GET без выбора обнаружен в записи 3",
    "u05": "автоматический повтор и замена остановлены",
    "u06": "B2 остановлена до чтения",
    "u07": "canary: ROLLBACK",
    "u08": "other: две версии, прямой контроль и пять случаев сверены",
    "outro": "C1 /notes?q=Map&limit=2 200 [2, 3]",
}
FIELDS = ("Прогноз", "Наблюдение", "Решение", "Передача")
VERIFIED = "запись проверена, record"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def command(folder, *args, expected=0, contains=""):
    # Не наследуем пользовательские M13_WORK, U03_WORK, U07_WORK и PYTHONPATH.
    env = {k: v for k, v in os.environ.items()
           if k.upper() in {"PATH", "LANG", "LC_ALL", "WINDIR", "SYSTEMROOT", "TEMP", "TMP", "TMPDIR"}}
    env.update(PYTHONUTF8="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
    proc = subprocess.run(args, cwd=folder, env=env, encoding="utf-8", capture_output=True,
                          timeout=60, errors="replace")
    if proc.returncode != expected or contains not in proc.stdout + proc.stderr:
        raise ValueError(f"{' '.join(map(str, args[1:]))} → код {proc.returncode}. "
                         f"Ожидались код {expected} и {contains!r}.\n{proc.stderr[-400:]}")
    return proc.stdout


def cli(folder, *args, script="course.py", **expect):
    return command(folder, sys.executable, "-B", script, *args, **expect)


def clean_copy(parent, name, revision):
    target = parent / name
    command(parent, "git", "clone", "-q", "--local", "--no-hardlinks", "--no-checkout", ROOT, target)
    command(target, "git", "checkout", "-q", "--detach", revision)
    require(not command(target, "git", "status", "--porcelain"), "Клон не чист.")
    return target / "course"


def status(folder):
    rows = [line.split(maxsplit=1) for line in cli(folder, "status").splitlines()]
    require([row[0] for row in rows] == list(EXAMPLES), "Нарушен состав или порядок status.")
    return dict(rows)


def digest(text):
    return sha256(text.encode("utf-8")).hexdigest()


def read(path):
    return path.read_text(encoding="utf-8")


def check_files(folder, unit):
    """Дополнительные передачи, которые не входят в архив личных решений."""
    data = folder / ".work"
    script = f"units/{unit}/lab.py"
    if unit == "m08":
        checksum = sha256((folder / "notes_demo/specs/B1.md").read_bytes()).hexdigest()
        cli(folder, "--handoff", script=script, contains="sha256=" + checksum)
        return "B1 · SHA-256 " + checksum
    if unit == "m15":
        result = cli(folder, "--show", "--export", script=script)
        hint, = read(data / "m15/experience.txt").splitlines()
        require("Разница на входе модели | " + hint in result, "М15 · проверьте экспорт")
        return "A-pair · одна строка экспорта сверена со входом"
    if unit == "m16":
        path = data / "m16/experience.txt"
        shutil.copyfile(data / "m15/experience.txt", path)
        revision = command(folder, "git", "rev-parse", "HEAD").strip()
        attempt = cli(folder, "write", revision, script="units/m16/packet.py").strip()
        prompt = read(path.parent / attempt / "prompt.txt")
        require(prompt.count(read(path).strip()) == 1, "М16 · повтор или потеря A-pair")
        return "A-pair · вошёл в пакет автора один раз, генерации нет"
    if unit == "m17":
        for args, reason, reads, sends in (([], "complete", 1, 1),
                                          (["--rev", "B2"], "wrong_revision", 0, 0),
                                          (["--revoke", "send"], "send_policy", 1, 0)):
            result = json.loads(cli(folder, "run", "--feature", "B", *args, script="pipeline.py",
                                    expected=0 if sends else 2))
            require((result["reason"], result["reads"], result["sends"]) == (reason, reads, sends),
                    f"М17 · ошибочная граница отказа {reason}")
            events = [json.loads(row) for row in read(folder / result["log"]).splitlines()]
            require(all(row["trace_id"] == result["trace_id"] for row in events)
                    and sum(row["event"] == "send_started" for row in events) == sends,
                    f"М17 · журнал не подтверждает {reason}")
        return "Чтения и отправки · 1/1, 0/0 для B2, 1/0 при отзыве отправки"
    if unit == "m18":
        run = cli(folder, "--keep", script=script)
        first = re.search(r"run_id=([0-9a-f]{32})", run)
        require(first, "М18 · нет номера первой попытки")
        cli(folder, "--restore", first[1], script=script, contains="совпали с " + first[1])
        return "Снимок full · вход и обмен восстановлены"
    if unit == "u07":
        cli(folder, "--case", "canary", "--save", script=script, contains="ROLLBACK")
        return "ROLLBACK · пара сохранена для У08"
    if unit == "u08":
        pair, = (data / "u07").glob("canary-*/pair.json")
        shutil.copyfile(pair, data / "u08/pair.json")
        cli(folder, "pair", "--from-u07", script=script, contains="H0 условие передано: True")
        return "Пара У07 · сопоставлены H1 и H0"


def check_guide(folder, text):
    route = json.loads(read(folder / "route.json"))
    require(list(route) == list(EXAMPLES), "Порядок в route.json расходится с контрольным маршрутом.")
    parts = re.split(r"^## (.+)$", text, flags=re.MULTILINE)
    require(parts[1::2] == list(route), "Сверьте разделы ROUTE.md с route.json.")
    for unit, section in zip(route, parts[2::2]):
        target = f"units/{unit}/README.md"
        require(f"]({target})" in section and (folder / target).is_file(),
                f"{unit} · проверьте ссылку на задание в ROUTE.md")
        for action in (f"start {unit}", f"check {unit}", "status"):
            require(re.search(r"`docker compose run --rm study " + action + r"(?=[ `])", section),
                    f"{unit} · в ROUTE.md нужна команда docker compose run --rm study {action}")
    return route


def walk(folder):
    route = check_guide(folder, read(folder / "ROUTE.md"))
    require(set(status(folder).values()) == {"нет записи"}, "В копии уже есть записи.")
    cli(folder, "start", "m01", expected=1, contains="check intro")
    results = []
    previous, receipt, handoff = "start", None, ""
    for unit, evidence in EXAMPLES.items():
        opening = cli(folder, "start", unit)
        work = folder / ".work" / unit
        note = work / "decision.md"
        require(read(work / "source.txt").strip() == previous, f"{unit} · неверный вход")
        if handoff:
            require(f"Из {previous} вы передали\n{handoff}\n" in opening, f"{unit} · пропала передача")
        else:
            cli(folder, "check", unit, expected=1, contains="Заполните разделы")
            require(not (work / "receipt.json").exists(), "Принята пустая запись.")
        # Заполняем шаблон только в проверочном клоне. Личный журнал не читается.
        cli(folder, script=f"units/{unit}/lab.py", contains=evidence)
        artifact = check_files(folder, unit)
        handoff = f"Репетиция {unit}. {evidence}"
        values = (f"Ожидаю в примере {unit} фрагмент {evidence}", evidence,
                  "Сверяю только учебную запись.", handoff)
        text = read(note)
        for label, value in zip(FIELDS, values):
            marker = f"## {label}\n"
            require(text.count(marker) == 1, f"{unit} · неверный шаблон")
            text = text.replace(marker, marker + value + "\n")
        note.write_text(text, encoding="utf-8")
        cli(folder, "check", unit, "--mode", "record", contains=evidence)
        saved = json.loads(read(work / "receipt.json"))
        expected = dict(unit=unit, mode="record", parent=previous, example=False,
                        input=digest(json.dumps(receipt, sort_keys=True)), note=digest(text))
        require(saved == expected, f"{unit} · квитанция расходится с передачей")
        states = status(folder)
        results.append(dict(**saved, observation=evidence, app=route[unit]["app"], artifact=artifact))
        require(list(states.values()) == [VERIFIED] * len(results) + ["нет записи"] *
                (len(route) - len(results)), f"{unit} · неверный статус цепочки")
        print(f"{len(results):02}  {previous} → {unit}  OK", flush=True)
        previous, receipt = unit, saved
    return results


def recovery(folder, destination, archive):
    work = folder / ".work"
    cli(folder, "start", "outro", "--from-m18", expected=1, contains="уже выбран вход")
    source = work / "m16/source.txt"
    source.unlink()
    require(status(folder)["outro"] != VERIFIED, "Потеря источника не замечена.")
    cli(folder, "start", "m16", contains="Из m15 вы передали")
    require(read(source).strip() == "m15", "Неверно восстановлен источник.")
    cli(folder, "pack", archive, script="transfer.py")
    # Изменённый вывод должен затронуть все последующие записи.
    note = work / "m16/decision.md"
    note.write_text(read(note) + "Изменение после проверки.\n", encoding="utf-8")
    states = status(folder)
    require([unit for unit in states if states[unit] == VERIFIED] ==
            list(EXAMPLES)[:list(EXAMPLES).index("m16")], "Не обнаружены устаревшие входы.")
    cli(folder, "check", "m17", expected=1, contains="Обновите запись m16")
    data = json.loads(read(archive))
    data["m18"]["source.txt"] = "sample\n"
    corrupt = archive.with_name("corrupt.json")
    corrupt.write_text(json.dumps(data), encoding="utf-8")
    cli(destination, "unpack", corrupt, script="transfer.py", expected=1, contains="квитанцию m18")
    require(not (destination / ".work").exists(), "Частичная распаковка повреждённого архива.")
    cli(destination, "unpack", archive, script="transfer.py")
    cli(destination, "unpack", archive, script="transfer.py", expected=1, contains="без записей")
    restored = archive.with_name("restored.json")
    cli(destination, "pack", restored, script="transfer.py")
    require(json.loads(read(archive)) == json.loads(read(restored)), "Архив изменился после переноса.")
    require(set(status(destination).values()) == {VERIFIED}, "После восстановления остались ошибки.")
    return digest(read(restored))


def rehearse():
    revision = command(ROOT, "git", "rev-parse", "HEAD").strip()
    with tempfile.TemporaryDirectory(prefix="notes-route-") as tmp:
        parent = Path(tmp)
        folder = clean_copy(parent, "original", revision)
        guide = digest(read(folder / "ROUTE.md"))
        steps = walk(folder)
        transfer = recovery(folder, clean_copy(parent, "restored", revision), parent / "notes.json")
    return dict(commit=revision, platform=platform.system(), python=platform.python_version(),
                mode="record", synthetic=True, guide_sha256=guide, steps=steps,
                restored=len(steps), archive_sha256=transfer,
                controls=["missing_parent", "empty_note", "entry_preserved", "recover_source",
                          "stale_chain", "corrupt_transfer", "prevent_overwrite"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, help="Сохранить JSON в новый файл")
    args = parser.parse_args()
    try:
        if args.report and args.report.exists():
            raise ValueError("Выберите свободное имя отчёта.")
        report = rehearse()
        if args.report:
            args.report.parent.mkdir(parents=True, exist_ok=True)
            with args.report.open("x", encoding="utf-8") as out:
                json.dump(report, out, ensure_ascii=False, indent=2)
                out.write("\n")
        print(f"Проверено и восстановлено {report['restored']}/{len(EXAMPLES)}. "
              f"Контроли: {len(report['controls'])}. Личные решения не оценивались.")
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f"Репетиция остановлена. {error}\n")


if __name__ == "__main__":
    main()
