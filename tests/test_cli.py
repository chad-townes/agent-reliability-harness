import json
import tempfile
import threading
import unittest
from contextlib import redirect_stdout, redirect_stderr
from http.server import BaseHTTPRequestHandler, HTTPServer
from io import StringIO
from pathlib import Path

from harness.__main__ import main
from harness.core import load, mock
from harness.local import Local


class CLI(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name)
        self.suite = self.out / "suite.json"

    def invoke(self, *args):
        with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            return main(["--out", str(self.out), *args])

    def test_reports(self):
        self.assertEqual(self.invoke(), 0)
        data = json.loads((self.out / "results.json").read_text())
        self.assertEqual(data["summary"]["pass"], 5)
        self.assertIn("5 pass", (self.out / "report.txt").read_text())

    def test_mismatch(self):
        case = load()[0]
        case["expected"] = "wrong"
        self.suite.write_text(json.dumps([case]))
        self.assertEqual(self.invoke("--suite", str(self.suite)), 1)

    def test_invalid_inputs(self):
        self.suite.write_text(json.dumps(load() * 2))
        for args in [("--suite", str(self.suite)), ("--timeout", "0"), ("--model", "x")]:
            with self.assertRaises(SystemExit) as exc:
                self.invoke(*args)
            self.assertEqual(exc.exception.code, 2)

    def test_loopback_only(self):
        for host in ("example.org", "localhost@127.0.0.1", "localhost.example"):
            with self.assertRaises(ValueError):
                Local("http://" + host, "demo", 1)

    def test_http(self):
        requests = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                requests.append((self.path, body))
                if body["model"] == "down":
                    self.send_error(503)
                    return
                self.send_response(200)
                self.end_headers()
                if body["model"] == "broken":
                    self.wfile.write(b"{}")
                    return
                msg = mock(body["messages"], body.get("tools"))
                self.wfile.write(json.dumps({"choices": [{"message": msg}]}).encode())

        with HTTPServer(("127.0.0.1", 0), Handler) as server:
            thread = threading.Thread(target=server.serve_forever, args=(0.02,))
            thread.start()
            try:
                args = ("--endpoint", f"http://127.0.0.1:{server.server_port}/v1", "--model")
                self.assertEqual(self.invoke(*args, "demo"), 0)
                self.assertEqual(len(requests), 8)
                path, body = requests[-1]
                self.assertEqual(path, "/v1/chat/completions")
                self.assertEqual(body["messages"][-1]["tool_call_id"], "backup")
                self.assertNotIn("expected", body)
                for model in ("down", "broken"):
                    self.assertEqual(self.invoke(*args, model), 2)
                    data = json.loads((self.out / "results.json").read_text())
                    self.assertEqual(data["summary"]["error"], 5)
            finally:
                server.shutdown()
                thread.join()
