import json
import threading
from contextlib import nullcontext
from types import SimpleNamespace

import pytest

from matlab_agent import live_capture, tray
from matlab_agent.agent import Agent
from matlab_agent.config import load_config
from matlab_agent.errors import LocalError
from matlab_agent.knowledge import Knowledge
from matlab_agent.live_script import context_from_snapshot
from matlab_agent.script_context import ScriptMemory
from matlab_agent.session import Session


@pytest.fixture
def snapshot(tmp_path):
    return dict(path=str(tmp_path/'assignment.m'), target=6, rows=[
        ['heading','Image classification'],
        ['text','Classify 10 categories.'],
        ['heading','1. Load data'],
        ['code','load("data.mat")'],
        ['heading','2. Peek into the data'],
        ['text','View the 10000th image and display its label.'],
        ['code',''], ['code',''],
        ['text','What size is the training data?'],
        ['code',''],
        ['heading','3. Train'],
        ['text','Train for 10 epochs.'],
        ['code','% Set the batch size to 128'], ['code',''],
    ])


def test_whole_script_inventory_and_hover_blank_block(snapshot):
    ctx=context_from_snapshot(snapshot)
    assert len(ctx.survey.blocks)==4 and ctx.target.number==2
    assert ctx.span==(6,7)
    assert ctx.problem()=='2. Peek into the data\nView the 10000th image and display its label.'
    rendered=ctx.render()
    assert 'Classify 10 categories.' in rendered and 'Train for 10 epochs.' in rendered
    assert 'Set the batch size to 128' in rendered and 'load("data.mat")' in rendered
    assert ctx.target.code==''


def test_second_region_under_same_heading_is_distinct(snapshot):
    ctx=context_from_snapshot(dict(snapshot,target=9))
    assert ctx.target.number==3 and ctx.target.instructions=='What size is the training data?'
    assert '10000th' not in ctx.problem()


def test_prose_is_not_treated_as_code_region(snapshot):
    with pytest.raises(LocalError,match='코드 영역'):
        context_from_snapshot(dict(snapshot,target=5))


def test_parent_section_requirements_are_never_lost(snapshot):
    snapshot['rows'][10:10]=[['heading','General constraints'],['text','Every following answer must use seed 42.']]
    assert 'Every following answer must use seed 42.' in context_from_snapshot(snapshot).render()

def test_existing_local_helper_after_target_is_available_without_other_answers(snapshot):
    snapshot['rows'] += [['heading','Local helper'],['code','function y=flipSample(x)'],['code','y=flip(x,2);'],['code','end']]
    snapshot['rows'][13]=['code','FUTURE_REGION_CODE=999;']
    rendered=context_from_snapshot(snapshot).render()
    assert 'function y=flipSample(x)\ny=flip(x,2);\nend' in rendered
    assert 'FUTURE_REGION_CODE' not in rendered


def test_live_content_and_path_win_over_saved_settings(snapshot):
    from pathlib import Path
    Path(snapshot['path']).write_text('stale=1;',encoding='utf-8')
    ctx=context_from_snapshot(snapshot)
    assert 'stale' not in ctx.render() and 'load("data.mat")' in ctx.render()


def test_memory_reused_only_for_same_file_and_content(snapshot,tmp_path):
    memory=ScriptMemory();first=context_from_snapshot(snapshot)
    assert not memory.prepare_live(first)
    same=context_from_snapshot(dict(snapshot,target=9))
    assert memory.prepare_live(same) and same.survey is first.survey
    different=dict(snapshot,path=str(tmp_path/'other'/'assignment.m'))
    assert not memory.prepare_live(context_from_snapshot(different))
    changed=dict(snapshot,rows=[row[:] for row in snapshot['rows']])
    changed['rows'][5][1]='View image 12.'
    updated=context_from_snapshot(changed)
    assert not memory.prepare_live(updated)
    assert 'image 12' in updated.render() and '10000th' not in updated.render()


class Fake:
    metrics={}
    def __init__(self):self.calls=[]
    def generate(self,messages,cancel=None):
        self.calls.append(messages)
        return dict(status='ready',code='img = xTrain(:,:,:,10000);\nimshow(img)\nlabel = yTrain(10000)',missing_context=[],source_ids=[],notes=[])


