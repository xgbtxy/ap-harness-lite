#!/usr/bin/env pwsh
<#
.SYNOPSIS
  Runs `ap bench` and prints a concise summary including negative controls.
.PARAMETER OutPath
  Optional destination path for the raw JSON benchmark report. When omitted,
  writes to a temporary file and removes it after printing the summary.
#>
param(
    [string]$OutPath = ""
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$apCmd = Get-Command ap -ErrorAction SilentlyContinue
if (-not $apCmd) {
    Write-Error "Error: 'ap' was not found in PATH. Install from https://github.com/xgbtxy/ap/releases/tag/v2.93.0"
    exit 1
}

$cleanup = $false
$target = $OutPath
if ([string]::IsNullOrWhiteSpace($target)) {
    $target = Join-Path ([System.IO.Path]::GetTempPath()) ("ap-bench-" + [System.Guid]::NewGuid().ToString("N").Substring(0, 8) + ".json")
    $cleanup = $true
}

try {
    Write-Host "Running: ap bench --out `"$target`""
    & ap bench --out $target | Out-Null
    if ($LASTEXITCODE -ne 0) {
        throw "ap bench exited with code $LASTEXITCODE"
    }

    $data = Get-Content -LiteralPath $target -Raw -Encoding utf8 | ConvertFrom-Json
    Write-Host ""
    Write-Host ("Engine: {0} ({1}/{2})" -f $data.engine, $data.os, $data.arch)
    Write-Host ("Generated: {0}" -f $data.generated_at)
    Write-Host ""

    Write-Host "=== Sieve Benchmarks (includes negative control) ==="
    foreach ($row in $data.sieve_benchmarks) {
        Write-Host ("- {0}: {1} B -> {2} B | saved={3}% | latency={4} ms | signal_preserved={5}" -f `
            $row.workload, $row.raw_bytes, $row.out_bytes, $row.reduction_pct, $row.latency_ms, $row.signal_preserved)
    }

    Write-Host ""
    Write-Host "=== Core Primitives ==="
    $atlas = $data.atlas_real_scan_benchmark
    Write-Host ("- atlas ({0}): {1} tok -> {2} tok | saved={3}% | latency={4} ms" -f `
        $atlas.scanned_target, $atlas.raw_corpus_tokens_est, $atlas.atlas_map_tokens_est, $atlas.orientation_reduction_pct, $atlas.scan_latency_ms)

    $splice = $data.splice_surgeon_benchmark
    Write-Host ("- splice symbol view: {0} tok -> {1} tok | saved={2}% | view={3} ms | apply={4} ms | crlf_preserved={5}" -f `
        $splice.full_module_tokens_est, $splice.symbol_view_tokens_est, $splice.symbol_read_reduction_pct, $splice.view_latency_ms, $splice.atomic_apply_latency_ms, $splice.crlf_preserved)

    $rec200 = $data.recall_benchmark_200_rules
    Write-Host ("- recall (200 rules): {0} tok -> {1} tok avg | saved={2}% | median={3} ms | top1={4}" -f `
        $rec200.monolithic_agents_md_tokens, $rec200.avg_injected_tokens_top2, $rec200.token_reduction_pct, $rec200.median_query_latency_ms, $rec200.top1_recall_accuracy)

    $rec10k = $data.iosm_memory_benchmarks.recall_scale_10k_rules
    Write-Host ("- recall (10k rules): median={0} ms | p95={1} ms | top1={2}" -f `
        $rec10k.median_query_latency_ms, $rec10k.p95_query_latency_ms, $rec10k.top1_recall_accuracy)

    $baton = $data.iosm_memory_benchmarks.baton_graph_handoff
    Write-Host ("- baton graph handoff: {0} tok | latency={1} ms | under_500={2} | deadend_collision={3}" -f `
        $baton.handoff_tokens_est, $baton.drift_and_render_latency_ms, $baton.under_500_token_budget, $baton.deadend_collision_detected)

    if (-not $cleanup) {
        Write-Host ""
        Write-Host "Saved raw JSON report to: $target"
    }
} finally {
    if ($cleanup -and (Test-Path -LiteralPath $target)) {
        Remove-Item -LiteralPath $target -Force -ErrorAction SilentlyContinue
    }
}
