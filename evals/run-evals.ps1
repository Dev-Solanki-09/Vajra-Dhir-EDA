#!/usr/bin/env pwsh
<#
.SYNOPSIS
Executes locked offline regression cases under evals/cases/.
#>
$ErrorActionPreference = 'Stop'
$RepoRoot = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
if (-not (Test-Path (Join-Path $RepoRoot 'evals'))) {
  $RepoRoot = Split-Path -Parent $PSScriptRoot
}
Push-Location $RepoRoot

try {
  $casesDir = Join-Path $RepoRoot 'evals/cases'
  if (-not (Test-Path $casesDir)) {
    Write-Output 'EVALS: FAIL (missing evals/cases)'
    exit 1
  }

  $cases = Get-ChildItem -Path $casesDir -File | Where-Object { $_.Extension -in @('.py', '.mjs', '.ps1', '.json') }
  if ($cases.Count -eq 0) {
    Write-Output 'EVALS: PASS (0 locked cases; skeleton ready)'
    exit 0
  }

  $failed = 0
  foreach ($case in $cases) {
    Write-Output "[EVAL] $($case.Name)"
    switch ($case.Extension) {
      '.py'  { & python $case.FullName }
      '.mjs' { & node $case.FullName }
      '.ps1' { & powershell -NoProfile -ExecutionPolicy Bypass -File $case.FullName }
      '.json' { Get-Content $case.FullName -Raw | ConvertFrom-Json | Out-Null }
    }
    if ($LASTEXITCODE -ne 0) {
      Write-Output "EVALS: FAIL ($($case.Name), exit=$LASTEXITCODE)"
      $failed++
    }
  }

  if ($failed -gt 0) { exit 1 }
  Write-Output "EVALS: PASS ($($cases.Count) cases)"
} finally {
  Pop-Location
}
