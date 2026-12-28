"""Пять примеров B1 на трёх временных копиях Notes. Никаких ответов LLM на входе."""
import argparse
from hashlib import sha256
from pathlib import Path
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from governance.guard import approved_spec
from testing.isolated import copy_of_example

ORIGINAL = """    @GetMapping
    public List<Note> list() {
        return List.copyOf(notes.values());
    }
"""
TESTS = {"withoutQuery", "emptyQuery", "lowerCase", "upperCase", "noMatch"}


def check_version(label, method, expected, verify=False):
    with copy_of_example() as (root, maven):
        controller = root / "src/main/java/notes/NotesController.java"
        source = controller.read_text(encoding="utf-8")
        if source.count(ORIGINAL) != 1:
            raise SystemExit("Нужен исходный метод list() в ai-engineering-crud/app.")
        if method:
            controller.write_text(source.replace(ORIGINAL, method), encoding="utf-8")
        test = root / "src/test/java/notes/NotesFilterTest.java"
        if test.exists():
            raise SystemExit("В примере уже есть NotesFilterTest. Используйте исходную копию.")
        shutil.copyfile(HERE / test.name, test)
        result = subprocess.run(maven + ["-o", "test", "-Dtest=NotesFilterTest"],
                                cwd=root, capture_output=True, timeout=180)
        report = root / "target/surefire-reports/TEST-notes.NotesFilterTest.xml"
        if not report.exists():
            sys.stderr.buffer.write(result.stdout + result.stderr)
            raise SystemExit("Нет отчёта. Проверьте JDK и локальный кэш Maven.")
        suite = ET.parse(report).getroot()
        cases = suite.findall("testcase")
        if (len(cases) != len(TESTS) or {c.get("name") for c in cases} != TESTS
                or suite.get("errors") != "0" or suite.get("skipped") != "0"):
            raise SystemExit("Не все пять проверок выполнены. Результат не засчитывается.")
        failures = {}
        for case in cases:
            failure = case.find("failure")
            if failure is not None:
                if failure.get("type") != "org.opentest4j.AssertionFailedError":
                    raise SystemExit("Сбой вне сравнения ожидаемого ответа с фактическим.")
                failures[case.get("name")] = failure.get("message", "")
        print(f"{label} | passed={len(TESTS) - len(failures)}/5", flush=True)
        for name, message in sorted(failures.items()):
            print(f"  {name} | {message}", flush=True)
        if failures != expected or result.returncode != (1 if expected else 0):
            raise SystemExit("Наблюдения отличаются от контрольных. Проверьте вывод выше.")
        if verify:
            verify_candidate(root, maven)


def verify_candidate(root, maven):
    # Изменяем только временную копию. PIT требует явного включения нового класса.
    pom = root / "pom.xml"
    original = pom.read_text(encoding="utf-8")
    line = "<param>notes.NotesApiTest</param>"
    if original.count(line) != 1 or "notes.NotesFilterTest" in original:
        raise SystemExit("Проверьте исходный список targetTests в pom.xml.")
    updated = original.replace(line, line + "\n                        <param>notes.NotesFilterTest</param>")
    pom.write_text(updated, encoding="utf-8")
    subprocess.run(maven + ["-o", "clean", "verify"], cwd=root, check=True, timeout=600)
    target = root / "target"
    suites = [ET.parse(p).getroot() for p in (target / "surefire-reports").glob("TEST-*.xml")]
    mutations = ET.parse(target / "pit-reports/mutations.xml").getroot().findall("mutation")
    total = sum(int(s.get("tests")) for s in suites)
    killed = sum(m.get("status") == "KILLED" for m in mutations)
    print(f"Surefire tests={total}, PIT killed={killed}/{len(mutations)}", flush=True)
    jar = target / "notes-api-1.0.0.jar"
    digest = sha256(jar.read_bytes()).hexdigest()
    subprocess.run([sys.executable, "-B", HERE.parent / "governance/rollout.py", "staging",
                    "--contract", "B1", "--jar", jar, "--sha256", digest],
                   cwd=root, check=True, timeout=90)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true", help="проверить также сборку, PIT и JAR по HTTP")
    args = parser.parse_args()
    print("B1", approved_spec(), flush=True)
    check_version("starter", None, {
        "emptyQuery": "expected: <400> but was: <200>",
        "lowerCase": "expected: <[2, 4]> but was: <[1, 2, 3, 4]>",
        "upperCase": "expected: <[1]> but was: <[1, 2, 3, 4]>",
        "noMatch": "expected: <[]> but was: <[1, 2, 3, 4]>",
    })
    method = (HERE / "list.java.txt").read_text(encoding="utf-8")
    check_version("B1", method, {}, args.verify)
    match = "n.title().contains(q)"
    if method.count(match) != 1:
        raise SystemExit("Не определено место подстановки дефекта.")
    check_version("body", method.replace(match, match + " || n.body().contains(q)"), {
        "lowerCase": "expected: <[2, 4]> but was: <[2, 3, 4]>",
    })


if __name__ == "__main__":
    main()
