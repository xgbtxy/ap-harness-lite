#!/usr/bin/env bash
# Demonstrates lossless FTS5 log and JSONL compression with `ap sieve`.
# Runs inside an isolated temp directory so no `.sieve/` files remain in the kit folder.
set -euo pipefail

if ! command -v ap >/dev/null 2>&1; then
  echo "Error: 'ap' was not found in PATH. Install from https://github.com/xgbtxy/ap/releases/tag/v2.93.0" >&2
  exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CARGO_LOG="${SCRIPT_DIR}/sample_cargo_test_fail.log"
CI_JSONL="${SCRIPT_DIR}/sample_ci_events.jsonl"

for f in "${CARGO_LOG}" "${CI_JSONL}"; do
  if [[ ! -f "${f}" ]]; then
    echo "Missing sample file: ${f}" >&2
    exit 1
  fi
done

WORKDIR="$(mktemp -d)"
trap 'rm -rf "${WORKDIR}"' EXIT

echo "Using: $(ap --version)"
echo ""

PYTHON_BIN=""
for cand in python3 python; do
  if command -v "${cand}" >/dev/null 2>&1 && "${cand}" -c "import sys" >/dev/null 2>&1; then
    PYTHON_BIN="${cand}"
    break
  fi
done

extract_field() {
  local json="$1"
  local key="$2"
  if [[ -n "${PYTHON_BIN}" ]]; then
    printf '%s' "${json}" | "${PYTHON_BIN}" -c "import json,sys; print(json.load(sys.stdin)['${key}'])"
  else
    printf '%s' "${json}" | sed -n "s/.*\"${key}\": *\"\?\([^\",}]*\)\"\?.*/\1/p" | head -n 1
  fi
}

cd "${WORKDIR}"

echo "=== 1. Cargo test failure log (sample_cargo_test_fail.log) ==="
CARGO_JSON="$(ap sieve pipe --label cargo-test-fail --json < "${CARGO_LOG}")"
CARGO_ID="$(extract_field "${CARGO_JSON}" id)"
printf 'Raw:    %s bytes (~%s tokens)\n' "$(extract_field "${CARGO_JSON}" raw_bytes)" "$(extract_field "${CARGO_JSON}" raw_tokens_est)"
printf 'Digest: %s bytes (~%s tokens) | Saved: %s%% | Mode: %s | Archive ID: %s\n' \
  "$(extract_field "${CARGO_JSON}" digest_bytes)" \
  "$(extract_field "${CARGO_JSON}" digest_tokens_est)" \
  "$(extract_field "${CARGO_JSON}" saved_pct)" \
  "$(extract_field "${CARGO_JSON}" mode)" \
  "${CARGO_ID}"
echo "--- Digest Output ---"
ap sieve pipe --label cargo-test-fail < "${CARGO_LOG}"
echo ""

echo "=== 2. CI JSONL trace (sample_ci_events.jsonl) ==="
CI_JSON="$(ap sieve pipe --label ci-events --json < "${CI_JSONL}")"
CI_ID="$(extract_field "${CI_JSON}" id)"
printf 'Raw:    %s bytes (~%s tokens)\n' "$(extract_field "${CI_JSON}" raw_bytes)" "$(extract_field "${CI_JSON}" raw_tokens_est)"
printf 'Digest: %s bytes (~%s tokens) | Saved: %s%% | Mode: %s | Archive ID: %s\n' \
  "$(extract_field "${CI_JSON}" digest_bytes)" \
  "$(extract_field "${CI_JSON}" digest_tokens_est)" \
  "$(extract_field "${CI_JSON}" saved_pct)" \
  "$(extract_field "${CI_JSON}" mode)" \
  "${CI_ID}"
echo "--- Digest Output ---"
ap sieve pipe --label ci-events < "${CI_JSONL}"
echo ""

echo "=== 3. Cross-archive SQLite FTS5 search ==="
ap sieve search "idempotency_key"
echo ""

echo "=== 4. Lossless peek: cargo failure context (zero re-execution) ==="
ap sieve peek "${CARGO_ID}" --grep "panicked" -C 3
echo ""

echo "=== 5. Lossless peek: exact JSON record #58 (0-indexed: 57) ==="
ap sieve peek "${CI_ID}" --json-path "57" --pretty
