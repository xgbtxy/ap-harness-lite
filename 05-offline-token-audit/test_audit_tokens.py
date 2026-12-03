#!/usr/bin/env python3
"""Strict unit tests for Module 05 (05-offline-token-audit/audit_tokens.py)."""

from __future__ import annotations

import json
import math
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

MOD_DIR = Path(__file__).resolve().parent
KIT_ROOT = MOD_DIR.parent
sys.path.insert(0, str(MOD_DIR))

import audit_tokens  # noqa: E402


class TestOfflineTokenAudit(unittest.TestCase):
    def test_cargo_log_preserves_both_failures_and_compresses_heavily(self) -> None:
        cargo_log = KIT_ROOT / "01-sieve-recipes" / "sample_cargo_test_fail.log"
        res = audit_tokens.audit_file(cargo_log, include_digest=True)

        self.assertEqual(res["kind"], "log")
        self.assertEqual(res["raw_bytes"], 32258)
        self.assertEqual(res["raw_tokens"], math.ceil(32258 / 4))
        self.assertGreaterEqual(res["reduction_pct"], 90.0)
        self.assertEqual(res["overhead_bytes"], 0)
        self.assertFalse(res["is_negative_control"])
        self.assertEqual(res["recommendation"], "SIEVE")
        self.assertIsNone(res["warning"])

        digest = res["digest"]
        self.assertIn("rounding::tests::half_even_split_negative_zero", digest)
        self.assertIn('left: "-0.00"', digest)
        self.assertIn("settlement::tests::idempotent_retry_preserves_batch_fee", digest)
        self.assertIn("batch_2026_0911", digest)
        self.assertIn("test result: FAILED. 518 passed; 2 failed", digest)

    def test_jsonl_preserves_schema_counts_and_both_error_records(self) -> None:
        jsonl_file = KIT_ROOT / "01-sieve-recipes" / "sample_ci_events.jsonl"
        res = audit_tokens.audit_file(jsonl_file, include_digest=True)

        self.assertEqual(res["kind"], "jsonl")
        self.assertEqual(res["raw_bytes"], 26552)
        self.assertEqual(res["raw_tokens"], math.ceil(26552 / 4))
        self.assertEqual(res["record_count"], 150)
        self.assertEqual(res["signal_count"], 2)
        self.assertEqual(res["signal_lines"], [58, 117])
        self.assertGreaterEqual(res["reduction_pct"], 90.0)
        self.assertEqual(res["level_counts"]["error"], 2)
        self.assertIn("event", res["schema_keys"])
        self.assertIn("idempotency_key", res["schema_keys"])

        digest = res["digest"]
        self.assertIn("L58:", digest)
        self.assertIn("L117:", digest)
        self.assertIn("half_even_split_negative_zero", digest)
        self.assertIn("idempotent_retry_preserves_batch_fee", digest)

    def test_negative_control_fixture_reports_honest_positive_overhead(self) -> None:
        short_file = MOD_DIR / "sample_short_status.log"
        res = audit_tokens.audit_file(short_file, include_digest=True)

        self.assertEqual(res["kind"], "negative_control")
        self.assertEqual(res["raw_bytes"], 70)
        self.assertEqual(res["digest_bytes"], 118)
        self.assertEqual(res["overhead_bytes"], 48)
        self.assertGreater(res["overhead_bytes"], 0)
        self.assertLess(res["reduction_pct"], 0.0)
        self.assertEqual(res["effective_reduction_pct"], 0.0)
        self.assertTrue(res["is_negative_control"])
        self.assertEqual(res["recommendation"], "USE_RAW")
        self.assertIsNotNone(res["warning"])
        self.assertIn("1200 B", res["warning"])
        self.assertIn("ap exec --raw", res["warning"])

    def test_token_estimation_uses_exact_ceil_bytes_div_4(self) -> None:
        self.assertEqual(audit_tokens.estimate_tokens(0), 0)
        self.assertEqual(audit_tokens.estimate_tokens(1), 1)
        self.assertEqual(audit_tokens.estimate_tokens(4), 1)
        self.assertEqual(audit_tokens.estimate_tokens(5), 2)
        self.assertEqual(audit_tokens.estimate_tokens(70), 18)
        self.assertEqual(audit_tokens.estimate_tokens(118), 30)
        self.assertEqual(audit_tokens.estimate_tokens(32258), 8065)

    def test_default_audit_runs_all_three_bundled_fixtures(self) -> None:
        report = audit_tokens.audit_paths(audit_tokens.default_fixture_paths())

        self.assertTrue(report["ok"])
        self.assertEqual(report["version"], "1.1.0")
        self.assertEqual(report["summary"]["files_audited"], 3)
        self.assertEqual(report["summary"]["sieve_eligible_files"], 2)
        self.assertEqual(report["summary"]["negative_control_files"], 1)
        self.assertGreaterEqual(report["summary"]["sieve_reduction_pct"], 90.0)
        self.assertGreater(report["summary"]["sieve_tokens_saved"], 12000)

    def test_cli_json_contract_and_exit_zero(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(MOD_DIR / "audit_tokens.py"), "--json"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        data = json.loads(proc.stdout)

        self.assertTrue(data["ok"])
        self.assertEqual(data["tool"], "ap-harness-lite/05-offline-token-audit")
        self.assertEqual(len(data["results"]), 3)
        required_keys = {
            "file",
            "path",
            "kind",
            "raw_lines",
            "digest_lines",
            "raw_bytes",
            "digest_bytes",
            "saved_bytes",
            "overhead_bytes",
            "raw_tokens",
            "digest_tokens",
            "reduction_pct",
            "effective_reduction_pct",
            "is_negative_control",
            "recommendation",
            "warning",
            "signal_count",
            "signal_lines",
        }
        for item in data["results"]:
            self.assertTrue(required_keys.issubset(item.keys()))

    def test_cli_missing_file_returns_nonzero_exit_code_2(self) -> None:
        missing = MOD_DIR / "does_not_exist_9999.log"
        proc = subprocess.run(
            [sys.executable, str(MOD_DIR / "audit_tokens.py"), str(missing)],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 2)
        self.assertIn("MISSING_FILE", proc.stderr)

    def test_cli_missing_file_json_contract(self) -> None:
        missing = MOD_DIR / "does_not_exist_json.log"
        proc = subprocess.run(
            [sys.executable, str(MOD_DIR / "audit_tokens.py"), "--json", str(missing)],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 2)
        data = json.loads(proc.stdout)
        self.assertFalse(data["ok"])
        self.assertEqual(data["error"], "MISSING_FILE")
        self.assertEqual(len(data["missing_paths"]), 1)

    def test_jsonl_malformed_line_preserved_as_signal(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            p = Path(tmpdir) / "mixed.jsonl"
            lines = [
                json.dumps({"seq": i, "level": "debug", "event": "heartbeat", "worker": "w1"})
                for i in range(1, 35)
            ]
            lines[12] = '{"seq":13,"level":"error","event":"timeout","ms":5000}'
            lines[24] = "{broken-json-line"
            p.write_text("\n".join(lines) + "\n", encoding="utf-8")

            res = audit_tokens.audit_file(p, include_digest=True)
            self.assertEqual(res["kind"], "jsonl")
            self.assertEqual(res["signal_count"], 2)
            self.assertEqual(res["signal_lines"], [13, 25])
            self.assertIn("L13:", res["digest"])
            self.assertIn("L25: {broken-json-line", res["digest"])

    def test_crlf_and_lf_inputs_produce_identical_deterministic_metrics(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            base_lines = [f"test suite::case_{i:03d} ... ok" for i in range(80)]
            base_lines.insert(40, "test suite::critical_check ... FAILED")
            base_lines.append("test result: FAILED. 79 passed; 1 failed")

            lf_path = Path(tmpdir) / "lf.log"
            crlf_path = Path(tmpdir) / "crlf.log"
            lf_path.write_bytes(("\n".join(base_lines) + "\n").encode("utf-8"))
            crlf_path.write_bytes(("\r\n".join(base_lines) + "\r\n").encode("utf-8"))

            r_lf = audit_tokens.audit_file(lf_path, include_digest=True)
            r_crlf = audit_tokens.audit_file(crlf_path, include_digest=True)

            self.assertEqual(r_lf["raw_bytes"], r_crlf["raw_bytes"])
            self.assertEqual(r_lf["digest_bytes"], r_crlf["digest_bytes"])
            self.assertEqual(r_lf["reduction_pct"], r_crlf["reduction_pct"])
            self.assertEqual(r_lf["digest"], r_crlf["digest"])


if __name__ == "__main__":
    unittest.main()
