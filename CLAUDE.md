# CLAUDE.md

Guidance for Claude Code (and humans) working in this repo.

## What this repo is

A small, hands-on demo of how a Claude **agent** works, in two flavors:

| File | Runs on | Who runs the agent loop | Who runs the tools |
|---|---|---|---|
| `bedrock_agent.py` | Amazon Bedrock (Converse API), optional Bedrock Guardrails | This script, on your laptop | Your laptop, in a temp dir, after you approve each command |
| `cma_demo.py` | Claude Managed Agents (Anthropic API, beta) | Anthropic | An Anthropic-hosted sandbox container |

Both do the same thing: send a task, let Claude decide which shell commands to run, feed the results back, repeat until Claude has an answer.

**Why two files:** Claude Managed Agents is **not available on Amazon Bedrock**. Orgs that use Bedrock (often with Guardrails) can't call it, but they can run the same agent pattern themselves. `bedrock_agent.py` is that self-hosted version. `cma_demo.py` shows what the managed version looks like, for anyone with an Anthropic API account.

## When the user says "run the demo"

Run the Bedrock primes demo end to end and show the output. This is the Bedrock counterpart of `cma_demo.py`: Claude writes `primes.py`, runs it, and reports the first 20 primes.

1. Check AWS login: `aws sts get-caller-identity`. If it fails, ask the user to log in (for example `aws sso login`) and stop.
2. Check the region: use `AWS_REGION` if set, else `aws configure get region`. If neither is set, ask the user which region their org uses for Bedrock.
3. List Claude inference profiles (command under "Find your model ID"). Prefer the newest Sonnet or Opus. If the user named a model, use that one.
4. Run, from the repo root:
   ```bash
   MODEL_ID=<profile id> python3 bedrock_agent.py --yes
   ```
   `--yes` auto-approves commands, and the script accepts it **only** for the built-in demo task. Add `GUARDRAIL_ID` / `GUARDRAIL_VERSION` if the user wants the guardrail on.
5. If it fails with `AccessDeniedException ... not available for this account`, try the next Claude profile from step 3, at most 3 tries. For other errors, use the Troubleshooting table.
6. Show the user the `[tool]` lines and Claude's final answer, then say which model ran and whether a guardrail was on.

Never run a custom task with `--yes` (the script refuses anyway). For a custom task, give the user the command to run in their own terminal so they can approve each step.

## The agent loop in one picture

```
you: task ──► Claude (Bedrock) ──► "run_command: df -h ~"   (stopReason = tool_use)
                    ▲                        │
                    │                 you approve [y/N]
                    │                        │
                    └──── toolResult ◄── command runs in a temp dir
          ... repeats until stopReason = end_turn (answer) or guardrail_intervened
```

With Managed Agents the same loop exists, but Anthropic runs it and the container. You only send the task and read events.

## bedrock_agent.py

### Requirements
- Python 3.8+ (stdlib only, **no pip install**).
- AWS CLI v2, logged in (`aws sts get-caller-identity` works). SSO, profiles, and env credentials all work, since the CLI does the auth.
- IAM: `bedrock:InvokeModel` on the inference profile and the foundation models behind it. If you use a guardrail, also `bedrock:ApplyGuardrail` on it.
- The Claude model must be enabled for the account in the Bedrock console (Model access).

### Find your model ID
Bedrock usually needs an **inference profile ID** (with a `us.` / `eu.` / `global.` prefix), not the bare model ID:

```bash
aws bedrock list-inference-profiles \
  --query "inferenceProfileSummaries[?contains(inferenceProfileId,'anthropic')].inferenceProfileId" --output text
```

Pick one your account has access to, e.g. `us.anthropic.claude-sonnet-5-5`. Your platform team may have a list of approved models. Use one from that list.

### Find your guardrail (optional)
```bash
aws bedrock list-guardrails --query "guardrails[].[id,name,version]" --output table
```

### Run
```bash
export AWS_REGION=us-east-1                      # the region your org uses for Bedrock
export MODEL_ID=us.anthropic.claude-sonnet-5-5   # from the step above
export GUARDRAIL_ID=<id>                         # optional
export GUARDRAIL_VERSION=1                       # optional, default DRAFT

python3 bedrock_agent.py --yes                   # built-in primes demo, no prompts
python3 bedrock_agent.py                         # same demo, asks before each command
python3 bedrock_agent.py "List the 5 largest files in my home Downloads folder"   # custom task, always asks
```

