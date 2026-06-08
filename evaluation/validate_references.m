function validate_references(corpusPath,outputPath)
set(groot,'defaultFigureVisible','off');
support=fullfile(getenv('PROGRAMDATA'),'MATLAB','SupportPackages','R2026a','toolbox','nnet','supportpackages','alexnet');
if isfolder(support),addpath(support);end
bundle=jsondecode(fileread(corpusPath));
families=fieldnames(bundle.documents);
root=fileparts(corpusPath);
results=struct('id',{},'status',{},'message',{},'seconds',{},'outputs',{});
for f=1:numel(families)
    family=families{f};
    rows=runFamily(bundle.documents.(family).cases,fullfile(root,'data',family));
    results=[results,rows]; %#ok<AGROW>
    writeJSON(outputPath,results);
    fprintf('REFERENCE %s: %d/%d passed\n',family,sum(strcmp({rows.status},'passed')),numel(rows));
end
end

function results=runFamily(cases,dataDir)
old=pwd;restore=onCleanup(@()cd(old));cd(dataDir);
rng(42);
results=struct('id',{},'status',{},'message',{},'seconds',{},'outputs',{});
for caseIndex=1:numel(cases)
    item=cases(caseIndex);tic;
    try
        if startsWith(strtrim(item.reference),'function ')
            status='provided_helper';message='';outputs=struct;
        elseif contains(item.reference,'analyzeNetwork(')
            status='gui_not_executed';message='Desktop visualization is not opened in batch validation.';outputs=struct;
        else
            code=regexprep(item.reference,'(?<![A-Za-z0-9_])trainnet\s*\(','smokeTrain(');
            code=regexprep(code,'(?<![A-Za-z0-9_])minibatchpredict\s*\(','smokePredict(');
            if contains(code,'smokePredict(')
                if exist('XTest','var')&&iscell(XTest),XTest=XTest(1:min(16,numel(XTest)));YTest=YTest(1:numel(XTest));end
                if exist('XTest','var')&&isnumeric(XTest),XTest=XTest(:,:,:,1:min(16,size(XTest,4)));YTest=YTest(1:size(XTest,4));end
                if exist('xTest','var')&&isnumeric(xTest),xTest=xTest(:,:,:,1:min(16,size(xTest,4)));yTest=yTest(1:size(xTest,4));end
                if exist('testDS','var'),testDS=subset(testDS,1:min(16,numel(testDS.Files)));end
                if exist('augTest','var'),augTest=subset(augTest,1:min(16,augTest.NumObservations));end
                if exist('testDS_aug','var'),testDS_aug=subset(testDS_aug,1:min(16,testDS_aug.NumObservations));end
            end
            evalc(code);
            outputs=struct;
            for outIndex=1:numel(item.outputs)
                variable=item.outputs{outIndex};
                if exist(variable,'var')
                    value=eval(variable);
                    summary=struct('class',class(value),'size',size(value));
                    if (isnumeric(value)||islogical(value))&&numel(value)<=16
                        summary.value=value;
                    end
                    outputs.(variable)=summary;
                end
            end
            status='passed';message='';
        end
    catch err
        status='failed';message=[err.identifier ': ' err.message];outputs=struct;
    end
    results(end+1)=struct('id',item.id,'status',status,'message',message,'seconds',toc,'outputs',outputs); %#ok<AGROW>
    fprintf('%s %s\n',item.id,status);
    close all force;
end
end

function net=smokeTrain(varargin)
% Exercise the real training API on a tiny local subset. This is explicitly
% a runtime smoke test, not a claim about full-data training accuracy.
options=varargin{end};options.MaxEpochs=1;options.MiniBatchSize=8;
options.Plots='none';options.Verbose=false;options.ExecutionEnvironment='cpu';
options.OutputNetwork='last-iteration';options.ValidationData=[];
X=varargin{1};
if isa(X,'augmentedImageDatastore')
    X=subset(X,1:min(16,X.NumObservations));
elseif isnumeric(X)
    count=min(16,size(X,4));X=X(:,:,:,1:count);
    varargin{2}=varargin{2}(1:count);
elseif iscell(X)
    count=min(16,numel(X));X=X(1:count);
    varargin{2}=varargin{2}(1:count);
end
varargin{1}=X;varargin{end}=options;
net=trainnet(varargin{:});
end

function scores=smokePredict(net,X,varargin)
scores=minibatchpredict(net,X,varargin{:},ExecutionEnvironment="cpu");
end

function data=scaleGT(data)
targetSize=[224 224];scale=targetSize./size(data{1},[1 2]);
data{1}=imresize(data{1},targetSize);data{2}=bboxresize(data{2},scale);
end

function writeJSON(path,value)
file=fopen(path,'w','n','UTF-8');finish=onCleanup(@()fclose(file));
fprintf(file,'%s',jsonencode(value));
end
