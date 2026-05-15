import os
import itertools
import subprocess
import threading
from types import SimpleNamespace
import pytest
from matlab_agent import resources
from matlab_agent.client import LocalError

def gpu(monkeypatch,processes='',samples=('5700, 0',),returncode=0):
    samples=iter(itertools.chain(samples,itertools.repeat(samples[-1])));calls=[]
    def run(args,**kwargs):
        calls.append(args)
        output=processes if '--query-compute-apps=process_name' in args else next(samples)
        return SimpleNamespace(stdout=output,returncode=returncode)
    monkeypatch.setattr(resources.subprocess,'run',run)
    monkeypatch.setattr(resources.time,'sleep',lambda _:None)
    monkeypatch.setattr(resources,'release_cached_model',lambda **kw:None)
    return calls

@pytest.mark.skipif(os.name!='nt',reason='Windows byte-range lock')
def test_second_inference_cannot_take_training_lock(tmp_path,monkeypatch):
    monkeypatch.setattr(resources,'ROOT',tmp_path)
    gpu(monkeypatch,samples=('5700, 0','5700, 0'))
    with resources.inference_slot():
        with pytest.raises(LocalError) as error:
            with resources.inference_slot():pass
        assert error.value.kind=='busy'
    with resources.inference_slot():pass

def test_idle_matlab_gpu_context_allows_inference(tmp_path,monkeypatch):
    monkeypatch.setattr(resources,'ROOT',tmp_path)
    calls=gpu(monkeypatch,'C:/MATLAB/bin/MATLAB.exe\n',('5460, 0','5450, 2','5450, 0'))
    with resources.inference_slot():pass
    assert len(calls)==4

def test_one_transient_gpu_spike_settles_before_inference(monkeypatch):
    calls=gpu(monkeypatch,'C:/MATLAB/MATLAB.exe',('5460, 78','5460, 0','5460, 0','5460, 0'))
    resources.check_gpu('inference')
    assert len(calls)==5

@pytest.mark.parametrize('samples,kind',[
    (('5460, 90',),'gpu_busy'),
    (('5460, 0','5460, 75'),'gpu_busy'),
    (('3000, 0',),'gpu_memory_low'),
    (('5460, 0','3000, 0'),'gpu_memory_low'),
    (('5460, [N/A]',),'gpu_status_unavailable'),
    (('',),'gpu_status_unavailable'),
])
def test_active_or_unmeasurable_matlab_defers_request(tmp_path,monkeypatch,samples,kind):
    monkeypatch.setattr(resources,'ROOT',tmp_path)
    gpu(monkeypatch,'C:/MATLAB/bin/MATLAB.exe\n',samples)
    with pytest.raises(LocalError) as error:
        with resources.inference_slot():pass
    assert error.value.kind==kind

@pytest.mark.parametrize('name,purpose',[('python.exe','inference'),('pythonw.exe','inference'),('MATLAB.exe','training')])
def test_training_and_other_python_sessions_remain_exclusive(tmp_path,monkeypatch,name,purpose):
    monkeypatch.setattr(resources,'ROOT',tmp_path)
    calls=gpu(monkeypatch,'C:/programs/'+name+'\n')
    with pytest.raises(LocalError) as error:
        with resources.inference_slot(purpose=purpose):pass
    assert error.value.kind=='gpu_busy'
    assert len(calls)==1

def test_failed_driver_query_does_not_look_idle(monkeypatch):
    gpu(monkeypatch,returncode=1)
    with pytest.raises(LocalError) as error:resources.check_gpu('inference')
    assert error.value.kind=='gpu_status_unavailable'

def test_cpu_host_without_nvidia_tool_still_allowed(monkeypatch):
    def missing(*a,**kw):raise FileNotFoundError()
    monkeypatch.setattr(resources.subprocess,'run',missing)
    resources.check_gpu('inference')

def test_no_matlab_still_checks_memory_and_activity(monkeypatch):
    gpu(monkeypatch,samples=('5700, 95',))
    with pytest.raises(LocalError) as error:resources.check_gpu('inference')
    assert error.value.kind=='gpu_busy'


def test_driver_timeout_retried_once_and_never_treated_as_idle(monkeypatch):
    calls=[]
    def run(args,**kwargs):
        calls.append(args)
        if len(calls)==1:raise subprocess.TimeoutExpired(args,5)
        return SimpleNamespace(stdout='5700, 0',returncode=0)
    monkeypatch.setattr(resources.subprocess,'run',run)
    assert resources.gpu_query('memory.free,utilization.gpu')==[['5700','0']]
    assert len(calls)==2
    calls.clear()
    def stalled(args,**kwargs):
        calls.append(args);raise subprocess.TimeoutExpired(args,5)
    monkeypatch.setattr(resources.subprocess,'run',stalled)
    with pytest.raises(LocalError) as error:resources.check_gpu('inference')
    assert error.value.kind=='gpu_status_unavailable' and len(calls)==2


def test_driver_retry_honors_cancel(monkeypatch):
    cancel=threading.Event();calls=[]
    def run(args,**kwargs):
        calls.append(args);cancel.set();raise subprocess.TimeoutExpired(args,5)
    monkeypatch.setattr(resources.subprocess,'run',run)
    with pytest.raises(LocalError) as error:resources.gpu_query('process_name',cancel=cancel)
    assert error.value.kind=='cancelled' and len(calls)==1
