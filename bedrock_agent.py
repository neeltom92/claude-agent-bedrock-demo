#!/usr/bin/env python3
"""Self-hosted Claude agent loop on Amazon Bedrock (Converse API), with optional Bedrock Guardrails.

This is the do-it-yourself version of what Claude Managed Agents does for you:
  you send a task -> Claude asks to run a tool -> this script runs it -> sends the result back -> repeat.

No pip installs: Python 3 stdlib + AWS CLI v2 (the CLI handles AWS auth and SigV4 signing).

Usage:
  export MODEL_ID=<Bedrock model or inference profile ID>      # required
  export GUARDRAIL_ID=<guardrail ID>  GUARDRAIL_VERSION=<n>     # optional
  python3 bedrock_agent.py "your task here"   # asks before every command
  python3 bedrock_agent.py --yes              # built-in primes demo, no prompts (safe to run from Claude Code)
"""
import json
import os
import subprocess
import sys
import tempfile

MODEL_ID = os.environ.get("MODEL_ID")
GUARDRAIL_ID = os.environ.get("GUARDRAIL_ID")
GUARDRAIL_VERSION = os.environ.get("GUARDRAIL_VERSION", "DRAFT")
MAX_TURNS = 15          # safety cap on agent loop iterations
CMD_TIMEOUT = 60        # seconds per shell command
WORKDIR = tempfile.mkdtemp(prefix="claude-agent-")  # commands run here, not in your repo

# Same task as cma_demo.py, so the two runs can be compared side by side.
DEFAULT_TASK = "Write primes.py that prints the first 20 primes, run it with python3, and show me the output."
AUTO_APPROVE = False  # set by --yes; main() only allows it for DEFAULT_TASK

SYSTEM = [{"text": (
    "You are a concise DevOps engineer. You can run shell commands with the run_command tool. "
    f"Each command runs in {WORKDIR} on the user's laptop, and the user may be asked to approve it first. "
    "Prefer read-only commands. Never ask for or print secrets. Finish with a short answer."
)}]

TOOL_CONFIG = {"tools": [{"toolSpec": {
    "name": "run_command",
    "description": (
        "Run one shell command in the scratch working directory and return its exit code, stdout and stderr. "
        "The user must approve every command, and may deny it."
    ),
    "inputSchema": {"json": {
        "type": "object",
        "properties": {"command": {"type": "string", "description": "The shell command to run"}},
        "required": ["command"],
        "additionalProperties": False,
    }},
}}]}


def converse(messages):
    """One Bedrock Converse call via the AWS CLI. Returns the parsed JSON response."""
    request = {
        "modelId": MODEL_ID,
        "system": SYSTEM,
        "messages": messages,
        "toolConfig": TOOL_CONFIG,
        "inferenceConfig": {"maxTokens": 8000},
    }
    if GUARDRAIL_ID:
        request["guardrailConfig"] = {
            "guardrailIdentifier": GUARDRAIL_ID,
            "guardrailVersion": GUARDRAIL_VERSION,
            "trace": "enabled",
        }
    # Request goes through a temp file: the history grows every turn and can exceed argv limits.
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        json.dump(request, f)
    try:
        proc = subprocess.run(
            ["aws", "bedrock-runtime", "converse",
             "--cli-input-json", f"file://{f.name}",
             # base64 matches the CLI's output format, so reasoning blobs round-trip unchanged
             # even if the user's config sets cli_binary_format=raw-in-base64-out.
             "--cli-binary-format", "base64",
             "--cli-read-timeout", "300", "--output", "json"],
            capture_output=True, text=True,
        )
    except FileNotFoundError:
        sys.exit("AWS CLI not found. Install AWS CLI v2 and log in first.")
    finally:
        os.unlink(f.name)
    if proc.returncode != 0:
        sys.exit(f"Bedrock call failed:\n{proc.stderr.strip()}")
    return json.loads(proc.stdout)


def run_command(command):
    """Human-in-the-loop: ask before running anything on this machine. Returns (output, is_error)."""
    print(f"\n[tool] run_command: {command}")
    if AUTO_APPROVE:
        print("  auto-approved (--yes, built-in demo task)")
        return _execute(command)
    try:
        approved = input("  allow? [y/N] ").strip().lower() == "y"
    except EOFError:  # no terminal attached (CI, piped stdin): deny by default
        approved = False
    if not approved:
        return "The user denied this command.", True
    return _execute(command)


def _execute(command):
    try:
        p = subprocess.run(command, shell=True, cwd=WORKDIR, capture_output=True,
                           text=True, errors="replace", timeout=CMD_TIMEOUT)
    except subprocess.TimeoutExpired:
        return f"Command timed out after {CMD_TIMEOUT}s.", True
    # Keep tool results small so the conversation doesn't balloon.
    return f"exit={p.returncode}\nstdout:\n{p.stdout[-4000:]}\nstderr:\n{p.stderr[-2000:]}", p.returncode != 0


def handle_tool_use(tool_use):
    """Validate the model's tool call (trust boundary), run it, build a Converse toolResult block."""
    tool_input = tool_use.get("input")
    command = tool_input.get("command") if isinstance(tool_input, dict) else None
    if tool_use.get("name") != "run_command" or not isinstance(command, str) or not command.strip():
        text, is_error = f"Unknown tool or invalid input: {json.dumps(tool_use)[:300]}", True
    else:
        text, is_error = run_command(command)
    return {"toolResult": {
        "toolUseId": tool_use["toolUseId"],
        "content": [{"text": text}],
        "status": "error" if is_error else "success",
    }}


def main():
    global AUTO_APPROVE
    if not MODEL_ID:
        sys.exit("Set MODEL_ID first. See CLAUDE.md -> 'Find your model ID'.")
    args = sys.argv[1:]
    AUTO_APPROVE = "--yes" in args
    task = " ".join(a for a in args if a != "--yes")
    # --yes runs model-chosen commands unprompted, so only allow it for the known, harmless demo task.
    if AUTO_APPROVE and task:
        sys.exit("--yes only works with the built-in demo task. Custom tasks always ask before each command.")
    task = task or DEFAULT_TASK
    print(f"model={MODEL_ID} guardrail={GUARDRAIL_ID or 'none'} workdir={WORKDIR}\ntask: {task}\n")

    messages = [{"role": "user", "content": [{"text": task}]}]
    for _ in range(MAX_TURNS):
        response = converse(messages)
        message = response["output"]["message"]
        messages.append(message)  # append the full content (incl. reasoning blocks), not just the text

        for block in message["content"]:
            if "text" in block:
                print(block["text"])

        stop = response["stopReason"]
        if stop == "guardrail_intervened":
            print("\n[guardrail] Bedrock Guardrails blocked this turn.")
            trace = response.get("trace", {}).get("guardrail")
            if trace:
                print(json.dumps(trace, indent=2)[:2000])
            return
        if stop != "tool_use":
            print(f"\n--- done (stopReason={stop}) ---")
            return

        tool_results = [handle_tool_use(b["toolUse"]) for b in message["content"] if "toolUse" in b]
        if not tool_results:  # tool_use stop with no tool blocks: an empty user message would be rejected
            print("\n--- stopped: tool_use with no tool calls ---")
            return
        messages.append({"role": "user", "content": tool_results})  # all results in one message

    print(f"\n--- stopped: hit MAX_TURNS={MAX_TURNS} ---")


if __name__ == "__main__":
    main()
