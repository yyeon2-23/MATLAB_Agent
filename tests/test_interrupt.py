import json,subprocess,sys,threading,time
from types import SimpleNamespace
import psutil
import pytest
from matlab_agent.cancellation import communicate
from matlab_agent.client import LocalError,OllamaClient
from matlab_agent.processes import hidden_process_options
from matlab_agent.session import Session
from matlab_agent import tray,ollama_runtime

def test_cancel_kills_owned_process_and_child_only(tmp_path):
    pidfile=tmp_path/'child.json'
    program="import subprocess,sys,time,json; from pathlib import Path; p=subprocess.Popen([sys.executable,'-c','import time; time.sleep(60)']); Path(sys.argv[1]).write_text(json.dumps(p.pid)); time.sleep(60)"
    sentinel=subprocess.Popen([sys.executable,'-c','import time; time.sleep(60)'],**hidden_process_options())
    proc=subprocess.Popen([sys.executable,'-c',program,str(pidfile)],stdout=subprocess.PIPE,stderr=subprocess.PIPE,**hidden_process_options())
    cancel=threading.Event()
    try:
        deadline=time.monotonic()+5
        while not pidfile.exists() and time.monotonic()<deadline:time.sleep(.02)
        child=psutil.Process(json.loads(pidfile.read_text()))
        timer=threading.Timer(.1,cancel.set);timer.start();start=time.monotonic()
        with pytest.raises(LocalError) as error:communicate(proc,cancel=cancel)
        timer.join()
        assert error.value.kind=='cancelled' and time.monotonic()-start<4
        assert proc.poll() is not None and not child.is_running()
        assert sentinel.poll() is None
    finally:
        sentinel.kill();sentinel.wait()
        if proc.poll() is None:proc.kill();proc.wait()

def test_interruptible_pipe_preserves_input_across_poll_timeouts():
    proc=subprocess.Popen([sys.executable,'-c',"import sys,time; x=sys.stdin.read(); time.sleep(.3); print(x)"],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,**hidden_process_options())
    output,_=communicate(proc,'payload',cancel=threading.Event(),timeout=3)
    assert output.strip()=='payload'

def test_timeout_also_cleans_owned_process():
    proc=subprocess.Popen([sys.executable,'-c','import time; time.sleep(60)'],stdout=subprocess.PIPE,**hidden_process_options())
    with pytest.raises(subprocess.TimeoutExpired):communicate(proc,timeout=.1,cancel=threading.Event())
    assert proc.poll() is not None

def test_stale_completion_does_not_clear_new_request_busy():
    session=Session();old=session.begin();session.cancel()
    session.complete(old,{'status':'error','code':''},0)
    assert session.state=='CANCELLED' and not session.busy
    current=session.begin()
    assert not session.complete(old,{'status':'ready','code':'old=1;'},0)
    assert session.busy and session.active_request_id==current and not session.latest

def test_second_hotkey_cancels_once_and_blocks_third_until_stopped(monkeypatch):
    t=tray.Tray.__new__(tray.Tray);t.session=Session();rid=t.session.begin();t.session.state='GENERATING'
    t.cancel_event=threading.Event();t.closing=False;t.config={'hotkey_modifiers':2,'hotkey_key':81}
    t.last_hotkey_at=None;t.error_code='';t.update=lambda:None;calls=[]
    t.capture=SimpleNamespace(cancel=lambda:calls.append('cancel'),restore=lambda:calls.append('restore'))
    t.icon=SimpleNamespace(showMessage=lambda *args:None)
    monkeypatch.setattr(tray,'sequence',lambda:0)
    monkeypatch.setattr(tray,'write_text_if_unchanged',lambda *args:pytest.fail('Late answer copied'))
    t.trigger();assert t.cancel_event.is_set() and t.session.state=='CANCELLING'
    t.trigger();assert calls==['cancel'] and t.session.request_id==rid+1
    t.finished(rid,{'status':'ready','code':'late=1;'})
    assert t.session.state=='CANCELLED' and not t.session.busy and not t.session.latest
    assert '강제 중단 완료' in t.message

def test_unconfirmed_stop_is_not_reported_as_success(monkeypatch):
    t=tray.Tray.__new__(tray.Tray);t.session=Session();rid=t.session.begin();t.session.cancel()
    t.closing=False;t.config={};t.update=lambda:None
    t.capture=SimpleNamespace(restore=lambda:None);t.icon=SimpleNamespace(showMessage=lambda *a:None)
    monkeypatch.setattr(tray,'sequence',lambda:0)
    t.finished(rid,{'status':'error','code':'','error_kind':'cancel_unconfirmed'})
    assert t.session.state=='ERROR' and t.error_code=='cancel_unconfirmed'

def test_force_stop_refuses_other_servers(monkeypatch):
    monkeypatch.setattr(ollama_runtime.psutil,'Process',lambda *a:pytest.fail('Must not inspect unrelated server'))
    assert not ollama_runtime.stop_runner('127.0.0.1',11434)

def test_force_stop_kills_only_verified_runner(tmp_path,monkeypatch):
    monkeypatch.setattr(ollama_runtime,'ROOT',tmp_path)
    exe=tmp_path/'.runtime/ollama/ollama.exe';killed=[]
    class Child:
        pid=123
        def __init__(self,path,args):self.path=path;self.args=args
        def exe(self):return str(self.path)
        def cmdline(self):return self.args
        def kill(self):killed.append(self)
    good=Child(exe,['ollama.exe','runner','--port','5678'])
    other=Child(tmp_path/'MATLAB.exe',['MATLAB.exe'])
    wrong_command=Child(exe,['ollama.exe','serve'])
    server=SimpleNamespace(pid=99,children=lambda recursive:[good,other,wrong_command])
    monkeypatch.setattr(ollama_runtime,'owned_server',lambda *a:server)
    monkeypatch.setattr(ollama_runtime.psutil,'wait_procs',lambda targets,timeout:(targets,[]))
    monkeypatch.setattr(ollama_runtime.time,'sleep',lambda _:None)
    assert ollama_runtime.stop_runner('127.0.0.1',11435)
    assert killed and all(child is good for child in killed)


def test_current_llama_server_requires_owned_binary_local_model_and_offline(tmp_path,monkeypatch):
    monkeypatch.setattr(ollama_runtime,'ROOT',tmp_path)
    exe=tmp_path/'.runtime/ollama/lib/ollama/llama-server.exe'
    blob=tmp_path/'.runtime/models/blobs/sha256-test'
    blob.parent.mkdir(parents=True);blob.write_bytes(b'local-model')
    args=[str(exe),'--model',str(blob),'--host','127.0.0.1','--offline']
    def child(path,cmd):return SimpleNamespace(exe=lambda:str(path),cmdline=lambda:cmd)
    good=child(exe,args)
    candidates=[good,child(tmp_path/'llama-server.exe',args),child(exe,args[:-1]),
                child(exe,[str(exe),'--host','0.0.0.0','--model',str(blob),'--offline']),
                child(exe,[str(exe),'--host','127.0.0.1','--model',str(tmp_path/'foreign.gguf'),'--offline'])]
    server=SimpleNamespace(children=lambda **kw:candidates)
    assert ollama_runtime.owned_runners(server)==[good]
