cd(root);

imds = imageDatastore(fullfile('petImages','Dylan'),'LabelSource','foldernames');
assert(~isempty(imds.Files)); assert(all(string(imds.Labels)=='Dylan')); assert(numel(imds.Labels)==numel(imds.Files));