"""Live verifier for an isolated CLIProxyAPI candidate. Exit code 0 only if every check passes."""
import json, os, sys, urllib.request

PORT, K, MK = os.environ["PORT"], os.environ["K"], os.environ["MK"]
fails = []


def call(path, body=None, key=None, method=None, timeout=240):
    data = json.dumps(body).encode() if body is not None else None
    hdr = {"Authorization": "Bearer " + (key or K), "Content-Type": "application/json"}
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}", data, hdr, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def check(name, ok, detail=""):
    print(f"{'PASS' if ok else 'FAIL'} {name} {detail}")
    if not ok:
        fails.append(name)


s, b = call("/v0/management/plugins", key=MK)
plugins = json.loads(b).get("plugins", []) if s == 200 else []
state = [(p["id"], p.get("effective_enabled"), p.get("load_error", "")) for p in plugins]
# claude-responses-replay is disabled in config since 2026-10-19 (upstream handles
# Codex->Claude replay); the other two must be effective without load errors.
expected = {"claude-responses-replay": False, "codex-token-usage": True, "cpa-apply-patch": True}
check("plugins", s == 200 and len(state) == 3 and all(bool(e) == expected.get(i) and not le for i, e, le in state), str(state))

s, b = call("/v1/models")
models = sorted(m["id"] for m in json.loads(b)["data"]) if s == 200 else []
expected = open(os.environ["ACTIVE_MODELS"]).read().split()
missing, extra = sorted(set(expected) - set(models)), sorted(set(models) - set(expected))
open(os.environ["ACTIVE_MODELS"].replace("models-expected.txt", "models-verify.txt"), "w").write("\n".join(models) + "\n")
check("models", models == expected, f"{len(models)} vs aktywny {len(expected)} missing={missing} extra={extra}")

for m in ["claude-opus-5-5", "claude-1/claude-opus-5", "codex-1/gpt-6-sol", "codex-2/gpt-6-sol",
          "or-glm-5.3", "gemini-3-flash",
          "gpt-6-astra", "codex-1/gpt-6-astra", "codex-2/gpt-6-astra", "gpt-6.1-sol"]:
    s, b = call("/v1/responses", {"model": m, "input": "Reply with exactly: OK", "max_output_tokens": 2000})
    txt = ""
    if s == 200:
        txt = "".join(c.get("text", "") for o in json.loads(b)["output"] if o.get("type") == "message" for c in o["content"])
    check(f"route {m}", s == 200 and "OK" in txt, f"HTTP={s} {txt!r}")

for params in [False, False, True]:
    tool = {"type": "function", "name": "get_time", "description": "Return current time",
            "parameters": {"type": "object", "properties": ({"tz": {"type": "string"}} if params else {})}}
    inp = [{"role": "user", "content": "First work out how many primes lie between 100 and 200, reasoning carefully. Then call get_time"
            + (" with tz=UTC" if params else "") + " exactly once. Finally answer with the count and the time."}]
    base = {"model": "claude-opus-5-5", "tools": [tool], "reasoning": {"effort": "high"},
            "include": ["reasoning.encrypted_content"], "store": False, "max_output_tokens": 16000}
    s1, b1 = call("/v1/responses", {**base, "input": inp})
    out = json.loads(b1)["output"] if s1 == 200 else []
    calls = [o for o in out if o.get("type") == "function_call"]
    rs = any(o.get("type") == "reasoning" and o.get("encrypted_content") for o in out)
    s2 = None
    if calls:
        s2, _ = call("/v1/responses", {**base, "input": inp + out + [
            {"type": "function_call_output", "call_id": calls[0]["call_id"], "output": "12:00 UTC"}]})
    check(f"replay {'with_params' if params else 'no_params'}", s1 == 200 and rs and bool(calls) and s2 == 200,
          f"T1={s1} reasoning={rs} calls={len(calls)} T2={s2}")

for m in ["claude-opus-5-5", "codex-1/gpt-6-sol", "gemini-3-flash", "or-glm-5.3"]:
    s, b = call("/v1/responses", {"model": m, "input": "Count from 1 to 5, comma separated.", "stream": True, "max_output_tokens": 2000})
    frames = [f for f in b.decode().split("\n\n") if f.strip()] if s == 200 else []
    bad, types = 0, []
    for f in frames:
        lines = f.split("\n")
        ev = [l for l in lines if l.startswith("event:")]
        da = [l for l in lines if l.startswith("data:")]
        if len(ev) > 1 or len(da) > 1:
            bad += 1
        for d in da:
            try:
                types.append(json.loads(d[5:].strip()).get("type"))
            except ValueError:
                bad += 1
    check(f"stream {m}", s == 200 and bad == 0 and "response.completed" in types, f"frames={len(frames)} bad={bad}")

print(f"FAILS={len(fails)} {fails}")
sys.exit(1 if fails else 0)
