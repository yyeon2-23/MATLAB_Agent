"""Second frozen transfer set, written before the 2026-10-19 improvement round.

Independent of corpus.json: new names, sizes, values and partly new APIs.
The model sees only setup + problem; never assertions or reference code.
References exist only to self-check the grader. Do not tune on these results.

  --freeze                     write evaluation/holdout2_frozen.json (once)
  --selfcheck                  write reports/holdout2_reference.json (reference code as predictions)
  --label NAME                 generate predictions into reports/holdout2_NAME.json
Grade: evaluation/run_matlab.py --expression "grade_holdout(...)"
"""
import argparse
import hashlib
import json
import sys
import time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))

_IMG='for c=["Tom","Ace"];mkdir(fullfile(tempdir,"h2pets",c));for i=1:4;imwrite(uint8(40*i*ones(5,6)),fullfile(tempdir,"h2pets",c,c+i+".png"));end;end;'
_NET='toyNet=dlnetwork([imageInputLayer([8 8 1],Normalization="none",Name="in");convolution2dLayer(3,4,Name="c1");reluLayer(Name="r1");fullyConnectedLayer(3,Name="fc");softmaxLayer(Name="sm")]);'

CASES=[
('netinput',_NET,
 'Store the input size of the input layer of toyNet in toyInputSize.',
 'assert(isequal(toyInputSize,[8 8 1]));',
 'toyInputSize = toyNet.Layers(1).InputSize;'),
('readall',_IMG+'tomFolder=fullfile(tempdir,"h2pets","Tom");',
 'Create an image datastore tomDS for the images in the folder tomFolder and read all of its images into tomImages.',
 'assert(iscell(tomImages));assert(numel(tomImages)==4);assert(isa(tomDS,"matlab.io.datastore.ImageDatastore"));',
 'tomDS = imageDatastore(tomFolder);\ntomImages = readall(tomDS);'),
('noshuffle','',
 'Create sgdOpts using trainingOptions with the sgdm solver, momentum 0.85, at most 12 epochs, no shuffling of the data, and verbose output turned off.',
 'assert(isa(sgdOpts,"nnet.cnn.TrainingOptionsSGDM"));assert(sgdOpts.Momentum==0.85);assert(sgdOpts.MaxEpochs==12);assert(strcmp(sgdOpts.Shuffle,"never"));assert(~sgdOpts.Verbose);',
 'sgdOpts = trainingOptions("sgdm",Momentum=0.85,MaxEpochs=12,Shuffle="never",Verbose=false);'),
('catcount','grades=categorical(["7" "3" "7" "1" "7" "3"]);',
 'Count how many entries of grades belong to class 7. Store the scalar count in sevenCount.',
 'assert(isequal(sevenCount,3));',
 'sevenCount = nnz(grades == "7");'),
('predict',_NET+'batch=rand(8,8,1,5,"single"); kinds=["ant" "bee" "cow"];',
 'Compute the class scores of batch with toyNet using minibatchpredict into batchScores, then convert them to categorical labels batchLabels using the class names kinds.',
 'assert(isequal(size(batchScores),[5 3]));assert(iscategorical(batchLabels));assert(numel(batchLabels)==5);',
 'batchScores = minibatchpredict(toyNet,batch);\nbatchLabels = scores2label(batchScores,kinds);'),
('matload','sensorA=magic(4); rateA=250; matFile=fullfile(tempdir,"h2sensor.mat"); save(matFile,"sensorA","rateA"); clear sensorA rateA',
 'Load the MAT-file matFile, which stores sensorA (a matrix) and rateA (a scalar), so that both variables are available under their own names. Then compute the mean of the first column of sensorA into colMean.',
 'assert(isequal(colMean,8.5));assert(rateA==250);',
 'load(matFile)\ncolMean = mean(sensorA(:,1));'),
('annotate','pic=zeros(60,80,3,"uint8"); regions=[5 5 20 10;30 20 15 15]; names=categorical(["cat";"dog"]); conf=[0.91;0.64];',
 'Build one text annotation per detection in the form "name: score" from names and conf into tagText. Then draw the rectangles regions with those annotations on pic and store the result in taggedPic.',
 'assert(isstring(tagText));assert(numel(tagText)==2);assert(startsWith(tagText(1),"cat"));assert(isequal(size(taggedPic),[60 80 3]));assert(any(taggedPic(:)>0));',
 'tagText = string(names) + ": " + string(conf);\ntaggedPic = insertObjectAnnotation(pic,"rectangle",regions,tagText);'),
('augsize',_IMG+'petDS=imageDatastore(fullfile(tempdir,"h2pets"),IncludeSubfolders=true,LabelSource="foldernames");',
 'Create an augmented image datastore petAug that resizes the images of petDS to 32 by 40 pixels and converts grayscale images to RGB.',
 'assert(isequal(petAug.OutputSize,[32 40]));assert(strcmp(petAug.ColorPreprocessing,"gray2rgb"));',
 'petAug = augmentedImageDatastore([32 40],petDS,ColorPreprocessing="gray2rgb");'),
('seqlen','clips={rand(3,9);rand(3,4);rand(3,6)};',
 'Each element of clips is a channels-by-time matrix. Compute the number of time steps of every element as a numeric column vector clipLengths.',
 'assert(isequal(clipLengths,[9;4;6]));',
 'clipLengths = cellfun(@(x) size(x,2),clips);'),
('band','cube=uint8(reshape(mod(1:10*12*5*7,256),10,12,5,7));',
 'cube is a height-by-width-by-channel-by-observation array. Extract channel 2 of observation 6 into band2 and display it scaled to its data range.',
 'assert(isequal(band2,cube(:,:,2,6)));',
 'band2 = cube(:,:,2,6);\nimshow(band2,[])'),
('layername',_NET,
 'Store the name of the second layer of toyNet in secondName.',
 'assert(strcmp(string(secondName),"c1"));',
 'secondName = toyNet.Layers(2).Name;'),
('weights',_NET,
 'Extract the weights of the convolution layer named c1 in toyNet into convW.',
 'assert(isequal(size(convW),[3 3 1 4]));',
 'convW = toyNet.Layers(2).Weights;'),
('validopts','valX=rand(4,4,1,6); valY=categorical(["a";"b";"a";"b";"a";"b"]);',
 'Create adamOpts using trainingOptions with the adam solver. Use valX and valY as validation data evaluated every 10 iterations, stop training after the validation loss fails to improve 4 times, and return the network with the best validation loss.',
 'assert(isa(adamOpts,"nnet.cnn.TrainingOptionsADAM"));assert(adamOpts.ValidationFrequency==10);assert(adamOpts.ValidationPatience==4);assert(strcmp(adamOpts.OutputNetwork,"best-validation"));',
 'adamOpts = trainingOptions("adam",ValidationData={valX,valY},ValidationFrequency=10,ValidationPatience=4,OutputNetwork="best-validation");'),
('split',_IMG+'dataDS=imageDatastore(fullfile(tempdir,"h2pets"),IncludeSubfolders=true,LabelSource="foldernames");',
 'Randomly split dataDS so that 75% of the images of each label go to trainPart and the rest to testPart.',
 'assert(numel(trainPart.Files)==6);assert(numel(testPart.Files)==2);assert(isempty(intersect(trainPart.Files,testPart.Files)));',
 '[trainPart,testPart] = splitEachLabel(dataDS,0.75,"randomized");'),
('wideboxes','boxes=[1 1 12 5;3 3 8 8;7 2 15 4]; boxScores=[0.2;0.9;0.5];',
 'boxes holds [x y width height] rows. Keep only the rows whose width is at least 10, in keptBoxes, together with their matching boxScores in keptScores.',
 'assert(isequal(keptBoxes,boxes([1 3],:)));assert(isequal(keptScores,boxScores([1 3])));',
 'wide = boxes(:,3) >= 10;\nkeptBoxes = boxes(wide,:);\nkeptScores = boxScores(wide);'),
('classnames','codes=categorical(["b";"a";"c";"a"]);',
 'Get the list of distinct categories of codes as classList and the number of classes as classCount.',
 'assert(isequal(string(classList(:)),["a";"b";"c"]));assert(classCount==3);',
 'classList = categories(codes);\nclassCount = numel(classList);'),
]

