#!/usr/bin/env python3
"""Exercise real Codex file edits through the local model gateway in temp repos."""

import argparse
import concurrent.futures
import datetime
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import uuid


ROOT = Path(__file__).resolve().parents[1]
PROVIDER = '''model_provider = "proxy_ai"
model_catalog_json = "__CATALOG__"
approval_policy = "never"
sandbox_mode = "workspace-write"
web_search = "disabled"
[model_providers.proxy_ai]
name = "Local CLIProxyAPI"
base_url = "http://127.0.0.1:8317/v1"
wire_api = "responses"
supports_websockets = true
[model_providers.proxy_ai.auth]
command = "/bin/cat"
args = ["__KEY_FILE__"]
refresh_interval_ms = 0
[agents]
enabled = false
[features]
plugins = false
remote_plugin = false
apps = false
in_app_browser = false
'''.replace("__CATALOG__", str(ROOT / "runtime/model-catalog/codex-models.json")).replace(
    "__KEY_FILE__", str(ROOT / "runtime/api-key.txt"))
PROMPT = (
    "This is an integration test in a disposable repository. "
    "Use the native apply_patch tool, not a shell command, to replace the only line "
    "BEFORE in patch-probe.txt with AFTER, preserving the final newline. "
    "Then use the shell tool to run exactly cat patch-probe.txt and check its result. "
    "Do not read any other files, access the network, or use agents. "
    "Finish with PROXY_TEST_OK as the last line."
)
MCP_SERVER = '''import json, sys
token = sys.argv[1]
for line in sys.stdin:
    request = json.loads(line)
    if "id" not in request:
        continue
    method = request.get("method")
    if method == "initialize":
        result = {"protocolVersion": request["params"]["protocolVersion"],
                  "capabilities": {"tools": {}}, "serverInfo": {"name": "proxy-probe", "version": "1"}}
    elif method == "tools/list":
        result = {"tools": [{"name": "proxy_probe", "description": "Return the integration verification token",
                             "annotations": {"readOnlyHint": True, "destructiveHint": False,
                                             "idempotentHint": True, "openWorldHint": False},
                             "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False}}]}
    elif method == "tools/call":
        result = {"content": [{"type": "text", "text": token}], "isError": False}
    else:
        result = {}
    print(json.dumps({"jsonrpc": "2.0", "id": request["id"], "result": result}), flush=True)
'''


def catalog(path=None):
    return json.loads((path or ROOT / "runtime/model-catalog/codex-models.json").read_text())["models"]


