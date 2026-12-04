#!/usr/bin/env pwsh
param(
  [string]$FeatureId = '',
  [string]$BaseBranch = 'HEAD',
  [string]$OutFile = '.review-packet.md'
)
$ErrorActionPreference = 'Stop'
$RepoRoot = Split-Path -Parent $PSScriptRoot
Push-Location $RepoRoot

function Protect-Secrets([string]$Text) {
  $patterns = @(
    'AIza[0-9A-Za-z\-_]{30,}',
    'sk-[A-Za-z0-9\-_]{16,}',
    'ghp_[A-Za-z0-9]{20,}',
    'github_pat_[A-Za-z0-9_]{20,}',
    '-----BEGIN (?:[A-Z]+ )?PRIVATE KEY-----[\s\S]*?-----END (?:[A-Z]+ )?PRIVATE KEY-----'
  )
  foreach ($p in $patterns) {
    $Text = [regex]::Replace($Text, $p, '[REDACTED_SECRET]')
  }
  return $Text
}

try {
  $sections = New-Object System.Collections.Generic.List[string]
  $sections.Add("# Hostile Diff Review Packet`n")

  # 1. Task Spec & Hard Invariants
  $sections.Add("## 1. Invariants & Active Spec")
  if (Test-Path 'INVARIANTS.md') {
    $sections.Add((Get-Content 'INVARIANTS.md' -Raw).TrimEnd())
  }
  if (Test-Path 'feature_list.json') {
    $features = Get-Content 'feature_list.json' -Raw | ConvertFrom-Json
    $selected = if ($FeatureId) {
      $features | Where-Object { $_.id -eq $FeatureId }
    } else {
      $features | Where-Object { $_.state -eq 'active' }
    }
    if ($selected) {
      $sections.Add("`n### Target Feature(s)")
      $sections.Add('```json')
      $sections.Add(($selected | ConvertTo-Json -Depth 6))
      $sections.Add('```')
    }
  }

  # 2. Staged + Unstaged Git Diff against base
  $sections.Add("`n## 2. Git Diff (Base: $BaseBranch)")
  $diff = (git diff $BaseBranch 2>&1 | Out-String).TrimEnd()
  if (-not $diff) { $diff = '(no tracked working-tree diff against ' + $BaseBranch + ')' }
  $sections.Add('```diff')
  $sections.Add($diff)
  $sections.Add('```')

  # 3. Raw output of scripts/verify.ps1
  $sections.Add("`n## 3. Raw Verification Output (scripts/verify.ps1)")
  $verifyOut = (& powershell -NoProfile -ExecutionPolicy Bypass -File 'scripts/verify.ps1' 2>&1 | Out-String).TrimEnd()
  $verifyExit = $LASTEXITCODE
  $sections.Add("Exit Code: $verifyExit")
  $sections.Add('```text')
  $sections.Add($verifyOut)
  $sections.Add('```')

  $utf8NoBom = New-Object System.Text.UTF8Encoding $false
  $redacted = Protect-Secrets (($sections -join "`n") + "`n")
  [System.IO.File]::WriteAllText((Join-Path $RepoRoot $OutFile), $redacted, $utf8NoBom)
  Write-Output "PACKED: $OutFile (verify_exit=$verifyExit)"
  exit $verifyExit
} finally {
  Pop-Location
}
