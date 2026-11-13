"""Porownuje tresc web_search_tool_result z odpowiedzi T1 (przed restartem) z trescia
wyslana do Anthropic w T2 (po restarcie). Wejscie: logi request-log z przebiegu diag.
Exit 0 tylko gdy obie tresci istnieja i sa identyczne (digest SHA-256 kanonicznego JSON)."""
import hashlib, json, re, sys

def blocks(text):
    out = []
    dec = json.JSONDecoder()
    for m in re.finditer(r'\{"type":"web_search_tool_result"', text):
        try:
            obj, _ = dec.raw_decode(text, m.start())
        except ValueError:
            continue
        if obj.get("content"):
            out.append(obj)
    return out

def section(text, start, end):
    a = text.index(start)
    b = text.index(end, a)
    return text[a:b]

def digest(content):
    return hashlib.sha256(json.dumps(content, sort_keys=True, separators=(",", ":")).encode()).hexdigest()

t1, t2 = (open(p).read() for p in sys.argv[1:3])
resp = blocks(section(t1, "=== API RESPONSE 1 ===", "=== RESPONSE ==="))
req = blocks(section(t2, "=== API REQUEST 1 ===", "=== API RESPONSE 1 ==="))
print(f"t1_response_blocks={len(resp)} t2_request_blocks={len(req)}")
ok = bool(resp) and bool(req)
for r in resp:
    match = [q for q in req if q.get("tool_use_id") == r.get("tool_use_id")]
    same = bool(match) and digest(match[0]["content"]) == digest(r["content"])
    print(f"tool_use_id={r.get('tool_use_id')} results={len(r['content'])} t1={digest(r['content'])[:16]} t2={digest(match[0]['content'])[:16] if match else '-'} identical={same}")
    ok = ok and same
print(f"COMPARE_EXIT={0 if ok else 1}")
sys.exit(0 if ok else 1)
