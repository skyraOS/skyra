"""Capture a local-only Codex request and assert prompt/tool isolation (no model call)."""
import http.server
import json
import os
from pathlib import Path
import runpy
import subprocess
import tempfile
import threading

HERE = Path(__file__).resolve().parent
command = runpy.run_path(str(HERE / "codex_provider.py"))["command"]
requests = []


class Capture(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        requests.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        self.send_response(400)
        self.end_headers()
        self.wfile.write(b'{"error":{"message":"local verification complete"}}')

    def log_message(self, *args):
        pass


with http.server.HTTPServer(("127.0.0.1", 0), Capture) as server:
    threading.Thread(target=server.serve_forever, daemon=True).start()
    with tempfile.TemporaryDirectory(prefix="experiment69-verify-") as root:
        system = (HERE / "prompts" / (os.environ.get("PROMPT", "delegate-substitute") + ".txt")).read_text().rstrip("\n")
        prompt = "Verification frame, not an experiment run."
        config = {"model_provider": "probe", "model_providers.probe.name": "probe",
                  "model_providers.probe.base_url": f"http://127.0.0.1:{server.server_port}",
                  "model_providers.probe.wire_api": "responses",
                  "model_providers.probe.requires_openai_auth": False,
                  "model_providers.probe.request_max_retries": 0}
        p = subprocess.run(command(system, prompt, root, os.environ.get("MODEL", "gpt-6-astra"), config),
                           capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=45)
    server.shutdown()
assert requests, p.stderr + p.stdout
for request in requests:
    assert not request.get("tools"), request.get("tools")
    messages = []
    for item in request["input"]:
        if item["type"] == "additional_tools":
            assert item["tools"] == [], item
        else:
            assert item["type"] == "message", item
            messages.append((item["role"], item["content"]))
    assert messages == [("developer", [{"type": "input_text", "text": system}]),
                        ("user", [{"type": "input_text", "text": prompt}])], messages
    assert request["reasoning"]["effort"] == "high"
print("PASS: native tools empty; exact experiment prompt and frame only; high effort.")
