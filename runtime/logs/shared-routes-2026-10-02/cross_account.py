"""Does a Codex conversation survive an account switch mid tool loop?

T1 runs on codex-1 with encrypted reasoning and a forced function call; T2 continues the
same history (including the encrypted reasoning item) on codex-2. Exit 0 only if T2 is 200.
"""
import json, os, sys, urllib.request

PORT, K = os.environ["PORT"], os.environ["K"]
MODEL = os.environ.get("MODEL", "gpt-6-sol")
TOOLS = [{"type": "function", "name": "save_note", "description": "Save a short note.",
          "parameters": {"type": "object", "properties": {"note": {"type": "string"}}, "required": ["note"]}}]


def call(model, items):
    body = {"model": model, "input": items, "tools": TOOLS, "store": False, "stream": False,
            "reasoning": {"effort": "medium", "summary": "auto"}, "include": ["reasoning.encrypted_content"]}
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}/v1/responses", json.dumps(body).encode(),
                                 {"Authorization": "Bearer " + K, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()[:300]


hist = [{"type": "message", "role": "user", "content": [{"type": "input_text", "text":
        "Think briefly, then call save_note with the note 'hello'. Do not answer in text."}]}]
s1, r1 = call(f"codex-1/{MODEL}", hist)
out = r1.get("output", []) if isinstance(r1, dict) else []
types = [i.get("type") for i in out]
enc = [i for i in out if i.get("type") == "reasoning" and i.get("encrypted_content")]
calls = [i for i in out if i.get("type") == "function_call"]
print(f"T1 codex-1 HTTP={s1} types={types} encrypted_reasoning={len(enc)}")
if s1 != 200 or not calls:
    sys.exit(2)
for i in out:
    if i.get("type") in ("reasoning", "function_call"):
        hist.append({k: v for k, v in i.items() if k != "id" or i.get("type") == "reasoning"})
hist.append({"type": "function_call_output", "call_id": calls[0]["call_id"], "output": "saved"})
s2, r2 = call(f"codex-2/{MODEL}", hist)
print(f"T2 codex-2 (same history, other account) HTTP={s2} {'' if s2 == 200 else r2}")
sys.exit(0 if s2 == 200 else 1)
