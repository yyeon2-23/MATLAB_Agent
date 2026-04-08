import json,threading,time
from pathlib import Path
import pytest
from contextlib import nullcontext
from matlab_agent.config import load_config,ROOT
from matlab_agent.validation import validate,explicit_constraints
from matlab_agent.client import OllamaClient,LocalError
from matlab_agent.knowledge import Knowledge,release_key
from matlab_agent.agent import Agent
from matlab_agent.session import Session
from matlab_agent.ingest import ingest,sha256

@pytest.fixture(autouse=True)
def isolate_mock_inference_from_live_gpu(monkeypatch):
    # Fake 모델 단위 테스트가 실제 학습 프로세스의 GPU 잠금을 사용하지 않게 한다.
    monkeypatch.setattr('matlab_agent.resources.inference_slot',lambda **kw:nullcontext())

def answer(code='x=1;',status='ready',ids=None):return dict(status=status,code=code,missing_context=[],source_ids=ids or [],notes=[])
def cfg():return dict(load_config(),matlab_static_analysis=False,lora_repair_with_base=False,max_attempts=2)
class Fake:
    def __init__(self,responses):self.responses=iter(responses);self.calls=[];self.metrics={}
    def generate(self,messages,cancel=None):
        self.calls.append(messages);v=next(self.responses)
        if isinstance(v,Exception):raise v
        return v

@pytest.mark.parametrize('url',['https://127.0.0.1:1','http://example.com','http://localhost:1','http://192.168.0.1','http://127.0.0.1.evil.com','http://u:p@127.0.0.1','http://127.0.0.1/a','http://127.0.0.1/?x=1'])
def test_external_endpoints_rejected(url):
    with pytest.raises(ValueError):OllamaClient(dict(cfg(),base_url=url))
def test_cloud_rejected():
    with pytest.raises(ValueError):OllamaClient(dict(cfg(),model='qwen:cloud'))
def test_schema():assert validate({'code':'x=1;'},'',[],'R2026a')
def test_unknown_source():assert validate(answer(ids=['fake']),'',[],'R2026a')
def test_fences():assert validate(answer('```matlab\nx=1;\n```'),'',[],'R2026a')
def test_version_conflict():assert validate(answer("net=trainnet(a,b,c,d);"),'',[],'R2022a')
def test_api_missing():assert validate(answer('net=alexnet();'),'',[],'R2026a',{'alexnet':{'exists':False}})
def test_legacy_mix():assert validate(answer('a=dlnetwork(); b=trainNetwork(x,a,o);'),'',[],'R2026a')
def test_modern_classifier():assert validate(answer('a=classificationLayer(); b=trainnet(x,a,o);'),'',[],'R2026a')
def test_lucy_label():assert validate(answer("imds=imageDatastore('Lucy','LabelSource','Lucy');"),'',[],'R2026a')
def test_foldernames():assert not validate(answer("imds=imageDatastore('Lucy',LabelSource='foldernames');"),'',[],'R2026a')
def test_fixed_layers_unknown():assert validate(answer('layers(23)=fullyConnectedLayer(3);'),'net_1',[],'R2026a')
def test_fixed_alexnet_allowed():assert not validate(answer('layers(23)=fullyConnectedLayer(3);'),'alexnet',[],'R2026a')
def test_bad_augmentation_arguments():assert validate(answer("aug=augmentedImageDatastore(227,227,'ColorPreprocessing','gray2rgb');"),'',[],'R2026a')
def test_datastore_has_only_one_output():assert validate(answer("[imds,aug]=imageDatastore('images');"),'',[],'R2026a')
def test_empty_augmentation_input():assert validate(answer("aug=augmentedImageDatastore([227 227],[],y);"),'',[],'R2026a')
def test_valid_datastore_and_augmentation_separate_calls():assert not validate(answer("imds=imageDatastore('images'); aug=augmentedImageDatastore([227 227],imds);"),'',[],'R2026a')
def test_missing_network_context():
    f=Fake([]);assert Agent(cfg(),f).solve('Change final layer of net_1.')['status']=='needs_context';assert not f.calls
