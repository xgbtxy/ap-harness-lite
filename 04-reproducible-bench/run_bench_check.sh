#!/usr/bin/env bash
# Runs `ap bench` and prints a concise summary including negative controls.
# Usage: bash ./run_bench_check.sh [optional_output_json_path]
set -euo pipefail

if ! command -v ap >/dev/null 2>&1; then
  echo "Error: 'ap' was not found in PATH. Install from https://github.com/xgbtxy/ap/releases/tag/v2.93.0" >&2
  exit 1
fi

OUT_PATH="${1:-}"
CLEANUP=0
if [[ -z "${OUT_PATH}" ]]; then
  TMP_DIR="$(mktemp -d)"
  OUT_PATH="${TMP_DIR}/ap_bench_results.json"
  CLEANUP=1
  trap 'rm -rf "${TMP_DIR}"' EXIT
fi

NATIVE_OUT="${OUT_PATH}"
if command -v cygpath >/dev/null 2>&1; then
  NATIVE_OUT="$(cygpath -m "${OUT_PATH}")"
fi

echo "Running: ap bench --out \"${NATIVE_OUT}\""
ap bench --out "${NATIVE_OUT}" >/dev/null

PYTHON_BIN=""
for cand in python3 python; do
  if command -v "${cand}" >/dev/null 2>&1 && "${cand}" -c "import sys" >/dev/null 2>&1; then
    PYTHON_BIN="${cand}"
    break
  fi
done

if [[ -n "${PYTHON_BIN}" ]]; then
  "${PYTHON_BIN}" - "${NATIVE_OUT}" <<'PY'
import json
import sys

with open(sys.argv[1], encoding="utf-8") as fh:
    d = json.load(fh)

print(f"\nEngine: {d['engine']} ({d['os']}/{d['arch']})")
print(f"Generated: {d['generated_at']}\n")

print("=== Sieve Benchmarks (includes negative control) ===")
for row in d["sieve_benchmarks"]:
    print(
        f"- {row['workload']}: {row['raw_bytes']} B -> {row['out_bytes']} B "
        f"| saved={row['reduction_pct']}% | latency={row['latency_ms']} ms "
        f"| signal_preserved={row['signal_preserved']}"
    )

print("\n=== Core Primitives ===")
atlas = d["atlas_real_scan_benchmark"]
print(
    f"- atlas ({atlas['scanned_target']}): {atlas['raw_corpus_tokens_est']} tok -> "
    f"{atlas['atlas_map_tokens_est']} tok | saved={atlas['orientation_reduction_pct']}% "
    f"| latency={atlas['scan_latency_ms']} ms"
)
splice = d["splice_surgeon_benchmark"]
print(
    f"- splice symbol view: {splice['full_module_tokens_est']} tok -> "
    f"{splice['symbol_view_tokens_est']} tok | saved={splice['symbol_read_reduction_pct']}% "
    f"| view={splice['view_latency_ms']} ms | apply={splice['atomic_apply_latency_ms']} ms "
    f"| crlf_preserved={splice['crlf_preserved']}"
)
rec200 = d["recall_benchmark_200_rules"]
print(
    f"- recall (200 rules): {rec200['monolithic_agents_md_tokens']} tok -> "
    f"{rec200['avg_injected_tokens_top2']} tok avg | saved={rec200['token_reduction_pct']}% "
    f"| median={rec200['median_query_latency_ms']} ms | top1={rec200['top1_recall_accuracy']}"
)
rec10k = d["iosm_memory_benchmarks"]["recall_scale_10k_rules"]
print(
    f"- recall (10k rules): median={rec10k['median_query_latency_ms']} ms "
    f"| p95={rec10k['p95_query_latency_ms']} ms | top1={rec10k['top1_recall_accuracy']}"
)
baton = d["iosm_memory_benchmarks"]["baton_graph_handoff"]
print(
    f"- baton graph handoff: {baton['handoff_tokens_est']} tok "
    f"| latency={baton['drift_and_render_latency_ms']} ms "
    f"| under_500={baton['under_500_token_budget']} "
    f"| deadend_collision={baton['deadend_collision_detected']}"
)
PY
else
  cat "${OUT_PATH}"
fi

if [[ "${CLEANUP}" -eq 0 ]]; then
  echo ""
  echo "Saved raw JSON report to: ${OUT_PATH}"
fi
