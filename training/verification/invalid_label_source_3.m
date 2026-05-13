cd(root);

imds = imageDatastore(fullfile('petImages','Ginny'),'LabelSource','foldernames');
assert(~isempty(imds.Files)); assert(all(string(imds.Labels)=='Ginny')); assert(numel(imds.Labels)==numel(imds.Files));