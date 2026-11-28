"""Tool-free Codex CLI transport for experiment 70; no experiment logic here.

73 adds: each turn's usage is printed, and with a session, one Codex session per
frame. The first turn keeps its session (no --ephemeral); each later turn is
`codex exec resume` in the same directory, which is what OpenAI's prompt cache
reuses (73's README, Codex cache probes). verify_resume.py checks that a resumed
request is as isolated as a fresh one.
"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
VERSION = "codex-cli 0.160.0"


class Session:
    """One frame's Codex session: its thread, its directory, and the usage reported so far."""
    def __init__(self):
        self.thread, self.root, self.totals = None, None, {}

    def close(self):
        """The directory goes; the session's record stays in ~/.codex/sessions, as Codex keeps it."""
        if self.root:
            shutil.rmtree(self.root, ignore_errors=True)


def command(system, prompt, root, model, provider_config=None, keep=False, resume=None):
    root = Path(root)
    instructions = root / "instructions.txt"
    instructions.write_text(system)
    config = json.loads((HERE / "codex-config.json").read_text())
    config.update(model_catalog_json=str(HERE / "codex-models.json"),
                  model_instructions_file=str(instructions))
    if provider_config:
        config.update(provider_config)
    binary = os.environ.get("CODEX_BINARY", "codex")
    if resume:  # resume takes no -C: it runs in its directory, the one the session started in
        args = [binary, "exec", "resume", "--ignore-user-config", "--ignore-rules", "--skip-git-repo-check",
                "--strict-config", "--json", "-m", model]
    else:
        args = [binary, "exec", "--ignore-user-config", "--ignore-rules"] + ([] if keep else ["--ephemeral"]) + \
               ["--skip-git-repo-check", "--strict-config", "--json", "-C", str(root), "-m", model]
    for key, value in config.items():
        args.extend(["-c", key + "=" + json.dumps(value)])
    return args + ([resume, "-"] if resume else ["--", "-"])


def complete(system, prompt, session=None):
    binary = os.environ.get("CODEX_BINARY", "codex")
    version = subprocess.run([binary, "--version"], capture_output=True, text=True, check=True).stdout.strip()
    if version != VERSION:
        raise SystemExit(f"Reverify tool isolation before using {version}; verified: {VERSION}")
    model = os.environ.get("MODEL", "gpt-6.1-sol")
    catalog = json.loads((HERE / "codex-models.json").read_text())["models"]
    if model not in {m["slug"] for m in catalog}:
        raise SystemExit(f"Model {model} is not in the verified tool-free catalog")
    env = {k: v for k, v in os.environ.items()
           if k not in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")}
    if session is None:
        with tempfile.TemporaryDirectory(prefix="experiment70-") as root:
            p = subprocess.run(command(system, prompt, root, model), capture_output=True,
                               text=True, env=env, input=prompt)
    else:
        if session.root is None:
            session.root = tempfile.mkdtemp(prefix="experiment73-")
        p = subprocess.run(command(system, prompt, session.root, model, keep=True, resume=session.thread),
                           capture_output=True, text=True, env=env, input=prompt, cwd=session.root)
    if p.returncode:
        raise SystemExit(f"codex CLI exit {p.returncode}: {p.stderr.strip()} {p.stdout.strip()[-1500:]}")
    messages = []
    for line in p.stdout.splitlines():
        event = json.loads(line)
        item = event.get("item", {})
        if event.get("type") == "thread.started" and session is not None:
            if session.thread and event["thread_id"] != session.thread:
                raise SystemExit(f"codex resumed {event['thread_id']}, not the frame's session {session.thread}")
            session.thread = event["thread_id"]
        if event.get("type") == "item.completed" and item.get("type") == "agent_message":
            messages.append(item["text"])
        if event.get("type") == "turn.completed":  # 73: usage for the cache tally
            usage = event.get("usage", {})
            if session is not None:  # a session's usage is its running total: this turn is the difference
                total = usage
                usage = {k: v - session.totals.get(k, 0) for k, v in total.items()}
                session.totals = total
                usage["session"] = session.thread
            print("--- usage: " + json.dumps(usage), flush=True)
        if event.get("type") == "turn.failed":
            raise SystemExit(f"codex turn failed: {event.get('error')}")
    if not messages:
        raise SystemExit("unparsed reply: codex returned no agent message")
    return messages[-1]
