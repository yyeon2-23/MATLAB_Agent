"""Prospectively frozen transfer test written before the 2026-10-19 third cycle.

Written and reference-checked before any production change of that cycle and
before any model output on these tasks was generated. Never use outcomes to
tune production.
"""
import argparse, hashlib, json, sys, time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from holdout3 import context

CASES=[
('category_list','trainLabels=categorical(["cat";"dog";"cat";"bird";"dog"],["bird" "cat" "dog"]);',
 'Obtain the class names of trainLabels as a cell array of character vectors, one per category in category order, in classNames, and the number of classes in numClasses.',
 'assert(iscell(classNames)&&isequal(classNames(:),{\'bird\';\'cat\';\'dog\'}));assert(numClasses==3);',
 'classNames=categories(trainLabels);numClasses=numel(classNames);'),
('empty_category','y=categorical(["low";"high";"low"],["low" "mid" "high"]);',
 'List every category defined for y, including categories that have no observations, in labelSet (cell column). Count observations per category in counts, a column vector aligned with labelSet.',
 'assert(isequal(labelSet(:),{\'low\';\'mid\';\'high\'}));assert(isequal(counts(:),[2;0;1]));',
 'labelSet=categories(y);counts=countcats(y);'),
('decode_with_reference','yRef=categorical(["sun";"rain";"snow";"rain"]);scores=single([0.1 0.7 0.2;0.5 0.2 0.3;0.3 0.3 0.4;0.2 0.1 0.7]);',
 'Columns of scores follow the category order of yRef. Convert scores to categorical predictions predLabels with scores2label, using the class names of yRef.',
 'assert(iscategorical(predLabels));assert(isequal(string(predLabels(:)),["snow";"rain";"sun";"sun"]));',
 'predLabels=scores2label(scores,categories(yRef));'),
('plane_type','volume=reshape(single(1:4*5*6),4,5,6);',
 'Extract channel 5 of volume (height by width by channel) as the 2-D matrix plane, keeping its numeric class.',
 'assert(isa(plane,\'single\')&&isequal(plane,volume(:,:,5)));',
 'plane=volume(:,:,5);'),
('activation_gray','act=single(rand(6,7,10));',
 'Take channel 3 of act, rescale it to the range [0,1] with rescale, and convert the result to the uint8 grayscale image gray8 with im2uint8.',
 'assert(isa(gray8,\'uint8\')&&isequal(gray8,im2uint8(rescale(act(:,:,3)))));',
 'gray8=im2uint8(rescale(act(:,:,3)));'),
('stacked_frames','frames=uint8(randi(255,5,6,3,4));',
 'frames stores four RGB images along dimension 4. Return the third image as thirdImage, keeping its class, and the mean of all its pixel values as the double scalar brightness.',
 'assert(isa(thirdImage,\'uint8\')&&isequal(thirdImage,frames(:,:,:,3)));assert(isscalar(brightness)&&abs(brightness-mean(double(frames(:,:,:,3)),\'all\'))<1e-9);',
 'thirdImage=frames(:,:,:,3);brightness=mean(double(thirdImage),\'all\');'),
('per_channel_conv','img=rand(9,10,3);k=[1 0 -1;2 0 -2;1 0 -1];',
 'Convolve each color channel of img separately with the 2-D kernel k (true convolution, as conv2 performs) with same-size output. Store filtered with the same size as img.',
 'expected=zeros(size(img));for c=1:3,expected(:,:,c)=conv2(img(:,:,c),k,\'same\');end;assert(isequal(size(filtered),size(img)));assert(max(abs(filtered-expected),[],\'all\')<1e-12);',
 'filtered=convn(img,k,\'same\');'),
('gray_smooth','photo=uint8(randi(255,12,14,3));kernel=ones(3)/9;',
 'Convert photo to a grayscale image with double values in [0,1], then smooth it with conv2 using kernel, keeping the same size. Store smoothed.',
 'g=im2double(rgb2gray(photo));assert(isequal(size(smoothed),[12 14]));assert(max(abs(smoothed-conv2(g,kernel,\'same\')),[],\'all\')<0.01);',
 'smoothed=conv2(im2double(rgb2gray(photo)),kernel,\'same\');'),
('box_columns','gt=table(["img1.png";"img2.png"],{[1 1 5 5];[2 2 4 4;6 6 3 3]},{zeros(0,4);[3 3 2 2]},VariableNames=["imageFilename","heron","otter"]);',
 'gt holds image file names followed by one bounding-box column per class. Return classList, a cell array of the class names (every column except the file names), and totalBoxes, the total number of boxes over all classes and images.',
 'assert(isequal(classList(:),{\'heron\';\'otter\'}));assert(totalBoxes==4);',
 'classList=gt.Properties.VariableNames(2:end);totalBoxes=sum(cellfun(@(b)size(b,1),table2cell(gt(:,2:end))),\'all\');'),
('box_store','gt=table(["img1.png";"img2.png"],{[1 1 5 5];[2 2 4 4;6 6 3 3]},{zeros(0,4);[3 3 2 2]},VariableNames=["imageFilename","heron","otter"]);',
 'Create blds with boxLabelDatastore from the class box columns of gt (not the file names).',
 'assert(contains(class(blds),\'boxLabelDatastore\',\'IgnoreCase\',true));reset(blds);obs1=read(blds);obs2=read(blds);assert(isequal(obs1{1},[1 1 5 5]));assert(size(obs2{1},1)==3);assert(isequal(sort(string(obs2{2})),sort(["heron";"heron";"otter"])));',
 'blds=boxLabelDatastore(gt(:,2:end));'),
('categorical_annotation','img=zeros(40,60,3,\'uint8\');bboxes=[5 5 10 10;20 15 12 8];labels=categorical(["kite";"crow"]);',
 'Annotate img with the rectangles bboxes labelled by labels, using insertObjectAnnotation. Store the result in annotated.',
 'assert(isequal(annotated,insertObjectAnnotation(img,\'rectangle\',bboxes,cellstr(labels))));',
 'annotated=insertObjectAnnotation(img,\'rectangle\',bboxes,cellstr(labels));'),
('score_captions','img=zeros(30,50,3,\'uint8\');boxes=[2 2 10 8;20 5 12 10];names=categorical(["fox";"owl"]);conf=[0.912;0.4];',
 'Create the string column vector captions with entries like "fox: 0.91" (name, colon, space, score with two decimals), then draw them with boxes on img into shown.',
 'assert(isequal(captions,["fox: 0.91";"owl: 0.40"]));assert(isequal(shown,insertObjectAnnotation(img,\'rectangle\',boxes,captions)));',
 'captions=string(names)+": "+compose("%.2f",conf);shown=insertObjectAnnotation(img,\'rectangle\',boxes,captions);'),
('path_parts','p="C:\\old\\data\\cats\\img01.jpg";',
 'Split p at its last backslash into a 2-by-1 string column parts holding the folder and then the file name.',
 'assert(isequal(parts,["C:\\old\\data\\cats";"img01.jpg"]));',
 'idx=find(char(p)==\'\\\',1,\'last\');parts=[extractBefore(p,idx);extractAfter(p,idx)];'),
('rebase_files','files=["D:\\pc\\pets\\dog\\a1.jpg";"D:\\pc\\pets\\cat\\b2.jpg"];newRoot="petImages";',
 'Each file sits in a class folder. Build newFiles, a string column whose entries are newRoot, the class folder and the file name joined with fullfile.',
 'assert(isstring(newFiles)&&isequal(newFiles(:),[fullfile("petImages","dog","a1.jpg");fullfile("petImages","cat","b2.jpg")]));',
 'newFiles=strings(numel(files),1);for i=1:numel(files),[d,n,e]=fileparts(files(i));[~,cls]=fileparts(d);newFiles(i)=fullfile(newRoot,cls,n+e);end'),
('best_detection','bboxes=[1 1 4 4;10 10 8 6;3 4 2 2];scores=single([0.6;0.95;0.8]);labels=categorical(["ant";"bee";"ant"]);',
 'Keep only the single highest-scoring detection: bestBox (1-by-4), bestScore and bestLabel.',
 'assert(isequal(bestBox,[10 10 8 6]));assert(bestScore==single(0.95));assert(bestLabel=="bee");',
 '[bestScore,i]=max(scores);bestBox=bboxes(i,:);bestLabel=labels(i);'),
('head_resize','net=dlnetwork([featureInputLayer(5,Name="in");fullyConnectedLayer(10,Name="fc");softmaxLayer(Name="sm")]);yTrain=categorical(["a";"b";"c";"a"]);',
 'Replace layer fc of net with a new fully connected layer whose output size equals the number of classes in yTrain, keeping the name fc. Store the result in net.',
 'fc=net.Layers(strcmp({net.Layers.Name},\'fc\'));assert(fc.OutputSize==3);assert(isa(fc,\'nnet.cnn.layer.FullyConnectedLayer\'));',
 'net=replaceLayer(net,"fc",fullyConnectedLayer(numel(categories(yTrain)),Name="fc"));'),
('validation_options','XV=rand(4,4,1,6);YV=categorical([1;2;1;2;1;2]);',
 'Create options for sgdm with MaxEpochs 6, validation data XV and YV, ValidationFrequency 2, ValidationPatience 4, no training plots and Verbose false. Do not train.',
 'assert(options.MaxEpochs==6&&options.ValidationFrequency==2&&options.ValidationPatience==4);assert(strcmp(options.Plots,\'none\')&&~options.Verbose);assert(isequal(options.ValidationData,{XV,YV}));',
 'options=trainingOptions("sgdm",MaxEpochs=6,ValidationData={XV,YV},ValidationFrequency=2,ValidationPatience=4,Plots="none",Verbose=false);'),
('mixed_orientation','predicted=categorical(["x";"y";"y";"x"]);actual=categorical(["x" "y" "x" "x"]);',
 'Compute the scalar accuracy of predicted against actual, and the confusion count matrix cm using confusionmat with actual as the known labels.',
 'assert(isscalar(accuracy)&&abs(accuracy-0.75)<1e-12);assert(isequal(cm,[2 1;0 1]));',
 'accuracy=mean(predicted==actual(:));cm=confusionmat(actual(:),predicted);'),
('titled_plot','x=sin(2*pi*50*(0:999)/1000);fs=1000;',
 'Plot x against time in seconds and set the axes title to Tone (50 Hz). Keep the axes handle in ax.',
 'assert(isa(ax,\'matlab.graphics.axis.Axes\'));assert(strcmp(string(ax.Title.String),"Tone (50 Hz)"));l=findall(ax,\'Type\',\'line\');assert(~isempty(l)&&abs(max(l(1).XData)-0.999)<1e-9);',
 't=(0:numel(x)-1)/fs;plot(t,x);ax=gca;title(ax,\'Tone (50 Hz)\');'),
('stft_db','sig=randn(1,512);fs=8000;',
 'Compute the short-time Fourier transform of sig with stft at sample rate fs, a periodic 64-sample Hann window and 32 samples of overlap, returning complex S, frequencies F and times T. Then compute SdB=20*log10(abs(S)+eps).',
 '[S0,F0,T0]=stft(sig,fs,Window=hann(64,"periodic"),OverlapLength=32);assert(isequal(S,S0)&&isequal(F,F0)&&isequal(T,T0));assert(isequal(SdB,20*log10(abs(S0)+eps)));',
 '[S,F,T]=stft(sig,fs,Window=hann(64,"periodic"),OverlapLength=32);SdB=20*log10(abs(S)+eps);'),
('fixed_length','seqs={rand(1,30);rand(1,12);rand(1,25)};',
 'Each cell holds a 1-by-T signal. Truncate or zero-pad (at the end) every signal to exactly 20 samples and stack them as rows of the 3-by-20 matrix fixed.',
 'expected=zeros(3,20);for i=1:3,s=seqs{i}(1:min(end,20));expected(i,1:numel(s))=s;end;assert(isequal(fixed,expected));',
 'fixed=zeros(numel(seqs),20);for i=1:numel(seqs),s=seqs{i}(1:min(end,20));fixed(i,1:numel(s))=s;end'),
('label_filter','X=reshape(1:2*2*1*6,2,2,1,6);Y=categorical(["a";"b";"a";"c";"b";"a"]);',
 'Select the observations whose label is a, keeping the 4-D layout of X, into Xa with the matching labels Ya.',
 'assert(isequal(Xa,X(:,:,:,[1 3 6])));assert(isequal(Ya,Y([1 3 6])));',
 'idx=Y=="a";Xa=X(:,:,:,idx);Ya=Y(idx);'),
('rgb_channels_view','act=rand(8,8,5);',
 'Rescale the first three channels of act together (as one array) to [0,1], store them as rgbView and show them as one RGB image with imshow.',
 'assert(isequal(size(rgbView),[8 8 3]));assert(min(rgbView,[],\'all\')==0&&max(rgbView,[],\'all\')==1);assert(~isempty(findall(groot,\'Type\',\'image\')));',
 'rgbView=rescale(act(:,:,1:3));imshow(rgbView);'),
('filter_tiles','W=rand(3,3,2,6);',
 'W holds convolution weights as height by width by input channel by filter. For a montage, take input channel 1 of every filter as a 3-by-3-by-1-by-6 array tiles, rescaled to [0,1] over the whole array.',
 'assert(isequal(size(tiles),[3 3 1 6]));assert(max(abs(tiles-rescale(W(:,:,1,:))),[],\'all\')<1e-12);',
 'tiles=rescale(W(:,:,1,:));'),
]

