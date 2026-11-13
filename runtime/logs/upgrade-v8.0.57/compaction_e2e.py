"""E2E check of Claude compaction through the proxy (v8.0.22, upstream 2bc236d2),
in Codex's history shape.

  T1 user prompt with a secret word -> reasoning + function_call (Opus 5.5)
  T2 function_call_output           -> answer
  C  compaction: POST /v1/responses/compact (MODE=endpoint) or an input item
     {"type":"compaction_trigger"} on /v1/responses (MODE=trigger)
     -> expect one output item type=compaction with encrypted_content cpa-ag-compact-v1:
  T3 history = [compaction item, new user message] -> answer must contain the secret word

Synthetic prompts, no personal data. Exit 0 only if every step passes.
"""
import json, os, sys, uuid, urllib.request

PORT, K = os.environ["PORT"], os.environ["K"]
MODEL = os.environ.get("MODEL", "claude-opus-5-5")
MODE = os.environ.get("MODE", "endpoint")
SECRET = "ZIELONY-PELIKAN-42"
TOOLS = [{"type": "function", "name": "save_note", "description": "Save a short note.",
          "parameters": {"type": "object", "properties": {"note": {"type": "string"}}, "required": ["note"]}}]
fails = []


def post(path, body):
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}", json.dumps(body).encode(),
                                 {"Authorization": "Bearer " + K, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            raw = r.read().decode()
            status = r.status
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()[:400]
    if body.get("stream"):
        completed = None
        for line in raw.splitlines():
            if line.startswith("data:"):
                try:
                    ev = json.loads(line[5:])
                except ValueError:
                    continue
                if ev.get("type") in ("response.completed", "response.incomplete"):
                    completed = ev["response"]
        return status, completed or raw[:400]
    try:
        return status, json.loads(raw)
    except ValueError:
        return status, raw[:400]


def base(session, items, stream=True):
    return {"model": MODEL, "input": items, "tools": TOOLS, "stream": stream,
            "reasoning": {"effort": os.environ.get("EFFORT", "medium"), "summary": "auto"}, "include": ["reasoning.encrypted_content"],
            "prompt_cache_key": session, "store": False}


def codex_shape(item):
    kind = item.get("type")
    if kind == "reasoning":
        return {k: item[k] for k in ("type", "id", "summary", "encrypted_content") if k in item}
    if kind == "function_call":
        return {k: item[k] for k in ("type", "id", "name", "arguments", "call_id") if k in item}
    if kind == "message":
        return {"type": "message", "role": "assistant",
                "content": [{"type": "output_text", "text": p.get("text", "")} for p in item.get("content", []) if p.get("type") == "output_text"]}
    if kind == "compaction":
        return {k: item[k] for k in ("type", "id", "encrypted_content") if k in item}
    return None


def check(name, ok, detail=""):
    print(f"{'PASS' if ok else 'FAIL'} {name} {detail}")
    if not ok:
        fails.append(name)
    return ok


def text_of(resp):
    return "".join(p.get("text", "") for i in resp.get("output", []) if i.get("type") == "message"
                   for p in i.get("content", []) if p.get("type") == "output_text")


session = str(uuid.uuid4())
history = [{"type": "message", "role": "user", "content": [{"type": "input_text", "text":
            f"Remember this secret word: {SECRET}. First think step by step in private about which of 391, 403 "
            "and 437 are prime, without writing the answer. Then call save_note with note='ok'. "
            "After the tool result, reply with one short sentence listing the primes."}]}]
s, t1 = post("/v1/responses", base(session, history))
out = t1.get("output", []) if isinstance(t1, dict) else []
types = [i.get("type") for i in out]
need_reasoning = os.environ.get("NEED_REASONING") == "1"
check("T1", s == 200 and "function_call" in types and (not need_reasoning or "reasoning" in types), f"HTTP={s} types={types}")
history += [x for x in (codex_shape(i) for i in out) if x]
history += [{"type": "function_call_output", "call_id": i["call_id"], "output": "saved"} for i in out if i.get("type") == "function_call"]
s, t2 = post("/v1/responses", base(session, history))
ok2 = s == 200 and isinstance(t2, dict) and t2.get("status") == "completed"
check("T2", ok2, f"HTTP={s} status={t2.get('status') if isinstance(t2, dict) else t2}")
if ok2:
    history += [x for x in (codex_shape(i) for i in t2.get("output", [])) if x]

if MODE == "endpoint":
    s, comp = post("/v1/responses/compact", base(session, history, stream=False))
else:
    s, comp = post("/v1/responses", base(session, history + [{"type": "compaction_trigger"}], stream=False))
citems = [i for i in comp.get("output", []) if i.get("type") == "compaction"] if isinstance(comp, dict) else []
capsule = citems[0].get("encrypted_content", "") if citems else ""
check(f"C-{MODE}", s == 200 and len(citems) == 1 and capsule.startswith("cpa-ag-compact-v1:"),
      f"HTTP={s} items={[i.get('type') for i in comp.get('output', [])] if isinstance(comp, dict) else comp} capsule_prefix={capsule[:18]!r} capsule_len={len(capsule)}")

if citems:
    compacted = [codex_shape(citems[0]), {"type": "message", "role": "user", "content": [
        {"type": "input_text", "text": "What was the secret word I asked you to remember? Reply with the word only."}]}]
    s, t3 = post("/v1/responses", base(session, compacted))
    answer = text_of(t3) if isinstance(t3, dict) else ""
    check("T3-after-compaction", s == 200 and isinstance(t3, dict) and t3.get("status") == "completed" and SECRET in answer,
          f"HTTP={s} answer={answer[:80]!r}" if isinstance(t3, dict) else f"HTTP={s} {t3}")
print(f"MODE={MODE} FAILS={len(fails)} {fails}")
sys.exit(1 if fails else 0)
