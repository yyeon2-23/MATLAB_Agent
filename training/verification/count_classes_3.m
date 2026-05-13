cd(root);
imds=imageDatastore('petImages','IncludeSubfolders',true,'LabelSource','foldernames');
outputCount = numel(unique(imds.Labels));
assert(outputCount==14);