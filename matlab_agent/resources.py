import csv,os,subprocess,time
from contextlib import contextmanager
from .config import ROOT
from .client import LocalError,OllamaClient
from .processes import hidden_process_options
from .diagnostics import event
from .cancellation import check_cancelled

# Measured 4B NF4 inference uses about 3.2 GiB allocated, plus CUDA context/cache.
# A listed MATLAB process alone does not mean training is running.
MIN_INFERENCE_FREE_MIB=4608
MAX_IDLE_UTILIZATION=10

def release_cached_model(keep=None):
    """이 앱이 올린 다른 백엔드의 모델을 내려 VRAM을 비운다. keep 백엔드는 유지한다."""
    from .config import load_config
    from .ollama_runtime import owned_server
    cfg=load_config()
    if keep!='ollama':
        local=OllamaClient(dict(cfg,timeout_seconds=5))
        if owned_server(local.host,local.port):
            try:
                if local.request('/api/ps').get('models'):local.unload()
            except LocalError:pass
    if keep!='llamacpp':
        from .llama_server import LlamaServerClient,owned_process
        proc=owned_process(int(cfg.get('llama_port',11436)))
        if proc is not None:
            LlamaServerClient._kill(proc);event('llama_server_stop',pid=proc.pid,reason='release_for_other_backend')

def gpu_query(fields,kind='gpu',cancel=None):
    # A driver query may briefly stall after MATLAB exits. Retry only that
    # transient timeout, never accept stale GPU data or skip admission checks.
    for attempt in range(2):
        check_cancelled(cancel)
        try:
            result=subprocess.run(['nvidia-smi',f'--query-{kind}={fields}','--format=csv,noheader,nounits'],
                                  capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=5,**hidden_process_options())
            check_cancelled(cancel)
            break
        except subprocess.TimeoutExpired:
            check_cancelled(cancel)
            if attempt:raise
            event('gpu_query_retry',reason='timeout',query_kind=kind)
    if result.returncode:
        raise LocalError('gpu_status_unavailable','GPU 상태를 확인하지 못했습니다. 잠시 후 다시 시도하세요.')
    return list(csv.reader(result.stdout.strip().splitlines(),skipinitialspace=True))

def check_gpu(purpose,cancel=None,resident_vram_mib=0):
    check_cancelled(cancel)
    try:
        jobs=gpu_query('process_name','compute-apps',cancel)
    except FileNotFoundError:
        # Non-NVIDIA/CPU-only Ollama hosts have no nvidia-smi.
        return
    except subprocess.TimeoutExpired as exc:
        raise LocalError('gpu_status_unavailable','GPU 상태 조회 시간이 초과되었습니다.') from exc
    names=[row[0].replace('\\','/').rsplit('/',1)[-1].lower() for row in jobs if row]
    matlab_present='matlab.exe' in names
    if any(name in ('python.exe','pythonw.exe') for name in names) or (purpose=='training' and matlab_present):
        event('gpu_admission',allowed=False,reason='other_compute_process',purpose=purpose)
        raise LocalError('gpu_busy','다른 Python GPU 작업 또는 MATLAB GPU 세션이 있어 학습/추론을 보류합니다. 해당 작업이 끝난 뒤 다시 시도하세요.')
    # Only inference may share an idle MATLAB context after several samples.
    # This is an admission check, not a system-wide GPU lock.
    idle_samples=0
    for sample in range(7):
        check_cancelled(cancel)
        try:
            devices=gpu_query('memory.free,utilization.gpu',cancel=cancel)
            free_mib,utilization=(float(value) for value in devices[0])
        except (IndexError,ValueError,subprocess.TimeoutExpired) as exc:
            raise LocalError('gpu_status_unavailable','GPU 여유 메모리와 사용률을 확인하지 못했습니다.') from exc
        minimum=MIN_INFERENCE_FREE_MIB if purpose=='inference' else 5500
        reusable=max(0,min(4096,resident_vram_mib)) if purpose=='inference' else 0
        enough=free_mib+reusable>=minimum and (not reusable or free_mib>=768)
        reason='low_vram' if not enough else ('active_gpu' if utilization>MAX_IDLE_UTILIZATION else 'idle')
        idle_samples=idle_samples+1 if reason=='idle' else 0
        # 이 앱의 모델이 이미 VRAM에 있으면 메모리는 확보된 상태이므로 유휴 표본 1회로 충분하다(약 1초 단축).
        needed=1 if reusable else 3
        event('gpu_admission',allowed=idle_samples>=needed,reason=reason,purpose=purpose,
              matlab_present=matlab_present,free_mib=free_mib,reusable_vram_mib=reusable,utilization=utilization,sample=sample+1)
        if reason=='low_vram':
            raise LocalError('gpu_memory_low',f'GPU 여유 메모리가 부족합니다 ({free_mib:.0f} MiB / 필요 {minimum} MiB). GPU 작업이 끝난 뒤 다시 시도하세요.')
        if idle_samples>=needed:return
        # Window creation or a just-finished request can leave one high sample.
        # Require three idle samples in a bounded three-second settling window.
        if sample<6:
            if cancel is None:time.sleep(.5)
            else:cancel.wait(.5)
    raise LocalError('gpu_busy',f'GPU가 계속 사용 중이거나 사용률이 불안정합니다 (최근 {utilization:.0f}%). GPU 작업이 끝난 뒤 다시 시도하세요.')

def _llama_running():
    try:
        from .config import load_config
        from .llama_server import owned_process
        return owned_process(int(load_config().get('llama_port',11436))) is not None
    except (OSError,ValueError):return False

@contextmanager
def inference_slot(*,purpose='inference',cancel=None,client=None):
    """앱·CLI·학습 간 배타 잠금. 다른 GPU 프로세스를 종료하지 않는다."""
    if purpose not in ('inference','training'):raise ValueError('Unknown GPU purpose')
    path=ROOT/'.runtime/inference.lock';path.parent.mkdir(exist_ok=True)
    f=path.open('a+b');f.seek(0);f.write(b'0');f.flush();f.seek(0)
    locked=False
    try:
        if os.name=='nt':
            import msvcrt
            try:msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1);locked=True
            except OSError:raise LocalError('busy','다른 앱/CLI 요청이 처리 중입니다.')
        backend=getattr(client,'backend','ollama' if isinstance(client,OllamaClient) else None)
        resident=client.resident_vram_mib() if purpose=='inference' and backend in ('ollama','llamacpp') else 0
        if purpose=='training' or (client is not None and (backend!='ollama' or _llama_running())):
            # 두 백엔드가 동시에 같은 모델을 VRAM에 올리지 않게 한다.
            release_cached_model(keep=backend if purpose=='inference' else None)
        check_gpu(purpose,cancel,resident)
        check_cancelled(cancel)
        yield
    finally:
        if locked:
            f.seek(0);msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)
        f.close()
