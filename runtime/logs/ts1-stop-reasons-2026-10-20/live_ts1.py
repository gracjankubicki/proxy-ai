"""Live checks for TS1 against an isolated proxy container (no secrets printed).

R4: parallel_tool_calls=false keeps Claude to one tool call per turn.
R3: try to provoke pause_turn with a search-heavy prompt; if it happens, continue
    the turn from the items the client received and expect a normal finish.
"""
import json, os, sys, urllib.request

PORT = os.environ["PORT"]
KEY = os.environ["K"]
MODEL = os.environ.get("MODEL", "claude-opus-5-5")
URL = f"http://127.0.0.1:{PORT}/v1/responses"


def call(body):
    req = urllib.request.Request(URL, data=json.dumps(body).encode(), headers={
        "Authorization": "Bearer " + KEY, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=600) as resp:
            return resp.status, json.load(resp)
    except urllib.error.HTTPError as err:
        return err.code, {"error_body": err.read().decode("utf-8", "replace")[:500]}


tools = [{"type": "function", "name": "read_file", "description": "Read one file by path.",
          "parameters": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}}]
prompt = "Read the files a.txt, b.txt and c.txt using the read_file tool. Call the tool for every file you need right away."
for parallel in (False, True):
    status, out = call({"model": MODEL, "stream": False, "reasoning": {"effort": "low"},
                        "parallel_tool_calls": parallel, "tools": tools, "input": prompt})
    calls = [i for i in out.get("output", []) if i.get("type") == "function_call"]
    print(f"R4 parallel_tool_calls={parallel}: http={status} status={out.get('status')} function_calls={len(calls)}")

search_prompt = os.environ.get("SEARCH_PROMPT") or ("Do 14 separate web searches, one for each: the current population of "
                 "Warsaw, Krakow, Lodz, Wroclaw, Poznan, Gdansk, Szczecin, Bydgoszcz, Lublin, Bialystok, "
                 "Katowice, Gdynia, Czestochowa, Radom. Search each city separately, then list the numbers.")
history = [{"type": "message", "role": "user", "content": [{"type": "input_text", "text": search_prompt}]}]
paused_seen = 0
for attempt in range(4):
    status, out = call({"model": MODEL, "stream": False, "reasoning": {"effort": "low"},
                        "tools": [{"type": "web_search"}], "input": history})
    searches = [i for i in out.get("output", []) if i.get("type") == "web_search_call"]
    in_progress = [i for i in searches if i.get("status") == "in_progress"]
    print(f"R3 request {attempt + 1}: http={status} status={out.get('status')} end_turn={out.get('end_turn')} "
          f"web_search_calls={len(searches)} in_progress={len(in_progress)} error={json.dumps(out.get('error') or out.get('error_body'))[:200]}")
    if status != 200:
        break
    if out.get("end_turn") is False:
        paused_seen += 1
        for item in out.get("output", []):
            item = dict(item)
            if item.get("type") == "web_search_call":
                item.pop("results", None)  # Codex keeps no results; the proxy cache restores them
            history.append(item)
        continue
    text = "".join(c.get("text", "") for i in out.get("output", []) if i.get("type") == "message" for c in i.get("content", []))
    print(f"R3 final: pauses={paused_seen} answer_chars={len(text)} answer_head={text[:120]!r}")
    break
print("R3_PAUSE_TURN_OBSERVED=" + ("yes" if paused_seen else "no"))
