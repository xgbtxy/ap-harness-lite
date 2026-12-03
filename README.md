# Deterministic Multi-Agent Harness Lite Kit (`v1.0`, MIT)

A free, self-contained companion bundle for [`xgbtxy/ap`](https://github.com/xgbtxy/ap) (`v2.93.0`). It packages four practical, zero-cloud building blocks that keep coding-agent sessions fast, bounded, and verifiable:

1. **`01-sieve-recipes/`** — Lossless SQLite FTS5 log & JSONL compression recipes, runnable PowerShell + Bash demo scripts, and two realistic synthetic CI logs (`597`-line `cargo test` failure log and `150`-line CI JSONL trace).
2. **`02-task-dag-kit/`** — Strict JSON Schema (Draft 2020-12) for disjoint multi-agent Task DAGs, three ready-to-use DAG templates (`refactor`, `test-fix`, `doc-sync`), a zero-dependency Python 3 validator + wave scheduler (`validate_dag.py`), and a `14`-test `unittest` suite.
3. **`03-hashline-and-leases/`** — Verified copy-paste workflows for content-hashed atomic edits (`ap splice --hashline --test --rollback-on-test-fail`), multi-agent TTL resource leases & `<500`-token handoffs (`ap baton`), and token-budgeted rule retrieval (`ap recall`).
4. **`04-reproducible-bench/`** — A 30-second guide and cross-platform runner scripts (`run_bench_check.ps1` / `run_bench_check.sh`) so you can run `ap bench` on your own machine—including its built-in negative control.

## 2-Minute Quickstart

**Prerequisites:**
- Python 3.9+ (for Module 02 `validate_dag.py`, zero third-party packages required)
- `ap` (`v2.93.0`+) in `PATH` for Modules 01, 03, and 04 — download from [`xgbtxy/ap` Releases (`v2.93.0`)](https://github.com/xgbtxy/ap/releases/tag/v2.93.0)

```bash
# 1. Validate the included multi-agent Task DAGs and run all 14 unit tests
python3 -m unittest discover -s ./02-task-dag-kit -v
python3 ./02-task-dag-kit/validate_dag.py ./02-task-dag-kit/refactor_dag.json

# 2. Measure lossless log + JSONL compression on the included sample logs (temp dir, zero repo clutter)
bash ./01-sieve-recipes/demo_sieve.sh          # macOS / Linux / Git Bash
# pwsh -NoProfile -File .\01-sieve-recipes\demo_sieve.ps1   # Windows / PowerShell 7

# 3. Verify `ap bench` numbers (including negative controls) on your own hardware
bash ./04-reproducible-bench/run_bench_check.sh
# pwsh -NoProfile -File .\04-reproducible-bench\run_bench_check.ps1
```

## Measured Numbers (Captured Live on `ap 2.93.0`)

| Included Sample / Benchmark | Raw Size | Compressed Output | Reduction | Notes |
|---|---:|---:|---:|---|
| `./01-sieve-recipes/sample_cargo_test_fail.log` (597 lines) | `32,258 B` (~8,065 tok) | `1,307 B` (~327 tok) | **95.9%** | Both buried assertion failures preserved; full context via `ap sieve peek` |
| `./01-sieve-recipes/sample_ci_events.jsonl` (150 lines) | `26,552 B` (~6,638 tok) | `1,293 B` (~324 tok) | **95.1%** | Schema + counts + both error lines (`L58`, `L117`) surfaced; FTS5 search in `8.04 ms` |
| `ap bench` negative control (`<1.2 KB` short stdout) | `70 B` (~18 tok) | `118 B` (~30 tok) | **0.0%** | Wrapper adds `+48 B` metadata footer—proof you should not wrap tiny outputs |

See [`01-sieve-recipes/RECIPES.md`](./01-sieve-recipes/RECIPES.md) and [`04-reproducible-bench/BENCHMARK_GUIDE.md`](./04-reproducible-bench/BENCHMARK_GUIDE.md) for full reproduction steps.

## Honest Trade-Offs (When NOT to Use `ap`)

- **Tiny commands (<1.2 KB stdout)**: Wrapping `git status -s` or short unit tests adds ~48 bytes of wrapper metadata. Run short commands directly or pass `ap exec --raw`.
- **Small single-file scripts (<80 lines)**: Reading a tiny file straight through is simpler than AST symbol slicing.
- **One-off solo edits**: You do not need Task DAG validation or `ap baton claim` leases when only one agent is editing one file sequentially.
- **Micro-benchmarks != end-to-end evals**: `ap bench` measures deterministic local token savings, AST/hashline safety, and sub-20ms latency. Always measure real task completion on your own codebase.

## Links & Short Demos

- Interactive Estimator & `ap sieve` Playground: [xgbtxy.github.io](https://xgbtxy.github.io/)
- Engineering Essay (*Deterministic Tool Substrates*): [xgbtxy.github.io/essays/deterministic-harness.html](https://xgbtxy.github.io/essays/deterministic-harness.html)
- Repository: [github.com/xgbtxy/ap](https://github.com/xgbtxy/ap)
- Release `v2.93.0`: [github.com/xgbtxy/ap/releases/tag/v2.93.0](https://github.com/xgbtxy/ap/releases/tag/v2.93.0)
- Short 1080p YouTube walkthroughs ([full playlist](https://www.youtube.com/playlist?list=PLBVbhUxEeai4), ~100s each):
  - Ep 1 — `xgbtxy/ap` overview: [youtube.com/watch?v=Hp-pmbqBHZ4](https://www.youtube.com/watch?v=Hp-pmbqBHZ4)
  - Ep 2 — RFC 8995 erratum & zero-FP workflow: [youtube.com/watch?v=Sax9i5ll4O8](https://www.youtube.com/watch?v=Sax9i5ll4O8)
  - Ep 3 — 4 deterministic Rust harness primitives: [youtube.com/watch?v=aOlWouYOrjU](https://www.youtube.com/watch?v=aOlWouYOrjU)
  - Ep 4 — `ap v2.93.0` benchmarks & file-lease shield: [youtube.com/watch?v=6-McvfAbmyo](https://www.youtube.com/watch?v=6-McvfAbmyo)
  - Ep 5 — 4 pure-Rust multi-agent architecture patterns: [youtube.com/watch?v=is67AvDaPtA](https://www.youtube.com/watch?v=is67AvDaPtA)

## Support

Licensed under [MIT](./LICENSE) and always free. If this kit saved you agent tokens or setup hours, voluntary tips (USDC / USDT on BNB Smart Chain BEP20) are welcome at [xgbtxy.github.io/tip.html](https://xgbtxy.github.io/tip.html)—a star or an issue with edge-case logs is just as appreciated. Open to small contract work on deterministic agent tooling via [GitHub Issues](https://github.com/xgbtxy/ap/issues).
