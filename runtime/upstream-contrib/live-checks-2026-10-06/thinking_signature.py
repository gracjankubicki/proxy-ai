"""Live check against Anthropic (via management api-call, OAuth account) of how a
signed thinking block may be replayed in a tool_use turn. Variants:
  original  - thinking text exactly as returned + signature (expected 200)
  modified  - Responses summary differs from the signed text + same signature
  empty     - empty thinking text + signature (what our local translator patch emits)
  dropped   - no thinking block at all
Secrets (management key, OAuth token) are never printed.
Usage: MK=... python3 thinking_signature.py <auth_index> [model]
"""
import json, os, sys, urllib.request

MK = os.environ["MK"]
AUTH = sys.argv[1]
MODEL = sys.argv[2] if len(sys.argv) > 2 else "claude-opus-5"
BETA = "oauth-2025-04-20,interleaved-thinking-2025-05-14"
TOOLS = [{"name": "get_time", "description": "Return current UTC time.",
          "input_schema": {"type": "object", "properties": {}}}]


def anthropic(body):
    req = {"auth_index": AUTH, "method": "POST", "url": "https://api.anthropic.com/v1/messages",
           "header": {"Authorization": "Bearer $TOKEN$", "anthropic-version": "2023-06-01",
                      "anthropic-beta": BETA, "Content-Type": "application/json"},
           "data": json.dumps(body)}
    r = urllib.request.Request("http://127.0.0.1:8317/v0/management/api-call", json.dumps(req).encode(),
                               {"Authorization": "Bearer " + MK, "Content-Type": "application/json"})
    with urllib.request.urlopen(r, timeout=240) as resp:
        out = json.loads(resp.read())
    try:
        parsed = json.loads(out["body"])
    except ValueError:
        parsed = {"raw": out["body"][:300]}
    return out["status_code"], parsed


MODE = os.environ.get("THINKING", "adaptive")
thinking_cfg = ({"type": "adaptive", "display": "summarized"} if MODE == "adaptive"
                else {"type": "enabled", "budget_tokens": 2048})
base = {"model": MODEL, "max_tokens": 4096, "tools": TOOLS,
        "system": "You are Claude Code, Anthropic's official CLI for Claude.",
        "thinking": thinking_cfg}
if MODE == "adaptive":
    base["output_config"] = {"effort": "high"}
user = {"role": "user", "content": "First, in your private reasoning, work out which of 391, 403 and 437 are prime "
        "and explain why. Do not write the answer yet. Then call get_time. After the tool result, reply with the primes."}
status, first = anthropic({**base, "messages": [user]})
blocks = first.get("content", [])
kinds = [b.get("type") for b in blocks]
print(f"turn1 {MODEL} HTTP {status} blocks={kinds}")
thinking = next((b for b in blocks if b.get("type") == "thinking"), None)
tool_use = next((b for b in blocks if b.get("type") == "tool_use"), None)
if status != 200 or not thinking or not tool_use:
    print("turn1 unusable:", json.dumps(first)[:400])
    sys.exit(2)
print(f"turn1 thinking_len={len(thinking['thinking'])} signature_len={len(thinking['signature'])}")

variants = {
    "original": dict(thinking),
    "modified": {**thinking, "thinking": "Summary: the user wants the time, so I call get_time."},
    "empty": {**thinking, "thinking": ""},
    "dropped": None,
}
result = {"role": "user", "content": [{"type": "tool_result", "tool_use_id": tool_use["id"], "content": "2026-10-06T13:30:00Z"}]}
for name, tblock in variants.items():
    assistant = ([tblock] if tblock else []) + [tool_use]
    st, body = anthropic({**base, "messages": [user, {"role": "assistant", "content": assistant}, result]})
    msg = body.get("error", {}).get("message", "") if st != 200 else "OK"
    print(f"turn2 {name:9} HTTP {st} {msg[:220]}")
