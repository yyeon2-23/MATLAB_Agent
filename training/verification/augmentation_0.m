cd(root);
imds = imageDatastore('petImages','IncludeSubfolders',true,'LabelSource','foldernames');
aug = augmentedImageDatastore([40 48],imds,'ColorPreprocessing','gray2rgb');
assert(isequal(aug.OutputSize,[40 48])); assert(strcmp(aug.ColorPreprocessing,'gray2rgb')); aug.MiniBatchSize=1; b=read(aug); img=b.input{1}; assert(size(img,1)==40 && size(img,2)==48); assert(size(img,3)==3);