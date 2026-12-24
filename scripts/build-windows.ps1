# Builds dist\CopyHop-Setup.exe. Needs .venv (see CONTRIBUTING.md), Inno Setup 6 and CopyHop.apk.
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot)
$v = [regex]::Match((Get-Content pc\store.py -Raw), 'VERSION = "([\d.]+)"').Groups[1].Value
if (-not (Test-Path CopyHop.apk)) { throw 'Build the phone app first: bash android/build.sh' }
New-Item -ItemType Directory -Force build | Out-Null
$t = ($v -replace '\.', ', ') + ', 0'
@"
VSVersionInfo(ffi=FixedFileInfo(filevers=($t), prodvers=($t)), kids=[StringFileInfo([StringTable('040904B0', [
  StringStruct('CompanyName', 'stym01'), StringStruct('FileDescription', 'CopyHop'), StringStruct('FileVersion', '$v'),
  StringStruct('ProductName', 'CopyHop'), StringStruct('ProductVersion', '$v'), StringStruct('LegalCopyright', 'MIT License')])]),
  VarFileInfo([VarStruct('Translation', [1033, 1200])])])
"@ | Out-File build\version.txt -Encoding ascii
.\.venv\Scripts\pyinstaller.exe --noconfirm --log-level WARN --distpath dist --workpath build installer\copyhop.spec
if ($LASTEXITCODE) { throw 'PyInstaller failed' }
$iscc = @("${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) { throw 'Install Inno Setup 6: winget install JRSoftware.InnoSetup' }
& $iscc /Qp "/DAppVersion=$v" installer\copyhop.iss
if ($LASTEXITCODE) { throw 'Inno Setup failed' }
Get-Item dist\CopyHop-Setup.exe | Select-Object Name, Length
