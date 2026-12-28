"""Пара коммитов для 08.05 в отдельном временном каталоге."""
from pathlib import Path
from tempfile import mkdtemp

from demo import ROOT, SOURCE, Sample


def prepare():
    folder = Path(mkdtemp(prefix="review-"))
    sample = Sample(folder)
    base = sample.snapshot(SOURCE)
    additions = {name: (ROOT / name).read_text(encoding="utf-8")
                 for name in ("app/artifact.py", "app/test_artifact.py")}
    head = sample.snapshot(SOURCE, base, extra=additions)
    sample.git("update-ref", "HEAD", head)
    return folder


if __name__ == "__main__":
    print(prepare())
