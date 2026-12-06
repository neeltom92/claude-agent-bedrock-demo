# claude-agent-bedrock-demo

A minimal Claude agent loop on Amazon Bedrock (with optional Guardrails), next to the same idea on Claude Managed Agents. Details, safety notes and troubleshooting are in [CLAUDE.md](CLAUDE.md).

- **Have Claude Code run it for you:** open Claude Code in this folder and say `Read CLAUDE.md and run the demo.`
- **Run it yourself (Bedrock, no pip needed):** `MODEL_ID=<inference profile id> python3 bedrock_agent.py --yes` for the primes demo, or pass `"your task"` to approve each command.
- **Add a guardrail:** also set `GUARDRAIL_ID` and `GUARDRAIL_VERSION`.
- **Managed Agents version (Anthropic API account):** `pip install anthropic && python3 cma_demo.py`
- **Locked-down laptop with no git clone:** open each file on GitHub, click **Raw**, and copy-paste it into a local folder.
