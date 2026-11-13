"""Live check: config.yaml hot reload while a Claude turn is still streaming.
T1 (stream, effort high) must think and call a function; RELOAD_AFTER seconds after T1 starts the script
appends a comment line to the isolated config (hot reload -> MethodPluginReconfigure with unchanged plugin
settings). T2 replays T1's reasoning + function_call + output and must succeed (no replay unavailable).
Env: PORT, K, CONFIG, MODEL, RELOAD_AFTER, ATTEMPTS. Exit 0 = T2 OK after a confirmed mid-turn reload."""
import json, os, sys, threading, time, urllib.request, uuid

PORT, K, CONFIG = os.environ["PORT"], os.environ["K"], os.environ["CONFIG"]
MODEL = os.environ.get("MODEL", "claude-1/claude-opus-5-5")
RELOAD_AFTER = float(os.environ.get("RELOAD_AFTER", "2"))
ATTEMPTS = int(os.environ.get("ATTEMPTS", "3"))
TOOLS = [{"type": "function", "name": "record_answer", "description": "Record the final numeric answer.", "strict": False,
          "parameters": {"type": "object", "properties": {"value": {"type": "integer"}}, "required": ["value"]}}]
PROMPT = ("Count the prime numbers between 1000 and 1100, then multiply that count by the number of them ending in 9. "
          "Work it out carefully, then call record_answer with the result.")


def call(session, items, stream, out):
    body = {"model": MODEL, "instructions": "You are careful. Always use the tool to record answers.", "input": items,
            "tools": TOOLS, "stream": stream, "reasoning": {"effort": "high", "summary": "auto"},
            "include": ["reasoning.encrypted_content"], "prompt_cache_key": session, "store": False}
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}/v1/responses", json.dumps(body).encode(),
                                 {"Authorization": "Bearer " + K, "Content-Type": "application/json", "session_id": session})
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            raw = r.read().decode()
            resp = None
            if stream:
                for line in raw.splitlines():
                    if line.startswith("data:") and '"response.completed"' in line:
                        resp = json.loads(line[5:])["response"]
            else:
                resp = json.loads(raw)
            out.update(status=r.status, resp=resp, seconds=time.time() - t0)
    except urllib.error.HTTPError as e:
        out.update(status=e.code, resp=e.read().decode()[:300], seconds=time.time() - t0)


def reload_config():
    with open(CONFIG, "a") as f:
        f.write(f"# reload-midturn {uuid.uuid4().hex[:8]}\n")


for attempt in range(1, ATTEMPTS + 1):
    session = str(uuid.uuid4())
    history = [{"type": "message", "role": "user", "content": [{"type": "input_text", "text": PROMPT}]}]
    t1 = {}
    worker = threading.Thread(target=call, args=(session, history, True, t1))
    started = time.time()
    worker.start()
    time.sleep(RELOAD_AFTER)
    reload_at = time.time() - started
    reload_config()
    worker.join()
    resp = t1.get("resp")
    if t1.get("status") != 200 or not isinstance(resp, dict):
        print(f"FAIL T1 attempt={attempt} HTTP={t1.get('status')} {str(resp)[:200]}")
        sys.exit(1)
    out = resp.get("output", [])
    types = [i.get("type") for i in out]
    midturn = reload_at < t1["seconds"]
    print(f"INFO attempt={attempt} T1 types={types} t1_seconds={t1['seconds']:.1f} reload_at={reload_at:.1f} midturn={midturn}")
    if "reasoning" not in types or "function_call" not in types or not midturn:
        print("INFO T1 not usable (needs reasoning + function_call and reload before T1 ended), retrying")
        continue
    for item in out:
        if item["type"] == "reasoning":
            history.append({k: item[k] for k in ("type", "id", "summary", "encrypted_content") if k in item})
        elif item["type"] == "function_call":
            history.append({k: item[k] for k in ("type", "id", "name", "arguments", "call_id") if k in item})
            history.append({"type": "function_call_output", "call_id": item["call_id"], "output": "recorded"})
    time.sleep(3)
    t2 = {}
    call(session, history, False, t2)
    ok = t2.get("status") == 200 and isinstance(t2.get("resp"), dict)
    print(f"RESULT T2 HTTP={t2.get('status')} {'OK' if ok else str(t2.get('resp'))[:200]}")
    print(f"RELOAD_MIDTURN_EXIT={0 if ok else 1}")
    sys.exit(0 if ok else 1)
print("FAIL no usable mid-turn attempt")
print("RELOAD_MIDTURN_EXIT=2")
sys.exit(2)
