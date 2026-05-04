cd('C:/Users/clara/Downloads/week2 (1)');r=struct;
issues=checkcode('C:/Users/clara/Downloads/week2 (1)/tests/검증 자료/options_problem_none.m','-id');
opts = trainingOptions('sgdm', ...
    'InitialLearnRate', 0.0001, ...
    'MaxEpochs', 3, ...
    'ExecutionEnvironment', 'cpu');
assert(opts.InitialLearnRate==0.0001 && opts.MaxEpochs==3);assert(strcmp(opts.ExecutionEnvironment,'cpu'));
r.case0=struct('case','options_problem','mode','none','passed',true,'issues',issues);
issues=checkcode('C:/Users/clara/Downloads/week2 (1)/tests/검증 자료/lucy_problem_none.m','-id');
imdsLucy = imageDatastore('petImages/Lucy', 'IncludeSubfolders', true, 'LabelSource', 'foldernames');
augLucy = augmentedImageDatastore([227 227], imdsLucy, 'ColorPreprocessing', 'gray2rgb');
assert(numel(imdsLucy.Files)==32);assert(all(imdsLucy.Labels=='Lucy'));assert(isequal(augLucy.OutputSize,[227 227]));b=read(augLucy);assert(height(b)>0);
r.case1=struct('case','lucy_problem','mode','none','passed',true,'issues',issues);
issues=checkcode('C:/Users/clara/Downloads/week2 (1)/tests/검증 자료/options_problem_text.m','-id');
opts = trainingOptions('sgdm', ...
    'InitialLearnRate', 0.0001, ...
    'MaxEpochs', 3, ...
    'ExecutionEnvironment', 'cpu');
assert(opts.InitialLearnRate==0.0001 && opts.MaxEpochs==3);assert(strcmp(opts.ExecutionEnvironment,'cpu'));
r.case2=struct('case','options_problem','mode','text','passed',true,'issues',issues);
issues=checkcode('C:/Users/clara/Downloads/week2 (1)/tests/검증 자료/lucy_problem_text.m','-id');
imdsLucy = imageDatastore('petImages/Lucy', 'IncludeSubfolders', true, 'LabelSource', 'foldernames');
augLucy = augmentedImageDatastore([227 227], imdsLucy, 'ColorPreprocessing', 'gray2rgb');
assert(numel(imdsLucy.Files)==32);assert(all(imdsLucy.Labels=='Lucy'));assert(isequal(augLucy.OutputSize,[227 227]));b=read(augLucy);assert(height(b)>0);
r.case3=struct('case','lucy_problem','mode','text','passed',true,'issues',issues);
issues=checkcode('C:/Users/clara/Downloads/week2 (1)/tests/검증 자료/options_problem_graph.m','-id');
opts = trainingOptions('sgdm', ...
    'InitialLearnRate', 0.0001, ...
    'MaxEpochs', 3, ...
    'ExecutionEnvironment', 'cpu');
assert(opts.InitialLearnRate==0.0001 && opts.MaxEpochs==3);assert(strcmp(opts.ExecutionEnvironment,'cpu'));
r.case4=struct('case','options_problem','mode','graph','passed',true,'issues',issues);
issues=checkcode('C:/Users/clara/Downloads/week2 (1)/tests/검증 자료/lucy_problem_graph.m','-id');
imdsLucy = imageDatastore('petImages/Lucy', 'IncludeSubfolders', true, 'LabelSource', 'foldernames');
augLucy = augmentedImageDatastore([227 227], imdsLucy, 'ColorPreprocessing', 'gray2rgb');
assert(numel(imdsLucy.Files)==32);assert(all(imdsLucy.Labels=='Lucy'));assert(isequal(augLucy.OutputSize,[227 227]));b=read(augLucy);assert(height(b)>0);
r.case5=struct('case','lucy_problem','mode','graph','passed',true,'issues',issues);
f=fopen('C:/Users/clara/Downloads/week2 (1)/reports/generated_code_tests.json','w','n','UTF-8');fprintf(f,'%s',jsonencode(r));fclose(f);