def test_agent_receives_complete_inventory_but_targets_one_block(snapshot,monkeypatch):
    monkeypatch.setattr('matlab_agent.resources.inference_slot',lambda **kw:nullcontext())
    client=Fake();cfg=dict(load_config(),matlab_static_analysis=False)
    agent=Agent(cfg,client,Knowledge({'sources':[],'chunks':[],'edges':[]},[],course=False))
    ctx=context_from_snapshot(snapshot);states=[]
    result=agent.solve(ctx.problem(),script=ctx,progress=states.append)
    assert result['status']=='ready' and result['region']==2 and result['problem_count']==4
    assert not result['script_memory_reused'] and 'ANALYZING_SCRIPT' in states
    assert states.index('ANALYZING_SCRIPT') < states.index('GENERATING')
    payload=json.loads(client.calls[0][1]['content'])
    assert payload['task_mode']=='region'
    assert 'Train for 10 epochs.' in payload['script_context']
    assert 'Train for 10 epochs.' not in payload['problem']
    again=context_from_snapshot(snapshot)
    states.clear()
    result=agent.solve(again.problem(),script=again,progress=states.append)
    assert result['script_memory_reused'] and len(client.calls)==2
    assert 'ANALYZING_SCRIPT' not in states and 'READING_SCRIPT' in states
    snapshot['rows'][1][1]='Classify 12 categories.'
    edited=context_from_snapshot(snapshot);states.clear()
    result=agent.solve(edited.problem(),script=edited,progress=states.append)
    assert not result['script_memory_reused'] and 'ANALYZING_SCRIPT' not in states


def test_oversize_inventory_never_silently_dropped(snapshot):
    snapshot['rows'][11][1]='Required parameter 123. '*5000
    ctx=context_from_snapshot(snapshot)
    agent=Agent(load_config(),Fake(),Knowledge({'sources':[],'chunks':[],'edges':[]},[],course=False))
    assert agent.build_messages(ctx.problem(),script=ctx) is None


def test_pointer_trigger_never_sends_copy_or_uses_selection(monkeypatch,snapshot):
    results=[];requests=[]
    t=tray.Tray.__new__(tray.Tray);t.session=Session();t.config={'matlab_exe':'MATLAB.exe'}
    t.last_hotkey_at=None;t.error_code='';t.update=lambda:None
    t.capture=SimpleNamespace(start=lambda:pytest.fail('No Ctrl+C allowed'))
    t.bridge=SimpleNamespace(done=SimpleNamespace(emit=lambda rid,r:results.append(r)),state=SimpleNamespace(emit=lambda *a:None))
    def solve(snapshot,cancel,progress):
        script=context_from_snapshot(snapshot)
        requests.append((script.problem(),script));return {'status':'ready','code':'x=1;'}
    t.agent=SimpleNamespace(solve_snapshot=solve,memory=ScriptMemory())
    monkeypatch.setattr(tray,'pointer_request',lambda exe:dict(hwnd=1,x=800,y=400,sequence=51))
    monkeypatch.setattr(tray,'capture_live',lambda *a:snapshot)
    monkeypatch.setattr(tray,'prepare_gpu',lambda *a:None)
    monkeypatch.setattr(tray,'workspace_snapshot',lambda *a:dict(pid=111,current_folder='.',active_script=snapshot['path'],variables=[]))
    t.trigger();t.worker.join(timeout=3)
    assert results[0]['status']=='ready' and t.session.clipboard_sequence==51
    assert requests[0][1].target.number==2


def test_cancelled_capture_cannot_start_inference(monkeypatch,snapshot):
    results=[]
    t=tray.Tray.__new__(tray.Tray);t.session=Session();rid=t.session.begin()
    t.config={'matlab_exe':'MATLAB.exe'};t.update=lambda:None
    t.bridge=SimpleNamespace(done=SimpleNamespace(emit=lambda rid,r:results.append(r)))
    t.agent=SimpleNamespace(solve_snapshot=lambda *a,**k:pytest.fail('Cancelled capture started inference'))
    monkeypatch.setattr(tray,'pointer_request',lambda exe:dict(hwnd=1,x=1,y=1,sequence=7))
    def cancelled(req,exe,cancel):cancel.set();return snapshot
    monkeypatch.setattr(tray,'capture_live',cancelled)
    t.start_pointer(rid);t.worker.join(timeout=3)
    assert results[0]['error_kind']=='cancelled'


def test_clipboard_changed_during_hover_inference_is_preserved(monkeypatch):
    t=tray.Tray.__new__(tray.Tray);t.session=Session();rid=t.session.begin()
    t.session.clipboard_sequence=5;t.closing=False;t.error_code='';t.update=lambda:None
    t.capture=SimpleNamespace(snapshot=None);t.icon=SimpleNamespace(showMessage=lambda *a:None)
    monkeypatch.setattr(tray,'sequence',lambda:6)
    monkeypatch.setattr(tray,'write_text_if_unchanged',lambda *a:pytest.fail('New clipboard overwritten'))
    t.finished(rid,{'status':'ready','code':'x=1;','region':2,'problem_count':4})
    assert t.session.latest=='x=1;' and '새 클립보드' in t.message


def test_capture_cancellation_before_child_start(monkeypatch):
    event=threading.Event();event.set()
    monkeypatch.setattr(live_capture.subprocess,'Popen',lambda *a,**k:pytest.fail('Started cancelled child'))
    with pytest.raises(LocalError) as exc:live_capture.capture({},'MATLAB.exe',event)
    assert exc.value.kind=='cancelled'
