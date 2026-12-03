$ErrorActionPreference = "Stop"
Set-Location -LiteralPath (Join-Path $PSScriptRoot "../..")
$python = Join-Path $PWD ".venv/Scripts/python.exe"
if (-not (Test-Path -LiteralPath $python)) { throw "Create the project .venv first." }

$buildRoot = "04_runs/windows_build"
New-Item -ItemType Directory -Force -Path "$buildRoot/temp" | Out-Null
$env:PYINSTALLER_CONFIG_DIR = Join-Path $PWD "$buildRoot/temp/pyinstaller"
$env:TEMP = (Resolve-Path -LiteralPath "$buildRoot/temp").Path
$env:TMP = $env:TEMP
$uiPath = (Resolve-Path -LiteralPath "02_src/s02_server/ui").Path
$options = @(
    "--noconfirm", "--clean", "--onefile", "--windowed",
    "--name", "ClashSpeedtest",
    "--add-data", "$uiPath;s02_server/ui",
    "--paths", "02_src",
    "--specpath", "$buildRoot/temp",
    "--workpath", "$buildRoot/temp/build",
    "--distpath", "$buildRoot/results",
    "main.py"
)
& $python -m PyInstaller @options
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
$executable = "$buildRoot/results/ClashSpeedtest.exe"
& $python 03_tests/smoke_windows_exe.py $executable
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Write-Host "Build and smoke test completed: $executable"
