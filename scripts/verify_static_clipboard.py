import json,sys
from PySide6.QtWidgets import QApplication,QWidget
from matlab_agent.capture_win import clone_mime,sequence,write_text_if_unchanged
from matlab_agent.config import ROOT,load_config
from matlab_agent.matlab import static_check
app=QApplication([]);owner=QWidget();hwnd=int(owner.winId());cb=app.clipboard()
original=clone_mime(cb.mimeData());owned=None
try:
    before=sequence();assert write_text_if_unchanged('MATLAB agent synthetic clipboard test',before,hwnd);owned=sequence();app.processEvents()
    assert cb.text()=='MATLAB agent synthetic clipboard test'
    assert not write_text_if_unchanged('should not overwrite',before,hwnd)
    assert cb.text()=='MATLAB agent synthetic clipboard test'
    clipboard={'status':'passed','atomic_write':True,'stale_sequence_preserved':True}
finally:
    if owned is not None and sequence()==owned:cb.setMimeData(clone_mime(original));app.processEvents()
bad=static_check('x = ;',load_config()['matlab_exe']);assert bad['status']=='failed',bad
(ROOT/'reports/static_clipboard.json').write_text(json.dumps({'clipboard':clipboard,'invalid_matlab':bad},ensure_ascii=False,indent=2),encoding='utf-8')
print('atomic clipboard and invalid MATLAB check passed')
