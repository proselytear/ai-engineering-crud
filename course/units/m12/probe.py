from pathlib import Path
import os

b1 = "/lesson/notes_demo/specs/B1.md"
mounts = [row.split() for row in Path("/proc/mounts").read_text().splitlines()]
if not os.access(b1, os.R_OK) or not any(
        row[1] == b1 and "ro" in row[3].split(",") for row in mounts):
    raise SystemExit("Требуется B1 только для чтения")
routes = Path("/proc/net/route").read_text().splitlines()[1:]
if any(row.split()[1] == "00000000" for row in routes):
    raise SystemExit("Обнаружен маршрут IPv4 по умолчанию")
try:
    print(Path("/lesson/extra.txt").read_text(encoding="utf-8").strip())
except FileNotFoundError:
    print("absent")
