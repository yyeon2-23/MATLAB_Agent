cd(root);
imds=imageDatastore('petImages','IncludeSubfolders',true,'LabelSource','foldernames');
classCount = numel(unique(imds.Labels));
assert(classCount==14);