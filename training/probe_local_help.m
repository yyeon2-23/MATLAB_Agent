% Read installed help text only; no target function is executed.
assert(strcmp(version('-release'),'2026a'), 'Expected R2026a');
restoredefaultpath;
names = {'zeros','fft','imageDatastore','trainingOptions','augmentedImageDatastore','trainnet','help'};
rows = struct('name',{},'resolved',{},'text',{});
for k = 1:numel(names)
    rows(k).name = names{k};
    rows(k).resolved = which(names{k});
    rows(k).text = help(names{k});
end
result = struct('release',version('-release'),'matlabroot',matlabroot,'rows',rows);
f = fopen(fullfile(getenv('MATLAB_AGENT_HELP_OUTPUT'),'local_help_probe.json'),'w','n','UTF-8');
assert(f >= 0);
fprintf(f,'%s',jsonencode(result));
fclose(f);
