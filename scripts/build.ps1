$ErrorActionPreference='Stop'
$root=(Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Set-Location -LiteralPath $root
$target=[System.IO.Path]::GetFullPath((Join-Path $root 'dist\MATLABLocalAgent'))
if (!$target.StartsWith($root+[System.IO.Path]::DirectorySeparatorChar)) {throw 'Build output outside workspace'}
& (Join-Path $root '.venv\Scripts\python.exe') -c "import comtypes.client; comtypes.client.GetModule('UIAutomationCore.dll')"
if ($LASTEXITCODE -ne 0) {throw 'UI Automation type library generation failed'}
$arguments=@('-m','PyInstaller','--noconfirm','--windowed','--onedir','--name','MATLABLocalAgent','--hidden-import','comtypes.gen.UIAutomationClient','--collect-submodules','tokenizers','--exclude-module','torch','--exclude-module','PySide6.QtWebEngineCore','--exclude-module','PySide6.QtWebEngineWidgets','scripts/frozen_entry.py')
$p=Start-Process -FilePath (Join-Path $root '.venv\Scripts\python.exe') -ArgumentList $arguments -WorkingDirectory $root -WindowStyle Hidden -Wait -PassThru -RedirectStandardOutput (Join-Path $root 'reports\build.stdout.log') -RedirectStandardError (Join-Path $root 'reports\build.stderr.log')
if ($p.ExitCode -ne 0) {throw 'PyInstaller failed'}
[System.IO.File]::WriteAllText((Join-Path $root 'dist\MATLABLocalAgent\workspace_root.txt'),$root,[System.Text.UTF8Encoding]::new($false))
Write-Output (Join-Path $root 'dist\MATLABLocalAgent\MATLABLocalAgent.exe')
exit 0
