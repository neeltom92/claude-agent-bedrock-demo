"""Minimal Claude Managed Agents demo.

Flow: environment (sandbox config) -> agent (model + tools, versioned) -> session (one run) -> stream events.
Anthropic runs the agent loop and the container; this script only sends a task and prints what happens.
"""
import anthropic

client = anthropic.Anthropic()  # ANTHROPIC_API_KEY or `ant auth login` profile

# 1. Environment: what the sandbox container looks like (networking etc). Create once, reuse.
env = client.beta.environments.create(
    name="demo-env",
    config={"type": "cloud", "networking": {"type": "limited", "allow_package_managers": True}},
)

# 2. Agent: persisted + versioned config. In real use create once (or `ant apply`) and store the ID.
agent = client.beta.agents.create(
    name="Demo Coder",
    model="claude-opus-5-5",
    system="You are a concise engineer. Do the work in the sandbox, then report the result in 2 lines.",
    tools=[{
        "type": "agent_toolset_20260401",  # built-in bash, file read/write/edit, etc. running in the container
        "default_config": {"enabled": True, "permission_policy": {"type": "auto"}},
        "configs": [
            {"name": "web_fetch", "enabled": False},
            {"name": "web_search", "enabled": False},
        ],
    }],
)

# 3. Session: one run of the agent, gets its own fresh container.
session = client.beta.sessions.create(
    agent={"type": "agent", "id": agent.id, "version": agent.version},
    environment_id=env.id,
)
print(f"agent={agent.id} session={session.id}")
print(f"Trace: https://platform.claude.com/workspaces/default/sessions/{session.id}\n")

TASK = "Write primes.py that prints the first 20 primes, run it, and show me the output."

# 4. Stream-first: open the event stream, then send the task.
with client.beta.sessions.events.stream(session_id=session.id) as stream:
    client.beta.sessions.events.send(
        session_id=session.id,
        events=[{"type": "user.message", "content": [{"type": "text", "text": TASK}]}],
    )
    for event in stream:
        if event.type == "agent.message":
            for block in event.content:
                if block.type == "text":
                    print(block.text, end="", flush=True)
        elif event.type == "agent.tool_use":
            print(f"\n[tool] {event.name}: {str(event.input)[:120]}")
            if event.evaluated_permission == "ask":  # auto policy couldn't decide: human approves
                try:
                    ok = input("  allow? [y/N] ").strip().lower() == "y"
                except EOFError:  # no terminal attached: deny by default
                    ok = False
                client.beta.sessions.events.send(
                    session_id=session.id,
                    events=[{"type": "user.tool_confirmation", "tool_use_id": event.id,
                             "result": "allow" if ok else "deny"}],
                )
        elif event.type == "session.status_idle":
            if event.stop_reason.type != "requires_action":  # requires_action = waiting on us, keep going
                break
        elif event.type == "session.status_terminated":
            break

print("\n--- done ---")
