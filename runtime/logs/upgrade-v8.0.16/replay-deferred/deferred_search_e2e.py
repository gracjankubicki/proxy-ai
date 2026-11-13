"""End-to-end check through /v1/responses in Codex's exact history shape:
Claude issues web_search together with a client tool call (layout B), so the
API defers the search and returns its result at the start of the next response.

  T1 user prompt                       -> reasoning, function_call, web_search_call (no results)
  T2 function_call_output              -> worked before the fix too
  T3 continuation after T2             -> before the fix: local 400 "Claude thinking replay is unavailable"
  T4 new user message                  -> before the fix: Anthropic 400 "...without a corresponding web_search_tool_result"

Synthetic prompts, no personal data. Exit 0 only if layout B was exercised and
every later turn returned a completed response.
"""
import json, os, sys, uuid, urllib.request

PORT, K = os.environ["PORT"], os.environ["K"]
MODEL = os.environ.get("MODEL", "claude-opus-5-5")
ATTEMPTS = int(os.environ.get("ATTEMPTS", "5"))
TOOLS = [
    {"type": "web_search"},
    {"type": "function", "name": "save_note", "description": "Save a short note.",
     "parameters": {"type": "object", "properties": {"note": {"type": "string"}}, "required": ["note"]}},
]
PROMPT = ("First think step by step about which search query is best for finding the current Node.js LTS "
          "version and what note to save. Then, in one single response, do both things at the same time: "
          "call save_note with note='start' AND issue one web_search for the current Node.js LTS version. "
          "Emit both tool calls together in the same response, before seeing any result. After the search "
          "result arrives, call save_note again with the version you found.")


def call(session, items):
    body = {"model": MODEL, "input": items, "tools": TOOLS, "stream": True,
            "reasoning": {"effort": "high", "summary": "auto"}, "include": ["reasoning.encrypted_content"],
            "prompt_cache_key": session, "store": False}
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}/v1/responses", json.dumps(body).encode(),
                                 {"Authorization": "Bearer " + K, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            completed, error = None, None
            for line in r.read().decode().splitlines():
                if not line.startswith("data:"):
                    continue
                try:
                    event = json.loads(line[5:])
                except ValueError:
                    continue
                if event.get("type") in ("response.completed", "response.incomplete"):
                    completed = event["response"]
                elif event.get("type") in ("error", "response.failed"):
                    error = event
            return (r.status, completed) if completed else (r.status, error)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()[:400]


def codex_shape(item):
    kind = item.get("type")
    if kind == "web_search_call":
        return {k: item[k] for k in ("type", "id", "status", "action") if k in item}
    if kind == "reasoning":
        return {k: item[k] for k in ("type", "id", "summary", "content", "encrypted_content") if k in item}
    if kind == "function_call":
        return {k: item[k] for k in ("type", "id", "name", "arguments", "call_id") if k in item}
    if kind == "message":
        parts = [{"type": "output_text", "text": p.get("text", "")} for p in item.get("content", []) if p.get("type") == "output_text"]
        return {"type": "message", "role": "assistant", "content": parts}
    return None


def advance(history, out):
    history += [x for x in (codex_shape(i) for i in out) if x]
    calls = [i for i in out if i.get("type") == "function_call"]
    history += [{"type": "function_call_output", "call_id": c["call_id"], "output": "saved"} for c in calls]
    return bool(calls)


def ok(status, resp):
    return status == 200 and isinstance(resp, dict) and resp.get("object") == "response" and resp.get("status") == "completed"


for attempt in range(1, ATTEMPTS + 1):
    session = str(uuid.uuid4())
    history = [{"type": "message", "role": "user", "content": [{"type": "input_text", "text": PROMPT}]}]
    s, t1 = call(session, history)
    out = t1.get("output", []) if isinstance(t1, dict) and "output" in t1 else []
    types = [i.get("type") for i in out]
    deferred = "function_call" in types and "web_search_call" in types[types.index("function_call"):]
    print(f"INFO attempt={attempt} T1 HTTP={s} types={types}")
    if not (deferred and "reasoning" in types):
        continue
    advance(history, out)
    turn, fails = 2, []
    while turn <= 4:
        s, resp = call(session, history)
        good = ok(s, resp)
        rtypes = [i.get("type") for i in resp.get("output", [])] if good else []
        detail = f"status={resp.get('status')} types={rtypes}" if good else json.dumps(resp)[:400]
        print(f"{'PASS' if good else 'FAIL'} T{turn} HTTP={s} {detail}")
        if not good:
            fails.append(f"T{turn}")
            break
        if not advance(history, resp.get("output", [])):
            history.append({"type": "message", "role": "user", "content": [{"type": "input_text", "text": "Thanks. Reply with one word: done."}]})
        turn += 1
    print(f"EXERCISED=1 FAILS={len(fails)} {fails}")
    sys.exit(1 if fails else 0)
print(f"FAIL layout B not produced in {ATTEMPTS} attempts")
sys.exit(2)
