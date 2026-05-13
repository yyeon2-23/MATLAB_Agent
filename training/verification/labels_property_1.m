cd(root);
imds=imageDatastore('petImages','IncludeSubfolders',true,'LabelSource','foldernames');
targetLabels = imds.Labels;
assert(isequal(targetLabels,imds.Labels));