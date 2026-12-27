#!/usr/bin/env python3
"""Verify the prepared image using private copies; never activate production."""

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
import uuid


ROOT = Path(__file__).resolve().parents[3]
LOGS = Path(__file__).resolve().parent
CANDIDATE = ROOT / "runtime/candidates/v8.1.39-upgrade"
RUNTIME = ROOT / "runtime"
BASELINE = json.loads((LOGS / "production-baseline.json").read_text())
API_KEY = (RUNTIME / "api-key.txt").read_text().strip()
MANAGEMENT_KEY = (RUNTIME / "management-key.txt").read_text().strip()
NAME = "cliproxyapi-iso-v8139-" + uuid.uuid4().hex[:8]
IMAGE = "cliproxyapi-local:v8.1.39-candidate"
RESULTS = []
PORT = None


def docker(*args):
    return subprocess.check_output(["docker", *args], text=True).strip()


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def check(name, condition, detail=""):
    RESULTS.append({"name": name, "passed": bool(condition), "detail": detail})
    print(f"{'PASS' if condition else 'FAIL'} {name} {detail}", flush=True)
    if not condition:
        raise AssertionError(name + ": " + str(detail))


def call(path, body=None, *, management=False, auth=True, port=None, method=None):
    key = MANAGEMENT_KEY if management else API_KEY
    headers = {"Content-Type": "application/json"}
    if auth:
        headers["Authorization"] = "Bearer " + key
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(
        f"http://127.0.0.1:{port or PORT}{path}", data, headers, method=method
    )
    try:
        with urllib.request.urlopen(request, timeout=180) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as error:
        return error.code, error.read()


def ready():
    global PORT
    PORT = int(docker("port", NAME, "8317/tcp").split(":")[-1])
    deadline = time.monotonic() + 45
    while time.monotonic() < deadline:
        try:
            status, raw = call("/v1/models")
            if status == 200 and json.loads(raw).get("data"):
                return
        except (OSError, ValueError):
            pass
        time.sleep(0.25)
    raise AssertionError("candidate did not become ready")


def response(payload):
    status, raw = call("/v1/responses", payload)
    check("HTTP response " + payload["model"], status == 200, str(status))
    if payload.get("stream"):
        events = []
        for line in raw.decode().splitlines():
            if line.startswith("data:") and line[5:].strip() != "[DONE]":
                events.append(json.loads(line[5:]))
        completed = [e["response"] for e in events if e.get("type") == "response.completed"]
        check("SSE completion " + payload["model"], len(completed) == 1)
        check("SSE error-free " + payload["model"], not any(e.get("type") in {"error", "response.failed"} for e in events))
        result = completed[0]
    else:
        result = json.loads(raw)
    check("completed " + payload["model"], result.get("status") == "completed")
    return result


def text(result):
    return "".join(
        part.get("text", "")
        for item in result.get("output", [])
        for part in item.get("content", [])
        if part.get("type") == "output_text"
    )


def production_unchanged():
    info = json.loads(docker("inspect", "cliproxyapi-local"))[0]
    check("production container unchanged", info["Id"] == BASELINE["container_id"] and info["State"]["StartedAt"] == BASELINE["started_at"])
    check("production image remains v8.1.27", info["Image"] == BASELINE["image_id"] and info["Config"]["Image"] == BASELINE["image_name"])
    check("production mounts and ports unchanged", info["Mounts"] == BASELINE["mounts"] and info["HostConfig"]["PortBindings"] == BASELINE["ports"])
    check("production files unchanged", all(digest(ROOT / name) == expected for name, expected in BASELINE["files"].items()))
    status, _ = call("/healthz", port=8317, auth=False)
    check("production healthy", status == 200)


