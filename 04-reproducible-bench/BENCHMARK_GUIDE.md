# Module 04: Reproducible 30-Second Benchmark Verification

Do not trust numbers in a README or blog post—run the built-in benchmark suite on your own machine.

`ap bench` ships inside the single `ap` binary with deterministic workloads **and built-in negative controls** so you can verify both the wins and the cases where wrapping adds overhead.

## Quick Run (30 Seconds)

### Option A: Raw CLI Command

```bash
ap bench --out /tmp/ap_bench_results.json
```

### Option B: Summary Runner Scripts (Included)

Runs `ap bench` in an isolated temporary path (or to a path you specify) and prints a compact summary table including the negative control:

```bash
# macOS / Linux / Git Bash
bash ./run_bench_check.sh
# Or keep the raw JSON artifact:
bash ./run_bench_check.sh /tmp/ap_bench_results.json
```

```powershell
# Windows / PowerShell 7
pwsh -NoProfile -File .\run_bench_check.ps1
# Or keep the raw JSON artifact:
pwsh -NoProfile -File .\run_bench_check.ps1 -OutPath .\bench_results.json
```

## What `ap bench` Measures

Every run writes a self-contained JSON report containing:

1. **`sieve_benchmarks`** (6 workloads):
   - 2,500-line CI/pytest log compression (`raw_bytes` -> `out_bytes`, `reduction_pct`, `latency_ms`, `signal_preserved`)
   - 400-record JSON API dump compression
   - 300-record JSONL stream + bundled SQLite FTS5 search latency
   - Noisy HTML page with JS/CSS + `<table>` extraction
   - ANSI-colored Cargo/rustc compiler diagnostics
   - **Negative control**: `<1.2 KB` short output passthrough (`raw_bytes: 70` -> `out_bytes: 118`, `reduction_pct: 0.0%`) proving that wrapping tiny outputs adds wrapper overhead instead of saving tokens.
2. **`atlas_real_scan_benchmark`**: Tree-sitter scan of a 64-module Rust corpus (`scan_latency_ms`, `raw_corpus_tokens_est` vs `atlas_map_tokens_est`, `orientation_reduction_pct`).
3. **`splice_surgeon_benchmark`**: Symbol-scoped read reduction (`full_module_tokens_est` vs `symbol_view_tokens_est`), atomic edit latency, CRLF preservation, AST check latency, and workspace AST rename latency.
4. **`recall_benchmark_200_rules` & `iosm_memory_benchmarks`**:
   - 200-rule vault vs monolithic `AGENTS.md` token injection (`avg_injected_tokens_top2`, `top1_recall_accuracy`)
   - 10,000-rule vault scaling (`median_query_latency_ms`, `p95_query_latency_ms`, `top1_recall_accuracy`)
   - Negative-slot dead-end surfacing (`deadend_surface_rate_pct`) and feedback ranking (`helpful_ranked_first`, `obsolete_suppressed`)
   - Baton graph handoff under the 500-token budget (`handoff_tokens_est`, `transitive_invalidation_ok`, `deadend_collision_detected`)
5. **`probe_microscope_benchmark`**: Reachable-file slicing latency and dead-file pruning rate.
6. **`idle_frontmatter_tokens_per_folder`**: Static skill metadata token footprint per module.

## Reference Run Snapshot (`ap 2.93.0`, x86_64)

Your latencies will vary with CPU, disk, and OS; byte/token reductions on the deterministic fixtures should match closely:

| Benchmark Group | Measured Output |
|---|---|
| `sieve`: 2,500-line CI/pytest log | `172,075 B` -> `724 B` (**99.6%** saved, `signal_preserved: true`) |
| `sieve`: 400-record JSON API dump | `107,906 B` -> `417 B` (**99.6%** saved, `signal_preserved: true`) |
| `sieve`: 300-record JSONL + FTS5 search | `19,100 B` -> `582 B` (**97.0%** saved, FTS5 search `<10ms`) |
| `sieve`: ANSI Cargo/rustc diagnostics | `26,583 B` -> `764 B` (**97.1%** saved, `mode: compiler`) |
| **`sieve` Negative Control (<1.2 KB short output)** | **`70 B` -> `118 B` (`0.0%` saved — wrapper adds +48 B)** |
| `atlas`: 64-module Rust Tree-sitter map | `42,338 tok` -> `483 tok` (**98.9%** saved) |
| `splice`: symbol view vs full module | `1,048 tok` -> `48 tok` (**95.4%** saved, `crlf_preserved: true`) |
| `recall`: 200 rules vs monolithic `AGENTS.md` | `6,880 tok` -> `47.8 tok` avg (**99.3%** saved, `20/20` top-1) |
| `recall`: 10,000-rule FTS5 scale | `20/20 (100%)` top-1, sub-2ms p95 |
| `baton`: graph handoff capsule | `457 tok` (`under_500_token_budget: true`) |

## Honest Caveats (When NOT to Use `ap`)

- **Tiny shell outputs (<1.2 KB)**: As the negative control shows, wrapping short stdout adds ~48 bytes of metadata footer. Call short commands directly or use `ap exec --raw`.
- **Single-file throwaway scripts (<80 lines)**: Reading a tiny file directly is faster and simpler than symbol slicing.
- **Unstructured prose logs where every line is unique**: FTS5 still archives and indexes the text losslessly, but compression ratio drops when there is no repetitive noise to fold.
- **Micro-benchmarks are not end-to-end LLM evals**: `ap bench` verifies deterministic local token reduction, correctness invariants, and latency. Measure real wall-clock task completion on your own repo before standardizing any workflow.