def test_learning_rate_override():assert validate(answer("opts=trainingOptions('sgdm',InitialLearnRate=0.005);"),'sgdm InitialLearnRate = 0.0001',[],'R2026a')
def test_options_pass():assert not validate(answer("opts=trainingOptions('sgdm',InitialLearnRate=1e-4,MaxEpochs=3);"),'sgdm InitialLearnRate = 0.0001 MaxEpochs = 3',[],'R2026a')
def test_provided_variable():assert validate(answer('n=5;'),'n=3;',[],'R2026a')
def test_forbidden_api():assert validate(answer('x=eval(a);'),'',[],'R2026a',constraints={'forbidden_functions':['eval']})
def test_needs_context_not_code():assert validate(answer('x=3;','needs_context'),'',[],'R2026a')
def test_explicit_korean():assert explicit_constraints('학습률 0.0001 에포크 3')['options']=={'InitialLearnRate':.0001,'MaxEpochs':3}
def test_one_regeneration():
    f=Fake([answer('```bad```'),answer('x=2;')]);r=Agent(cfg(),f).solve('Create x = 2.')
    assert r['status']=='ready' and len(f.calls)==2

def test_repair_separates_failed_answer_from_original_requirements():
    first=answer('options=trainingOptions("adam",MaxEpochs=999);')
    f=Fake([first,answer('options=trainingOptions("adam",MaxEpochs=7);')])
    result=Agent(cfg(),f).solve('Create options using trainingOptions with adam and MaxEpochs 7.')
    assert result['status']=='ready'
    messages=f.calls[-1]
    assert [m['role'] for m in messages]==['system','user','assistant','user']
    original=json.loads(messages[1]['content'])
    assert original['explicit_constraints']['options']['MaxEpochs']==7
    assert '999' not in original['problem']
    assert json.loads(messages[2]['content'])['code']==first['code']
    assert json.loads(messages[-1]['content'])['validation_errors']
def test_second_failure_held():
    f=Fake([answer('```bad```'),answer('```bad```')]);r=Agent(cfg(),f).solve('Create x = 2.')
    assert r['status']=='error' and not r['code'] and len(f.calls)==2
def test_bad_json_retry():
    f=Fake([LocalError('invalid_json','bad'),answer()]);assert Agent(cfg(),f).solve('x=1;')['status']=='ready'

@pytest.mark.parametrize('first',[answer('```bad```'),LocalError('invalid_json','bad')])
def test_lora_validation_failure_uses_base_once(monkeypatch,first):
    primary=Fake([first]);repair=Fake([answer('x=2;')]);stages=[]
    monkeypatch.setattr('matlab_agent.agent.OllamaClient',lambda cfg:repair)
    a=Agent(dict(cfg(),inference_backend='lora',lora_repair_with_base=True),primary)
    result=a.solve('Create x = 2.',progress=stages.append)
    assert result['status']=='ready' and result['base_repair_used']
    assert len(primary.calls)==len(repair.calls)==1
    assert [row['backend'] for row in result['validation']['attempts']]==['lora','ollama']
    assert 'GENERATING_BASE_REPAIR' in stages
    assert 'Create x = 2.' in repair.calls[0][1]['content']

def test_both_models_failing_still_stops_at_two_attempts(monkeypatch):
    primary=Fake([answer('```bad```')]);repair=Fake([answer('```bad```')])
    monkeypatch.setattr('matlab_agent.agent.OllamaClient',lambda cfg:repair)
    result=Agent(dict(cfg(),inference_backend='lora',lora_repair_with_base=True),primary).solve('x=1;')
    assert result['status']=='error' and not result['code'] and result['base_repair_used']
    assert len(primary.calls)==len(repair.calls)==1

def test_valid_lora_answer_does_not_load_base_model(monkeypatch):
    monkeypatch.setattr('matlab_agent.agent.OllamaClient',lambda cfg:pytest.fail('Unnecessary model load'))
    result=Agent(dict(cfg(),inference_backend='lora',lora_repair_with_base=True),Fake([answer()])).solve('x=1;')
    assert result['status']=='ready' and not result['base_repair_used']

def test_lora_runtime_error_does_not_start_another_model(monkeypatch):
    monkeypatch.setattr('matlab_agent.agent.OllamaClient',lambda cfg:pytest.fail('Unsafe resource retry'))
    with pytest.raises(LocalError) as error:
        Agent(dict(cfg(),inference_backend='lora',lora_repair_with_base=True),Fake([LocalError('oom','memory')])).solve('x=1;')
    assert error.value.kind=='oom'
def test_empty_selection_no_llm():
    f=Fake([]);assert Agent(cfg(),f).solve(' ')['status']=='needs_context';assert not f.calls
