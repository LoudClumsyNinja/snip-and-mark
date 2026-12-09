param(
    [switch]$SkipBuild
)

$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
$DistDir = "$Root\dist\SnipAndMark"
$StageDir = "$Root\build\msix_stage"
[xml]$ManifestXml = Get-Content "$Root\packaging\msix\AppxManifest.xml"
$PkgVersion = $ManifestXml.Package.Identity.Version
$PkgArch = $ManifestXml.Package.Identity.ProcessorArchitecture
$OutMsix = "$Root\dist\SnipAndMark_${PkgVersion}_${PkgArch}.msix"

if (-not $SkipBuild) {
    Write-Host "Building fresh --onedir distribution via build_onedir.ps1..."
    & "$PSScriptRoot\build_onedir.ps1"
} elseif (-not (Test-Path "$DistDir\SnipAndMark.exe")) {
    throw "dist\SnipAndMark\SnipAndMark.exe not found while -SkipBuild was specified."
}

$MakeAppx = Get-Command makeappx.exe -ErrorAction SilentlyContinue
if (-not $MakeAppx) {
    $Kits = Get-ChildItem "C:\Program Files (x86)\Windows Kits\10\bin\*\x64\makeappx.exe" -ErrorAction SilentlyContinue |
        Sort-Object FullName -Descending |
        Select-Object -First 1
    if ($Kits) {
        $MakeAppx = $Kits.FullName
    } else {
        throw "makeappx.exe not found. Install the Windows 10/11 SDK or MSIX Packaging Tool."
    }
} else {
    $MakeAppx = $MakeAppx.Source
}

if (Test-Path $StageDir) {
    Remove-Item -Recurse -Force $StageDir
}
New-Item -ItemType Directory -Force -Path $StageDir | Out-Null

Copy-Item -Recurse -Force "$DistDir\*" $StageDir
Copy-Item -Force "$Root\packaging\msix\AppxManifest.xml" "$StageDir\AppxManifest.xml"
Copy-Item -Recurse -Force "$Root\packaging\msix\Assets" "$StageDir\Assets"

& $MakeAppx pack /d $StageDir /p $OutMsix /o
if ($LASTEXITCODE -ne 0) {
    throw "makeappx.exe failed with exit code $LASTEXITCODE"
}
Write-Host "Built unsigned MSIX package (for Partner Center Store cloud signing): $OutMsix"
