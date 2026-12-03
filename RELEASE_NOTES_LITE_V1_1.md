# Deterministic Multi-Agent Harness Lite Kit — `v1.1.0` (MIT)

`v1.1.0` adds **Module 05 (`05-offline-token-audit/`)**, a zero-install Python 3 stdlib token-waste auditor you can run in under `0.1s` without installing `ap` first, expands GitHub Actions CI across Ubuntu and Windows to **24/24 unit tests**, and removes stale bytecode files from version control.

## What Is New in `v1.1.0`

- **New Module 05: `05-offline-token-audit/`**
  - `audit_tokens.py` (Python 3 stdlib only, zero external packages): audits the bundled `sample_cargo_test_fail.log` (`32,258 B` -> `1,449 B`, `-95.5%`), `sample_ci_events.jsonl` (`26,552 B` -> `987 B`, `-96.3%`), and a bundled `70 B` short-stdout negative control (`sample_short_status.log` -> `118 B`, `+48 B` overhead warning) — or any custom log files you pass on the CLI.
  - Emits exact byte counts, `ceil(bytes / 4)` token estimates, signal preservation counts, honest `<1.2 KB` break-even warnings, and strict `--json` output (exit `2` on missing files).
  - `test_audit_tokens.py`: `10` strict `unittest` cases verifying Cargo failure preservation, JSONL schema + `L58`/`L117` error preservation, malformed JSONL resilience, CRLF/LF determinism, positive overhead on the negative control, and `--json` + exit-code contracts.
- **Expanded Cross-Platform CI (`ubuntu-latest` + `windows-latest`)**
  - Runs all `24` unit tests (`14` Task-DAG tests in Module 02 + `10` offline audit tests in Module 05), validates all 3 bundled DAG templates, and runs CLI + `--json` smoke checks.
- **Repository Hygiene & Updated Docs**
  - Added `.gitignore` and removed tracked `__pycache__/*.pyc` artifacts from `02-task-dag-kit/`.
  - Linked live `xgbtxy.github.io` Hub, Essay #1, Essay #2, `/tip.html`, and the `PLBVbhUxEeai4` YouTube playlist while preserving `.github/FUNDING.yml`.

## Quick Verification After Downloading

```bash
python3 ./05-offline-token-audit/audit_tokens.py
python3 -m unittest discover -s ./02-task-dag-kit -v
python3 -m unittest discover -s ./05-offline-token-audit -v
```

## Links

- Core Rust CLI (`xgbtxy/ap`, MIT): [github.com/xgbtxy/ap](https://github.com/xgbtxy/ap)
- Interactive Token Estimator & `ap sieve` Playground: [xgbtxy.github.io](https://xgbtxy.github.io/)
- Essay #1: [xgbtxy.github.io/essays/deterministic-harness.html](https://xgbtxy.github.io/essays/deterministic-harness.html)
- Essay #2: [xgbtxy.github.io/essays/zero-fp-oss-and-ietf-errata.html](https://xgbtxy.github.io/essays/zero-fp-oss-and-ietf-errata.html)
- Optional Coffee Support (BEP20): [xgbtxy.github.io/tip.html](https://xgbtxy.github.io/tip.html)
