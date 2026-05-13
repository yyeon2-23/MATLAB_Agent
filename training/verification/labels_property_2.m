cd(root);
imds=imageDatastore('petImages','IncludeSubfolders',true,'LabelSource','foldernames');
labels = imds.Labels;
assert(isequal(labels,imds.Labels));