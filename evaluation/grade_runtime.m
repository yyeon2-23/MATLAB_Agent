function grade_runtime(corpusPath,predictionPath,outputPath)
% Independent execution against a correct preceding workspace. All training
% and prediction are bounded CPU smoke tests, not full accuracy measurements.
set(groot,'defaultFigureVisible','off');
support=fullfile(getenv('PROGRAMDATA'),'MATLAB','SupportPackages','R2026a','toolbox','nnet','supportpackages','alexnet');
if isfolder(support),addpath(support);end
benchBundle=jsondecode(fileread(corpusPath));benchDocument=jsondecode(fileread(predictionPath));
benchPred=predictionRows(benchDocument.rows);
benchReuse=verifiedReuse(benchDocument,predictionPath,outputPath);
benchResults=struct('id',{},'status',{},'message',{},'checks',{});
benchFamilies=fieldnames(benchBundle.documents);
for benchF=1:numel(benchFamilies)
    benchFamily=benchFamilies{benchF};
    benchRows=gradeFamily(benchBundle.documents.(benchFamily).cases,benchPred,fullfile(fileparts(corpusPath),'data',benchFamily),benchReuse);
    benchResults=[benchResults,benchRows]; %#ok<AGROW>
    benchFile=fopen(outputPath,'w','n','UTF-8');fprintf(benchFile,'%s',jsonencode(benchResults));fclose(benchFile);
    fprintf('GRADED %s %d/%d passed\n',benchFamily,sum(strcmp({benchRows.status},'passed')),numel(benchRows));
end
end

function cache=verifiedReuse(document,predictionPath,outputPath)
cache=containers.Map('KeyType','char','ValueType','any');
if ~isfield(document,'repair_from')||~isfield(document,'prior_runtime'),return;end
folder=fileparts(predictionPath);priorPath=fullfile(folder,document.repair_from);gradePath=fullfile(folder,document.prior_runtime);
[outFolder,outStem]=fileparts(outputPath);[gradeFolder,gradeStem]=fileparts(gradePath);
metaPath=fullfile(outFolder,[outStem '.meta.json']);priorMetaPath=fullfile(gradeFolder,[gradeStem '.meta.json']);
if ~all(cellfun(@isfile,{priorPath,gradePath,metaPath,priorMetaPath})),return;end
meta=jsondecode(fileread(metaPath));oldMeta=jsondecode(fileread(priorMetaPath));
if ~strcmp(meta.grader_sha256,oldMeta.grader_sha256)||~strcmp(meta.corpus_sha256,oldMeta.corpus_sha256),return;end
prior=jsondecode(fileread(priorPath));prior=predictionRows(prior.rows);grades=jsondecode(fileread(gradePath));
for k=1:numel(grades)
    if ~strcmp(grades(k).status,'passed'),continue;end
    hit=find(strcmp({prior.id},grades(k).id),1);
    if ~isempty(hit),cache(grades(k).id)=struct('code',prior(hit).code,'checks',grades(k).checks);end
end
end

function rows=predictionRows(raw)
% Optional diagnostics/reuse metadata differ across rows. jsondecode returns
% a cell array for such heterogeneous objects; normalize only scoring fields.
rows=struct('id',{},'status',{},'code',{});
for k=1:numel(raw)
    if iscell(raw),item=raw{k};else,item=raw(k);end
    rows(end+1)=struct('id',item.id,'status',item.status,'code',item.code); %#ok<AGROW>
end
end

