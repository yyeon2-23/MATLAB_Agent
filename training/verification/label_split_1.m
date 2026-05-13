cd(root);
rng(71); imds=imageDatastore('petImages','IncludeSubfolders',true,'LabelSource','foldernames');
[trainSet,valSet] = splitEachLabel(imds,0.65,'randomized');
assert(isempty(intersect(trainSet.Files,valSet.Files))); assert(numel(trainSet.Files)+numel(valSet.Files)==numel(imds.Files)); c=countEachLabel(imds); t=countEachLabel(trainSet); assert(isequal(t.Count,round(c.Count*0.65)));