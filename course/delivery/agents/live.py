"""У каждой задачи собственный процесс Hermes и свой конец локального канала."""
import json
import os
import socket
import subprocess
import sys
import tempfile
from pathlib import Path
from time import monotonic

if __package__:
    from .policy import HERE, NOTES, TOOLS
else:
    from policy import HERE, NOTES, TOOLS

SDK = NOTES / ".work/m10/hermes"


def serve(sock, session, cfg, deadline, sample=None):
    profile = session.profile
    if not session.allow_transfer("send", profile["goal"]):
        raise ValueError("Политика запретила передачу поручения")
    descriptions = {**TOOLS, "submit_prediction": "Передать один ответ B1. В text строка JSON с полями http и ids."}
    config = dict(sample=sample, provider=cfg["provider"], base_url=cfg["base_url"], profile=profile,
                  tools={name: descriptions[name] for name in profile["tools"]})
    sock.sendall(json.dumps(config).encode() + b"\n")
    with sock.makefile("rb") as channel:
        while True:
            sock.settimeout(max(0.01, deadline - monotonic()))
            line = channel.readline(65_536)
            if not line:
                return
            request = json.loads(line)
            if not line.endswith(b"\n") or not isinstance(request, list) or len(request) != 2:
                raise ValueError("Ожидались имя и аргументы операции")
            reply = session.call(*request)
            sock.sendall(json.dumps(reply).encode() + b"\n")
            if session.remaining == 0:
                sock.shutdown(socket.SHUT_WR)
                return


def live(session, cfg, sample=None):
    if os.name != "posix" or not (SDK / "run_agent.py").is_file():
        raise ValueError("Нужны macOS/Linux и чистая установка Hermes из М10 в course/.work/m10/hermes")
    with tempfile.TemporaryDirectory() as tmp:
        tmp = str(Path(tmp).resolve())
        home = Path(tmp) / "profile"
        home.mkdir()
        (home / "config.yaml").write_text('tools:\n  tool_search:\n    enabled: "off"\n', encoding="utf-8")
        env = dict(HOME=tmp, USERPROFILE=tmp, HERMES_HOME=str(home), TMPDIR=tmp, TEMP=tmp,
                   TMP=tmp, PATH=os.defpath, HERMES_INSTALL_STATE_DIR=str(home / "install"),
                   HERMES_DISABLE_LAZY_INSTALLS="1", NO_COLOR="1")
        server, child = socket.socketpair()
        with server, child:
            fd = child.fileno()
            cmd = [sys.executable, "-I", "-B", "-X", "utf8", str(HERE / "hermes_worker.py"),
                   str(SDK), str(fd)]
            deadline = monotonic() + 150
            with subprocess.Popen(cmd, pass_fds=(fd,), env=env, cwd=tmp, stdin=subprocess.DEVNULL,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as proc:
                child.close()
                try:
                    serve(server, session, cfg, deadline, sample)
                    if proc.wait(timeout=max(0.01, deadline - monotonic())):
                        raise ValueError("Проверьте версию Hermes, инструменты и локальную модель")
                finally:
                    if proc.poll() is None:
                        proc.kill()
