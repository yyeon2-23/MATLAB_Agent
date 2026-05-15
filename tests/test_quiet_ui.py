import ctypes
import json
import re
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from matlab_agent import matlab, tray
from matlab_agent.busy_pointer import BusyPointer
from matlab_agent.processes import hidden_process_options
from matlab_agent.session import Session


@pytest.fixture(scope='module')
def app():
    instance=QApplication.instance() or QApplication([])
    instance.setQuitOnLastWindowClosed(False)
    return instance


def test_matlab_check_hides_process_and_figures(tmp_path,monkeypatch):
    exe=tmp_path/'matlab.exe';exe.touch()
    seen={}
    def run(args,**kwargs):
        seen.update(kwargs)
        assert '-noFigureWindows' in args and '-batch' in args
        assert 'checkcode(' in args[-1]
        output=re.search(r"fopen\('([^']+)'",args[-1]).group(1)
        Path(output).write_text('[]',encoding='utf-8')
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr(matlab.subprocess,'run',run)
    assert matlab.static_check('x=1;',str(exe))['status']=='passed'
    assert seen['creationflags'] & subprocess.CREATE_NO_WINDOW
    assert seen['startupinfo'].dwFlags & subprocess.STARTF_USESHOWWINDOW
    assert seen['startupinfo'].wShowWindow==subprocess.SW_HIDE


def test_hidden_child_options_do_not_request_new_console():
    flags=hidden_process_options()['creationflags']
    assert flags & subprocess.CREATE_NO_WINDOW
    assert not flags & subprocess.CREATE_NEW_CONSOLE


def test_pointer_overlay_is_nonactivating_and_stops(app):
    get_foreground=ctypes.windll.user32.GetForegroundWindow
    get_foreground.restype=ctypes.c_void_p
    before=get_foreground()
    pointer=BusyPointer()
    try:
        pointer.set_active(True);app.processEvents()
        assert pointer.isVisible() and pointer.timer.isActive()
        assert pointer.windowFlags() & Qt.WindowType.WindowTransparentForInput
        assert pointer.windowFlags() & Qt.WindowType.WindowDoesNotAcceptFocus
        assert get_foreground()==before
        pointer.advance();assert pointer.frame==1 % len(pointer.frames)
        pointer.set_active(False);app.processEvents()
        assert not pointer.isVisible() and not pointer.timer.isActive()
    finally:pointer.close()


@pytest.mark.parametrize('outcome',['ready','error','needs_context','cancelled','ui_error','quit'])
def test_loading_tracks_request_lifecycle_through_validation(app,monkeypatch,outcome):
    # 실제 모델/클립보드 없이 트레이의 상태 갱신 및 정리 경로를 검사한다.
    monkeypatch.setattr(tray,'write_status',lambda *a,**k:None)
    t=tray.Tray.__new__(tray.Tray)
    t.session=Session();rid=t.session.begin();t.processing_request_id=rid
    t.busy_pointer=BusyPointer();t.config={'hotkey_modifiers':7};t.closing=False
    t.error_code='';t.message='';t.smoke=False;t.started_at='test';t.last_hotkey_at=None
    t.hotkey=SimpleNamespace(registered=True)
    t.icon=SimpleNamespace(setToolTip=lambda x:None,showMessage=lambda *a:None)
    t.capture=SimpleNamespace(restore=lambda:None,cancel=lambda:None)
    t.cancel_event=SimpleNamespace(set=lambda:None)
    try:
        t.progress(rid,'ANALYZING_SCRIPT')
        assert t.busy_pointer.active and t.busy_pointer.initial_analysis
        for state in ['RETRIEVING','CHECKING_RESOURCES','GENERATING','VALIDATING','CHECKING_RESOURCES','GENERATING_BASE_REPAIR','VALIDATING']:
            t.progress(rid,state)
            assert t.busy_pointer.active and not t.busy_pointer.initial_analysis
        if outcome=='cancelled':t.cancel()
        elif outcome=='ui_error':t.unhandled_exception(ValueError,ValueError('not logged'),None)
        elif outcome=='quit':t.closing=True;t.update()
        else:
            t.session.complete(rid,{'status':outcome,'code':'x=1;'},0);t.update()
        assert not t.busy_pointer.active and not t.busy_pointer.timer.isActive()
        # 취소된 이전 요청의 늦은 진행 신호가 표시를 되살리지 않는다.
        if outcome in ('cancelled','ui_error'):
            t.progress(rid,'GENERATING');assert not t.busy_pointer.active
    finally:t.busy_pointer.close()

def test_failed_request_preserves_clipboard_and_says_no_new_answer(monkeypatch):
    t=tray.Tray.__new__(tray.Tray);t.session=Session(latest='old=1;');rid=t.session.begin()
    calls=[];t.closing=False;t.error_code='';t.update=lambda:None
    t.capture=SimpleNamespace(restore=lambda:calls.append('restore'))
    t.icon=SimpleNamespace(showMessage=lambda title,msg:calls.append((title,msg)))
    monkeypatch.setattr(tray,'sequence',lambda:2)
    monkeypatch.setattr(tray,'write_text_if_unchanged',lambda *a:pytest.fail('Failure must not write an answer'))
    t.finished(rid,{'status':'error','code':'','error_kind':'gpu_busy','notes':['GPU가 계산 중입니다.']})
    assert calls[0]=='restore' and not t.session.latest
    assert '새 답안이 생성되지 않았습니다' in t.message
    assert '이전 클립보드' in t.message and 'GPU가 계산 중' in t.message

def test_worker_keeps_local_error_explanation(monkeypatch):
    from matlab_agent.client import LocalError
    t=tray.Tray.__new__(tray.Tray);t.session=Session();t.rid=t.session.begin()
    t.update=lambda:None;t.cancel_event=SimpleNamespace();t.config={};results=[]
    monkeypatch.setattr(tray,'prepare_gpu',lambda *args:None)
    monkeypatch.setattr(tray,'workspace_snapshot',lambda *args:{})
    def fail(*args,**kw):raise LocalError('gpu_busy','GPU가 계산 중입니다 (사용률 90%).')
    t.agent=SimpleNamespace(solve=fail);t.scripts=SimpleNamespace(resolve=lambda text:None)
    t.bridge=SimpleNamespace(done=SimpleNamespace(emit=lambda rid,result:results.append(result)),state=SimpleNamespace(emit=lambda *args:None))
    t.captured('fixed fixture',0);t.worker.join(timeout=2)
    assert results[0]['notes']==['GPU가 계산 중입니다 (사용률 90%).']
    assert results[0]['error_kind']=='gpu_busy'
