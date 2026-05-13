cd(root);
imds=imageDatastore('petImages','IncludeSubfolders',true,'LabelSource','foldernames');
numClasses = numel(unique(imds.Labels));
assert(numClasses==14);