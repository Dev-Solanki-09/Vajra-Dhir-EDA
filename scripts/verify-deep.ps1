#!/usr/bin/env pwsh
<#
.SYNOPSIS
Milestone-only deep verification gate (property tests, workspace suites, determinism).
#>
param(
  [string[]]$ChangedFiles = @()
)
$ErrorActionPreference = 'Stop'
$RepoRoot = Split-Path -Parent $PSScriptRoot
Push-Location $RepoRoot

try {
  Write-Output '[DEEP] 1/4 Fast verification gate'
  & powershell -NoProfile -ExecutionPolicy Bypass -File 'scripts/verify.ps1'
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

  Write-Output '[DEEP] 2/4 Python package suites'
  & python -m pytest packages/symbolic-verifier packages/kg-brain packages/cubo-engine packages/dfm-dfa-safety packages/cad-transcoder packages/hw-ir packages/hw-merge packages/compilers -q
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

  Write-Output '[DEEP] 3/4 JS/TS workspace tests'
  & pnpm test
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

  Write-Output '[DEEP] 4/4 Determinism & qualification check'
  if (Test-Path 'tests/golden') {
    & python -m pytest tests/golden -q
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
  } elseif (Test-Path 'scripts/test-full-qualification.py') {
    & python scripts/test-full-qualification.py
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
  }

  if ($ChangedFiles.Count -gt 0 -and (Get-Command mutmut -ErrorAction SilentlyContinue)) {
    $pyFiles = $ChangedFiles | Where-Object { $_ -match '\.py$' }
    if ($pyFiles) {
      Write-Output "[DEEP] Targeted mutmut on: $($pyFiles -join ', ')"
      & mutmut run --paths-to-mutate ($pyFiles -join ',')
      if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    }
  }

  Write-Output 'VERIFY_DEEP: PASS'
} finally {
  Pop-Location
}
