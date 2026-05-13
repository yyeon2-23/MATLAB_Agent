cd(root);
imds=imageDatastore('petImages','IncludeSubfolders',true,'LabelSource','foldernames');
imds.ReadSize = 3;
assert(imds.ReadSize==3); data=read(imds); assert(numel(data)==3);