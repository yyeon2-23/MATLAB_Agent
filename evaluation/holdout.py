"""Frozen, independent parameter/name/shape transfer tests. No corpus imports.

The model sees problem+setup, never assertions. Run only after development.
Do not tune production code on these results; retain the original results.
"""
import argparse
import hashlib
import json
import sys
import time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from matlab_agent.agent import Agent,make_client
from matlab_agent.config import load_config
from matlab_agent.document_store import DocumentStore
from matlab_agent.knowledge import Knowledge
from matlab_agent.script_context import Script
from matlab_agent.live_script import LiveContext,survey

CASES=[
('slice','tiles=reshape(uint16(1:6*8*2*43),6,8,2,43); tags=categorical(mod(1:43,5));',
 'Extract observation 37 from the fourth dimension of tiles into selectedTile, and its categorical tag into selectedTag. Preserve both channels.',
 'assert(isequal(selectedTile,tiles(:,:,:,37)));assert(isequal(selectedTag,tags(37)));'),
('resize','photo=uint8(reshape(mod(1:61*79*3,256),61,79,3));',
 'Resize photo to height 81 and width 93 pixels. Store the image in resizedPhoto. Preserve its RGB channels.',
 'assert(isequal(resizedPhoto,imresize(photo,[81 93])));'),
('options','',
 'Create fitOptions using trainingOptions with rmsprop, MaxEpochs 7, InitialLearnRate 0.0006, MiniBatchSize 17, GradientThreshold 3, Shuffle every-epoch, and training-progress plots including accuracy. Do not train a model.',
 'assert(isa(fitOptions,"nnet.cnn.TrainingOptionsRMSProp"));assert(fitOptions.MaxEpochs==7);assert(fitOptions.InitialLearnRate==0.0006);assert(fitOptions.MiniBatchSize==17);assert(fitOptions.GradientThreshold==3);assert(strcmp(fitOptions.Shuffle,"every-epoch"));assert(strcmp(fitOptions.Plots,"training-progress"));assert(~isempty(fitOptions.Metrics));'),
('cnn','',
 'Create a column array featureLayers for trainnet with exactly six layers: image input [36 40 2], convolution with 16 filters of size 5-by-5, ReLU, 2-by-2 max pooling, fully connected for 9 classes, softmax. Do not train it.',
 'assert(isequal(size(featureLayers),[6 1]));assert(isequal(featureLayers(1).InputSize,[36 40 2]));assert(isequal(featureLayers(2).FilterSize,[5 5]));assert(featureLayers(2).NumFilters==16);assert(isequal(featureLayers(4).PoolSize,[2 2]));assert(featureLayers(5).OutputSize==9);assert(isa(featureLayers(6),"nnet.cnn.layer.SoftmaxLayer"));'),
('mask','rects=[1 2 3 4;9 8 7 6;4 3 2 1;6 5 4 3]; confidence=[0.95;0.12;0.74;0.73]; species=categorical(["fox";"owl";"cat";"dog"]);',
 'Keep only detections with confidence strictly greater than 0.73. Return matching keptRects, keptConfidence, and keptSpecies, keeping their row correspondence.',
 'assert(isequal(keptRects,rects([1 3],:)));assert(isequal(keptConfidence,confidence([1 3])));assert(isequal(keptSpecies,species([1 3])));'),
('sort','recordings={ones(2,7);2*ones(2,3);3*ones(2,11);4*ones(2,5)}; recordingLabels=categorical(["oak";"elm";"pine";"ash"]);',
 'Sort recordings by increasing time length (each is channels-by-time), applying the same permutation to recordingLabels. Return sortedRecordings, sortedLabels, and sortedLengths. Do not modify the originals.',
 'assert(isequal(sortedRecordings,recordings([2 4 1 3])));assert(isequal(sortedLabels,recordingLabels([2 4 1 3])));assert(isequal(sortedLengths(:),[3;5;7;11]));'),
('counts','animalTags=categorical(["cat" "dog" "cat" "owl" "cat" "dog"]);',
 'Count observations whose animalTags label equals cat. Store the scalar count in catCount.',
 'assert(isequal(catCount,3));'),
('accuracy','estimated=categorical(["red" "blue" "green" "red"]); observed=categorical(["red";"green";"green";"red"]);',
 'Calculate the fraction of corresponding predictions estimated that equal observed, despite their different vector orientations. Store the scalar fraction in matchRate.',
 'assert(isscalar(matchRate));assert(matchRate==0.75);'),
('bbox','rawPhoto=zeros(80,120,3,"uint8"); rawBoxes=[12 8 24 16;60 40 12 8];',
 'Resize rawPhoto from 80-by-120 to 100-by-90 into scaledPhoto. Resize the [x y width height] boxes rawBoxes consistently into scaledBoxes using bboxresize.',
 'assert(isequal(size(scaledPhoto),[100 90 3]));assert(isequal(scaledBoxes,bboxresize(rawBoxes,[1.25 0.75])));'),
('labels','probabilities=[0.1 0.8 0.1;0.7 0.2 0.1;0.2 0.1 0.7]; labelOrder=["zebra" "ant" "moose"];',
 'Convert the score matrix probabilities to categorical assignedLabels using scores2label. Its columns correspond to labelOrder in the given order. Do not sort the class names.',
 'assert(iscategorical(assignedLabels));assert(isequal(string(assignedLabels(:)),["ant";"zebra";"moose"]));'),
('filter','kernelWeights=reshape(single(1:3*3*3*14),3,3,3,14);',
 'Extract the complete three-channel convolution filter number 8 from kernelWeights into rgbKernel. Normalize it to [0,1] with mat2gray and store normalizedKernel. Do not take a single channel.',
 'assert(isequal(rgbKernel,kernelWeights(:,:,:,8)));assert(isequal(normalizedKernel,mat2gray(rgbKernel)));'),
('lstm','',
 'Create recurrentLayers for sequence classification: 2 input channels, bidirectional LSTM with 72 hidden units outputting the last time step only, fully connected to 4 classes, and softmax. Use modern trainnet-compatible layers.',
 'assert(recurrentLayers(1).InputSize==2);assert(recurrentLayers(2).NumHiddenUnits==72);assert(strcmp(recurrentLayers(2).OutputMode,"last"));assert(recurrentLayers(3).OutputSize==4);assert(numel(recurrentLayers)==4);'),
]

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--freeze',action='store_true');args=parser.parse_args()
    spec=ROOT/'evaluation/holdout_frozen.json'
    if args.freeze:
        if spec.exists():raise SystemExit('Holdout already frozen; refusing overwrite.')
        spec.write_text(json.dumps(CASES,indent=2),encoding='utf-8');print(hashlib.sha256(spec.read_bytes()).hexdigest());return
    cases=json.loads(spec.read_text(encoding='utf-8'))
    path=ROOT/'reports/holdout_final.json'
    if path.exists():raise SystemExit('Holdout already evaluated; keep the first result.')
    cfg=dict(load_config(),keep_alive=120)
    client=make_client(cfg);agent=Agent(cfg,client) # Actual production retrieval configuration.
    report={'spec_sha256':hashlib.sha256(spec.read_bytes()).hexdigest(),'tuning_allowed':False,'rows':[]}
    try:
        for name,setup,problem,assertions in cases:
            rows=[('heading','Workspace'),*[('code',l) for l in setup.splitlines()],('heading',name),('text',problem),('code','')]
            script=Script(ROOT/'evaluation'/f'novel_{name}.m',rows);inventory=survey(script);block=inventory.blocks[-1]
            ctx=LiveContext(script.path,script,(block.start,block.end),1.0,'',[],survey=inventory,target=block)
            start=time.monotonic()
            try:result=agent.solve(problem,script=ctx)
            except Exception as exc:result={'status':'error','code':'','validation':{'error_type':type(exc).__name__}}
            report['rows'].append({'id':name,'status':result['status'],'code':result.get('code',''),'setup':setup,'assertions':assertions,'validation':result.get('validation',{}),'seconds':time.monotonic()-start})
            path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
            print(name,result['status'],flush=True)
    finally:client.unload()

if __name__=='__main__':main()