def test_huge_selection_not_truncated():
    f=Fake([]);assert Agent(cfg(),f).solve('a '*20000)['status']=='needs_context';assert not f.calls
def test_cancel_no_llm():
    f=Fake([]);e=threading.Event();e.set()
    with pytest.raises(LocalError,match='취소'):Agent(cfg(),f).solve('x=1;',e)
    assert not f.calls
def test_single_request():
    a=Agent(cfg(),Fake([]));a.lock.acquire()
    with pytest.raises(LocalError,match='처리'):a.solve('x=1;')
def test_repeated_hotkey():
    s=Session();assert s.begin()==1;assert s.begin() is None
def test_cancelled_late_response():
    s=Session();rid=s.begin();s.cancel();assert not s.complete(rid,answer(),0);assert not s.latest
def test_clipboard_changed_keep_latest():
    s=Session();rid=s.begin();s.clipboard_sequence=5;assert not s.complete(rid,answer(),6);assert s.latest=='x=1;'
def test_clipboard_unchanged():
    s=Session();rid=s.begin();s.clipboard_sequence=5;assert s.complete(rid,answer(),5)
def test_new_failed_request_cannot_offer_previous_answer():
    s=Session();rid=s.begin();s.complete(rid,answer('old=1;'),0)
    assert s.latest=='old=1;'
    rid=s.begin();assert not s.latest
    assert not s.complete(rid,answer('',status='error'),0)
    assert not s.latest

def test_cancel_during_resource_check_does_not_generate(monkeypatch):
    from contextlib import contextmanager
    cancel=threading.Event();f=Fake([]);stages=[]
    @contextmanager
    def slot(**kwargs):
        cancel.set();yield
    monkeypatch.setattr('matlab_agent.resources.inference_slot',slot)
    with pytest.raises(LocalError,match='취소'):
        Agent(cfg(),f).solve('x=1;',cancel,stages.append)
    assert 'CHECKING_RESOURCES' in stages and 'GENERATING' not in stages
    assert not f.calls
def test_source_hash_unchanged(tmp_path):
    p=tmp_path/'한글 공백.m';p.write_text('imds=imageDatastore("Lucy");',encoding='utf-8');before=sha256(p)
    idx=ingest([p],tmp_path/'out',[tmp_path]);assert before==sha256(p);assert idx['edges'][0]['review_status']=='pending';assert not idx['sources'][0]['training_allowed']
def test_ingest_restricts_paths(tmp_path):
    with pytest.raises(ValueError):ingest([ROOT/'week2_1TransferLearning1_template.m'],tmp_path,[tmp_path])
def test_ingest_blocks_evaluation_answers(tmp_path):
    with pytest.raises(ValueError):ingest([ROOT/'tests/검증 자료/options_problem_none.m'],tmp_path,[ROOT])
def tiny_index():
    return {'sources':[{'source_id':'a','retrieval_allowed':True,'split':'reference'}],
     'chunks':[{'source_id':'a','chunk_id':'a1','location':'1','text':'apple','workflow':'legacy'},
               {'source_id':'a','chunk_id':'a2','location':'2','text':'banana','workflow':'legacy'}], 'edges':[]}
def test_pending_graph_not_used():
    edge={'subject':'a1','object':'a2','predicate':'mentions','source_id':'a','review_status':'pending'}
    assert len(Knowledge(tiny_index(),[edge]).retrieve('apple',workflow='legacy'))==1
def test_approved_graph_used():
    edge={'subject':'a1','object':'a2','predicate':'mentions','source_id':'a','review_status':'approved'}
    assert len(Knowledge(tiny_index(),[edge]).retrieve('apple',workflow='legacy'))==2
def test_test_answers_excluded():
    idx=tiny_index();idx['sources'][0]['split']='test';assert not Knowledge(idx,[]).retrieve('apple')
def test_workflow_filter():assert not Knowledge(tiny_index(),[]).retrieve('apple',workflow='modern')
def test_budget_no_partial_chunk():assert not Knowledge(tiny_index(),[]).retrieve('apple',budget=2)
def test_release_filter():
    idx=tiny_index();idx['chunks'][0]['release']='R2026a';assert not Knowledge(idx,[]).retrieve('apple',release='R2025b')
def test_no_retrieval():assert not Knowledge(tiny_index(),[]).retrieve('apple',mode='none')
def test_release_order():assert release_key('R2026a')>release_key('2025b')
