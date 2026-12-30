param()
$ErrorActionPreference='Stop'
$projectRoot=$PSScriptRoot
$record=Get-Content -LiteralPath (Join-Path $projectRoot 'assets/exiftool-source.json') -Raw | ConvertFrom-Json
if($record.version -ne '13.71'){throw 'Unexpected ExifTool version record.'}
$uri=[uri]$record.download_url
if($uri.Scheme -ne 'https' -or $uri.Host -ne 'downloads.sourceforge.net'){throw 'Unexpected ExifTool download source.'}
$targetRoot=Join-Path $projectRoot 'assets/tools/exiftool'
$target=Join-Path $targetRoot 'exiftool-13.71_64/exiftool.exe'
if(Test-Path -LiteralPath $target -PathType Leaf){Write-Output $target;return}
$work=Join-Path $projectRoot ('build/exiftool-download-'+[guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $work -Force | Out-Null
$zip=Join-Path $work 'exiftool-13.71_64.zip'
Invoke-WebRequest -Uri $uri -OutFile $zip
$actual=(Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash
if($actual -ine $record.archive_sha256){throw 'ExifTool archive SHA-256 mismatch; no executable has been installed.'}
$expanded=Join-Path $work 'expanded'
Expand-Archive -LiteralPath $zip -DestinationPath $expanded
$launchers=@(Get-ChildItem -LiteralPath $expanded -Recurse -File -Filter 'exiftool(-k).exe')
if($launchers.Count -ne 1){throw 'Official archive layout differs: expected exactly one launcher.'}
$package=$launchers[0].Directory.FullName
if(-not (Test-Path -LiteralPath (Join-Path $package 'exiftool_files/readme_windows.txt'))){throw 'Windows package notice is missing.'}
$destination=Join-Path $targetRoot 'exiftool-13.71_64'
if(Test-Path -LiteralPath $destination){throw 'A partial ExifTool directory already exists. Inspect it before retrying.'}
New-Item -ItemType Directory -Path $targetRoot -Force | Out-Null
Copy-Item -LiteralPath $package -Destination $destination -Recurse
Rename-Item -LiteralPath (Join-Path $destination 'exiftool(-k).exe') -NewName 'exiftool.exe'
Write-Output ('Verified ExifTool '+$record.version+' archive SHA-256: '+$actual)
Write-Output $target

