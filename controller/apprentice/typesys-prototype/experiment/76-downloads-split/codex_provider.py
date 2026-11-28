"""Tool-free Codex CLI transport for experiment 70; no experiment logic here."""
import json
import os
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
VERSION = "codex-cli 0.160.0"


def command(system, prompt, root, model, provider_config=None):
    root = Path(root)
    instructions = root / "instructions.txt"
    instructions.write_text(system)
    config = json.loads((HERE / "codex-config.json").read_text())
    config.update(model_catalog_json=str(HERE / "codex-models.json"),
                  model_instructions_file=str(instructions))
    if provider_config:
        config.update(provider_config)
    args = [os.environ.get("CODEX_BINARY", "codex"), "exec", "--ignore-user-config",
            "--ignore-rules", "--ephemeral", "--skip-git-repo-check", "--strict-config",
            "--json", "-C", str(root), "-m", model]
    for key, value in config.items():
        args.extend(["-c", key + "=" + json.dumps(value)])
    return args + ["--", "-"]


def complete(system, prompt, model=None):
    binary = os.environ.get("CODEX_BINARY", "codex")
    version = subprocess.run([binary, "--version"], capture_output=True, text=True, check=True).stdout.strip()
    if version != VERSION:
        raise SystemExit(f"Reverify tool isolation before using {version}; verified: {VERSION}")
    model = model or os.environ.get("MODEL", "gpt-6.1-sol")
    catalog = json.loads((HERE / "codex-models.json").read_text())["models"]
    if model not in {m["slug"] for m in catalog}:
        raise SystemExit(f"Model {model} is not in the verified tool-free catalog")
    env = {k: v for k, v in os.environ.items()
           if k not in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")}
    with tempfile.TemporaryDirectory(prefix="experiment70-") as root:
        p = subprocess.run(command(system, prompt, root, model), capture_output=True,
                           text=True, env=env, input=prompt)
    if p.returncode:
        raise SystemExit(f"codex CLI exit {p.returncode}: {p.stderr.strip()} {p.stdout.strip()[-1500:]}")
    messages = []
    for line in p.stdout.splitlines():
        event = json.loads(line)
        item = event.get("item", {})
        if event.get("type") == "item.completed" and item.get("type") == "agent_message":
            messages.append(item["text"])
        if event.get("type") == "turn.failed":
            raise SystemExit(f"codex turn failed: {event.get('error')}")
    if not messages:
        raise SystemExit("unparsed reply: codex returned no agent message")
    return messages[-1]
