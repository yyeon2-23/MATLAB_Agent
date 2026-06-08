import json
from pathlib import Path
import pytest
from matlab_agent.config import ROOT
from matlab_agent.coding_contracts import guidance,semantic_errors
from matlab_agent.validation import explicit_constraints
from matlab_agent.course import CourseKnowledge


def test_production_retrieval_cannot_return_submission_code():
    k=CourseKnowledge(allow_solutions=False)
    assert all(not t['code'] and not t['given_code'] and not t['defines'] for t in k.tasks)
    assert not k.chunks and not k.rules()
    for query in ('Train the network','Sort the sequence lengths','Threshold detection'):
        evidence,_=k.retrieve(query)
        assert all('Reference code (' not in e['text'] and 'Variables already created' not in e['text'] for e in evidence)


def test_guidance_has_no_assignment_specific_constants_or_names():
    for task in ('Resize a datastore','Detect objects above a threshold','Train a sequence classifier'):
        text='\n'.join(guidance(task))
        assert not any(name in text for name in ('Ginny','Lucy','10000','assignment','q3_data','0.85','110 110'))


@pytest.mark.parametrize('code,problem',[
    ('aug=augmentedImageDatastore([81 93 3],photos);','Resize images.'),
    ('aug=augmentedImageDatastore([81 93],photos,DataAugmentation="randomFlip");','Augment images.'),
    ('[net,classes]=imagePretrainedNetwork("resnet18",NumClasses=7);','Adapt a network.'),
    ('layer=bilstmLayer(72);','Output only the last time step.'),
    ('options=trainingOptions("adam",Plots="training-progress");','Display training progress with accuracy.'),
])
def test_general_api_errors_are_rejected_for_new_parameters(code,problem):
    assert semantic_errors(code,problem)


def test_valid_parameter_changes_are_preserved():
    assert not semantic_errors('net=imagePretrainedNetwork("resnet18",NumClasses=7);','Adapt a network.')
    assert not semantic_errors('layer=bilstmLayer(72,OutputMode="last");','Output only the last time step.')
    assert not semantic_errors('aug=augmentedImageDatastore([81 93],photos,ColorPreprocessing="gray2rgb");','Resize images.')


def test_multiple_optimizers_and_ranges_not_misread_as_one_fixed_option():
    c=explicit_constraints('Compare sgdm, adam and rmsprop; maximum epochs 5 to 100; learning rate 0.0001 and 0.001.')
    assert 'solver' not in c and not c['options']
    assert explicit_constraints('Change MaxEpochs to 15.\noptions=trainingOptions("sgdm",MaxEpochs=10);')['options']['MaxEpochs']==15


def test_all_originals_are_mapped_and_worksheets_exclude_answer_outputs():
    corpus=json.loads((ROOT/'evaluation/corpus.json').read_text(encoding='utf-8'))
    assert corpus['source_count']==27 and corpus['family_count']==12
    assert len({r['question'] for r in corpus['records']})==27
    for record in corpus['records']:
        path=ROOT.parent/'문제지'/record['question']
        text=path.read_text(encoding='utf-8')
        assert '% TODO ' in text and '%[appendix]' not in text and '%[output' not in text
        # The only executable code retained is explicitly instructor-provided.
        if record['family'] not in ('mid_transfer','final_detection'):
            assert all(not line.strip() or line.lstrip().startswith('%') for line in text.splitlines())


def test_benchmark_context_excludes_current_and_future_answers():
    from evaluation.benchmark import context
    case={'id':'week3:02','family':'week3','region':2,'problem':'Perform second task.','reference':'CURRENT_SECRET=2;'}
    earlier=dict(case,id='week3:01',region=1,reference='previousValue=1;')
    later=dict(case,id='week3:03',region=3,reference='FUTURE_SECRET=3;')
    rendered=context(case,{'cases':[earlier,case,later]}).render()
    assert 'previousValue=1;' in rendered
    assert 'CURRENT_SECRET' not in rendered and 'FUTURE_SECRET' not in rendered

def test_benchmark_supplies_only_explicitly_given_helpers():
    from evaluation.benchmark import context
    c=dict(id='week3:01',family='week3',region=1,problem='Transform samples.',reference='SECRET=1;',given=False)
    given=dict(c,id='week3:02',region=2,given=True,reference='function y=providedHelper(x)\ny=x*2;\nend')
    answer=dict(c,id='week3:03',region=3,reference='function y=answerHelper(x)\ny=SECRET;\nend')
    text=context(c,{'cases':[c,given,answer]}).render()
    assert 'providedHelper' in text and 'answerHelper' not in text and 'SECRET' not in text


def test_context_can_establish_network_architecture_without_changing_task_constraints():
    from matlab_agent.validation import validate
    answer={'status':'ready','code':'layers(23)=fullyConnectedLayer(8);','missing_context':[],'source_ids':[],'notes':[]}
    assert any('AlexNet' in e for e in validate(answer,'Modify the output layer.',[],'R2026a'))
    assert not validate(answer,'Modify the output layer.',[],'R2026a',context='net=imagePretrainedNetwork("alexnet");')


