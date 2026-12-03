# Deterministic Multi-Agent Harness Lite Kit — `v1.0` (MIT)

This free MIT release packages four small, runnable building blocks we use alongside [`xgbtxy/ap` (`v2.93.0`)](https://github.com/xgbtxy/ap/releases/tag/v2.93.0) to reduce context-window waste and prevent parallel coding agents from colliding on the same files.

Everything runs offline with zero external services, zero third-party Python packages, and reproducible local scripts.

## What Is Included

- **`01-sieve-recipes/` — Lossless FTS5 Log & JSONL Digestion**
  - Includes a `597`-line synthetic `cargo test` failure log (`32,258 B`) and a `150`-line CI JSONL trace (`26,552 B`), each with two buried assertion failures.
  - Cross-platform scripts (`demo_sieve.ps1` and `demo_sieve.sh`) run inside an isolated temporary folder and show real compression (`95.9%` on the Cargo log -> `1,307 B`; `95.1%` on the JSONL trace -> `1,293 B`), FTS5 search (`8.04 ms`), and lossless `ap sieve peek` recovery.
- **`02-task-dag-kit/` — Disjoint Multi-Agent Task-DAG Validator**
  - Draft 2020-12 JSON Schema (`task_dag.schema.json`) + three ready-to-use templates (`refactor_dag.json`, `test_fix_dag.json`, `doc_sync_dag.json`).
  - Zero-dependency Python 3 CLI (`validate_dag.py`) enforcing schema enums, missing dependency checks, exact cycle-node detection (Kahn's sort), concurrent file/directory prefix ownership overlap detection (`src/auth/` vs `src/auth/jwt.rs`), active WIP caps (`--max-wip`, default `3`), and wave scheduling (`--json` supported).
  - Verified by a `14`-test `unittest` suite (`test_validate_dag.py`) covering valid schedules and negative controls.
- **`03-hashline-and-leases/` — Hashline Edits, TTL Leases & Budgeted Recall**
  - Live-verified copy-paste commands for `ap splice --hashline --stdin --test --rollback-on-test-fail`, `ap baton claim|release|resume`, and `ap recall match --budget-tokens`.
- **`04-reproducible-bench/` — 30-Second Local Benchmark Check**
  - Guide plus PowerShell and Bash runners (`run_bench_check.ps1` / `run_bench_check.sh`) for `ap bench`, highlighting the built-in `<1.2 KB` short-output negative control (`70 B` -> `118 B`, `0.0%` saved) so you know when not to wrap a command.

## Quick Verification After Downloading

```bash
python3 -m unittest discover -s ./02-task-dag-kit -v
bash ./01-sieve-recipes/demo_sieve.sh
bash ./04-reproducible-bench/run_bench_check.sh
```

## Links & Feedback

- Core Rust CLI (`ap`, MIT): [github.com/xgbtxy/ap](https://github.com/xgbtxy/ap)
- Questions, edge-case CI logs that break digestion, or ideas for extra DAG checks: open an issue or discussion on [`github.com/xgbtxy/ap`](https://github.com/xgbtxy/ap/issues).
