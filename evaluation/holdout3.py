"""Independent transfer set frozen before development; never tune on its scores."""
import argparse,hashlib,json,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))

CASES=[
('image_axes','tensor=reshape(single(1:9*13*6*17),9,13,6,17);',
 'Extract all channels of observation 14 from the height-width-channel-observation array tensor into frame. Extract its fifth channel into band.',
 'assert(isequal(frame,tensor(:,:,:,14)));assert(isequal(band,tensor(:,:,5,14)));',
 'frame=tensor(:,:,:,14);band=frame(:,:,5);'),
('variable_time','waves={rand(4,12);rand(4,5);rand(4,19);rand(4,8)};',
 'Each cell of waves contains channels by time. Return the time lengths as a numeric column vector durations.',
 'assert(isequal(durations,[12;5;19;8]));','durations=cellfun(@(q)size(q,2),waves);'),
('stable_pairs','events={ones(3,8);2*ones(3,2);3*ones(3,6)}; identities=categorical(["birch";"cedar";"maple"]);',
 'Sort events by decreasing time length (channels by time), applying exactly the same permutation to identities. Store reorderedEvents and reorderedIdentities.',
 'assert(isequal(reorderedEvents,events([1 3 2])));assert(isequal(reorderedIdentities,identities([1 3 2])));',
 '[~,ix]=sort(cellfun(@(q)size(q,2),events),"descend");reorderedEvents=events(ix);reorderedIdentities=identities(ix);'),
('box_rows','rectangles=[2 4 8 9;1 1 6 7;5 6 4 3]; certainty=[0.67;0.21;0.89]; kinds=categorical(["a";"b";"c"]);',
 'Filter detections to certainty strictly above 0.6, preserving all four box coordinates and correspondence. Return selectedRectangles, selectedCertainty and selectedKinds.',
 'assert(isequal(selectedRectangles,rectangles([1 3],:)));assert(isequal(selectedCertainty,certainty([1 3])));assert(isequal(selectedKinds,kinds([1 3])));',
 'ix=certainty>0.6;selectedRectangles=rectangles(ix,:);selectedCertainty=certainty(ix);selectedKinds=kinds(ix);'),
('filter_axis','coefficients=reshape(single(1:5*3*2*15),5,3,2,15);',
 'coefficients is convolution height by width by input channel by filter. Extract the entire twelfth filter, retaining both input channels, into selectedKernel.',
 'assert(isequal(selectedKernel,coefficients(:,:,:,12)));','selectedKernel=coefficients(:,:,:,12);'),
('resize_plane','response=rand(7,11,9); original=zeros(41,57,3);',
 'Resize channel 6 of response to the height and width of original. Store alignedResponse. Use image interpolation, preserving its data type.',
 'assert(isequal(alignedResponse,imresize(response(:,:,6),[41 57])));','alignedResponse=imresize(response(:,:,6),size(original,[1 2]));'),
('actual_name','classifier=dlnetwork([imageInputLayer([18 22 3],Name="pixels_in");convolution2dLayer(3,4,Name="feature_bank");globalAveragePooling2dLayer;fullyConnectedLayer(5);softmaxLayer]);',
 'Change only classifier\'s image input layer to accept 26 by 30 RGB images. Retain the existing input layer name and normalization. Return the updated classifier. Obtain the existing name from its layers.',
 'assert(isequal(classifier.Layers(1).InputSize,[26 30 3]));assert(strcmp(classifier.Layers(1).Name,"pixels_in"));assert(strcmp(classifier.Layers(1).Normalization,"zerocenter"));',
 'old=classifier.Layers(1);classifier=replaceLayer(classifier,old.Name,imageInputLayer([26 30 3],Name=old.Name,Normalization=old.Normalization));'),
('bounded_epochs','',
 'Create fitting using trainingOptions with adam, MaxEpochs 37, MiniBatchSize 23, and InitialLearnRate 0.0007. Display training progress including accuracy. Do not train.',
 'assert(fitting.MaxEpochs==37);assert(fitting.MiniBatchSize==23);assert(fitting.InitialLearnRate==0.0007);assert(strcmp(fitting.Plots,"training-progress"));assert(~isempty(fitting.Metrics));',
 'fitting=trainingOptions("adam",MaxEpochs=37,MiniBatchSize=23,InitialLearnRate=0.0007,Plots="training-progress",Metrics="accuracy");'),
('validation_pair','heldImages=rand(12,14,2,8); heldTags=categorical(mod((1:8)\',3));',
 'Create stopOptions with sgdm, using heldImages and heldTags as validation data, validation every 7 iterations and patience 6. Do not train.',
 'assert(isequal(stopOptions.ValidationData,{heldImages,heldTags}));assert(stopOptions.ValidationFrequency==7);assert(stopOptions.ValidationPatience==6);',
 'stopOptions=trainingOptions("sgdm",ValidationData={heldImages,heldTags},ValidationFrequency=7,ValidationPatience=6);'),
('label_alignment','guesses=categorical(["p" "q" "p" "r" "q"]); answers=categorical(["p";"q";"r";"r";"p"]);',
 'Calculate fractionCorrect as the fraction of guesses matching the corresponding answers, accounting for row versus column orientation.',
 'assert(isscalar(fractionCorrect)&&fractionCorrect==0.6);','fractionCorrect=mean(guesses(:)==answers(:));'),
('class_order','posteriors=[0.2 0.1 0.7;0.8 0.1 0.1]; vocabulary=["gamma" "beta" "alpha"];',
 'Return categorical decisions from posteriors with scores2label. Columns follow vocabulary exactly in that order. Return the winning scalar confidence for each row as confidences.',
 'assert(isequal(string(decisions(:)),["alpha";"gamma"]));assert(isequal(confidences,[0.7;0.8]));',
 'decisions=scores2label(posteriors,vocabulary);confidences=max(posteriors,[],2);'),
('table_boxes','animalBoxes=table({[1 2 3 4];[4 5 6 7]},VariableNames={"otter"});',
 'Create regionData using boxLabelDatastore from the annotation table animalBoxes. Keep the table type when passing annotations.',
 'assert(isa(regionData,"matlab.io.datastore.BoxLabelDatastore"));r=readall(regionData);assert(isequal(r{1,1},[1 2 3 4]));',
 'regionData=boxLabelDatastore(animalBoxes);'),
('cell_annotations','picture=zeros(32,45,3,"uint8"); locations=[2 2 10 8;20 10 12 7]; names=categorical(["ibis";"tern"]); values=[0.72;0.88];',
 'Build string annotationText by joining names, a colon and values. Annotate picture using rectangle locations into markedPicture and display it.',
 'assert(isstring(annotationText)&&numel(annotationText)==2);assert(isequal(markedPicture,insertObjectAnnotation(picture,"rectangle",locations,annotationText)));assert(~isempty(findall(groot,"Type","image")));',
 'annotationText=string(names)+": "+string(values);markedPicture=insertObjectAnnotation(picture,"rectangle",locations,annotationText);imshow(markedPicture);'),
('complex_magnitude','wave=sin(2*pi*(0:127)/13);',
 'Compute a complex Fourier transform into spectrum, then display its absolute magnitude with plot. Keep spectrum complex.',
 'assert(isequal(spectrum,fft(wave)));lines=findall(groot,"Type","line");assert(any(arrayfun(@(q)isequal(q.YData,abs(spectrum)),lines)));',
 'spectrum=fft(wave);plot(abs(spectrum));'),
('mat_struct','archiveRoot=tempname;mkdir(archiveRoot);samples=single([2 5 9]);save(fullfile(archiveRoot,"record.mat"),"samples");clear samples;',
 'Load record.mat from archiveRoot into a structure named packet. Keep the structure and also copy its samples field into extracted. Do not write or modify the MAT file.',
 'assert(isstruct(packet));assert(isequal(extracted,single([2 5 9])));',
 'packet=load(fullfile(archiveRoot,"record.mat"));extracted=packet.samples;'),
('named_struct','measurements=struct("speed",[3 8 4],"units","m/s");',
 'Return the speed field of measurements in speeds and its mean in averageSpeed. Keep measurements unchanged.',
 'assert(isequal(speeds,[3 8 4]));assert(averageSpeed==5);assert(isstruct(measurements));',
 'speeds=measurements.speed;averageSpeed=mean(speeds);'),
]

