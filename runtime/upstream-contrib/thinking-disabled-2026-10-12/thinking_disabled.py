"""Direct Anthropic check (management api-call, OAuth account): which Claude models accept
thinking.type=disabled. Prints status and the error message only; secrets are never printed.
Usage: MK=... python3 thinking_disabled.py <auth_index> <model>..."""
import json, os, sys, urllib.request

MK, AUTH, MODELS = os.environ["MK"], sys.argv[1], sys.argv[2:]


def anthropic(body):
    req = {"auth_index": AUTH, "method": "POST", "url": "https://api.anthropic.com/v1/messages",
           "header": {"Authorization": "Bearer $TOKEN$", "anthropic-version": "2023-06-01",
                      "anthropic-beta": "oauth-2025-04-20", "Content-Type": "application/json"},
           "data": json.dumps(body)}
    r = urllib.request.Request("http://127.0.0.1:8317/v0/management/api-call", json.dumps(req).encode(),
                               {"Authorization": "Bearer " + MK, "Content-Type": "application/json"})
    with urllib.request.urlopen(r, timeout=120) as resp:
        out = json.loads(resp.read())
    try:
        parsed = json.loads(out["body"])
    except ValueError:
        parsed = {"raw": out["body"][:200]}
    return out["status_code"], parsed


for model in MODELS:
    for kind in ("disabled", "adaptive"):
        body = {"model": model, "max_tokens": 64, "messages": [{"role": "user", "content": "Reply with exactly: OK"}],
                "system": "You are Claude Code, Anthropic's official CLI for Claude.", "thinking": {"type": kind}}
        status, parsed = anthropic(body)
        msg = (parsed.get("error") or {}).get("message", "") if isinstance(parsed, dict) else ""
        print(f"{model} thinking={kind} -> HTTP {status} {msg[:160]}")
