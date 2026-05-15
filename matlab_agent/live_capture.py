"""Read the Live Editor under the pointer through UI Automation, without input.

The capture runs in a short-lived child so a stalled accessibility provider can
be cancelled without stopping MATLAB or blocking the tray's hotkey handler.
"""
import ctypes
from ctypes import wintypes as W
import json
import os
from pathlib import Path
import subprocess
import sys
import time

from .cancellation import communicate, check_cancelled
from .config import ROOT
from .errors import LocalError
from .processes import hidden_process_options


def pointer_request(exe):
    from .capture_win import foreground, is_matlab_window, sequence, gui_metadata
    hwnd = foreground()
    if not is_matlab_window(hwnd, exe):
        raise LocalError('not_matlab', 'MATLAB 라이브 스크립트의 코드 영역 위에 마우스를 놓고 단축키를 누르세요.')
    if gui_metadata(hwnd).get('menu_active'):
        raise LocalError('menu_active', 'MATLAB 메뉴를 닫고 코드 영역 위에서 다시 누르세요.')
    user = ctypes.WinDLL('user32', use_last_error=True)
    point = W.POINT()
    if not user.GetPhysicalCursorPos(ctypes.byref(point)):
        raise LocalError('pointer_unavailable', '마우스 위치를 읽지 못했습니다.')
    user.WindowFromPhysicalPoint.argtypes = [W.POINT]
    user.WindowFromPhysicalPoint.restype = W.HWND
    if not is_matlab_window(user.WindowFromPhysicalPoint(point), exe):
        raise LocalError('not_matlab', '마우스가 MATLAB 창 위에 있지 않습니다. 코드 영역 위로 옮겨주세요.')
    return {'hwnd': hwnd, 'x': point.x, 'y': point.y, 'sequence': sequence()}


def capture(request, exe, cancel=None):
    check_cancelled(cancel)
    args = ([sys.executable, '--live-snapshot'] if getattr(sys, 'frozen', False)
            else [str(ROOT / '.venv/Scripts/python.exe'), '-m', 'matlab_agent.live_capture'])
    args += [str(request[k]) for k in ('hwnd', 'x', 'y')] + [exe]
    proc = subprocess.Popen(args, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            **hidden_process_options())
    try:
        out, _ = communicate(proc, timeout=20, cancel=cancel)
    except subprocess.TimeoutExpired as exc:
        raise LocalError('capture_timeout', 'MATLAB 영역 정보를 읽는 시간이 초과됐습니다. 다시 눌러주세요.') from exc
    try:
        result = json.loads(out.decode('utf-8'))
    except (ValueError, UnicodeError) as exc:
        raise LocalError('capture_failed', 'MATLAB 코드 영역을 읽지 못했습니다. 앱을 다시 시작해 주세요.') from exc
    if result.get('error'):
        raise LocalError(result['error'], result['message'])
    return result


def contains(rect, point):
    return rect[0] <= point[0] < rect[2] and rect[1] <= point[1] < rect[3]


