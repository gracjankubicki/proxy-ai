#!/usr/bin/env python3
"""One-shot activation (v8.1.39, core + panel) of the approved candidate, with automatic image rollback."""
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import time
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[3]
LOGS = Path(__file__).resolve().parent
RUNTIME = ROOT / "runtime"
CANDIDATE = RUNTIME / "candidates/v8.1.39-upgrade"
COMPOSE = RUNTIME / "docker-compose.yml"
BASELINE = json.loads((LOGS / "production-baseline.json").read_text())
MANIFEST = json.loads((CANDIDATE / "manifest.json").read_text())
METADATA = json.loads((CANDIDATE / "build-metadata.json").read_text())
KEY = (RUNTIME / "api-key.txt").read_text().strip()
ADMIN = (RUNTIME / "management-key.txt").read_text().strip()
RESULT = LOGS / "activation-result.json"
LOCK = RUNTIME / ".activate-v8.1.39.lock"
BRANCH = "codex/runtime-v8.1.39"
CONFIG = RUNTIME / "config.yaml"
PANEL = RUNTIME / "static/management.html"
ROLLBACK_IMAGE = "cliproxyapi-local:rollback-before-v8.1.39-20261227"


def command(*args):
    return subprocess.check_output(args, text=True).strip()


def inspect():
    return json.loads(command("docker", "inspect", "cliproxyapi-local"))[0]


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def atomic(path, data, mode=0o644):
    temporary = path.with_name(path.name + ".activate-tmp")
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
    with os.fdopen(fd, "wb") as output:
        output.write(data)
        output.flush()
        os.fsync(output.fileno())
    os.replace(temporary, path)


