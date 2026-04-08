$ErrorActionPreference='Stop'
$root=(Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$exe=Join-Path $root '.runtime\ollama\ollama.exe'
if (!(Test-Path -LiteralPath $exe)) {throw 'Local Ollama is missing. Automatic downloads are disabled.'}
$env:OLLAMA_HOST='127.0.0.1:11435'
$env:OLLAMA_MODELS=Join-Path $root '.runtime\models'
$env:OLLAMA_NO_CLOUD='1'
$env:OLLAMA_NUM_PARALLEL='1'
$env:OLLAMA_MAX_LOADED_MODELS='1'
$env:OLLAMA_KEEP_ALIVE='0'
$env:OLLAMA_FLASH_ATTENTION='1'
$env:OLLAMA_KV_CACHE_TYPE='q8_0'
$env:HTTP_PROXY='http://127.0.0.1:9'
$env:HTTPS_PROXY='http://127.0.0.1:9'
$env:ALL_PROXY='http://127.0.0.1:9'
$env:NO_PROXY='127.0.0.1,localhost,::1'
$env:OLLAMA_DEBUG='0'
New-Item -ItemType Directory -Path (Join-Path $root 'logs') -Force | Out-Null
try {$null=Invoke-RestMethod 'http://127.0.0.1:11435/api/version' -TimeoutSec 2; Write-Output '서버가 이미 실행 중입니다.'; exit 0} catch {}
$p=Start-Process -FilePath $exe -ArgumentList 'serve' -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $root 'logs\ollama.out.log') -RedirectStandardError (Join-Path $root 'logs\ollama.err.log')
$p.Id | Set-Content (Join-Path $root '.runtime\server.pid')
Write-Output ('로컬 전용 서버 PID: '+$p.Id)
