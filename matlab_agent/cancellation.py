"""Cooperative checks and force termination of processes created by this request."""
import subprocess,time
import psutil
from .errors import LocalError
from .diagnostics import event

def check_cancelled(cancel):
    if cancel is not None and cancel.is_set():
        raise LocalError('cancelled','요청을 취소하고 강제 중단했습니다. 답안을 복사하지 않습니다.')

def kill_process_tree(proc):
    """Accept a Popen owned by the caller, never a process-name search."""
    try:return _kill_process_tree(proc)
    except psutil.Error as exc:
        raise LocalError('cancel_failed','요청 프로세스 종료를 확인하지 못했습니다.') from exc

def _kill_process_tree(proc):
    try:
        root=psutil.Process(proc.pid)
        targets=list(reversed(root.children(recursive=True)))+[root]
    except psutil.NoSuchProcess:
        targets=[]
    for target in targets:
        try:target.kill()
        except psutil.NoSuchProcess:pass
    _,alive=psutil.wait_procs(targets,timeout=3)
    if alive:raise LocalError('cancel_failed','요청 프로세스 종료를 확인하지 못했습니다.')
    event('request_processes_stopped',pids=[p.pid for p in targets],confirmed=True)

def communicate(proc,input=None,timeout=180,cancel=None):
    start=time.monotonic();first=True
    try:
        while True:
            check_cancelled(cancel)
            remaining=timeout-(time.monotonic()-start)
            if remaining<=0:raise subprocess.TimeoutExpired(proc.args,timeout)
            try:
                result=proc.communicate(input if first else None,timeout=min(.1,remaining) if cancel is not None else remaining)
                check_cancelled(cancel)
                return result
            except subprocess.TimeoutExpired:
                first=False
                if time.monotonic()-start>=timeout:raise
    except (LocalError,subprocess.TimeoutExpired):
        kill_process_tree(proc)
        proc.communicate(timeout=3)
        raise
