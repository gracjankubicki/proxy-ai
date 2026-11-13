"""Live: is a web_search_tool_result (encrypted_content) produced on account A
accepted, and still readable, when the history is sent through account B?
Turn 1 on A searches; turn 2 replays the full assistant content on A (control)
and on B (test). Tokens are read from runtime/auth and never printed."""
import json, os, urllib.request, urllib.error
AUTH = os.environ.get("AUTH_DIR", "runtime/auth/")
# Auth file names of two Claude accounts in the same organization.
ACC = {"A": os.environ["CLAUDE_AUTH_A"], "B": os.environ["CLAUDE_AUTH_B"]}
def tok(k): return json.load(open(AUTH + ACC[k]))["access_token"]
def call(k, messages, tools=True):
    body = {"model": "claude-opus-5-5", "max_tokens": 2000,
            "system": "You are Claude Code, Anthropic's official CLI for Claude.",
            "messages": messages}
    if tools:
        body["tools"] = [{"type": "web_search_20250305", "name": "web_search", "max_uses": 1}]
    r = urllib.request.Request("https://api.anthropic.com/v1/messages", json.dumps(body).encode(), {
        "Authorization": "Bearer " + tok(k), "anthropic-version": "2023-06-01",
        "anthropic-beta": "claude-code-20250219,oauth-2025-04-20", "Content-Type": "application/json",
        "User-Agent": "claude-cli/2.1.281 (external, cli)"})
    try:
        with urllib.request.urlopen(r, timeout=300) as resp:
            return resp.status, json.load(resp)
    except urllib.error.HTTPError as e:
        return e.code, {"error_body": e.read().decode()[:600]}
q = {"role": "user", "content": "Search the web once for the current population of Reykjavik according to Statistics Iceland, then answer in one sentence and include the exact source URL."}
st, r1 = call("A", [q])
c1 = r1.get("content", [])
kinds = [b["type"] for b in c1]
res = [b for b in c1 if b["type"] == "web_search_tool_result"]
enc = sum(1 for b in res for x in (b.get("content") or []) if isinstance(x, dict) and x.get("encrypted_content"))
print(f"turn1 A http={st} blocks={kinds} results_with_encrypted_content={enc}")
json.dump(r1, open("turn1-A.json", "w"))
if st != 200 or not res:
    raise SystemExit("no search result to replay")
follow = {"role": "user", "content": "Without searching again, quote the first sentence of the first search result's page content you saw, verbatim, and repeat its URL."}
for k in ("A", "B"):
    for tools in (True,):
        st2, r2 = call(k, [q, {"role": "assistant", "content": c1}, follow], tools)
        txt = "".join(b.get("text", "") for b in r2.get("content", []) if b.get("type") == "text")
        u = r2.get("usage", {})
        print(f"turn2 {k} http={st2} stop={r2.get('stop_reason')} new_searches={(u.get('server_tool_use') or {}).get('web_search_requests')} in={u.get('input_tokens')} err={r2.get('error_body','')[:300]!r}")
        print(f"  answer={txt[:400]!r}")
        json.dump(r2, open(f"turn2-{k}.json", "w"))
