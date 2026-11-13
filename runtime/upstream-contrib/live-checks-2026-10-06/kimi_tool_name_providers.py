"""Live check per OpenRouter provider: moonshotai/kimi-k3 with role=tool messages
lacking "name", on the history shape Codex produces (call_id "exec_command:0"
repeated in every turn, as in openai_compat_executor_kimi_tool_links_test.go).
Each provider is pinned (allow_fallbacks=false). Key from env OR_KEY, never printed.
"""
import json, os, sys, time, urllib.request

KEY = os.environ["OR_KEY"]
PROVIDERS = sys.argv[1:]


def history(with_name):
    msgs = [{"role": "user", "content": "Run the commands, then reply exactly OK."}]
    for turn in range(3):
        if turn:
            msgs.append({"role": "user", "content": "Continue"})
        calls = [
            {"id": "exec_command:0", "type": "function", "function": {"name": "exec_command", "arguments": json.dumps({"cmd": f"t{turn}a"})}},
            {"id": "read_file:1", "type": "function", "function": {"name": "read_file", "arguments": json.dumps({"path": f"t{turn}"})}},
        ]
        msgs.append({"role": "assistant", "content": "", "tool_calls": calls})
        for call in calls:
            m = {"role": "tool", "tool_call_id": call["id"], "content": "ok"}
            if with_name:
                m["name"] = call["function"]["name"]
            msgs.append(m)
    return msgs


TOOLS = [
    {"type": "function", "function": {"name": "exec_command", "parameters": {"type": "object", "properties": {"cmd": {"type": "string"}}}}},
    {"type": "function", "function": {"name": "read_file", "parameters": {"type": "object", "properties": {"path": {"type": "string"}}}}},
]

for provider in PROVIDERS:
    for variant, with_name in (("with_name", True), ("without_name", False)):
        body = {"model": "moonshotai/kimi-k3", "messages": history(with_name), "tools": TOOLS, "max_tokens": 200,
                "provider": {"order": [provider], "allow_fallbacks": False}}
        req = urllib.request.Request("https://openrouter.ai/api/v1/chat/completions", json.dumps(body).encode(),
                                     {"Authorization": "Bearer " + KEY, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                data = json.loads(r.read())
                c = data["choices"][0]
                print(f"{provider:16} {variant:13} HTTP {r.status} served_by={data.get('provider')} finish={c.get('finish_reason')}")
        except urllib.error.HTTPError as e:
            print(f"{provider:16} {variant:13} HTTP {e.code} {e.read().decode()[:300]}")
        time.sleep(1)
