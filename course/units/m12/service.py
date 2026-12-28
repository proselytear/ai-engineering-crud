"""No user-supplied shell, executable, file path or query outside the lab's fixed probes."""
import json
import os
from pathlib import Path
import socketserver
import subprocess
import tempfile

ROLE = os.environ["M12_ROLE"]


def run(command, payload=None):
    return subprocess.run(command, input=payload, stdin=subprocess.DEVNULL if payload is None else None,
                          capture_output=True, timeout=8, check=True).stdout.decode()


def handle(request):
    if ROLE == "opa":
        query = request["query"]
        if query not in ("data.notes.allow", "data.notes.absent", '"true"', "data.notes."):
            raise ValueError("unknown query")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "policy.rego"
            path.write_text(request["rules"], encoding="utf-8")
            return run(["opa", "eval", "--format=json", "--stdin-input", "--data", str(path), query],
                       json.dumps(request["facts"]).encode())
    if request["op"] == "probe":
        return run(["python3", "-IBS", "/probe.py"])
    if ROLE == "reader" and request["op"] == "read":
        return run(["python3", "-IBS", "/lesson/units/m09/server.py"],
                   json.dumps(request["rpc"]).encode() + b"\n")
    raise ValueError("unknown request")


class Server(socketserver.StreamRequestHandler):
    def handle(self):
        self.request.settimeout(10)
        try:
            result = dict(ok=True, text=handle(json.loads(self.rfile.readline(131072))))
        except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError):
            result = dict(ok=False)
        self.wfile.write(json.dumps(result).encode() + b"\n")


if __name__ == "__main__":
    endpoint = Path("/ipc", ROLE)
    endpoint.unlink(missing_ok=True)
    with socketserver.UnixStreamServer(str(endpoint), Server) as service:
        endpoint.chmod(0o666)
        service.serve_forever()
