#!/usr/bin/env python3
"""One-shot rollout of the image model fix (proxy image only), with rollback. --check is a read-only preflight."""
import base64, datetime, json, os, re, subprocess, sys, time, urllib.request
from pathlib import Path

ROOT = Path("/Users/taqie/code/proxy-ai"); RUNTIME = ROOT / "runtime"; LOGS = Path(__file__).resolve().parent
COMPOSE = RUNTIME / "docker-compose.yml"; BACKUP = RUNTIME / "backups/codex-0.180-images"; RESULT = LOGS / "activation-images-result.json"
KEY = (RUNTIME / "api-key.txt").read_text().strip(); ADMIN = (RUNTIME / "management-key.txt").read_text().strip()
OLD_TAG, NEW_TAG = "cliproxyapi-local:v8.1.39-codex-0.180", "cliproxyapi-local:v8.1.39-codex-0.180-images"
OLD_IMAGE = "sha256:eccc3bd25182123de232bc2899298c3d909c65f586c7a283a281aef64e8810ec"
NEW_IMAGE = "sha256:335a37e9b4567f2e88e3b904901c750f1b6f875b61205d4114b00da6ec574607"
OLD_COMMIT = (LOGS / "build-args.txt").read_text().split()[0]
NEW_COMMIT, BUILD_DATE = (LOGS / "build-args-images.txt").read_text().split()

def out(*a): return subprocess.check_output(a, text=True).strip()
def inspect(): return json.loads(out("docker", "inspect", "cliproxyapi-local"))[0]
def atomic(path, data, mode):
    tmp = path.with_name(path.name + ".activate-tmp")
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode), "wb") as f:
        f.write(data); f.flush(); os.fsync(f.fileno())
    os.replace(tmp, path)
def call(path, body=None, admin=False):
    r = urllib.request.Request("http://127.0.0.1:8317" + path, None if body is None else json.dumps(body).encode(),
        {"Authorization": "Bearer " + (ADMIN if admin else KEY), "Content-Type": "application/json"})
    with urllib.request.urlopen(r, timeout=180) as res:
        raw = res.read(); return json.loads(raw) if "json" in res.headers.get("Content-Type", "") else raw
def models(): return {m["id"] for m in call("/v1/models")["data"]}
def plugins(): return {x["id"]: x["effective_enabled"] for x in call("/v8/management/plugins", admin=True)["plugins"]}
def recreate():
    subprocess.run(["docker", "compose", "-p", "cliproxyapi", "-f", str(COMPOSE), "up", "-d", "--no-build", "--force-recreate"], check=True)
def ready(image, images):
    err = None
    for _ in range(90):
        try:
            i = inspect(); assert i["Image"] == image and i["State"]["Status"] == "running" and i["RestartCount"] == 0
            assert i["HostConfig"]["PortBindings"] == PORTS and sorted(m["Destination"] for m in i["Mounts"]) == MOUNTS
            call("/healthz"); now = models()
            assert {m for m in now if not m.startswith("gpt-image-")} == want, "chat models differ"
            assert ("gpt-image-2" in now) == images, "image models"
            assert plugins() == PLUGINS; return i
        except Exception as e: err = repr(e)[:200]; time.sleep(1)
    raise RuntimeError("readiness: " + str(err))
def smoke():
    for m in ("claude-haiku-5-5", "gpt-6-luna"):
        r = call("/v1/responses", {"model": m, "input": "Reply only OK.", "stream": False, "reasoning": {"effort": "low"}, "max_output_tokens": 128})
        assert r.get("status") == "completed", m; print("PASS inference", m, flush=True)
    r = call("/v1/images/generations", {"model": "gpt-image-2", "prompt": "a blue circle on white", "size": "1024x1024", "quality": "low"})
    assert base64.b64decode(r["data"][0]["b64_json"])[:4] == b"\x89PNG"; print("PASS image", flush=True)

old = COMPOSE.read_bytes(); t = old.decode()
for a, b in (("image: " + OLD_TAG + "\n", "image: " + NEW_TAG + "\n"), ("COMMIT: " + OLD_COMMIT, "COMMIT: " + NEW_COMMIT)):
    assert t.count(a) == 1, a; t = t.replace(a, b)
new = re.sub(r'(?m)^(        BUILD_DATE: ).*$', lambda m: m[1] + '"' + BUILD_DATE + '"', t).encode()
info = inspect(); PORTS = info["HostConfig"]["PortBindings"]; MOUNTS = sorted(m["Destination"] for m in info["Mounts"])
PLUGINS = plugins(); want = models()
assert not RESULT.exists() and not BACKUP.exists(), "already ran"
assert info["Image"] == OLD_IMAGE and not any(m.startswith("gpt-image-") for m in want)
img = json.loads(out("docker", "image", "inspect", NEW_TAG))[0]
assert img["Id"] == NEW_IMAGE and img["Config"]["Labels"]["org.opencontainers.image.revision"] == NEW_COMMIT
assert out("git", "-C", str(ROOT / "core"), "status", "--porcelain") == "" and out("git", "-C", str(ROOT / "core"), "rev-parse", "HEAD") == OLD_COMMIT
print("PASS preflight, chat models", len(want), flush=True)
if "--check" in sys.argv: raise SystemExit(0)

time.sleep(15); changed = False
try:
    BACKUP.mkdir(mode=0o700); atomic(BACKUP / COMPOSE.name, old, 0o600)
    changed = True; atomic(COMPOSE, new, 0o644); recreate(); i = ready(NEW_IMAGE, True); print("PASS new proxy ready", flush=True)
    smoke()
    subprocess.run(["git", "-C", str(ROOT / "core"), "merge", "--ff-only", "-q", NEW_COMMIT], check=True)
    result = {"status": "success", "started_at": i["State"]["StartedAt"]}
except Exception as e:
    print("ROLLOUT_FAILED", repr(e)[:500].replace(KEY, "<key>"), flush=True); result = {"status": "rolled_back", "error": type(e).__name__}
    try:
        if changed: atomic(COMPOSE, old, 0o644); recreate(); ready(OLD_IMAGE, False)
    except Exception as e2: result["status"] = "rollback_failed"; print("ROLLBACK_FAILED", repr(e2)[:300], flush=True)
if result["status"] == "success":
    r = subprocess.run([sys.executable, str(ROOT / "scripts/sync-codex-model-catalog.py")], capture_output=True, text=True)
    (LOGS / "catalog-sync-images.log").write_text(r.stdout + r.stderr); result["catalog_sync"] = "ok" if r.returncode == 0 else "failed"
result["finished_at"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
atomic(RESULT, (json.dumps(result, indent=2) + "\n").encode(), 0o600); print("DONE", result, flush=True)
