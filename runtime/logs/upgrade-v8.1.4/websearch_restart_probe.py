#!/usr/bin/env python3
"""Run the existing live probe and retain its synthetic Codex-shaped history."""
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
probe = ROOT / "runtime/logs/replay-websearch-2026-09-29/codex_shape.py"
source = probe.read_text()
last_exit = '\nsys.exit(1 if fails else 0)'
assert source.count(last_exit) == 1
source = source.replace(last_exit, '\nif fails: raise SystemExit(1)')
namespace = {"__name__": "__main__", "__file__": str(probe)}
exec(compile(source, str(probe), "exec"), namespace)
target = Path(os.environ["UPGRADE_REPLAY_STATE"])
fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
with os.fdopen(fd, "w") as output:
    json.dump({"session": namespace["SESSION"], "history": namespace["hist_b"],
               "tools": namespace["TOOLS"], "model": namespace["MODEL"],
               "expected_count": int(namespace["digits"])}, output)
