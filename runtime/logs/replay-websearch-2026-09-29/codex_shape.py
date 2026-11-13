"""Live check: Claude web search + tool call, history replayed in Codex's exact shape.

Codex keeps web_search_call as id/status/action only and output_text without
annotations. T2 continues the tool loop (was 400 before the fix); T3 is a new user
turn asking how many results the earlier search returned (was "empty" before).
Exit code 0 only if every check passes. Synthetic prompt, no personal data.
"""
import json, os, sys, uuid, urllib.request

PORT, K = os.environ["PORT"], os.environ["K"]
MODEL = os.environ.get("MODEL", "claude-opus-5-5")
SESSION = str(uuid.uuid4())
fails = []

TOOLS = [
    {"type": "web_search"},
    {"type": "function", "name": "save_note", "description": "Save a short note.",
     "parameters": {"type": "object", "properties": {"note": {"type": "string"}}, "required": ["note"]}},
]


def check(name, ok, detail=""):
    print(f"{'PASS' if ok else 'FAIL'} {name} {detail}")
    if not ok:
        fails.append(name)


def call(input_items):
    body = {"model": MODEL, "input": input_items, "tools": TOOLS, "stream": True,
            "reasoning": {"effort": "high", "summary": "auto"}, "include": ["reasoning.encrypted_content"],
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


history = [{"type": "message", "role": "user", "content": [{"type": "input_text", "text":
           "Think step by step about which query to use first. Then use web_search once to find the "
           "current stable Go release version, then call save_note with that version. Do not answer "
           "before calling save_note."}]}]
for attempt in range(3):
    s, t1 = call(history)
    out = t1.get("output", []) if isinstance(t1, dict) else []
    types = [i.get("type") for i in out]
    if "reasoning" in types:
        break
    SESSION = str(uuid.uuid4())
searches = [i for i in out if i.get("type") == "web_search_call"]
calls = [i for i in out if i.get("type") == "function_call"]
check("T1", s == 200 and searches and calls, f"HTTP={s} types={types} attempts={attempt + 1}")
print(f"INFO signed thinking in tool loop exercised={'reasoning' in types}")
check("T1 results present in proxy output", bool(searches) and len(searches[0].get("results") or []) > 0,
      f"results={len(searches[0].get('results') or []) if searches else 0}")
if fails:
    print(f"FAILS={len(fails)} {fails}")
    sys.exit(1)

history += [x for x in (codex_shape(i) for i in out) if x]
history.append({"type": "function_call_output", "call_id": calls[0]["call_id"], "output": "saved"})
check("T2 history has no results", all("results" not in i for i in history if i.get("type") == "web_search_call"))
s, t2 = call(history)
out2 = t2.get("output", []) if isinstance(t2, dict) else []
check("T2 tool loop continues", s == 200, f"HTTP={s} {'' if s == 200 else t2}")

history += [x for x in (codex_shape(i) for i in out2) if x]
history.append({"type": "message", "role": "user", "content": [{"type": "input_text", "text":
               "Without searching again: did your earlier web search return results? Reply exactly "
               "RESULTS=<number of results you can see from that search>."}]})
s, t3 = call(history)
text = " ".join(p.get("text", "") for i in (t3.get("output", []) if isinstance(t3, dict) else [])
                if i.get("type") == "message" for p in i.get("content", []))
count = None
if "RESULTS=" in text:
    digits = "".join(ch for ch in text.split("RESULTS=", 1)[1][:4] if ch.isdigit())
    count = int(digits) if digits else None
check("T3 new user turn", s == 200, f"HTTP={s}")
check("T3 Claude still sees search results", bool(count), f"answer={text.strip()[:120]!r}")

# Scenario B: search that ends in a plain cited answer (no client tool), new session.
SESSION = str(uuid.uuid4())
hist_b = [{"type": "message", "role": "user", "content": [{"type": "input_text", "text":
          "Use web_search once to find the latest stable Python release and answer in one sentence with a citation."}]}]
s, b1 = call(hist_b)
out_b = b1.get("output", []) if isinstance(b1, dict) else []
check("B1 search answer", s == 200 and any(i.get("type") == "web_search_call" for i in out_b), f"HTTP={s} types={[i.get('type') for i in out_b]}")
hist_b += [x for x in (codex_shape(i) for i in out_b) if x]
hist_b.append({"type": "message", "role": "user", "content": [{"type": "input_text", "text":
              "Without searching again: reply exactly RESULTS=<number of results you can see from your earlier search>."}]})
s, b2 = call(hist_b)
text_b = " ".join(p.get("text", "") for i in (b2.get("output", []) if isinstance(b2, dict) else [])
                  if i.get("type") == "message" for p in i.get("content", []))
digits = "".join(ch for ch in text_b.split("RESULTS=", 1)[1][:4] if ch.isdigit()) if "RESULTS=" in text_b else ""
check("B2 Claude still sees search results", s == 200 and digits not in ("", "0"), f"HTTP={s} answer={text_b.strip()[:120]!r}")
print(f"FAILS={len(fails)} {fails}")
sys.exit(1 if fails else 0)
