# Module 01: FTS5 Log & JSONL Sieve Recipes

Large test logs and CI event streams burn thousands of input tokens on repetitive `ok` lines and heartbeats while hiding the two lines that actually failed. `ap sieve` archives the raw stream losslessly in a local SQLite FTS5 store (`.sieve/`) and emits a compact deterministic digest with an archive ID for exact slice recovery (`ap sieve peek`) and sub-10ms cross-archive search (`ap sieve search`).

All commands below were verified against `ap 2.93.0`.

## Measured Results on Included Samples

Measured by running `./demo_sieve.ps1` against the two synthetic logs included in this folder on `ap 2.93.0`:

| Sample File | Lines | Raw Bytes (~Tokens) | Digest Bytes (~Tokens) | Reduction | Mode | Signal Preserved |
|---|---:|---:|---:|---:|---|---|
| `./sample_cargo_test_fail.log` | 597 | 32,258 B (~8,065 tok) | 1,307 B (~327 tok) | **95.9%** | `test` | Both buried assertion failures (`rounding.rs:118:9`, `settlement.rs:241:13`) + runner summaries |
| `./sample_ci_events.jsonl` | 150 | 26,552 B (~6,638 tok) | 1,293 B (~324 tok) | **95.1%** | `jsonl` | Inferred schema, event counts (`heartbeat: 118`, `metric: 30`, `assertion_failed: 2`), both error records (`L58`, `L117`) |

Cross-archive FTS5 search (`ap sieve search "idempotency_key"`) matched both archives in **8.04 ms**.

### Reproduce Locally (Zero Repo Pollution)

Both scripts run inside a temporary directory and delete `.sieve/` on exit:

```bash
# macOS / Linux / Git Bash
bash ./demo_sieve.sh
```

```powershell
# Windows / PowerShell 7
pwsh -NoProfile -File .\demo_sieve.ps1
```

## Copy-Paste Recipes

### 1. Wrap Any Noisy Build or Test Command

```bash
# Captures stdout + stderr + exit code losslessly; prints compact digest
ap sieve run -- cargo test --workspace
ap sieve run -- pytest -vv
ap sieve run -- npm test
```

If you also need UTF-8 output locking, wall-clock process-tree timeouts, or secret scrubbing on Windows/macOS, use `ap exec` (auto-applies sieve compression on large outputs unless `--raw` is passed):

```bash
ap exec --cwd /tmp/demo-repo --timeout 120 --scrub -- cargo test --workspace
```

### 2. Pipe API JSON, JSONL/NDJSON, or Saved CI Logs

```bash
# POSIX bash/zsh
ap sieve pipe --label ci-events < ./sample_ci_events.jsonl
curl -s https://api.example.com/v1/events.jsonl | ap sieve pipe --label api-events

# Structured JSON output (useful for harness scripts)
ap sieve pipe --label cargo-test --json < ./sample_cargo_test_fail.log
```

### 3. Search Across All Archived Session Outputs (<10ms FTS5)

```bash
ap sieve search "idempotency_key" --limit 8
ap sieve search "panicked" --json
```

### 4. Losslessly Peek Exact Slices (Zero Re-Execution)

Every digest footer includes a content-addressed archive ID (for example `d95cb2cc5f` or `adc4cc9ef8`):

```bash
# Exact line slice
ap sieve peek <archive-id> --lines 529:545

# Regex match with surrounding context lines (case-insensitive by default)
ap sieve peek <archive-id> --grep "panicked|assertion" -C 3 --max-hits 10

# Extract one JSON/JSONL record cleanly (0-indexed for JSONL lines)
ap sieve peek <archive-id> --json-path "57" --pretty

# Emit unprefixed raw lines safe to pipe into python/jq
ap sieve peek <archive-id> --lines 58:58 --raw | python3 -m json.tool
```

### 5. Keep `.sieve/` Bounded on Disk

```bash
# Keep store under 32 MiB, remove archives older than 24 hours, and VACUUM SQLite
ap sieve prune --max-mb 32 --max-age-hours 24 --vacuum --json
```

## Practical Trade-Offs & Edge Cases

- **Do not wrap short commands (<1.2 KB)**: `ap sieve` passes short output through with a small metadata footer (`118 B` vs `70 B` in `ap bench`'s built-in negative control). For `git status -s` or 10-line unit tests, run the command directly or pass `ap exec --raw`.
- **Mixed compiler warnings + test failures in one `cargo test` run**: If `cargo test` prints `warning:` / `error: test failed` lines in the same stream, `ap sieve` enters `compiler` mode to prioritize compiler errors first (~98%+ reduction). The raw test failures remain archived—pull them immediately with `ap sieve peek <archive-id> --grep "panicked|assertion" -C 3` without re-running `cargo test`.
- **Keep `.sieve/` out of Git**: Add `.sieve/` to `.gitignore` in working repositories.
