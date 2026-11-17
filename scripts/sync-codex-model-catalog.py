#!/usr/bin/env python3
"""Refresh Codex metadata from the gateway, retaining explicit client tools."""

import argparse
import datetime
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import sys
import time
import urllib.error
import urllib.parse
import urllib.request


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / "runtime/model-catalog/codex-models.json"
PROBE_VERSION = "codex-apply-patch-shell-web-mcp-v1"


def fingerprint(model, version):
    raw = json.dumps([model, version, PROBE_VERSION], sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()


def request_json(url, key_file, method="GET"):
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            return None
    request = urllib.request.Request(url, data=b"{}" if method == "POST" else None,
        headers={"Authorization": "Bearer " + key_file.read_text().strip(), "Content-Type": "application/json"}, method=method)
    try:
        with urllib.request.build_opener(NoRedirect).open(request, timeout=30) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        code = error.code
        error.close()
        raise RuntimeError(f"Proxy HTTP {code}") from None


def refresh_accounts(args):
    parsed = urllib.parse.urlsplit(args.base_url)
    endpoint = f"{parsed.scheme}://{parsed.netloc}/v8/management/models/accounts"
    print("Refreshing account models and parameters…", flush=True)
    try:
        status = request_json(endpoint + "/refresh", args.management_key_file, "POST")
    except RuntimeError as error:
        if str(error) == "Proxy HTTP 404":
            print("This proxy build has no account discovery endpoint; using its current catalog.", flush=True)
            return None
        raise
    deadline = time.monotonic() + args.sync_timeout
    while status.get("running"):
        if time.monotonic() >= deadline:
            raise RuntimeError("Account sync is still running; local catalog left unchanged")
        time.sleep(1)
        status = request_json(endpoint, args.management_key_file)
    if not status.get("enabled"):
        raise RuntimeError("Enable routing.account-model-discovery.enabled first")
    for account in status.get("accounts", []):
        if account.get("error"):
            print(f"Discovery warning for {account.get('provider')}: {account['error']}", flush=True)
        for model in account.get("models", []):
            check = model.get("pending_verification") or model.get("verification", {})
            if check.get("status") in {"failed", "deferred"}:
                print(f"Model warning for {model.get('id')}: {check['status']} — {check.get('error', '')}", flush=True)
    return status


def verify_models(args, catalog, changed):
    print("Testing changed models with Codex: " + ", ".join(m["slug"] for m in changed), flush=True)
    with tempfile.TemporaryDirectory(prefix="codex-catalog-check-") as directory:
        candidate = Path(directory) / "models.json"
        candidate.write_text(json.dumps(catalog))
        command = [sys.executable, str(ROOT / "scripts/test-codex-proxy-integration.py"),
            "--catalog", str(candidate), "--base-url", args.base_url,
            "--api-key-file", str(args.api_key_file), "--web-search", "--mcp",
            "--models", *[m["slug"] for m in changed]]
        process = subprocess.run(command, capture_output=True, text=True, timeout=max(240, len(changed) * 200))
        print(process.stdout, end="", flush=True)
        if process.returncode:
            raise RuntimeError("Codex compatibility test failed; local catalog left unchanged. See test logs above")
        logs = next((line[5:] for line in process.stdout.splitlines() if line.startswith("LOGS=")), None)
        if not logs:
            raise RuntimeError("Missing Codex test evidence")
        path = Path(logs) / "results.json"
        report = json.loads(path.read_text())
        if report.get("passed") != len(changed) or report.get("total") != len(changed):
            raise RuntimeError("Incomplete Codex test evidence")
        return str(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--base-url", default="http://127.0.0.1:8317/v1")
    parser.add_argument("--api-key-file", type=Path, default=ROOT / "runtime/api-key.txt")
    parser.add_argument("--management-key-file", type=Path, default=ROOT / "runtime/management-key.txt")
    parser.add_argument("--sync-timeout", type=int, default=900)
    parser.add_argument("--skip-account-refresh", action="store_true")
    args = parser.parse_args()
    parsed = urllib.parse.urlsplit(args.base_url)
    if parsed.scheme not in {"http", "https"} or parsed.hostname not in {"127.0.0.1", "localhost", "::1"} or parsed.username or parsed.password:
        parser.error("The proxy must be a loopback HTTP(S) URL")
    args.output.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with args.output.with_suffix(".lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit("Another catalog sync is already running") from None
        synchronize(args)


def synchronize(args):
    version = subprocess.check_output(["codex", "--version"], text=True).strip()
    match = re.search(r"\d+\.\d+\.\d+", version)
    if not match:
        raise RuntimeError("Cannot determine Codex client version")
    account_status = None if args.skip_account_refresh else refresh_accounts(args)
    catalog = request_json(args.base_url.rstrip("/") + "/models?client_version=" + match.group(), args.api_key_file)
    models = catalog.get("models")
    if not isinstance(models, list) or not models:
        raise RuntimeError("Gateway did not return a Codex model catalog")
    slugs = [model.get("slug") for model in models]
    if not all(isinstance(slug, str) and slug.strip() for slug in slugs) or len(set(slugs)) != len(slugs):
        raise RuntimeError("Catalog contains empty or duplicate model IDs")
    visible = [model for model in models if model.get("visibility") == "list"]
    if not visible or any(model.get("apply_patch_tool_type") != "freeform" for model in visible):
        raise RuntimeError("Enable client.codex.enable-apply-patch before refreshing the catalog")
    # This CLI build omits explicit tools in Lite requests. Full Responses sends
    # native search, apply_patch and MCP schemas while retaining each tool_mode.
    patched = []
    for model in models:
        if model.get("use_responses_lite") is True:
            model["use_responses_lite"] = False
            patched.append(model["slug"])
    cache_path = args.output.with_suffix(".verified.json")
    cache = json.loads(cache_path.read_text()) if cache_path.exists() else {}
    changed = [model for model in visible if cache.get(model["slug"], {}).get("fingerprint") != fingerprint(model, version)]
    evidence = verify_models(args, catalog, changed) if changed else None
    checked_at = datetime.datetime.now(datetime.timezone.utc).isoformat()
    for model in changed:
        cache[model["slug"]] = {"fingerprint": fingerprint(model, version), "verified_at": checked_at,
            "scope": PROBE_VERSION, "client_version": version, "evidence": evidence}
    cache = {model["slug"]: cache[model["slug"]] for model in visible}
    args.output.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    data = json.dumps(catalog, ensure_ascii=False, separators=(",", ":")) + "\n"
    temporary = None
    try:
        with tempfile.NamedTemporaryFile("w", dir=args.output.parent, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, args.output)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    report = {
        "updated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "client_version": version,
        "visible_models": len(visible),
        "full_responses_overrides": patched,
        "output": str(args.output.resolve()),
        "verified_now": [model["slug"] for model in changed],
        "reused_verifications": len(visible) - len(changed),
        "evidence": evidence,
        "account_discovery": account_status,
    }
    args.output.with_suffix(".sync.json").write_text(json.dumps(report, indent=2) + "\n")
    cache_path.write_text(json.dumps(cache, indent=2) + "\n")
    print(json.dumps({k:v for k,v in report.items() if k != "account_discovery"}, ensure_ascii=False))
    print("Restart Codex to load changed model metadata.")
    return report


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as error:
        raise SystemExit(str(error)) from None