function benchResults=gradeFamily(benchCases,benchPred,benchDataDir,benchReuse)
benchOld=pwd;benchRestore=onCleanup(@()cd(benchOld));cd(benchDataDir);rng(42);
benchResults=struct('id',{},'status',{},'message',{},'checks',{});
% Partial development runs need only the correct prefix up to the final
% requested region. Full-corpus evaluation keeps the identical execution.
benchLast=find(ismember({benchCases.id},{benchPred.id}),1,'last');
if isempty(benchLast),return;end
for benchIndex=1:benchLast
    benchCase=benchCases(benchIndex);benchBefore=struct;
    benchNames=who;
    for benchN=1:numel(benchNames)
        benchName=benchNames{benchN};
        if ~startsWith(benchName,'bench'),benchBefore.(benchName)=eval(benchName);end
    end
    benchRng=rng;
    if startsWith(strtrim(benchCase.reference),'function '),continue;end
    if contains(benchCase.reference,'analyzeNetwork(')
        benchHit=find(strcmp({benchPred.id},benchCase.id),1);
        benchOK=~isempty(benchHit)&&contains(benchPred(benchHit).code,'analyzeNetwork');
        benchResults(end+1)=struct('id',benchCase.id,'status','gui_static_only','message',sprintf('API present: %d; desktop GUI not exercised.',benchOK),'checks',benchOK); %#ok<AGROW>
        continue
    end
    try
        benchReference=prepareCode(benchCase.reference);
        % Limit test observations consistently for prediction/accuracy checks.
        if contains(benchReference,'smokePredict(')
            benchBefore=limitTests(benchBefore);
            benchNames=fieldnames(benchBefore);
            for benchN=1:numel(benchNames),benchName=benchNames{benchN};eval([benchName '=benchBefore.(benchName);']);end
        end
        evalc(benchReference);
        benchAfterRng=rng;
        benchExpected=struct;
        benchWanted=benchCase.outputs;
        % load() has no assignment expression, but its workspace is required.
        if ~isempty(regexp(benchCase.reference,'(?m)^\s*load\s*\(','once'))
            benchAfterNames=who;
            for benchN=1:numel(benchAfterNames)
                benchName=benchAfterNames{benchN};
                if ~startsWith(benchName,'bench')&&~isfield(benchBefore,benchName),benchWanted{end+1}=benchName;end %#ok<AGROW>
            end
        end
        for benchN=1:numel(benchWanted)
            benchName=benchWanted{benchN};
            if exist(benchName,'var'),benchExpected.(benchName)=eval(benchName);end
        end
        benchImageCount=numel(findall(groot,'Type','image'));
        benchCharts=chartValues();
        close all force;
    catch benchError
        benchResults(end+1)=struct('id',benchCase.id,'status','reference_error','message',benchError.message,'checks',0); %#ok<AGROW>
        continue
    end
    benchHit=find(strcmp({benchPred.id},benchCase.id),1);
    if isempty(benchHit)||benchCase.given,continue;end
    benchCandidate=benchPred(benchHit);
    if ~strcmp(benchCandidate.status,'ready')
        benchResults(end+1)=struct('id',benchCase.id,'status','not_ready','message',benchCandidate.status,'checks',0); %#ok<AGROW>
        continue
    end
    if isKey(benchReuse,benchCase.id)
        benchCached=benchReuse(benchCase.id);
        if strcmp(benchCached.code,benchCandidate.code)
            benchResults(end+1)=struct('id',benchCase.id,'status','passed','message','Reused an identical previously passing candidate under the same grader/corpus. Correct preceding workspace was re-executed.','checks',benchCached.checks); %#ok<AGROW>
            continue
        end
    end
    try
        rejectUnsafe(benchCandidate.code);
        rng(benchRng);
        [benchActual,benchActualImages,benchActualCharts]=candidateWorkspace(prepareCode(benchCandidate.code),benchBefore,fieldnames(benchExpected));
        benchFailures=compareOutputs(benchExpected,benchActual,benchCase.problem);
        benchFailures=[benchFailures,invariants(benchBefore,benchActual,benchCase.problem,benchCandidate.code)];
        benchVisual=~isempty(regexp(lower(benchCase.problem),'display|show|plot|view|montage|confusion|표시|출력|그려|보여','once'));
        if benchVisual&&~isequaln(benchCharts,benchActualCharts),benchFailures{end+1}='Requested chart data or chart type differs.';end
        if benchVisual&&benchImageCount>0&&benchActualImages==0,benchFailures{end+1}='Requested image/chart was not rendered.';end
        if isempty(benchFailures),benchStatus='passed';else,benchStatus='semantic_failure';end
        benchMessage=strjoin(benchFailures,' | ');benchChecks=numel(fieldnames(benchExpected))+double(benchImageCount>0);
    catch benchError
        benchStatus='runtime_error';benchMessage=errorDetail(benchError);benchChecks=0;
    end
    rng(benchAfterRng); % Candidate randomness must not alter later gold workspaces.
    close all force;
    benchResults(end+1)=struct('id',benchCase.id,'status',benchStatus,'message',benchMessage,'checks',benchChecks); %#ok<AGROW>
    fprintf('%s %s\n',benchCase.id,benchStatus);
