# Module 03: Hashline Edits, Resource Leases & Budgeted Recall

Multi-agent coding sessions usually fail from three concrete mechanics:
1. **Stale patches**: two workers or a stale context window edit lines that already shifted.
2. **File collisions**: two workers edit the same module concurrently.
3. **Context amnesia / rule bloat**: compacting a long conversation drops verified facts, while dumping every repo rule into `AGENTS.md` burns tokens on every turn.

Below are copy-paste workflows using `ap splice`, `ap baton`, and `ap recall`. Every flag and behavior below was verified directly against `ap 2.93.0`. Replace `/tmp/demo-repo` with your repository path.

---

## 1. Content-Hashed Line Anchors (`ap splice --hashline`)

### Step 1: Read with `L:HH` Content-Hashed Line Anchors

```bash
cd /tmp/demo-repo
ap splice view src/calc.py --hashline
```

Example output:

```text
# src/calc.py :: <full> [L1-L2]
1:34|def add(a: int, b: int) -> int:
2:bc|    return a - b
```

To read only one function or method instead of the entire file:

```bash
ap splice view src/ledger.rs --symbol Settlement.apply --hashline
```

### Step 2: Apply Atomically + Verify Tests + Auto-Rollback on Failure

Passing `--hashline` enforces fail-closed verification: if line 2's content hash no longer matches `bc`, `ap splice apply` rejects the edit immediately (`exit 1`, `"rolled_back": true`) and tells you the actual hash so you never overwrite concurrent changes.

**POSIX bash/zsh:**

```bash
ap splice apply --cwd /tmp/demo-repo --stdin --hashline \
  --test --test-cmd "python3 -m unittest test_calc.py" \
  --rollback-on-test-fail --json <<'EOF'
@@ FILE: src/calc.py
<<<
2:bc|    return a - b
===
    return a + b
>>>
EOF
```

**PowerShell (`pwsh`):**

```powershell
@'
@@ FILE: src/calc.py
<<<
2:bc|    return a - b
===
    return a + b
>>>
'@ | ap splice apply --cwd /tmp/demo-repo --stdin --hashline `
  --test --test-cmd "python -X utf8 -m unittest test_calc.py" `
  --rollback-on-test-fail --json
```

### Verified Failure Modes (Fail-Closed)

- **Stale anchor (`exit 1`)**: If the file changed since your last read (`expected ff, actual bc`), `ap splice apply` writes nothing and returns `"ok": false, "rolled_back": true`.
- **Failing test (`exit 1`)**: With `--rollback-on-test-fail`, if `--test-cmd` exits non-zero, `ap` restores the pre-edit file contents automatically (`"reason": "post_apply_check_or_test_failed", "rolled_back": true`).
- **Manual fallback**: Even without `--rollback-on-test-fail`, `ap undo` restores files from the most recent edit snapshot (works even outside Git).

---

## 2. Multi-Agent File Leases & Compaction-Proof Handoffs (`ap baton`)

Combine static DAG ownership checks (Module 02) with runtime TTL leases so concurrent workers cannot collide on a shared file or resource.

### Acquire, Inspect, and Release a TTL Lease

```bash
cd /tmp/demo-repo

# Worker A claims an exclusive 5-minute (300s) lease
ap baton claim "src/auth/" --owner "worker-a" --ttl 300 --note "JWT rotation fix" --json
# -> exit 0, {"ok": true, "status": "acquired", ...}

# Worker B attempts to claim the same resource while Worker A's lease is live
ap baton claim "src/auth/" --owner "worker-b" --ttl 300 --json
# -> exit 2, {"ok": false, "status": "held", "held_by": "worker-a", "remaining_secs": 300, ...}

# Inspect active and expired leases
ap baton claims --json

# Worker A releases the lease after tests pass
ap baton release "src/auth/" --owner "worker-a" --json
```

When parallel workers operate in separate `git worktree` checkouts of the same repo, add `--shared-worktree` to every `ap baton` command so all worktrees coordinate through the primary repository's `.baton/` directory:

```bash
ap baton claim "src/auth/" --owner "worker-a" --ttl 300 --shared-worktree --json
```

### Save & Resume Compaction-Proof State (<500 Tokens)

```bash
# Record goal, constraints, and immediate next action
ap baton set \
  --goal "Fix retry jitter in HTTP client" \
  --constraint "Keep public signature unchanged" \
  --next "Add deterministic jitter unit test"

# Record verified ground-truth facts and falsified dead-ends (prevents repeat loops)
ap baton fact "Retries cluster because jitter range was [0, 0]" --ref "src/client.rs:88"
ap baton deadend "Raising max_retries masked the 429 burst" --reason "Latency doubled in load test"

# Resume cleanly in a fresh session or different agent within a hard token cap
ap baton resume --max-tokens 480
```

---

## 3. Token-Budgeted Micro-Rule Retrieval (`ap recall`)

Instead of loading hundreds of static rules into every prompt, store path- and topic-triggered micro-rules in SQLite FTS5 and inject only the top matches under an explicit token cap.

```bash
# Store a file-bound gotcha (optionally pass --store /tmp/demo-repo/.recall/vault.db)
ap recall add \
  --triggers "src/auth/*,jwt,refresh" \
  --rule "Refresh tokens rotate once; never retry 401 with the old token." \
  --kind gotcha \
  --file "src/auth/token.rs"

# Store a dead-end constraint (recall reserves a negative slot when --top >= 2)
ap recall add \
  --triggers "src/auth/*,retry,401" \
  --rule "Do not cache refresh responses in middleware; breaks single-use rotation." \
  --kind deadend

# Retrieve only relevant rules within a 150-token budget (<2ms via bundled FTS5)
ap recall match \
  --query "fix 401 refresh loop" \
  --files "src/auth/token.rs" \
  --top 3 \
  --budget-tokens 150
```

### Maintenance & Staleness Checks

```bash
# Rank rules using empirical feedback (helpful | unhelpful | obsolete)
ap recall feedback <rule-id> --outcome helpful --note "Prevented stale-token retry bug"

# Detect or prune rules whose bound source files changed on disk
ap recall verify --json
ap recall verify --prune-stale --json
```

Add `.baton/` and `.recall/` to `.gitignore` if you want session capsules and local vaults kept out of version control.
