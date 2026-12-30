param(
    [string]$Destination
)
$ErrorActionPreference = 'Stop'
$projectRoot = $PSScriptRoot
$distRoot = Join-Path $projectRoot 'dist'
if (-not $Destination) { $Destination = Join-Path $distRoot '相机水印-绿色便携版.zip' }
$zipPath = [IO.Path]::GetFullPath($Destination)
$builderPython = Join-Path $projectRoot '.venv-build/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $builderPython -PathType Leaf)) { throw 'Build the EXE with build-exe.cmd first.' }
$runtimeRoot = & $builderPython -c 'import sys; print(sys.base_prefix)'
if ($LASTEXITCODE -ne 0) { throw 'Cannot locate the bundled Python runtime licenses.' }
$sitePackages = Join-Path $projectRoot '.venv-build/Lib/site-packages'
$pillowInfo = @(Get-ChildItem -LiteralPath $sitePackages -Directory -Filter 'pillow-*.dist-info')
$installerInfo = @(Get-ChildItem -LiteralPath $sitePackages -Directory -Filter 'pyinstaller-*.dist-info')
if ($pillowInfo.Count -ne 1 -or $installerInfo.Count -ne 1) { throw 'Cannot identify the exact build dependency licenses.' }
$configPath = Join-Path $distRoot 'settings.json'
if (-not (Test-Path -LiteralPath $configPath -PathType Leaf)) { $configPath = Join-Path $projectRoot 'settings.json' }
# An explicit allowlist prevents source photographs, caches and developer tools entering the ZIP.
$files = [ordered]@{
    'LICENSE.txt' = (Join-Path $projectRoot 'LICENSE')
    'THIRD_PARTY.md' = (Join-Path $projectRoot 'THIRD_PARTY.md')
    '相机水印.exe' = (Join-Path $distRoot '相机水印.exe')
    'settings.json' = $configPath
    '使用说明.md' = (Join-Path $projectRoot '使用说明.md')
    '第三方说明.md' = (Join-Path $projectRoot '第三方说明.md')
    '品牌与镜头说明.md' = (Join-Path $projectRoot '品牌与镜头说明.md')
    '许可证/brand-sources.json' = (Join-Path $projectRoot 'assets/brand-sources.json')
    '许可证/lens-series.json' = (Join-Path $projectRoot 'assets/lens-series.json')
    '许可证/exiftool-source.json' = (Join-Path $projectRoot 'assets/exiftool-source.json')
    '许可证/ExifTool-Windows-README.txt' = (Join-Path $projectRoot 'assets/tools/exiftool/exiftool-13.71_64/exiftool_files/readme_windows.txt')
    '许可证/ExifTool-Windows-LICENSE.txt' = (Join-Path $projectRoot 'assets/tools/exiftool/exiftool-13.71_64/exiftool_files/LICENSE')
    '许可证/Licenses-Strawberry-Perl.zip' = (Join-Path $projectRoot 'assets/tools/exiftool/exiftool-13.71_64/exiftool_files/Licenses_Strawberry_Perl.zip')
    '许可证/ExifTool-README.txt' = (Join-Path $projectRoot 'assets/tools/exiftool/exiftool-13.71_64/exiftool_files/lib/Image/ExifTool/README')
    '许可证/Python-LICENSE.txt' = (Join-Path $runtimeRoot.Trim() 'LICENSE.txt')
    '许可证/Pillow-LICENSE.txt' = (Join-Path $pillowInfo[0].FullName 'licenses/LICENSE')
    '许可证/PyInstaller-COPYING.txt' = (Join-Path $installerInfo[0].FullName 'licenses/COPYING.txt')
    '许可证/Tcl-Tk-license.terms' = (Join-Path $runtimeRoot.Trim() 'tcl/tk8.6/license.terms')
    '许可证/sony-source.json' = (Join-Path $projectRoot 'assets/sony-source.json')
    '许可证/zeiss-source.json' = (Join-Path $projectRoot 'assets/zeiss-source.json')
}
foreach ($sourcePath in $files.Values) {
    if (-not (Test-Path -LiteralPath $sourcePath -PathType Leaf)) { throw ('Missing release file: ' + $sourcePath) }
}
$zipParent = [IO.Path]::GetDirectoryName($zipPath)
New-Item -ItemType Directory -Path $zipParent -Force | Out-Null
$tempZip = Join-Path $zipParent ('.portable-' + [guid]::NewGuid().ToString('N') + '.zip')
try {
    $archive = [IO.Compression.ZipFile]::Open($tempZip, [IO.Compression.ZipArchiveMode]::Create, [Text.Encoding]::UTF8)
    try {
        foreach ($entry in $files.GetEnumerator()) {
            [IO.Compression.ZipFileExtensions]::CreateEntryFromFile($archive, $entry.Value,
                ('相机水印/' + $entry.Key), [IO.Compression.CompressionLevel]::Optimal) | Out-Null
        }
    }
    finally { $archive.Dispose() }
    Move-Item -LiteralPath $tempZip -Destination $zipPath -Force
}
finally {
    if (Test-Path -LiteralPath $tempZip -PathType Leaf) { Remove-Item -LiteralPath $tempZip -Force }
}
Write-Output $zipPath
