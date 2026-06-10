import json
from types import SimpleNamespace

import pytest

from matlab_agent import matlab_session as sessions
from matlab_agent.errors import LocalError
from matlab_agent.live_script import context_from_snapshot
from matlab_agent.script_context import ScriptMemory


class Future:
    def __init__(self, value): self.value=value
    def result(self, timeout): return self.value


class Api:
    def __init__(self, mapping): self.mapping=mapping; self.calls=[]
    def find_matlab(self): return tuple(self.mapping)
    def connect_matlab(self, name, **kwargs):
        assert name
        self.calls.append(name)
        return Future(SimpleNamespace(eval=lambda *a,**k:Future(self.mapping[name])))


def test_selects_only_foreground_process_even_with_other_running_sessions(tmp_path):
    api=Api({'MATLABAgent_111':111,'MATLABAgent_222':222})
    connection=sessions.connect([200,222],'unused',api,tmp_path)
    assert connection.pid==222 and api.calls==['MATLABAgent_222']


def test_missing_session_cannot_start_or_attach_another_matlab(tmp_path):
    api=Api({'MATLABAgent_111':111})
    with pytest.raises(LocalError) as error:sessions.connect([222],'unused',api,tmp_path)
    assert error.value.kind=='not_connected' and api.calls==[]


def test_reused_registration_name_cannot_authorize_another_workspace(tmp_path):
    (tmp_path/'222.json').write_text(json.dumps({'pid':222,'engine':'CustomSession'}))
    api=Api({'CustomSession':111})
    with pytest.raises(LocalError) as error:sessions.connect([222],'unused',api,tmp_path)
    assert error.value.kind=='wrong_session'


def test_switching_script_or_window_invalidates_workspace(tmp_path):
    first=tmp_path/'first.m';second=tmp_path/'second.m'
    info={'status':'ready','pid':222,'active_script':str(first)}
    assert sessions.validate_workspace(info,[222],first)==info
    with pytest.raises(LocalError):sessions.validate_workspace(info,[111],first)
    with pytest.raises(LocalError) as error:sessions.validate_workspace(info,[222],second)
    assert error.value.kind=='active_script_changed'


def context(path,pid,folder):
    return context_from_snapshot({'path':str(path),'target':2,
        'rows':[['heading','Task'],['text','Set x to 1.'],['code','']],
        'workspace':{'pid':pid,'current_folder':str(folder),'active_script':str(path),'variables':[]}})


def test_same_script_in_different_matlab_windows_never_reuses_answers(tmp_path):
    memory=ScriptMemory();first=context(tmp_path/'task.m',111,tmp_path)
    assert not memory.prepare_live(first)
    memory.remember(first,first.problem(),'x=1;')
    assert memory.entry(first.path)['answers']
    second=context(first.path,222,tmp_path)
    assert not memory.prepare_live(second)
    assert not memory.entry(first.path)['answers']


def test_current_folder_change_invalidates_previous_workspace_memory(tmp_path):
    memory=ScriptMemory();first=context(tmp_path/'task.m',111,tmp_path)
    memory.prepare_live(first);memory.remember(first,first.problem(),'x=1;')
    second=context(first.path,111,tmp_path/'data')
    assert not memory.prepare_live(second)
    assert not memory.entry(first.path)['answers']


def test_same_basename_in_new_directory_has_separate_workspace(tmp_path):
    memory=ScriptMemory();first=context(tmp_path/'one'/'task.m',111,tmp_path)
    memory.prepare_live(first);memory.remember(first,first.problem(),'x=1;')
    second=context(tmp_path/'two'/'task.m',111,tmp_path)
    assert not memory.prepare_live(second)
    assert not memory.entry(second.path)['answers']


def test_actual_workspace_is_transported_and_included_in_model_prompt(tmp_path):
    from dataclasses import asdict
    from matlab_agent.request_worker import read_context
    from matlab_agent.agent import Agent
    from matlab_agent.config import load_config
    from matlab_agent.knowledge import Knowledge
    ctx=context(tmp_path/'task.m',222,tmp_path/'actual_data_folder')
    ctx.workspace['variables']=[{'name':'net','class':'dlnetwork','size':[1,1]}]
    restored=read_context(json.loads(json.dumps(asdict(ctx),default=str)))
    assert restored.workspace==ctx.workspace
    store=SimpleNamespace(retrieve=lambda *a,**k:[])
    agent=Agent(load_config(),client=object(),knowledge=Knowledge({'sources':[],'chunks':[],'edges':[]},[],course=False,document_store=store))
    result=agent.build_messages(restored.problem(),script=restored)
    assert result[1]['current_workspace']['current_folder']==str(tmp_path/'actual_data_folder')
    assert result[1]['current_workspace']['variables'][0]['name']=='net'
