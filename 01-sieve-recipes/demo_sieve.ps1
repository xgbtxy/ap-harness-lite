#!/usr/bin/env pwsh
<#
.SYNOPSIS
  Demonstrates lossless FTS5 log and JSONL compression with `ap sieve`.
.DESCRIPTION
  Runs `ap sieve pipe`, `ap sieve search`, and `ap sieve peek` against the
  included sample logs inside an isolated temporary working directory so
  no `.sieve/` artifacts are left inside the kit folder.
#>
Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$apCmd = Get-Command ap -ErrorAction SilentlyContinue
if (-not $apCmd) {
    Write-Error "Error: 'ap' was not found in PATH. Install from https://github.com/xgbtxy/ap/releases/tag/v2.93.0"
    exit 1
}

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$cargoLog  = Join-Path $scriptDir "sample_cargo_test_fail.log"
$ciJsonl   = Join-Path $scriptDir "sample_ci_events.jsonl"

foreach ($f in @($cargoLog, $ciJsonl)) {
    if (-not (Test-Path -LiteralPath $f)) {
        Write-Error "Missing sample file: $f"
        exit 1
    }
}

function Invoke-ApSievePipe {
    param(
        [string]$FilePath,
        [string]$Label,
        [string]$WorkDir
    )
    $psi = [System.Diagnostics.ProcessStartInfo]::new()
    $psi.FileName = $apCmd.Source
    $psi.Arguments = "sieve pipe --label `"$Label`" --json"
    $psi.WorkingDirectory = $WorkDir
    $psi.RedirectStandardInput = $true
    $psi.RedirectStandardOutput = $true
    $psi.RedirectStandardError = $true
    $psi.UseShellExecute = $false
    $psi.StandardOutputEncoding = [System.Text.Encoding]::UTF8
    $psi.StandardErrorEncoding = [System.Text.Encoding]::UTF8

    $proc = [System.Diagnostics.Process]::Start($psi)
    $rawBytes = [System.IO.File]::ReadAllBytes($FilePath)
    $proc.StandardInput.BaseStream.Write($rawBytes, 0, $rawBytes.Length)
    $proc.StandardInput.Close()
    $stdout = $proc.StandardOutput.ReadToEnd()
    $stderr = $proc.StandardError.ReadToEnd()
    $proc.WaitForExit()
    if ($proc.ExitCode -ne 0) {
        throw "ap sieve pipe failed (exit $($proc.ExitCode)): $stderr"
    }
    return ($stdout | ConvertFrom-Json)
}

$tempDir = Join-Path ([System.IO.Path]::GetTempPath()) ("ap-sieve-demo-" + [System.Guid]::NewGuid().ToString("N").Substring(0, 8))
New-Item -ItemType Directory -Path $tempDir -Force | Out-Null

try {
    $apVer = (& ap --version) -join " "
    Write-Host "Using: $apVer"
    Write-Host ""

    Write-Host "=== 1. Cargo test failure log (sample_cargo_test_fail.log) ==="
    $cargo = Invoke-ApSievePipe -FilePath $cargoLog -Label "cargo-test-fail" -WorkDir $tempDir
    Write-Host ("Raw:    {0} bytes (~{1} tokens)" -f $cargo.raw_bytes, $cargo.raw_tokens_est)
    Write-Host ("Digest: {0} bytes (~{1} tokens) | Saved: {2}% | Mode: {3} | Archive ID: {4}" -f $cargo.digest_bytes, $cargo.digest_tokens_est, $cargo.saved_pct, $cargo.mode, $cargo.id)
    Write-Host "--- Digest Output ---"
    Write-Host $cargo.rendered
    Write-Host ""

    Write-Host "=== 2. CI JSONL trace (sample_ci_events.jsonl) ==="
    $ci = Invoke-ApSievePipe -FilePath $ciJsonl -Label "ci-events" -WorkDir $tempDir
    Write-Host ("Raw:    {0} bytes (~{1} tokens)" -f $ci.raw_bytes, $ci.raw_tokens_est)
    Write-Host ("Digest: {0} bytes (~{1} tokens) | Saved: {2}% | Mode: {3} | Archive ID: {4}" -f $ci.digest_bytes, $ci.digest_tokens_est, $ci.saved_pct, $ci.mode, $ci.id)
    Write-Host "--- Digest Output ---"
    Write-Host $ci.rendered
    Write-Host ""

    Push-Location $tempDir
    try {
        Write-Host "=== 3. Cross-archive SQLite FTS5 search ==="
        & ap sieve search "idempotency_key"
        Write-Host ""

        Write-Host "=== 4. Lossless peek: cargo failure context (zero re-execution) ==="
        & ap sieve peek $cargo.id --grep "panicked" -C 3
        Write-Host ""

        Write-Host "=== 5. Lossless peek: exact JSON record #58 (0-indexed: 57) ==="
        & ap sieve peek $ci.id --json-path "57" --pretty
    } finally {
        Pop-Location
    }
} finally {
    Remove-Item -LiteralPath $tempDir -Recurse -Force -ErrorAction SilentlyContinue
}
