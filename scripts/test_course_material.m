function test_course_material(root,output)
% 사용자가 요청한 자료 검사. 생성 답안을 실행하지 않는 고정 테스트입니다.
r=struct; r.checked_at=char(datetime('now','TimeZone','Asia/Seoul'));
imds=imageDatastore(fullfile(root,'petImages'),'IncludeSubfolders',true,'LabelSource','foldernames');
r.image_count=numel(imds.Files);r.class_count=numel(categories(imds.Labels));
assert(r.image_count==1356); assert(r.class_count==14);
lucy=imageDatastore(fullfile(root,'petImages','Lucy'),'IncludeSubfolders',true,'LabelSource','foldernames');
assert(numel(lucy.Files)==32);assert(all(lucy.Labels=='Lucy'));r.lucy_count=numel(lucy.Files);
image=imread(fullfile(root,'harper.jpg'));resized=imresize(image,[227 227]);assert(isequal(size(resized),[227 227 3]));
r.harper_resize=size(resized);
opts=trainingOptions('sgdm','InitialLearnRate',0.0001,'MaxEpochs',3,'ExecutionEnvironment','cpu');
assert(opts.InitialLearnRate==0.0001);assert(opts.MaxEpochs==3);r.training_options='passed';
net=alexnet;assert(isa(net,'SeriesNetwork'));assert(numel(net.Layers)==25);
assert(isa(net.Layers(23),'nnet.cnn.layer.FullyConnectedLayer'));assert(net.Layers(23).OutputSize==1000);
r.alexnet_layers=numel(net.Layers);r.alexnet_available=true;
layers=net.Layers;layers(23)=fullyConnectedLayer(r.class_count);layers(end)=classificationLayer;
assert(layers(23).OutputSize==14);r.transfer_head='passed';
aug=augmentedImageDatastore([227 227],lucy,'ColorPreprocessing','gray2rgb');
batch=read(aug);assert(height(batch)>0);r.datastore_read='passed';
r.generated_code_executed=false;r.network_training_executed=false;r.status='passed';
fid=fopen(output,'w','n','UTF-8');c=onCleanup(@()fclose(fid));fprintf(fid,'%s',jsonencode(r,PrettyPrint=true));
end
