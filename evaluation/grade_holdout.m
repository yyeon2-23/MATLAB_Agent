function grade_holdout(predictionPath,outputPath)
set(groot,'defaultFigureVisible','off');
bundle=jsondecode(fileread(predictionPath));results=struct('id',{},'status',{},'message',{});
for k=1:numel(bundle.rows)
    row=bundle.rows(k);status='not_ready';message=row.status;
    if strcmp(row.status,'ready')
        try,checkOne(row);status='passed';message='All independent assertions passed.';
        catch err,status='failed';message=[err.identifier ': ' err.message];end
    end
    results(end+1)=struct('id',row.id,'status',status,'message',message); %#ok<AGROW>
    fprintf('%s %s\n',row.id,status);
end
f=fopen(outputPath,'w','n','UTF-8');fprintf(f,'%s',jsonencode(results));fclose(f);
end

function checkOne(benchRow)
close all force;
benchCleanup=onCleanup(@()close('all','force')); %#ok<NASGU>
benchCode=benchRow.code;benchChecks=benchRow.assertions;
assert(isempty(regexp(benchCode,'(?i)(system|delete|fopen|save|eval|webread|trainnet|trainNetwork)\s*\(','once')));
eval(benchRow.setup);eval(benchCode);eval(benchChecks);
end
