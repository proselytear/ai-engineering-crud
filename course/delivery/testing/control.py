"""Сначала проверьте исходную версию, затем ту же копию с дефектом в PUT."""
import subprocess
import xml.etree.ElementTree as ET

if __package__:
    from .isolated import candidate, copy_of_example
else:
    from isolated import candidate, copy_of_example

SUITES = ("NotesApiTest", "NotesUnitTest", "NotesPropertyTest")
API_BODY = ("NotesApiTest", "trimsOnlyAsciiSpacesAroundTitleOnBothPaths")
UNIT_BODY = ("NotesUnitTest", "replacementPreservesBody")
PROPERTY_BODY = ("NotesPropertyTest", "replacementPreservesEveryCharacter")


def outcomes(root):
    executed, found = set(), {}
    for suite in SUITES:
        report = root / f"target/surefire-reports/TEST-notes.{suite}.xml"
        if not report.is_file():
            raise SystemExit(f"Нет отчёта {report.name}. Проверьте запуск Maven.")
        tests = ET.parse(report).getroot()
        if int(tests.attrib["tests"]) < 1 or tests.get("errors") != "0" or tests.get("skipped") != "0":
            raise SystemExit(f"{suite} не завершил все проверки. Оценивать контроль рано.")
        for case in tests.findall("testcase"):
            key = suite, case.get("name")
            executed.add(key)
            failure = case.find("failure")
            if failure is not None:
                kind = "java.lang.AssertionError" if key == API_BODY else "org.opentest4j.AssertionFailedError"
                if failure.get("type") != kind:
                    raise SystemExit(f"Сбой в {suite} не связан со сравнением значений.")
                found[key] = failure.get("message", "")
    return executed, found


def verify_control(baseline, executed, failed):
    if executed != baseline:
        raise SystemExit("Между запусками изменился набор проверок.")
    expected = {UNIT_BODY, PROPERTY_BODY}
    if API_BODY in baseline:
        expected.add(API_BODY)
    if (set(failed) != expected
            or failed[UNIT_BODY] != "body после PUT ==> expected: <  строка  > but was: <строка>"
            or (API_BODY in expected and failed[API_BODY] !=
                'JSON path "$.body" expected:<  update > but was:<update>')):
        raise SystemExit(f"Неожиданные расхождения в отчётах: {failed}")


def main():
    with copy_of_example(candidate()) as (root, maven):
        command = maven + ["clean", "test", "-Dtest=" + ",".join(SUITES)]
        subprocess.run(command, cwd=root, check=True, timeout=1800)
        baseline, broken = outcomes(root)
        if broken:
            raise SystemExit("В исходном варианте есть расхождения.")
        print("Исходная копия прошла все три набора.", flush=True)

        source = root / "src/main/java/notes/NotesController.java"
        text = source.read_text(encoding="utf-8")
        line = "new Note(id, title, body);"
        if text.count(line) != 1:
            raise SystemExit("Нельзя однозначно определить место замены в PUT.")
        source.write_text(text.replace(line, "new Note(id, title, body.strip());"), encoding="utf-8")

        result = subprocess.run(command, cwd=root, capture_output=True, text=True, timeout=1800)
        try:
            executed, failed = outcomes(root)
            if result.returncode == 0:
                raise SystemExit("Проверки пропустили удаление пробелов в body.")
            verify_control(baseline, executed, failed)
        except SystemExit:
            print(result.stdout, result.stderr)
            raise
        if API_BODY not in baseline:
            print("С дефектом NotesApiTest по-прежнему проходит.")
        for (suite, name), message in failed.items():
            print(f"{suite}.{name} | {message}")


if __name__ == "__main__":
    main()
