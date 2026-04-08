param([string]$OutputDirectory = (Join-Path $PSScriptRoot '..\reports'))
$ErrorActionPreference = 'Continue'
New-Item -ItemType Directory -Path $OutputDirectory -Force | Out-Null
$items = [ordered]@{}
function Record([string]$Name,[string]$Command,[scriptblock]$Action) {
    $time=(Get-Date).ToString('o')
    try { $value=& $Action; $items[$Name]=[ordered]@{status='success';command=$Command;checked_at=$time;value=$value} }
    catch { $items[$Name]=[ordered]@{status='failed';command=$Command;checked_at=$time;error=$_.Exception.Message} }
}
Record execution 'Windows/WSL/SSH environment, process session' { [ordered]@{os=$env:OS;wsl=[bool]$env:WSL_DISTRO_NAME;ssh=[bool]$env:SSH_CONNECTION;session=(Get-Process -Id $PID).SessionId;workspace=(Resolve-Path (Join-Path $PSScriptRoot '..')).Path} }
Record os 'Get-CimInstance Win32_OperatingSystem' { Get-CimInstance Win32_OperatingSystem | Select-Object Caption,Version,OSArchitecture,TotalVisibleMemorySize,FreePhysicalMemory }
Record cpu 'Get-CimInstance Win32_Processor' { Get-CimInstance Win32_Processor | Select-Object Name }
Record ram 'Get-CimInstance Win32_ComputerSystem' { Get-CimInstance Win32_ComputerSystem | Select-Object TotalPhysicalMemory }
Record disks 'Get-PSDrive -PSProvider FileSystem' { Get-PSDrive -PSProvider FileSystem | Select-Object Name,Used,Free }
Record executables 'Get-Command python,py,matlab,ollama,nvidia-smi,nvcc' { Get-Command python,py,matlab,ollama,nvidia-smi,nvcc -ErrorAction SilentlyContinue | Select-Object Name,Source }
Record gpu 'nvidia-smi --query-gpu=name,memory.total,memory.used,memory.free,driver_version --format=csv' { & nvidia-smi --query-gpu=name,memory.total,memory.used,memory.free,driver_version --format=csv | Out-String }
Record gpu_processes 'nvidia-smi --query-compute-apps=pid,process_name,used_memory --format=csv' { & nvidia-smi --query-compute-apps=pid,process_name,used_memory --format=csv | Out-String }
Record cuda_toolkit 'nvcc --version' { & nvcc --version | Out-String }
Record cuda_directories 'C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA' { @(Get-ChildItem 'C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA' -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Name) }
Record python 'py -0p; python sys.version and torch' { & py -0p 2>&1 | Out-String; & python -c "import sys,torch;print(sys.executable,sys.version);print(torch.__version__,torch.version.cuda,torch.cuda.is_available())" | Out-String }
Record venvs 'Workspace pyvenv.cfg, VIRTUAL_ENV, CONDA_PREFIX' { [ordered]@{active=$env:VIRTUAL_ENV;conda=$env:CONDA_PREFIX;workspace=@(Get-ChildItem (Join-Path $PSScriptRoot '..') -Filter pyvenv.cfg -Recurse -ErrorAction SilentlyContinue | Select-Object -ExpandProperty FullName)} }
Record matlab_installs 'C:\Program Files\MATLAB; Win32_Process MATLAB' { [ordered]@{installed=@(Get-ChildItem 'C:\Program Files\MATLAB' -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Name);running=@(Get-CimInstance Win32_Process | Where-Object {$_.Name -eq 'MATLAB.exe'} | Select-Object ExecutablePath,ProcessId)} }
Record ollama 'ollama --version/list/ps' { $exe=Get-Command ollama -ErrorAction SilentlyContinue; if(!$exe){$candidate=Join-Path $PSScriptRoot '..\.runtime\ollama\ollama.exe'; if(Test-Path $candidate){$exe=$candidate}else{throw 'Ollama not installed'}}; & $exe --version; $oldHost=$env:OLLAMA_HOST; try {$env:OLLAMA_HOST='127.0.0.1:11435'; & $exe list; & $exe ps}finally{$env:OLLAMA_HOST=$oldHost} }
Record wsl 'wsl --status; wsl --list --verbose' { $oldEncoding=[Console]::OutputEncoding; try {[Console]::OutputEncoding=[System.Text.Encoding]::Unicode; & wsl --status | Out-String; & wsl --list --verbose | Out-String} finally {[Console]::OutputEncoding=$oldEncoding} }
$report=[ordered]@{checked_at=(Get-Date).ToString('o');items=$items;notes=@('GPU memory is dedicated VRAM; no shared memory added.','Driver CUDA capability, installed Toolkit, and PyTorch runtime are distinct.','No global packages were installed by this diagnostic.');matlab_diagnostics='matlab_diagnostics.json'}
$report | ConvertTo-Json -Depth 12 | Set-Content (Join-Path $OutputDirectory 'environment_report.json') -Encoding UTF8
$lines=@('# 환경 진단', '', ('확인 시각: '+$report.checked_at),'')
foreach($key in $items.Keys){$item=$items[$key];$lines+=@(('## '+$key),('상태: '+$item.status),('조회: `'+$item.command+'`'),'```json',($item | ConvertTo-Json -Depth 10),'```','')}
$lines | Set-Content (Join-Path $OutputDirectory 'environment_report.md') -Encoding UTF8
Write-Output (Join-Path $OutputDirectory 'environment_report.json')
