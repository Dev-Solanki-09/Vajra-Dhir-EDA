#!/usr/bin/env pwsh
<#
.SYNOPSIS
Best-of-N isolated git worktree race runner using scripts/verify.ps1.
#>
param(
  [Parameter(Mandatory = $true)]
  [string[]]$Branches,
  [switch]$KeepWorktrees
)
$ErrorActionPreference = 'Stop'
$RepoRoot = Split-Path -Parent $PSScriptRoot
$ParentDir = Split-Path -Parent $RepoRoot
$BaseRef = (& git -C $RepoRoot rev-parse --abbrev-ref HEAD).Trim()
$results = New-Object System.Collections.Generic.List[object]

foreach ($branch in $Branches) {
  $safeName = $branch -replace '[^A-Za-z0-9._-]', '-'
  $wtPath = Join-Path $ParentDir ".wt-$safeName"
  if (Test-Path $wtPath) {
    & git -C $RepoRoot worktree remove $wtPath --force | Out-Null
  }
  & git -C $RepoRoot worktree add $wtPath $branch | Out-Null
  Push-Location $wtPath
  try {
    & powershell -NoProfile -ExecutionPolicy Bypass -File 'scripts/verify.ps1' | Out-Null
    $verifyExit = $LASTEXITCODE
    $numstat = & git diff --numstat "$BaseRef...$branch"
    $changedFiles = @($numstat | Where-Object { $_ -match '^\d+' }).Count
    $ins = 0
    $del = 0
    foreach ($line in $numstat) {
      if ($line -match '^(\d+)\s+(\d+)\s+') {
        $ins += [int]$Matches[1]
        $del += [int]$Matches[2]
      }
    }
    $results.Add([pscustomobject]@{
      branch              = $branch
      verify_exit         = $verifyExit
      changed_files       = $changedFiles
      insert_delete_lines = "+$ins/-$del"
    })
  } finally {
    Pop-Location
    if (-not $KeepWorktrees) {
      & git -C $RepoRoot worktree remove $wtPath --force | Out-Null
    }
  }
}

$results | Format-Table -AutoSize
