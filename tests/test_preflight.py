from matlab_agent.client import SCHEMA,response_schema,prepare_messages,public_answer

def test_preflight_is_private_and_does_not_mutate_shared_schema_or_messages():
    cfg={'preflight_plan':True}
    schema=response_schema(cfg)
    assert list(schema['properties'])[0]=='checks'
    assert 'checks' not in SCHEMA['properties']
    messages=[{'role':'system','content':'original'},{'role':'user','content':'task'}]
    prepared=prepare_messages(messages,cfg)
    assert messages[0]['content']=='original'
    assert prepared[1]==messages[1] and prepared[0]['content'].startswith('original')
    response={'checks':['input and output'], 'status':'ready','code':'x=1;','missing_context':[],'source_ids':[],'notes':[]}
    answer=public_answer(response,cfg)
    assert 'checks' not in answer and 'checks' in response
    assert set(answer)==set(SCHEMA['required'])

def test_preflight_disabled_preserves_legacy_contract():
    assert response_schema({}) is SCHEMA
    a={'code':'x=1;'}
    assert public_answer(a,{}) is a

def test_explicit_output_interface_checks_assignments_and_multioutput():
    from matlab_agent.validation import validate
    a=lambda code:dict(status='ready',code=code,missing_context=[],source_ids=[],notes=[])
    task='Compute outputs. Required outputs: best, certainty.'
    assert any('certainty' in e for e in validate(a('best=1;'),task,[],'R2026a'))
    assert any('certainty' in e for e in validate(a('best=1;'),task,[],'R2026a',constraints={'forbidden_functions':['classify']}))
    assert not validate(a('[best,certainty]=max([2 5]);'),task,[],'R2026a')
    assert not validate(a('load("given.mat");'),task,[],'R2026a')

def test_reasoning_budget_leaves_space_for_final_json():
    import pytest
    from matlab_agent.llama_server import server_args
    from matlab_agent.config import load_config
    cfg=dict(load_config(),reasoning_budget=1500,num_predict=2300)
    args=server_args(cfg,11436)
    assert args[args.index('--reasoning-format')+1]=='deepseek'
    assert args[args.index('--reasoning-budget')+1]=='1500'
    with pytest.raises(ValueError):server_args(dict(cfg,reasoning_budget=2300),11436)
