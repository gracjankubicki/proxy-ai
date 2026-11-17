#!/usr/bin/env python3
"""Verify publication and cached compatibility checks without making provider calls."""
import argparse
import copy
import contextlib
import io
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("sync", Path(__file__).with_name("sync-codex-model-catalog.py"))
sync = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sync)


class CatalogSyncTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.output = Path(self.directory.name) / "models.json"
        self.args = argparse.Namespace(output=self.output, base_url="http://127.0.0.1:18317/v1",
            api_key_file=Path("unused"), management_key_file=Path("unused"), skip_account_refresh=False)
        self.catalog = {"models": [{"slug": "test-model", "visibility": "list", "apply_patch_tool_type": "freeform",
            "context_window": 500000, "max_context_window": 872000, "use_responses_lite": True}]}
        self.version = patch.object(sync.subprocess, "check_output", return_value="codex-cli test-version-0.169.0")
        self.version.start()
        self.addCleanup(self.version.stop)
        self.refresh = patch.object(sync, "refresh_accounts", return_value={"enabled": True, "running": False})
        self.refresh.start()
        self.addCleanup(self.refresh.stop)

    def run_sync(self, catalog=None, failure=None):
        with patch.object(sync, "request_json", return_value=copy.deepcopy(catalog or self.catalog)), patch.object(
            sync, "verify_models", return_value="test-evidence.json", side_effect=failure) as verify:
            with contextlib.redirect_stdout(io.StringIO()):
                result = sync.synchronize(self.args)
            return result, verify.call_count

    def test_first_sync_verifies_and_preserves_separate_limits(self):
        result, calls = self.run_sync()
        self.assertEqual(calls, 1)
        self.assertEqual(result["verified_now"], ["test-model"])
        entry = json.loads(self.output.read_text())["models"][0]
        self.assertEqual((entry["context_window"], entry["max_context_window"]), (500000, 872000))
        self.assertFalse(entry["use_responses_lite"])

    def test_unchanged_model_reuses_test_and_changed_limit_invalidates_it(self):
        self.run_sync()
        result, calls = self.run_sync()
        self.assertEqual(calls, 0)
        self.assertEqual(result["reused_verifications"], 1)
        changed = copy.deepcopy(self.catalog)
        changed["models"][0]["context_window"] = 600000
        _, calls = self.run_sync(changed)
        self.assertEqual(calls, 1)

    def test_failed_verification_does_not_publish_or_change_cache(self):
        self.run_sync()
        original = self.output.read_bytes()
        cache = self.output.with_suffix(".verified.json").read_bytes()
        changed = copy.deepcopy(self.catalog)
        changed["models"][0]["context_window"] = 600000
        with self.assertRaises(RuntimeError):
            self.run_sync(changed, RuntimeError("test failed"))
        self.assertEqual(self.output.read_bytes(), original)
        self.assertEqual(self.output.with_suffix(".verified.json").read_bytes(), cache)

    def test_duplicate_models_do_not_publish(self):
        self.catalog["models"].append(copy.deepcopy(self.catalog["models"][0]))
        with self.assertRaises(RuntimeError):
            self.run_sync()
        self.assertFalse(self.output.exists())

    def test_client_version_change_invalidates_fingerprint(self):
        model = self.catalog["models"][0]
        self.assertNotEqual(sync.fingerprint(model, "0.169.0"), sync.fingerprint(model, "0.170.0"))


if __name__ == "__main__":
    unittest.main()
