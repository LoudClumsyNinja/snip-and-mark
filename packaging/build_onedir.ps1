$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

Write-Host "Generating Microsoft Store assets and application icon..."
.\.venv\Scripts\python.exe packaging\generate_store_assets.py

Write-Host "Building LGPLv3-friendly --onedir distribution..."
.\.venv\Scripts\python.exe -m PyInstaller `
    --noconsole `
    --onedir `
    --clean `
    --noconfirm `
    --name SnipAndMark `
    --specpath build `
    --icon "$Root\packaging\msix\Assets\SnipAndMark.ico" `
    --paths "$Root\src" `
    --add-data "$Root\src\snip_and_mark\ui\assets;snip_and_mark\ui\assets" `
    --hidden-import winrt.runtime `
    --hidden-import winrt.runtime.interop `
    --hidden-import winrt.windows.foundation `
    --hidden-import winrt.windows.foundation.collections `
    --hidden-import winrt.windows.services.store `
    --exclude-module PySide6.QtWebEngineCore `
    --exclude-module PySide6.QtWebEngineWidgets `
    --exclude-module PySide6.QtPdf `
    --exclude-module PySide6.Qt3DCore `
    --exclude-module PySide6.QtMultimedia `
    --exclude-module PySide6.QtQuick `
    "$Root\run.py"
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller failed with exit code $LASTEXITCODE"
}

$UnusedPySideFiles = @(
    "opengl32sw.dll",
    "Qt6Quick.dll",
    "Qt6Qml.dll",
    "Qt6QmlMeta.dll",
    "Qt6QmlModels.dll",
    "Qt6QmlWorkerScript.dll",
    "Qt6VirtualKeyboard.dll",
    "Qt6Pdf.dll",
    "Qt6OpenGL.dll",
    "plugins\imageformats\qpdf.dll",
    "plugins\platforminputcontexts\qtvirtualkeyboardplugin.dll"
)
foreach ($Rel in $UnusedPySideFiles) {
    $Target = Join-Path "$Root\dist\SnipAndMark\_internal\PySide6" $Rel
    if (Test-Path $Target) {
        Remove-Item -Force $Target
    }
}

Copy-Item -Force "$Root\LICENSE" "$Root\dist\SnipAndMark\LICENSE"
Copy-Item -Force "$Root\PRIVACY.md" "$Root\dist\SnipAndMark\PRIVACY.md"
Copy-Item -Force "$Root\THIRD_PARTY_NOTICES.md" "$Root\dist\SnipAndMark\THIRD_PARTY_NOTICES.md"

Write-Host "Done: $Root\dist\SnipAndMark\SnipAndMark.exe"
