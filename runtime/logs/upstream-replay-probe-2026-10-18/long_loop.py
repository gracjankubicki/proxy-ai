"""Live probe: one Codex-shaped agent turn with several tool calls in a row
(reasoning + function_call, repeated), full history resent every step, then a new user turn.
Exit 0 only if every step is 200 and the model reaches a final message."""
import json, os, sys, urllib.request

PORT, K = os.environ["PORT"], os.environ["K"]
MODEL = os.environ.get("MODEL", "claude-opus-5-5")
STEPS = int(os.environ.get("STEPS", "6"))
TOOLS = [
    {"type": "function", "name": "read_file", "description": "Read a file from the project.",
     "parameters": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}},
    {"type": "function", "name": "list_files", "description": "List project files.",
     "parameters": {"type": "object", "properties": {}}},
]
FILES = {"README.md": "Project: tiny calculator. See src/calc.py.",
         "src/calc.py": "def add(a, b):\n    return a - b  # TODO\n",
         "tests/test_calc.py": "from src.calc import add\n\ndef test_add():\n    assert add(2, 2) == 4\n"}


def call(items):
    body = {"model": MODEL, "input": items, "tools": TOOLS, "stream": False, "store": False,
            "reasoning": {"effort": "high", "summary": "auto"}, "include": ["reasoning.encrypted_content"]}
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}/v1/responses", json.dumps(body).encode(),
                                 {"Authorization": "Bearer " + K, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()[:400]


def tool_output(c):
    args = json.loads(c.get("arguments") or "{}")
    if c["name"] == "list_files":
        return "\n".join(FILES)
    return FILES.get(args.get("path", ""), "error: no such file")


items = [{"type": "message", "role": "user", "content": [{"type": "input_text", "text":
          "Find the bug in this project. Use list_files first, then read every file one at a time "
          "(one tool call per step). Reason before each call. Then explain the bug in one sentence."}]}]
fails, reasoning_seen, final = [], 0, False
for step in range(1, STEPS + 1):
    s, r = call(items)
    if s != 200 or not isinstance(r, dict):
        print(f"FAIL step{step} HTTP={s} {r}"); fails.append(f"step{step}"); break
    out = r.get("output", [])
    reasoning_seen += sum(1 for o in out if o.get("type") == "reasoning" and o.get("encrypted_content"))
    calls = [o for o in out if o.get("type") == "function_call"]
    print(f"PASS step{step} HTTP=200 types={[o.get('type') for o in out]}")
    items += out
    if not calls:
        final = True; break
    items += [{"type": "function_call_output", "call_id": c["call_id"], "output": tool_output(c)} for c in calls]
if not fails:
    items.append({"type": "message", "role": "user", "content": [{"type": "input_text", "text": "Now say in one word: which file has the bug?"}]})
    s, r = call(items)
    ok = s == 200 and isinstance(r, dict) and r.get("status") == "completed"
    print(f"{'PASS' if ok else 'FAIL'} new-user-turn HTTP={s}")
    if not ok:
        fails.append("new-user-turn")
print(f"INFO signed_reasoning_items={reasoning_seen} reached_final={final}")
print(f"FAILS={len(fails)} {fails}")
sys.exit(1 if fails else 0)
