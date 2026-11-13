"""Live check: Claude web search in the two layouts from conversation 01a10bae.

A: two parallel web searches before the client tool call.
B: a web search and a client tool call in the same response.
History is replayed in Codex's exact shape (web_search_call = id/status/action
only, items in proxy output order). T2 sends the function_call_output; before the
fix it ended in the local 400 "Claude thinking replay is unavailable".
Synthetic prompts, no personal data. Exit 0 only if every exercised layout passes
and both layouts were exercised.
"""
import json, os, sys, uuid, urllib.request

PORT, K = os.environ["PORT"], os.environ["K"]
MODEL = os.environ.get("MODEL", "claude-opus-5-5")
ATTEMPTS = int(os.environ.get("ATTEMPTS", "4"))
fails, exercised = [], set()

TOOLS = [
    {"type": "web_search"},
    {"type": "function", "name": "save_note", "description": "Save a short note.",
     "parameters": {"type": "object", "properties": {"note": {"type": "string"}}, "required": ["note"]}},
]
PROMPTS = {
    "A": "In your very first step, issue TWO web_search calls in parallel: one for the current stable Go "
         "release and one for the current stable Rust release. After both searches, call save_note once "
         "with both versions. Do not answer before calling save_note.",
    "B": "First think step by step about which search query is best for finding the current Node.js LTS "
         "version and what note to save. Then, in one single response, do both things at the same time: "
         "call save_note with note='start' AND issue one web_search for the current Node.js LTS version. "
         "Emit both tool calls together in the same response, before seeing any result.",
}


def call(session, input_items):
    body = {"model": MODEL, "input": input_items, "tools": TOOLS, "stream": True,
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
                elif event.get("type") == "error":
                    error = event
            return (r.status, completed) if completed else (r.status, error)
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


def layout(types):
    if "function_call" not in types:
        return None
    first_call = types.index("function_call")
    if types[:first_call].count("web_search_call") >= 2:
        return "A"
    if "web_search_call" in types[first_call:]:
        return "B"
    return None


for wanted, prompt in PROMPTS.items():
    for attempt in range(1, ATTEMPTS + 1):
        session = str(uuid.uuid4())
        history = [{"type": "message", "role": "user", "content": [{"type": "input_text", "text": prompt}]}]
        s, t1 = call(session, history)
        out = t1.get("output", []) if isinstance(t1, dict) and "output" in t1 else []
        types = [i.get("type") for i in out]
        got = layout(types)
        searches = [i for i in out if i.get("type") == "web_search_call"]
        results = [len(i.get("results") or []) for i in searches]
        print(f"INFO {wanted} attempt={attempt} T1 HTTP={s} layout={got} types={types} results={results}")
        if got != wanted or "reasoning" not in types:
            continue
        exercised.add(wanted)
        calls = [i for i in out if i.get("type") == "function_call"]
        history += [x for x in (codex_shape(i) for i in out) if x]
        history += [{"type": "function_call_output", "call_id": c["call_id"], "output": "saved"} for c in calls]
        s2, t2 = call(session, history)
        ok = s2 == 200 and isinstance(t2, dict) and t2.get("object") == "response"
        detail = "" if ok else json.dumps(t2)[:300]
        if ok:
            detail = f"status={t2.get('status')} types={[i.get('type') for i in t2.get('output', [])]}"
        print(f"{'PASS' if ok else 'FAIL'} {wanted} T2 continues HTTP={s2} {detail}")
        if not ok:
            fails.append(wanted)
        break

for wanted in PROMPTS:
    if wanted not in exercised:
        print(f"FAIL {wanted} layout not produced by the model in {ATTEMPTS} attempts")
        fails.append(wanted + "-not-exercised")
print(f"EXERCISED={sorted(exercised)} FAILS={len(fails)} {fails}")
sys.exit(1 if fails else 0)
