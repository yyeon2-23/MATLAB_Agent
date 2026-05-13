cd(root);

imds = imageDatastore(fullfile('petImages','Dalek'),'LabelSource','foldernames');
assert(~isempty(imds.Files)); assert(all(string(imds.Labels)=='Dalek')); assert(numel(imds.Labels)==numel(imds.Files));