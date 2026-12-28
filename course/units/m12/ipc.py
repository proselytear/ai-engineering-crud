"""Use fixed operations on the three Compose services. No daemon API or commands over IPC."""
import json
import socket

from . import adapter, isolation


def call(image, mounts, args, data):
    if image == adapter.OPA:
        path = mounts[0][0]
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 65536:
            raise ValueError("Политика должна быть обычным файлом до 64 КиБ.")
        role = "opa"
        request = dict(rules=path.read_text(encoding="utf-8"), query=args[-1], facts=json.loads(data))
    elif image == isolation.IMAGE and args == [*isolation.PYTHON, "-c", isolation.PROBE]:
        role = "control" if isolation.NEIGHBOUR in mounts else "reader"
        request = dict(op="probe")
    elif image == isolation.IMAGE and args == [*isolation.PYTHON, isolation.SERVER_PATH]:
        role = "reader"
        request = dict(op="read", rpc=json.loads(data))
    else:
        raise ValueError("Операция не предусмотрена для М12.")

    with socket.socket(socket.AF_UNIX) as stream:
        stream.settimeout(12)
        stream.connect("/ipc/" + role)
        stream.sendall(json.dumps(request, ensure_ascii=False).encode() + b"\n")
        with stream.makefile("rb") as reply:
            result = json.loads(reply.readline(131072))
    if not result.get("ok"):
        raise ValueError("Ошибка проверки в службе " + role)
    return result["text"].encode()
