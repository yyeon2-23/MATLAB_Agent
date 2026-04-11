import pytest
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QMimeData
import matlab_agent.capture_win as cw

@pytest.fixture(scope='module')
def app():return QApplication.instance() or QApplication([])

@pytest.fixture
def cap(app,monkeypatch):
    env={'seq':1,'hwnd':123,'matlab':True,'modifiers':False,'copy':None,'owner':123}
    class Clip:
        def __init__(self):self.m=QMimeData();self.m.setText('original')
        def mimeData(self):return self.m
        def setMimeData(self,m):self.m=m;env['seq']+=1
        def setText(self,text):m=QMimeData();m.setText(text);self.setMimeData(m)
        def text(self):return self.m.text()
    cb=Clip()
    monkeypatch.setattr(cw,'sequence',lambda:env['seq']);monkeypatch.setattr(cw,'foreground',lambda:env['hwnd'])
    monkeypatch.setattr(cw,'is_matlab_window',lambda h,e:env['matlab'] and h==123)
    monkeypatch.setattr(cw,'modifiers_down',lambda key=0x4D:env['modifiers'])
    monkeypatch.setattr(cw,'gui_metadata',lambda hwnd:{'menu_active':env.get('menu',False)})
    monkeypatch.setattr(cw,'send_copy',lambda pressed=None:cb.setText(env['copy']) if pressed is not False and env['copy'] is not None else None)
    monkeypatch.setattr(cw.user32,'GetClipboardOwner',lambda:env['owner'])
    c=cw.Capture(cb,'matlab.exe');c.settle_seconds=0;c.press_seconds=0;events=[];failures=[];c.captured.connect(lambda text,seq:events.append((text,seq)));c.failed.connect(failures.append)
    yield c,cb,env,events,failures
    c.timer.stop()

@pytest.mark.parametrize('text',['x=1;','% 설명\nx=1;'])
def test_code_and_mixed_selection(cap,text):
    c,cb,e,events,fail=cap;e['copy']=text;c.start();c.tick();c.tick();assert events[0][0]==text;assert not fail
def test_not_matlab_no_copy(cap):
    c,cb,e,events,fail=cap;e['matlab']=False;c.start();assert cb.text()=='original';assert fail[0].startswith('not_matlab')
def test_focus_changed_before_copy(cap):
    c,cb,e,events,fail=cap;c.start();e['hwnd']=999;c.tick();assert not events;assert cb.text()=='original'
def test_modifiers_release_first(cap):
    c,cb,e,events,fail=cap;e['modifiers']=True;c.start();c.tick();assert cb.text()=='original';e['modifiers']=False;c.tick();assert cb.text().startswith('MATLAB_AGENT')
def test_no_selection_stale_never_accepted(cap):
    c,cb,e,events,fail=cap;c.start();c.tick();c.deadline=0;c.tick();c.deadline=0;c.tick();assert not events;assert cb.text()=='original';assert fail[0].startswith('copy_unconfirmed')
def test_fresh_empty_selection(cap):
    c,cb,e,events,fail=cap;e['copy']='';c.start();c.tick();c.tick();assert not events;assert fail[0].startswith('empty_selection')
def test_other_copy_preserved(cap):
    c,cb,e,events,fail=cap;c.start();c.tick();e['owner']=999;cb.setText('user new');c.tick();assert not events;assert cb.text()=='user new'
def test_failure_restore_cannot_overwrite_later_change(cap):
    c,cb,e,events,fail=cap;e['copy']='x=1;';c.start();c.tick();c.tick();cb.setText('later');c.restore();assert cb.text()=='later'
def test_cancel_restores_own_sentinel(cap):
    c,cb,e,events,fail=cap;c.start();c.tick();c.cancel();assert cb.text()=='original';assert not events
def test_copy_input_failure(cap,monkeypatch):
    c,cb,e,events,fail=cap
    def broken(pressed=None):raise OSError('blocked')
    monkeypatch.setattr(cw,'send_copy',broken);c.start();c.tick();assert cb.text()=='original';assert fail[0].startswith('copy_failed')

def test_alt_menu_does_not_copy_or_clear_selection(cap):
    c,cb,e,events,fail=cap;e['menu']=True;c.start();c.tick()
    assert cb.text()=='original' and not events
    assert fail[0].startswith('menu_active')

def test_wait_for_key_release_to_settle(cap):
    c,cb,e,events,fail=cap;c.settle_seconds=10;c.start();c.tick()
    assert c.phase=='settle' and cb.text()=='original'
    e['hwnd']=999;c.tick()
    assert fail[0].startswith('focus_changed') and cb.text()=='original'

def test_ctrl_c_has_real_scan_codes(monkeypatch):
    packets=[]
    def send(count,data,size):
        packets.extend((x.u.ki.wVk,x.u.ki.wScan,x.u.ki.dwFlags) for x in data)
        return count
    monkeypatch.setattr(cw.user32,'SendInput',send)
    cw.send_copy()
    assert packets==[(0,0x1D,8),(0,0x2E,8),(0,0x2E,10),(0,0x1D,10)]

def test_manual_copy_is_fresh_matlab_copy_only(cap):
    c,cb,e,events,fail=cap;c.start();c.tick();c.deadline=0;c.tick()
    assert c.phase=='manual_copy' and not events and not fail
    cb.setText('manually copied selection');c.tick()
    assert events[0][0]=='manually copied selection' and not fail

def test_other_app_copy_during_manual_wait_is_preserved(cap):
    c,cb,e,events,fail=cap;c.start();c.tick();c.deadline=0;c.tick()
    e['owner']=999;cb.setText('other application copy');c.tick()
    assert not events and cb.text()=='other application copy'
    assert fail[0].startswith('clipboard_changed')

def test_key_up_is_sent_on_focus_loss_during_press(cap,monkeypatch):
    c,cb,e,events,fail=cap;keys=[]
    monkeypatch.setattr(cw,'send_copy',lambda pressed:keys.append(pressed))
    c.press_seconds=10;c.start();c.tick()
    assert c.keys_down and keys==[True]
    e['hwnd']=999;c.tick()
    assert not c.keys_down and keys==[True,False] and cb.text()=='original'
