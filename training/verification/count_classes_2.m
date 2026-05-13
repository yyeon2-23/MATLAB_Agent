cd(root);
imds=imageDatastore('petImages','IncludeSubfolders',true,'LabelSource','foldernames');
nClasses = numel(unique(imds.Labels));
assert(nClasses==14);