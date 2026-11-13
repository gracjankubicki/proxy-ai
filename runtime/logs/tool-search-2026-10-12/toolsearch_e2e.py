"""End-to-end Codex tool_search through /v1/responses on a Claude route.

History is kept in Codex's shape (reasoning with encrypted_content, tool_search_call,
tool_search_output, function_call with name/namespace). The script plays the client:
it runs the search locally and returns the matching deferred definitions.

  T1 user prompt                         -> tool_search_call (client)
  T2 tool_search_output (calendar tool)  -> function_call to the discovered tool
  T3 function_call_output                -> completed message
  T4 new user message                    -> function_call to the same tool, no new search

EMPTY=1 instead answers the first search with no tools and expects the model to carry on
without an error. MODEL2 switches to another route (e.g. the other account) from T3 on.
Exit 0 only if every expected step happened and no turn failed. Synthetic data only.
"""
import json, os, sys, uuid, urllib.request

PORT, K = os.environ["PORT"], os.environ["K"]
MODEL = os.environ.get("MODEL", "claude-opus-5-5")
MODEL2 = os.environ.get("MODEL2", "") or MODEL
STREAM = os.environ.get("STREAM", "1") == "1"
EFFORT = os.environ.get("EFFORT", "high")
EMPTY = os.environ.get("EMPTY", "0") == "1"
ATTEMPTS = int(os.environ.get("ATTEMPTS", "3"))
DELAY = float(os.environ.get("DELAY", "0"))
# A per-run salt keeps the prompt prefix unique, so cache reads can only come from this run.
SALT = os.environ.get("SALT", "")

NS = "mcp__codex_apps__"
CAL = {"type": "function", "name": "calendar_create_event", "description": "Create a calendar event with a title.",
       "strict": False, "defer_loading": True,
       "parameters": {"type": "object", "properties": {"title": {"type": "string"}}, "required": ["title"]}}
OTHER = [
    {"type": "function", "name": f"crm_tool_{i}", "description": f"CRM helper number {i}: look up records of kind {i}.",
     "strict": False, "defer_loading": True,
     "parameters": {"type": "object", "properties": {"id": {"type": "string"}, "note": {"type": "string"}}, "required": ["id"]}}
    for i in range(12)
]
DEFERRED_NS = {"type": "namespace", "name": NS, "description": "Apps.", "tools": [CAL] + OTHER}
TOOLS = [
    {"type": "tool_search", "execution": "client", "description": "Search deferred tools by keyword.",
     "parameters": {"type": "object", "properties": {"query": {"type": "string"}, "limit": {"type": "number"}}, "required": ["query"]}},
    {"type": "function", "name": "exec_command", "description": "Run a shell command.", "strict": False,
     "parameters": {"type": "object", "properties": {"cmd": {"type": "string"}}, "required": ["cmd"]}},
    DEFERRED_NS,
]
# Long, stable instructions keep the prompt prefix above Anthropic's cache minimum.
INSTRUCTIONS = (f"[run {SALT}] " if SALT else "") + "You are a careful assistant that uses tools. " + " ".join(
    f"Rule {i}: keep answers short, never invent tool names, and prefer tools discovered through tool search over guessing."
    for i in range(260))
# The small puzzle makes adaptive thinking actually produce a reasoning block (needed for replay checks).
PROMPT = ("Create a calendar event titled Standup. Before acting, work out privately how many prime numbers lie "
          "between 100 and 160 and how many of them end with digit 7; do not show the work. "
          "The calendar tool is not loaded yet: use the tool search with a short keyword query, then call the tool you found.")
# PROMPT_VARIANT=title: same reasoning load, phrased as part of the task. Opus 5 refuses the variant above
# with stop_reason=refusal, category reasoning_extraction ("do not show the work").
if os.environ.get("PROMPT_VARIANT") == "title":
    PROMPT = ("Create a calendar event whose title is 'Standup N', where N is the count of prime numbers between "
              "100 and 160 that end with digit 7. The calendar tool is not loaded yet: use the tool search with a "
              "short keyword query, then call the tool you found.")
# PROMPT_VARIANT=parallel: scenario (c), several tool calls in one assistant response after the search.
PARALLEL = os.environ.get("PROMPT_VARIANT") == "parallel"
if PARALLEL:
    PROMPT = ("Create two calendar events titled 'Standup N' and 'Retro M', where N is the count of prime numbers "
              "between 100 and 160 that end with digit 7 and M is the count of those ending with digit 3. The calendar "
              "tool is not loaded yet: use the tool search with a short keyword query, then create both events with "
              "two calls of the tool you found in the same response.")
PROMPT2 = "Now create another calendar event titled Retro using the same calendar tool you already found."


