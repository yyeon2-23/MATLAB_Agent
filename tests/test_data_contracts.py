from matlab_agent.data_contracts import check,workspace,describe
from matlab_agent.validation import autofix

def test_numeric_braces_alias_and_reassignment():
    prior='picture=imread("photo.png");out=minibatchpredict(model,picture,Outputs="features");alias=out;'
    assert check('z=alias{1};',prior=prior)
    assert not check('z=alias(:,:,3);',prior=prior)
    assert not check('alias={1,2};z=alias{1};',prior=prior)
    assert not check('out=minibatchpredict(model,picture,UniformOutput=false);z=out{1};',prior=prior)

def test_known_vision_detector_only_and_full_box_columns():
    text='finder (fasterRCNNObjectDetector)'
    prior='[rectangles,certainty,tags]=detect(finder,picture);'
    bad='ix=certainty>.4;r=rectangles(ix);insertObjectAnnotation(picture,"rectangle",r,string(tags(ix)));'
    assert check(bad,prior=prior,text=text)
    assert not check(bad.replace('rectangles(ix)','rectangles(ix,:)'),prior=prior,text=text)
    # Do not assign vision detector semantics to an unknown/radar overload.
    assert not check(bad,prior=prior,text='')
    assert check(bad,prior=prior,text='model.mat contains fasterRCNNObjectDetector finder.')

def test_sequence_layout_requires_evidence_and_accepts_explicit_or_dynamic_formats():
    text='traces cell [9 1]; each recording is channels-by-time.'
    assert check('scores=minibatchpredict(model,traces);',text=text)
    assert not check('scores=minibatchpredict(model,traces,InputDataFormats="CTB");',text=text)
    assert not check('scores=minibatchpredict(model,traces,InputDataFormats=format);',text=text)
    assert not check('scores=minibatchpredict(model,traces);',text='traces cell [9 1]')
    assert not check('net=trainnet(traces,tags,layers,"crossentropy",opts);',prior='opts=helper();',text=text)
    assert check('net=trainnet(traces,tags,layers,"crossentropy",opts);',prior='opts=trainingOptions("adam");',text=text)
    assert not check('opts.InputDataFormats="CTB";net=trainnet(traces,tags,layers,"crossentropy",opts);',prior='opts=trainingOptions("adam");',text=text)

def test_complex_plotting_and_annotations():
    assert check('S=spectrogram(wave);imagesc(S);')
    assert not check('S=spectrogram(wave);imagesc(abs(S));')
    assert check('notes=cell(2,1);notes{1}=string(tags(1));insertObjectAnnotation(im,"rectangle",b,notes);')
    assert not check('notes=cellstr(tags);insertObjectAnnotation(im,"rectangle",b,notes);')

def test_validation_pair_and_accuracy_truth():
    assert check('o=trainingOptions("adam",ValidationData=[images,tags]);',text='images single [8 8 1 4]; tags categorical [4 1]')
    assert not check('o=trainingOptions("adam",ValidationData={images,tags});',text='images single [8 8 1 4]; tags categorical [4 1]')
    prior='predicted=scores2label(probabilities,classes);'
    assert check('acc=mean(predicted==scores2label(probabilities,classes));','Calculate accuracy',prior)
    assert not check('acc=mean(predicted(:)==truth(:));','Calculate accuracy',prior)

def test_preserve_valid_mat_struct_and_whitespace():
    original='load("state.mat");x=state.x;'
    assert autofix(original)==(original,[])
    assert workspace('a=zeros(4,7);b=a;')['b'].shape==(4,7)
    assert 'shape=[4, 7]' in ' '.join(describe('a=zeros(4,7);b=a;'))
    assert not check('y=custom(x);z=y.member;')


def test_resize_does_not_reject_unrelated_reshape():
    assert not check('plane=imresize(a(:,:,2),[20 30]);flat=reshape(plane,1,[]);','Resize the activation channel.')
    assert check('plane=reshape(a(:,:,2),[20 30]);','Resize the activation channel.')

def test_shared_array_declarations_and_existing_network_constructor():
    text='trainPixels single [7 9 2 20], heldPixels and otherPixels [7 9 2 6]; tags categorical.'
    assert workspace('',text)['heldPixels'].shape==(7,9,2,6)
    assert check('o=trainingOptions("adam",ValidationData=[heldPixels,tags]);',text=text)
    assert check('net=dlnetwork(net);',prior='net=imagePretrainedNetwork("resnet18");')
    assert not check('net=dlnetwork(layers);',prior='layers=[imageInputLayer([8 9 1]);reluLayer];')

def test_proven_array_bounds_respect_collapsed_dimensions_and_unknowns():
    text='pixels single [11 13 4 29]'
    assert check('sample=pixels(22,:,:,4);',text=text)
    assert not check('sample=pixels(:,:,:,22);',text=text)
    assert not check('sample=pixels(:,:,22);',text=text)  # trailing dimensions collapse
    assert not check('sample=unknown(999,:);')
    assert not check('pixels=zeros(2);pixels(4)=1;')  # legal assignment growth

def test_installed_layer_shapes_are_invalidated_on_mutation(monkeypatch):
    from matlab_agent import network_facts
    monkeypatch.setattr(network_facts,'catalogue',lambda:{'examplecnn':[
        dict(index=1,name='input',weights_size=[],input_size=[31,37,3],**{'class':'Input'}),
        dict(index=2,name='features',weights_size=[5,3,3,17],input_size=[],**{'class':'Convolution'})]})
    prior='net=imagePretrainedNetwork("examplecnn");layers=net.Layers;coeff=layers(2).Weights;'
    assert workspace(prior)['coeff'].shape==(5,3,3,17)
    assert check('f=coeff(:,:,9,:);',prior=prior)
    assert not check('f=coeff(:,:,:,9);',prior=prior)
    assert check('whos(coeff);',prior=prior)
    assert not check('whos("coeff");',prior=prior)
    changed='net=imagePretrainedNetwork("examplecnn");layers=net.Layers;layers(2)=customLayer;coeff=layers(2).Weights;'
    assert 'coeff' not in workspace(changed)
    assert 'coeff' not in workspace('net=imagePretrainedNetwork("examplecnn",NumClasses=8);coeff=net.Layers(2).Weights;')
    assert check('net=replaceLayer(net,"guessed",imageInputLayer([9 9 3]));',prior=prior)
    assert not check('net=replaceLayer(net,"input",imageInputLayer([9 9 3]));',prior=prior)
    assert check('net=replaceLayer(net,1,imageInputLayer([9 9 3]));',prior=prior)
    assert check('net=replaceLayer(net,"features",[4 8]);',prior=prior)
