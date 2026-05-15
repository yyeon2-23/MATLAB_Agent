"""다른 앱 위에서도 보이는 포인터 옆 로딩 표시. 클릭/포커스를 받지 않는다."""
from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtGui import QCursor, QGuiApplication, QPainter
from PySide6.QtWidgets import QWidget
from .native_wait import wait_cursor_frames


class BusyPointer(QWidget):
    def __init__(self):
        flags = (Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint
                 | Qt.WindowType.WindowStaysOnTopHint
                 | Qt.WindowType.WindowTransparentForInput
                 | Qt.WindowType.WindowDoesNotAcceptFocus)
        super().__init__(None, flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setFixedSize(32, 32)
        self.setWindowTitle('MATLAB 도우미 처리 중')
        self.active = False
        self.initial_analysis = False
        self.frame = 0
        self.frames = wait_cursor_frames(round(32 * self.devicePixelRatioF()))
        for image in self.frames:
            image.setDevicePixelRatio(self.devicePixelRatioF())
        self.timer = QTimer(self)
        self.timer.setInterval(50)
        self.timer.timeout.connect(self.advance)

    def set_initial_analysis(self, initial_analysis):
        initial_analysis = bool(initial_analysis)
        if initial_analysis != self.initial_analysis:
            self.initial_analysis = initial_analysis
            self.update()

    def set_active(self, active):
        active = bool(active)
        if active == self.active:
            return
        self.active = active
        if active:
            self.frame = 0
            self.follow_pointer()
            self.show()
            self.timer.start()
        else:
            self.timer.stop()
            self.hide()

    def follow_pointer(self):
        pos = QCursor.pos()
        target = pos + QPoint(12, 0)
        screen = QGuiApplication.screenAt(pos)
        if screen:
            area = screen.geometry()
            if target.x() + self.width() > area.right():
                target.setX(pos.x() - self.width() - 8)
            if target.y() + self.height() > area.bottom():
                target.setY(pos.y() - self.height() - 8)
        self.move(target)

    def advance(self):
        self.frame = (self.frame + 1) % len(self.frames)
        self.follow_pointer()
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.drawImage(QPoint(0, 0), self.frames[self.frame])
        painter.end()

    def closeEvent(self, event):
        self.set_active(False)
        super().closeEvent(event)
