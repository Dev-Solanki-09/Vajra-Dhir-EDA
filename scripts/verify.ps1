#!/usr/bin/env pwsh
$ErrorActionPreference = 'Stop'
$RepoRoot = Split-Path -Parent $PSScriptRoot
Push-Location $RepoRoot
$LogFile = Join-Path $RepoRoot '.verify-last.log'
"" | Set-Content -Path $LogFile -Encoding UTF8

function Invoke-Gate {
  param(
    [Parameter(Mandatory = $true)][string]$Name,
    [Parameter(Mandatory = $true)][scriptblock]$Action
  )
  "[GATE] $Name" | Add-Content -Path $LogFile -Encoding UTF8
  $output = & $Action 2>&1
  $exitCode = $LASTEXITCODE
  if ($output) {
    ($output | Out-String).TrimEnd() | Add-Content -Path $LogFile -Encoding UTF8
  }
  if ($exitCode -ne 0) {
    Write-Output "VERIFY: FAIL ($Name, exit=$exitCode)"
    $lines = @($output | ForEach-Object { $_.ToString() } | Where-Object { $_.Trim() -ne '' })
    $tail = if ($lines.Count -gt 60) { $lines[-60..-1] } else { $lines }
    $tail | ForEach-Object { Write-Output $_ }
    Pop-Location
    exit $exitCode
  }
}

function Get-WorkspaceStateHash {
  $prevEnc = [Console]::OutputEncoding
  [Console]::OutputEncoding = [System.Text.Encoding]::UTF8
  try {
    $statusLines = (& git status --porcelain) | Where-Object { $_ -and $_ -notmatch '^\?\?\s+(\.verify-stamp\.json|\.verify-last\.log)$' }
    $status = ($statusLines -join "`n").TrimEnd("`r", "`n")
    $diff = ((& git diff) -join "`n").TrimEnd("`r", "`n")
  } finally {
    [Console]::OutputEncoding = $prevEnc
  }
  $bytes = [System.Text.Encoding]::UTF8.GetBytes("$status`n$diff")
  $sha = [System.Security.Cryptography.SHA256]::Create()
  try {
    return ([System.BitConverter]::ToString($sha.ComputeHash($bytes)) -replace '-', '').ToLowerInvariant()
  } finally {
    $sha.Dispose()
  }
}

try {
  $preHash = Get-WorkspaceStateHash

  # 1. Structural invariant rules (ast-grep)
  Invoke-Gate 'ast-grep scan' { ast-grep scan }

  # 2. Linters & static security/license firewalls
  Invoke-Gate 'ruff check packages' { python -m ruff check packages }
  Invoke-Gate 'mypy daemon src' { python -m mypy packages/vd-daemon/src --ignore-missing-imports }
  Invoke-Gate 'spdx firewall' { node scripts/check-spdx-firewall.mjs }
  Invoke-Gate 'secrets and paths audit' { python scripts/audit-secrets-and-paths.py }

  # 3. Strict TypeScript typecheck
  Invoke-Gate 'workstation tsc --noEmit' { pnpm --filter @vajradhir/workstation exec tsc --noEmit }

  # 4. Fast unit tests (Node + Python symbolic-verifier)
  Invoke-Gate 'node unit tests' {
    node --test `
      packages/crossprobe-bus/tests/crossprobe.test.mjs `
      packages/mcp-gateway/tests/mcp_server.test.mjs
  }
  Invoke-Gate 'pytest symbolic-verifier' { python -m pytest packages/symbolic-verifier -q }
  Invoke-Gate 'pytest unit tests' { python -m pytest tests/unit -q }
  Invoke-Gate 'repo hygiene' { python scripts/check_repo_hygiene.py }
  Invoke-Gate 'license hygiene' { python scripts/check_licenses.py }
  Invoke-Gate 'ui parity integrity' { python scripts/check_parity.py }
  Invoke-Gate 'anti-fake diff check' { python scripts/audit_no_fakes.py }

  $hash = Get-WorkspaceStateHash
  if ($hash -ne $preHash) {
    Write-Output "VERIFY: FAIL (workspace files mutated while verification ran; re-run scripts/verify.ps1)"
    exit 1
  }

  $stampJson = @{ hash = $hash; timestamp = (Get-Date -Format 'o'); passed = $true } | ConvertTo-Json -Compress
  $utf8NoBom = New-Object System.Text.UTF8Encoding $false
  [System.IO.File]::WriteAllText((Join-Path $RepoRoot '.verify-stamp.json'), $stampJson, $utf8NoBom)

  Write-Output "VERIFY: PASS (13 gates; log: .verify-last.log)"
} finally {
  if ((Get-Location).Path -eq $RepoRoot) {
    Pop-Location
  }
}