def read_snapshot(hwnd, x, y, exe, verify_foreground=True):
    """UIA objects stay in this process. Return only serializable live content."""
    import comtypes.client
    T = comtypes.client.GetModule('UIAutomationCore.dll')
    from .capture_win import foreground, is_matlab_window
    user = ctypes.WinDLL('user32', use_last_error=True)
    user.SetThreadDpiAwarenessContext.argtypes = [W.HANDLE]
    user.SetThreadDpiAwarenessContext.restype = W.HANDLE
    old_dpi = user.SetThreadDpiAwarenessContext(W.HANDLE(-4))
    try:
        if not is_matlab_window(hwnd, exe):
            raise LocalError('not_matlab', 'MATLAB 창이 아닙니다.')
        def verify():
            if verify_foreground and foreground() != hwnd:
                raise LocalError('focus_changed', '영역을 읽는 동안 창이 바뀌었습니다. MATLAB에서 다시 누르세요.')
        verify()
        u = comtypes.client.CreateObject(T.CUIAutomation, interface=T.IUIAutomation)
        walker = u.RawViewWalker
        window = u.ElementFromHandle(hwnd)
        point = (x, y)
        def rect(e):
            r = e.CurrentBoundingRectangle
            return [r.left, r.top, r.right, r.bottom]
        def cls(e): return e.CurrentClassName or ''
        def children(e):
            child = walker.GetFirstChildElement(e)
            while child:
                yield child
                child = walker.GetNextSiblingElement(child)
        count = [0]
        def leaves(e, depth=0):
            count[0] += 1
            if count[0] > 30000 or depth > 35:
                raise LocalError('script_too_large', '스크립트의 접근성 정보가 너무 큽니다. 문서를 나눠 주세요.')
            subs = list(children(e))
            if not subs: return e.CurrentName or ''
            return ''.join(leaves(c, depth + 1) for c in subs)

        # CEF exposes its web accessibility tree lazily after the first request.
        editor = pane = None
        for _ in range(12):
            verify()
            elements = window.FindAll(4, u.CreateTrueCondition())
            for i in range(elements.Length):
                e = elements.GetElement(i)
                if 'editorWindow' in cls(e) and 'liveCode' in cls(e) and contains(rect(e), point):
                    editor = e; break
            if editor:
                elements = editor.FindAll(4, u.CreateTrueCondition())
                for i in range(elements.Length):
                    e = elements.GetElement(i)
                    if 'mwRichTextComponentDocument' in cls(e) and contains(rect(e), point):
                        pane = e; break
            if pane: break
            time.sleep(.15)
        if not pane or not editor:
            raise LocalError('not_code_region', '라이브 스크립트의 회색 코드 영역 위에 마우스를 놓으세요. 출력·설명·탭은 대상이 아닙니다.')

        # Walk raw containers: the control tree omits empty code lines.
        def find_root(e, depth=0):
            if 'rootNode' in cls(e).split(): return e
            if depth > 8: return None
            for c in children(e):
                found = find_root(c, depth + 1)
                if found: return found
            return None
        root = find_root(pane)
        if not root:
            raise LocalError('editor_unavailable', '이 편집기의 라이브 스크립트 구조를 읽을 수 없습니다.')
        nodes = list(children(root))
        rows = []; target = None; geometry = []
        for e in nodes:
            css = cls(e); bounds = rect(e); geometry.append(bounds)
            kind = ('code' if 'mwRichTextComponentLine' in css else
                    'heading' if 'heading-' in css else 'text')
            text = leaves(e)
            if kind == 'code' and contains(bounds, point): target = len(rows)
            rows.append([kind, text])
        if target is None:
            raise LocalError('not_code_region', '마우스가 코드 영역 안에 있지 않습니다. 빈 코드 줄 또는 코드 위에서 다시 누르세요.')
        if not rows or sum(len(t) for _, t in rows) > 1_000_000:
            raise LocalError('script_too_large', '라이브 스크립트 전체를 읽을 수 없습니다. 문서를 나눠 주세요.')

        # Read the path from this editor, never guess from a stale recent-file list.
        paths = []
        elements = editor.FindAll(4, u.CreateTrueCondition())
        for i in range(elements.Length):
            name = (elements.GetElement(i).CurrentName or '').strip()
            if name.lower().endswith(('.m', '.mlx')) and Path(name).is_absolute():
                paths.append(name)
        paths = list(dict.fromkeys(paths))
        if len(paths) != 1:
            raise LocalError('script_path_unknown', '스크립트를 한 번 저장하고 파일 경로 표시를 켠 뒤 다시 누르세요.')
        verify()
        if geometry != [rect(e) for e in nodes] or len(list(children(root))) != len(nodes):
            raise LocalError('editor_changed', '읽는 동안 스크롤 또는 문서가 바뀌었습니다. 다시 눌러주세요.')
        # Catch edits made during the snapshot, including changes without reflow.
        count[0] = 0
        if [leaves(e) for e in nodes] != [t for _, t in rows]:
            raise LocalError('editor_changed', '읽는 동안 코드가 바뀌었습니다. 다시 눌러주세요.')
        return {'path': paths[0], 'rows': rows, 'target': target}
    finally:
        if old_dpi: user.SetThreadDpiAwarenessContext(old_dpi)


def main(argv=None):
    args = argv if argv is not None else sys.argv[1:]
    try:
        result = read_snapshot(*map(int, args[:3]), args[3])
    except LocalError as exc:
        result = {'error': exc.kind, 'message': str(exc)}
    except Exception:
        result = {'error': 'accessibility_failed', 'message': 'MATLAB 접근성 정보를 읽지 못했습니다. 잠시 후 다시 누르세요.'}
    data = json.dumps(result, ensure_ascii=True).encode('utf-8')
    if sys.stdout is not None:
        sys.stdout.write(data.decode('utf-8')); sys.stdout.flush()
    else:  # PyInstaller --windowed still inherits the parent's stdout pipe.
        import msvcrt
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.GetStdHandle.argtypes = [W.DWORD]; kernel.GetStdHandle.restype = W.HANDLE
        fd = msvcrt.open_osfhandle(kernel.GetStdHandle(W.DWORD(-11)), os.O_WRONLY)
        with os.fdopen(fd, 'wb') as stream: stream.write(data)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
