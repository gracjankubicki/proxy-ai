#!/usr/bin/env python3
"""Activate the user-approved account-discovery candidate with automatic rollback."""
import datetime
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[3]
RUNTIME = ROOT / "runtime"
LOGS = Path(__file__).resolve().parent
CANDIDATE = RUNTIME / "candidates/account-model-discovery"
MANIFEST = json.loads((CANDIDATE / "build-manifest.json").read_text())
BASELINE = json.loads((LOGS / "activation-baseline.json").read_text())
BEFORE = json.loads((CANDIDATE / "production-before.json").read_text())
RESULT = LOGS / "activation-result.json"
COMPOSE = RUNTIME / "docker-compose.yml"
API_KEY = (RUNTIME / "api-key.txt").read_text().strip()
ADMIN_KEY = (RUNTIME / "management-key.txt").read_text().strip()
BRANCH = "codex/runtime-account-discovery"
FILES = {
    RUNTIME / "config.yaml": CANDIDATE / "config.prepared.yaml",
    COMPOSE: CANDIDATE / "docker-compose.prepared.yml",
    RUNTIME / "static/management.html": CANDIDATE / "prepared/static/management.html",
    **{RUNTIME / "model-catalog" / name: CANDIDATE / "prepared/model-catalog" / name
       for name in ("codex-models.json", "codex-models.verified.json", "codex-models.sync.json")},
}


def command(*args):
    return subprocess.check_output(args, text=True).strip()


def inspect():
    return json.loads(command("docker", "inspect", "cliproxyapi-local"))[0]


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def atomic(path, data, mode=0o600):
    temp = path.with_name(path.name + ".discovery-activate-tmp")
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
    with os.fdopen(fd, "wb") as output:
        output.write(data)
        output.flush()
        os.fsync(output.fileno())
    os.replace(temp, path)


