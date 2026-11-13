"""Direct Anthropic check of thinking.type=between_tools on claude-sonnet-5-5.
Prints status, error message and content block types only; secrets are never printed.
Usage: MK=... python3 between_tools.py <auth_index>"""
import json, os, sys, urllib.request

MK, AUTH = os.environ["MK"], sys.argv[1]
SYSTEM = "You are Claude Code, Anthropic's official CLI for Claude."
TOOL = {"name": "get_weather", "description": "Get the current weather for a city.",
        "input_schema": {"type": "object", "properties": {"city": {"type": "string"}}, "required": ["city"]}}


def anthropic(body):
    req = {"auth_index": AUTH, "method": "POST", "url": "https://api.anthropic.com/v1/messages",
           "header": {"Authorization": "Bearer $TOKEN$", "anthropic-version": "2023-06-01",
                      "anthropic-beta": "oauth-2025-04-20", "Content-Type": "application/json"},
           "data": json.dumps(body)}
    r = urllib.request.Request("http://127.0.0.1:8317/v0/management/api-call", json.dumps(req).encode(),
                               {"Authorization": "Bearer " + MK, "Content-Type": "application/json"})
    with urllib.request.urlopen(r, timeout=180) as resp:
        out = json.loads(resp.read())
    try:
        parsed = json.loads(out["body"])
    except ValueError:
        parsed = {"raw": out["body"][:200]}
    return out["status_code"], parsed


def describe(parsed):
    if not isinstance(parsed, dict):
        return ""
    if "error" in parsed:
        return (parsed["error"] or {}).get("message", "")[:200]
    blocks = []
    for b in parsed.get("content", []):
        t = b.get("type")
        if t == "thinking":
            t += "(text=%d,sig=%s)" % (len(b.get("thinking", "")), bool(b.get("signature")))
        blocks.append(t)
    return "stop=%s blocks=%s" % (parsed.get("stop_reason"), blocks)


def run(label, thinking, extra, messages, tools=None):
    body = {"model": "claude-sonnet-5-5", "max_tokens": 1024, "system": SYSTEM, "messages": messages,
            "thinking": thinking}
    body.update(extra)
    if tools:
        body["tools"] = tools
    status, parsed = anthropic(body)
    print(f"{label} -> HTTP {status} {describe(parsed)}")
    return status, parsed


BT = {"type": "between_tools"}
simple = [{"role": "user", "content": "Reply with exactly: OK"}]
for effort in ("low", "medium", "high", "xhigh", "max"):
    run(f"between_tools effort={effort}", BT, {"output_config": {"effort": effort}}, simple)
run("between_tools no effort", BT, {}, simple)
run("between_tools+display=omitted", {"type": "between_tools", "display": "omitted"}, {}, simple)

# Multi-step tool loop: the model writes progress updates between tool calls.
task = [{"role": "user", "content": "Check the weather in Paris and then in Berlin using the tool, one call at a time, "
                                    "then tell me which is warmer."}]
status, first = run("tools turn1", BT, {}, task, [TOOL])
if status == 200 and first.get("stop_reason") == "tool_use":
    tool_use = [b for b in first["content"] if b["type"] == "tool_use"][0]
    turn2 = task + [{"role": "assistant", "content": first["content"]},
                    {"role": "user", "content": [{"type": "tool_result", "tool_use_id": tool_use["id"],
                                                  "content": "18C, sunny"}]}]
    status, second = run("tools turn2 (blocks passed back unchanged)", BT, {}, turn2, [TOOL])
    if status == 200 and second.get("stop_reason") == "tool_use":
        tool_use2 = [b for b in second["content"] if b["type"] == "tool_use"][0]
        turn3 = turn2 + [{"role": "assistant", "content": second["content"]},
                         {"role": "user", "content": [{"type": "tool_result", "tool_use_id": tool_use2["id"],
                                                       "content": "12C, cloudy"}]}]
        run("tools turn3", BT, {}, turn3, [TOOL])
print("EXIT=0")
