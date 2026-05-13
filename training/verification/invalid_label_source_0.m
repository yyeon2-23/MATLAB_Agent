cd(root);

imds = imageDatastore(fullfile('petImages','Casey'),'LabelSource','foldernames');
assert(~isempty(imds.Files)); assert(all(string(imds.Labels)=='Casey')); assert(numel(imds.Labels)==numel(imds.Files));