"""실제 Windows 메시지 루프 검사. 키 입력/클립보드/MATLAB UI는 건드리지 않음."""
import ctypes
from ctypes import wintypes as W

from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QApplication

from matlab_agent.capture_win import HotkeyFilter, user32


def test_registered_hotkey_reaches_qt_callback():
    app = QApplication.instance() or QApplication([])
    app.setQuitOnLastWindowClosed(False)
    loop = QEventLoop()
    received = []
    def callback():
        received.append(True)
        loop.quit()
    hotkey = HotkeyFilter(callback, 2, 0x51)
    app.installNativeEventFilter(hotkey)
    try:
        hotkey.register()
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.GetCurrentThreadId.restype = W.DWORD
        thread_id = kernel.GetCurrentThreadId()
        user32.PostThreadMessageW.argtypes = [W.DWORD, W.UINT, W.WPARAM, W.LPARAM]
        assert user32.PostThreadMessageW(thread_id, 0x0312, hotkey.ID, (0x51 << 16) | 2)
        timer = QTimer()
        timer.setSingleShot(True)
        timer.timeout.connect(loop.quit)
        timer.start(1500)
        loop.exec()
        timer.stop()
        assert received == [True]
    finally:
        hotkey.close()
        app.removeNativeEventFilter(hotkey)
