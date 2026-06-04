"""Short-lived inference processes; only script memory stays in the tray.

Requests, progress and answers travel through anonymous pipes, never files.
The worker imports the model/tokenizer/retrieval code only after a request.
"""
import json
import os
import queue
import subprocess
import sys
import threading
import time
from dataclasses import asdict
from pathlib import Path

from .config import ROOT
from .cancellation import check_cancelled, kill_process_tree
from .errors import LocalError
from .processes import hidden_process_options
from .script_context import Script, ScriptContext, ScriptMemory


def dump_memory(memory, path=None):
    with memory.lock:
        files = memory.files if path is None else {k: v for k, v in memory.files.items() if k == os.path.normcase(str(path))}
        return {k: dict(v, **({'survey': asdict(v['survey'])} if v.get('survey') else {})) for k, v in files.items()}


def read_survey(data):
    from .live_script import Survey, ProblemBlock
    return Survey(**dict(data, blocks=[ProblemBlock(**b) for b in data['blocks']]))


def restore_memory(memory, files):
    with memory.lock:
        for key, value in files.items():
            memory.files[key] = dict(value, **({'survey': read_survey(value['survey'])} if value.get('survey') else {}))


def read_context(data):
    if data is None: return None
    data = dict(data)
    data['path'] = Path(data['path'])
    data['script'] = Script(Path(data['script']['path']), data['script']['lines'])
    if data['span'] is not None: data['span'] = tuple(data['span'])
    if data.get('hover'):
        from .live_script import LiveContext, ProblemBlock
        data['survey'] = read_survey(data['survey'])
        data['target'] = ProblemBlock(**data['target'])
        return LiveContext(**data)
    return ScriptContext(**data)


def worker_command():
    if getattr(sys, 'frozen', False): return [sys.executable, '--solve-request']
    return [str(ROOT / '.venv/Scripts/python.exe'), '-m', 'matlab_agent.request_worker']


class ProcessAgent:
    def __init__(self, config):
        self.config = config
        self.memory = ScriptMemory()
        self.lock = threading.Lock()

    def solve_snapshot(self, snapshot, cancel=None, progress=lambda state: None):
        return self.solve('', cancel, progress, snapshot=snapshot)

    def solve(self, problem, cancel=None, progress=lambda state: None, script=None, snapshot=None):
        check_cancelled(cancel)
        if not self.lock.acquire(blocking=False): raise LocalError('busy', '이미 처리 중인 요청이 있습니다.')
        proc = None
        try:
            path = script.path if script is not None else snapshot['path'] if snapshot is not None else None
            request = {'config': self.config, 'problem': problem, 'snapshot': snapshot,
                       'script': asdict(script) if script is not None else None,
                       'memory': dump_memory(self.memory, path) if path is not None else {}}
            env = dict(os.environ, PYTHONIOENCODING='utf-8', MATLAB_AGENT_ROOT=str(ROOT))
            proc = subprocess.Popen(worker_command(), cwd=ROOT, env=env, stdin=subprocess.PIPE,
                                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                    text=True, encoding='utf-8', **hidden_process_options())
            messages = queue.Queue()
            def read():
                try:
                    for line in proc.stdout: messages.put(line)
                finally: messages.put(None)
            reader = threading.Thread(target=read, daemon=True); reader.start()
            proc.stdin.write(json.dumps(request, ensure_ascii=True, default=str) + '\n'); proc.stdin.flush()
            deadline = time.monotonic() + self.config.get('timeout_seconds', 180) * 3 + 120
            cancellation_sent = None; result = None
            while True:
                if cancel is not None and cancel.is_set() and cancellation_sent is None:
                    cancellation_sent = time.monotonic()
                    try: proc.stdin.write('{"cancel":true}\n'); proc.stdin.flush()
                    except OSError: pass
                if cancellation_sent is not None and time.monotonic() - cancellation_sent > 6:
                    kill_process_tree(proc); check_cancelled(cancel)
                if time.monotonic() > deadline:
                    raise LocalError('timeout', '로컬 요청 시간 제한을 초과했습니다.')
                try: line = messages.get(timeout=.05)
                except queue.Empty: continue
                if line is None: break
                try: message = json.loads(line)
                except ValueError as exc: raise LocalError('worker_protocol', '추론 프로세스 응답을 읽지 못했습니다.') from exc
                if message['type'] == 'state':
                    if cancellation_sent is None: progress(message['state'])
                elif message['type'] == 'result': result = message
            proc.wait(timeout=5); reader.join(timeout=1)
            check_cancelled(cancel)
            if proc.returncode or result is None:
                raise LocalError('worker_failed', '추론 프로세스가 응답 없이 종료되었습니다. 다시 시도하세요.')
            restore_memory(self.memory, result.get('memory', {}))
            if result.get('error'):
                raise LocalError(result['error'], result['message'])
            return result['answer']
        finally:
            try:
                if proc is not None:
                    if proc.poll() is None: kill_process_tree(proc)
                    for stream in (proc.stdin, proc.stdout):
                        if stream is not None: stream.close()
            finally: self.lock.release()