def context(name,setup,problem):
    from matlab_agent.script_context import Script
    from matlab_agent.live_script import LiveContext,survey
    rows=[('heading','Workspace'),*[('code',l) for l in setup.splitlines()],('heading',name),('text',problem),('code','')]
    script=Script(ROOT/'evaluation'/f'novel2_{name}.m',rows);inventory=survey(script);block=inventory.blocks[-1]
    return LiveContext(script.path,script,(block.start,block.end),1.0,'',[],survey=inventory,target=block)

def main():
    p=argparse.ArgumentParser();p.add_argument('--freeze',action='store_true');p.add_argument('--selfcheck',action='store_true');p.add_argument('--label')
    args=p.parse_args();spec=ROOT/'evaluation/holdout2_frozen.json'
    if args.freeze:
        if spec.exists():raise SystemExit('holdout2 already frozen; refusing overwrite.')
        spec.write_text(json.dumps(CASES,indent=2),encoding='utf-8');print(hashlib.sha256(spec.read_bytes()).hexdigest());return
    cases=json.loads(spec.read_text(encoding='utf-8')) if spec.exists() else CASES
    if args.selfcheck:
        rows=[{'id':n,'status':'ready','code':ref.replace('\\n','\n'),'setup':s,'assertions':a} for n,s,_,a,ref in cases]
        (ROOT/'reports/holdout2_reference.json').write_text(json.dumps({'rows':rows},indent=2),encoding='utf-8');return
    from matlab_agent.agent import Agent,make_client
    from matlab_agent.config import load_config
    path=ROOT/'reports'/f'holdout2_{args.label}.json'
    if path.exists():raise SystemExit('Label already evaluated; keep the first result.')
    cfg=dict(load_config(),keep_alive=120);client=make_client(cfg);agent=Agent(cfg,client)  # production retrieval
    report={'spec_sha256':hashlib.sha256(spec.read_bytes()).hexdigest(),'tuning_allowed':False,'rows':[]}
    try:
        for name,setup,problem,assertions,_ in cases:
            start=time.monotonic()
            try:result=agent.solve(problem,script=context(name,setup,problem))
            except Exception as exc:result={'status':'error','code':'','validation':{'error_type':type(exc).__name__}}
            report['rows'].append({'id':name,'status':result['status'],'code':result.get('code',''),'setup':setup,'assertions':assertions,
                                   'validation':result.get('validation',{}),'seconds':time.monotonic()-start})
            path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8');print(name,result['status'],flush=True)
    finally:client.unload()

if __name__=='__main__':main()
