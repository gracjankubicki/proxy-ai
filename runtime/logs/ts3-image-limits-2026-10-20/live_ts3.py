"""TS3 live check through an isolated proxy: 21 PNG images of 3001 px must not
hit Anthropic's many-image limit (3000 px, docs say 2000). No secrets printed."""
import base64, json, os, struct, urllib.request, zlib

PORT, KEY = os.environ["PORT"], os.environ["K"]
MODEL = os.environ.get("MODEL", "claude-opus-5-5")


def png(w, h, rgb):
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    row = b"\x00" + bytes(rgb) * w
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(row * h, 9)) + chunk(b"IEND", b""))


data = base64.b64encode(png(3001, 64, (30, 90, 200))).decode()
for path, body in [
    ("/v1/messages", {"model": MODEL, "max_tokens": 200, "messages": [{"role": "user", "content":
        [{"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": data}} for _ in range(21)]
        + [{"type": "text", "text": "How many images did you get and what color are they? One sentence."}]}]}),
    ("/v1/chat/completions", {"model": MODEL, "max_tokens": 200, "messages": [{"role": "user", "content":
        [{"type": "image_url", "image_url": {"url": "data:image/png;base64," + data}} for _ in range(21)]
        + [{"type": "text", "text": "How many images did you get and what color are they? One sentence."}]}]}),
]:
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}", json.dumps(body).encode(),
                                 {"Authorization": "Bearer " + KEY, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=300) as resp:
            out = json.load(resp)
            if "content" in out:
                text = "".join(b.get("text", "") for b in out["content"] if b.get("type") == "text")
            else:
                text = out["choices"][0]["message"]["content"] or ""
            print(f"{path}: http={resp.status} answer={text[:160]!r}")
    except urllib.error.HTTPError as err:
        print(f"{path}: http={err.code} body={err.read().decode()[:400]}")
