"""Live probe: Codex-shaped tool loop with Claude reasoning, no web search.
Turn 1 asks the model to call a tool; turn 2 sends the full output back
(reasoning items with encrypted_content, function_call, function_call_output).
Runs one tool with parameters and one without. Exit 0 only if every turn 2 is 200/completed."""
import json, os, sys, urllib.request

PORT, K = os.environ["PORT"], os.environ["K"]
MODEL = os.environ.get("MODEL", "claude-opus-5-5")
fails = []


def call(items, tools):
    body = {"model": MODEL, "input": items, "tools": tools, "stream": False,
            "reasoning": {"effort": "high", "summary": "auto"}, "store": False,
            "include": ["reasoning.encrypted_content"]}
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}/v1/responses", json.dumps(body).encode(),
                                 {"Authorization": "Bearer " + K, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()[:400]


CASES = {
    "with-params": ([{"type": "function", "name": "get_weather", "description": "Weather for a city.",
                      "parameters": {"type": "object", "properties": {"city": {"type": "string"}}, "required": ["city"]}}],
                    "First reason carefully about which of Warsaw, Krakow or Gdansk is most likely to be warmest in October and why, "
                    "then call get_weather for that city. Do not answer before calling it."),
    "no-params": ([{"type": "function", "name": "get_status", "description": "Current system status.",
                    "parameters": {"type": "object", "properties": {}}}],
                  "First reason carefully whether checking system status could be risky, then call get_status. "
                  "Do not answer before calling it."),
}
for name, (tools, prompt) in CASES.items():
    items = [{"type": "message", "role": "user", "content": [{"type": "input_text", "text": prompt}]}]
    s1, r1 = call(items, tools)
    if s1 != 200:
        print(f"FAIL {name} turn1 HTTP={s1} {r1}"); fails.append(name); continue
    out = r1.get("output", [])
    kinds = [o.get("type") for o in out]
    calls = [o for o in out if o.get("type") == "function_call"]
    has_sig = any(o.get("type") == "reasoning" and o.get("encrypted_content") for o in out)
    print(f"INFO {name} turn1 output={kinds} reasoning_encrypted={has_sig}")
    if not calls:
        print(f"SKIP {name} no function_call in turn1"); continue
    items += out + [{"type": "function_call_output", "call_id": c["call_id"], "output": "ok: sunny, 18C" if name == "with-params" else "ok: all systems normal"} for c in calls]
    s2, r2 = call(items, tools)
    st = r2.get("status") if isinstance(r2, dict) else r2
    ok = s2 == 200 and st == "completed"
    print(f"{'PASS' if ok else 'FAIL'} {name} turn2 HTTP={s2} status={str(st)[:300]}")
    if not ok:
        fails.append(name)
print(f"FAILS={len(fails)} {fails}")
sys.exit(1 if fails else 0)
