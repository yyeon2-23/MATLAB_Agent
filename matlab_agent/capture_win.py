"""RegisterHotKey/SendInput만 사용. 일반 키 입력 후킹/기록 없음."""
import ctypes,os,time,uuid
from ctypes import wintypes as W
from pathlib import Path
import psutil
from .diagnostics import event
from PySide6.QtCore import QObject,QTimer,Signal,QMimeData,QAbstractNativeEventFilter

user32=ctypes.WinDLL('user32',use_last_error=True) if os.name=='nt' else None
if user32:
    user32.GetForegroundWindow.restype=W.HWND
    user32.GetClipboardOwner.restype=W.HWND
    user32.GetClipboardSequenceNumber.restype=W.DWORD
    user32.GetWindowThreadProcessId.argtypes=[W.HWND,ctypes.POINTER(W.DWORD)]
    user32.GetAsyncKeyState.argtypes=[ctypes.c_int]
    user32.GetAsyncKeyState.restype=ctypes.c_short
    user32.RegisterHotKey.argtypes=[W.HWND,ctypes.c_int,W.UINT,W.UINT]
    user32.UnregisterHotKey.argtypes=[W.HWND,ctypes.c_int]
    user32.MapVirtualKeyW.argtypes=[W.UINT,W.UINT]
    user32.MapVirtualKeyW.restype=W.UINT

def sequence():return int(user32.GetClipboardSequenceNumber())
def foreground():return int(user32.GetForegroundWindow() or 0)
def pid_of(hwnd):
    pid=W.DWORD();user32.GetWindowThreadProcessId(hwnd,ctypes.byref(pid));return pid.value

def is_matlab_window(hwnd,exe):
    if not hwnd:return False
    configured=Path(exe).resolve()
    expected={os.path.normcase(str(configured)),os.path.normcase(str(configured.parent/'win64'/'MATLAB.exe'))}
    try:
        p=psutil.Process(pid_of(hwnd));chain=[p]+p.parents()
        # MATLAB renderer도 MATLAB 본체와 실제 부모 관계가 있는 경우에만 허용.
        return any(os.path.normcase(str(Path(a.exe()).resolve())) in expected for a in chain)
    except (psutil.Error,OSError):return False

def modifiers_down(key=0x4D):
    return any(user32.GetAsyncKeyState(k)&0x8000 for k in (0x10,0x11,0x12,0x5B,0x5C,key))

class KEYBDINPUT(ctypes.Structure):
    _fields_=[('wVk',W.WORD),('wScan',W.WORD),('dwFlags',W.DWORD),('time',W.DWORD),('dwExtraInfo',ctypes.c_size_t)]
class MOUSEINPUT(ctypes.Structure):
    _fields_=[('dx',W.LONG),('dy',W.LONG),('mouseData',W.DWORD),('dwFlags',W.DWORD),('time',W.DWORD),('dwExtraInfo',ctypes.c_size_t)]
class HARDWAREINPUT(ctypes.Structure):
    _fields_=[('uMsg',W.DWORD),('wParamL',W.WORD),('wParamH',W.WORD)]
class INPUTUNION(ctypes.Union):
    _fields_=[('ki',KEYBDINPUT),('mi',MOUSEINPUT),('hi',HARDWAREINPUT)]
class INPUT(ctypes.Structure):
    _fields_=[('type',W.DWORD),('u',INPUTUNION)]

def send_copy(pressed=None):
    # Live Editor의 웹 편집기도 물리 키(code)를 식별하도록 scan code를 제공한다.
    # wScan=0인 가상 키만 보내면 일부 편집기의 단축키 처리에서 키 식별이 누락된다.
    keys=[(0xA2,0),(0x43,0),(0x43,2),(0xA2,2)]
    if pressed is not None:keys=keys[:2] if pressed else keys[2:]
    data=(INPUT*len(keys))(*[INPUT(1,INPUTUNION(ki=KEYBDINPUT(0,user32.MapVirtualKeyW(k,0),0x0008|flag,0,0))) for k,flag in keys])
    user32.SendInput.argtypes=[W.UINT,ctypes.POINTER(INPUT),ctypes.c_int]
    if user32.SendInput(len(keys),data,ctypes.sizeof(INPUT))!=len(keys):raise OSError('SendInput failed (권한/UIPI 확인)')


class GUITHREADINFO(ctypes.Structure):
    _fields_=[('cbSize',W.DWORD),('flags',W.DWORD),('hwndActive',W.HWND),
              ('hwndFocus',W.HWND),('hwndCapture',W.HWND),('hwndMenuOwner',W.HWND),
              ('hwndMoveSize',W.HWND),('hwndCaret',W.HWND),('rcCaret',W.RECT)]


