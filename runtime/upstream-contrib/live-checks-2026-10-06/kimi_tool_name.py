"""Live check: does OpenRouter moonshotai/kimi-k3 accept Chat Completions tool
messages without a "name" field? Calls OpenRouter directly, bypassing the proxy.

Variants (same synthetic history, two tool calls and two tool results):
  with_name    - every role=tool message has tool_call_id and name
  without_name - role=tool messages have tool_call_id only (what upstream CPA sends)
Key comes from env OR_KEY and is never printed. Exit 0 always; results on stdout.
"""
import json, os, urllib.request

KEY = os.environ["OR_KEY"]
MODEL = os.environ.get("MODEL", "moonshotai/kimi-k3")


def history(with_name):
    calls = [
        {"id": "call_a", "type": "function", "function": {"name": "exec_command", "arguments": "{\"cmd\":\"date\"}"}},
        {"id": "call_b", "type": "function", "function": {"name": "read_file", "arguments": "{\"path\":\"README\"}"}},
    ]
    tools_out = []
    for call, content in ((calls[0], "Mon Oct 6"), (calls[1], "hello")):
        msg = {"role": "tool", "tool_call_id": call["id"], "content": content}
        if with_name:
            msg["name"] = call["function"]["name"]
        tools_out.append(msg)
    return [
        {"role": "user", "content": "Run date and read README, then reply exactly OK."},
        {"role": "assistant", "content": "", "tool_calls": calls},
        *tools_out,
    ]


TOOLS = [
    {"type": "function", "function": {"name": "exec_command", "parameters": {"type": "object", "properties": {"cmd": {"type": "string"}}}}},
    {"type": "function", "function": {"name": "read_file", "parameters": {"type": "object", "properties": {"path": {"type": "string"}}}}},
]

for variant, with_name in (("with_name", True), ("without_name", False)):
    body = {"model": MODEL, "messages": history(with_name), "tools": TOOLS, "max_tokens": 200}
    req = urllib.request.Request("https://openrouter.ai/api/v1/chat/completions", json.dumps(body).encode(),
                                 {"Authorization": "Bearer " + KEY, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            data = json.loads(r.read())
            choice = data["choices"][0]
            print(f"{variant}: HTTP {r.status} provider={data.get('provider')} finish={choice.get('finish_reason')} text={str(choice['message'].get('content'))[:80]!r}")
    except urllib.error.HTTPError as e:
        print(f"{variant}: HTTP {e.code} {e.read().decode()[:400]}")