def test_frozen_holdout_not_imported_by_production():
    import hashlib
    spec=ROOT/'evaluation/holdout_frozen.json'
    assert hashlib.sha256(spec.read_bytes()).hexdigest()=='7dbda0196023715efa4e00b214e0e2b1e3e17823515845f47489ef85382efa28'
    for path in (ROOT/'matlab_agent').glob('*.py'):
        text=path.read_text(encoding='utf-8')
        assert 'evaluation.answer_key' not in text and 'evaluation.holdout' not in text


def test_continued_options_do_not_become_workspace_variables():
    from matlab_agent.course import assigned_names
    assert assigned_names('opts=trainingOptions("adam", ...\n    MaxEpochs=8, ...\n    MiniBatchSize=11);\nnet=trainnet(A,B,layers,"crossentropy",opts);')==['opts','net']


def test_array_training_and_score_outputs_have_unambiguous_contracts():
    assert semantic_errors('out=trainnet(pixels,targets,layers,opts);','Train the model.')
    assert not semantic_errors('out=trainnet(pixels,targets,layers,"crossentropy",opts);','Train the model.')
    assert semantic_errors('[classes,scores5]=minibatchpredict(net,images);','Classify images.')


def test_modern_training_retrieval_avoids_deprecated_homonyms():
    from matlab_agent.knowledge import Knowledge
    from matlab_agent.document_store import DocumentStore
    k=Knowledge(index={'sources':[],'chunks':[],'edges':[]},graph=[],course=False,
                document_store=DocumentStore(ROOT/'knowledge/r2026a/documentation.sqlite3'))
    evidence=k.retrieve('Train the network using stochastic gradient descent. Display training progress.','R2026a','modern',3600)
    assert any('/trainnet.html' in e['location'] for e in evidence)
    assert not any('/network.train.html' in e['location'] or '/tspartition.training.html' in e['location'] for e in evidence)


def test_execution_feedback_cannot_replace_original_constraints():
    from evaluation.benchmark import context
    from matlab_agent.agent import Agent
    from matlab_agent.config import load_config
    from matlab_agent.knowledge import Knowledge
    case={'id':'week3:01','family':'week3','region':1,'problem':'Set MaxEpochs to 7 and train the network.','reference':''}
    ctx=context(case,{'cases':[case]})
    ctx.repair_feedback={'diagnostic':'classificationLayer failed','previous_candidate':'opts=trainingOptions("adam",MaxEpochs=999);'}
    agent=Agent(load_config(),client=object(),knowledge=Knowledge(index={'sources':[],'chunks':[]},graph=[],course=False))
    _,payload,_,_=agent.build_messages(ctx.problem(),script=ctx)
    assert payload['explicit_constraints']['options']['MaxEpochs']==7
    assert 'classificationLayer' in payload['explicit_constraints']['forbidden_functions']
    assert payload['execution_feedback']['previous_candidate'].endswith('999);')


def test_sequence_guidance_uses_preceding_network_type():
    advice=' '.join(guidance('Train the network.','layers=[sequenceInputLayer(2);bilstmLayer(72)];'))
    assert 'CTB' in advice and 'OutputMode="last"' in advice

def test_output_interface_is_not_a_documentation_topic():
    from matlab_agent.coding_contracts import documentation_query
    q='Load a pretrained network.\nEvaluation interface (required output variable names): result.'
    query=documentation_query(q,'modern')
    assert 'interface' not in query and 'minibatchpredict' not in query
    assert 'imagePretrainedNetwork' in query
    assert not any('scores2label' in x for x in guidance(q))


def test_network_and_score_type_contracts():
    assert semantic_errors('n=imagePretrainedNetwork("AlexNet");','Load a network.')
    assert semantic_errors('n=imagePretrainedNetwork("alexnet"); c=categories(n);','Load a network.')
    assert semantic_errors('[scores7,classes]=minibatchpredict(model,samples);','Predict classes.')
    assert not semantic_errors('scores7=minibatchpredict(model,samples); classes=scores2label(scores7,names);','Predict classes.')


def test_installed_metadata_checks_options_without_task_constants():
    from matlab_agent.documented_contracts import errors
    assert errors('opts=trainingOptions("adam",Plots="progress");')
    assert errors('opts=trainingOptions("adam",OutputNetwork="best");')
    assert errors('opts=trainingOptions("adam",LearnRate=0.007);')
    assert errors('opts=trainingOptions("MaxEpochs",8);')
    assert errors('layer=convolution2dLayer(5,17,2);')
    assert errors('net=imagePretrainedNetwork("alexnet");','Load SqueezeNet.')
    assert not errors('opts=trainingOptions("rmsprop",MaxEpochs=23,InitialLearnRate=0.007,Plots="training-progress",Metrics="accuracy");')
    assert not errors('opts=trainingOptions(solver,Plots=displayMode,ValidationData=heldOut);')
    assert not errors('layer=convolution2dLayer(5,17,Padding="same");')


def test_all_references_obey_documented_literal_options():
    from matlab_agent.documented_contracts import errors
    corpus=json.loads((ROOT/'evaluation/corpus.json').read_text(encoding='utf-8'))
    assert not [(c['id'],errors(c['reference'])) for c in corpus['cases'] if errors(c['reference'])]


def test_production_retrieval_excludes_historical_question_constants_too():
    from matlab_agent.agent import Agent
    from matlab_agent.config import load_config
    agent=Agent(load_config(),client=object())
    assert agent.knowledge.course is None and not agent.knowledge.index['chunks']
    assert agent.knowledge.document_store is not None
