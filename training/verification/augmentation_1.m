cd(root);
imds = imageDatastore('petImages','IncludeSubfolders',true,'LabelSource','foldernames');
aug = augmentedImageDatastore([52 60],imds,'ColorPreprocessing','rgb2gray');
assert(isequal(aug.OutputSize,[52 60])); assert(strcmp(aug.ColorPreprocessing,'rgb2gray')); aug.MiniBatchSize=1; b=read(aug); img=b.input{1}; assert(size(img,1)==52 && size(img,2)==60); assert(size(img,3)==1);