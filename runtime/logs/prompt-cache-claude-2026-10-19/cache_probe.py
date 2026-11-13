"""Prompt cache probe for Claude through /v1/responses, history resent in Codex's exact shape.

One conversation of 5 requests: T1 search + tool call, T2 tool result, T3..T5 new user turns.
Long run-unique instructions (nonce first) so the prefix is cacheable and no earlier run can
pre-warm it. Prints input / cached tokens per request. Synthetic prompt, no personal data.
"""
import json, os, sys, uuid, urllib.request

PORT, K = os.environ["PORT"], os.environ["K"]
MODEL = os.environ.get("MODEL", "claude-opus-5-5")
LABEL = os.environ.get("LABEL", "run")
SESSION = str(uuid.uuid4())
NONCE = uuid.uuid4().hex
PARA = ("You are a careful research assistant working inside a coding agent. Prefer primary sources, "
        "quote version numbers exactly, keep notes short, and never invent facts you did not read. ")
INSTRUCTIONS = f"Session marker {NONCE}.\n" + "\n".join(f"Rule {i}: {PARA}" for i in range(220))
TOOLS = [
    {"type": "web_search"},
    {"type": "function", "name": "save_note", "description": "Save a short note.",
     "parameters": {"type": "object", "properties": {"note": {"type": "string"}}, "required": ["note"]}},
]


def call(items):
    body = {"model": MODEL, "instructions": INSTRUCTIONS, "input": items, "tools": TOOLS, "stream": True,
            "reasoning": {"effort": "medium", "summary": "auto"}, "include": ["reasoning.encrypted_content"],
            "prompt_cache_key": SESSION, "store": False}
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}/v1/responses", json.dumps(body).encode(),
                                 {"Authorization": "Bearer " + K, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            completed = None
            for line in r.read().decode().splitlines():
                if line.startswith("data:"):
                    try:
                        event = json.loads(line[5:])
                    except ValueError:
                        continue
                    if event.get("type") == "response.completed":
                        completed = event["response"]
            return r.status, completed
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()[:300]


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


def user(text):
    return {"type": "message", "role": "user", "content": [{"type": "input_text", "text": text}]}


history = [user("Think briefly, then use web_search once to find the current stable Go release version, "
                "then call save_note with that version. Do not answer before calling save_note.")]
rows, fails = [], []
follow_ups = ["Which source did you use? One sentence.",
              "Name one change in that release. One sentence.",
              "Repeat the version number only."]
for step in range(5):
    status, resp = call(history)
    if status != 200 or not isinstance(resp, dict):
        print(f"FAIL T{step + 1} HTTP={status} {resp}"); fails.append(step + 1); break
    usage = resp.get("usage") or {}
    inp = usage.get("input_tokens", 0)
    cached = (usage.get("input_tokens_details") or {}).get("cached_tokens", 0)
    out = resp.get("output", [])
    types = [o.get("type") for o in out]
    rows.append((step + 1, inp, cached, types))
    print(f"T{step + 1} input={inp} cached={cached} ratio={cached / inp if inp else 0:.2f} types={types}")
    history += [s for s in (codex_shape(o) for o in out) if s]
    calls = [o for o in out if o.get("type") == "function_call"]
    if calls:
        history += [{"type": "function_call_output", "call_id": c["call_id"], "output": "saved"} for c in calls]
    else:
        if not follow_ups:
            break
        history.append(user(follow_ups.pop(0)))
total_in = sum(r[1] for r in rows[1:])
total_cached = sum(r[2] for r in rows[1:])
print(f"SUMMARY label={LABEL} requests={len(rows)} after_first_input={total_in} after_first_cached={total_cached} "
      f"after_first_ratio={total_cached / total_in if total_in else 0:.3f}")
print(f"FAILS={len(fails)} {fails}")
sys.exit(1 if fails else 0)
