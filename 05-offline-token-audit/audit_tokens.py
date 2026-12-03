#!/usr/bin/env python3
"""Zero-install offline token-waste auditor for coding-agent logs and JSONL streams.

Runs with Python 3 standard library only (no `ap` binary or third-party packages
required). Measures raw vs. failure-preserving digest sizes, estimated token
counts (ceil(bytes / 4)), reduction percentages, and honest negative-control
overhead for tiny outputs (<1.2 KB).
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

MODULE_DIR = Path(__file__).resolve().parent
KIT_ROOT = MODULE_DIR.parent

DEFAULT_THRESHOLD_BYTES = 1200
DEFAULT_WRAPPER_OVERHEAD_BYTES = 48

_ERROR_LINE_RE = re.compile(
    r"\b(FAILED|FAIL|ERROR|AssertionError|TypeError|ValueError|RuntimeError|"
    r"DATA RACE|panicked at|Traceback|Exception|exit status [1-9])\b"
    r"|^\s*(E\s+|error(\[E\d+\])?:|--- FAIL:|assertion\b|left:|right:|"
    r"expected\b|Previous read at|Write at)",
    re.IGNORECASE,
)

_SUMMARY_LINE_RE = re.compile(
    r"^(test result:|===+ .* ===+|failures:|---- .* stdout ----|"
    r"FAIL\t|FAIL$|short test summary|exit status|WARNING: DATA RACE)",
    re.IGNORECASE,
)

_NOISE_LINE_RE = re.compile(
    r"^\s*(Compiling |Downloading |Checking |Finished `|Running unittests|"
    r"test .+ \.\.\. ok$|.+ PASSED \[\s*\d+%\]$|=== RUN\s+|--- PASS:|"
    r"ok\s+\t|go: downloading |platform |cachedir:|rootdir:|plugins:|"
    r"collected \d+ items|# |Doc-tests )",
    re.IGNORECASE,
)

_CONTEXT_CONTINUATION_RE = re.compile(
    r"^\s+(at |crates/|tests/|src/|pkg/|left:|right:|expected|\+|note:|\w+::)"
)

_ERROR_LEVELS = {"error", "fatal", "critical", "warn", "warning"}


def estimate_tokens(byte_count: int) -> int:
    """Deterministic token estimate using ceil(bytes / 4)."""
    if byte_count <= 0:
        return 0
    return math.ceil(byte_count / 4)


def normalize_text(raw_text: str) -> str:
    """Normalize CRLF/CR to LF for cross-platform deterministic byte accounting."""
    return raw_text.replace("\r\n", "\n").replace("\r", "\n")


def utf8_len(text: str) -> int:
    return len(text.encode("utf-8"))


def _is_jsonl_stream(path: Path, lines: Sequence[str]) -> bool:
    non_empty = [ln.strip() for ln in lines if ln.strip()]
    if not non_empty:
        return False
    if path.suffix.lower() == ".jsonl":
        try:
            obj = json.loads(non_empty[0])
            return isinstance(obj, dict)
        except json.JSONDecodeError:
            return False
    sample = non_empty[: min(5, len(non_empty))]
    for ln in sample:
        if not (ln.startswith("{") and ln.endswith("}")):
            return False
        try:
            if not isinstance(json.loads(ln), dict):
                return False
        except json.JSONDecodeError:
            return False
    return True


def _sieve_jsonl(
    lines: Sequence[str],
) -> Tuple[str, Dict[str, Any]]:
    """Summarize JSONL schema/counts while keeping 100% of error/failure records."""
    parsed_count = 0
    malformed_lines: List[int] = []
    key_set: set[str] = set()
    level_counts: Counter[str] = Counter()
    event_counts: Counter[str] = Counter()
    preserved_errors: List[Dict[str, Any]] = []
    digest_lines: List[str] = []

    for lineno, raw_line in enumerate(lines, start=1):
        stripped = raw_line.strip()
        if not stripped:
            continue
        try:
            record = json.loads(stripped)
        except json.JSONDecodeError:
            malformed_lines.append(lineno)
            preserved_errors.append({"line": lineno, "raw": stripped})
            continue
        if not isinstance(record, dict):
            malformed_lines.append(lineno)
            preserved_errors.append({"line": lineno, "raw": stripped})
            continue

        parsed_count += 1
        key_set.update(str(k) for k in record.keys())

        level = str(record.get("level", "")).strip().lower()
        event = str(record.get("event", "")).strip().lower()
        status = str(record.get("status", "")).strip().lower()

        if level:
            level_counts[level] += 1
        if event:
            event_counts[event] += 1

        is_signal = (
            level in _ERROR_LEVELS
            or "fail" in event
            or "error" in event
            or "panic" in event
            or status in {"failed", "error", "panic"}
        )
        if is_signal:
            preserved_errors.append({"line": lineno, "record": record})

    sorted_keys = sorted(key_set)
    digest_lines.append(
        f"[jsonl-digest] records={parsed_count} malformed={len(malformed_lines)} "
        f"signals={len(preserved_errors)}"
    )
    digest_lines.append(f"schema_keys: {', '.join(sorted_keys)}")
    if level_counts:
        levels_fmt = ", ".join(f"{k}={level_counts[k]}" for k in sorted(level_counts))
        digest_lines.append(f"levels: {levels_fmt}")
    if event_counts:
        events_fmt = ", ".join(f"{k}={event_counts[k]}" for k in sorted(event_counts))
        digest_lines.append(f"events: {events_fmt}")

    if preserved_errors:
        digest_lines.append("preserved_signals:")
        for item in preserved_errors:
            if "record" in item:
                compact = json.dumps(
                    item["record"], separators=(",", ":"), ensure_ascii=False
                )
            else:
                compact = str(item["raw"])
            digest_lines.append(f"  L{item['line']}: {compact}")

    digest_text = "\n".join(digest_lines) + "\n"
    meta = {
        "kind": "jsonl",
        "record_count": parsed_count,
        "malformed_lines": malformed_lines,
        "schema_keys": sorted_keys,
        "level_counts": dict(sorted(level_counts.items())),
        "event_counts": dict(sorted(event_counts.items())),
        "signal_count": len(preserved_errors),
        "signal_lines": [int(item["line"]) for item in preserved_errors],
    }
    return digest_text, meta


def _sieve_text_log(lines: Sequence[str]) -> Tuple[str, Dict[str, Any]]:
    """Collapse repetitive build/pass lines while preserving all failure frames."""
    total_lines = len(lines)
    if total_lines == 0:
        return "", {"kind": "log", "signal_count": 0, "signal_lines": []}

    keep = [False] * total_lines
    signal_lines: List[int] = []
    in_failure_block = False

    for i, line in enumerate(lines):
        stripped = line.strip()
        if not stripped:
            if in_failure_block:
                in_failure_block = False
            continue

        if _SUMMARY_LINE_RE.search(line):
            keep[i] = True
            if stripped.lower().startswith("failures:") or stripped.startswith("---- "):
                in_failure_block = True
            if re.search(r"FAILED|DATA RACE", line, re.IGNORECASE):
                signal_lines.append(i + 1)
            continue

        if _ERROR_LINE_RE.search(line):
            keep[i] = True
            signal_lines.append(i + 1)
            in_failure_block = True
            if i + 1 < total_lines and lines[i + 1].strip() and not _NOISE_LINE_RE.search(lines[i + 1]):
                keep[i + 1] = True
            if i + 2 < total_lines and _CONTEXT_CONTINUATION_RE.search(lines[i + 2]):
                keep[i + 2] = True
            continue

        if in_failure_block and not _NOISE_LINE_RE.search(line):
            keep[i] = True

    if not signal_lines:
        for h in range(min(3, total_lines)):
            if lines[h].strip():
                keep[h] = True
        for t in range(max(0, total_lines - 3), total_lines):
            if lines[t].strip():
                keep[t] = True

    out_lines: List[str] = []
    idx = 0
    while idx < total_lines:
        if keep[idx]:
            out_lines.append(lines[idx])
            idx += 1
        else:
            start = idx
            while idx < total_lines and not keep[idx]:
                idx += 1
            skipped = idx - start
            if skipped >= 3:
                out_lines.append(
                    f"[... {skipped} lines collapsed (L{start + 1}-L{idx}) ...]"
                )
            else:
                for k in range(start, idx):
                    if lines[k].strip() and not _NOISE_LINE_RE.search(lines[k]):
                        out_lines.append(lines[k])

    digest_text = "\n".join(out_lines) + ("\n" if out_lines else "")
    meta = {
        "kind": "log",
        "signal_count": len(signal_lines),
        "signal_lines": signal_lines,
    }
    return digest_text, meta


def audit_file(
    path: Path,
    *,
    threshold_bytes: int = DEFAULT_THRESHOLD_BYTES,
    wrapper_overhead_bytes: int = DEFAULT_WRAPPER_OVERHEAD_BYTES,
    include_digest: bool = False,
) -> Dict[str, Any]:
    """Audit a single file and return deterministic raw vs. digest metrics."""
    raw_text = normalize_text(path.read_text(encoding="utf-8", errors="replace"))
    lines = raw_text.splitlines()
    raw_bytes = utf8_len(raw_text)
    raw_tokens = estimate_tokens(raw_bytes)

    is_negative_control = 0 < raw_bytes < threshold_bytes
    if is_negative_control:
        # Honest negative control: wrapping tiny stdout adds wrapper metadata overhead.
        footer = f"[ap-sieve: raw={raw_bytes}B < {threshold_bytes}B; use raw mode]\n"
        digest_text = raw_text + footer
        digest_bytes = raw_bytes + wrapper_overhead_bytes
        meta: Dict[str, Any] = {
            "kind": "negative_control",
            "signal_count": 0,
            "signal_lines": [],
        }
        warning: Optional[str] = (
            f"Negative control: raw size ({raw_bytes} B) is below {threshold_bytes} B "
            f"break-even threshold; wrapping adds +{wrapper_overhead_bytes} B metadata "
            f"overhead ({digest_bytes} B total). Run directly or pass `ap exec --raw`."
        )
        recommendation = "USE_RAW"
    elif _is_jsonl_stream(path, lines):
        digest_text, meta = _sieve_jsonl(lines)
        digest_bytes = utf8_len(digest_text)
        warning = None
        recommendation = "SIEVE"
    else:
        digest_text, meta = _sieve_text_log(lines)
        digest_bytes = utf8_len(digest_text)
        warning = None
        recommendation = "SIEVE"

    digest_tokens = estimate_tokens(digest_bytes)
    saved_bytes = raw_bytes - digest_bytes
    overhead_bytes = max(0, digest_bytes - raw_bytes)
    if raw_bytes > 0:
        reduction_pct = round((saved_bytes / raw_bytes) * 100.0, 1)
    else:
        reduction_pct = 0.0
    effective_reduction_pct = max(0.0, reduction_pct)

    result: Dict[str, Any] = {
        "file": path.name,
        "path": path.as_posix(),
        "kind": meta["kind"],
        "raw_lines": len(lines),
        "digest_lines": len(digest_text.splitlines()),
        "raw_bytes": raw_bytes,
        "digest_bytes": digest_bytes,
        "saved_bytes": saved_bytes,
        "overhead_bytes": overhead_bytes,
        "raw_tokens": raw_tokens,
        "digest_tokens": digest_tokens,
        "reduction_pct": reduction_pct,
        "effective_reduction_pct": effective_reduction_pct,
        "is_negative_control": is_negative_control,
        "recommendation": recommendation,
        "warning": warning,
        "signal_count": meta["signal_count"],
        "signal_lines": meta["signal_lines"],
    }
    if meta["kind"] == "jsonl":
        result["record_count"] = meta["record_count"]
        result["schema_keys"] = meta["schema_keys"]
        result["level_counts"] = meta["level_counts"]
        result["event_counts"] = meta["event_counts"]
    if include_digest:
        result["digest"] = digest_text
    return result


def default_fixture_paths() -> List[Path]:
    return [
        KIT_ROOT / "01-sieve-recipes" / "sample_cargo_test_fail.log",
        KIT_ROOT / "01-sieve-recipes" / "sample_ci_events.jsonl",
        MODULE_DIR / "sample_short_status.log",
    ]


def audit_paths(
    paths: Sequence[Path],
    *,
    threshold_bytes: int = DEFAULT_THRESHOLD_BYTES,
    wrapper_overhead_bytes: int = DEFAULT_WRAPPER_OVERHEAD_BYTES,
    include_digest: bool = False,
) -> Dict[str, Any]:
    """Audit multiple files and compute an aggregate deterministic report."""
    missing = [p for p in paths if not p.is_file()]
    if missing:
        return {
            "ok": False,
            "error": "MISSING_FILE",
            "missing_paths": [p.as_posix() for p in missing],
            "results": [],
        }

    results = [
        audit_file(
            p,
            threshold_bytes=threshold_bytes,
            wrapper_overhead_bytes=wrapper_overhead_bytes,
            include_digest=include_digest,
        )
        for p in paths
    ]

    sieve_targets = [r for r in results if not r["is_negative_control"]]
    total_raw_bytes = sum(r["raw_bytes"] for r in sieve_targets)
    total_digest_bytes = sum(r["digest_bytes"] for r in sieve_targets)
    total_raw_tokens = sum(r["raw_tokens"] for r in sieve_targets)
    total_digest_tokens = sum(r["digest_tokens"] for r in sieve_targets)
    sieve_reduction_pct = (
        round(((total_raw_bytes - total_digest_bytes) / total_raw_bytes) * 100.0, 1)
        if total_raw_bytes > 0
        else 0.0
    )
    negative_controls = [r for r in results if r["is_negative_control"]]

    return {
        "ok": True,
        "tool": "ap-harness-lite/05-offline-token-audit",
        "version": "1.1.0",
        "threshold_bytes": threshold_bytes,
        "wrapper_overhead_bytes": wrapper_overhead_bytes,
        "results": results,
        "summary": {
            "files_audited": len(results),
            "sieve_eligible_files": len(sieve_targets),
            "negative_control_files": len(negative_controls),
            "sieve_raw_bytes": total_raw_bytes,
            "sieve_digest_bytes": total_digest_bytes,
            "sieve_raw_tokens": total_raw_tokens,
            "sieve_digest_tokens": total_digest_tokens,
            "sieve_tokens_saved": total_raw_tokens - total_digest_tokens,
            "sieve_reduction_pct": sieve_reduction_pct,
        },
    }


def format_report(report: Dict[str, Any]) -> str:
    if not report.get("ok"):
        missing = ", ".join(report.get("missing_paths", []))
        return f"ERROR ({report.get('error', 'FAILED')}): missing file(s): {missing}"

    lines = [
        "ap-harness-lite v1.1.0 — Offline Token-Waste Audit (zero external deps)",
        "-" * 85,
        f"{'Fixture':<30} {'Kind':<17} {'Raw B (tok)':>14} {'Digest B (tok)':>14} {'Delta':>7}  Action",
        "-" * 85,
    ]
    warnings: List[str] = []
    for r in report["results"]:
        raw_col = f"{r['raw_bytes']:,} ({r['raw_tokens']:,})"
        dig_col = f"{r['digest_bytes']:,} ({r['digest_tokens']:,})"
        if r["overhead_bytes"] > 0:
            delta_col = f"+{r['overhead_bytes']}B"
        else:
            delta_col = f"-{r['effective_reduction_pct']:.1f}%"
        lines.append(
            f"{r['file']:<30} {r['kind']:<17} {raw_col:>14} {dig_col:>14} {delta_col:>7}  {r['recommendation']}"
        )
        if r.get("warning"):
            warnings.append(f"  [!] {r['file']}: {r['warning']}")

    s = report["summary"]
    lines.append("-" * 85)
    lines.append(
        f"Sieve-eligible subtotal ({s['sieve_eligible_files']} files): "
        f"{s['sieve_raw_bytes']:,} B (~{s['sieve_raw_tokens']:,} tok) -> "
        f"{s['sieve_digest_bytes']:,} B (~{s['sieve_digest_tokens']:,} tok) "
        f"[-{s['sieve_reduction_pct']:.1f}%, {s['sieve_tokens_saved']:,} tokens saved]"
    )
    if warnings:
        lines.append("")
        lines.append("Negative-control warnings (honest break-even guard):")
        lines.extend(warnings)
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Offline token-waste auditor for coding-agent logs and JSONL streams "
            "(Python 3 stdlib only, no `ap` install required)."
        )
    )
    parser.add_argument(
        "paths",
        nargs="*",
        help="Optional log/JSONL files to audit (defaults to the 3 bundled Lite Kit fixtures).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Emit strict machine-readable JSON output.",
    )
    parser.add_argument(
        "--include-digest",
        action="store_true",
        help="Include full sieved digest text in JSON output.",
    )
    parser.add_argument(
        "--threshold-bytes",
        type=int,
        default=DEFAULT_THRESHOLD_BYTES,
        help=f"Negative-control byte threshold (default: {DEFAULT_THRESHOLD_BYTES}).",
    )
    parser.add_argument(
        "--wrapper-overhead-bytes",
        type=int,
        default=DEFAULT_WRAPPER_OVERHEAD_BYTES,
        help=f"Wrapper metadata overhead for tiny outputs (default: {DEFAULT_WRAPPER_OVERHEAD_BYTES}).",
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    targets = [Path(p) for p in args.paths] if args.paths else default_fixture_paths()

    report = audit_paths(
        targets,
        threshold_bytes=args.threshold_bytes,
        wrapper_overhead_bytes=args.wrapper_overhead_bytes,
        include_digest=args.include_digest,
    )

    if args.as_json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        stream = sys.stdout if report["ok"] else sys.stderr
        print(format_report(report), file=stream)

    return 0 if report["ok"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
