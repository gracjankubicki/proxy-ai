"""Live check: Claude calls web_search together with a client tool, so the API
defers the search (server_tool_use without result, stop_reason tool_use) and
returns its web_search_tool_result at the start of the NEXT response.
Which history layouts does Anthropic accept on the request after that?
  A asis        - both assistant turns exactly as returned
  B empty_in_n  - empty result right after server_tool_use in turn N, orphan dropped from N+1
  C dup         - empty result in turn N AND the orphan kept in N+1
  D moved       - the real result moved into turn N, removed from N+1
  E missing     - no result anywhere (expected 400, reproduces the incident)
Secrets are never printed. Usage: MK=... python3 deferred_web_search.py <auth_index> [model]
"""
import copy, json, os, sys, urllib.request

MK = os.environ["MK"]
AUTH = sys.argv[1]
MODEL = sys.argv[2] if len(sys.argv) > 2 else "claude-opus-5-5"
TOOLS = [{"type": "web_search_20250305", "name": "web_search", "max_uses": 3},
         {"name": "get_time", "description": "Return current UTC time of this machine.",
          "input_schema": {"type": "object", "properties": {}}}]


def anthropic(messages):
    body = {"model": MODEL, "max_tokens": 4096, "tools": TOOLS, "messages": messages,
            "system": "You are Claude Code, Anthropic's official CLI for Claude.",
            "thinking": {"type": "adaptive", "display": "summarized"},
            "output_config": {"effort": os.environ.get("EFFORT", "low")}}
    req = {"auth_index": AUTH, "method": "POST", "url": "https://api.anthropic.com/v1/messages",
           "header": {"Authorization": "Bearer $TOKEN$", "anthropic-version": "2023-06-01",
                      "anthropic-beta": "oauth-2025-04-20,interleaved-thinking-2025-05-14",
                      "Content-Type": "application/json"},
           "data": json.dumps(body)}
    r = urllib.request.Request("http://127.0.0.1:8317/v0/management/api-call", json.dumps(req).encode(),
                               {"Authorization": "Bearer " + MK, "Content-Type": "application/json"})
    with urllib.request.urlopen(r, timeout=300) as resp:
        out = json.loads(resp.read())
    try:
        return out["status_code"], json.loads(out["body"])
    except ValueError:
        return out["status_code"], {"raw": out["body"][:300]}


def kinds(content):
    return [b["type"] + (":" + (b.get("id") or b.get("tool_use_id") or "")[-6:] if b["type"] != "thinking" and b["type"] != "text" else "") for b in content]


user1 = {"role": "user", "content": os.environ.get("PROMPT") or (
    "In ONE response, in parallel, call get_time AND web_search for "
    "'Anthropic Claude release notes'. Do both tool calls at once, before writing anything.")}
n = None
for attempt in range(4):
    st, r1 = anthropic([user1])
    c1 = r1.get("content", [])
    uses = [b for b in c1 if b.get("type") == "server_tool_use"]
    results = {b.get("tool_use_id") for b in c1 if b.get("type") == "web_search_tool_result"}
    pending = [u for u in uses if u["id"] not in results]
    print(f"turnN try{attempt} HTTP {st} stop={r1.get('stop_reason')} blocks={kinds(c1)}")
    need_thinking = os.environ.get("NEED_THINKING") == "1"
    if st == 200 and pending and any(b.get("type") == "tool_use" for b in c1) and (
            not need_thinking or any(b.get("type") == "thinking" for b in c1)):
        n = c1
        break
if n is None:
    print("could not reproduce deferred search")
    sys.exit(2)
pending_id = pending[0]["id"]
tool_use = next(b for b in n if b.get("type") == "tool_use")
user2 = {"role": "user", "content": [{"type": "tool_result", "tool_use_id": tool_use["id"], "content": "2026-10-06T13:30:00Z"}]}
st, r2 = anthropic([user1, {"role": "assistant", "content": n}, user2])
n1 = r2.get("content", [])
print(f"turnN+1 HTTP {st} stop={r2.get('stop_reason')} blocks={kinds(n1)}")
if st != 200:
    print(json.dumps(r2)[:400])
    sys.exit(3)
orphan = [b for b in n1 if b.get("type") == "web_search_tool_result" and b.get("tool_use_id") == pending_id]
print(f"orphan_result_in_N+1={len(orphan)} at_index={[i for i,b in enumerate(n1) if b in orphan]}")
pending_calls = [b for b in n1 if b.get("type") == "tool_use"]
if pending_calls:
    user3 = {"role": "user", "content": [{"type": "tool_result", "tool_use_id": b["id"], "content": "ok"} for b in pending_calls]}
else:
    user3 = {"role": "user", "content": "Thanks. Reply with one word: done."}


def without_orphan(content):
    return [b for b in content if not (b.get("type") == "web_search_tool_result" and b.get("tool_use_id") == pending_id)]


def with_result_after_use(content, result):
    out = []
    for b in content:
        out.append(b)
        if b.get("type") == "server_tool_use" and b.get("id") == pending_id:
            out.append(result)
    return out


empty = {"type": "web_search_tool_result", "tool_use_id": pending_id, "content": []}
variants = {
    "A_asis": (n, n1),
    "B_empty_in_n": (with_result_after_use(n, empty), without_orphan(n1)),
    "C_dup": (with_result_after_use(n, empty), n1),
    "D_moved": (with_result_after_use(n, orphan[0]) if orphan else n, without_orphan(n1)),
    "E_missing": (n, without_orphan(n1)),
    # use+empty result moved in front of the client tool_use, thinking kept first
    "F_reorder": ([b for b in n if b.get("type") not in ("tool_use", "server_tool_use")]
                  + [pending[0], empty] + [b for b in n if b.get("type") == "tool_use"], without_orphan(n1)),
    # unresolved server_tool_use dropped from turn N entirely
    "G_drop_use": ([b for b in n if not (b.get("type") == "server_tool_use" and b.get("id") == pending_id)], without_orphan(n1)),
}
for name, (an, an1) in variants.items():
    msgs = [user1, {"role": "assistant", "content": copy.deepcopy(an)}, user2]
    if an1:
        msgs += [{"role": "assistant", "content": copy.deepcopy(an1)}, user3]
    st, body = anthropic(msgs)
    msg = "OK" if st == 200 else body.get("error", {}).get("message", json.dumps(body)[:200])
    print(f"turnN+2 {name:13} HTTP {st} {msg[:240]}")
