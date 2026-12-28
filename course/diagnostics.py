"""Read-only checks for the study container. Never query the host Docker daemon."""
import json
import os
from pathlib import Path
import re


SERVICES = {"crud": "study", "harness": "harness", "evals": "eval-platform"}
MOUNTS = Path("/course-repos")


def check_setup(root, work, unit, route, study):
    project = root.parent
    kit = project / "start" / "kit"
    try:
        modules = json.loads((kit / "modules.json").read_text(encoding="utf-8"))
        step = modules[unit]
        repos = step["repos"]
        if (list(modules) != list(route) or step["app"] != route[unit]["app"]
                or not repos or repos != list(SERVICES)[:len(repos)]
                or step["services"] != ["study"]
                or step["local_model"] is not False or step["running_application"] is not False):
            raise ValueError
        directory = step["cwd"]
    except (OSError, KeyError, TypeError, ValueError) as exc:
        raise ValueError("Сверьте start/kit/modules.json и course/route.json в одной версии проекта.") from exc

    print(f"{unit} · {route[unit]['name']}")
    if study and (MOUNTS / "harness.yaml").is_file():
        directory = "workspace"
    print(f"Папка для команд после установки: ai-course/{directory}.")
    fix = f"Из ai-course выполните docker compose run --rm init --module {unit}."
    for repo in repos:
        if repo == "crud":
            compose = project / "compose.yaml"
        elif study or project == Path("/workspace"):
            compose = MOUNTS / (repo + ".yaml")
        else:
            compose = project.parent / ("ai-engineering-" + repo) / "compose.yaml"
        if not compose.is_file() or not re.search(
                rf"^  {SERVICES[repo]}:\s*$", compose.read_text(encoding="utf-8"), flags=re.M):
            raise ValueError(f"Нет доступа к сервису {SERVICES[repo]} в ai-engineering-{repo}/compose.yaml. "
                             f"{fix} Затем из ai-course/{step['cwd']} повторите "
                             f"docker compose run --rm study doctor {unit}.")
        print(f"ai-engineering-{repo} · в compose.yaml есть сервис {SERVICES[repo]}.")
    for name in ("README.md", "lab.py"):
        path = root / "units" / unit / name
        if not path.is_file() or not path.stat().st_size or not os.access(path, os.R_OK):
            raise ValueError(f"Проверьте файл course/units/{unit}/{name} в проекте CRUD.")
    for path in (work, work / unit):
        if path.is_symlink() or (path.exists() and not path.is_dir()):
            raise ValueError(f"Для журнала нужна обычная папка course/{path.relative_to(root)}.")
        if path.exists() and not os.access(path, os.X_OK | os.W_OK):
            raise ValueError(f"Нет прав на запись в course/{path.relative_to(root)}.")
    if not work.exists() and not os.access(root, os.X_OK | os.W_OK):
        raise ValueError("Нет прав на создание журнала в course.")
    note = work / unit / "decision.md"
    if note.is_symlink() or (note.exists() and (not note.is_file() or not os.access(note, os.R_OK | os.W_OK))):
        raise ValueError(f"Проверьте доступ к файлу course/.work/{unit}/decision.md.")
    print("Файлы задания доступны. Для разбора записи не нужно запускать приложение и модель.")
    print("Сервисы не запускались. Версии репозиториев сверяет установщик init --module.")
