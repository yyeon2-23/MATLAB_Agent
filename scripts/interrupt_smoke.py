"""Fixed local requests; send WM_HOTKEY only to this test's Qt loop. No MATLAB UI or clipboard writes."""
import ctypes,json,subprocess,sys,threading,time
from ctypes import wintypes as W
from pathlib import Path
from types import SimpleNamespace
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import psutil
from PySide6.QtCore import QEventLoop,QTimer
from PySide6.QtWidgets import QApplication
from matlab_agent import tray
from matlab_agent.agent import Agent
from matlab_agent.capture_win import HotkeyFilter,user32
from matlab_agent.config import ROOT,load_config
from matlab_agent.diagnostics import setup_logging,BUILD
from matlab_agent.processes import hidden_process_options
from matlab_agent.session import Session
from matlab_agent.client import OllamaClient
from matlab_agent.ollama_runtime import owned_server,owned_runners

def gpu():
    p=subprocess.run(['nvidia-smi','--query-gpu=memory.used,utilization.gpu','--format=csv,noheader,nounits'],capture_output=True,text=True,timeout=5,**hidden_process_options())
    return [int(x.strip()) for x in p.stdout.splitlines()[0].split(',')]

def matlab_pids():
    return {p.pid for p in psutil.process_iter(['name']) if (p.info['name'] or '').lower()=='matlab.exe'}

def main():
    setup_logging();app=QApplication.instance() or QApplication([]);app.setQuitOnLastWindowClosed(False)
    before_matlab=matlab_pids();before_gpu=gpu();records=[]
    kernel=ctypes.WinDLL('kernel32',use_last_error=True);kernel.GetCurrentThreadId.restype=W.DWORD
    thread_id=kernel.GetCurrentThreadId();user32.PostThreadMessageW.argtypes=[W.DWORD,W.UINT,W.WPARAM,W.LPARAM]
    original_sequence=tray.sequence;original_write=tray.write_text_if_unchanged
    tray.sequence=lambda:0
    def no_copy(*args):raise AssertionError('Cancelled request attempted clipboard write')
    tray.write_text_if_unchanged=no_copy
    try:
        for backend in ('lora','ollama'):
            cfg=dict(load_config(),inference_backend=backend,matlab_static_analysis=False,num_predict=1536)
            t=tray.Tray.__new__(tray.Tray);t.config=cfg;t.session=Session();t.rid=t.session.begin();t.closing=False
            t.cancel_event=threading.Event();t.update=lambda:None;t.error_code='';t.message='';t.last_hotkey_at=None
            t.capture=SimpleNamespace(cancel=lambda:None,restore=lambda:None)
            t.icon=SimpleNamespace(showMessage=lambda *args:None)
            t.agent=Agent(cfg);t.bridge=tray.Bridge();t.bridge.state.connect(t.progress)
            loop=QEventLoop();results=[];started=time.monotonic();cancel_at=[None];peak=[before_gpu[0]]
            def finish(rid,result):
                t.finished(rid,result);results.append(result);loop.quit()
            t.bridge.done.connect(finish)
            hotkey=HotkeyFilter(t.trigger,2,0x51);app.installNativeEventFilter(hotkey);hotkey.register()
            timer=QTimer()
            def tick():
                if cancel_at[0] is not None:return
                used,util=gpu();peak[0]=max(peak[0],used)
                if used>2800 or time.monotonic()-started>90:
                    cancel_at[0]=time.monotonic()
                    assert user32.PostThreadMessageW(thread_id,0x0312,hotkey.ID,(0x51<<16)|2)
            timer.timeout.connect(tick);timer.start(200)
            t.captured('Write a MATLAB script defining 200 separate scalar variables named value1 through value200, each equal to its index. Include every assignment explicitly, no loop.',0)
            loop.exec();timer.stop();hotkey.close();app.removeNativeEventFilter(hotkey)
            t.worker.join(timeout=2)
            row={'backend':backend,'state':t.session.state,'error_kind':results[0].get('error_kind'),
                 'cancel_seconds':None if cancel_at[0] is None else time.monotonic()-cancel_at[0],
                 'peak_observed_gpu_mib':peak[0],'clipboard_written':False,'busy':t.session.busy}
            server=owned_server('127.0.0.1',11435)
            row['owned_runners_remaining']=[p.pid for p in owned_runners(server)] if server else None
            assert row['owned_runners_remaining']==[],row
            row['passed']=row['state']=='CANCELLED' and row['error_kind']=='cancelled' and not row['busy'] and row['cancel_seconds'] is not None and row['cancel_seconds']<5 and peak[0]>2800
            records.append(row);print(json.dumps(row),flush=True)
            assert row['passed'],row
            assert t.session.begin() is not None
            deadline=time.monotonic()+8
            while gpu()[0]>before_gpu[0]+256 and time.monotonic()<deadline:time.sleep(.2)
        followup=Agent(dict(load_config(),inference_backend='ollama',matlab_static_analysis=False)).solve('Create x = 2. Return only the assignment.')
        OllamaClient(load_config()).unload()
        after=gpu();after_matlab=matlab_pids()
        report={'build':BUILD,'status':'passed','cases':records,'followup_status':followup['status'],
                'gpu_before_mib':before_gpu[0],'gpu_after_mib':after[0],
                'user_matlab_processes_preserved':before_matlab.issubset(after_matlab),
                'models_loaded_after':OllamaClient(load_config()).request('/api/ps').get('models'),
                'scope':'Own Qt WM_HOTKEY delivery with fixed prompts; no physical editor selection or clipboard writes.'}
        assert followup['status']=='ready' and report['user_matlab_processes_preserved']
        (ROOT/'reports/interrupt_smoke.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
        print('passed',flush=True)
    finally:
        tray.sequence=original_sequence;tray.write_text_if_unchanged=original_write

if __name__=='__main__':main()
