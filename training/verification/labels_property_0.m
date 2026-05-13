cd(root);
imds=imageDatastore('petImages','IncludeSubfolders',true,'LabelSource','foldernames');
truth = imds.Labels;
assert(isequal(truth,imds.Labels));