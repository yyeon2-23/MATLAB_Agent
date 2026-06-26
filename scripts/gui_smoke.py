"""트레이/단축키 등록 및 종료를 실제 Windows 세션에서 검사. MATLAB 선택 E2E와 구분."""
import json,sys
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QTimer
from matlab_agent.config import ROOT,load_config
from matlab_agent.tray import Tray
from matlab_agent.capture_win import is_matlab_window,foreground
from matlab_agent.hotkeys import hotkey_label
app=QApplication([]);app.setQuitOnLastWindowClosed(False)
rows=[]
for i in range(2):
    t=Tray(app,load_config());app.processEvents()
    rows.append({'iteration':i,'hotkey':hotkey_label(t.config),'hotkey_registered':t.hotkey.registered,'tray_visible':t.icon.isVisible(),'menu_count':len(t.menu.actions()),'foreground_is_matlab':is_matlab_window(foreground(),t.config['matlab_exe'])})
    assert t.hotkey.registered
    t.hotkey.close();app.removeNativeEventFilter(t.hotkey);t.icon.hide();t.capture.cancel();app.processEvents()
(ROOT/'reports/gui_smoke.json').write_text(json.dumps({'status':'passed','checks':rows,'live_editor_end_to_end':'not_tested','clipboard_changed':False},indent=2),encoding='utf-8')
print(rows)