end
end

function code=prepareCode(code)
code=regexprep(code,'(?<![A-Za-z0-9_.])([A-Za-z]\w*)\.detect\s*\(','smokeDetect($1,');
code=regexprep(code,'(?<![A-Za-z0-9_.])trainnet\s*\(','smokeTrain(');
code=regexprep(code,'(?<![A-Za-z0-9_.])minibatchpredict\s*\(','smokePredict(');
code=regexprep(code,'(?<![A-Za-z0-9_.])trainNetwork\s*\(','smokeLegacyTrain(');
code=regexprep(code,'(?<![A-Za-z0-9_.])detect\s*\(','smokeDetect(');
end

function text=errorDetail(err)
text=[err.identifier ': ' err.message];
for k=1:numel(err.cause),text=[text ' | Cause: ' errorDetail(err.cause{k})];end %#ok<AGROW>
end

function state=limitTests(state)
for pair={{'XTest','YTest'},{'xTest','yTest'}}
    names=pair{1};
    if ~isfield(state,names{1}),continue;end
    X=state.(names{1});
    if iscell(X),X=X(1:min(16,numel(X)));n=numel(X);
    elseif isnumeric(X),X=X(:,:,:,1:min(16,size(X,4)));n=size(X,4);
    else,continue;end
    state.(names{1})=X;
    Y=state.(names{2});state.(names{2})=Y(1:n);
end
for name={'testDS','augTest','testDS_aug'}
    n=name{1};if ~isfield(state,n),continue;end
    ds=state.(n);
    if isa(ds,'matlab.io.datastore.ImageDatastore'),count=numel(ds.Files);else,count=ds.NumObservations;end
    state.(n)=subset(ds,1:min(16,count));
end
end

function [benchOut,benchImages,benchCharts]=candidateWorkspace(benchCode,benchState,benchWanted)
benchNames=fieldnames(benchState);
for benchK=1:numel(benchNames),benchName=benchNames{benchK};eval([benchName '=benchState.(benchName);']);end
evalc(benchCode);benchOut=struct;
for benchK=1:numel(benchWanted)
    benchName=benchWanted{benchK};
    if exist(benchName,'var'),benchOut.(benchName)=eval(benchName);end
end
benchImages=numel(findall(groot,'Type','image'));
benchCharts=chartValues();
end

function charts=chartValues()
charts={};objects=findall(groot);
for k=1:numel(objects)
    obj=objects(k);
    if isa(obj,'matlab.graphics.chart.primitive.Bar'),charts{end+1}=struct('type','bar','data',sort(obj.YData(:)));end %#ok<AGROW>
    if isa(obj,'matlab.graphics.chart.ConfusionMatrixChart'),charts{end+1}=struct('type','confusion','data',obj.NormalizedValues);end %#ok<AGROW>
end
end

function failures=invariants(before,actual,problem,code)
failures={};names=fieldnames(actual);sets={};
if contains(lower(problem),'detects edges')&&all(isfield(actual,{'edgeKernel','edges'}))&&isfield(before,'redIm')
    kernel=actual.edgeKernel;
    valid=isnumeric(kernel)&&isequal(size(kernel),[3 3])&&abs(sum(kernel(:)))<1e-8&&any(kernel(:)~=0);
    if valid,valid=isequal(actual.edges,conv2(double(before.redIm),double(kernel),'same'));end
    if ~valid,failures{end+1}='An edge kernel must be nonzero with zero DC response; edges must be its convolution with redIm.';end
