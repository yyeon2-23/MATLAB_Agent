cd(root);
imds=imageDatastore('petImages','IncludeSubfolders',true,'LabelSource','foldernames');
imds.ReadSize = 5;
assert(imds.ReadSize==5); data=read(imds); assert(numel(data)==5);