def gui_metadata(hwnd):
    """진단용 숫자/상태만 조회. 창 제목/편집 내용은 읽지 않는다."""
    info=GUITHREADINFO();info.cbSize=ctypes.sizeof(info)
    user32.GetGUIThreadInfo.argtypes=[W.DWORD,ctypes.POINTER(GUITHREADINFO)]
    thread_id=user32.GetWindowThreadProcessId(hwnd,None)
    if not user32.GetGUIThreadInfo(thread_id,ctypes.byref(info)):
        return {'gui_info_available':False}
    return {'gui_info_available':True,'menu_active':bool(info.flags & 0x1C),
            'focus_pid':pid_of(info.hwndFocus) if info.hwndFocus else 0}

def clone_mime(mime):
    clone=QMimeData()
    for fmt in mime.formats():clone.setData(fmt,mime.data(fmt))
    return clone

def write_text_if_unchanged(text,expected_sequence,owner_hwnd):
    """클립보드를 잠근 상태에서 시퀀스를 확인하고 코드만 원자적으로 기록."""
    kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    kernel.GlobalAlloc.argtypes=[W.UINT,ctypes.c_size_t];kernel.GlobalAlloc.restype=W.HGLOBAL
    kernel.GlobalLock.argtypes=[W.HGLOBAL];kernel.GlobalLock.restype=ctypes.c_void_p
    kernel.GlobalUnlock.argtypes=[W.HGLOBAL];kernel.GlobalFree.argtypes=[W.HGLOBAL]
    user32.OpenClipboard.argtypes=[W.HWND];user32.SetClipboardData.argtypes=[W.UINT,W.HANDLE];user32.SetClipboardData.restype=W.HANDLE
    data=(text+'\0').encode('utf-16-le');handle=kernel.GlobalAlloc(0x0002,len(data))
    if not handle:raise OSError('Clipboard allocation failed')
    pointer=kernel.GlobalLock(handle)
    if not pointer:kernel.GlobalFree(handle);raise OSError('Clipboard memory lock failed')
    ctypes.memmove(pointer,data,len(data));kernel.GlobalUnlock(handle);transferred=False
    if not user32.OpenClipboard(owner_hwnd):kernel.GlobalFree(handle);return False
    try:
        if sequence()!=expected_sequence:return False
        if not user32.EmptyClipboard():raise OSError('EmptyClipboard failed')
        if not user32.SetClipboardData(13,handle):raise OSError('SetClipboardData failed')
        transferred=True;return True
    finally:
        user32.CloseClipboard()
        if not transferred:kernel.GlobalFree(handle)

class HotkeyFilter(QAbstractNativeEventFilter):
    ID=0x4D41
    def __init__(self,callback,modifiers=0x0001|0x0002,key=0x4D):super().__init__();self.callback=callback;self.registered=False;self.modifiers=modifiers;self.key=key
    def register(self):
        self.registered=bool(user32.RegisterHotKey(None,self.ID,self.modifiers|0x4000,self.key))
        if not self.registered:raise OSError(f'단축키 등록 실패 (Windows {ctypes.get_last_error()}): 다른 앱이 사용 중일 수 있습니다.')
    def close(self):
        if self.registered:user32.UnregisterHotKey(None,self.ID);self.registered=False
    def nativeEventFilter(self,event_type,message):
        if bytes(event_type) not in (b'windows_generic_MSG',b'windows_dispatcher_MSG'):return False,0
        msg=W.MSG.from_address(int(message))
        if msg.message==0x0312 and msg.wParam==self.ID:self.callback();return True,0
        return False,0

