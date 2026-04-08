"""Stop runners only on this workspace's dedicated loopback Ollama server."""
import time
import os
import socket
import subprocess
from pathlib import Path
import psutil
from .config import ROOT
from .diagnostics import event


def ensure_running(cancel=None):
    """Start the dedicated local server as a child of the requesting worker."""
    from .cancellation import check_cancelled
    from .errors import LocalError
    from .processes import hidden_process_options
    check_cancelled(cancel)
    if owned_server('127.0.0.1', 11435) is not None: return
    with socket.socket() as probe:
        try: probe.bind(('127.0.0.1', 11435))
        except OSError as exc: raise LocalError('server_not_owned', '로컬 모델 포트를 다른 프로세스가 사용 중입니다.') from exc
    exe = ROOT / '.runtime/ollama/ollama.exe'
    if not exe.is_file(): raise LocalError('runtime_missing', '설치된 로컬 Ollama가 없습니다. 자동 다운로드하지 않습니다.')
    env = dict(os.environ, OLLAMA_HOST='127.0.0.1:11435', OLLAMA_MODELS=str(ROOT / '.runtime/models'),
               OLLAMA_NO_CLOUD='1', OLLAMA_NUM_PARALLEL='1', OLLAMA_MAX_LOADED_MODELS='1',
               OLLAMA_KEEP_ALIVE='0', OLLAMA_FLASH_ATTENTION='1', OLLAMA_KV_CACHE_TYPE='q8_0',
               HTTP_PROXY='http://127.0.0.1:9', HTTPS_PROXY='http://127.0.0.1:9',
               ALL_PROXY='http://127.0.0.1:9', NO_PROXY='127.0.0.1,localhost,::1')
    with (ROOT / 'logs/ollama.out.log').open('ab') as out, (ROOT / 'logs/ollama.err.log').open('ab') as err:
        proc = subprocess.Popen([str(exe), 'serve'], cwd=ROOT, env=env, stdout=out, stderr=err, **hidden_process_options())
    (ROOT / '.runtime/server.pid').write_text(str(proc.pid), encoding='ascii')
    for _ in range(100):
        check_cancelled(cancel)
        if proc.poll() is not None: break
        if owned_server('127.0.0.1', 11435) is not None: return
        if cancel is None: time.sleep(.1)
        else: cancel.wait(.1)
    raise LocalError('server_unavailable', '로컬 Ollama 서버를 시작하지 못했습니다.')

def owned_runners(server):
    """Only descendants using this workspace's verified inference binaries."""
    root=ROOT.resolve()
    result=[]
    for child in server.children(recursive=True):
        try:
            executable=Path(child.exe()).resolve();args=child.cmdline()
            legacy=executable==(root/'.runtime/ollama/ollama.exe') and 'runner' in args
            current=False
            if executable==root/'.runtime/ollama/lib/ollama/llama-server.exe':
                def option(key):return args[args.index(key)+1] if key in args else ''
                model=Path(option('--model')).resolve()
                current=(option('--host')=='127.0.0.1' and '--offline' in args
                         and model.is_relative_to(root/'.runtime/models/blobs') and model.is_file())
            if legacy or current:result.append(child)
        except (OSError,ValueError,IndexError,psutil.NoSuchProcess):pass
    return result

def owned_server(host,port):
    if host!='127.0.0.1' or port!=11435:return None
    try:
        server=psutil.Process(int((ROOT/'.runtime/server.pid').read_text().strip()))
        expected=(ROOT/'.runtime/ollama/ollama.exe').resolve()
        if Path(server.exe()).resolve()!=expected or 'serve' not in server.cmdline():return None
        if not any(c.status==psutil.CONN_LISTEN and c.laddr.ip==host and c.laddr.port==port for c in server.net_connections(kind='tcp')):return None
        return server
    except (OSError,ValueError,psutil.Error):return None

def stop_runner(host,port):
    server=owned_server(host,port)
    if server is None:
        event('ollama_cancel',confirmed=False,reason='unverified_server')
        return False
    stopped=[]
    try:
        # Repeat briefly to catch a runner still being launched when HTTP closes.
        for _ in range(6):
            targets=[]
            for child in owned_runners(server):
                try:
                    child.kill();targets.append(child);stopped.append(child.pid)
                except psutil.NoSuchProcess:pass
            _,alive=psutil.wait_procs(targets,timeout=3)
            if alive:raise psutil.TimeoutExpired(3)
            time.sleep(.1)
        event('ollama_cancel',confirmed=True,runner_pids=stopped,server_pid=server.pid)
        return True
    except psutil.Error:
        event('ollama_cancel',confirmed=False,reason='runner_stop_failed')
        return False
