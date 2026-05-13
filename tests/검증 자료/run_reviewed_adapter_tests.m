cd('C:/Users/clara/Downloads/week2 (1)'); results=struct([]);
results(1).backend='ollama'; results(1).testcase='options_problem.txt';
try
opts = trainingOptions('sgdm', ...
    'InitialLearnRate', 0.0001, ...
    'MaxEpochs', 3, ...
    'ExecutionEnvironment', 'cpu');
assert(opts.InitialLearnRate==0.0001 && opts.MaxEpochs==3); assert(strcmp(opts.ExecutionEnvironment,'cpu'));
results(1).passed=true; results(1).error='';
catch e, results(1).passed=false; results(1).error=e.message; end
results(2).backend='ollama'; results(2).testcase='lucy_problem.txt';
try
imdsLucy = imageDatastore('petImages/Lucy', 'IncludeSubfolders', true, 'LabelSource', 'foldernames');
augLucy = augmentedImageDatastore([227 227], imdsLucy, 'ColorPreprocessing', 'gray2rgb');
assert(numel(imdsLucy.Files)==32); assert(all(imdsLucy.Labels=='Lucy')); assert(isequal(augLucy.OutputSize,[227 227])); t=read(augLucy); assert(height(t)>0);
results(2).passed=true; results(2).error='';
catch e, results(2).passed=false; results(2).error=e.message; end
results(3).backend='lora'; results(3).testcase='options_problem.txt';
try
opts = trainingOptions('sgdm','InitialLearnRate',0.0001,'MaxEpochs',3,'ExecutionEnvironment','cpu');
assert(opts.InitialLearnRate==0.0001 && opts.MaxEpochs==3); assert(strcmp(opts.ExecutionEnvironment,'cpu'));
results(3).passed=true; results(3).error='';
catch e, results(3).passed=false; results(3).error=e.message; end
results(4).backend='lora'; results(4).testcase='lucy_problem.txt';
try
[imdsLucy, augLucy] = imageDatastore('petImages/Lucy','IncludeSubfolders',true,'LabelSource','foldernames'),augLucy = augmentedImageDatastore([227 227],[],augLucy,'ColorPreprocessing','gray2rgb');
assert(numel(imdsLucy.Files)==32); assert(all(imdsLucy.Labels=='Lucy')); assert(isequal(augLucy.OutputSize,[227 227])); t=read(augLucy); assert(height(t)>0);
results(4).passed=true; results(4).error='';
catch e, results(4).passed=false; results(4).error=e.message; end
f=fopen('C:/Users/clara/Downloads/week2 (1)/reports/adapter_execution.json','w','n','UTF-8'); fprintf(f,'%s',jsonencode(results)); fclose(f);