<#
.SYNOPSIS
  Build and package Ada for Windows as a 100% standalone portable bundle (ZERO Python install required on target PC).
  Bundles official Windows Embeddable Python 3.12 + pre-compiled `.pyc` bytecode (`runtime\ada_engine.zip`),
  or optionally compiles `ada_server.exe` via PyInstaller when `-PyInstaller` is passed.
#>
param(
    [switch]$PyInstaller
)

$ErrorActionPreference = "Stop"

$RootDir = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$Version = if (Test-Path (Join-Path $RootDir "VERSION")) { (Get-Content (Join-Path $RootDir "VERSION") -Raw).Trim() } else { "v1.0.3-hardened" }
$CrateDir = Join-Path $RootDir "windows\AdaOverlay"
$DistDir = Join-Path $RootDir "dist\Ada-Windows"
$DistZip = Join-Path $RootDir "dist\Ada-Windows.zip"
$CacheDir = Join-Path $RootDir ".cache"
$PyVer = "3.12.10"
$PyZip = Join-Path $CacheDir "python-$PyVer-embed-amd64.zip"
$PyUrl = "https://www.python.org/ftp/python/$PyVer/python-$PyVer-embed-amd64.zip"

Write-Host "==> [1/4] Building native Windows Ada.exe ($Version) in release mode..." -ForegroundColor Cyan
Push-Location $CrateDir
try {
    cargo build --release
    if ($LASTEXITCODE -ne 0) { throw "cargo build failed" }
} finally {
    Pop-Location
}

$ExeBin = Join-Path $CrateDir "target\release\Ada.exe"
if (-not (Test-Path $ExeBin)) { throw "Missing release binary: $ExeBin" }

if (Test-Path $DistDir) { Remove-Item $DistDir -Recurse -Force }
if (Test-Path $DistZip) { Remove-Item $DistZip -Force }
New-Item -ItemType Directory -Path (Join-Path $DistDir "runtime"), (Join-Path $DistDir "assets"), $CacheDir -Force | Out-Null

Copy-Item $ExeBin (Join-Path $DistDir "Ada.exe")
Copy-Item (Join-Path $RootDir "VERSION") (Join-Path $DistDir "VERSION")
Copy-Item (Join-Path $RootDir "assets\ada_tripo_rigged") (Join-Path $DistDir "assets\ada_tripo_rigged") -Recurse

if ($PyInstaller) {
    Write-Host "==> [2/4] Compiling standalone ada_server.exe with PyInstaller..." -ForegroundColor Cyan
    $Entry = Join-Path $RootDir "src\ada\runtime\server.py"
    pyinstaller --noconfirm --onefile --noconsole --name ada_server --paths (Join-Path $RootDir "src") --distpath $DistDir $Entry
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller build failed" }
} else {
    Write-Host "==> [2/4] Bundling official Embeddable Python $PyVer + compiled .pyc bytecode..." -ForegroundColor Cyan
    if (-not (Test-Path $PyZip)) {
        Invoke-WebRequest -Uri $PyUrl -OutFile $PyZip
    }
    Expand-Archive -Path $PyZip -DestinationPath (Join-Path $DistDir "runtime") -Force

    $EmbedPy = Join-Path $DistDir "runtime\python.exe"
    $CompileScript = @"
import py_compile, sys, tempfile, zipfile
from pathlib import Path
src_root = Path(sys.argv[1])
out_zip = Path(sys.argv[2])
modules = [
    "ada/__init__.py",
    "ada/catalog/__init__.py",
    "ada/catalog/definitions.py",
    "ada/catalog/catalog_handlers.py",
    "ada/catalog/behavior_mind.py",
    "ada/catalog/fox_cat_director.py",
    "ada/catalog/skeleton_3d.py",
    "ada/runtime/__init__.py",
    "ada/runtime/server.py",
    "ada/sim/__init__.py",
    "ada/sim/world.py",
]
with tempfile.TemporaryDirectory() as tmpdir, zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
    tmp = Path(tmpdir)
    for rel in modules:
        pyc_rel = rel[:-3] + ".pyc"
        pyc_out = tmp / pyc_rel
        pyc_out.parent.mkdir(parents=True, exist_ok=True)
        py_compile.compile(str(src_root / rel), cfile=str(pyc_out), dfile=rel, doraise=True, optimize=0)
        zf.write(pyc_out, arcname=pyc_rel)
"@
    & $EmbedPy -c $CompileScript (Join-Path $RootDir "src") (Join-Path $DistDir "runtime\ada_engine.zip")
    if ($LASTEXITCODE -ne 0) { throw "Bytecode compilation failed" }

    Set-Content -Path (Join-Path $DistDir "runtime\python312._pth") -Value "python312.zip`r`nada_engine.zip`r`n.`r`n"
}

Write-Host "==> [3/4] Writing launchers..." -ForegroundColor Cyan
Set-Content -Path (Join-Path $DistDir "Run_Ada_Debug.bat") -Value "@echo off`r`nstart `"`" `"%~dp0Ada.exe`" --debug`r`n"

Write-Host "==> [4/4] Creating $DistZip..." -ForegroundColor Cyan
Compress-Archive -Path $DistDir -DestinationPath $DistZip -Force
Write-Host "==> Done! Zero-Python standalone Windows bundle: $DistZip" -ForegroundColor Green
