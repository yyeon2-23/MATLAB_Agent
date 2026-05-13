import json
from pathlib import Path
import threading
from types import SimpleNamespace
import pytest
from matlab_agent.client import OllamaClient,LocalError
from matlab_agent.config import ROOT,load_config
from matlab_agent.offline import audit,local_address
from matlab_agent import matlab,resources


@pytest.mark.parametrize('host',['example.com','8.8.8.8','192.168.1.10','::ffff:8.8.8.8'])
def test_external_destinations_rejected_without_network_io(host):
    assert not local_address(host)
    with pytest.raises(OSError,match='Offline policy'):audit('socket.getaddrinfo',(host,443))
    with pytest.raises(OSError,match='Offline policy'):audit('socket.connect',(None,(host,443)))


@pytest.mark.parametrize('endpoint',['/api/pull','/api/push','/api/create','/api/chat?remote=1'])
def test_external_or_mutating_endpoint_rejected_before_transport(monkeypatch,endpoint):
    c=OllamaClient(load_config());calls=[]
    monkeypatch.setattr(c,'_request',lambda *a,**kw:calls.append(a))
    with pytest.raises(LocalError) as e:c.request(endpoint,{'model':c.config['model']})
    assert e.value.kind=='offline_endpoint' and calls==[]


def test_model_switch_through_raw_request_is_rejected(monkeypatch):
    c=OllamaClient(load_config());calls=[]
    monkeypatch.setattr(c,'_request',lambda *a,**kw:calls.append(a))
    with pytest.raises(LocalError):c.request('/api/chat',{'model':'uninstalled-model'})
    assert not calls


def test_network_download_sources_removed():
    for rel in ['training/crawl_docs.py','training/collect_official_examples.py','training/download_model.py','scripts/download_runtime.py']:
        assert not (ROOT/rel).exists()
    for folder in ['matlab_agent','training','scripts']:
        for path in (ROOT/folder).glob('*.py'):
            text=path.read_text(encoding='utf-8')
            assert 'urllib.request' not in text and 'snapshot_download(' not in text and 'hf_hub_download(' not in text,path
    source=(ROOT/'Modelfile').read_text(encoding='utf-8').splitlines()[0].removeprefix('FROM ')
    assert (ROOT/source).is_file()


def test_local_training_sources_exist_without_network():
    import sqlite3
    with sqlite3.connect((ROOT/'knowledge/r2026a/documentation.sqlite3').as_uri()+'?mode=ro',uri=True) as db:
        for note in json.loads((ROOT/'training/reference_notes.json').read_text(encoding='utf-8')):
            url=note['url'].replace('/help/','/help/releases/R2026a/') if '/releases/' not in note['url'] else note['url']
            assert db.execute('SELECT sha256 FROM reference_items WHERE url=? AND language=?',(url,'en')).fetchone(),note['source_id']


def test_resident_credit_requires_verified_server_model_context_and_runner(monkeypatch):
    from matlab_agent import ollama_runtime
    c=OllamaClient(load_config())
    monkeypatch.setattr(ollama_runtime,'owned_server',lambda *a:None)
    assert c.resident_vram_mib()==0
    runner=SimpleNamespace(exe=lambda:str(ROOT/'.runtime/ollama/ollama.exe'),cmdline=lambda:['ollama.exe','runner'])
    monkeypatch.setattr(ollama_runtime,'owned_server',lambda *a:SimpleNamespace(children=lambda **kw:[runner]))
    model={'name':c.config['model'],'context_length':c.config['num_ctx'],'size_vram':3000*1024**2}
    monkeypatch.setattr(c,'request',lambda *a,**kw:{'models':[model]})
    assert c.resident_vram_mib()==3000
    model['name']='someone-else';assert c.resident_vram_mib()==0
    model['name']=c.config['model'];model['context_length']=1024;assert c.resident_vram_mib()==0


def test_warm_model_reuses_only_its_memory_and_preserves_headroom(monkeypatch):
    from tests.test_resources import gpu
    gpu(monkeypatch,samples=('1800, 0',))
    resources.check_gpu('inference',resident_vram_mib=3000)
    with pytest.raises(LocalError):resources.check_gpu('inference',resident_vram_mib=0)
    gpu(monkeypatch,samples=('700, 0',))
    with pytest.raises(LocalError):resources.check_gpu('inference',resident_vram_mib=4000)
    gpu(monkeypatch,samples=('1800, 95',))
    with pytest.raises(LocalError):resources.check_gpu('inference',resident_vram_mib=3000)


def test_static_cache_exact_code_version_and_cancel(tmp_path,monkeypatch):
    exe=tmp_path/'bin/matlab.exe';exe.parent.mkdir();exe.write_bytes(b'test')
    version=tmp_path/'VersionInfo.xml';version.write_text('R2026a')
    calls=[]
    def check(*a,**kw):calls.append(a);return {'status':'passed','errors':[],'execution_tested':False}
    monkeypatch.setattr(matlab,'_static_check',check)
    first=matlab.static_check('A=zeros(3);',str(exe));first['errors'].append('caller mutation')
    second=matlab.static_check('A=zeros(3);',str(exe))
    assert second['cache_hit'] and second['errors']==[] and len(calls)==1
    matlab.static_check('A=zeros(4);',str(exe));assert len(calls)==2
    exe.write_bytes(b'updated-version')
    assert not matlab.static_check('A=zeros(3);',str(exe))['cache_hit']
    cancel=threading.Event();cancel.set()
    with pytest.raises(LocalError):matlab.static_check('A=zeros(3);',str(exe),cancel=cancel)


def test_failed_static_analysis_is_never_cached(tmp_path,monkeypatch):
    exe=tmp_path/'matlab.exe';exe.write_bytes(b'test');calls=[]
    monkeypatch.setattr(matlab,'_static_check',lambda *a,**kw: calls.append(a) or {'status':'failed','errors':['parse']})
    matlab.static_check('bad',str(exe));matlab.static_check('bad',str(exe))
    assert len(calls)==2


def test_explicit_output_name_typo_cannot_pass_as_ready():
    from matlab_agent.validation import validate
    problem='Create augLucy using augmentedImageDatastore with size [227 227].'
    answer={'status':'ready','code':'auLucy = augmentedImageDatastore([227 227], imds);',
            'source_ids':[],'notes':[],'missing_context':[]}
    assert any('augLucy' in e for e in validate(answer,problem,[],'R2026a'))
    answer['code']='augLucy = augmentedImageDatastore([227 227], imds);'
    assert validate(answer,problem,[],'R2026a')==[]