class Capture(QObject):
    captured=Signal(str,int)
    failed=Signal(str)
    guidance=Signal(str)
    def __init__(self,clipboard,exe,hotkey_key=0x4D):
        self.hotkey_key=hotkey_key
        super().__init__();self.clipboard=clipboard;self.exe=exe;self.timer=QTimer(self);self.timer.timeout.connect(self.tick);self.snapshot=None;self.owned_sequence=None;self.phase='idle';self.settle_seconds=0.15;self.copy_timeout=5.0;self.press_seconds=0.08;self.keys_down=False;self.manual_timeout=20
    def start(self):
        self.hwnd=foreground();self.snapshot=None;self.owned_sequence=None
        if not is_matlab_window(self.hwnd,self.exe):self.failed.emit('not_matlab: 지정 MATLAB 프로세스의 창이 아닙니다.');return
        event('capture_started',pid=pid_of(self.hwnd),**gui_metadata(self.hwnd))
        self.phase='release';self.deadline=time.monotonic()+3;self.timer.start(20)
    def restore(self):
        if self.snapshot is not None and self.owned_sequence is not None and sequence()==self.owned_sequence:
            self.clipboard.setMimeData(clone_mime(self.snapshot))
        self.snapshot=None
    def abort(self,message):
        event('capture_failed',kind=message.split(':',1)[0],phase=self.phase,**gui_metadata(self.hwnd))
        self.timer.stop();self.release_keys();self.phase='idle';self.restore();self.failed.emit(message)
    def cancel(self):
        self.timer.stop();self.release_keys();self.phase='idle';self.restore()
    def release_keys(self):
        if self.keys_down:
            try:send_copy(False)
            except OSError:event('copy_release_failed')
            finally:self.keys_down=False
    def tick(self):
        if self.phase=='idle':return
        current=foreground()
        if current!=self.hwnd:
            event('capture_focus_changed',original_pid=pid_of(self.hwnd),current_pid=pid_of(current),current_is_matlab=is_matlab_window(current,self.exe))
            self.abort('focus_changed: 복사 전/도중 포커스가 바뀌었습니다. 선택 수집이 끝날 때까지 MATLAB 본문에 머물러 주세요.');return
        if self.phase=='release':
            if modifiers_down(self.hotkey_key):
                if time.monotonic()>self.deadline:self.abort('modifier_timeout: 단축키를 놓아주세요.')
                return
            self.phase='settle';self.deadline=time.monotonic()+self.settle_seconds
        if self.phase=='settle':
            if modifiers_down(self.hotkey_key):
                self.phase='release';self.deadline=time.monotonic()+3;return
            if time.monotonic()<self.deadline:return
            metadata=gui_metadata(self.hwnd)
            if metadata.get('menu_active'):
                self.abort('menu_active: MATLAB 메뉴가 활성화됐습니다. 메뉴를 닫고 본문을 다시 선택하세요. 계속되면 설정에서 Ctrl+Alt+Shift+M을 선택하세요.');return
            # 캡처 전 상태를 보관하고 nonce로 오래된 클립보드와 구분합니다.
            seq=sequence();self.snapshot=clone_mime(self.clipboard.mimeData())
            if seq!=sequence():self.abort('clipboard_changed: 복사 준비 중 클립보드 변경');return
            self.marker='MATLAB_AGENT_CAPTURE_'+uuid.uuid4().hex
            if foreground()!=self.hwnd or not is_matlab_window(self.hwnd,self.exe):self.abort('focus_changed');return
            self.clipboard.setText(self.marker);self.owned_sequence=sequence()
            if foreground()!=self.hwnd:self.abort('focus_changed');return
            try:self.keys_down=True;send_copy(True)
            except OSError:self.abort('copy_failed: Windows 복사 입력 실패');return
            event('copy_sent',**metadata)
            self.phase='copy_keys';self.deadline=time.monotonic()+self.press_seconds
        if self.phase=='copy_keys':
            if time.monotonic()<self.deadline:return
            self.release_keys()
            self.phase='copy';self.deadline=time.monotonic()+self.copy_timeout
        if self.phase in ('copy','manual_copy'):
            seq=sequence()
            if seq!=self.owned_sequence:
                owner=int(user32.GetClipboardOwner() or 0)
                if not is_matlab_window(owner,self.exe):self.abort('clipboard_changed: 다른 프로그램의 복사를 보존했습니다.');return
                self.owned_sequence=seq;text=self.clipboard.text()
                if seq!=sequence():self.abort('clipboard_changed');return
                if not text.strip():self.abort('empty_selection: 새 복사 내용이 비어 있습니다.');return
                if text==self.marker:self.abort('stale_clipboard: 선택 내용 확인 실패');return
                self.timer.stop();self.phase='idle';event('selection_received',characters=len(text));self.captured.emit(text,seq)
            elif time.monotonic()>self.deadline:
                if self.phase=='copy':
                    self.phase='manual_copy';self.deadline=time.monotonic()+self.manual_timeout
                    event('manual_copy_waiting')
                    self.guidance.emit('자동 복사 응답을 기다리고 있습니다. MATLAB 선택을 유지한 채 직접 Ctrl+C를 누르세요 (20초). 알림을 클릭하거나 다른 창으로 이동하지 마세요.')
                else:self.abort('copy_unconfirmed: MATLAB의 새 복사 결과를 받지 못했습니다. 본문을 다시 선택하고 설정된 도우미 단축키 다음에 직접 Ctrl+C를 눌러보세요. LLM은 호출하지 않았습니다.')
