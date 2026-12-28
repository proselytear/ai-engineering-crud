"""Проверка двух запусков notes-spec через stdio. Модель и сеть не нужны."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parent
META = {"io.modelcontextprotocol/protocolVersion": "2026-07-28",
        "io.modelcontextprotocol/clientCapabilities": {}}


def request(number, method, **params):
    return {"jsonrpc": "2.0", "id": number, "method": method, "params": {"_meta": META, **params}}


def exchange(filename):
    messages = [request(1, "server/discover"), request(2, "tools/list"), request(3, "ping")]
    for number, args in enumerate(({"rev": "B1"}, {"rev": "B2"}, {"rev": "B9"},
                                   {"rev": "B1", "path": "other"}), start=4):
        messages.append(request(number, "tools/call", name="read_spec", arguments=args))
    messages.append(request(8, "tools/list", _meta={}))
    messages.append({"jsonrpc": "2.0", "method": "notifications/initialized"})
    wire = "".join(json.dumps(message) + "\n" for message in messages)
    with tempfile.TemporaryDirectory() as work:
        run = subprocess.run([sys.executable, "-I", "-B", "-S", str(ROOT / filename)],
                             input=wire.encode(), capture_output=True, check=True, cwd=work, timeout=10)
    return [json.loads(line) for line in run.stdout.splitlines()]


class Contract(unittest.TestCase):
    def test_only_discovery_and_tool_list_gain_cache_fields(self):
        original = exchange("server.py")
        compatible = exchange("compatible.py")
        self.assertEqual([reply["id"] for reply in original], list(range(1, 9)))
        for reply in original[:2]:
            self.assertNotIn("ttlMs", reply["result"])
            self.assertNotIn("cacheScope", reply["result"])
            reply["result"].update(ttlMs=0, cacheScope="private")
        self.assertEqual(compatible, original)
        self.assertEqual(compatible[1]["result"]["tools"][0]["name"], "read_spec")
        for reply, rev in zip(compatible[3:5], ("B1", "B2")):
            doc = json.loads(reply["result"]["content"][0]["text"])
            path = f"harness/specs/{rev}.md"
            self.assertEqual(doc["source"], path)
            self.assertEqual(doc["text"], (ROOT.parents[1] / "notes_demo/specs" / f"{rev}.md").read_bytes().decode())
        for reply in compatible[5:7]:
            self.assertTrue(reply["result"]["isError"])
        self.assertEqual(compatible[7]["error"]["code"], -32602)


if __name__ == "__main__":
    unittest.main()
