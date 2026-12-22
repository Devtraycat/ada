<#
.SYNOPSIS
  Build (if needed) and launch the native Windows Ada 60 FPS D3D11 desktop pet.
.EXAMPLE
  .\scripts\run_ada.ps1
  .\scripts\run_ada.ps1 --debug
  .\scripts\run_ada.ps1 --rl
#>
param(
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$PassArgs
)

$ErrorActionPreference = "Stop"
$RootDir = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$CrateDir = Join-Path $RootDir "windows\AdaOverlay"
$ExePath = Join-Path $CrateDir "target\release\Ada.exe"

$NeedsBuild = -not (Test-Path $ExePath)
if (-not $NeedsBuild) {
    $BinTime = (Get-Item $ExePath).LastWriteTimeUtc
    $Newer = Get-ChildItem -Path (Join-Path $CrateDir "src"), (Join-Path $CrateDir "Cargo.toml") -Recurse -File |
        Where-Object { $_.LastWriteTimeUtc -gt $BinTime }
    if ($Newer) { $NeedsBuild = $true }
}

if ($NeedsBuild) {
    Write-Host "Building native Windows AdaOverlay (release)..." -ForegroundColor Cyan
    Push-Location $CrateDir
    try {
        cargo build --release
        if ($LASTEXITCODE -ne 0) { throw "cargo build failed with exit code $LASTEXITCODE" }
    } finally {
        Pop-Location
    }
}

Write-Host "Launching Ada for Windows..." -ForegroundColor Green
Start-Process -FilePath $ExePath -ArgumentList $PassArgs -WorkingDirectory $RootDir
