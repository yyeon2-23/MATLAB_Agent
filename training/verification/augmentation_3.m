cd(root);
imds = imageDatastore('petImages','IncludeSubfolders',true,'LabelSource','foldernames');
aug = augmentedImageDatastore([76 84],imds,'ColorPreprocessing','rgb2gray');
assert(isequal(aug.OutputSize,[76 84])); assert(strcmp(aug.ColorPreprocessing,'rgb2gray')); aug.MiniBatchSize=1; b=read(aug); img=b.input{1}; assert(size(img,1)==76 && size(img,2)==84); assert(size(img,3)==1);