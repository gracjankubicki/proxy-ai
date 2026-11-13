"""Replay fidelity from request logs. For every turn N >= 2 of a run it rebuilds all thinking blocks
(text + signature) and tool_use ids from the upstream SSE responses of turns 1..N-1 and checks that the
upstream request of turn N carries exactly those thinking blocks, in order, byte for byte, and that every
earlier tool_use id appears with the full id and a matching tool_result.
Usage: replay_fidelity.py <logs-dir> <salt>...   Exit 0 only if every compared turn matches."""
import glob, json, sys


def section(text, start, end):
    a = text.index(start)
    return text[a:text.index(end, a)]


def response_blocks(log):
    """Thinking blocks and tool_use ids of the upstream SSE response, in order."""
    body = section(log, "=== API RESPONSE 1 ===", "=== RESPONSE ===")
    blocks = {}
    for line in body.splitlines():
        if not line.startswith("data: "):
            continue
        ev = json.loads(line[6:])
        if ev.get("type") == "content_block_start":
            blocks[ev["index"]] = dict(ev["content_block"], thinking="", signature="")
        elif ev.get("type") == "content_block_delta":
            d = ev["delta"]
            b = blocks[ev["index"]]
            b["thinking"] += d.get("thinking", "")
            b["signature"] += d.get("signature", "")
    ordered = [blocks[i] for i in sorted(blocks)]
    thinking = [(b["thinking"], b["signature"]) for b in ordered if b["type"] == "thinking"]
    uses = [b["id"] for b in ordered if b["type"] == "tool_use"]
    return thinking, uses


def upstream_request(log):
    for line in section(log, "=== API REQUEST 1 ===", "=== API RESPONSE 1 ===").splitlines():
        if line.startswith("{"):
            return json.loads(line)
    raise ValueError("no upstream request body")


logs_dir, salts, bad = sys.argv[1], sys.argv[2:], 0
for salt in salts:
    files = sorted(f for f in glob.glob(f"{logs_dir}/v1-responses-*.log") if f"[run {salt}" in open(f).read())
    print(f"== {salt} turns={len(files)}")
    if len(files) < 3:
        print("  too few turns")
        bad = 1
        continue
    want_thinking, want_uses = [], []
    for n, f in enumerate(files, 1):
        log = open(f).read()
        if n > 1:
            req = upstream_request(log)
            blocks = [b for m in req["messages"] if m["role"] == "assistant" and isinstance(m["content"], list) for b in m["content"]]
            got_thinking = [(b.get("thinking"), b.get("signature")) for b in blocks if b.get("type") == "thinking"]
            got_uses = [b["id"] for b in blocks if b.get("type") == "tool_use"]
            results = [b["tool_use_id"] for m in req["messages"] if m["role"] == "user" and isinstance(m["content"], list)
                       for b in m["content"] if b.get("type") == "tool_result"]
            ok = got_thinking == want_thinking and got_uses == want_uses and results == want_uses
            bad |= not ok
            print(f"  T{n} thinking={len(got_thinking)}/{len(want_thinking)} equal={got_thinking == want_thinking} "
                  f"tool_use={len(got_uses)}/{len(want_uses)} equal={got_uses == want_uses} results_equal={results == want_uses} "
                  f"{'OK' if ok else 'MISMATCH'}")
        thinking, uses = response_blocks(log)
        want_thinking += thinking
        want_uses += uses
print(f"FIDELITY_EXIT={bad}")
sys.exit(bad)