def stop_children():
    """Release only descendants created by this worker, including failed loads."""
    import psutil
    children = psutil.Process().children(recursive=True)
    for child in reversed(children):
        try: child.kill()
        except psutil.NoSuchProcess: pass
    _, alive = psutil.wait_procs(children, timeout=3)
    if alive: raise LocalError('cancel_failed', '추론 프로세스 종료를 확인하지 못했습니다.')


def execute(request, cancel, emit):
    from .agent import Agent
    from .diagnostics import exception
    agent = None
    try:
        check_cancelled(cancel)
        cfg = dict(request['config'], keep_alive=0)
        # Alternative backends are also started on demand, never at login.
        if cfg.get('inference_backend', 'ollama') == 'ollama' or (cfg.get('inference_backend') == 'lora' and cfg.get('lora_repair_with_base')):
            from .ollama_runtime import ensure_running
            ensure_running(cancel)
        agent = Agent(cfg)
        restore_memory(agent.memory, request.get('memory', {}))
        script = read_context(request.get('script'))
        problem = request['problem']
        if request.get('snapshot') is not None:
            from .live_script import context_from_snapshot
            script = context_from_snapshot(request['snapshot'])
            problem = script.problem()
        check_cancelled(cancel)
        answer = agent.solve(problem, cancel, lambda state: emit({'type': 'state', 'state': state}), script=script)
        result = {'type': 'result', 'answer': answer}
    except Exception as exc:
        kind = exception('request_worker', exc)
        result = {'type': 'result', 'error': kind,
                  'message': str(exc) if isinstance(exc, LocalError) else '추론 처리 중 오류가 발생했습니다 (' + kind + ').'}
    finally:
        try: stop_children()
        except Exception as exc:
            kind = exception('worker_cleanup', exc)
            result = {'type': 'result', 'error': 'cancel_failed', 'message': '추론 프로세스 종료를 확인하지 못했습니다 (' + kind + ').'}
    if agent is not None: result['memory'] = dump_memory(agent.memory)
    return result


def pipe_stream(name, handle_id, mode):
    stream = getattr(sys, name)
    if stream is not None: return stream
    # A windowed PyInstaller exe has no sys.std*, but inherits anonymous pipes.
    import ctypes
    import msvcrt
    from ctypes import wintypes
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.GetStdHandle.argtypes = [wintypes.DWORD]; kernel.GetStdHandle.restype = wintypes.HANDLE
    fd = msvcrt.open_osfhandle(kernel.GetStdHandle(wintypes.DWORD(handle_id)), os.O_RDONLY if mode == 'r' else os.O_WRONLY)
    return os.fdopen(fd, mode, encoding='utf-8')


def main():
    from .diagnostics import setup_logging
    setup_logging()
    source = pipe_stream('stdin', -10, 'r'); output = pipe_stream('stdout', -11, 'w')
    # Read the inherited descriptor directly: a daemon blocked in a buffered
    # TextIO readline would hold its lock during Python interpreter shutdown.
    raw = b''
    while b'\n' not in raw:
        part = os.read(source.fileno(), 65536)
        if not part: return 1
        raw += part
    line, pending = raw.split(b'\n', 1)
    request = json.loads(line); cancel = threading.Event()
    def listen():
        # Parent exit closes the pipe and cancels computation as well.
        try:
            if not pending: os.read(source.fileno(), 4096)
        finally: cancel.set()
    threading.Thread(target=listen, daemon=True).start()
    def emit(message):
        output.write(json.dumps(message, ensure_ascii=True, default=str) + '\n'); output.flush()
    emit(execute(request, cancel, emit))
    return 0


if __name__ == '__main__': raise SystemExit(main())
