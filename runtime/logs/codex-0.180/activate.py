#!/usr/bin/env python3
"""One-shot rollout of the Codex 0.180.0 discovery fix plus proxy and Codex client settings, with rollback.
Run with --check for a read-only preflight."""
import datetime, hashlib, json, os, re, subprocess, sys, time, tomllib, urllib.request
from pathlib import Path

ROOT = Path("/Users/taqie/code/proxy-ai"); RUNTIME = ROOT / "runtime"; LOGS = Path(__file__).resolve().parent
COMPOSE, CONFIG = RUNTIME / "docker-compose.yml", RUNTIME / "config.yaml"
CODEX = Path("/Users/taqie/.codex/config.toml"); CATALOG = RUNTIME / "model-catalog/codex-models.json"
BACKUP = RUNTIME / "backups/codex-0.180"; RESULT = LOGS / "activation-result.json"
KEY = (RUNTIME / "api-key.txt").read_text().strip(); ADMIN = (RUNTIME / "management-key.txt").read_text().strip()
OLD_TAG, NEW_TAG = "cliproxyapi-local:v8.1.39-candidate", "cliproxyapi-local:v8.1.39-codex-0.180"
ROLLBACK_TAG = "cliproxyapi-local:rollback-before-codex-0.180-20261227"
OLD_IMAGE = "sha256:47ea5a63066c7ff63feb35204c07a34d52306a478fe9802d9a0515364d98ca7e"
NEW_IMAGE = "sha256:eccc3bd25182123de232bc2899298c3d909c65f586c7a283a281aef64e8810ec"
OLD_COMMIT = "fcc31eccbda41c160e40c135bee16f1b117c0baa"
NEW_COMMIT, BUILD_DATE = (LOGS / "build-args.txt").read_text().split()
UA = "codex-tui/0.180.0 (Mac OS 27.2.1; arm64) iTerm.app/3.6.11 (codex-tui; 0.180.0)"

def out(*a): return subprocess.check_output(a, text=True).strip()
def inspect(): return json.loads(out("docker", "inspect", "cliproxyapi-local"))[0]
def atomic(path, data, mode):
    tmp = path.with_name(path.name + ".activate-tmp")
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode), "wb") as f:
        f.write(data); f.flush(); os.fsync(f.fileno())
    os.replace(tmp, path)
def call(path, body=None, admin=False, method=None):
    r = urllib.request.Request("http://127.0.0.1:8317" + path, None if body is None else json.dumps(body).encode(),
        {"Authorization": "Bearer " + (ADMIN if admin else KEY), "Content-Type": "application/json"}, method=method)
    with urllib.request.urlopen(r, timeout=120) as res:
        raw = res.read(); return json.loads(raw) if "json" in res.headers.get("Content-Type", "") else raw
def once(text, old, new):
    assert text.count(old) == 1, "anchor " + old.strip()[:40]
    return text.replace(old, new)
def models(): return sorted(m["id"] for m in call("/v1/models")["data"])
def codex_auth():
    return [c for c in call("/v0/management/auth-files", admin=True)["files"] if c.get("provider") == "codex"]
def set_websockets(value):
    for c in codex_auth():
        call("/v0/management/auth-files/fields", {"name": c["name"], "websockets": value}, admin=True, method="PATCH")

old_compose, old_config, old_codex = COMPOSE.read_bytes(), CONFIG.read_bytes(), CODEX.read_bytes()
def new_compose():
    t = once(old_compose.decode(), "image: " + OLD_TAG, "image: " + NEW_TAG)
    t = once(t, "COMMIT: " + OLD_COMMIT, "COMMIT: " + NEW_COMMIT)
    return re.sub(r'(?m)^(        BUILD_DATE: ).*$', lambda m: m[1] + '"' + BUILD_DATE + '"', t).encode()
def new_config():
    t = once(old_config.decode(), "  providers:\n", "  providers:\n    codex:\n      header-defaults:\n        user-agent: \"" + UA + "\"\n")
    return once(t, "\nupstream:\n", "\nupstream:\n  codex:\n    upstream-request-compression: true\n    orphan-delegation-compatibility: true\n").encode()
def new_codex():
    t = CODEX.read_text()
    i = t.index("[model_providers.proxy_ai]"); a = t.index("[model_providers.proxy_ai.auth]", i)
    j = a + re.search(r"(?m)^\[", t[a + 1:]).start() + 1
    provider = ('[model_providers.proxy_ai]\nname = "OpenAI"\nbase_url = "http://127.0.0.1:8317/v1"\nwire_api = "responses"\n'
        'requires_openai_auth = true\nsupports_websockets = true\nsupports_standalone_web_search = true\n'
        'http_headers = { "X-Api-Key" = ' + json.dumps(KEY) + ' }\n\n')
    n = t[:i] + provider + t[j:]
    n = once(n, "# The token stays in its existing private file, outside this configuration.\n", "")
    n = once(n, 'model_provider = "proxy_ai"\n', 'model_provider = "proxy_ai"\nexperimental_realtime_webrtc_call_base_url = "http://127.0.0.1:8317/v1"\nexperimental_realtime_ws_base_url = "http://127.0.0.1:8317/v1"\n')
    before, after = tomllib.loads(t), tomllib.loads(n)
    assert after.pop("experimental_realtime_webrtc_call_base_url") and after.pop("experimental_realtime_ws_base_url")
    assert after["model_providers"].pop("proxy_ai")["requires_openai_auth"] and before["model_providers"].pop("proxy_ai")
    assert before == after, "unrelated Codex settings changed"
    return n.encode()
