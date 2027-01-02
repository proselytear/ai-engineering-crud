"""Local practice notebook and preflight checks. Requires Python 3.11+."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import tempfile

# Форматируем только наши подсказки. В передаче могут быть дословные цитаты команд студента.
IN_STUDY = os.environ.get("NOTES_STUDY") == "1"
CLI = "docker compose run --rm study" if IN_STUDY else "python3 course.py"
PREFIX = "course/" if IN_STUDY else ""
if IN_STUDY and Path("/course-repos/harness.yaml").is_file():
    PREFIX = "ai-engineering-crud/course/"
ROOT = Path(__file__).resolve().parent
WORK = ROOT / ".work"
ROUTE = json.loads((ROOT / "route.json").read_text(encoding="utf-8"))
UNITS = list(ROUTE)
FIELDS = ("Прогноз", "Наблюдение", "Решение", "Передача")
MODES = ("record", "live", "mixed")


def note(unit):
    return WORK / unit / "decision.md"


def read(path):
    try:
        return path.read_text(encoding="utf-8") if path.is_file() else ""
    except UnicodeDecodeError as exc:
        raise ValueError(f"Восстановите {path.parent.name}/{path.name} в кодировке UTF-8.") from exc


def parse(text):
    blocks = re.split(r"^##[ \t]+(.+?)[ \t]*$", text, flags=re.M)
    return {k: v.strip() for k, v in zip(blocks[1::2], blocks[2::2])}


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def choices(unit):
    if unit == "intro":
        return []
    previous = UNITS[UNITS.index(unit) - 1]
    if unit.startswith("u") or unit == "outro":
        return list(dict.fromkeys([previous, "m18"]))
    return [previous]


def valid_parent(unit, parent):
    if unit == "intro":
        return parent == "start"
    return parent == "sample" or parent in choices(unit)


def decode_receipt(unit, text):
    try:
        item = json.loads(text)
    except ValueError:
        return None
    if (not isinstance(item, dict)
            or set(item) != {"unit", "parent", "note", "mode", "input", "example"}
            or item["unit"] != unit or not valid_parent(unit, item["parent"])
            or item["mode"] not in MODES or type(item["example"]) is not bool
            or any(not isinstance(item[key], str) or not re.fullmatch("[0-9a-f]{64}", item[key])
                   for key in ("note", "input"))):
        return None
    return item


def record(unit):
    try:
        return decode_receipt(unit, read(WORK / unit / "receipt.json"))
    except ValueError:
        return None


def from_example(parent, source):
    return parent == "sample" or bool(source and source["example"])


def receipt(unit, parent, text, mode, source):
    return dict(unit=unit, parent=parent, note=digest(text), mode=mode,
                input=digest(json.dumps(source, sort_keys=True)),
                example=from_example(parent, source))


def current(unit):
    item = record(unit)
    if not item or not note(unit).is_file():
        return None
    parent = item["parent"]
    try:
        text = read(note(unit))
        if parent != read(WORK / unit / "source.txt").strip():
            return None
    except ValueError:
        return None
    source = current(parent) if parent in ROUTE else None
    if parent in ROUTE and not source:
        return None
    if item != receipt(unit, parent, text, item["mode"], source):
        return None
    return item


def source_for(unit, sample):
    parents = choices(unit)
    if not parents:
        return "start"
    if sample:
        return "sample"
    for parent in parents:
        if current(parent):
            if (parent == "m18" and parents[0] != parent
                    and (note(parents[0]).exists() or (WORK / parents[0] / "receipt.json").exists())):
                previous = parents[0]
                raise ValueError(f"Запись {previous} начата или устарела. Сверьте её и выполните "
                                 f"{CLI} check {previous}. Для отдельного входа выберите "
                                 f"{CLI} start {unit} --from-m18 или "
                                 f"{CLI} start {unit} --from-sample.")
            return parent
    raise ValueError(f"Сначала завершите {parents[-1]} командой {CLI} check {parents[-1]}.\n"
                     f"Для отдельного разбора есть {CLI} start {unit} --from-sample.")


def decode_opening(unit, text):
    """Keep the original choice independent of the editable source until first check."""
    data = json.loads(text)
    if (not isinstance(data, dict) or set(data) != {"unit", "parent", "example"}
            or data["unit"] != unit or not valid_parent(unit, data["parent"])
            or type(data["example"]) is not bool):
        raise ValueError(f"Проверьте .work/{unit}/opening.json.")
    return data


def opening(unit):
    path = WORK / unit / "opening.json"
    if not path.exists():
        return None
    try:
        return decode_opening(unit, read(path))
    except ValueError as exc:
        raise ValueError(f"Восстановите .work/{unit}/opening.json из резервной копии.") from exc


def remember(unit, parent, example, folder=None):
    path = (folder or WORK / unit) / "opening.json"
    with path.open("x", encoding="utf-8") as fh:
        json.dump(dict(unit=unit, parent=parent, example=example), fh)
        fh.write("\n")


def saved_parent(unit, *, recover=False):
    parent = read(WORK / unit / "source.txt").strip()
    checked = record(unit)
    item = checked or opening(unit)
    if item and parent and parent != item["parent"]:
        raise ValueError(f"Вход расходится с сохранённым выбором. Сверьте свою запись и восстановите "
                         f".work/{unit}/source.txt из резервной копии. Ожидалось {item['parent']}.")
    if item and not parent:
        if not recover:
            raise ValueError(f"Нет входа в source.txt. Повторите {CLI} start {unit}.")
        parent = item["parent"]
    if parent and not valid_parent(unit, parent):
        raise ValueError(f"Проверьте источник в .work/{unit}/source.txt.")
    if item and not checked:
        previous = current(parent) if parent in ROUTE else None
        if parent in ROUTE and not previous:
            raise ValueError(f"Сверьте запись {parent} и выполните {CLI} check {parent}.")
        if item["example"] != from_example(parent, previous):
            raise ValueError(f"Изменился признак образца. Восстановите исходную цепочку для {unit}.")
    return parent


def blank(unit):
    return "# " + ROUTE[unit]["question"] + "\n\n" + "".join(f"## {field}\n\n\n" for field in FIELDS)


def inputs(unit):
    if unit == "m01":
        print(ROUTE[unit]["resume"])
    if unit == "m08":
        print(ROUTE[unit]["resume"])
    try:
        parent = saved_parent(unit)
        print("Текущий вход:", parent or "ещё не выбран")
        print("Состояние:", progress(unit))
    except (OSError, ValueError) as exc:
        # Keep recovery codes visible even when the working note is damaged or stale.
        print("Проверьте текущую попытку:", exc)
    if unit == "intro":
        print("У введения нет предыдущей передачи. Для нового старта используйте --from-previous.")
    else:
        print("Образец (--from-sample) ·", ROUTE[unit]["entry"])
    for index, key in enumerate(choices(unit)):
        flag = "--from-previous" if index == 0 else "--from-m18"
        item = current(key)
        if not item:
            print(f"{key} ({flag}) · нет актуальной передачи. После сверки выполните {CLI} check {key}.")
            continue
        origin = "в цепочке есть образец" if item["example"] else "по своим записям"
        print(f"{key} ({flag}) · {item['mode']}, {origin}")
        print(parse(read(note(key))).get("Передача", ""))
        old = record(unit)
        if old and old["parent"] == key and old["input"] != digest(json.dumps(item, sort_keys=True)):
            print("Эта передача изменилась после вашей проверки. Сверьте вывод с текущим текстом.")
    history = WORK / ".history" / unit
    if history.is_dir() and not history.is_symlink() and not history.parent.is_symlink():
        archives = [p for p in history.iterdir()
                    if not p.is_symlink() and p.is_dir() and re.fullmatch("[a-f0-9]{12}", p.name)]
        for path in sorted(archives, key=lambda p: p.stat().st_mtime, reverse=True):
            try:
                source = read(path / "source.txt").strip()
                item = decode_receipt(unit, read(path / "receipt.json"))
                origin = source if valid_parent(unit, source) else "уточните вход"
                mode = item["mode"] if item else "без квитанции"
            except (OSError, ValueError):
                origin, mode = "уточните вход", "проверьте файлы"
            print(f"Архив {path.name} · {origin}, {mode} · {PREFIX}.work/.history/{unit}/{path.name}/decision.md")
            print(f"Вернуть эту попытку: {CLI} retry {unit} --restore {path.name}")


def retry(unit, *, previous=False, sample=False, from_m18=False, restore=None):
    """Prepare a fresh notebook first. Move the entire old attempt, including lab files."""
    if sum((previous, sample, from_m18, restore is not None)) != 1:
        raise ValueError("Укажите один источник новой попытки или код архива.")
    folder = WORK / unit
    history = WORK / ".history" / unit
    if any(p.is_symlink() for p in (WORK, folder, history.parent, history)):
        raise ValueError("Для попытки и архива нужны обычные каталоги без символьных ссылок.")
    if not folder.is_dir():
        raise ValueError(f"Нет текущей попытки. Начните с {CLI} start {unit}.")
    if restore is not None:
        if not re.fullmatch("[a-f0-9]{12}", restore):
            raise ValueError(f"Код архива указан в {CLI} inputs {unit}.")
        target = history / restore
        if not target.is_dir() or target.is_symlink():
            raise ValueError(f"Проверьте код архива через {CLI} inputs {unit}.")
    else:
        parents = choices(unit)
        parent = "sample" if sample else "m18" if from_m18 else (parents or ["start"])[0]
        if not valid_parent(unit, parent):
            raise ValueError(f"Этот вход недоступен. Сверьтесь с {CLI} inputs {unit}.")
        source = current(parent) if parent in ROUTE else None
        if parent in ROUTE and not source:
            raise ValueError(f"Нет проверенной передачи из {parent}. Сначала выполните {CLI} check {parent}.")
    history.mkdir(parents=True, exist_ok=True)
    backup = history / secrets.token_hex(6)
    if backup.exists() or backup.is_symlink():
        raise ValueError("Код архива занят. Повторите команду.")
    with tempfile.TemporaryDirectory(dir=history) as stage:
        if restore is None:
            target = Path(stage) / "new"
            target.mkdir()
            remember(unit, parent, from_example(parent, source), target)
            (target / "source.txt").write_text(parent + "\n", encoding="utf-8")
            (target / "decision.md").write_text(blank(unit), encoding="utf-8")
        folder.rename(backup)
        try:
            target.rename(folder)
        except BaseException:
            backup.rename(folder)
            raise
    print(f"Предыдущая попытка сохранена в {PREFIX}.work/.history/{unit}/{backup.name}/")
    print(f"Вернуть её: {CLI} retry {unit} --restore {backup.name}")
    print(f"Сверьте связанные записи через {CLI} status. Файлы вне папки попытки остались на месте.")
    if restore is not None:
        print(f"Архив {restore} возвращён в {PREFIX}.work/{unit}/. Проверьте вход через {CLI} inputs {unit}.")
    else:
        start(unit)


def start(unit, sample=False, from_m18=False):
    if from_m18 and "m18" not in choices(unit):
        raise ValueError("Вход от М18 доступен для углублений и заключения.")
    path = note(unit)
    source = path.with_name("source.txt")
    parent = saved_parent(unit, recover=True)
    if not parent:
        parent = "m18" if from_m18 else source_for(unit, sample)
    if sample and parent not in ("sample", "start"):
        raise ValueError(f"Уже есть личная запись. Переход на образец её не заменит. "
                         f"Для новой попытки с архивом выполните {CLI} retry {unit} --from-sample.")
    if from_m18 and parent != "m18":
        raise ValueError(f"Для {unit} уже выбран вход {parent}. Запись сохранена без изменений. "
                         f"Для новой попытки с архивом выполните {CLI} retry {unit} --from-m18.")
    previous = current(parent) if parent in ROUTE else None
    if parent in ROUTE and not previous:
        raise ValueError(f"Сверьте запись {parent} и выполните {CLI} check {parent}.")
    path.parent.mkdir(parents=True, exist_ok=True)
    data = ROUTE[unit]
    if not record(unit) and not opening(unit):
        remember(unit, parent, from_example(parent, previous))
    if not read(source).strip():
        source.write_text(parent + "\n", encoding="utf-8")
    if not path.exists():
        path.write_text(blank(unit), encoding="utf-8")
    print(data["name"], data["question"], data["resume"], sep="\n")
    if parent in ROUTE:
        if previous["example"]:
            print("В предыдущих шагах есть вход по образцу.")
        print(f"Из {parent} вы передали", parse(read(note(parent))).get("Передача", ""), sep="\n")
    elif parent == "sample":
        print("Для разбора учебной записи сервер не нужен. Пропущенные шаги останутся открытыми.")
        if unit == "m05":
            print(f"Для своего запуска нужна версия START в app текущей копии. Сверьтесь с {PREFIX}units/m05/README.md.")
        elif unit == "m06":
            print(f"Возьмите два наблюдения из {PREFIX}units/m06/request.md.")
        print(f"Вход по образцу закреплён за попыткой. Для сравнения входов выполните {CLI} inputs {unit}.")
        if current(choices(unit)[0]):
            print(f"Для новой попытки со своей передачей выполните {CLI} retry {unit} --from-previous.")
    print("К началу работы ·", data["entry"])
    print("К концу работы ·", data["handoff"])
    print(f"Задание в {PREFIX}units/{unit}/README.md\nВаша запись в {PREFIX}.work/{unit}/decision.md")


def lab(unit, verbose=True):
    script = ROOT / "units" / unit / "lab.py"
    try:
        job = subprocess.run([sys.executable, "-B", str(script)], cwd=ROOT, timeout=30,
                             capture_output=True, encoding="utf-8", errors="replace")
    except subprocess.TimeoutExpired as exc:
        raise ValueError(f"{unit} выполняется дольше 30 с.") from exc
    if verbose or job.returncode:
        print(job.stdout, end="")
        print(job.stderr, end="", file=sys.stderr)
    if job.returncode:
        raise ValueError(f"{unit} не прошёл контрольный пример.")


def check(unit, mode=None):
    old = record(unit)
    if mode is None:
        mode = old["mode"] if old else "record"
    if mode not in MODES:
        raise ValueError("Укажите record, mixed или live.")
    path = note(unit)
    parent = saved_parent(unit)
    if not parent or not path.is_file():
        raise ValueError(f"Сначала выполните {CLI} start {unit}.")
    text = read(path)
    fields = parse(text)
    missing = [k for k in FIELDS if not fields.get(k)]
    if missing:
        raise ValueError("Заполните разделы в decision.md\n" + ", ".join(missing))
    source = current(parent) if parent in ROUTE else None
    if parent in ROUTE and not source:
        raise ValueError(f"Обновите запись {parent} и перепроверьте вывод.")
    lab(unit)
    if parent != saved_parent(unit):
        raise ValueError(f"Источник изменился во время проверки. Сверьте {PREFIX}.work/{unit}/source.txt.")
    if read(path) != text or (parent in ROUTE and current(parent) != source):
        raise ValueError(f"Запись или передача изменилась во время проверки. Сверьте вход и повторите check {unit}.")
    if old and old["mode"] != mode:
        print(f"Внимание. Режим {old['mode']} сменится на {mode}. "
              f"Сверьте связанные записи через {CLI} status.")
    item = receipt(unit, parent, text, mode, source)
    with tempfile.TemporaryDirectory(dir=path.parent) as temp:
        pending = Path(temp) / "receipt.json"
        pending.write_text(json.dumps(item, indent=2) + "\n", encoding="utf-8")
        pending.replace(path.with_name("receipt.json"))
    path.with_name("opening.json").unlink(missing_ok=True)
    print("Контрольный пример воспроизведён. Четыре поля заполнены.")
    print(f"Режим {mode}. Вход {parent}.")
    print("Вывод, код и реальный вызов сервиса проверьте по критериям урока.")
    if unit == "m10" and IN_STUDY:
        print("Перед М11 подключите Harness. Из ai-course выполните docker compose run --rm init --module m11.")
        print("После подключения из ai-course/workspace выполните", CLI, "start m11")
    elif unit == "m16" and IN_STUDY:
        print("Перед М17 подключите Evals. Из ai-course выполните docker compose run --rm init --module m17.")
        print("После подключения из ai-course/workspace выполните", CLI, "start m17")
    elif unit == "m07":
        print(ROUTE["m08"]["resume"])
        print(f"После прогноза выполните {CLI} start m08")
    elif unit != UNITS[-1]:
        if unit == "intro":
            print(ROUTE["m01"]["resume"])
        print(f"Далее {CLI} start", UNITS[UNITS.index(unit) + 1])
    if unit == "m18":
        print(f"Сразу к заключению\n{CLI} start outro --from-m18")
        print(f"Отдельное углубление, например У04\n{CLI} start u04 --from-m18")


def progress(unit):
    if item := current(unit):
        state = "запись проверена, " + item["mode"]
        if item["parent"] == "sample":
            return state + ", вход по образцу"
        if item["example"]:
            return state + f", вход из {item['parent']}, ранее был вход по образцу"
        return state
    parent = saved_parent(unit)
    read(note(unit))  # Уточнить, читается ли сама запись, прежде чем советовать проверку.
    if (WORK / unit / "receipt.json").is_file():
        if not record(unit):
            return f"повреждена квитанция, сверьте запись и повторите {CLI} check {unit}"
        return f"изменился вход или запись, сверьте снова через {CLI} start {unit}"
    if not note(unit).is_file():
        return "нет записи"
    if parent == "sample":
        return "открыто по образцу"
    if (opening(unit) or {}).get("example"):
        return f"открыто из {parent}, ранее был вход по образцу"
    return "открыто"


def status():
    for unit in UNITS:
        try:
            state = progress(unit)
        except (OSError, ValueError) as exc:
            state = str(exc)
        print(f"{unit:6} {state}")


def doctor(unit=None):
    if unit:
        from diagnostics import check_setup
        check_setup(ROOT, WORK, unit, ROUTE, IN_STUDY)
        if unit == "m01":
            print(ROUTE[unit]["resume"])
        if unit == "m08":
            print(ROUTE[unit]["resume"])
        print("Журнал:", progress(unit))
        parent = saved_parent(unit)
        if parent in ROUTE and not current(parent):
            raise ValueError(f"Сначала сверьте передачу из {parent} и выполните {CLI} check {parent}.")
        if not parent and unit != "intro":
            try:
                source_for(unit, False)
            except ValueError as exc:
                print(exc)
                return
        print(f"Открыть задание: {CLI} start {unit}")
        return
    print(sys.version.split()[0], "Python")
    for name in ("git", "java", "ollama", "docker"):
        print(name, "есть в PATH" if shutil.which(name) else "нет в PATH")
    print("Для разбора сохранённых данных нужен только Python. Доступность сервисов не проверялась.")
    lab("intro", verbose=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for name in ("status", "verify"):
        commands.add_parser(name)
    commands.add_parser("doctor").add_argument("unit", nargs="?", choices=UNITS)
    for name in ("start", "check", "retry", "inputs"):
        cmd = commands.add_parser(name)
        cmd.add_argument("unit", choices=UNITS)
        if name in ("start", "retry"):
            group = cmd.add_mutually_exclusive_group(required=name == "retry")
            if name == "retry":
                group.add_argument("--from-previous", action="store_true", help="взять предыдущую передачу")
                group.add_argument("--restore", metavar="ID", help="вернуть попытку из архива")
            group.add_argument("--from-sample", action="store_true", help="начать с учебного примера")
            group.add_argument("--from-m18", action="store_true", help="начать углубление или заключение от М18")
        elif name == "check":
            cmd.add_argument("--mode", choices=MODES)
    args = parser.parse_args()
    if sys.version_info < (3, 11):
        warning = (f"Сейчас используется Python {sys.version.split()[0]}. Нужен Python 3.11 или новее. "
                   "Проверьте версию и замените python3 во всех командах, например на python3.14.")
        if args.action in ("doctor", "verify"):
            parser.exit(1, warning + "\n")
        print(warning, file=sys.stderr)
    try:
        if args.action == "start":
            start(args.unit, args.from_sample, args.from_m18)
        elif args.action == "retry":
            retry(args.unit, previous=args.from_previous, sample=args.from_sample,
                  from_m18=args.from_m18, restore=args.restore)
        elif args.action == "inputs":
            inputs(args.unit)
        elif args.action == "check":
            check(args.unit, args.mode)
        elif args.action == "status":
            status()
        elif args.action == "doctor":
            doctor(args.unit)
        else:
            for unit in UNITS:
                lab(unit, verbose=False)
                print(unit, "OK")
            print(len(UNITS), "контрольных примеров. Личные решения не оценивались.")
    except (OSError, ValueError, KeyError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