SPEC=ROOT/'evaluation/holdout5_frozen.json'

def main():
    p=argparse.ArgumentParser();p.add_argument('--freeze',action='store_true');p.add_argument('--selfcheck',action='store_true');p.add_argument('--label');a=p.parse_args()
    if a.freeze:
        if SPEC.exists():raise SystemExit('Already frozen')
        SPEC.write_text(json.dumps(CASES,indent=2),encoding='utf-8');print(hashlib.sha256(SPEC.read_bytes()).hexdigest());return
    # Before freezing, selfcheck validates the draft references only; no model is called.
    cases=json.loads(SPEC.read_text(encoding='utf-8')) if SPEC.exists() else [list(c) for c in CASES]
    if a.selfcheck:
        rows=[dict(id=n,status='ready',code=ref,setup=s,assertions=checks) for n,s,_,checks,ref in cases]
        (ROOT/'reports/holdout5_reference.json').write_text(json.dumps({'rows':rows},indent=2),encoding='utf-8');return
    eligibility=json.loads((ROOT/'evaluation/holdout5_eligibility.json').read_text(encoding='utf-8'))
    assert eligibility['frozen_sha256']==hashlib.sha256(SPEC.read_bytes()).hexdigest()
    cases=[c for c in cases if c[0] in eligibility['eligible_ids']]
    from matlab_agent.agent import Agent,make_client
    from matlab_agent.config import load_config
    path=ROOT/'reports'/f'holdout5_{a.label}.json'
    if path.exists():raise SystemExit('Preserve first evaluation; label already exists')
    cfg=dict(load_config(),keep_alive=120);client=make_client(cfg);agent=Agent(cfg,client)
    report={'spec_sha256':hashlib.sha256(SPEC.read_bytes()).hexdigest(),'config':cfg,'tuning_allowed':False,'eligibility':eligibility,
            'module_sha256':{f.name:hashlib.sha256(f.read_bytes()).hexdigest() for f in (ROOT/'matlab_agent').glob('*.py')},'rows':[]}
    try:
        for name,setup,problem,checks,_ in cases:
            start=time.monotonic()
            try:r=agent.solve(problem,script=context(name,setup,problem))
            except Exception as ex:r={'status':'error','code':'','error_kind':type(ex).__name__}
            report['rows'].append(dict(id=name,status=r['status'],code=r.get('code',''),setup=setup,assertions=checks,seconds=time.monotonic()-start,validation=r.get('validation',{})))
            path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    finally:client.unload()
    print('Frozen evaluation complete; do not inspect scores before development is frozen.')

if __name__=='__main__':main()
