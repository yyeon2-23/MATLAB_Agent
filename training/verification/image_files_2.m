cd(root);
imds=imageDatastore('petImages','IncludeSubfolders',true,'LabelSource','foldernames');
imagePaths = imds.Files;
assert(isequal(imagePaths,imds.Files)); assert(iscell(imagePaths));