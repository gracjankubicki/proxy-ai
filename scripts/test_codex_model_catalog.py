#!/usr/bin/env python3
"""Testy scripts/codex_model_catalog.py na syntetycznych odpowiedziach zrodel (bez sieci i tokenow)."""

import copy
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import codex_model_catalog as cmc  # noqa: E402

LEVELS6 = ["low", "medium", "high", "xhigh", "max", "ultra"]
LEVELS5 = ["low", "medium", "high", "xhigh", "max"]


def entry(slug, cw, mcw, levels, default, **extra):
    e = {
        "slug": slug,
        "display_name": slug,
        "description": slug,
        "priority": 1,
        "context_window": cw,
        "max_context_window": mcw,
        "supported_reasoning_levels": [{"effort": lvl, "description": "d-" + lvl} for lvl in levels],
        "default_reasoning_level": default,
        "model_messages": {"instructions_template": "instr " + slug},
        "visibility": "list",
    }
    e.update(extra)
    return e


def openai_official(slug, cw=272000, mcw=872000, levels=LEVELS6, default="medium"):
    return entry(slug, cw, mcw, levels, default, display_name=slug.upper())


def base_catalog():
    return {"models": [
        entry("gpt-6-sol", 272000, 872000, LEVELS6, "medium"),
        entry("codex-1/gpt-6-sol", 272000, 872000, LEVELS6, "medium"),
        entry("codex-2/gpt-6-sol", 272000, 872000, LEVELS6, "medium"),
        entry("claude-opus-5-5", 1000000, 1000000, LEVELS5, "medium"),
        entry("gemini-old", 1048576, 1048576, ["low", "high"], "high"),
    ]}


def base_sources():
    return {
        "proxy": {"status": "ok", "models": [
            {"id": "gpt-6-sol", "owned_by": "openai"},
            {"id": "codex-1/gpt-6-sol", "owned_by": "openai"},
            {"id": "codex-2/gpt-6-sol", "owned_by": "openai"},
            {"id": "claude-opus-5-5", "owned_by": "anthropic"},
            {"id": "claude-1/claude-opus-5-5", "owned_by": "anthropic"},
            {"id": "gpt-image-2", "owned_by": "openai"},
        ]},
        "openai": {
            "codex-1": {"status": "ok", "email": "a@example.com",
                        "models": {"gpt-6-sol": openai_official("gpt-6-sol")}},
            "codex-2": {"status": "ok", "email": "b@example.com",
                        "models": {"gpt-6-sol": openai_official("gpt-6-sol")}},
        },
        "anthropic": {"status": "ok", "models": {
            "claude-opus-5-5": {"max_input_tokens": 1000000, "levels": LEVELS5, "display_name": "Claude Opus 5.5"},
            "claude-new-6": {"max_input_tokens": 500000, "levels": LEVELS5, "display_name": "Claude New 6"},
            "claude-opus-4-6": {"max_input_tokens": 1000000, "levels": ["low", "medium", "high", "max"],
                                "display_name": "Claude Opus 4.6"},
        }, "defaults": {"general": "high", "special": "medium", "special_ids": ["claude-opus-5-5"]}},
        "google": {"status": "ok", "models": {}},
        "openrouter": {"status": "ok", "models": {}},
    }


def read_json(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def read_bytes(path):
    with open(path, "rb") as fh:
        return fh.read()


def write_json(path, data):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh)


def find(items, base):
    return next(i for i in items if i["base"] == base)


class Env:
    """Izolowane pliki: katalog, state, mapping, raporty, kopie."""

    def __init__(self, catalog, sources, mapping=None, state=None):
        self.dir = tempfile.mkdtemp(prefix="cmc-test-")
        self.catalog = os.path.join(self.dir, "model_catalog.json")
        self.state = os.path.join(self.dir, "mc", "state.json")
        self.mapping = os.path.join(self.dir, "mc", "mapping.json")
        self.reports = os.path.join(self.dir, "mc", "reports")
        self.backups = os.path.join(self.dir, "backups")
        self.sources = os.path.join(self.dir, "sources.json")
        os.makedirs(os.path.dirname(self.state))
        with open(self.catalog, "w") as fh:
            fh.write(cmc.dump_catalog(catalog))
        with open(self.mapping, "w") as fh:
            json.dump(mapping or {"aliases": {}}, fh)
        with open(self.sources, "w") as fh:
            json.dump(sources, fh)
        if state is not None:
            with open(self.state, "w") as fh:
                json.dump(state, fh)

    def common(self):
        return ["--catalog", self.catalog, "--state", self.state, "--mapping", self.mapping,
                "--reports-dir", self.reports, "--backups-dir", self.backups]

    def report(self):
        with redirect_stdout(io.StringIO()):
            rc = cmc.main(self.common() + ["report", "--sources-file", self.sources])
        assert rc == 0, rc
        rid = sorted(os.listdir(self.reports))[-1]
        path = os.path.join(self.reports, rid)
        return path, read_json(os.path.join(path, "report.json"))

    def apply(self, report_dir, decisions, extra=(), list_models=None):
        dpath = os.path.join(self.dir, "decisions.json")
        with open(dpath, "w") as fh:
            json.dump(decisions, fh)
        argv = self.common() + ["apply", "--report", report_dir, "--decisions", dpath] + list(extra)
        out, err = io.StringIO(), io.StringIO()
        patch = mock.patch.object(cmc, "codex_model_list", list_models) if list_models else mock.patch.object(
            cmc, "codex_model_list", fake_codex_ok)
        with patch, redirect_stdout(out), mock.patch.object(sys, "stderr", err):
            rc = cmc.main(argv)
        return rc, out.getvalue(), err.getvalue()

    def catalog_data(self):
        return {e["slug"]: e for e in read_json(self.catalog)["models"]}

    def close(self):
        shutil.rmtree(self.dir, ignore_errors=True)


