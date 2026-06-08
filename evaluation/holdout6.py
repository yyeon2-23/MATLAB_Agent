"""Prospectively frozen transfer test written before the fourth cycle (2026-10-19).

Written and reference-checked before any production change of that cycle and
before any model output on these tasks was generated. Phrasing deliberately
varies (prose, questions, "Outputs:" lists). Never use outcomes to tune production.
"""
import argparse, hashlib, json, sys, time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from holdout3 import context

CASES=[
('class_tally','y=categorical(["b";"a";"c";"a";"b";"b"]);',
 'How many observations does each class of y have? Produce classNames (cell column of the category names) and classCounts aligned with it.',
 'assert(isequal(classNames(:),{\'a\';\'b\';\'c\'}));assert(isequal(classCounts(:),[2;3;1]));',
 'classNames=categories(y);classCounts=countcats(y);'),
('top_two','S=[0.1 0.5 0.4;0.7 0.2 0.1];names=["cat" "dog" "fox"];',
 'For each row of S, find the two most likely classes. Outputs: top2, a 2-by-2 string array of class names (best first), and top2Scores, the matching scores.',
 'assert(isequal(top2,["dog" "fox";"cat" "dog"]));assert(isequal(top2Scores,[0.5 0.4;0.7 0.2]));',
 '[v,i]=sort(S,2,"descend");top2=names(i(:,1:2));top2Scores=v(:,1:2);'),
('channel_center','X=single(rand(4,5,3,6));',
 'Subtract the per-channel mean, computed over height, width and all observations, from X. The result Xc keeps the size and class of X.',
 'assert(isa(Xc,\'single\')&&isequal(size(Xc),size(X)));assert(max(abs(Xc-(X-mean(X,[1 2 4]))),[],\'all\')<1e-6);',
 'Xc=X-mean(X,[1 2 4]);'),
('unit_range','I=uint8([0 128;255 64]);',
 'Convert I to single precision values in [0,1] as Is. Do not just cast: 255 must map to 1.',
 'assert(isa(Is,\'single\')&&isequal(Is,im2single(I)));',
 'Is=im2single(I);'),
('center_window','img=reshape(uint8(1:10*12*3),10,12,3);',
 'Extract the centered 4-by-6 window of img, with all color channels, as patch.',
 'assert(isequal(patch,img(4:7,4:9,:)));',
 'patch=img(4:7,4:9,:);'),
('confident_rows','T=table(["a.png";"b.png";"c.png"],[0.9;0.3;0.7],VariableNames=["file","score"]);',
 'Keep the rows of T whose score is at least 0.5 as the table goodRows, and list their file names as the string column goodFiles.',
 'assert(istable(goodRows)&&height(goodRows)==2);assert(isequal(goodFiles(:),["a.png";"c.png"]));',
 'goodRows=T(T.score>=0.5,:);goodFiles=goodRows.file;'),
('share_column','T=table([2;5;1],VariableNames="count");',
 'Add a column named share to T that holds each count divided by the total count.',
 'assert(any(strcmp(T.Properties.VariableNames,\'share\')));assert(max(abs(T.share-[2;5;1]/8))<1e-12);',
 'T.share=T.count/sum(T.count);'),
('struct_fields','s=struct("name",{"x","y","z"},"len",{3,8,5});',
 's is a 1-by-3 struct array. Collect its len fields into the numeric row vector lens, and give the name of the longest item as longestName.',
 'assert(isequal(lens,[3 8 5]));assert(string(longestName)=="y");',
 'lens=[s.len];[~,k]=max(lens);longestName=s(k).name;'),
('sequence_steps','C={rand(2,7);rand(2,3);rand(2,10)};',
 'C holds channels-by-time sequences. Make the numeric column vector T with every sequence\'s number of time steps, and return the longest sequence itself as longestSeq.',
 'assert(isequal(T(:),[7;3;10]));assert(isequal(longestSeq,C{3}));',
 'T=cellfun(@(c)size(c,2),C);[~,k]=max(T);longestSeq=C{k};'),
('one_hot','y=categorical(["r";"g";"r";"b"],["r" "g" "b"]);',
 'Encode y as a 4-by-3 one-hot matrix Y1 whose columns follow the category order of y.',
 'assert(isequal(double(Y1),[1 0 0;0 1 0;1 0 0;0 0 1]));',
 'Y1=onehotencode(y,2);'),
('recall_one','t=categorical(["a";"b";"a";"b";"a"]);p=categorical(["a";"a";"a";"b";"b"]);',
 'Using confusionmat with the true labels t and predictions p, return C, then compute recallA, the recall of class a.',
 'assert(isequal(C,[2 1;1 1]));assert(abs(recallA-2/3)<1e-12);',
 'C=confusionmat(t,p);recallA=C(1,1)/sum(C(1,:));'),
('layer_index','layers=[imageInputLayer([8 8 1],Name="in");convolution2dLayer(3,4,Name="c1");reluLayer(Name="r1");fullyConnectedLayer(2,Name="head");softmaxLayer(Name="prob")];',
 'Which position in layers holds the layer named head? Store it in headIdx without hard-coding the position, and its output size in headOut.',
 'assert(headIdx==4);assert(headOut==2);',
 'headIdx=find(strcmp({layers.Name},"head"));headOut=layers(headIdx).OutputSize;'),
('named_swap','net=dlnetwork([imageInputLayer([8 8 1],Name="in");convolution2dLayer(3,4,Name="c1");reluLayer(Name="r1");fullyConnectedLayer(2,Name="head");softmaxLayer(Name="prob")]);target="head";',
 'Replace the layer whose name is stored in target with a fully connected layer of 5 outputs that keeps the same name. Update net.',
 'L=net.Layers(strcmp({net.Layers.Name},\'head\'));assert(isa(L,\'nnet.cnn.layer.FullyConnectedLayer\')&&L.OutputSize==5);',
 'net=replaceLayer(net,target,fullyConnectedLayer(5,Name=target));'),
('freeze_layer','net=dlnetwork([imageInputLayer([8 8 1],Name="in");convolution2dLayer(3,4,Name="c1");reluLayer(Name="r1");fullyConnectedLayer(2,Name="head");softmaxLayer(Name="prob")]);',
 'Freeze layer c1 of net: set the learn rate factor of both its weights and its bias to zero.',
 'assert(getLearnRateFactor(net,"c1","Weights")==0&&getLearnRateFactor(net,"c1","Bias")==0);assert(getLearnRateFactor(net,"head","Weights")==1);',
 'net=setLearnRateFactor(net,"c1","Weights",0);net=setLearnRateFactor(net,"c1","Bias",0);'),
('adam_regularized','',
 'Create opts for adam with 12 epochs, mini-batch size 32, initial learn rate 3e-4, shuffling every epoch and L2 regularization 1e-4. Do not train.',
 'assert(opts.MaxEpochs==12&&opts.MiniBatchSize==32&&abs(opts.InitialLearnRate-3e-4)<1e-15);assert(strcmp(opts.Shuffle,"every-epoch")&&abs(opts.L2Regularization-1e-4)<1e-15);',
 'opts=trainingOptions("adam",MaxEpochs=12,MiniBatchSize=32,InitialLearnRate=3e-4,Shuffle="every-epoch",L2Regularization=1e-4);'),
('index_split','n=10;rng(0);',
 'Randomly permute 1..n with randperm, then use the first 70 percent of the permuted indices as trainIdx and the rest as testIdx.',
 'assert(numel(trainIdx)==7&&numel(testIdx)==3);assert(isequal(sort([trainIdx(:);testIdx(:)]),(1:10)\'));',
 'p=randperm(n);k=round(0.7*n);trainIdx=p(1:k);testIdx=p(k+1:end);'),
('mask_upsample','mask=logical([1 0;0 1]);',
 'Upsample the logical mask to 4-by-4 with nearest-neighbor interpolation so that it stays logical; store big.',
 'assert(islogical(big)&&isequal(big,imresize(mask,[4 4],"nearest")));',
 'big=imresize(mask,[4 4],"nearest");'),
('gray_batch','B=uint8(randi(255,6,7,3,4));',
 'Convert each RGB image in the 4-D batch B (height by width by 3 by N) to grayscale, producing G of size 6-by-7-by-1-by-4 with class uint8.',
 'expected=zeros(6,7,1,4,\'uint8\');for q=1:4,expected(:,:,1,q)=rgb2gray(B(:,:,:,q));end;assert(isa(G,\'uint8\')&&isequal(G,expected));',
 'G=zeros(6,7,1,4,\'uint8\');for k=1:4,G(:,:,1,k)=rgb2gray(B(:,:,:,k));end'),
('small_boxes','boxes=[1 1 10 10;5 5 2 3;0 0 4 8];labels=categorical(["owl";"bat";"owl"]);',
 'Remove the boxes ([x y w h]) whose area is below 20, keeping labels aligned. Outputs: keptBoxes, keptLabels.',
 'assert(isequal(keptBoxes,boxes([1 3],:)));assert(isequal(keptLabels,labels([1 3])));',
 'keep=boxes(:,3).*boxes(:,4)>=20;keptBoxes=boxes(keep,:);keptLabels=labels(keep);'),
('box_iou','a=[1 1 4 4];b=[3 3 4 4];',
 'Compute the intersection over union of boxes a and b ([x y w h]) as overlap, using bboxOverlapRatio.',
 'assert(isequal(overlap,bboxOverlapRatio(a,b)));',
 'overlap=bboxOverlapRatio(a,b);'),
('percent_title','acc=0.8734;',
 'Show acc as a bar chart and set the title to the text Accuracy: 87.3% (a percentage with one decimal), built from acc.',
 'ax=gca;assert(strcmp(string(ax.Title.String),"Accuracy: 87.3%"));assert(~isempty(findall(ax,\'Type\',\'bar\')));',
 'bar(acc);title(sprintf("Accuracy: %.1f%%",acc*100));'),
('spectrum_peak','fs=1000;t=(0:999)/fs;x=sin(2*pi*120*t);',
 'Compute the one-sided amplitude spectrum of x with fft and return the frequency in Hz of its largest peak as peakHz.',
 'assert(abs(peakHz-120)<1);',
 'X=abs(fft(x));n=numel(x);f=(0:n-1)*fs/n;[~,k]=max(X(1:n/2));peakHz=f(k);'),
('signal_frames','sig=(1:20)\';',
 'Split the column signal sig into non-overlapping frames of 5 samples, one frame per column, as the 5-by-4 matrix frames.',
 'assert(isequal(frames,reshape(sig,5,4)));',
 'frames=reshape(sig,5,[]);'),
('stored_names_list','root=tempname;mkdir(root);alpha=1;beta=[2 3];save(fullfile(root,"data.mat"),"alpha","beta");clear alpha beta;',
 'data.mat in the folder root stores several variables. Load it into the struct S and list the stored variable names as the cell column varNames.',
 'assert(isstruct(S));assert(isequal(sort(varNames(:)),{\'alpha\';\'beta\'}));',
 'S=load(fullfile(root,"data.mat"));varNames=fieldnames(S);'),
]

