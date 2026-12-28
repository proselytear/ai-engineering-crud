"""Сборка примера во временном каталоге без файлов предыдущего запуска."""
import argparse
from contextlib import contextmanager
import os
from pathlib import Path
import shutil
import tempfile

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[2] / "app"


def candidate():
    cli = argparse.ArgumentParser(description="Проверка локальной копии Notes")
    cli.add_argument("--app", type=Path, default=PROJECT, help="Доверенный рабочий каталог приложения")
    return cli.parse_args().app.resolve()


@contextmanager
def copy_of_example(project=PROJECT):
    with tempfile.TemporaryDirectory(prefix="notes-check-") as work:
        root = Path(work)
        for directory in (".mvn", "src"):
            shutil.copytree(project / directory, root / directory)
        for filename in ("pom.xml", "mvnw", "mvnw.cmd"):
            shutil.copy2(project / filename, root / filename)
        wrapper = root / ("mvnw.cmd" if os.name == "nt" else "mvnw")
        wrapper.chmod(0o700)
        yield root, [str(wrapper), "-B", "-q"]
