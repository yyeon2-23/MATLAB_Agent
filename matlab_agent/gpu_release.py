"""Attach to the user's existing MATLAB only; never start or kill MATLAB."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from .config import ROOT
from .errors import LocalError
from .cancellation import check_cancelled, communicate
from .diagnostics import event
from .processes import hidden_process_options


def matlab_pids(hwnd, exe):
    import psutil
    from .capture_win import pid_of
    expected = {Path(exe).resolve(), (Path(exe).parent / 'win64/MATLAB.exe').resolve()}
    proc = psutil.Process(pid_of(hwnd))
    chain = [proc] + proc.parents()
    matches = [p for p in chain if Path(p.exe()).resolve() in expected]
    if not matches:
        raise LocalError('not_matlab', '현재 MATLAB 세션을 확인하지 못했습니다.')
    root = matches[-1]
    return [p.pid for p in [root] + root.children(recursive=True)
            if Path(p.exe()).resolve() in expected]


def prepare_gpu(config, hwnd, cancel=None):
    if not config.get('auto_release_matlab_gpu', True):
        return
    from .resources import check_gpu, gpu_query, MAX_IDLE_UTILIZATION, MIN_INFERENCE_FREE_MIB
    try:
        check_gpu('inference', cancel)
        return
    except LocalError as exc:
        if exc.kind != 'gpu_memory_low':
            raise
    # Low memory alone says nothing about whether training has finished.
    for _ in range(3):
        check_cancelled(cancel)
        rows = gpu_query('memory.free,utilization.gpu', cancel=cancel)
        try:
            free, utilization = map(float, rows[0])
        except (IndexError, ValueError) as exc:
            raise LocalError('gpu_status_unavailable', 'GPU 상태를 확인하지 못했습니다.') from exc
        if utilization > MAX_IDLE_UTILIZATION:
            raise LocalError('gpu_busy', 'GPU 작업 중이어서 MATLAB 메모리를 자동 해제하지 않았습니다. 학습 완료 후 다시 누르세요.')
        if free >= MIN_INFERENCE_FREE_MIB:
            return
        if cancel is None:
            time.sleep(.5)
        elif cancel.wait(.5):
            check_cancelled(cancel)
    pids = matlab_pids(hwnd, config['matlab_exe'])
    command = ([sys.executable, '--gpu-release'] if getattr(sys, 'frozen', False)
               else [str(ROOT / '.venv/Scripts/python.exe'), '-m', 'matlab_agent.gpu_release'])
    # Only a short-lived metadata ticket touches disk, never workspace values.
    with tempfile.TemporaryDirectory(prefix='gpu-release-', dir=ROOT / '.runtime') as tmp:
        ticket = Path(tmp) / 'active'
        ticket.touch()
        payload = {'pids': pids, 'ticket': str(ticket), 'expires': time.time() + 15,
                   'root': str(ROOT.parent), 'matlab_exe': config['matlab_exe']}
        proc = subprocess.Popen(command, cwd=ROOT, stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                **hidden_process_options())
        try:
            out, _ = communicate(proc, json.dumps(payload).encode('utf-8'), timeout=18, cancel=cancel)
        except subprocess.TimeoutExpired as exc:
            raise LocalError('matlab_release_timeout', 'MATLAB 응답이 없어 해제를 중단했습니다. 학습 완료 후 다시 누르세요.') from exc
        try:
            result = json.loads(out.decode('utf-8'))
        except (ValueError, UnicodeError) as exc:
            raise LocalError('matlab_release_failed', 'MATLAB GPU 해제 결과를 확인하지 못했습니다.') from exc
    event('matlab_gpu_release', status=result.get('status'), reason=result.get('reason'),
          preserved=result.get('preserved', 0))
    if result.get('status') != 'released':
        reason = result.get('reason', 'unknown')
        messages = {
            'not_connected': "MATLAB 명령창에서 enableservice('AutomationServer',true)를 한 번 실행하세요.",
            'wrong_session': '연결된 MATLAB이 현재 창과 달라 해제하지 않았습니다.',
            'unsupported_workspace_type': '자동 보존을 지원하지 않는 변수가 있어 전체 초기화를 보류했습니다. 캐시만 최소화했습니다.',
            'global_variable': '전역 변수가 있어 전체 초기화를 보류했습니다. 캐시만 최소화했습니다.',
            'parallel_pool': '병렬 pool이 있어 자동 해제를 보류했습니다. 병렬 작업 종료 후 pool을 닫으세요.',
            'background_work': '백그라운드 계산이 있어 자동 해제를 보류했습니다.',
        }
        # Cache trimming may already have recovered sufficient memory.
        try:
            check_gpu('inference', cancel)
            return
        except LocalError:
            pass
        raise LocalError('matlab_release_' + reason, messages.get(reason, 'MATLAB이 실행 중이거나 요청이 만료되어 해제하지 않았습니다. 다시 시도하세요.'))
    check_gpu('inference', cancel)


def workspace_snapshot(config, hwnd, script_path=None, cancel=None):
    """Read fresh metadata for this window and file on every request."""
    from .matlab_session import validate_workspace
    from .capture_win import foreground
    check_cancelled(cancel)
    if foreground() != hwnd:
        raise LocalError('focus_changed', 'MATLAB 창이 바뀌었습니다. 현재 코드 영역에서 다시 누르세요.')
    pids = matlab_pids(hwnd, config['matlab_exe'])
    payload = {'action': 'workspace', 'pids': pids, 'root': str(ROOT.parent),
               'matlab_exe': config['matlab_exe']}
    command = ([sys.executable, '--gpu-release'] if getattr(sys, 'frozen', False)
               else [str(ROOT / '.venv/Scripts/python.exe'), '-m', 'matlab_agent.gpu_release'])
    proc = subprocess.Popen(command, cwd=ROOT, stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            **hidden_process_options())
    try:
        out, _ = communicate(proc, json.dumps(payload).encode('utf-8'), timeout=18, cancel=cancel)
    except subprocess.TimeoutExpired as exc:
        raise LocalError('matlab_session_timeout', '현재 MATLAB이 계산 중이거나 응답하지 않습니다. 완료 후 다시 누르세요.') from exc
    result = json.loads(out.decode('utf-8'))
    if foreground() != hwnd:
        raise LocalError('focus_changed', 'MATLAB 창이 바뀌었습니다. 현재 코드 영역에서 다시 누르세요.')
    return validate_workspace(result, pids, script_path)


def main():
    from .request_worker import pipe_stream
    source = pipe_stream('stdin', -10, 'r')
    output_pipe = pipe_stream('stdout', -11, 'w')
    payload = json.loads(source.readline())
    try:
        from .matlab_session import connect
        matlab = connect(payload['pids'], payload['matlab_exe'])
    except Exception as exc:
        reason = getattr(exc, 'kind', 'not_connected')
        print(json.dumps({'status': 'blocked', 'reason': reason,
                          'exception_type': type(exc).__name__,
                          'module': getattr(exc, 'name', None)}), file=output_pipe, flush=True)
        return
    def quote(value):
        return str(value).replace("'", "''")
    pids = ' '.join(str(int(pid)) for pid in payload['pids'])
    if payload.get('action') == 'workspace':
        expression = 'matlab_agent_session_info([' + pids + '])'
    else:
        expression = ("matlab_agent_gpu_release([" + pids + "], '"
                      + quote(payload['ticket']) + "', " + str(float(payload['expires'])) + ")")
    code = ("addpath('" + quote(payload['root']) + "'); "
            "fprintf('MATLAB_AGENT_GPU:%s\\n',jsonencode(" + expression + ")); ")
    try:
        output = matlab.execute(code)
        line = next(line.split('MATLAB_AGENT_GPU:', 1)[1] for line in output.splitlines()
                    if line.startswith('MATLAB_AGENT_GPU:'))
        result = json.loads(line)
    except Exception:
        result = {'status': 'blocked', 'reason': 'matlab_busy_or_error'}
    print(json.dumps(result), file=output_pipe, flush=True)


if __name__ == '__main__':
    main()