def recreate():
    subprocess.run(["docker", "compose", "-p", "cliproxyapi", "-f", str(COMPOSE), "up", "-d", "--no-build", "--force-recreate"], check=True)
def ready(image, want):
    err = None
    for _ in range(90):
        try:
            i = inspect(); assert i["Image"] == image and i["State"]["Status"] == "running" and i["RestartCount"] == 0
            assert i["HostConfig"]["PortBindings"] == PORTS and sorted(m["Destination"] for m in i["Mounts"]) == MOUNTS
            call("/healthz"); assert models() == want
            p = {x["id"]: x["effective_enabled"] for x in call("/v8/management/plugins", admin=True)["plugins"]}
            assert p == PLUGINS; return i
        except Exception as e: err = repr(e)[:200]; time.sleep(1)
    raise RuntimeError("readiness: " + str(err))
def smoke():
    for m in ("claude-haiku-5-5", "gpt-6-luna"):
        r = call("/v1/responses", {"model": m, "input": "Reply only OK.", "stream": False, "reasoning": {"effort": "low"}, "max_output_tokens": 128})
        assert r.get("status") == "completed", m; print("PASS inference", m, flush=True)
def persistent():
    call("/v8/management/models/accounts/refresh", {}, admin=True)
    for _ in range(240):
        if not call("/v8/management/models/accounts", admin=True).get("running"): break
        time.sleep(1)
    m = {x["slug"]: x for x in call("/v1/models?client_version=0.180.0")["models"]}["gpt-6.3-astra"]
    levels = [e["effort"] for e in m["supported_reasoning_levels"]]
    print("gpt-6.3-astra levels", levels, m["input_modalities"], flush=True)
    assert "persistent" in levels
def client(model):
    r = subprocess.run(["codex", "exec", "--ephemeral", "--skip-git-repo-check", "-C", "/private/tmp", "-c", 'model="%s"' % model,
        "-c", 'model_reasoning_effort="low"', "Reply only OK."], capture_output=True, text=True, timeout=180, stdin=subprocess.DEVNULL)
    assert r.returncode == 0 and "OK" in r.stdout, model + " " + r.stderr[-400:].replace(KEY, "<key>")
    print("PASS codex client", model, flush=True)

info = inspect(); PORTS = info["HostConfig"]["PortBindings"]; MOUNTS = sorted(m["Destination"] for m in info["Mounts"])
PLUGINS = {x["id"]: x["effective_enabled"] for x in call("/v8/management/plugins", admin=True)["plugins"]}
want = models()
assert not RESULT.exists() and not BACKUP.exists(), "already ran"
assert info["Image"] == OLD_IMAGE
img = json.loads(out("docker", "image", "inspect", NEW_TAG))[0]
assert img["Id"] == NEW_IMAGE and img["Config"]["Labels"]["org.opencontainers.image.revision"] == NEW_COMMIT
assert out("git", "-C", str(ROOT / "core"), "status", "--porcelain") == "" and out("git", "-C", str(ROOT / "core"), "rev-parse", "HEAD") == OLD_COMMIT
new_compose(), new_config(), new_codex(); assert len(codex_auth()) == 1
print("PASS preflight, models", len(want), flush=True)
if "--check" in sys.argv: raise SystemExit(0)

time.sleep(20)
result = {}; proxy_changed = codex_changed = False
try:
    BACKUP.mkdir(mode=0o700)
    for p, d in ((COMPOSE, old_compose), (CONFIG, old_config), (CODEX, CODEX.read_bytes()), (CATALOG, CATALOG.read_bytes())): atomic(BACKUP / p.name, d, 0o600)
    subprocess.run(["docker", "tag", OLD_IMAGE, ROLLBACK_TAG], check=True)
    proxy_changed = True
    atomic(COMPOSE, new_compose(), 0o644); atomic(CONFIG, new_config(), 0o600)
    recreate(); i = ready(NEW_IMAGE, want); print("PASS new proxy ready", flush=True)
    set_websockets(True); time.sleep(3); assert codex_auth()[0].get("websockets") is True
    persistent(); smoke()
    before = CODEX.read_bytes(); codex_changed = True; atomic(CODEX, new_codex(), 0o600)
    client("gpt-6-luna"); client("claude-haiku-5-5")
    subprocess.run(["git", "-C", str(ROOT / "core"), "merge", "--ff-only", "-q", NEW_COMMIT], check=True)
    result = {"status": "success", "started_at": i["State"]["StartedAt"]}
except Exception as e:
    print("ROLLOUT_FAILED", repr(e)[:600].replace(KEY, "<key>"), flush=True); result = {"status": "rolled_back", "error": type(e).__name__}
    try:
        if codex_changed: atomic(CODEX, before, 0o600)
        if proxy_changed:
            try: set_websockets(False)
            except Exception: print("websockets flag not reset", flush=True)
            atomic(COMPOSE, old_compose, 0o644); atomic(CONFIG, old_config, 0o600); recreate(); ready(OLD_IMAGE, want)
    except Exception as e2: result["status"] = "rollback_failed"; print("ROLLBACK_FAILED", repr(e2)[:300], flush=True)
if result["status"] == "success":
    r = subprocess.run([sys.executable, str(ROOT / "scripts/sync-codex-model-catalog.py")], capture_output=True, text=True)
    (LOGS / "catalog-sync.log").write_text(r.stdout + r.stderr); result["catalog_sync"] = "ok" if r.returncode == 0 else "failed"
result["finished_at"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
atomic(RESULT, (json.dumps(result, indent=2) + "\n").encode(), 0o600); print("DONE", result, flush=True)
