function export_network_facts(outputPath)
% Read installed pretrained model structure only. No course files, labels,
% parameters from answers, inference, training, or weight export.
names={'alexnet','googlenet','squeezenet'};
support=fullfile(getenv('PROGRAMDATA'),'MATLAB','SupportPackages','R2026a','toolbox','nnet','supportpackages','alexnet');
if isfolder(support),addpath(support);end
result=struct('release',version('-release'),'source','Installed imagePretrainedNetwork models','models',struct);
for n=1:numel(names)
    net=imagePretrainedNetwork(names{n});layers=net.Layers;
    rows=struct('index',{},'name',{},'class',{},'weights_size',{},'input_size',{});
    for k=1:numel(layers)
        weights=[];input=[];
        if isprop(layers(k),'Weights'),weights=size(layers(k).Weights);end
        if isprop(layers(k),'InputSize'),input=layers(k).InputSize;end
        rows(end+1)=struct('index',k,'name',layers(k).Name,'class',class(layers(k)),'weights_size',weights,'input_size',input); %#ok<AGROW>
    end
    result.models.(names{n})=rows;
end
f=fopen(outputPath,'w','n','UTF-8');fprintf(f,'%s',jsonencode(result));fclose(f);
end
