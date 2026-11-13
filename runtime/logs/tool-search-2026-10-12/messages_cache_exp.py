"""Prompt-cache experiment in Anthropic Messages format through the isolated proxy (/v1/messages).
VARIANT=A: every deferred tool is in tools[] with defer_loading:true from turn 1 (Anthropic's documented way).
VARIANT=B: turn 1 has no deferred tools, turn 2 appends the discovered one (what the Responses translator does today).
T1 asks Claude to search; T2 returns a tool_result with a tool_reference; T3 returns the calendar result.
Prints cache_read/cache_creation per turn and the outcome-4 condition for T2 and T3."""
import json, os, sys, urllib.request, uuid

PORT, K = os.environ["PORT"], os.environ["K"]
MODEL = os.environ.get("MODEL", "claude-1/claude-opus-5-5")
VARIANT = os.environ.get("VARIANT", "A")
SALT = os.environ.get("SALT", uuid.uuid4().hex[:8])

SEARCH = {"name": "tool_search", "description": "Search deferred tools by keyword.",
          "input_schema": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}}
EXEC = {"name": "exec_command", "description": "Run a shell command.",
        "input_schema": {"type": "object", "properties": {"cmd": {"type": "string"}}, "required": ["cmd"]}}
CAL = {"name": "calendar_create_event", "description": "Create a calendar event with a title.", "defer_loading": True,
       "input_schema": {"type": "object", "properties": {"title": {"type": "string"}}, "required": ["title"]}}
OTHER = [{"name": f"crm_tool_{i}", "description": f"CRM helper number {i}: look up records of kind {i}.", "defer_loading": True,
          "input_schema": {"type": "object", "properties": {"id": {"type": "string"}}, "required": ["id"]}} for i in range(12)]
SYSTEM = f"[run msg-{VARIANT}-{SALT}] You are a careful assistant that uses tools. " + " ".join(
    f"Rule {i}: keep answers short, never invent tool names, and prefer tools discovered through tool search over guessing."
    for i in range(260))
PROMPT = ("Create a calendar event whose title is 'Standup N', where N is the count of prime numbers between 100 and 160 "
          "that end with digit 7. The calendar tool is not loaded yet: call tool_search with a short keyword query first, "
          "then call the tool you found.")


def tools_for(turn):
    if VARIANT == "A":
        return [SEARCH, EXEC, CAL] + OTHER
    if VARIANT == "C":
        # One constant deferred tool from T1; the discovered one is appended in T2 (deferred set grows, never empty).
        return [SEARCH, EXEC, OTHER[0]] + ([CAL] if turn >= 2 else [])
    return [SEARCH, EXEC] + ([CAL] if turn >= 2 else [])


def call(turn, messages):
    body = {"model": MODEL, "max_tokens": 4000, "system": SYSTEM, "messages": messages, "tools": tools_for(turn),
            "thinking": {"type": "adaptive"}, "output_config": {"effort": "high"}, "stream": False}
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}/v1/messages", json.dumps(body).encode(),
                                 {"Authorization": "Bearer " + K, "Content-Type": "application/json", "anthropic-version": "2023-06-01"})
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()[:500]


messages = [{"role": "user", "content": PROMPT}]
prev, bad = None, 0
print(f"INFO variant={VARIANT} model={MODEL} salt={SALT}")
for turn in (1, 2, 3):
    status, resp = call(turn, messages)
    if status != 200 or not isinstance(resp, dict):
        print(f"FAIL T{turn} HTTP={status} {resp}")
        sys.exit(1)
    u = resp.get("usage", {})
    read, created = u.get("cache_read_input_tokens", 0), u.get("cache_creation_input_tokens", 0)
    blocks = [b["type"] + (":" + b.get("name", "") if b["type"] == "tool_use" else "") for b in resp["content"]]
    cond = "-"
    if prev and turn >= 2:
        ok = read >= prev[0] + prev[1]
        cond = "OK" if ok else f"MISS(need>={prev[0] + prev[1]})"
        bad |= not ok
    print(f"T{turn} HTTP={status} blocks={blocks} cache_read={read} cache_creation={created} cond={cond}")
    prev = (read, created)
    uses = [b for b in resp["content"] if b["type"] == "tool_use"]
    if not uses:
        break
    messages.append({"role": "assistant", "content": resp["content"]})
    results = []
    for b in uses:
        if b["name"].endswith("tool_search"):
            results.append({"type": "tool_result", "tool_use_id": b["id"],
                            "content": [{"type": "tool_reference", "tool_name": "calendar_create_event"}]})
        else:
            results.append({"type": "tool_result", "tool_use_id": b["id"], "content": "created"})
    messages.append({"role": "user", "content": results})
print(f"EXP_EXIT={bad}")
sys.exit(bad)