def context(name,setup,problem):
    from matlab_agent.script_context import Script
    from matlab_agent.live_script import LiveContext,survey
    rows=[('heading','Workspace'),*[('code',s) for s in setup.splitlines()],('heading',name),('text',problem),('code','')]
    script=Script(ROOT/'evaluation'/f'novel3_{name}.m',rows);inventory=survey(script);block=inventory.blocks[-1]
    return LiveContext(script.path,script,(block.start,block.end),1.0,'',[],survey=inventory,target=block)

def main():
    p=argparse.ArgumentParser();p.add_argument('--freeze',action='store_true');p.add_argument('--selfcheck',action='store_true');p.add_argument('--label');a=p.parse_args()
    spec=ROOT/'evaluation/holdout3_frozen.json'
    if a.freeze:
        if spec.exists():raise SystemExit('Already frozen')
        spec.write_text(json.dumps(CASES,indent=2),encoding='utf-8');print(hashlib.sha256(spec.read_bytes()).hexdigest());return
    cases=json.loads(spec.read_text(encoding='utf-8'))
    eligibility=json.loads((ROOT/'evaluation/holdout3_eligibility.json').read_text(encoding='utf-8'))
    assert eligibility['frozen_sha256']==hashlib.sha256(spec.read_bytes()).hexdigest()
    cases=[c for c in cases if c[0] in eligibility['eligible_ids']]
    if a.selfcheck:
        rows=[dict(id=n,status='ready',code=ref,setup=s,assertions=checks) for n,s,_,checks,ref in cases]
        (ROOT/'reports/holdout3_reference.json').write_text(json.dumps({'rows':rows},indent=2),encoding='utf-8');return
    from matlab_agent.agent import Agent,make_client
    from matlab_agent.config import load_config
    path=ROOT/'reports'/f'holdout3_{a.label}.json'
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