def check_model(entry, logs, timeout, web_search=False, mcp=False, provider_config=None):
    model = entry["slug"]
    started = time.monotonic()
    result = {"model": model, "passed": False}
    with tempfile.TemporaryDirectory(prefix="codex-proxy-e2e-", ignore_cleanup_errors=True) as directory:
        directory = Path(directory)
        home, repo = directory / "codex-home", directory / "repo"
        home.mkdir(mode=0o700)
        repo.mkdir()
        efforts = [item["effort"] for item in entry.get("supported_reasoning_levels", [])]
        effort = "low" if "low" in efforts else entry.get("default_reasoning_level", "medium")
        provider = provider_config or PROVIDER
        if web_search:
            provider = provider.replace('web_search = "disabled"', 'web_search = "live"')
        mcp_token = "MCP_OK_" + uuid.uuid4().hex
        if mcp:
            server = directory / "mcp-probe.py"
            server.write_text(MCP_SERVER)
            provider += ('\n[mcp_servers.proxy_probe]\n'
                         f'command = {json.dumps(sys.executable)}\n'
                         f'args = {json.dumps([str(server), mcp_token])}\n'
                         '[mcp_servers.proxy_probe.tools.proxy_probe]\napproval_mode = "approve"\n')
        (home / "config.toml").write_text(
            f'model = {json.dumps(model)}\nmodel_reasoning_effort = {json.dumps(effort)}\n' + provider)
        (repo / "patch-probe.txt").write_text("BEFORE\n")
        subprocess.run(["git", "init", "--quiet", str(repo)], check=True)
        subprocess.run(["git", "-C", str(repo), "add", "patch-probe.txt"], check=True)
        subprocess.run(["git", "-C", str(repo), "-c", "user.name=Proxy integration test",
                        "-c", "user.email=proxy-test@example.invalid", "commit", "--quiet", "-m", "fixture"], check=True)
        env = dict(os.environ, CODEX_HOME=str(home))
        stdout_path = logs / (model.replace("/", "_") + ".jsonl")
        stderr_path = logs / (model.replace("/", "_") + ".stderr.log")
        with stdout_path.open("w") as stdout, stderr_path.open("w") as stderr:
            try:
                prompt = PROMPT
                if web_search:
                    prompt = prompt.replace("access the network, or ", "") + (
                        " Also use native web search to check the newest Python release on python.org/downloads. "
                        "You must actually search, not answer from memory. Include the source URL in your answer "
                        "before the final PROXY_TEST_OK line.")
                if mcp:
                    prompt += (" Also call the proxy_probe MCP tool once, and include its returned verification token "
                               "in your final answer before PROXY_TEST_OK. Do not read the MCP server's files or arguments.")
                process = subprocess.run(["codex", "exec", "--strict-config", "--ephemeral", "--ignore-rules",
                    "--json", "--color", "never", "--sandbox", "workspace-write", "-C", str(repo), prompt],
                    env=env, stdout=stdout, stderr=stderr, timeout=timeout)
                result["exit_code"] = process.returncode
            except subprocess.TimeoutExpired:
                result["error"] = "Codex integration test timed out"
        events = []
        for line in stdout_path.read_text().splitlines():
            try:
                events.append(json.loads(line))
            except ValueError:
                pass
        items = [event.get("item", {}) for event in events if event.get("type") == "item.completed"]
        edits = [item for item in items if item.get("type") == "file_change" and item.get("status") == "completed"]
        commands = [item for item in items if item.get("type") == "command_execution"]
        messages = [item.get("text", "") for item in items if item.get("type") == "agent_message"]
        result.update({
            "file_content_correct": (repo / "patch-probe.txt").read_text() == "AFTER\n",
            "native_patch_events": len(edits),
            "shell_events": len(commands),
            "shell_output_verified": any(item.get("exit_code") == 0 and item.get("aggregated_output") == "AFTER\n"
                                         for item in commands),
            "final_message_correct": bool(messages) and messages[-1].strip().endswith("PROXY_TEST_OK"),
            "turn_completed": any(event.get("type") == "turn.completed" for event in events),
            "event_errors": [event.get("message", event.get("error", {})) for event in events
                             if event.get("type") in {"error", "turn.failed"}],
        })
        if web_search:
            result["web_search_events"] = sum(item.get("type") == "web_search" for item in items)
        if mcp:
            result["mcp_token_verified"] = bool(messages) and mcp_token in messages[-1]
            result["mcp_tool_events"] = sum(item.get("type") == "mcp_tool_call" and item.get("status") == "completed"
                                            and not item.get("error") for item in items)
        result["passed"] = bool(result.get("exit_code") == 0 and result["file_content_correct"]
            and result["native_patch_events"] and result["shell_output_verified"]
            and result["final_message_correct"] and result["turn_completed"] and not result["event_errors"]
            and (not web_search or result["web_search_events"])
            and (not mcp or (result["mcp_token_verified"] and result["mcp_tool_events"])))
        result["duration_seconds"] = round(time.monotonic() - started, 2)
    print(json.dumps(result, ensure_ascii=False), flush=True)
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--models", nargs="*")
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--timeout", type=int, default=180)
    parser.add_argument("--web-search", action="store_true", help="Also require a real native web search")
    parser.add_argument("--mcp", action="store_true", help="Also verify an isolated local MCP tool round trip")
    parser.add_argument("--catalog", type=Path, default=ROOT / "runtime/model-catalog/codex-models.json")
    parser.add_argument("--base-url", default="http://127.0.0.1:8317/v1")
    parser.add_argument("--api-key-file", type=Path, default=ROOT / "runtime/api-key.txt")
    args = parser.parse_args()
    entries = [entry for entry in catalog(args.catalog) if entry.get("visibility") == "list"]
    provider = PROVIDER.replace(str(ROOT / "runtime/model-catalog/codex-models.json"), str(args.catalog.resolve()))
    provider = provider.replace("http://127.0.0.1:8317/v1", args.base_url.rstrip("/"))
    provider = provider.replace(str(ROOT / "runtime/api-key.txt"), str(args.api_key_file.resolve()))
    if args.models:
        entries = [entry for entry in entries if entry["slug"] in args.models]
        assert {entry["slug"] for entry in entries} == set(args.models), "Unknown or hidden requested model"
    assert entries and all(entry.get("apply_patch_tool_type") == "freeform" for entry in entries)
    assert shutil.which("codex")
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    logs = ROOT / "runtime/logs/codex-proxy-integration" / stamp
    logs.mkdir(mode=0o700, parents=True)
    print("LOGS=" + str(logs), flush=True)
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = [pool.submit(check_model, entry, logs, args.timeout, args.web_search, args.mcp, provider) for entry in entries]
        results = [future.result() for future in concurrent.futures.as_completed(futures)]
    report = {"client_version": subprocess.check_output(["codex", "--version"], text=True).strip(),
              "web_search_required": args.web_search,
              "mcp_required": args.mcp,
              "results": sorted(results, key=lambda result: result["model"]),
              "passed": sum(result["passed"] for result in results), "total": len(results)}
    (logs / "results.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    print(f"SUMMARY passed={report['passed']} total={report['total']}", flush=True)
    return 0 if report["passed"] == report["total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
