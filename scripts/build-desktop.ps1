$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$python = Join-Path $projectRoot '.venv\Scripts\python.exe'
$sidecarDirectory = Join-Path $projectRoot 'src-tauri\binaries'
$cargoBin = Join-Path $env:USERPROFILE '.cargo\bin'

if (-not (Test-Path -LiteralPath $python)) { throw 'Créez d’abord l’environnement Python avec start.bat.' }
if (-not (Test-Path -LiteralPath (Join-Path $cargoBin 'cargo.exe'))) { throw 'Rust (rustup, profil stable-msvc) est requis.' }
$env:Path = "$cargoBin;$env:Path"
New-Item -ItemType Directory -Force -Path $sidecarDirectory | Out-Null
Push-Location $projectRoot
try {
  & $python -m PyInstaller --noconfirm --clean backend\nasralgo_api.spec --distpath $sidecarDirectory --workpath (Join-Path $projectRoot 'build\pyinstaller')
} finally { Pop-Location }
Move-Item -LiteralPath (Join-Path $sidecarDirectory 'nasralgo-api.exe') -Destination (Join-Path $sidecarDirectory 'nasralgo-api-x86_64-pc-windows-msvc.exe') -Force
Push-Location (Join-Path $projectRoot 'frontend')
try { npm.cmd run build } finally { Pop-Location }
Push-Location (Join-Path $projectRoot 'src-tauri')
try { & (Join-Path $projectRoot 'frontend\node_modules\.bin\tauri.cmd') build } finally { Pop-Location }
