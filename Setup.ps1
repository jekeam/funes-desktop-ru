param([string]$InstallDir=(Join-Path $env:LOCALAPPDATA 'FunesDesktop'),[switch]$NoLaunch,[string]$OfflineCache)
$ErrorActionPreference='Stop'
$ProgressPreference='SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12
$InstallDir=[IO.Path]::GetFullPath($InstallDir)
if(!$InstallDir -or $InstallDir -eq $PSScriptRoot -or $InstallDir.StartsWith($PSScriptRoot+'\',[StringComparison]::OrdinalIgnoreCase)){throw 'Choose a destination outside the source directory.'}
if(!(Test-Path -LiteralPath "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe")){throw 'Windows x64 with .NET Framework 4.8 required.'}
if(Get-Process -Name Funes -ErrorAction SilentlyContinue | Where-Object { !$NoLaunch -or $_.Path -eq (Join-Path $InstallDir "Funes.exe") }){throw 'Exit Funes from the notification area first.'}
$cache=Join-Path $env:LOCALAPPDATA 'FunesDesktopSetup'
New-Item -ItemType Directory -Force -Path $cache | Out-Null
$zip=Join-Path $cache 'python-3.14.8-embed-amd64.zip'
if($OfflineCache){$zip=Join-Path $OfflineCache 'python-embed.zip'}
if(!(Test-Path -LiteralPath $zip)){
    Write-Host 'Downloading Python 3.14.8...'
    Invoke-WebRequest -UseBasicParsing -Uri 'https://www.python.org/ftp/python/3.14.8/python-3.14.8-embed-amd64.zip' -OutFile "$zip.partial"
    Move-Item -LiteralPath "$zip.partial" -Destination $zip
}
if((Get-FileHash -LiteralPath $zip).Hash -ne 'A93ABE456AB01BD96D7A085B3CDB6566B3063F4241360D114142FBDB07F0A310'){throw "Python checksum failed: $zip"}
$rt=Join-Path $cache ([guid]::NewGuid().ToString('N'))
Expand-Archive -LiteralPath $zip -DestinationPath $rt
$opts=@($InstallDir)
if($OfflineCache){$opts+=@('--cache',[IO.Path]::GetFullPath($OfflineCache))}
if($NoLaunch){$opts+='--no-launch'}
& "$rt\python.exe" -B -X utf8 "$PSScriptRoot\install.py" @opts
if($LASTEXITCODE -ne 0){throw 'Installation failed. See above.'}
if((Split-Path $rt -Parent) -eq $cache -and (Split-Path $rt -Leaf) -match '^[0-9a-f]{32}$'){Remove-Item -LiteralPath $rt -Recurse -Force}
