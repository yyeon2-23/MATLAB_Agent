"""Prospectively frozen transfer test. Never use outcomes to tune production."""
import argparse, hashlib, json, sys, time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from holdout3 import context

CASES=[
('batch_channels','cube=reshape(single(1:6*8*5*9),6,8,5,9);',
 'Select observations 2, 5 and 8, keeping channels 1 and 4 of cube (height,width,channel,observation). Store subset without squeezing dimensions.',
 'assert(isequal(subset,cube(:,:,[1 4],[2 5 8])));',
 'subset=cube(:,:,[1 4],[2 5 8]);'),
('spatial_average','maps=reshape(single(1:3*7*4*6),3,7,4,6);',
 'Average maps over both spatial dimensions, independently for each channel and observation. Return descriptors as a 4 by 6 numeric matrix.',
 'assert(isequal(descriptors,reshape(mean(maps,[1 2]),4,6)));',
 'descriptors=reshape(mean(maps,[1 2]),4,6);'),
('sequence_subset','traces={ones(2,4);2*ones(2,9);3*ones(2,6);4*ones(2,2)};tags=categorical(["w";"x";"y";"z"]);',
 'traces cells are channels by time. Keep recordings with at least 5 time steps, retaining cells and their matching tags. Return keptTraces and keptTags.',
 'assert(isequal(keptTraces,traces([2 3])));assert(isequal(keptTags,tags([2 3])));',
 'mask=cellfun(@(x)size(x,2),traces)>=5;keptTraces=traces(mask);keptTags=tags(mask);'),
('paired_sort','clips={ones(2,11);2*ones(2,3);3*ones(2,7)};codes=[41;82;63];',
 'Sort clips in increasing time length (channels by time), applying the identical permutation to codes. Return sortedClips, sortedCodes and ascendingLengths.',
 'assert(isequal(sortedClips,clips([2 3 1])));assert(isequal(sortedCodes,[82;63;41]));assert(isequal(ascendingLengths,[3;7;11]));',
 '[ascendingLengths,order]=sort(cellfun(@(x)size(x,2),clips));sortedClips=clips(order);sortedCodes=codes(order);'),
('rectangles_and_labels','boxes=[1 2 3 4;5 6 7 8;9 10 11 12];scores=[0.4;0.9;0.7];labels=categorical(["elm";"oak";"elm"]);',
 'Keep only elm detections with confidence at least 0.6. Return elmBoxes (all four coordinates), elmScores and elmLabels in matching order.',
 'assert(isequal(elmBoxes,boxes(3,:)));assert(isequal(elmScores,0.7));assert(isequal(elmLabels,labels(3)));',
 'mask=labels=="elm" & scores>=0.6;elmBoxes=boxes(mask,:);elmScores=scores(mask);elmLabels=labels(mask);'),
('class_confidence','prob=[0.1 0.7 0.2;0.6 0.3 0.1;0.2 0.2 0.6];classes=["west" "east" "north"];',
 'Decode prob with scores2label using the supplied column order. Return predicted and each observation\'s maximum score in confidence (column vector).',
 'assert(isequal(string(predicted(:)),["east";"west";"north"]));assert(isequal(confidence,[0.7;0.6;0.6]));',
 'predicted=scores2label(prob,classes);confidence=max(prob,[],2);'),
('accuracy_subset','pred=categorical(["a" "b" "b" "c" "a" "b"]);truth=categorical(["a";"a";"b";"c";"b";"a"]);selected=[2 3 5];',
 'Compute scalar subsetAccuracy only for the selected observation indices. Account for row versus column vectors. Keep pred and truth unchanged.',
 'assert(isscalar(subsetAccuracy)&&abs(subsetAccuracy-1/3)<1e-12);assert(isrow(pred)&&iscolumn(truth));',
 'subsetAccuracy=mean(reshape(pred(selected),[],1)==truth(selected));'),
('named_input','network=dlnetwork([imageInputLayer([15 19 2],Name="sensor",Normalization="none");convolution2dLayer(3,4);globalAveragePooling2dLayer;fullyConnectedLayer(3);softmaxLayer]);',
 'Change network to accept 21 by 25 two-channel images. Preserve its input layer name and normalization. Obtain the existing input layer name from network, without guessing.',
 'assert(isequal(network.Layers(1).InputSize,[21 25 2]));assert(strcmp(network.Layers(1).Name,"sensor"));assert(strcmp(network.Layers(1).Normalization,"none"));',
 'old=network.Layers(1);network=replaceLayer(network,old.Name,imageInputLayer([21 25 2],Name=old.Name,Normalization=old.Normalization));'),
('kernel_energy','kernels=reshape(single(1:3*5*2*7),3,5,2,7);',
 'Convolution kernels are height by width by input-channel by output-filter. Extract the last output filter into lastKernel; return its sum of squared coefficients as scalar energy.',
 'assert(isequal(lastKernel,kernels(:,:,:,end)));assert(isequal(energy,sum(lastKernel.^2,"all")));',
 'lastKernel=kernels(:,:,:,end);energy=sum(lastKernel.^2,"all");'),
('validation_split','validationX=rand(8,9,3,11);validationY=categorical(mod((1:11)\',2));',
 'Create fitOpts for adam with validationX and validationY as validation data, ValidationFrequency 4, ValidationPatience 3, MiniBatchSize 5. Do not train.',
 'assert(isequal(fitOpts.ValidationData,{validationX,validationY}));assert(fitOpts.ValidationFrequency==4&&fitOpts.ValidationPatience==3&&fitOpts.MiniBatchSize==5);',
 'fitOpts=trainingOptions("adam",ValidationData={validationX,validationY},ValidationFrequency=4,ValidationPatience=3,MiniBatchSize=5);'),
('schedule_options','',
 'Create opts with sgdm, MaxEpochs 29, InitialLearnRate 0.004, piecewise learning rate schedule with a drop every 8 epochs by factor 0.2, and GradientThreshold 2. Do not train.',
 'assert(opts.MaxEpochs==29&&opts.InitialLearnRate==0.004);assert(strcmp(opts.LearnRateSchedule,"piecewise"));assert(opts.LearnRateDropPeriod==8&&opts.LearnRateDropFactor==0.2&&opts.GradientThreshold==2);',
 'opts=trainingOptions("sgdm",MaxEpochs=29,InitialLearnRate=0.004,LearnRateSchedule="piecewise",LearnRateDropPeriod=8,LearnRateDropFactor=0.2,GradientThreshold=2);'),
('stored_names','dataRoot=tempname;mkdir(dataRoot);measurements=[4 7 13];sampleRate=3200;save(fullfile(dataRoot,"soundArchive.mat"),"measurements","sampleRate");clear measurements sampleRate;',
 'soundArchive.mat stores measurements and sampleRate. Load it into struct bundle, then copy measurements to signal and sampleRate to rate. Keep bundle.',
 'assert(isstruct(bundle));assert(isequal(signal,[4 7 13]));assert(rate==3200);',
 'bundle=load(fullfile(dataRoot,"soundArchive.mat"));signal=bundle.measurements;rate=bundle.sampleRate;'),
('box_table','groundTruth=table({[2 3 4 5];zeros(0,4)},{zeros(0,4);[6 7 8 9]},VariableNames={"lynx","mole"});',
 'Create labelsDS with boxLabelDatastore from both annotation columns of groundTruth. Preserve the class names in the table.',
 'assert(isa(labelsDS,"matlab.io.datastore.BoxLabelDatastore"));reset(labelsDS);first=read(labelsDS);assert(isequal(first{1},[2 3 4 5]));assert(string(first{2})=="lynx");',
 'labelsDS=boxLabelDatastore(groundTruth);'),
('complex_power','samples=cos(2*pi*(0:63)/9);',
 'Store fft(samples) in transform, then compute its squared magnitude as powerValues and plot powerValues. Keep transform complex.',
 'assert(isequal(transform,fft(samples)));assert(isequal(powerValues,abs(transform).^2));lines=findall(groot,"Type","line");assert(any(arrayfun(@(x)isequal(x.YData,powerValues),lines)));',
 'transform=fft(samples);powerValues=abs(transform).^2;plot(powerValues);'),
('activation_map','responses=rand(5,9,6);photo=uint8(ones(27,43,3));',
 'Take the elementwise maximum over all channels of responses and resize that single map to photo\'s height and width. Store overlayMap. Use default imresize interpolation.',
 'assert(isequal(overlayMap,imresize(max(responses,[],3),[27 43])));',
 'overlayMap=imresize(max(responses,[],3),size(photo,[1 2]));'),
('annotate_strings','labels=categorical(["rabbit";"fox"]);scores=[0.25;0.75];',
 'Build a string column vector captions whose entries are the label, a space, then score formatted with exactly two decimal places.',
 'assert(isstring(captions)&&isequal(captions,["rabbit 0.25";"fox 0.75"]));',
 'captions=string(labels)+" "+compose("%.2f",scores);'),
('table_unpack','batches={uint8(ones(4,5,3)),[1 2 3 4],categorical("red");uint8(2*ones(4,5,3)),[2 3 4 5],categorical("blue")};',
 'batches is a cell array with image, boxes, labels in columns 1,2,3. Extract the second observation contents into image, positions and names, keeping their original types.',
 'assert(isequal(image,batches{2,1}));assert(isequal(positions,batches{2,2}));assert(isequal(names,batches{2,3}));',
 'image=batches{2,1};positions=batches{2,2};names=batches{2,3};'),
('resize_boxes','im=uint8(ones(20,40,3));rects=[4 2 8 6;10 5 4 2];targetSize=[30 60];',
 'Resize im to targetSize as resized. Scale all xywh rectangle coordinates by the corresponding width/height ratios into scaledRects. Preserve row correspondence.',
 'assert(isequal(resized,imresize(im,targetSize)));assert(isequal(scaledRects,rects*1.5));',
 'resized=imresize(im,targetSize);scale=targetSize./size(im,[1 2]);scaledRects=rects.*scale([2 1 2 1]);'),
('multilabel','probs=[0.2 0.8 0.6;0.7 0.1 0.5];threshold=0.6;',
 'This is multilabel, not mutually exclusive classification. Return logical chosen selecting every probability at least threshold, and numeric counts of chosen labels per observation (one row per observation).',
 'assert(islogical(chosen)&&isequal(chosen,[false true true;true false false]));assert(isequal(counts,[2;1]));',
 'chosen=probs>=threshold;counts=sum(chosen,2);'),
('sequence_reverse','recordings={reshape(1:12,3,4);reshape(1:21,3,7)};',
 'Each recording contains channels by time. Reverse time independently within every recording into reversed, keeping cell dimensions and channel order.',
 'assert(isequal(reversed,{recordings{1}(:,end:-1:1);recordings{2}(:,end:-1:1)}));',
 'reversed=cellfun(@(x)flip(x,2),recordings,UniformOutput=false);'),
]