def fake_codex_ok(path):
    data = read_json(path)["models"]
    return [{"model": e["slug"],
             "supportedReasoningEfforts": [{"reasoningEffort": lvl} for lvl in cmc.efforts(e["supported_reasoning_levels"])],
             "defaultReasoningEffort": e["default_reasoning_level"]} for e in data]


def fake_codex_missing(path):
    return fake_codex_ok(path)[:-1]


class ReportTests(unittest.TestCase):
    def setUp(self):
        self.envs = []

    def tearDown(self):
        for env in self.envs:
            env.close()

    def env(self, catalog=None, sources=None, mapping=None, state=None):
        env = Env(catalog or base_catalog(), sources or base_sources(), mapping, state)
        self.envs.append(env)
        return env

    def test_report_does_not_touch_catalog(self):
        env = self.env()
        before = read_bytes(env.catalog)
        _, report = env.report()
        self.assertEqual(read_bytes(env.catalog), before)
        self.assertFalse(os.path.exists(env.state))
        self.assertEqual(report["catalog_sha256"], cmc.file_sha256(env.catalog))

    def test_image_models_and_claude_account_variants_skipped(self):
        _, report = self.env().report()
        bases = {i["base"] for i in report["items"]}
        self.assertNotIn("gpt-image-2", bases)
        self.assertEqual(set(find(report["items"], "claude-opus-5-5")["variants"]), {"claude-opus-5-5"})

    def test_new_model(self):
        sources = base_sources()
        sources["proxy"]["models"].append({"id": "claude-new-6", "owned_by": "anthropic"})
        env = self.env(sources=sources)
        rdir, report = env.report()
        item = find(report["items"], "claude-new-6")
        self.assertIn("new", item["groups"])
        v = item["variants"]["claude-new-6"]
        self.assertEqual(v["status"], "new")
        self.assertEqual(v["template"], "claude-opus-5-5")
        rc, out, err = env.apply(rdir, {"report_id": report["report_id"],
                                        "models": {"claude-new-6": {"action": "accept"}}})
        self.assertEqual(rc, 0, err)
        new = env.catalog_data()["claude-new-6"]
        self.assertEqual((new["context_window"], new["max_context_window"]), (500000, 500000))
        self.assertEqual(new["default_reasoning_level"], "high")
        self.assertEqual(new["display_name"], "Claude New 6")
        self.assertEqual(new["model_messages"]["instructions_template"], "instr claude-opus-5-5")

    def test_sources_and_single_limit_fills_both_fields(self):
        sources = base_sources()
        sources["anthropic"]["models"]["claude-opus-5-5"]["max_input_tokens"] = 900000
        _, report = self.env(sources=sources).report()
        fields = find(report["items"], "claude-opus-5-5")["variants"]["claude-opus-5-5"]["fields"]
        self.assertEqual(fields["context_window"]["official"]["value"], 900000)
        self.assertEqual(fields["max_context_window"]["official"]["value"], 900000)
        self.assertEqual(fields["context_window"]["official"]["source"], "anthropic:/v1/models:max_input_tokens")
        self.assertEqual(fields["default_reasoning_level"]["official"]["source"], "anthropic:docs/effort")
        self.assertEqual(fields["context_window"]["status"], "classify")

    def test_removed_model_stays_until_decision(self):
        env = self.env()
        rdir, report = env.report()
        item = find(report["items"], "gemini-old")
        self.assertEqual(item["groups"], ["removed"])
        rc, _, err = env.apply(rdir, {"report_id": report["report_id"],
                                      "models": {"claude-opus-5-5": {"action": "accept"}}})
        self.assertEqual(rc, 0, err)
        self.assertIn("gemini-old", env.catalog_data())
        rdir, report = env.report()
        rc, _, err = env.apply(rdir, {"report_id": report["report_id"],
                                      "models": {"gemini-old": {"action": "remove"}}})
        self.assertEqual(rc, 0, err)
        self.assertNotIn("gemini-old", env.catalog_data())

    def test_first_run_classify_then_override_conflict(self):
        catalog = base_catalog()
        catalog["models"][3]["context_window"] = 100000  # nadpisanie uzytkownika jak Haiku
        env = self.env(catalog=catalog)
        rdir, report = env.report()
        f = find(report["items"], "claude-opus-5-5")["variants"]["claude-opus-5-5"]["fields"]
        self.assertEqual(f["context_window"]["status"], "classify")
        rc, _, err = env.apply(rdir, {"report_id": report["report_id"], "models": {
            "claude-opus-5-5": {"action": "accept", "keep": ["context_window"]}}})
        self.assertEqual(rc, 0, err)
        state = read_json(env.state)
        self.assertEqual(state["fields"]["claude-opus-5-5"]["context_window"],
                         {"origin": "override", "official_last_seen": 1000000})
        self.assertEqual(env.catalog_data()["claude-opus-5-5"]["context_window"], 100000)
        # Ta sama wartosc oficjalna -> nadpisanie zostaje bez konfliktu.
        _, report = env.report()
        f = find(report["items"], "claude-opus-5-5")["variants"]["claude-opus-5-5"]["fields"]
        self.assertEqual(f["context_window"]["status"], "override_kept")
        # Zmiana oficjalna -> konflikt, nadpisanie nadal w katalogu.
        sources = base_sources()
        sources["anthropic"]["models"]["claude-opus-5-5"]["max_input_tokens"] = 2000000
        write_json(env.sources, sources)
        _, report = env.report()
        f = find(report["items"], "claude-opus-5-5")["variants"]["claude-opus-5-5"]["fields"]
        self.assertEqual(f["context_window"]["status"], "conflict")
        self.assertEqual(f["max_context_window"]["status"], "update")
        self.assertEqual(env.catalog_data()["claude-opus-5-5"]["context_window"], 100000)

    def test_unavailable_source_existing_and_new(self):
        sources = base_sources()
        sources["anthropic"] = {"status": "error", "error": "HTTP 401"}
        sources["proxy"]["models"].append({"id": "claude-new-6", "owned_by": "anthropic"})
        env = self.env(sources=sources)
        rdir, report = env.report()
        old = find(report["items"], "claude-opus-5-5")["variants"]["claude-opus-5-5"]
        new = find(report["items"], "claude-new-6")["variants"]["claude-new-6"]
        self.assertEqual((old["status"], new["status"]), ("unverified", "unverified"))
        self.assertIn("HTTP 401", old["reason"])
        before = env.catalog_data()
        rc, out, err = env.apply(rdir, {"report_id": report["report_id"], "models": {
            "claude-opus-5-5": {"action": "accept"}, "claude-new-6": {"action": "accept"}}})
        self.assertEqual(rc, 0, err)
        self.assertIn("brak zmian", out)
        self.assertEqual(env.catalog_data(), before)

    def test_account_diff_requires_user_choice(self):
        sources = base_sources()
        sources["openai"]["codex-1"]["models"]["gpt-6-sol"]["default_reasoning_level"] = "low"
        env = self.env(sources=sources)
        rdir, report = env.report()
        variants = find(report["items"], "gpt-6-sol")["variants"]
        shared = variants["gpt-6-sol"]["fields"]["default_reasoning_level"]
        self.assertEqual(shared["status"], "account_diff")
        self.assertEqual(shared["official"]["account_diff"], {"codex-1": "low", "codex-2": "medium"})
        self.assertEqual(variants["codex-1/gpt-6-sol"]["fields"]["default_reasoning_level"]["status"], "classify")
        rc, _, err = env.apply(rdir, {"report_id": report["report_id"], "models": {"gpt-6-sol": {
            "action": "accept", "set": {"gpt-6-sol": {"default_reasoning_level": "low"}}}}})
        self.assertEqual(rc, 0, err)
        cat = env.catalog_data()
        self.assertEqual(cat["gpt-6-sol"]["default_reasoning_level"], "low")
        self.assertEqual(cat["codex-1/gpt-6-sol"]["default_reasoning_level"], "low")
        self.assertEqual(cat["codex-2/gpt-6-sol"]["default_reasoning_level"], "medium")
        prov = read_json(env.state)["fields"]["gpt-6-sol"]["default_reasoning_level"]
        self.assertEqual(prov["origin"], "override")
        _, report = env.report()
        shared = find(report["items"], "gpt-6-sol")["variants"]["gpt-6-sol"]["fields"]["default_reasoning_level"]
        self.assertEqual(shared["status"], "override_kept")

    def test_single_account_model(self):
        sources = base_sources()
        sources["proxy"]["models"] += [{"id": "gpt-7", "owned_by": "openai"},
                                       {"id": "codex-2/gpt-7", "owned_by": "openai"}]
        sources["openai"]["codex-2"]["models"]["gpt-7"] = openai_official("gpt-7", 400000, 900000)
        env = self.env(sources=sources)
        rdir, report = env.report()
        item = find(report["items"], "gpt-7")
        self.assertEqual(set(item["variants"]), {"gpt-7", "codex-2/gpt-7"})
        self.assertIn("model dostepny tylko na koncie codex-2", item["notes"])
        self.assertEqual(item["variants"]["gpt-7"]["template"], "openai:codex-2")
        rc, _, err = env.apply(rdir, {"report_id": report["report_id"], "models": {"gpt-7": {"action": "accept"}}})
        self.assertEqual(rc, 0, err)
        cat = env.catalog_data()
        self.assertEqual(cat["codex-2/gpt-7"]["display_name"], "GPT-7 [b@example.com]")
        self.assertEqual(cat["gpt-7"]["context_window"], 400000)
        self.assertNotIn("codex-1/gpt-7", cat)

    def test_missing_official_field(self):
        sources = base_sources()
        sources["proxy"]["models"].append({"id": "or-new", "owned_by": "OpenRouter"})
        sources["openrouter"]["models"]["vendor/new"] = {"context_length": 262144}
        catalog = base_catalog()
        catalog["models"].append(entry("or-old", 131072, 131072, ["low", "high"], "high"))
        mapping = {"aliases": {"or-new": {"provider": "openrouter", "id": "vendor/new"}}}
        env = self.env(catalog=catalog, sources=sources, mapping=mapping)
        rdir, report = env.report()
        f = find(report["items"], "or-new")["variants"]["or-new"]["fields"]
        self.assertEqual(f["supported_reasoning_levels"]["status"], "missing_official")
        rc, _, err = env.apply(rdir, {"report_id": report["report_id"], "models": {"or-new": {"action": "accept"}}})
        self.assertEqual(rc, 3)
        self.assertIn("wymaga decyzji", err)
        self.assertNotIn("or-new", env.catalog_data())
        rc, _, err = env.apply(rdir, {"report_id": report["report_id"], "models": {"or-new": {
            "action": "accept", "set": {"or-new": {"supported_reasoning_levels": ["low", "high"],
                                                   "default_reasoning_level": "low"}}}}})
        self.assertEqual(rc, 0, err)
        new = env.catalog_data()["or-new"]
        self.assertEqual((new["context_window"], new["default_reasoning_level"]), (262144, "low"))
        self.assertEqual(new["model_messages"]["instructions_template"], "instr or-old")

    def test_ambiguous_and_missing_mapping_block(self):
        sources = base_sources()
        sources["proxy"]["models"] += [{"id": "gemini-x", "owned_by": "antigravity"},
                                       {"id": "gemini-y", "owned_by": "antigravity"}]
        mapping = {"aliases": {"gemini-x": {"provider": "google", "id": None, "ambiguous": True}}}
        env = self.env(sources=sources, mapping=mapping)
        _, report = env.report()
        x = find(report["items"], "gemini-x")["variants"]["gemini-x"]
        y = find(report["items"], "gemini-y")["variants"]["gemini-y"]
        self.assertEqual((x["status"], y["status"]), ("blocked", "blocked"))
        self.assertIn("niejednoznaczne", x["reason"])
        self.assertIn("brak mapowania", y["reason"])

    def test_accept_with_field_exception_and_variant_reject(self):
        sources = base_sources()
        for acct in ("codex-1", "codex-2"):
            sources["openai"][acct]["models"]["gpt-6-sol"].update(context_window=400000, default_reasoning_level="low")
        env = self.env(sources=sources)
        rdir, report = env.report()
        rc, _, err = env.apply(rdir, {"report_id": report["report_id"], "models": {"gpt-6-sol": {
            "action": "accept", "keep": ["default_reasoning_level"],
            "variants": {"codex-2/gpt-6-sol": "reject"}}}})
        self.assertEqual(rc, 0, err)
        cat = env.catalog_data()
        self.assertEqual((cat["gpt-6-sol"]["context_window"], cat["gpt-6-sol"]["default_reasoning_level"]),
                         (400000, "medium"))
        self.assertEqual(cat["codex-1/gpt-6-sol"]["context_window"], 400000)
        self.assertEqual(cat["codex-2/gpt-6-sol"]["context_window"], 272000)
        state = read_json(env.state)["fields"]
        self.assertEqual(state["gpt-6-sol"]["default_reasoning_level"]["origin"], "override")
        self.assertEqual(state["gpt-6-sol"]["context_window"]["origin"], "official")
        self.assertNotIn("codex-2/gpt-6-sol", state)

    def test_catalog_changed_after_report(self):
        env = self.env()
        rdir, report = env.report()
        with open(env.catalog, "a") as fh:
            fh.write(" ")
        before = read_bytes(env.catalog)
        rc, _, err = env.apply(rdir, {"report_id": report["report_id"],
                                      "models": {"claude-opus-5-5": {"action": "accept"}}})
        self.assertEqual(rc, 3)
        self.assertIn("zmienil sie po raporcie", err)
        self.assertEqual(read_bytes(env.catalog), before)

    def test_failed_codex_check_restores_catalog(self):
        env = self.env()
        rdir, report = env.report()
        before = read_bytes(env.catalog)
        rc, _, err = env.apply(rdir, {"report_id": report["report_id"],
                                      "models": {"claude-opus-5-5": {"action": "accept"}}},
                               list_models=fake_codex_missing)
        self.assertEqual(rc, 3)
        self.assertIn("przywrocono", err)
        self.assertEqual(read_bytes(env.catalog), before)
        self.assertFalse(os.path.exists(env.state))
        self.assertEqual(len(os.listdir(env.backups)), 1)

    def test_failed_write_keeps_catalog(self):
        env = self.env()
        rdir, report = env.report()
        before = read_bytes(env.catalog)
        with mock.patch.object(cmc.os, "replace", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                env.apply(rdir, {"report_id": report["report_id"],
                                 "models": {"claude-opus-5-5": {"action": "accept"}}})
        self.assertEqual(read_bytes(env.catalog), before)
        self.assertEqual([n for n in os.listdir(env.dir) if n.startswith(".tmp-")], [])

    def test_apply_success_output_and_format(self):
        sources = base_sources()
        sources["anthropic"]["models"]["claude-opus-5-5"]["max_input_tokens"] = 900000
        env = self.env(sources=sources)
        rdir, report = env.report()
        rc, out, err = env.apply(rdir, {"report_id": report["report_id"],
                                        "models": {"claude-opus-5-5": {"action": "accept"}}})
        self.assertEqual(rc, 0, err)
        self.assertIn("kopia:", out)
        self.assertIn("przywrocenie:", out)
        self.assertIn("claude-opus-5-5.context_window: 1000000 -> 900000", out)
        text = read_bytes(env.catalog).decode()
        self.assertEqual(text, cmc.dump_catalog(json.loads(text)))

    def test_wrong_report_id_rejected(self):
        env = self.env()
        rdir, _ = env.report()
        rc, _, err = env.apply(rdir, {"report_id": "other", "models": {}})
        self.assertEqual(rc, 3)
        self.assertIn("dotycza raportu", err)

    # ---- regresje z review 2026-10-20

    def test_state_write_failure_restores_catalog_and_state(self):
        env = self.env(state={"version": 1, "fields": {}})
        rdir, report = env.report()
        before_cat, before_state = read_bytes(env.catalog), read_bytes(env.state)
        real = cmc.atomic_write

        def failing(path, text, mode=0o644):
            if path == env.state and "official_last_seen" in text:
                raise OSError("disk full")
            return real(path, text, mode)

        with mock.patch.object(cmc, "atomic_write", side_effect=failing):
            rc, _, err = env.apply(rdir, {"report_id": report["report_id"],
                                          "models": {"claude-opus-5-5": {"action": "accept"}}})
        self.assertEqual(rc, 3)
        self.assertIn("przywrocono", err)
        self.assertEqual(read_bytes(env.catalog), before_cat)
        self.assertEqual(read_bytes(env.state), before_state)

    def test_report_sha_matches_content_read(self):
        env = self.env()
        original = read_bytes(env.catalog)

        def fetch_and_mutate(paths, mapping):
            with open(env.catalog, "ab") as fh:
                fh.write(b" ")
            return read_json(env.sources)

        with mock.patch.object(cmc, "fetch_sources", side_effect=fetch_and_mutate), \
                redirect_stdout(io.StringIO()):
            self.assertEqual(cmc.main(env.common() + ["report"]), 0)
        rdir = os.path.join(env.reports, sorted(os.listdir(env.reports))[-1])
        report = read_json(os.path.join(rdir, "report.json"))
        self.assertEqual(report["catalog_sha256"], cmc.hashlib.sha256(original).hexdigest())
        rc, _, err = env.apply(rdir, {"report_id": report["report_id"],
                                      "models": {"claude-opus-5-5": {"action": "accept"}}})
        self.assertEqual(rc, 3)
        self.assertIn("zmienil sie po raporcie", err)

    def test_doc_fetch_failure_marks_unverified(self):
        sources = base_sources()
        sources["anthropic"]["defaults"] = None
        sources["anthropic"]["defaults_fetch_error"] = "HTTP 503"
        sources["proxy"]["models"].append({"id": "gemini-x", "owned_by": "antigravity"})
        sources["google"] = {"status": "ok", "thinking_error": "HTTP 403", "models": {
            "gemini-x-official": {"status": "ok", "input_token_limit": 1048576, "levels": None, "default": None}}}
        mapping = {"aliases": {"gemini-x": {"provider": "google", "id": "gemini-x-official"}}}
        _, report = self.env(sources=sources, mapping=mapping).report()
        claude = find(report["items"], "claude-opus-5-5")["variants"]["claude-opus-5-5"]
        gem = find(report["items"], "gemini-x")["variants"]["gemini-x"]
        self.assertEqual((claude["status"], gem["status"]), ("unverified", "unverified"))
        self.assertIn("HTTP 503", claude["reason"])
        self.assertIn("HTTP 403", gem["reason"])

    def test_existing_account_diff_requires_decision(self):
        sources = base_sources()
        sources["openai"]["codex-1"]["models"]["gpt-6-sol"]["default_reasoning_level"] = "low"
        env = self.env(sources=sources)
        rdir, report = env.report()
        before = read_bytes(env.catalog)
        rc, _, err = env.apply(rdir, {"report_id": report["report_id"], "models": {"gpt-6-sol": {"action": "accept"}}})
        self.assertEqual(rc, 3)
        self.assertIn("wymaga decyzji", err)
        self.assertEqual(read_bytes(env.catalog), before)
        rc, _, err = env.apply(rdir, {"report_id": report["report_id"], "models": {"gpt-6-sol": {
            "action": "accept", "keep": ["default_reasoning_level"]}}})
        self.assertEqual(rc, 0, err)
        prov = read_json(env.state)["fields"]["gpt-6-sol"]["default_reasoning_level"]
        self.assertEqual(prov, {"origin": "override", "official_last_seen": {"codex-1": "low", "codex-2": "medium"}})

    def test_markdown_shows_field_decisions_hidden_by_variant_status(self):
        sources = base_sources()
        sources["anthropic"]["models"]["claude-opus-5-5"]["max_input_tokens"] = 900000
        sources["anthropic"]["defaults"] = None  # wzorzec nie znaleziony -> missing_official
        env = self.env(sources=sources)
        rdir, report = env.report()
        item = find(report["items"], "claude-opus-5-5")
        self.assertEqual(item["variants"]["claude-opus-5-5"]["status"], "classify")
        self.assertIn("conflicts", item["groups"])
        with open(os.path.join(rdir, "report.md")) as fh:
            md = fh.read()
        conflicts = md.split("## Konflikty")[1].split("## Niesprawdzone")[0]
        self.assertIn("default_reasoning_level", conflicts)
        self.assertIn("missing_official", conflicts)

    def test_openai_absent_field_is_missing_not_empty(self):
        sources = base_sources()
        del sources["openai"]["codex-1"]["models"]["gpt-6-sol"]["supported_reasoning_levels"]
        _, report = self.env(sources=sources).report()
        variants = find(report["items"], "gpt-6-sol")["variants"]
        self.assertEqual(variants["codex-1/gpt-6-sol"]["fields"]["supported_reasoning_levels"]["status"],
                         "missing_official")
        self.assertEqual(variants["gpt-6-sol"]["fields"]["supported_reasoning_levels"]["status"], "missing_official")
        self.assertEqual(variants["codex-2/gpt-6-sol"]["fields"]["supported_reasoning_levels"]["status"], "same")
        sources["openai"]["codex-2"]["models"]["gpt-6-sol"].pop("supported_reasoning_levels")
        _, report = self.env(sources=sources).report()
        shared = find(report["items"], "gpt-6-sol")["variants"]["gpt-6-sol"]["fields"]["supported_reasoning_levels"]
        self.assertTrue(shared["official"].get("missing"))

    def test_unknown_variant_decision_and_set_field_rejected(self):
        env = self.env()
        rdir, report = env.report()
        rc, _, err = env.apply(rdir, {"report_id": report["report_id"], "models": {"gpt-6-sol": {
            "action": "accept", "variants": {"codex-2/gpt-6-sol": "rejcet"}}}})
        self.assertEqual(rc, 3)
        self.assertIn("nieznana decyzja wariantu", err)
        rc, _, err = env.apply(rdir, {"report_id": report["report_id"], "models": {"gpt-6-sol": {
            "action": "accept", "set": {"gpt-6-sol": {"context": 1}}}}})
        self.assertEqual(rc, 3)
        self.assertIn("niepoprawne pola w set", err)

    # ---- R11 (aneks 2026-10-20): wykluczanie modeli

    def test_exclude_model_available_in_proxy_and_hide_in_next_reports(self):
        env = self.env()
        rdir, report = env.report()
        rc, out, err = env.apply(rdir, {"report_id": report["report_id"],
                                        "models": {"claude-opus-5-5": {"action": "exclude"}}})
        self.assertEqual(rc, 0, err)
        self.assertIn("usunieto claude-opus-5-5 (wykluczony)", out)
        self.assertNotIn("claude-opus-5-5", env.catalog_data())
        self.assertEqual(read_json(env.state)["excluded_models"], ["claude-opus-5-5"])
        rdir, report = env.report()
        self.assertNotIn("claude-opus-5-5", {i["base"] for i in report["items"]})
        self.assertEqual(report["excluded_models"], ["claude-opus-5-5"])
        with open(os.path.join(rdir, "report.md")) as fh:
            self.assertIn("## Wykluczone (1)", fh.read())

    def test_whole_model_exclusion_covers_future_account_variants(self):
        sources = base_sources()
        sources["proxy"]["models"] = [m for m in sources["proxy"]["models"] if not m["id"].startswith("codex-2/")]
        catalog = base_catalog()
        catalog["models"] = [e for e in catalog["models"] if e["slug"] != "codex-2/gpt-6-sol"]
        env = self.env(catalog=catalog, sources=sources)
        rdir, report = env.report()
        self.assertNotIn("codex-2/gpt-6-sol", find(report["items"], "gpt-6-sol")["variants"])
        rc, _, err = env.apply(rdir, {"report_id": report["report_id"],
                                      "models": {"gpt-6-sol": {"action": "exclude"}}})
        self.assertEqual(rc, 0, err)
        write_json(env.sources, base_sources())  # pojawia sie nowy wariant codex-2/gpt-6-sol
        rdir, report = env.report()
        self.assertNotIn("gpt-6-sol", {i["base"] for i in report["items"]})
        rc, _, err = env.apply(rdir, {"report_id": report["report_id"], "models": {"gpt-6-sol": {
            "action": "include", "only": ["gpt-6-sol"]}}})
        self.assertEqual(rc, 3)
        self.assertIn("include bez only", err)
        rc, _, err = env.apply(rdir, {"report_id": report["report_id"],
                                      "models": {"gpt-6-sol": {"action": "include"}}})
        self.assertEqual(rc, 0, err)
        _, report = env.report()
        self.assertEqual({s: v["status"] for s, v in find(report["items"], "gpt-6-sol")["variants"].items()},
                         {"gpt-6-sol": "new", "codex-1/gpt-6-sol": "new", "codex-2/gpt-6-sol": "new"})

    def test_include_only_part_of_excluded_variants(self):
        env = self.env()
        rdir, report = env.report()
        rc, _, err = env.apply(rdir, {"report_id": report["report_id"], "models": {"gpt-6-sol": {
            "action": "exclude", "only": ["codex-1/gpt-6-sol", "codex-2/gpt-6-sol"]}}})
        self.assertEqual(rc, 0, err)
        rdir, report = env.report()
        rc, _, err = env.apply(rdir, {"report_id": report["report_id"], "models": {"gpt-6-sol": {
            "action": "include", "only": ["codex-1/gpt-6-sol"]}}})
        self.assertEqual(rc, 0, err)
        self.assertEqual(read_json(env.state)["excluded"], ["codex-2/gpt-6-sol"])
        _, report = env.report()
        self.assertEqual(set(find(report["items"], "gpt-6-sol")["variants"]), {"gpt-6-sol", "codex-1/gpt-6-sol"})

    def test_exclude_only_account_variants_keeps_shared(self):
        env = self.env()
        rdir, report = env.report()
        rc, _, err = env.apply(rdir, {"report_id": report["report_id"], "models": {"gpt-6-sol": {
            "action": "exclude", "only": ["codex-1/gpt-6-sol", "codex-2/gpt-6-sol"]}}})
        self.assertEqual(rc, 0, err)
        cat = env.catalog_data()
        self.assertIn("gpt-6-sol", cat)
        self.assertNotIn("codex-1/gpt-6-sol", cat)
        _, report = env.report()
        self.assertEqual(set(find(report["items"], "gpt-6-sol")["variants"]), {"gpt-6-sol"})

    def test_exclude_new_model_then_include_brings_it_back(self):
        sources = base_sources()
        sources["proxy"]["models"].append({"id": "claude-new-6", "owned_by": "anthropic"})
        env = self.env(sources=sources)
        rdir, report = env.report()
        before = read_bytes(env.catalog)
        rc, _, err = env.apply(rdir, {"report_id": report["report_id"],
                                      "models": {"claude-new-6": {"action": "exclude"}}})
        self.assertEqual(rc, 0, err)
        self.assertEqual(read_bytes(env.catalog), before)
        rdir, report = env.report()
        self.assertNotIn("claude-new-6", {i["base"] for i in report["items"]})
        rc, _, err = env.apply(rdir, {"report_id": report["report_id"],
                                      "models": {"claude-new-6": {"action": "accept"}}})
        self.assertEqual(rc, 3)
        self.assertIn("dozwolone tylko include", err)
        rc, out, err = env.apply(rdir, {"report_id": report["report_id"],
                                        "models": {"claude-new-6": {"action": "include"}}})
        self.assertEqual(rc, 0, err)
        self.assertNotIn("excluded", read_json(env.state))
        _, report = env.report()
        self.assertEqual(find(report["items"], "claude-new-6")["variants"]["claude-new-6"]["status"], "new")

    def test_exclude_validation(self):
        env = self.env()
        rdir, report = env.report()
        rc, _, err = env.apply(rdir, {"report_id": report["report_id"], "models": {"gpt-6-sol": {
            "action": "exclude", "only": ["codex-3/gpt-6-sol"]}}})
        self.assertEqual(rc, 3)
        self.assertIn("nie ma w raporcie", err)
        rc, _, err = env.apply(rdir, {"report_id": report["report_id"], "models": {"gpt-6-sol": {
            "action": "include"}}})
        self.assertEqual(rc, 3)
        self.assertIn("include dotyczy tylko wykluczonych", err)
        rc, _, err = env.apply(rdir, {"report_id": report["report_id"], "models": {"gpt-6-sol": {
            "action": "accept", "only": ["gpt-6-sol"]}}})
        self.assertEqual(rc, 3)
        self.assertIn("only dotyczy tylko", err)


class SourceSafetyTests(unittest.TestCase):
    def test_codex_check_tolerates_only_api_hidden_models(self):
        tmp = tempfile.mkdtemp(prefix="cmc-check-")
        try:
            path = os.path.join(tmp, "c.json")
            cat = base_catalog()
            cat["models"][-1]["supported_in_api"] = False
            write_json(path, cat)
            with redirect_stdout(io.StringIO()) as out:
                self.assertEqual(cmc.codex_check(path, fake_codex_missing), 4)
            self.assertIn("gemini-old", out.getvalue())
            cat["models"][-1]["supported_in_api"] = True
            write_json(path, cat)
            with self.assertRaises(cmc.ToolError):
                cmc.codex_check(path, fake_codex_missing)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_http_error_message_has_no_body_or_headers(self):
        err = cmc.urllib.error.HTTPError("https://chatgpt.com/x", 401, "secret-body", {"X": "tok"}, io.BytesIO(b"tok"))
        with mock.patch.object(cmc._OPENER, "open", side_effect=err):
            with self.assertRaises(cmc.SourceError) as ctx:
                cmc.http_get("https://chatgpt.com/x", {"Authorization": "Bearer SECRET"}, "chatgpt.com")
        err.close()
        self.assertEqual(str(ctx.exception), "HTTP 401")

    def test_foreign_host_rejected_before_request(self):
        with mock.patch.object(cmc._OPENER, "open") as opener:
            with self.assertRaises(cmc.SourceError):
                cmc.http_get("https://evil.example/x", {"Authorization": "Bearer SECRET"}, "chatgpt.com")
        opener.assert_not_called()

    def test_redirect_blocked(self):
        handler = cmc._NoRedirect()
        with self.assertRaises(cmc.SourceError):
            handler.redirect_request(None, None, 302, "Found", {}, "https://evil.example/")

    def test_auth_failure_marks_source_unverified_without_token(self):
        auth = [{"prefix": "codex-1", "type": "codex", "email": "a", "access_token": "SECRET-TOKEN", "account_id": "x"},
                {"prefix": "codex-2", "type": "codex", "email": "b", "access_token": "SECRET-TOKEN", "account_id": "y"}]
        with mock.patch.object(cmc, "http_get_json", side_effect=cmc.SourceError("HTTP 401")):
            out = cmc.fetch_openai(auth, "0.163.0")
        self.assertEqual(out["codex-1"], {"status": "error", "error": "HTTP 401"})
        self.assertNotIn("SECRET-TOKEN", json.dumps(out))


class ParserTests(unittest.TestCase):
    def test_google_thinking_table(self):
        doc = "| Model | Default Thinking | Levels Supported |\n|---|---|---|\n" \
              "| gemini-3.8-flash | On (medium) | low, medium, high |\n" \
              "| gemini-2.5-flash-lite | Off | low, medium, high |\n"
        table = cmc.parse_google_thinking(doc)
        self.assertEqual(table["gemini-3.8-flash"], {"default": "medium", "levels": ["low", "medium", "high"]})
        self.assertIsNone(table["gemini-2.5-flash-lite"]["default"])

    def test_google_input_limit(self):
        self.assertEqual(cmc.parse_google_input_limit("**Input token limit** 131,072 **Output"), 131072)

    def test_anthropic_defaults(self):
        # Zdanie z platform.claude.com/docs/en/build-with-claude/effort.md (2026-10-20).
        doc = ("Most Claude models default to high effort, spending as many tokens as needed for excellent "
               "results; Claude Opus 5.5 and Claude Haiku 5.5 default to medium. You can raise")
        parsed = cmc.parse_anthropic_defaults(doc, {"Claude Opus 5.5": "claude-opus-5-5",
                                                    "Claude Haiku 5.5": "claude-haiku-5-5"})
        self.assertEqual(parsed, {"general": "high", "special": "medium",
                                  "special_ids": ["claude-haiku-5-5", "claude-opus-5-5"]})


if __name__ == "__main__":
    unittest.main()