Every command Claude wants to run is printed first. Type `y` to allow it. Anything else denies it, and Claude is told it was denied and adapts. With no terminal attached (CI, piped input, or Claude Code running the script), every command is denied, unless it's the built-in demo with `--yes`.

Expected demo output (shape; exact wording varies):
```
[tool] run_command: cat > primes.py << 'EOF' ...
  auto-approved (--yes, built-in demo task)
[tool] run_command: python3 primes.py
  auto-approved (--yes, built-in demo task)
The first 20 primes: 2 3 5 7 11 13 17 19 23 29 31 37 41 43 47 53 59 61 67 71
--- done (stopReason=end_turn) ---
```

### Test the guardrail
1. Run once with no `GUARDRAIL_ID` and confirm a normal task works.
2. Set `GUARDRAIL_ID` / `GUARDRAIL_VERSION` and give a task that hits one of your guardrail's denied topics or word filters. The script prints `[guardrail] Bedrock Guardrails blocked this turn.` and the guardrail trace (which policy fired).
3. Give a normal task with the guardrail on and confirm it still works. Guardrails check both the input and the model's output.

### Safety model (read before running at work)
- Commands run **on your machine**, as your user. The only sandbox is a fresh temp directory as the working directory, plus your `y` approval. A command can still `cd` out of it. Read each command before approving.
- Prefer read-only tasks when trying this out.
- Limits in the code: `MAX_TURNS = 15` loop iterations, `CMD_TIMEOUT = 60` seconds per command, tool output trimmed to the last 4 KB.
- Nothing is sent anywhere except the Bedrock Converse call (prompt, tool calls, and trimmed command output).

### Troubleshooting

| Error | Meaning | Fix |
|---|---|---|
| `AccessDeniedException ... is not available for this account` | Model not enabled, or not on your allowlist | Pick another model ID from the list, or request model access |
| `AccessDeniedException ... not authorized to perform: bedrock:InvokeModel` | IAM policy | Ask for `bedrock:InvokeModel` on that inference profile |
| `ResourceNotFoundException ... use case details have not been submitted` | Account hasn't submitted Anthropic's use-case form in Bedrock | Submit it in the Bedrock console (Model access), wait ~15 min |
| `ValidationException` on the model ID | Bare model ID where an inference profile is required | Use the `us.` / `global.` profile ID |
| Guardrail `AccessDenied` | Missing permission | Ask for `bedrock:ApplyGuardrail` on the guardrail |
| `Unable to locate credentials` / expired token | CLI not logged in | `aws sso login` (or your usual login), then retry |
| `Read timeout on endpoint URL` | Long response | The script already sets `--cli-read-timeout 300`. Try a smaller task |

## cma_demo.py (Claude Managed Agents, not Bedrock)

Only for a personal or company Anthropic API account (Claude Console). It does **not** work with Bedrock credentials.

```bash
pip install anthropic
ant auth login            # or export ANTHROPIC_API_KEY
python3 cma_demo.py
```

It creates an environment, an agent, and a session. Claude writes and runs `primes.py` in Anthropic's sandbox, and the script prints a Console link that replays every step. Billing is tokens plus session runtime. Session history is stored by Anthropic until deleted. Each run creates a new agent, so in real use create it once and reuse the ID.

Managed Agents is also offered through **Claude Platform on AWS** (Anthropic-operated, IAM + AWS Marketplace billing, separate from Bedrock). Swap `anthropic.Anthropic()` for `anthropic.AnthropicAWS()` and set `AWS_REGION` + `ANTHROPIC_AWS_WORKSPACE_ID`.

## Rules for Claude Code in this repo

- Keep `bedrock_agent.py` dependency-free: stdlib + AWS CLI only. It must run on locked-down laptops where `pip install` is blocked.
- Never hardcode AWS account IDs, guardrail IDs, model allowlists, ARNs, or credentials in files or commits. Everything org-specific comes from env vars.
- Keep `--yes` limited to `DEFAULT_TASK`. Never widen it to custom tasks or add another auto-approve path. Human approval is the safety model.
- Validate tool input from the model before running anything (see `handle_tool_use`).
- Send all tool results for one assistant turn back in a single user message.
- Append the assistant's full `content` to history, not just its text. It can contain reasoning blocks that must be passed back unchanged.
- To add a tool: add a `toolSpec` to `TOOL_CONFIG`, then a branch in `handle_tool_use`. Keep tool results short.
- Check changes with `python3 -m py_compile bedrock_agent.py cma_demo.py`, then a run with a read-only task.