def call(path, body=None, admin=False):
    request = urllib.request.Request("http://127.0.0.1:8317" + path,
        data=None if body is None else json.dumps(body).encode(),
        headers={"Authorization": "Bearer " + (ADMIN_KEY if admin else API_KEY), "Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=90) as response:
        raw = response.read()
        return json.loads(raw) if "json" in response.headers.get("Content-Type", "") else raw


def recreate():
    subprocess.run(["docker", "compose", "-p", "cliproxyapi", "-f", str(COMPOSE),
                    "up", "-d", "--no-build", "--force-recreate", "cliproxyapi"], check=True)


def ready(image_id, discovery):
    for _ in range(180):
        try:
            info = inspect()
            assert info["Image"] == image_id and info["State"]["Status"] == "running", "image state"
            assert info["RestartCount"] == 0, "unexpected restart"
            assert sorted(info["Mounts"], key=lambda m: m["Destination"]) == sorted(BASELINE["mounts"], key=lambda m: m["Destination"]), "mounts"
            assert info["HostConfig"]["PortBindings"] == BASELINE["ports"], "ports"
            assert info["HostConfig"]["RestartPolicy"]["Name"] == "unless-stopped", "restart policy"
            call("/healthz")
            panel = call("/management.html")
            assert isinstance(panel, bytes) and hashlib.sha256(panel).hexdigest() == sha(RUNTIME / "static/management.html"), "panel"
            catalog = call("/v1/models?client_version=0.169.0")
            visible = [m for m in catalog["models"] if m.get("visibility") == "list"]
            assert len(visible) == (20 if discovery else 18), "visible models"
            if discovery:
                status = call("/v8/management/models/accounts", admin=True)
                assert status["enabled"] and not status["running"] and len(status["accounts"]) == 3, "discovery readiness"
                assert not any(a.get("error") for a in status["accounts"]), "account discovery errors"
                for model, context in (("gpt-6.2-sol", 500000), ("gpt-6.2-astra", 272000)):
                    entry = next(m for m in visible if m["slug"] == model)
                    assert entry["context_window"] == context and entry["max_context_window"] == 872000, "model limits"
                    assert entry["apply_patch_tool_type"] == "freeform" and not entry["use_responses_lite"], "model tools"
                for account in status["accounts"]:
                    for model in account["models"]:
                        if model["id"].startswith("gpt-6.2"):
                            assert account["provider"] == "codex" and model["verification"]["status"] == "passed", "model account verification"
            plugins = call("/v8/management/plugins", admin=True)["plugins"]
            assert {p["id"]: p["effective_enabled"] for p in plugins} == {
                "claude-responses-replay": False, "codex-token-usage": True, "cpa-apply-patch": True}, "plugin status"
            assert not any(p.get("load_error") for p in plugins), "plugin load errors"
            credentials = call("/v8/management/credentials", admin=True)["files"]
            assert len(credentials) == 3 and {c["provider"] for c in credentials} == {"codex", "claude"}, "credentials"
            assert all(not c.get("disabled") for c in credentials), "disabled credentials"
            return info, visible
        except Exception as error:
            last_error = type(error).__name__
            time.sleep(1)
    raise RuntimeError("Readiness failed: " + last_error)


def smoke():
    results = []
    for model in ("claude-haiku-5-5", "gpt-6.2-sol"):
        for stream in (False, True):
            response = call("/v1/responses", {"model": model, "input": "Reply only OK.",
                "stream": stream, "reasoning": {"effort": "low"}, "max_output_tokens": 128})
            if stream:
                completed = None
                for line in response.decode().splitlines():
                    if not line.startswith("data:") or line[5:].strip() == "[DONE]":
                        continue
                    event = json.loads(line[5:].strip())
                    if event.get("type") == "response.completed":
                        completed = event["response"]
                response = completed
            assert response and response.get("status") == "completed", "inference completion"
            text = "".join(part.get("text", "") for item in response.get("output", [])
                for part in item.get("content", []) if part.get("type") == "output_text")
            assert "OK" in text, "inference output"
            results.append({"model": model, "stream": stream, "passed": True})
            print("PASS production inference " + model + " stream=" + str(stream), flush=True)
    return results


def preflight():
    assert not RESULT.exists(), "Activation result already exists"
    assert command("git", "-C", str(ROOT / "core"), "status", "--porcelain") == "", "main source dirty"
    assert command("git", "-C", str(ROOT / "core"), "rev-parse", "HEAD") == BASELINE["source_commit"], "main source moved"
    source = CANDIDATE / "core"
    assert command("git", "-C", str(source), "status", "--porcelain") == "", "candidate source dirty"
    assert command("git", "-C", str(source), "rev-parse", "HEAD") == MANIFEST["commit"], "candidate commit"
    for relative, expected in MANIFEST["prepared_files"].items():
        assert sha(CANDIDATE / relative) == expected, relative
    for relative, expected in BEFORE["files"].items():
        assert sha(ROOT / relative) == expected, relative
    image = json.loads(command("docker", "image", "inspect", MANIFEST["image"]))[0]
    assert image["Id"] == MANIFEST["image_id"], "image identity"
    assert image["Config"]["Labels"]["org.opencontainers.image.revision"] == MANIFEST["commit"], "image revision"
    assert command("docker", "image", "inspect", MANIFEST["rollback_image"], "--format", "{{.Id}}") == BASELINE["image_id"], "rollback image"
    assert inspect()["Id"] == BASELINE["container_id"], "production changed"
    subprocess.run(["docker", "compose", "-p", "cliproxyapi", "-f", str(CANDIDATE / "docker-compose.prepared.yml"), "config", "--quiet"], check=True)
    print("PASS preflight: tested image, prepared files, unchanged production and rollback", flush=True)


def main():
    with (RUNTIME / ".activate-account-discovery.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        preflight()
        if "--preflight" in sys.argv:
            return
        timestamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        backup = RUNTIME / "backups" / ("account-model-discovery-" + timestamp)
        backup.mkdir(mode=0o700)
        previous = {}
        for target in FILES:
            if target.exists():
                relative = target.relative_to(RUNTIME)
                saved = backup / relative
                saved.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(target, saved)
                previous[target] = (saved.read_bytes(), stat.S_IMODE(saved.stat().st_mode))
            else:
                previous[target] = None
        (backup / "manifest.json").write_text(json.dumps({str(p.relative_to(RUNTIME)): None if content is None else hashlib.sha256(content[0]).hexdigest() for p, content in previous.items()}, indent=2) + "\n")
        changed = False
        source_changed = False
        stage = "backup"
        try:
            print("PASS backup: " + str(backup), flush=True)
            stage = "stop old production"
            changed = True
            subprocess.run(["docker", "stop", "--time", "30", "cliproxyapi-local"], check=True)
            stage = "install prepared files"
            for target, source in FILES.items():
                atomic(target, source.read_bytes(), 0o600 if target.name != "management.html" else 0o644)
            stage = "recreate production"
            recreate()
            stage = "production readiness"
            info, visible = ready(MANIFEST["image_id"], True)
            stage = "production inference"
            checks = smoke()
            stage = "Codex catalog synchronization"
            with (LOGS / "production-sync.log").open("w") as log:
                subprocess.run([sys.executable, str(ROOT / "scripts/sync-codex-model-catalog.py")],
                    cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, timeout=1200, check=True)
            sync = json.loads((RUNTIME / "model-catalog/codex-models.sync.json").read_text())
            assert sync["visible_models"] == 20, "synced catalog"
            stage = "source checkout"
            subprocess.run(["git", "-C", str(ROOT / "core"), "switch", "-c", BRANCH, MANIFEST["commit"]], check=True)
            source_changed = True
            stage = "final state"
            info, visible = ready(MANIFEST["image_id"], True)
            result = {"status": "success", "version": MANIFEST["version"], "commit": MANIFEST["commit"],
                "image_id": info["Image"], "container_id": info["Id"], "started_at": info["State"]["StartedAt"],
                "restart_count": info["RestartCount"], "visible_chat_models": len(visible), "accounts": 3,
                "smoke": checks, "codex_sync": {k: sync[k] for k in ("client_version", "visible_models", "verified_now", "reused_verifications")},
                "backup": str(backup), "rollback_image": MANIFEST["rollback_image"]}
            print("ROLLOUT_OK " + MANIFEST["version"], flush=True)
        except Exception as error:
            print("ROLLOUT_FAILED stage=" + stage + " error=" + type(error).__name__, flush=True)
            rollback_ok = True
            if changed:
                try:
                    for target, content in previous.items():
                        if content is None:
                            target.unlink(missing_ok=True)
                        else:
                            atomic(target, content[0], content[1])
                    recreate()
                    ready(BASELINE["image_id"], False)
                    if source_changed:
                        subprocess.run(["git", "-C", str(ROOT / "core"), "switch", BASELINE["source_branch"]], check=True)
                except Exception as rollback_error:
                    rollback_ok = False
                    print("ROLLBACK_FAILED " + type(rollback_error).__name__, flush=True)
            result = {"status": "rolled_back" if rollback_ok else "rollback_failed", "stage": stage, "error": type(error).__name__, "backup": str(backup)}
        result["finished_at"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
        atomic(RESULT, (json.dumps(result, indent=2) + "\n").encode())
        if result["status"] != "success":
            raise SystemExit(1)


if __name__ == "__main__":
    main()
