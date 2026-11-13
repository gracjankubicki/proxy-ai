"""TS2 R1-R3: direct Anthropic Messages API measurement of web search versions.

Usage: python3 direct_run.py <question 1-5> <variant A|B|C|D1..> <rep> <max_uses> [--followup]
Token comes from /tmp/ts2-auth/token.json (a copy outside the evidence dir) and is
never written. Every request is appended to results.jsonl; budget.json counts web
searches (unknown usage counts as max_uses) and refuses to exceed 100.
"""
import json, os, sys, time, urllib.request, urllib.error

DIR = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(DIR, "direct")
MODEL = "claude-opus-5-5"
MAX_TOKENS = 16000
BUDGET = 100

QUESTIONS = {
    1: ("fact", "What is the most recent official population figure for Iceland published by Statistics Iceland (Hagstofa), and for what date is it given?"),
    2: ("multi-source comparison", "Compare the maximum context window that Google (Gemini), OpenAI (GPT) and Anthropic (Claude) currently advertise for their flagship models. Use each vendor's own documentation and cite it."),
    3: ("news", "What were the most important announcements in AI model releases during the past 7 days? List the top three with dates."),
    4: ("technical documentation", "In the PostgreSQL 18 documentation, what does the io_method configuration parameter control, which values does it accept, and what is the default?"),
    5: ("needs >5 searches", "Find the current mayor of each of these eight cities: Oslo, Lisbon, Prague, Vienna, Dublin, Helsinki, Zagreb, Tallinn. Search separately for each city and cite a source for each."),
}
FOLLOWUP = "Based only on what you already found, answer again in at most three sentences and list the source URLs you relied on. Do not search again."

TOOL = {
    "A": {"type": "web_search_20250305", "name": "web_search"},
    "B": {"type": "web_search_20260318", "name": "web_search"},
    "C": {"type": "web_search_20260318", "name": "web_search", "response_inclusion": "excluded"},
    # Diagnostics (only if B/C fail): direct caller, older dynamic version.
    "D1": {"type": "web_search_20260318", "name": "web_search", "allowed_callers": ["direct"]},
    "D2": {"type": "web_search_20260209", "name": "web_search"},
    # D3: same as B, run on the second Claude account (token file token2.json).
    "D3": {"type": "web_search_20260318", "name": "web_search"},
    # D4: same as B with the dynamic web tools beta header.
    "D4": {"type": "web_search_20260318", "name": "web_search"},
}
EXTRA_BETA = {"D4": "code-execution-web-tools-2026-02-09"}


ACCOUNT = "token2.json" if len(sys.argv) > 2 and sys.argv[2] == "D3" else "token.json"


def token():
    return json.load(open("/tmp/ts2-auth/" + ACCOUNT))["access_token"]


def budget(add=None, label=None):
    path = os.path.join(DIR, "budget.json")
    b = json.load(open(path)) if os.path.exists(path) else {"spent": 0, "log": []}
    if add is not None:
        b["spent"] += add
        b["log"].append({"label": label, "searches": add, "total": b["spent"]})
        json.dump(b, open(path, "w"), indent=1)
    return b["spent"]


def stream(payload, extra_beta=""):
    beta = "claude-code-20250219,oauth-2025-04-20" + ("," + extra_beta if extra_beta else "")
    req = urllib.request.Request(
        "https://api.anthropic.com/v1/messages", json.dumps(payload).encode(),
        {"Authorization": "Bearer " + token(), "anthropic-version": "2023-06-01",
         "anthropic-beta": beta, "Content-Type": "application/json",
         "User-Agent": "claude-cli/2.1.281 (external, cli)"})
    t0 = time.time()
    raw, first_text = [], None
    try:
        with urllib.request.urlopen(req, timeout=900) as resp:
            status = resp.status
            for line in resp:
                s = line.decode()
                raw.append(s)
                if first_text is None and '"text_delta"' in s:
                    first_text = time.time() - t0
    except urllib.error.HTTPError as e:
        status = e.code
        raw.append(e.read().decode())
    return status, "".join(raw), first_text, time.time() - t0


