# Builds <Out>\PyWallpaper\PyWallpaper.exe. Requires: python -m pip install pyinstaller
# -Zip also packs the folder into <Out>\PyWallpaper-windows-x64.zip.
param([string]$Out = "dist", [switch]$Zip)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
New-Item -ItemType Directory -Force build | Out-Null

# The icon is drawn by the application itself, so there is no binary file to keep in the repository.
python -c "from PySide6.QtWidgets import QApplication; app = QApplication([]); from pywallpaper.ui.theme import app_icon; app_icon().pixmap(64, 64).save('build/icon.ico')"
if ($LASTEXITCODE) { throw "Icon generation failed" }

python -m PyInstaller --noconfirm --clean --windowed --name PyWallpaper `
    --icon "$PSScriptRoot\build\icon.ico" `
    --add-data "$PSScriptRoot\pywallpaper\ui\web;pywallpaper\ui\web" `
    --add-data "$PSScriptRoot\LICENSE;." `
    --add-data "$PSScriptRoot\THIRD_PARTY.md;." `
    --distpath "$PSScriptRoot\$Out" --specpath build main.py
if ($LASTEXITCODE) { throw "Build failed" }

# Debug resources, developer tools and unused browser locales are not needed to run.
$qt = "$Out\PyWallpaper\_internal\PySide6"
Get-ChildItem "$qt\resources" -Filter "*.debug.*" | Remove-Item
Remove-Item "$qt\resources\qtwebengine_devtools_resources.pak" -ErrorAction SilentlyContinue
Get-ChildItem "$qt\translations\qtwebengine_locales" -Filter "*.pak" |
    Where-Object { $_.BaseName -notin "en-US", "uk" } | Remove-Item
Copy-Item LICENSE, THIRD_PARTY.md "$Out\PyWallpaper"
Copy-Item licenses "$Out\PyWallpaper" -Recurse -Force
if ($Zip) { Compress-Archive -Path "$Out\PyWallpaper" -DestinationPath "$Out\PyWallpaper-windows-x64.zip" -Force }
Write-Host "Done: $PSScriptRoot\$Out\PyWallpaper\PyWallpaper.exe"
