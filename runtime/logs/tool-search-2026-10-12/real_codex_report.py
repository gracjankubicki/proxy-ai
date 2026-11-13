"""Real Codex evidence from production request logs, without printing content. Websocket logs keep
all API REQUEST N sections first and API RESPONSE N sections later, so they are matched by number.
Per upstream request: account, model, tools total/deferred/anchor, tool_reference blocks in history,
tool_use calls to tool_search, cache_read/cache_creation from the response, and the outcome-4 condition.
Usage: real_codex_report.py <file>..."""
import json, re, sys


def sections(text, kind):
    out = {}
    for m in re.finditer(rf"^=== API {kind} (\d+) ===\n(.*?)(?=^=== |\Z)", text, re.S | re.M):
        out[int(m.group(1))] = m.group(2)
    return out


def body_json(part):
    lines = part.split("Body:\n", 1)[-1].splitlines() if "Body:\n" in part else part.splitlines()
    for line in lines:
        if line.startswith("{"):
            try:
                return json.loads(line)
            except ValueError:
                return None
    return None


def usage_of(part):
    for line in part.splitlines():
        if line.startswith("data: ") and '"message_start"' in line:
            return json.loads(line[6:])["message"].get("usage", {})
    j = body_json(part)
    return (j or {}).get("usage", {})


bad = 0
print("file | N | account | model | tools/deferred/anchor | tool_reference | search_tool_uses | cache_read | cache_creation | condition")
for path in sys.argv[1:]:
    text = open(path).read()
    reqs, resps = sections(text, "REQUEST"), sections(text, "RESPONSE")
    prev = None
    for n in sorted(reqs):
        req = body_json(reqs[n])
        account = re.search(r"label=([^,\n]+)", reqs[n])
        if not req:
            print(f"{path.rsplit('/', 1)[-1]} | {n} | unparsable request")
            continue
        tools = req.get("tools", [])
        deferred = sum(1 for t in tools if t.get("defer_loading"))
        anchor = sum(1 for t in tools if t.get("name", "").endswith("tool_search_deferred_anchor"))
        msgs = json.dumps(req.get("messages", []))
        refs = msgs.count('"tool_reference"')
        search_uses = len(re.findall(r'"type": "tool_use", "id": "[^"]*", "name": "[^"]*tool_search"', msgs))
        u = usage_of(resps.get(n, ""))
        read, created = u.get("cache_read_input_tokens"), u.get("cache_creation_input_tokens")
        cond = "-"
        if prev and read is not None and None not in prev:
            ok = read >= prev[0] + prev[1]
            cond = "OK" if ok else f"MISS(need>={prev[0] + prev[1]})"
        print(f"{path.rsplit('/', 1)[-1][-12:]} | {n} | {account.group(1) if account else '?'} | {req.get('model')} | "
              f"{len(tools)}/{deferred}/{anchor} | {refs} | {search_uses} | {read} | {created} | {cond}")
        prev = (read, created)
