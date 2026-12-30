param([string]$Python)
$ErrorActionPreference='Stop'
$projectRoot=$PSScriptRoot
$builderPython=Join-Path $projectRoot '.venv-build/Scripts/python.exe'
if(-not (Test-Path -LiteralPath $builderPython)){
    if($Python){
        $pythonCommand=@($Python)
    }elseif(Get-Command py -ErrorAction SilentlyContinue){
        $pythonCommand=@((Get-Command py).Source,'-3')
    }elseif(Get-Command python -ErrorAction SilentlyContinue){
        $pythonCommand=@((Get-Command python).Source)
    }else{throw 'Install Python 3.11+ or pass -Python C:\Path\python.exe.'}
    $pythonExe=$pythonCommand[0]
    $pythonArguments=@($pythonCommand | Select-Object -Skip 1)
    & $pythonExe @pythonArguments -m venv (Join-Path $projectRoot '.venv-build')
    if($LASTEXITCODE -ne 0){throw 'Cannot create the isolated build environment.'}
}
& $builderPython -c "import PyInstaller, PIL; assert PyInstaller.__version__ == '6.22.3' and PIL.__version__ == '13.0.0'"
if($LASTEXITCODE -ne 0){
    & $builderPython -m pip install --cache-dir (Join-Path $projectRoot '.packaging-cache') -r (Join-Path $projectRoot 'requirements-build.txt')
    if($LASTEXITCODE -ne 0){throw 'Cannot install the build dependencies.'}
}
$exiftool=Join-Path $projectRoot 'assets/tools/exiftool/exiftool-13.71_64/exiftool.exe'
if(-not (Test-Path -LiteralPath $exiftool)){throw 'Run fetch-exiftool.ps1 before building the portable release.'}
$env:PYINSTALLER_CONFIG_DIR=Join-Path $projectRoot 'build/pyinstaller-cache'
$buildTemp=Join-Path $projectRoot 'build/temp'
New-Item -ItemType Directory -Path $buildTemp -Force | Out-Null
$env:TEMP=$buildTemp
$env:TMP=$buildTemp
& $builderPython -m PyInstaller --noconfirm --distpath (Join-Path $projectRoot 'dist') --workpath (Join-Path $projectRoot 'build/pyinstaller') (Join-Path $projectRoot 'SonyWatermark.spec')
if($LASTEXITCODE -ne 0){throw 'EXE build failed.'}
if(-not (Test-Path -LiteralPath (Join-Path $projectRoot 'dist/settings.json'))){Copy-Item -LiteralPath (Join-Path $projectRoot 'settings.json') -Destination (Join-Path $projectRoot 'dist/settings.json')}
Copy-Item -LiteralPath (Join-Path $projectRoot '使用说明.md') -Destination (Join-Path $projectRoot 'dist/使用说明.md')
Write-Output (Join-Path $projectRoot 'dist/相机水印.exe')
& (Join-Path $projectRoot 'package-portable.ps1')

