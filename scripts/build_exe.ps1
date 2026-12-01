$ErrorActionPreference = "Stop"

python -m pip install --upgrade pip
python -m pip install -r requirements.txt pyinstaller

pyinstaller `
  --noconfirm `
  --clean `
  --onefile `
  --windowed `
  --name "ClashSpeedtest" `
  --add-data "02_src/ui;02_src/ui" `
  --paths "02_src" `
  main.py

Write-Host "Build completed: dist/ClashSpeedtest.exe"
