"""Live check for local state persistence across a graceful restart.

PHASE=before: A) Claude web search turn (T1); B) one turn per shared model with a
long stable prefix. State goes to STATE (json) for PHASE=after.
PHASE=after: A) T2 replays T1 in Codex shape (web_search_call without results);
B) second turn per model with the same prefix. Prints usage for the log gate.
Synthetic prompts only. Exit code 0 only if every request returned 200.
"""
import json, os, sys, uuid, urllib.request

PORT, K, PHASE, STATE = os.environ["PORT"], os.environ["K"], os.environ["PHASE"], os.environ["STATE"]
MODELS = ["gpt-6.1-sol", "claude-opus-5-5"]
PREFIX = "\n".join(
    f"Reference line {i}: the archive lists item {i} with code {i * 7919 % 10007} and colour {['red', 'green', 'blue', 'amber'][i % 4]}."
    for i in range(1, 700))
fails = []


def check(name, ok, detail=""):
    print(f"{'PASS' if ok else 'FAIL'} {name} {detail}", flush=True)
    if not ok:
        fails.append(name)


def call(body, session):
    body = dict(body, stream=True, store=False, prompt_cache_key=session)
    req = urllib.request.Request(
        f"http://127.0.0.1:{PORT}/v1/responses", json.dumps(body).encode(),
        {"Authorization": "Bearer " + K, "Content-Type": "application/json", "Session-Id": session})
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
    if kind == "message":
        parts = [{"type": "output_text", "text": p.get("text", "")} for p in item.get("content", []) if p.get("type") == "output_text"]
        return {"type": "message", "role": "assistant", "content": parts}
    return None


def text_of(resp):
    return "".join(p.get("text", "") for i in resp.get("output", []) if i.get("type") == "message"
                   for p in i.get("content", []) if p.get("type") == "output_text")


def usage_line(name, resp):
    usage = resp.get("usage", {}) if isinstance(resp, dict) else {}
    cached = (usage.get("input_tokens_details") or {}).get("cached_tokens", 0)
    print(f"USAGE {name} input={usage.get('input_tokens')} cached={cached}", flush=True)
    return cached


def b_turn(model, session, turns):
    body = {"model": model, "instructions": PREFIX, "input": turns,
            "reasoning": {"effort": "low"}}
    return call(body, session)


user = lambda t: {"type": "message", "role": "user", "content": [{"type": "input_text", "text": t}]}

if PHASE == "before":
    state = {"a_session": str(uuid.uuid4()), "b": {}}
    first = user("Use web_search exactly once to find the current stable Go release version. "
                 "Then answer with the version only.")
    s, t1 = call({"model": "claude-opus-5-5", "input": [first], "tools": [{"type": "web_search"}],
                  "reasoning": {"effort": "low"}}, state["a_session"])
    out = t1.get("output", []) if isinstance(t1, dict) else []
    searches = [i for i in out if i.get("type") == "web_search_call"]
    check("A T1", s == 200 and bool(searches), f"HTTP={s} searches={len(searches)}")
    state["a_history"] = [first] + [x for x in (codex_shape(i) for i in out) if x]
    for model in MODELS:
        session = str(uuid.uuid4())
        turns = [user("Which colour is listed on reference line 12? Answer with one word.")]
        s, resp = b_turn(model, session, turns)
        check(f"B T1 {model}", s == 200 and isinstance(resp, dict), f"HTTP={s} text={text_of(resp)[:40] if isinstance(resp, dict) else resp}")
        if isinstance(resp, dict):
            usage_line(f"before {model}", resp)
            turns = turns + [x for x in (codex_shape(i) for i in resp.get("output", [])) if x]
        state["b"][model] = {"session": session, "turns": turns}
        print(f"SESSION {model} {session}", flush=True)
    print(f"SESSION websearch {state['a_session']}", flush=True)
    json.dump(state, open(STATE, "w"))
else:
    state = json.load(open(STATE))
    history = state["a_history"] + [user("How many results did your earlier web search return? "
                                         "Do not search again. Answer with the number only.")]
    s, t2 = call({"model": "claude-opus-5-5", "input": history, "tools": [{"type": "web_search"}],
                  "reasoning": {"effort": "low"}}, state["a_session"])
    new_searches = [i for i in (t2.get("output", []) if isinstance(t2, dict) else []) if i.get("type") == "web_search_call"]
    check("A T2", s == 200, f"HTTP={s} text={text_of(t2)[:60] if isinstance(t2, dict) else t2} new_searches={len(new_searches)}")
    for model in MODELS:
        entry = state["b"][model]
        turns = entry["turns"] + [user("And which colour is listed on reference line 13? One word.")]
        s, resp = b_turn(model, entry["session"], turns)
        check(f"B T2 {model}", s == 200 and isinstance(resp, dict), f"HTTP={s}")
        if isinstance(resp, dict):
            cached = usage_line(f"after {model}", resp)
            check(f"B cached>0 {model}", cached > 0, f"cached={cached}")

print("FAILS=" + ",".join(fails))
sys.exit(1 if fails else 0)
