cd(root);
imds=imageDatastore('petImages','IncludeSubfolders',true,'LabelSource','foldernames');
imds.ReadSize = 4;
assert(imds.ReadSize==4); data=read(imds); assert(numel(data)==4);