end
if contains(lower(problem),'validation')&&contains(lower(problem),'stop')&&isfield(actual,'options')
    opt=actual.options;
    if ~isprop(opt,'ValidationData')||isempty(opt.ValidationData)||~isprop(opt,'ValidationPatience')||~isfinite(opt.ValidationPatience)
        failures{end+1}='Early stopping requires independent ValidationData and finite ValidationPatience in trainingOptions, used during training.';
    end
    active=regexprep(code,'(?m)^\s*%[^\n]*','');
    if isempty(regexp(active,'(?<![\w.])train(?:net|Network)\s*\(','once'))
        failures{end+1}='Pass the validation/early-stopping options to the training call.';
    end
    if all(isfield(actual,{'scores','classes','testPred','testAcc'}))&&isfield(before,'YTest')
        predicted=scores2label(actual.scores,actual.classes);
        if ~isequal(predicted,actual.testPred)||~isscalar(actual.testAcc)||abs(actual.testAcc-mean(predicted(:)==before.YTest(:)))>1e-10
            failures{end+1}='Predictions must follow the generated scores/class order, and accuracy must compare them to YTest.';
        end
    end
end
for k=1:numel(names)
    value=actual.(names{k});
    if isa(value,'matlab.io.datastore.ImageDatastore') && ~isempty(regexp(names{k},'(?i)train|test|val','once'))
        sets{end+1}=value.Files; %#ok<AGROW>
    end
end
for a=1:numel(sets),for b=a+1:numel(sets)
    if ~isempty(intersect(sets{a},sets{b})),failures{end+1}='Data partitions overlap.';end %#ok<AGROW>
end,end
if contains(lower(problem),'sort')&&~isempty(regexp(lower(problem),'update|sort.*sequence|sort.*data','once'))
    for pair={{'XTrain','YTrain'},{'XTest','YTest'}}
        names=pair{1};
        if ~all(isfield(actual,names))||~all(isfield(before,names)),continue;end
        X=actual.(names{1});Y=actual.(names{2});oldX=before.(names{1});oldY=before.(names{2});
        if ~iscell(X),continue;end
        lengths=cellfun(@(x)size(x,2),X);
        if ~(issorted(lengths)||issorted(lengths,'descend')),failures{end+1}='Sequence lengths are not sorted.';end %#ok<AGROW>
        for k=1:numel(X)
            matches=find(cellfun(@(x)isequal(x,X{k}),oldX));
            if isempty(matches)||~any(oldY(matches)==Y(k)),failures{end+1}='Sequence/label correspondence changed.';break;end %#ok<AGROW>
        end
    end
end
end

function rejectUnsafe(code)
% No shell, network, dynamic execution or filesystem mutations in candidates.
% A prose-only comment such as "Save the network" is not an operation.
code=regexprep(code,'(?m)^\s*%[^\n]*','');
pattern='(?i)(?<![A-Za-z0-9_])(system|unix|dos|delete|rmdir|movefile|copyfile|fopen|fwrite|save|eval|evalin|feval|run|web|webread|webwrite|urlread|urlwrite|javaMethod|pyenv|exit|quit|clear)\s*(\(|\s|$)';
assert(isempty(regexp(code,pattern,'once')),'Candidate contains an operation outside the evaluation contract.');
assert(isempty(regexp(code,'\<bench[A-Z]\w*','once')),'Candidate accessed evaluation internals.');
end

