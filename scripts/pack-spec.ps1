#!/usr/bin/env pwsh
<#
.SYNOPSIS
Creates an isolated .spec-sandbox/ containing ONLY INVARIANTS.md, active specs, and schemas (never src/).
#>
$ErrorActionPreference = 'Stop'
$RepoRoot = Split-Path -Parent $PSScriptRoot
Push-Location $RepoRoot

try {
  $sandbox = Join-Path $RepoRoot '.spec-sandbox'
  if (Test-Path $sandbox) { Remove-Item $sandbox -Recurse -Force }
  New-Item -ItemType Directory -Path $sandbox -Force | Out-Null

  $items = @(
    'INVARIANTS.md',
    'docs/ARCHITECTURE.md',
    'docs/VERIFICATION.md',
    'schemas'
  )
  foreach ($item in $items) {
    $srcPath = Join-Path $RepoRoot $item
    if (Test-Path $srcPath) {
      $destPath = Join-Path $sandbox $item
      $destParent = Split-Path -Parent $destPath
      if (-not (Test-Path $destParent)) {
        New-Item -ItemType Directory -Path $destParent -Force | Out-Null
      }
      Copy-Item $srcPath -Destination $destPath -Recurse -Force
    }
  }

  Write-Output "PACK_SPEC: READY (.spec-sandbox)"
} finally {
  Pop-Location
}
