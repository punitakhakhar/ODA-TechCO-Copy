"""Run a domain agent against the ODA MCP server.
  python -m agents.run_agent assurance                # auto: Claude if credentials exist, else rules
  python -m agents.run_agent billing --mode claude    # needs `ant auth login` or ANTHROPIC_API_KEY
  python -m agents.run_agent fulfillment --mode rules # offline deterministic playbook
The agent is an MCP *client*: it starts mcp_server/server.py over stdio and only sees its allow-listed tools."""
import argparse, asyncio, json, os, sys

from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

from agents.definitions import AGENTS, PLAYBOOKS

MODEL = os.environ.get("ODA_AGENT_MODEL", "claude-opus-5-5")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def log(msg):
    print(msg, flush=True)


def _text(result) -> str:
    return "\n".join(getattr(c, "text", "") for c in result.content)


def has_claude_credentials() -> bool:
    return any(os.environ.get(k) for k in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE")) or \
        os.path.isdir(os.path.expanduser("~/.config/anthropic"))


async def run(agent: str, mode: str, goal: str | None):
    spec = AGENTS[agent]
    params = StdioServerParameters(command=sys.executable, args=["-m", "mcp_server.server"], cwd=ROOT,
                                   env={**os.environ, "PYTHONPATH": ROOT})
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = [t for t in (await session.list_tools()).tools if t.name in spec["tools"]]
            log(f"== {spec['title']} | MCP tools: {', '.join(t.name for t in tools)}")
            if mode == "auto":
                mode = "claude" if has_claude_credentials() else "rules"
            log(f"== mode: {mode}" + (f" ({MODEL})" if mode == "claude" else " (deterministic playbook)"))
            if mode == "rules":
                async def t(name, **kw):
                    assert name in spec["tools"], f"tool {name} not allowed for {agent}"
                    out = _text(await session.call_tool(name, kw))
                    log(f"  -> {name}({', '.join(f'{k}={v}' for k, v in kw.items())})")
                    try:
                        return json.loads(out)
                    except json.JSONDecodeError:
                        return {"raw": out}
                await PLAYBOOKS[agent](t, log)
            else:
                await claude_loop(session, spec, tools, goal or spec["goal"])


async def claude_loop(session, spec, tools, goal):
    """Manual agentic loop on the Messages API: Claude picks tools, we execute them through MCP."""
    import anthropic
    client = anthropic.AsyncAnthropic()
    api_tools = [{"name": t.name, "description": t.description or "", "input_schema": t.inputSchema} for t in tools]
    messages = [{"role": "user", "content": f"Today is {__import__('datetime').date.today()}. Goal: {goal}"}]
    for turn in range(30):
        resp = await client.beta.messages.create(
            model=MODEL, max_tokens=16000, system=spec["system"], tools=api_tools, messages=messages,
            thinking={"type": "adaptive"}, output_config={"effort": "medium"},
            betas=["server-side-fallback-2026-07-01"], fallbacks="default")
        messages.append({"role": "assistant", "content": resp.content})   # keep blocks intact (thinking, tool_use)
        for b in resp.content:
            if b.type == "text" and b.text.strip():
                log(b.text.strip())
        if resp.stop_reason == "refusal":
            log("!! model declined this request")
            return
        if resp.stop_reason != "tool_use":
            return
        results = []
        for b in resp.content:
            if b.type != "tool_use":
                continue
            log(f"  -> {b.name}({json.dumps(b.input)[:200]})")
            try:
                out = _text(await session.call_tool(b.name, b.input))
                results.append({"type": "tool_result", "tool_use_id": b.id, "content": out[:20000]})
            except Exception as e:  # tool failures go back to Claude, flagged as errors
                results.append({"type": "tool_result", "tool_use_id": b.id, "content": str(e), "is_error": True})
        messages.append({"role": "user", "content": results})
    log("!! stopped after 30 turns")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("agent", choices=list(AGENTS))
    ap.add_argument("--mode", default="auto", choices=["auto", "claude", "rules"])
    ap.add_argument("--goal")
    a = ap.parse_args()
    asyncio.run(run(a.agent, a.mode, a.goal))


if __name__ == "__main__":
    main()
