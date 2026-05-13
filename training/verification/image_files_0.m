cd(root);
imds=imageDatastore('petImages','IncludeSubfolders',true,'LabelSource','foldernames');
paths = imds.Files;
assert(isequal(paths,imds.Files)); assert(iscell(paths));