"""MCP 2026-07-28 для клиентов, проверяющих атрибуты кэша каталога."""
from pathlib import Path
from runpy import run_path


# При запуске с -I каталог скрипта не входит в путь поиска модулей.
server = run_path(str(Path(__file__).with_name("server.py")))


def dispatch(request):
    response = server["dispatch"](request)
    if response and "result" in response and request["method"] in ("server/discover", "tools/list"):
        response["result"].update(ttlMs=0, cacheScope="private")
    return response


if __name__ == "__main__":
    server["serve"](dispatch)
