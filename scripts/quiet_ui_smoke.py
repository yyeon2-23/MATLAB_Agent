"""새로 만든 검사 프로세스의 표시 창과 로딩 UI 정리를 실제 Windows에서 확인."""
import ctypes
from ctypes import wintypes as W
import json
import os
import sys
import threading
import time
from pathlib import Path

import psutil
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from matlab_agent.busy_pointer import BusyPointer
from matlab_agent.config import ROOT,load_config
from matlab_agent.diagnostics import BUILD
from matlab_agent.matlab import static_check


user32=ctypes.WinDLL('user32',use_last_error=True)
user32.GetForegroundWindow.restype=W.HWND
user32.GetWindowThreadProcessId.argtypes=[W.HWND,ctypes.POINTER(W.DWORD)]
user32.IsWindowVisible.argtypes=[W.HWND]
user32.GetClassNameW.argtypes=[W.HWND,W.LPWSTR,ctypes.c_int]
enum_callback=ctypes.WINFUNCTYPE(W.BOOL,W.HWND,W.LPARAM)
user32.EnumWindows.argtypes=[enum_callback,W.LPARAM]


def visible_windows():
    rows=[]
    @enum_callback
    def visit(hwnd,param):
        if user32.IsWindowVisible(hwnd):
            pid=W.DWORD();user32.GetWindowThreadProcessId(hwnd,ctypes.byref(pid))
            name=ctypes.create_unicode_buffer(128);user32.GetClassNameW(hwnd,name,128)
            rows.append((int(hwnd),pid.value,name.value))
        return True
    user32.EnumWindows(visit,0)
    return rows


def main():
    app=QApplication([]);app.setQuitOnLastWindowClosed(False)
    baseline={row[0] for row in visible_windows()}
    foreground_before=int(user32.GetForegroundWindow() or 0)
    pointer=BusyPointer();pointer.set_active(True);app.processEvents()
    foreground_after=int(user32.GetForegroundWindow() or 0)
    pointer.grab().save(str(ROOT/'reports/loading_pointer_preview.png'))
    result={'build':BUILD,'foreground_preserved_on_show':foreground_before==foreground_after,
            'spinner_visible_during_check':pointer.isVisible(),'child_visible_windows':[],
            'new_visible_console_windows':[]}
    done=threading.Event();seen=set();console_seen=set();child_pids=set()
    started=time.monotonic()
    def work():
        try:result['static_analysis']=static_check('x=1;\ny=x+2;',load_config()['matlab_exe'])
        except Exception as exc:result['error']=type(exc).__name__
        finally:done.set()
    worker=threading.Thread(target=work,daemon=True);worker.start()
    def poll():
        try:child_pids.update(p.pid for p in psutil.Process(os.getpid()).children(recursive=True))
        except psutil.Error:pass
        for hwnd,pid,cls in visible_windows():
            if pid in child_pids:seen.add((pid,cls))
            if hwnd not in baseline and cls in ('ConsoleWindowClass','CASCADIA_HOSTING_WINDOW_CLASS'):
                console_seen.add((pid,cls))
        if done.is_set():
            timer.stop();pointer.set_active(False);app.processEvents()
            result.update(child_visible_windows=sorted(seen),new_visible_console_windows=sorted(console_seen),
                          spinner_hidden_after=not pointer.isVisible(),timer_stopped_after=not pointer.timer.isActive(),
                          child_processes_observed=len(child_pids),elapsed_seconds=round(time.monotonic()-started,2))
            result['status']='passed' if (result.get('static_analysis',{}).get('status')=='passed'
                and result['foreground_preserved_on_show'] and result['spinner_hidden_after']
                and result['timer_stopped_after'] and not seen and not console_seen) else 'failed'
            (ROOT/'reports/quiet_ui_smoke.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
            app.quit()
    timer=QTimer();timer.timeout.connect(poll);timer.start(50)
    try:app.exec()
    finally:pointer.close()
    return 0 if result.get('status')=='passed' else 1


if __name__=='__main__':raise SystemExit(main())
