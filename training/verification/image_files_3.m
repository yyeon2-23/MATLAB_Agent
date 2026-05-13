cd(root);
imds=imageDatastore('petImages','IncludeSubfolders',true,'LabelSource','foldernames');
allFiles = imds.Files;
assert(isequal(allFiles,imds.Files)); assert(iscell(allFiles));