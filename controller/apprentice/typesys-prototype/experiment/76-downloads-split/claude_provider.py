"""Tool-free Claude CLI transport for experiment 72, as in 65 and 67; no experiment logic here."""
import json
import os
import subprocess
import tempfile

MODEL = "claude-opus-5-5"


def command(system, model):
    return ["claude", "-p", "--output-format", "json", "--model", model, "--tools", "",
            "--disable-slash-commands", "--strict-mcp-config", "--mcp-config", '{"mcpServers":{}}',
            "--setting-sources", "user", "--settings", '{"disableAllHooks":true}',
            "--system-prompt", system, "--effort", "high"]


def complete(system, prompt, model=None):
    model = model or os.environ.get("MODEL", MODEL)
    if model != MODEL:
        raise SystemExit(f"Model {model} is not the verified Claude model {MODEL}")
    env = {k: v for k, v in os.environ.items() if k not in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")}
    # The frame goes on stdin: frames grow past 100KB, too large to pass safely as an argument.
    with tempfile.TemporaryDirectory(prefix="experiment72-claude-") as root:
        p = subprocess.run(command(system, model), capture_output=True, text=True, env=env,
                           input=prompt, cwd=root)
    if p.returncode:
        raise SystemExit(f"claude CLI exit {p.returncode}: {p.stderr.strip()} {p.stdout.strip()[-1500:]}")
    out = json.loads(p.stdout)
    if out.get("is_error"):
        raise SystemExit(f"claude turn failed: {str(out.get('result'))[:1500]}")
    if out.get("stop_reason") == "refusal":
        raise SystemExit("declined: stop_reason refusal")
    if not out.get("result"):
        raise SystemExit("unparsed reply: claude returned no result")
    return out["result"]