SPEC=ROOT/'evaluation/holdout6_frozen.json'

def main():
    p=argparse.ArgumentParser();p.add_argument('--freeze',action='store_true');p.add_argument('--selfcheck',action='store_true');p.add_argument('--label');a=p.parse_args()
    if a.freeze:
        if SPEC.exists():raise SystemExit('Already frozen')
        SPEC.write_text(json.dumps(CASES,indent=2),encoding='utf-8');print(hashlib.sha256(SPEC.read_bytes()).hexdigest());return
    # Before freezing, selfcheck validates the draft references only; no model is called.
    cases=json.loads(SPEC.read_text(encoding='utf-8')) if SPEC.exists() else [list(c) for c in CASES]
    if a.selfcheck:
        rows=[dict(id=n,status='ready',code=ref,setup=s,assertions=checks) for n,s,_,checks,ref in cases]
        (ROOT/'reports/holdout6_reference.json').write_text(json.dumps({'rows':rows},indent=2),encoding='utf-8');return
    eligibility=json.loads((ROOT/'evaluation/holdout6_eligibility.json').read_text(encoding='utf-8'))
    assert eligibility['frozen_sha256']==hashlib.sha256(SPEC.read_bytes()).hexdigest()
    cases=[c for c in cases if c[0] in eligibility['eligible_ids']]
    from matlab_agent.agent import Agent,make_client
    from matlab_agent.config import load_config
    path=ROOT/'reports'/f'holdout6_{a.label}.json'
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
