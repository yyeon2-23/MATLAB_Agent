cd(root);
imds=imageDatastore('petImages','IncludeSubfolders',true,'LabelSource','foldernames');
fileNames = imds.Files;
assert(isequal(fileNames,imds.Files)); assert(iscell(fileNames));