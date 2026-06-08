function verify_accuracy(corpusPath,outputPath)
% One predeclared run per exam: fixed seed/options, full training/test data.
% Test results are reported, never used to pick hyperparameters or a model.
set(groot,'defaultFigureVisible','off');bundle=jsondecode(fileread(corpusPath));
results=struct('family',{},'status',{},'accuracy',{},'required',{},'seconds',{},'message',{});
families={'mid_cnn','final_spectrogram','mid_transfer'};requirements=[0.85,0.95,NaN];
for k=1:numel(families)
    family=families{k};start=tic;
    try
        score=runFull(bundle.documents.(family).cases,fullfile(fileparts(corpusPath),'data',family));
        status='completed';message='Full dataset; fixed seed 42; one run; no test-set tuning.';
    catch err,score=NaN;status='failed';message=[err.identifier ': ' err.message];end
    results(end+1)=struct('family',family,'status',status,'accuracy',score,'required',requirements(k),'seconds',toc(start),'message',message); %#ok<AGROW>
    f=fopen(outputPath,'w','n','UTF-8');fprintf(f,'%s',jsonencode(results));fclose(f);
    fprintf('%s %.6f %s\n',family,score,status);
end
end

function score=runFull(cases,dataDir)
old=pwd;restore=onCleanup(@()cd(old));cd(dataDir);rng(42);
for k=1:numel(cases)
    code=cases(k).reference;
    code=regexprep(code,'(?<![A-Za-z0-9_])trainnet\s*\(','fullTrain(');
    code=regexprep(code,'(?<![A-Za-z0-9_])minibatchpredict\s*\(','fullPredict(');
    evalc(code);close all force;
end
score=accuracy;
end

function net=fullTrain(varargin)
options=varargin{end};options.Plots='none';options.Verbose=false;options.ExecutionEnvironment='gpu';
varargin{end}=options;net=trainnet(varargin{:});
end

function scores=fullPredict(net,X,varargin)
scores=minibatchpredict(net,X,varargin{:},ExecutionEnvironment='gpu');
end
