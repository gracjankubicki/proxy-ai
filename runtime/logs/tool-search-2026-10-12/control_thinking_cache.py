"""Control for the prompt-cache measurement: same instructions, thinking prompt and account,
but the calendar tool is an ordinary loaded function (no tool_search, no defer_loading).
If turn 2 still misses the instructions prefix here, the drop is not caused by tool_search."""
import json, os, sys, uuid

# Reuse helpers from the E2E script without running its attempts loop.
path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "toolsearch_e2e.py")
src = open(path).read().split("\nfor attempt in range(1, ATTEMPTS + 1):")[0]
ns = {"__name__": "e2e_control"}
exec(src, ns)

cal = {k: v for k, v in ns["CAL"].items() if k != "defer_loading"}
ns["TOOLS"][:] = [ns["TOOLS"][1], cal]
prompt = ("Create a calendar event titled Standup. Before acting, work out privately how many prime numbers lie "
          "between 100 and 160 and how many of them end with digit 7; do not show the work. Then call calendar_create_event.")
session = str(uuid.uuid4())
salt = os.environ.get("SALT", "ctl")
ns["INSTRUCTIONS"] = f"[run {salt}-{session[:8]}] " + ns["INSTRUCTIONS"].split("] ", 1)[-1]
history = [{"type": "message", "role": "user", "content": [{"type": "input_text", "text": prompt}]}]
model = ns["MODEL"]
print(f"INFO control model={model} stream={ns['STREAM']} session={session}")
for turn in (1, 2):
    s, resp = ns["call"](model, session, history)
    if not ns["ok"](s, resp):
        print(f"FAIL T{turn} HTTP={s} {json.dumps(resp)[:300]}")
        sys.exit(1)
    out = resp.get("output", [])
    print(f"PASS T{turn} types={[i.get('type') for i in out]} {ns['usage'](resp)}")
    history += [x for x in (ns["codex_shape"](i) for i in out) if x]
    calls = [i for i in out if i.get("type") == "function_call"]
    if turn == 1 and not calls:
        print("FAIL control: no function_call in T1")
        sys.exit(2)
    for c in calls:
        history.append({"type": "function_call_output", "call_id": c["call_id"], "output": "created"})
sys.exit(0)