def rebuild(raw):
    """Rebuild message content, stop_reason and usage from SSE."""
    blocks, partial, stop, usage, err = {}, {}, None, {}, None
    for line in raw.splitlines():
        if not line.startswith("data: "):
            continue
        ev = json.loads(line[6:])
        t = ev.get("type")
        if t == "message_start":
            usage.update(ev["message"].get("usage", {}))
        elif t == "content_block_start":
            blocks[ev["index"]] = ev["content_block"]
            partial[ev["index"]] = ""
        elif t == "content_block_delta":
            d, b = ev["delta"], blocks[ev["index"]]
            if d["type"] == "text_delta":
                b["text"] = b.get("text", "") + d["text"]
            elif d["type"] == "thinking_delta":
                b["thinking"] = b.get("thinking", "") + d["thinking"]
            elif d["type"] == "signature_delta":
                b["signature"] = d["signature"]
            elif d["type"] == "input_json_delta":
                partial[ev["index"]] += d["partial_json"]
            elif d["type"] == "citations_delta":
                b.setdefault("citations", []).append(d["citation"])
        elif t == "content_block_stop":
            if partial.get(ev["index"]):
                blocks[ev["index"]]["input"] = json.loads(partial[ev["index"]])
        elif t == "message_delta":
            stop = ev["delta"].get("stop_reason")
            for k, v in ev.get("usage", {}).items():
                usage[k] = v
        elif t == "error":
            err = ev.get("error")
    return [blocks[i] for i in sorted(blocks)], stop, usage, err


def describe(content):
    kinds, urls = [], set()
    for b in content:
        k = b["type"]
        if b.get("caller"):
            k += "(caller=%s)" % b["caller"].get("type", "?")
        kinds.append(k)
        c = b.get("content")
        if b["type"] == "web_search_tool_result" and isinstance(c, list):
            urls.update(r.get("url") for r in c if r.get("url"))
        for cit in b.get("citations") or []:
            if cit.get("url"):
                urls.add(cit["url"])
    return kinds, sorted(urls)


def main():
    q, variant, rep, max_uses = int(sys.argv[1]), sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
    followup = "--followup" in sys.argv
    label = f"q{q}-{variant}-r{rep}" + ("-fu" if followup else "")
    spent = budget()
    if not followup and spent + max_uses > BUDGET:
        print(f"{label}: BUDGET_CUT spent={spent} max_uses={max_uses}")
        sys.exit(4)
    tool = dict(TOOL[variant], max_uses=max_uses)
    messages = [{"role": "user", "content": QUESTIONS[q][1]}]
    if followup:
        prev = json.load(open(os.path.join(OUT, f"q{q}-{variant}-r{rep}.content.json")))
        messages += [{"role": "assistant", "content": prev}, {"role": "user", "content": FOLLOWUP}]
    payload = {"model": MODEL, "max_tokens": MAX_TOKENS, "stream": True,
               "system": "You are Claude Code, Anthropic's official CLI for Claude.",
               "thinking": {"type": "adaptive", "display": "summarized"},
               "output_config": {"effort": "medium"},
               "tools": [tool], "messages": messages}
    if followup:
        payload["tool_choice"] = {"type": "none"}
    json.dump(payload, open(os.path.join(OUT, label + ".payload.json"), "w"), indent=1)
    status, raw, ttft, total = stream(payload, EXTRA_BETA.get(variant, ""))
    open(os.path.join(OUT, label + ".sse.txt"), "w").write(raw)
    content, stop, usage, err = ([], None, {}, None)
    if status == 200:
        content, stop, usage, err = rebuild(raw)
        json.dump(content, open(os.path.join(OUT, label + ".content.json"), "w"), indent=1)
    kinds, urls = describe(content)
    stu = usage.get("server_tool_use") or {}
    searches = stu.get("web_search_requests")
    counted = searches if searches is not None else (0 if followup or status != 200 else max_uses)
    total_spent = budget(counted, label)
    answer = "".join(b.get("text", "") for b in content if b["type"] == "text")
    ce_errors = [b["content"].get("error_code") for b in content
                 if b["type"] == "code_execution_tool_result" and isinstance(b.get("content"), dict)
                 and b["content"].get("type", "").endswith("_error")]
    rec = {"label": label, "question": q, "category": QUESTIONS[q][0], "variant": variant, "rep": rep,
           "account": ACCOUNT, "code_execution_errors": ce_errors,
           "max_uses": max_uses, "followup": followup, "http": status, "stop_reason": stop,
           "error": err if status == 200 else raw[:2000], "blocks": kinds, "usage": usage,
           "web_search_requests": searches, "budget_counted": counted, "budget_total": total_spent,
           "t_first_text_s": round(ttft, 2) if ttft else None, "t_total_s": round(total, 2),
           "sources": urls, "answer_chars": len(answer)}
    open(os.path.join(DIR, "results.jsonl"), "a").write(json.dumps(rec) + "\n")
    open(os.path.join(OUT, label + ".answer.txt"), "w").write(answer)
    print(json.dumps({k: rec[k] for k in ("label", "http", "stop_reason", "web_search_requests", "budget_total", "t_first_text_s", "t_total_s", "answer_chars")}),
          "blocks=" + ",".join(sorted(set(kinds))), "usage_in/out=%s/%s" % (usage.get("input_tokens"), usage.get("output_tokens")))
    if status != 200:
        print("ERROR", raw[:600])


main()
