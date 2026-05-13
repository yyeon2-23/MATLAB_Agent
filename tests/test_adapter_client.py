import json,subprocess
from types import SimpleNamespace
import pytest
from matlab_agent import adapter_client
from matlab_agent.client import LocalError

def client(tmp_path,monkeypatch):
    monkeypatch.setattr(adapter_client,'ROOT',tmp_path)
    for rel in ['training/.venv/Scripts/python.exe','.runtime/hf/Qwen3-4B-Instruct-2507/config.json','training/checkpoints/docs-smoke/adapter/adapter_model.safetensors']:
        p=tmp_path/rel;p.parent.mkdir(parents=True,exist_ok=True);p.touch()
    return adapter_client.AdapterClient({'num_predict':128,'timeout_seconds':30})

def fake_process(monkeypatch,result):
    seen={}
    class Proc:
        returncode=0
        def __init__(self,args,**kwargs):seen.update(args=args,**kwargs)
        def communicate(self,text,timeout):seen['request']=json.loads(text);return json.dumps(result),''
    monkeypatch.setattr(adapter_client.subprocess,'Popen',Proc)
    return seen

def test_adapter_uses_local_offline_child_and_json(tmp_path,monkeypatch):
    c=client(tmp_path,monkeypatch)
    a={'status':'ready','code':'x=2;','missing_context':[],'source_ids':[],'notes':[]}
    seen=fake_process(monkeypatch,{'text':json.dumps(a),'truncated':False,'peak_allocated':1})
    assert c.generate([{'role':'user','content':'x=2'}])==a
    assert seen['env']['HF_HUB_OFFLINE']=='1' and seen['env']['TRANSFORMERS_OFFLINE']=='1'
    assert seen['request']['messages'][0]['content']=='x=2'
    assert all('http' not in arg for arg in seen['args'])

def test_adapter_truncation_is_not_ready(tmp_path,monkeypatch):
    c=client(tmp_path,monkeypatch);fake_process(monkeypatch,{'text':'{}','truncated':True,'peak_allocated':1})
    with pytest.raises(LocalError) as error:c.generate([])
    assert error.value.kind=='truncated_output'

def test_missing_adapter_does_not_download(tmp_path,monkeypatch):
    monkeypatch.setattr(adapter_client,'ROOT',tmp_path)
    with pytest.raises(LocalError) as error:adapter_client.AdapterClient({'num_predict':128})
    assert error.value.kind=='adapter_missing'

def test_relative_model_paths_use_workspace_not_cwd(tmp_path,monkeypatch):
    c=client(tmp_path,monkeypatch)
    other=tmp_path/'elsewhere';other.mkdir();monkeypatch.chdir(other)
    c=adapter_client.AdapterClient({'num_predict':128,'hf_model_path':'.runtime/hf/Qwen3-4B-Instruct-2507','lora_adapter_path':'training/checkpoints/docs-smoke/adapter'})
    assert c.adapter==tmp_path/'training/checkpoints/docs-smoke/adapter'
