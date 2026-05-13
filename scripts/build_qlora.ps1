$ErrorActionPreference='Stop'
$root=(Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Set-Location -LiteralPath $root
$name='MATLABLocalAgentQLoRA'
$target=[System.IO.Path]::GetFullPath((Join-Path $root ('dist\'+$name)))
if (!$target.StartsWith($root+[System.IO.Path]::DirectorySeparatorChar)) {throw 'Build output outside workspace'}
& (Join-Path $root '.venv\Scripts\python.exe') -c "import comtypes.client; comtypes.client.GetModule('UIAutomationCore.dll')"
if ($LASTEXITCODE -ne 0) {throw 'UI Automation type library generation failed'}
$arguments=@('-m','PyInstaller','--noconfirm','--windowed','--onedir','--name',$name,'--hidden-import','comtypes.gen.UIAutomationClient','--hidden-import','shlex','--collect-submodules','tokenizers','--exclude-module','torch','--exclude-module','PySide6.QtWebEngineCore','--exclude-module','PySide6.QtWebEngineWidgets','scripts/frozen_entry.py')
$p=Start-Process -FilePath (Join-Path $root '.venv\Scripts\python.exe') -ArgumentList $arguments -WorkingDirectory $root -WindowStyle Hidden -Wait -PassThru -RedirectStandardOutput (Join-Path $root 'reports\build_qlora.stdout.log') -RedirectStandardError (Join-Path $root 'reports\build_qlora.stderr.log')
if ($p.ExitCode -ne 0) {throw 'PyInstaller failed'}
[System.IO.File]::WriteAllText((Join-Path $target 'workspace_root.txt'),$root,[System.Text.UTF8Encoding]::new($false))
Write-Output (Join-Path $target ($name+'.exe'))
exit 0
