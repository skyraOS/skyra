"""Capture a local-only Codex session, fresh then resumed, and assert prompt/tool isolation (no model call).

72's verify_provider.py, for 73's resume path. A local server answers the first
turn with a minimal response, so Codex keeps the session; the resumed turn's
request must hold only the system prompt, the first frame, that reply, and the
second turn's text, with no tools. Usage: python3 -I verify_resume.py
"""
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
REPLY = '{"step": "final: give-up"}'


def sse(*events):
    return "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events).encode()


class Capture(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        requests.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        n = len(requests)
        body = sse({"type": "response.created", "response": {"id": f"resp_{n}"}},
                   {"type": "response.output_item.done", "output_index": 0,
                    "item": {"type": "message", "role": "assistant", "id": f"msg_{n}",
                             "content": [{"type": "output_text", "text": REPLY}]}},
                   {"type": "response.completed", "response": {
                       "id": f"resp_{n}", "usage": {"input_tokens": 10, "input_tokens_details": {"cached_tokens": 0},
                                                    "output_tokens": 5, "output_tokens_details": {"reasoning_tokens": 0},
                                                    "total_tokens": 15}}})
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def thread(stdout):
    for line in stdout.splitlines():
        e = json.loads(line)
        if e.get("type") == "thread.started":
            return e["thread_id"]


with http.server.HTTPServer(("127.0.0.1", 0), Capture) as server:
    threading.Thread(target=server.serve_forever, daemon=True).start()
    system = (HERE / "prompts" / (os.environ.get("PROMPT", "program") + ".txt")).read_text().rstrip("\n")
    first, second = "Verification frame, not an experiment run.", "The frame continues:\nNext free level: $3"
    config = {"model_provider": "probe", "model_providers.probe.name": "probe",
              "model_providers.probe.base_url": f"http://127.0.0.1:{server.server_port}",
              "model_providers.probe.wire_api": "responses",
              "model_providers.probe.requires_openai_auth": False,
              "model_providers.probe.request_max_retries": 0}
    model = os.environ.get("MODEL", "gpt-6.1-sol")
    with tempfile.TemporaryDirectory(prefix="experiment73-verify-") as root:
        p = subprocess.run(command(system, first, root, model, config, keep=True), capture_output=True,
                           text=True, input=first, cwd=root, timeout=45)
        tid = thread(p.stdout)
        assert tid, p.stderr + p.stdout
        n = len(requests)
        q = subprocess.run(command(system, second, root, model, config, resume=tid), capture_output=True,
                           text=True, input=second, cwd=root, timeout=45)
        assert thread(q.stdout) == tid, q.stderr + q.stdout
    server.shutdown()
assert n >= 1 and len(requests) > n, (n, len(requests), p.stderr[-500:], q.stderr[-500:])


def messages(request):
    assert not request.get("tools"), request.get("tools")
    out = []
    for item in request["input"]:
        if item["type"] == "additional_tools":
            assert item["tools"] == [], item
        else:
            assert item["type"] == "message", item
            out.append((item["role"], [c["text"] for c in item["content"]]))
    assert request["reasoning"]["effort"] == "high"
    return out


for r in requests[:n]:
    assert messages(r) == [("developer", [system]), ("user", [first])], messages(r)
for r in requests[n:]:
    assert messages(r) == [("developer", [system]), ("user", [first]), ("assistant", [REPLY]),
                           ("user", [second])], messages(r)
print(f"PASS: fresh and resumed turns ({len(requests)} requests): native tools empty; "
      "the system prompt, the frames and the reply only; high effort.")
