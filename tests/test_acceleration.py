from pathlib import Path
import pytest
from matlab_agent import llama_server as L
from matlab_agent import matlab as M
from matlab_agent.config import load_config
from matlab_agent.errors import LocalError

def cfg(**kw):return dict(load_config(),**kw)

def test_server_is_offline_loopback_with_ngram():
    args=L.server_args(cfg(llama_spec_type='ngram-simple',keep_alive=60),11436)
    def opt(k):return args[args.index(k)+1]
    assert opt('--host')=='127.0.0.1' and '--offline' in args and '--no-webui' in args
    assert opt('--spec-type')=='ngram-simple' and opt('--sleep-idle-seconds')=='60'
    assert Path(opt('--model')).resolve().is_relative_to(L.BLOBS.resolve())

@pytest.mark.parametrize('spec',['draft-eagle3','draft-dflash','ngram-simple,draft-simple',''])
def test_spec_types_without_local_draft_model_rejected(spec):
    with pytest.raises(ValueError):L.spec_types(cfg(llama_spec_type=spec))

def test_model_outside_local_blobs_rejected(tmp_path):
    f=tmp_path/'x.gguf';f.write_bytes(b'0')
    with pytest.raises(LocalError):L.model_path(cfg(llama_model_path=str(f)))

def test_reserved_ollama_port_rejected():
    with pytest.raises(ValueError):L.LlamaServerClient(cfg(llama_port=11435))

def test_sleeping_server_not_counted_as_resident(monkeypatch):
    class P:pid=7
    monkeypatch.setattr(L,'owned_process',lambda port:P())
    monkeypatch.setattr(L,'read_state',lambda:{'pid':7,'vram_mib':2850,'last_used':0})
    assert L.LlamaServerClient(cfg(keep_alive=60)).resident_vram_mib()==0
    import time
    monkeypatch.setattr(L,'read_state',lambda:{'pid':7,'vram_mib':2850,'last_used':time.time()})
    assert L.LlamaServerClient(cfg(keep_alive=60)).resident_vram_mib()==2850

MLINT=M.mlint_path(load_config()['matlab_exe']) if Path(load_config()['matlab_exe']).is_file() else None

@pytest.mark.skipif(MLINT is None,reason='MATLAB mlint.exe 없음')
def test_mlint_fast_path_detects_syntax():
    bad=M._mlint_check('x = [1 2 3;\nif x\n disp(1)',MLINT)
    good=M._mlint_check('x = [1 2 3];\ny = x + 1;',MLINT)
    assert bad['status']=='failed' and bad['analyzer']=='mlint'
    assert good['status']=='passed'

@pytest.mark.skipif(MLINT is None,reason='MATLAB mlint.exe 없음')
def test_mlint_missing_paren_is_error():
    r=M._mlint_check('for i = 1:length(x\n disp(i)\nend',MLINT)
    assert r['status']=='failed' and any('EOLPAR' in e for e in r['errors'])

def test_hallucinated_layer_rejected():
    from matlab_agent.validation import validate,known_api_names
    if not known_api_names():pytest.skip('R2026a 도움말 DB 없음')
    a=lambda c:dict(status='ready',code=c,missing_context=[],source_ids=[],notes=[])
    assert validate(a('l=[sequenceInputLayer(1)\nbidirectionalLSTMLayer(100)\nsoftmaxLayer];'),'',[],'R2026a')
    assert not validate(a('l=[sequenceInputLayer(1)\nbilstmLayer(100,OutputMode="last")\nfullyConnectedLayer(3)\nsoftmaxLayer];'),'',[],'R2026a')

def test_syntax_ids():
    assert M.is_syntax({'id':'ENDCT2','message':''}) and M.is_syntax({'id':'SYNER','message':''})
    assert not M.is_syntax({'id':'NOPTS','message':'세미콜론'})
