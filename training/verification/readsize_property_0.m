cd(root);
imds=imageDatastore('petImages','IncludeSubfolders',true,'LabelSource','foldernames');
imds.ReadSize = 2;
assert(imds.ReadSize==2); data=read(imds); assert(numel(data)==2);