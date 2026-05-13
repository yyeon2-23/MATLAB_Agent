"""Reference-derived API checks: generic fixtures only (no corpus/holdout content)."""
import pytest
from matlab_agent import api_facts
from matlab_agent.validation import autofix

pytestmark=pytest.mark.skipif(not api_facts.DB.exists(),reason='installed reference database missing')


def errs(code,problem='',prior='',text=''):
    return api_facts.errors(code,problem,prior,text)


def test_unknown_function_and_variable():
    assert any('readpics' in e for e in errs('pics = readpics(ds);',prior='ds = imageDatastore("p");'))
    assert any('Variable vals' in e for e in errs('m = mean(vals);',prior='x = 1;'))
    assert errs('m = mean(x);',prior='x = rand(3);')==[]


def test_unknown_workspace_disables_undefined_name_check():
    assert errs('m = mean(q);',prior='load("w.mat")')==[]
    assert any('Variable r' in e for e in errs('m = mean(r);',prior='load("w.mat")',text='w.mat vars: q (double 3x3)'))

def test_filenames_do_not_declare_variables_but_stored_structs_do():
    assert errs('load("archive.mat");x=archive.series;',text='archive.mat contains series (double 3x3).')
    assert not errs('load("archive.mat");x=archive.series;',text='archive.mat contains archive (struct).')
    assert not errs('packet=load("archive.mat");x=packet.series;',text='archive.mat contains series (double 3x3).')


def test_options_and_values():
    assert any('Shuffle' in e for e in errs('o = trainingOptions("adam",Shuffle=true);'))
    assert any('Shuffle' in e for e in errs('o = trainingOptions("adam","Shuffle",false);'))
    assert any('MaxEpochs=value' in e for e in errs('o = trainingOptions("adam",MaxEpochs,4);'))
    assert any('no name-value' in e for e in errs('n = trainnet(X,Y,layers,"crossentropy",opts,Metrics="accuracy");',prior='X=1;Y=1;layers=1;opts=1;'))
    assert errs('o = trainingOptions("sgdm",MaxEpochs=4,Shuffle="never",Plots="training-progress");')==[]


def test_positional_literal_and_count():
    assert any('rectangle' in e for e in errs('a = insertObjectAnnotation(I,"box",b,t);',prior='I=1;b=1;t=1;'))
    assert any('positional' in e for e in errs('c = convolution2dLayer(5,"Name","c");'))
    assert errs('c = convolution2dLayer(5,8,Name="c");')==[]


def test_documented_members():
    prior='q = imagePretrainedNetwork("squeezenet");'
    assert any('no property' in e for e in errs('s = q.InputSize;',prior=prior))
    assert errs('s = q.Layers(1).InputSize;',prior=prior)==[]
    assert any('parentheses' in e for e in errs('w = q.Layers{2}.Weights;',prior=prior))
    assert any('categorical' in e for e in errs('n = sum(tags == 2);',text='tags (categorical 1x9)'))


def test_display_and_load():
    assert api_facts.display_errors('p = photo(:,:,1);','Extract the red channel and display the image.')
    assert not api_facts.display_errors('p = photo(:,:,1);\nimshow(p)','Extract the red channel and display the image.')
    assert not api_facts.display_errors('s = size(photo)','Display the image size.')
    assert not api_facts.display_errors('ds = imageDatastore("x");','Create a datastore. DO NOT use montage to view all images.')
    assert api_facts.load_errors('model = load("model.mat");\ny = detect(model,I);')
    assert not api_facts.load_errors('load("model.mat")\ny = detect(model,I);')
    assert not api_facts.load_errors('packet=load("data.mat");')
    assert not api_facts.load_errors('load("packet.mat");x=packet.value;')


def test_autofix_continuation_and_architecture_case():
    code,fixes=autofix("o = trainingOptions('sgdm',\n    'MaxEpochs', 3);\nn = imagePretrainedNetwork('SqueezeNet');")
    assert "'sgdm', ..." in code and "'squeezenet'" in code and len(fixes)==2
    code,_=autofix('load("box.mat");\nitems = box.items;\nn = numel(box.count);')
    assert code=='load("box.mat");\nitems = box.items;\nn = numel(box.count);'
    layers="layers = [\n  imageInputLayer([4 4 1])\n  reluLayer];"
    assert autofix(layers)==(layers,[])


def test_load_structure_tracking_stops_at_reassignment():
    assert not api_facts.load_errors('packet=load("model.mat");packet=packet.network;y=predict(packet,x);')
    assert not api_facts.load_errors('packet=load("matrix.txt","-ascii");y=predict(packet,x);')
    assert api_facts.load_errors('packet=load("model.mat");y=predict(packet,x);')
    assert api_facts.load_errors('y=predict(packet,x);',prior='packet=load("model.mat");')
    assert not api_facts.load_errors('y=predict(packet.network,x);',prior='packet=load("model.mat");')


def test_explicit_named_option_in_documented_syntax():
    facts=api_facts.function_facts('replaceLayer')
    assert facts['nv_syntax'] and 'ReconnectBy' in facts['options']
    assert not api_facts.call_errors('net=replaceLayer(net,"input",replacement,ReconnectBy="name");',{'net','replacement'})
    assert api_facts.call_errors('net=replaceLayer(net,"input",replacement,ReconnectBy="invented");',{'net','replacement'})
    assert api_facts.call_errors('net=replaceLayer(net,"input",replacement,"NumClasses",8);',{'net','replacement'})

def test_constructor_properties_are_not_automatically_options():
    assert api_facts.call_errors('boxes=boxLabelDatastore(tbl,"LabelData","animal");',{'tbl'})
    assert api_facts.call_errors('boxes=boxLabelDatastore(tbl,ReadSize=8);',{'tbl'})
    assert not api_facts.call_errors('boxes=boxLabelDatastore(tbl);',{'tbl'})
    assert not api_facts.call_errors('ds=imageDatastore("photos",ReadFcn=@imread);',set())
    assert api_facts.call_errors('n=dlnetwork(layers,InputNames="invented");',{'layers'})
    assert api_facts.min_positional(api_facts.function_facts('classificationLayer'),'classificationLayer')==0
    assert not api_facts.call_errors('p=globalAveragePooling2dLayer(Name="spatial_mean");',set())


def test_double_escaped_continuation_preserves_literals_and_comments():
    broken=r'o=trainingOptions("adam", ...\n MaxEpochs=9, ...\n MiniBatchSize=11);'
    fixed,notes=autofix(broken)
    assert fixed==broken.replace(r'\n','\n') and notes
    untouched='fprintf("...\\n");\n% example ...\\n text\nq=A\\n;'
    assert autofix(untouched)==(untouched,[])
    assert autofix("t='...\\n';")==("t='...\\n';",[])


def test_double_escaped_statement_boundaries_preserve_matlab_data():
    broken=r'total=0;\nfor k=1:numel(values)\n    total=total+values(k);\nend'
    fixed,notes=autofix(broken)
    assert fixed==broken.replace(r'\n','\n') and notes
    unchanged=[r'q=A\n;',r'q=A\nextVector;',r'fprintf("value=%g\n",x);',
               r"path='C:\new\notes';",r't="line\nname=value";',
               r"t='it''s literal\nend';",r'% comment\nexecute=false;',
               "q=A';\nfprintf('value=%g\\n',q);",r'q=A\n(2);']
    for code in unchanged:assert autofix(code)==(code,[])
    code=r"q=A';\nx=2;"
    assert autofix(code)[0]=="q=A';\nx=2;"
