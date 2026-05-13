cd(root);
imds = imageDatastore('petImages','IncludeSubfolders',true,'LabelSource','foldernames');
aug = augmentedImageDatastore([64 72],imds,'ColorPreprocessing','gray2rgb');
assert(isequal(aug.OutputSize,[64 72])); assert(strcmp(aug.ColorPreprocessing,'gray2rgb')); aug.MiniBatchSize=1; b=read(aug); img=b.input{1}; assert(size(img,1)==64 && size(img,2)==72); assert(size(img,3)==3);