def call(model, session, items):
    body = {"model": model, "instructions": INSTRUCTIONS, "input": items, "tools": TOOLS, "stream": STREAM,
            "reasoning": {"effort": EFFORT, "summary": "auto"}, "include": ["reasoning.encrypted_content"],
            "prompt_cache_key": session, "store": False, "parallel_tool_calls": True}
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}/v1/responses", json.dumps(body).encode(),
                                 {"Authorization": "Bearer " + K, "Content-Type": "application/json", "session_id": session})
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            raw = r.read().decode()
            if not STREAM:
                return r.status, json.loads(raw)
            completed, error = None, None
            for line in raw.splitlines():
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
    if kind == "reasoning":
        return {k: item[k] for k in ("type", "id", "summary", "content", "encrypted_content") if k in item}
    if kind == "function_call":
        return {k: item[k] for k in ("type", "id", "name", "namespace", "arguments", "call_id") if k in item}
    if kind == "tool_search_call":
        return {k: item[k] for k in ("type", "id", "call_id", "status", "execution", "arguments") if k in item}
    if kind == "message":
        parts = [{"type": "output_text", "text": p.get("text", "")} for p in item.get("content", []) if p.get("type") == "output_text"]
        return {"type": "message", "role": "assistant", "content": parts}
    return None


def ok(status, resp):
    return status == 200 and isinstance(resp, dict) and resp.get("object") == "response" and resp.get("status") == "completed"


def usage(resp):
    u = resp.get("usage") or {}
    return f"in={u.get('input_tokens')} cached={(u.get('input_tokens_details') or {}).get('cached_tokens')}"


def is_cal(item):
    return item.get("type") == "function_call" and "calendar_create_event" in (item.get("namespace", "") + item.get("name", ""))


def search_output(call_item, empty):
    tools = [] if empty else [{"type": "namespace", "name": NS, "description": "Apps.", "tools": [CAL]}]
    return {"type": "tool_search_output", "call_id": call_item["call_id"], "status": "completed", "execution": "client", "tools": tools}


def run(attempt):
    global INSTRUCTIONS
    session = str(uuid.uuid4())
    if SALT:
        INSTRUCTIONS = f"[run {SALT}-{attempt}-{session[:8]}] " + INSTRUCTIONS.split("] ", 1)[-1]
    print(f"INFO attempt={attempt} model={MODEL} model2={MODEL2} stream={STREAM} empty={EMPTY} session={session}")
    history = [{"type": "message", "role": "user", "content": [{"type": "input_text", "text": PROMPT}]}]
    steps, fails, searches = [], [], 0
    model = MODEL
    for turn in range(1, 7):
        if turn >= 3:
            model = MODEL2
        if turn > 1 and DELAY:
            import time
            time.sleep(DELAY)
        s, resp = call(model, session, history)
        if not ok(s, resp):
            fails.append(f"T{turn}")
            print(f"FAIL T{turn} model={model} HTTP={s} {json.dumps(resp)[:400]}")
            return steps, fails, searches
        out = resp.get("output", [])
        types = [i.get("type") for i in out]
        print(f"PASS T{turn} model={model} HTTP={s} types={types} {usage(resp)}")
        history += [x for x in (codex_shape(i) for i in out) if x]
        progressed = False
        if sum(1 for i in out if i.get("type") == "function_call") >= 2:
            steps.append("multi")
        for item in out:
            if item.get("type") == "tool_search_call":
                searches += 1
                if item.get("execution") != "client" or not item.get("call_id"):
                    fails.append(f"T{turn}-bad-search-item")
                steps.append("search")
                history.append(search_output(item, EMPTY and searches == 1))
                progressed = True
            elif item.get("type") == "function_call":
                steps.append("cal" if is_cal(item) else "call:" + item.get("name", ""))
                history.append({"type": "function_call_output", "call_id": item["call_id"], "output": "created"})
                progressed = True
        if "reasoning" in types:
            steps.append("reasoning")
        if not progressed:
            if "second-prompt" in steps:
                break
            steps.append("second-prompt")
            history.append({"type": "message", "role": "user", "content": [{"type": "input_text", "text": PROMPT2}]})
    return steps, fails, searches


for attempt in range(1, ATTEMPTS + 1):
    steps, fails, searches = run(attempt)
    print(f"INFO steps={steps}")
    if fails:
        print(f"EXERCISED=1 FAILS={len(fails)} {fails}")
        sys.exit(1)
    if "search" not in steps:
        print("INFO model did not search, retrying")
        continue
    if EMPTY:
        print(f"EXERCISED=1 FAILS=0 [] empty_search_handled=1")
        sys.exit(0)
    first_cal = steps.index("cal") if "cal" in steps else -1
    after_prompt = steps[steps.index("second-prompt"):] if "second-prompt" in steps else []
    reuse = "cal" in after_prompt and "search" not in after_prompt
    checks = {"search_before_cal": 0 <= steps.index("search") < first_cal, "reasoning": "reasoning" in steps, "reuse_without_search": reuse}
    if PARALLEL:
        checks["multi_calls_one_response"] = "multi" in steps
    bad = [k for k, v in checks.items() if not v]
    print(f"INFO checks={checks}")
    if bad:
        print(f"INFO incomplete flow {bad}, retrying")
        continue
    print("EXERCISED=1 FAILS=0 []")
    sys.exit(0)
print(f"FAIL expected flow not produced in {ATTEMPTS} attempts")
sys.exit(2)
