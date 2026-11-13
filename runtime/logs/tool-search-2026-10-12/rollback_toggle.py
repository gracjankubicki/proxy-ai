"""Rollback check: a chat started with upstream.claude.tool-search on keeps going after the switch is
turned off (hot reload of the isolated config). T1 search, T2 tool call with the switch on; then the switch
goes off and T3 (tool output) and T4 (new user prompt) carry tool_search history. Prints what happened.
Env: CONFIG (isolated config path), plus the toolsearch_e2e.py variables."""
import json, os, re, sys, time, uuid

path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "toolsearch_e2e.py")
ns = {"__name__": "e2e_rollback"}
exec(open(path).read().split("\nfor attempt in range(1, ATTEMPTS + 1):")[0], ns)
CONFIG = os.environ["CONFIG"]


def set_switch(on):
    text = open(CONFIG).read()
    new = re.sub(r"tool-search: (true|false)", f"tool-search: {'true' if on else 'false'}", text)
    with open(CONFIG, "w") as f:
        f.write(new)
    time.sleep(6)  # config watcher debounce


session = str(uuid.uuid4())
ns["INSTRUCTIONS"] = f"[run rb-{session[:8]}] " + ns["INSTRUCTIONS"].split("] ", 1)[-1]
model = ns["MODEL"]
history = [{"type": "message", "role": "user", "content": [{"type": "input_text", "text": ns["PROMPT"]}]}]
rc = 0
set_switch(True)
print(f"INFO rollback model={model} stream={ns['STREAM']} session={session}")
for turn in range(1, 6):
    if turn == 3:
        set_switch(False)
        print("INFO switch tool-search=false (hot reload)")
    s, resp = ns["call"](model, session, history)
    if not ns["ok"](s, resp):
        print(f"RESULT T{turn} HTTP={s} body={json.dumps(resp)[:500]}")
        rc = 1
        break
    out = resp.get("output", [])
    print(f"RESULT T{turn} HTTP={s} types={[i.get('type') for i in out]} "
          f"calls={[(i.get('namespace', '') + i.get('name', '')) for i in out if i.get('type') == 'function_call']} {ns['usage'](resp)}")
    history += [x for x in (ns["codex_shape"](i) for i in out) if x]
    progressed = False
    for item in out:
        if item.get("type") == "tool_search_call":
            history.append(ns["search_output"](item, False)); progressed = True
        elif item.get("type") == "function_call":
            history.append({"type": "function_call_output", "call_id": item["call_id"], "output": "created"}); progressed = True
    if not progressed:
        if turn >= 4:
            break
        history.append({"type": "message", "role": "user", "content": [{"type": "input_text", "text": ns["PROMPT2"]}]})
set_switch(True)
print(f"ROLLBACK_EXIT={rc}")
sys.exit(rc)