def call(path, body=None, admin=False):
    request = urllib.request.Request("http://127.0.0.1:8317" + path,
        None if body is None else json.dumps(body).encode(),
        {"Authorization": "Bearer " + (ADMIN if admin else KEY), "Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=120) as response:
        raw = response.read()
        return json.loads(raw) if "json" in response.headers.get("Content-Type", "") else raw


def ready(image_id):
    last_error = None
    for _ in range(60):
        try:
            info = inspect()
            assert info["Image"] == image_id and info["State"]["Status"] == "running"
            assert info["RestartCount"] == 0
            assert sorted(info["Mounts"], key=lambda m: m["Destination"]) == sorted(BASELINE["mounts"], key=lambda m: m["Destination"])
            assert info["HostConfig"]["PortBindings"] == BASELINE["ports"]
            assert info["HostConfig"]["RestartPolicy"]["Name"] == "unless-stopped"
            call("/healthz")
            call("/management.html")
            models = sorted(model["id"] for model in call("/v1/models")["data"])
            assert models == BASELINE["models"]
            plugins = call("/v8/management/plugins", admin=True)["plugins"]
            assert {p["id"]: p["effective_enabled"] for p in plugins} == {
                "claude-responses-replay": False, "codex-token-usage": True, "cpa-apply-patch": True}
            assert not any(p.get("load_error") for p in plugins)
            credentials = call("/v8/management/credentials", admin=True)["files"]
            assert {c["provider"] for c in credentials} == {"codex", "claude"}
            assert all(not c.get("disabled") for c in credentials)
            # v8.1 persists one generated server.server-id; nothing else may change.
            added = [l for l in CONFIG.read_text().splitlines() if l not in old_config_lines]
            removed = [l for l in old_config_lines if l not in CONFIG.read_text().splitlines()]
            assert not removed and len(added) <= 1 and all(l.strip().startswith("server-id: ") for l in added)
            return info, len(models)
        except Exception as error:
            last_error = type(error).__name__
            time.sleep(1)
    raise RuntimeError("readiness failed: " + str(last_error))


def recreate():
    subprocess.run(["docker", "compose", "-p", "cliproxyapi", "-f", str(COMPOSE),
                    "up", "-d", "--no-build", "--force-recreate"], check=True)


def smoke():
    for model in ["claude-haiku-5-5", "gpt-6-luna"]:
        response = call("/v1/responses", {"model": model, "input": "Reply only OK.",
            "stream": False, "reasoning": {"effort": "low"}, "max_output_tokens": 128})
        text = "".join(part.get("text", "") for item in response.get("output", [])
                       for part in item.get("content", []) if part.get("type") == "output_text")
        assert response.get("status") == "completed" and "OK" in text, model
        print("PASS production inference " + model, flush=True)


if RESULT.exists():
    raise SystemExit("Activation result already exists; refusing a repeated rollout")
LOCK.mkdir()
old_compose = COMPOSE.read_bytes()
old_panel = PANEL.read_bytes()
new_panel = (CANDIDATE / "static/management.html").read_bytes()
old_config = CONFIG.read_bytes()
old_config_lines = old_config.decode().splitlines()
old_branch = command("git", "-C", str(ROOT / "core"), "branch", "--show-current")
changed = False
source_changed = False
result = {}
try:
    assert command("git", "-C", str(ROOT / "core"), "status", "--porcelain") == ""
    assert command("git", "-C", str(ROOT / "core"), "rev-parse", "HEAD") == BASELINE.get("source_commit", MANIFEST["old_patch_commit"])
    source = CANDIDATE / "core"
    assert command("git", "-C", str(source), "status", "--porcelain") == ""
    assert command("git", "-C", str(source), "rev-parse", "HEAD") == MANIFEST["candidate_commit"]
    for relative, expected in MANIFEST["evidence_sha256"].items():
        assert sha(LOGS / relative) == expected, relative
    image = json.loads(command("docker", "image", "inspect", METADATA["image"]))[0]
    assert image["Id"] == MANIFEST["image_id"]
    assert image["Config"]["Labels"]["org.opencontainers.image.revision"] == MANIFEST["candidate_commit"]
    assert command("docker", "image", "inspect", BASELINE["image_name"], "--format", "{{.Id}}") == BASELINE["image_id"]
    assert command("docker", "image", "inspect", ROLLBACK_IMAGE, "--format", "{{.Id}}") == BASELINE["image_id"]
    current = inspect()
    assert current["Id"] == BASELINE["container_id"] and current["State"]["StartedAt"] == BASELINE["started_at"]
    for relative, expected in BASELINE["files"].items():
        assert sha(ROOT / relative) == expected, relative
    print("PASS candidate provenance and production baseline", flush=True)
    compose = old_compose.decode().replace("image: " + BASELINE["image_name"], "image: " + METADATA["image"])
    compose = compose.replace("VERSION: v8.1.27-account-discovery", "VERSION: " + METADATA["version"])
    assert "image: " + METADATA["image"] in compose and "VERSION: " + METADATA["version"] in compose
    compose = re.sub(r"(?m)^        COMMIT: .*$", "        COMMIT: " + METADATA["commit"], compose)
    compose = re.sub(r"(?m)^        BUILD_DATE: .*$", '        BUILD_DATE: "' + METADATA["build_date"] + '"', compose)
    subprocess.run(["git", "-C", str(ROOT / "core"), "switch", "-c", BRANCH, MANIFEST["candidate_commit"]], check=True)
    source_changed = True
    assert hashlib.sha256(new_panel).hexdigest() == MANIFEST["panel"]["sha256"]
    atomic(COMPOSE, compose.encode())
    changed = True
    atomic(PANEL, new_panel)
    subprocess.run(["docker", "compose", "-p", "cliproxyapi", "-f", str(COMPOSE), "config", "--quiet"], check=True)
    recreate()
    info, count = ready(MANIFEST["image_id"])
    assert info["Id"] != BASELINE["container_id"]
    assert hashlib.sha256(call("/management.html")).hexdigest() == MANIFEST["panel"]["sha256"], "served panel"
    print("PASS served panel v1.29.9", flush=True)
    smoke()
    result = {"status": "success", "version": "v8.1.39", "commit": MANIFEST["candidate_commit"],
        "image_id": info["Image"], "container_id": info["Id"], "started_at": info["State"]["StartedAt"],
        "restart_count": info["RestartCount"], "model_count": count, "credentials": ["codex", "claude"]}
    print("ROLLOUT_OK v8.1.39", flush=True)
except Exception as error:
    print("ROLLOUT_FAILED " + type(error).__name__, flush=True)
    rollback_ok = True
    if changed:
        try:
            atomic(COMPOSE, old_compose)
            atomic(PANEL, old_panel)
            # v8.0.75 rejects unknown config keys; drop the v8.1 server-id again.
            atomic(CONFIG, old_config, 0o600)
            recreate()
            ready(BASELINE["image_id"])
        except Exception as rollback_error:
            rollback_ok = False
            print("ROLLBACK_FAILED " + type(rollback_error).__name__, flush=True)
    if source_changed:
        subprocess.run(["git", "-C", str(ROOT / "core"), "switch", old_branch], check=True)
    result = {"status": ("rolled_back" if changed else "failed_preflight") if rollback_ok else "rollback_failed", "error": type(error).__name__}
finally:
    result["finished_at"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
    atomic(RESULT, (json.dumps(result, indent=2) + "\n").encode(), 0o600)
    LOCK.rmdir()
raise SystemExit(0 if result["status"] == "success" else 1)
