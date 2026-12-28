"""Короткие команды для практикумов. Запускаются внутри контейнера из course."""
import os
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "course"))
import course


def main(args):
    if not args or args[0] in ("help", "--help", "-h"):
        print("doctor intro   Проверить комплект для этого задания")
        print("start intro    Открыть задание и создать запись для своих выводов")
        print("demo intro     Показать контрольный пример после собственного прогноза")
        print("check intro    Проверить заполнение записи и воспроизвести пример")
        print("inputs m01     Сравнить входы и узнать коды предыдущих попыток")
        print("retry m01 --from-previous   Сохранить попытку в архив и начать с передачи из введения")
        print("status         Показать прогресс по всем занятиям")
        print("Вместо intro подставьте код занятия, например m01 или u02.")
        return 0
    env = dict(os.environ, NOTES_STUDY="1")
    if args[0] == "demo":
        if len(args) < 2 or args[1] not in course.UNITS:
            sys.exit("Укажите код практикума, например docker compose run --rm study demo m01")
        script = Path("units") / args[1] / "lab.py"
        return subprocess.run([sys.executable, "-B", str(script), *args[2:]], env=env).returncode
    if args[0] not in {"start", "check", "status", "doctor", "inputs", "retry"}:
        sys.exit("Для списка команд выполните docker compose run --rm study help")
    return subprocess.run([sys.executable, "-B", "course.py", *args], env=env).returncode


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