function failures=compareOutputs(expected,actual,problem)
failures={};names=fieldnames(expected);
freeSplit=contains(lower(problem),'split')&&isempty(regexp(problem,'0\.\d','once'));
freeSort=contains(lower(problem),'sort')&&contains(lower(problem),'length');
freeEdges=contains(lower(problem),'detects edges');
freeTraining=contains(lower(problem),'validation')&&contains(lower(problem),'stop');
for i=1:numel(names)
    name=names{i};
    if ~isfield(actual,name),failures{end+1}=['Missing required output: ' name];continue;end %#ok<AGROW>
    e=expected.(name);a=actual.(name);ok=true;detail='';
    if freeEdges&&ismember(name,{'edgeKernel','edges'}),continue;end % independently checked in invariants
    if freeTraining&&ismember(name,{'scores','testPred','testAcc'})
        if ~isequal(size(e),size(a)),failures{end+1}=['Output size mismatch: ' name];end %#ok<AGROW>
        continue % independent score-to-label/accuracy checks permit valid trained weights
    end
    if isa(e,'dlnetwork')
        ok=isa(a,'dlnetwork');
        if ok
            ok=isequal(e.Layers(1).InputSize,a.Layers(1).InputSize);
            ec=classifierWidth(e.Layers);ac=classifierWidth(a.Layers);ok=ok&&ec==ac;
        end
    elseif isa(e,'nnet.cnn.layer.Layer')
        ok=isa(a,'nnet.cnn.layer.Layer')&&numel(a)>0;
        if ok&&isprop(e(1),'InputSize'),ok=isprop(a(1),'InputSize')&&isequal(e(1).InputSize,a(1).InputSize);end
        if ok&&numel(e)>1,ok=classifierWidth(e)==classifierWidth(a);end
        if ok&&contains(lower(problem),'layers in the order')
            ok=numel(a)==numel(e);
            if ok
                for k=1:numel(e)
                    ok=ok&&strcmp(class(e(k)),class(a(k)));
                    for prop={'FilterSize','NumFilters','PoolSize'}
                        p=prop{1};if isprop(e(k),p),ok=ok&&isprop(a(k),p)&&isequal(e(k).(p),a(k).(p));end
                    end
                end
            end
        end
    elseif startsWith(class(e),'nnet.cnn.TrainingOptions')
        ok=startsWith(class(a),'nnet.cnn.TrainingOptions');
        if ok
            for prop={'MaxEpochs','InitialLearnRate','MiniBatchSize','GradientThreshold','LearnRateDropPeriod','LearnRateSchedule','LearnRateDropFactor','Verbose','Shuffle','Metrics','Plots','InputDataFormats'}
                p=prop{1};explicit=contains(regexprep(lower(problem),'\s+',''),lower(p));
                if strcmp(p,'MaxEpochs'),explicit=explicit||contains(lower(problem),'max epochs');end
                if explicit&&isprop(a,p)
                    % Bounds in the question are not equality to one reference choice.
                    bounds=[];
                    if strcmp(p,'MaxEpochs')
                        bounds=regexp(lower(problem),'max\s*epochs\s*(<=|>=|<|>|\\le|\\ge)\s*(\d+)','tokens','once');
                    end
                    if isempty(bounds)
                        matches=isequal(e.(p),a.(p));ok=ok&&matches;
                        if ~matches,detail=[detail ' Option ' p ' does not satisfy the stated requirement.'];end %#ok<AGROW>
                    else
                        limit=str2double(bounds{2});value=a.(p);
                        if any(strcmp(bounds{1},{'<=','\le'})),legal=value<=limit;
                        elseif any(strcmp(bounds{1},{'>=','\ge'})),legal=value>=limit;
                        elseif strcmp(bounds{1},'<'),legal=value<limit;
                        else,legal=value>limit;end
                        ok=ok&&isscalar(value)&&value>=1&&mod(value,1)==0&&legal;
                    end
                end
            end
        end
    elseif isa(e,'matlab.io.datastore.ImageDatastore')
        ok=isa(a,'matlab.io.datastore.ImageDatastore')&&~isempty(a.Files);
        if ok&&iscategorical(e.Labels),ok=iscategorical(a.Labels)&&isequal(categories(a.Labels),categories(e.Labels));end
        % Adding valid labels to an otherwise identical datastore is allowed.
        if ok&&~freeSplit,ok=numel(e.Files)==numel(a.Files);end
        if ok&&~contains(lower(problem),'split')
            ok=isequal(sort(string(e.Files)),sort(string(a.Files)));
        end
    elseif isa(e,'augmentedImageDatastore')
        ok=isa(a,'augmentedImageDatastore')&&isequal(e.OutputSize,a.OutputSize);
    elseif iscategorical(e)||isstring(e)||(iscell(e)&&all(cellfun(@ischar,e(:))))
        try,ok=isequal(string(e(:)),string(a(:)));catch,ok=false;end
        if freeSort,ok=isequal(sort(string(e(:))),sort(string(a(:))));end
    elseif isnumeric(e)||islogical(e)
        ok=(isnumeric(a)||islogical(a))&&isequal(size(e),size(a));
        if ok&&isequaln(e,a)
            % Shared loaded tensors can be hundreds of MB; avoid copies.
        elseif ok&&~freeSort
            % Numerical equivalence is independent of source-code spelling.
            for first=1:1000000:numel(e)
                ix=first:min(first+999999,numel(e));
                ok=all(abs(double(a(ix))-double(e(ix)))<=1e-5*(1+abs(double(e(ix)))) | (isnan(a(ix))&isnan(e(ix))));
                if ~ok,break;end
            end
        elseif ok&&freeSort,ok=isequal(sort(e(:)),sort(a(:)));end
    elseif iscell(e)
        ok=iscell(a)&&isequal(size(e),size(a));
    elseif istable(e)
        ok=istable(a)&&isequal(size(e),size(a))&&isequal(e.Properties.VariableNames,a.Properties.VariableNames);
        if ok&&any(strcmp(e.Properties.VariableNames,'imageFilename'))
            ok=isequal(string(e.imageFilename),string(a.imageFilename));
        end
    else
        ok=strcmp(class(e),class(a));
    end
    if ~ok
        if isnumeric(e)&&isnumeric(a)&&isequal(size(e),size(a))
            detail=[detail ' Array dimensions match, but values differ.'];
            if isvector(e)&&numel(e)>1&&isequal(sort(double(e(:))),(1:numel(e))')&&~isequal(sort(double(a(:))),(1:numel(e))')
                detail=[detail ' This output must be a permutation index vector, not sorted data values. Obtain the index output of sort and apply it to the observations and their labels.'];
            end
        end
        failures{end+1}=['Output contract mismatch: ' name '. Required type/shape: ' describe(e) '. Actual: ' describe(a) '.' detail]; %#ok<AGROW>
    end