work = Path(tempfile.mkdtemp(prefix="isolated-", dir=CANDIDATE))
work.chmod(0o700)
started = False
try:
    shutil.copy2(RUNTIME / "config.yaml", work / "config.yaml")
    (work / "config.yaml").chmod(0o600)
    shutil.copytree(RUNTIME / "auth", work / "auth")
    # Copy running SQLite databases through SQLite's backup API, including WAL data.
    for database in (RUNTIME / "auth").rglob("*.db"):
        with database.open("rb") as probe:
            if probe.read(16) != b"SQLite format 3\x00":
                continue  # The core also stores bbolt databases with a .db suffix.
        copied = work / "auth" / database.relative_to(RUNTIME / "auth")
        snapshot = copied.with_name(copied.name + ".snapshot")
        with sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True) as source:
            with sqlite3.connect(snapshot) as destination:
                source.backup(destination)
        for suffix in ["-wal", "-shm"]:
            copied.with_name(copied.name + suffix).unlink(missing_ok=True)
        snapshot.replace(copied)
    # Isolated copies never refresh: removing refresh tokens prevents the
    # candidate from rotating credentials that production still uses.
    for credential in (work / "auth").glob("*.json"):
        data = json.loads(credential.read_text())
        data.pop("refresh_token", None)
        credential.write_text(json.dumps(data, indent=2))
    for path in (work / "auth").rglob("*"):
        path.chmod(0o700 if path.is_dir() else 0o600)
    for folder in ["logs", "plugins", "static"]:
        (work / folder).mkdir()
    shutil.rmtree(work / "plugins")
    shutil.copytree(RUNTIME / "plugins", work / "plugins")
    shutil.copy2(CANDIDATE / "static/management.html", work / "static/management.html")
    original_config = digest(work / "config.yaml")
    original_lines = (work / "config.yaml").read_text().splitlines()
    args = ["run", "--pull=never", "-d", "--name", NAME, "--env", "TZ=Europe/Warsaw",
            "--env", "MANAGEMENT_STATIC_PATH=/CLIProxyAPI/static/management.html",
            "--publish", "127.0.0.1::8317"]
    for source, target, readonly in [
        ("config.yaml", "/CLIProxyAPI/config.yaml", False),
        ("auth", "/root/.cli-proxy-api", False),
        ("logs", "/CLIProxyAPI/logs", False),
        ("plugins", "/CLIProxyAPI/plugins", True),
        ("static", "/CLIProxyAPI/static", True),
    ]:
        args += ["--mount", f"type=bind,src={work / source},dst={target}" + (",readonly" if readonly else "")]
    docker(*args, IMAGE)
    started = True
    ready()
    check("isolated readiness", True, NAME)
    startup = subprocess.run(["docker", "logs", NAME], capture_output=True, text=True)
    affinity = [l for l in (startup.stdout + startup.stderr).splitlines() if "session-affinity: persistence enabled" in l]
    check("session-affinity state from production loads", bool(affinity) and "loaded=" in affinity[0], affinity[0].split("|")[-1].strip() if affinity else "missing")
    for path in ["/healthz", "/", "/management.html"]:
        status, raw = call(path, auth=False)
        check(path, status == 200)
        if path == "/management.html":
            check("served panel digest", hashlib.sha256(raw).hexdigest() == digest(CANDIDATE / "static/management.html"))
    for path, management in [("/v1/models", False), ("/v8/management/config", True)]:
        status, _ = call(path, management=management, auth=False)
        check("reject missing auth " + path, status == 401)
    status, raw = call("/v1/models")
    models = sorted(m["id"] for m in json.loads(raw)["data"])
    check("model inventory", status == 200 and models == BASELINE["models"] and len(set(models)) == len(models), f"{len(models)} models")
    status, raw = call("/v8/management/plugins", management=True)
    plugins = json.loads(raw)["plugins"]
    expected = {"claude-responses-replay": False, "codex-token-usage": True, "cpa-apply-patch": True}
    check("plugin availability", status == 200 and {p["id"]: p["effective_enabled"] for p in plugins} == expected and not any(p.get("load_error") for p in plugins))
    status, raw = call("/v8/management/credentials", management=True)
    credentials = json.loads(raw)["files"]
    check("OAuth credentials", status == 200 and {f["provider"] for f in credentials} == {"codex", "claude"} and all(not f.get("disabled") for f in credentials))

    for model, stream in [("claude-haiku-5-5", False), ("claude-sonnet-5-5", True), ("gpt-6-luna", True), ("gpt-6.1-sol", False)]:
        result = response({"model": model, "input": "Reply only OK.", "stream": stream,
                           "reasoning": {"effort": "low"}, "max_output_tokens": 256})
        check("model text " + model, "OK" in text(result))

    # Verify signed reasoning and a real two-turn tool loop through Responses.
    history = [{"role": "user", "content": "Think step by step and work out how many primes lie strictly between 100 and 200. Then call save_result with that count exactly once. Do not answer before using the tool."}]
    settings = {"model": "claude-opus-5-5", "stream": False, "store": False,
                "reasoning": {"effort": "high", "summary": "auto"}, "include": ["reasoning.encrypted_content"],
                "max_output_tokens": 4096, "prompt_cache_key": "upgrade-v8139-" + uuid.uuid4().hex,
                "tools": [{"type": "function", "name": "save_result", "description": "Save a computed integer.",
                           "parameters": {"type": "object", "properties": {"value": {"type": "integer"}}, "required": ["value"], "additionalProperties": False}}]}
    for attempt in range(3):
        first = response({**settings, "input": history})
        if any(item.get("type") == "reasoning" and item.get("encrypted_content") for item in first["output"]):
            break
        print(f"INFO adaptive thinking omitted on attempt {attempt + 1}; output types=" + str([item.get("type") for item in first["output"]]), flush=True)
        settings["prompt_cache_key"] = "upgrade-v8139-" + uuid.uuid4().hex
    calls = [item for item in first["output"] if item.get("type") == "function_call"]
    check("Claude function call", bool(calls) and calls[0]["name"] == "save_result" and json.loads(calls[0]["arguments"])["value"] == 21)
    check("Claude signed reasoning", any(item.get("type") == "reasoning" and item.get("encrypted_content") for item in first["output"]))
    second = response({**settings, "input": history + first["output"] + [
        {"type": "function_call_output", "call_id": calls[0]["call_id"], "output": "Saved successfully. Reply only SAVED."}]})
    check("Claude tool continuation", bool(text(second)))

    # The custom tool is emitted to the client; this verifier never executes a patch.
    patch = response({"model": "claude-sonnet-5-5", "stream": True,
                      "input": "Call apply_patch once to add upgrade_probe.txt containing exactly OK. Do not use any other tool.",
                      "max_output_tokens": 1024,
                      "tools": [{"type": "custom", "name": "apply_patch", "description": "Apply a patch. Input must be a patch starting with *** Begin Patch and ending with *** End Patch."}]})
    patch_calls = [item for item in patch["output"] if item.get("type") == "custom_tool_call" and item.get("name") == "apply_patch"]
    check("native apply_patch bridge", bool(patch_calls) and "*** Begin Patch" in patch_calls[0].get("input", ""))

    env = os.environ.copy()
    env.update(PORT=str(PORT), K=API_KEY, MODEL="claude-opus-5-5", UPGRADE_REPLAY_STATE=str(work / "replay-state.json"))
    with (LOGS / "websearch-live.log").open("w") as log:
        result = subprocess.run(["python3", str(LOGS / "websearch_restart_probe.py")], env=env, stdout=log, stderr=subprocess.STDOUT)
    check("web search replay in Codex history", result.returncode == 0)

    with (LOGS / "websocket-live.log").open("w") as log:
        result = subprocess.run(["docker", "run", "--rm", "--network", "container:" + NAME,
            "-v", str(CANDIDATE / "core") + ":/workspace:ro",
            "-v", str(LOGS / "websocket_probe.go") + ":/checks/websocket_probe.go:ro",
            "-v", str(RUNTIME / "api-key.txt") + ":/api-key:ro",
            "-v", "proxy-ai-go-mod-cache:/go/pkg/mod", "-v", "proxy-ai-go-build-cache:/root/.cache/go-build",
            "-w", "/workspace", "golang:1.26-bookworm", "go", "run", "-buildvcs=false", "/checks/websocket_probe.go"], stdout=log, stderr=subprocess.STDOUT)
    check("real Codex WebSocket two-turn session", result.returncode == 0)

    # Local panel extensions call these management routes on the candidate core.
    # An unknown auth returns the handler's JSON 404; a missing route has no body.
    status, raw_clear = call("/v0/management/codex-autoban/clear", {"auth_index": "missing-auth-index"}, management=True)
    check("panel clear-block route exists", status == 404 and b"auth not found" in raw_clear, f"{status} {raw_clear[:80]!r}")
    status, raw = call("/v8/management/models/accounts", management=True)
    accounts = json.loads(raw).get("accounts", []) if status == 200 else []
    # An account already failing in production (revoked refresh token) may fail
    # identically here; any other discovery error is a candidate regression.
    _, raw_prod = call("/v8/management/models/accounts", management=True, port=8317)
    prod_errors = {a.get("auth_index"): a.get("error") for a in json.loads(raw_prod).get("accounts", [])}
    check("account model discovery", status == 200 and len(accounts) == 3 and all(a.get("models") and (not a.get("error") or a.get("error") == prod_errors.get(a.get("auth_index"))) for a in accounts),
          str([(a.get("provider"), len(a.get("models") or []), a.get("error"), "prod:" + str(prod_errors.get(a.get("auth_index")))) for a in accounts]))
    # v8.1 persists a generated server.server-id once; nothing else may change.
    added = [line for line in (work / "config.yaml").read_text().splitlines() if line not in original_lines]
    removed = [line for line in original_lines if line not in (work / "config.yaml").read_text().splitlines()]
    check("candidate config only gains server-id", not removed and len(added) <= 1 and all(l.strip().startswith("server-id: ") for l in added), str(added))
    docker("stop", "--time", "30", NAME)
    state_root = work / "auth/.cliproxy-state"
    path = state_root / "session-affinity.state"
    check("persisted session-affinity.state", path.is_file() and path.stat().st_size > 0)
    # The default local bbolt KV backend stores web search results directly;
    # the JSON state-file fallback is only used when the KV backend is disabled.
    path = work / "auth/kv.db"
    check("persistent local KV database", path.is_file() and path.stat().st_size > 0)
    docker("start", NAME)
    ready()
    status, raw = call("/v1/models")
    check("catalog survives candidate restart", status == 200 and sorted(m["id"] for m in json.loads(raw)["data"]) == models)
    replay = json.loads((work / "replay-state.json").read_text())
    restored = response({"model": replay["model"], "input": replay["history"], "tools": replay["tools"],
        "stream": True, "store": False, "prompt_cache_key": replay["session"],
        "reasoning": {"effort": "high", "summary": "auto"}, "include": ["reasoning.encrypted_content"]})
    count = re.search(r"RESULTS=(\d+)", text(restored))
    check("search results survive candidate restart", bool(count) and int(count.group(1)) == replay["expected_count"] and not any(item.get("type") == "web_search_call" for item in restored["output"]))
    result = response({"model": "claude-haiku-5-5", "input": "Reply only OK.", "max_output_tokens": 64})
    check("inference after candidate restart", "OK" in text(result))
    info = json.loads(docker("inspect", NAME))[0]
    check("no candidate crash restarts", info["RestartCount"] == 0)
    production_unchanged()
except Exception as error:
    if not any(not result["passed"] for result in RESULTS):
        RESULTS.append({"name": "isolated run", "passed": False, "detail": type(error).__name__})
    raise
finally:
    if started:
        log_result = subprocess.run(["docker", "logs", NAME], capture_output=True, text=True)
        (LOGS / "isolated-container.log").write_text(log_result.stdout + log_result.stderr)
        subprocess.run(["docker", "rm", "-f", NAME], check=True, stdout=subprocess.DEVNULL)
    shutil.rmtree(work)
    (LOGS / "isolated-results.json").write_text(json.dumps(RESULTS, indent=2) + "\n")
    print(f"SUMMARY passed={sum(r['passed'] for r in RESULTS)} failed={sum(not r['passed'] for r in RESULTS)}", flush=True)
