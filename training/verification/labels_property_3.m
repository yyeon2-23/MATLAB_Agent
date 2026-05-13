cd(root);
imds=imageDatastore('petImages','IncludeSubfolders',true,'LabelSource','foldernames');
referenceLabels = imds.Labels;
assert(isequal(referenceLabels,imds.Labels));