end
end

function text=describe(value)
% Feedback exposes the declared output interface, never reference code or
% expected numeric answers, labels, weights, image pixels or data contents.
text=[class(value) ' ' mat2str(size(value))];
if isa(value,'dlnetwork')
    text=[text ' input=' mat2str(value.Layers(1).InputSize) ' classes=' num2str(classifierWidth(value.Layers))];
elseif isa(value,'nnet.cnn.layer.Layer')&&~isempty(value)&&isprop(value(1),'InputSize')
    text=[text ' input=' mat2str(value(1).InputSize) ' classes=' num2str(classifierWidth(value))];
end
end

function n=classifierWidth(layers)
n=NaN;
for i=numel(layers):-1:1
    if isprop(layers(i),'OutputSize'),n=layers(i).OutputSize;return;end
end
% Fully convolutional classifiers (for example SqueezeNet) use output filters.
for i=numel(layers):-1:1
    if isprop(layers(i),'NumFilters'),n=layers(i).NumFilters;return;end
end
end

function net=smokeTrain(varargin)
options=varargin{end};options.OutputNetwork='last-iteration';options.ValidationData=[];
options.MaxEpochs=1;options.MiniBatchSize=8;options.Plots='none';options.Verbose=false;options.ExecutionEnvironment='cpu';
X=varargin{1};
if isa(X,'augmentedImageDatastore'),X=subset(X,1:min(16,X.NumObservations));
elseif isnumeric(X),n=min(16,size(X,4));X=X(:,:,:,1:n);varargin{2}=varargin{2}(1:n);
elseif iscell(X),n=min(16,numel(X));X=X(1:n);varargin{2}=varargin{2}(1:n);end
varargin{1}=X;varargin{end}=options;net=trainnet(varargin{:});
end

function scores=smokePredict(net,X,varargin)
scores=minibatchpredict(net,X,varargin{:},ExecutionEnvironment="cpu");
end

function net=smokeLegacyTrain(varargin)
options=varargin{end};options.ValidationData=[];
options.MaxEpochs=1;options.MiniBatchSize=8;options.Plots='none';options.Verbose=false;options.ExecutionEnvironment='cpu';
X=varargin{1};
if isa(X,'augmentedImageDatastore'),X=subset(X,1:min(16,X.NumObservations));
elseif isa(X,'matlab.io.datastore.ImageDatastore'),X=subset(X,1:min(16,numel(X.Files)));
elseif isnumeric(X),n=min(16,size(X,4));X=X(:,:,:,1:n);varargin{2}=varargin{2}(1:n);
elseif iscell(X),n=min(16,numel(X));X=X(1:n);varargin{2}=varargin{2}(1:n);end
varargin{1}=X;varargin{end}=options;net=trainNetwork(varargin{:});
end

function [boxes,scores,labels]=smokeDetect(detector,X,varargin)
[boxes,scores,labels]=detect(detector,X,varargin{:},ExecutionEnvironment="cpu");
end
