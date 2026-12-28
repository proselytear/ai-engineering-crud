"""Проверка расчётов по четырём изолированным во времени запускам simulation."""
import json
import subprocess
import sys
import time

from .smoke import ROOT, api, check, ready, source, wait


def smoke():
    wait(ready)
    dashboard = api("dashboards/uid/notes-routing")["dashboard"]
    queries = {p["id"]: p["targets"][0]["expr"] for p in dashboard["panels"] if p["id"] >= 10}
    start = time.time_ns() // 1_000_000
    traces = []
    for case, code in (("case", 0), ("no_q", 0), ("forbidden", 2), ("unknown", 2)):
        proc = subprocess.run([sys.executable, "-B", "-m", "notes_demo.routing", "--case", case,
                               "--strategy", "cascade", "--observe"], cwd=ROOT / "course",
                              text=True, stdout=subprocess.PIPE, timeout=30)
        check(proc.returncode == code, f"Неожиданный код завершения для {case}")
        traces.append(json.loads(proc.stdout)["trace_id"])
    end = time.time_ns() // 1_000_000

    def read():
        results = {}
        for panel, query in queries.items():
            expr = query.replace("$__range", f"{end - start}ms")
            rows = source("mimir", "api/v1/query", query=expr, time=end / 1000)["data"]["result"]
            values = {}
            for row in rows:
                labels = row["metric"]
                check(set(labels) <= {"job", "strategy", "mode", "model"}, "Лишняя метка серии")
                if labels["strategy"] == "cascade" and labels["mode"] == "simulation":
                    values[labels.get("model", "all")] = float(row["value"][1])
            results[panel] = values
        for panel, value in ((10, 4), (11, 4), (12, .5), (13, .25), (14, 7), (15, 3.5)):
            check(results[panel] == {"all": value}, f"Панель {panel} вернула {results[panel]}")
        check(results[16].get("all", 0) > 0 and results[17].get("all", -1) >= 0, "Нет времени")
        check(results[18] == {"cheap": 3, "strong": 1}, "Проверьте число попыток по моделям")
        check(set(results[19]) == {"cheap", "strong"} and min(results[19].values()) >= 0,
              "Нет длительностей по моделям")
        return results

    return {"trace_ids": traces, "panels": wait(read, 40)}


if __name__ == "__main__":
    print(json.dumps(smoke(), ensure_ascii=False, indent=2))
