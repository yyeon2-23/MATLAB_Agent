"""Connect by the active window's PID, using only the installed local Engine API."""
import importlib
import json
import os
from pathlib import Path
import sys

from .config import ROOT
from .errors import LocalError

_dll_handles = []


def engine_api(exe):
    # Use MATLAB's own API in place; do not pip-install or download a runtime.
    home = Path(exe).resolve().parent
    if home.name.lower() == 'win64':
        home = home.parent
    home = home.parent
    dist = home / 'extern/engines/python/dist'
    for path in (dist, dist / 'matlab/engine/win64', home / 'extern/bin/win64'):
        if not path.is_dir():
            raise LocalError('matlab_engine_missing', '설치된 MATLAB의 로컬 연결 API를 찾지 못했습니다.')
        if str(path) not in sys.path:
            sys.path.insert(0, str(path))
    if os.name == 'nt':
        _dll_handles.append(os.add_dll_directory(str(home / 'bin/win64')))
    return importlib.import_module('matlab.engine')


def candidate_names(pids, available, registry=None):
    """Stale registrations cannot select another PID; connection rechecks it too."""
    registry = Path(registry or ROOT / '.runtime/matlab-sessions')
    names = []
    for pid in pids:
        possible = [f'MATLABAgent_{int(pid)}', f'MATLAB_{int(pid)}']
        try:
            entry = json.loads((registry / f'{int(pid)}.json').read_text(encoding='utf-8-sig'))
            if int(entry['pid']) == int(pid):
                possible.insert(0, entry['engine'])
        except (OSError, ValueError, KeyError, TypeError):
            pass
        for name in possible:
            if isinstance(name, str) and name in available and name not in names:
                names.append(name)
    return names


class Connection:
    def __init__(self, engine, pid, name):
        self.engine, self.pid, self.name = engine, pid, name

    def execute(self, code):
        # evalc returns output directly, without assigning anything in the workspace.
        quoted = code.replace("'", "''")
        return self.engine.eval("evalc('" + quoted + "')", nargout=1,
                                background=True).result(timeout=12)


def connect(pids, exe, api=None, registry=None):
    api = api or engine_api(exe)
    names = candidate_names(pids, api.find_matlab(), registry)
    if not names:
        raise LocalError('not_connected', '현재 MATLAB 창의 로컬 연결이 없습니다. MATLAB을 다시 시작해 주세요.')
    for name in names:
        # The explicit nonempty name is essential: no-name connect can start MATLAB.
        engine = api.connect_matlab(name, background=True).result(timeout=4)
        pid = int(engine.eval("feature('getpid')", nargout=1,
                              background=True).result(timeout=3))
        if pid in pids:
            return Connection(engine, pid, name)
    raise LocalError('wrong_session', '현재 MATLAB 창과 연결 세션이 달라 작업을 중단했습니다.')


def validate_workspace(result, pids, script_path=None):
    if result.get('status') != 'ready' or result.get('pid') not in pids:
        raise LocalError('matlab_session_mismatch', '현재 MATLAB 창의 작업공간을 확인하지 못했습니다.')
    if script_path:
        active = result.get('active_script')
        if not active or os.path.normcase(str(Path(active).resolve())) != os.path.normcase(str(Path(script_path).resolve())):
            raise LocalError('active_script_changed', '열린 스크립트가 바뀌었습니다. 사용할 코드 영역에서 다시 Ctrl+Q를 누르세요.')
    return result