def main():
    p=argparse.ArgumentParser();p.add_argument('--freeze',action='store_true');p.add_argument('--selfcheck',action='store_true');p.add_argument('--label');a=p.parse_args()
    spec=ROOT/'evaluation/holdout4_frozen.json'
    if a.freeze:
        if spec.exists():raise SystemExit('Already frozen')
        spec.write_text(json.dumps(CASES,indent=2),encoding='utf-8');print(hashlib.sha256(spec.read_bytes()).hexdigest());return
    cases=json.loads(spec.read_text(encoding='utf-8'))
    if a.selfcheck:
        rows=[dict(id=n,status='ready',code=ref,setup=s,assertions=checks) for n,s,_,checks,ref in cases]
        (ROOT/'reports/holdout4_reference.json').write_text(json.dumps({'rows':rows},indent=2),encoding='utf-8');return
    eligibility=json.loads((ROOT/'evaluation/holdout4_eligibility.json').read_text(encoding='utf-8'))
    assert eligibility['frozen_sha256']==hashlib.sha256(spec.read_bytes()).hexdigest()
    cases=[c for c in cases if c[0] in eligibility['eligible_ids']]
    from matlab_agent.agent import Agent,make_client
    from matlab_agent.config import load_config
    path=ROOT/'reports'/f'holdout4_{a.label}.json'
    if path.exists():raise SystemExit('Preserve first evaluation; label already exists')
    cfg=dict(load_config(),keep_alive=120);client=make_client(cfg);agent=Agent(cfg,client)
    report={'spec_sha256':hashlib.sha256(spec.read_bytes()).hexdigest(),'config':cfg,'tuning_allowed':False,'eligibility':eligibility,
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
