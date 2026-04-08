function matlab_diagnostics(output)
% 별도 MATLAB -batch 프로세스에서만 실행. 사용자 세션을 변경하지 않음.
r.checked_at = char(datetime('now','TimeZone','Asia/Seoul','Format',"yyyy-MM-dd'T'HH:mm:ssXXX"));
r.version = version; r.release = version('-release'); r.computer = computer;
r.matlabroot = matlabroot; r.docroot = docroot; r.products = ver;
names = {'trainnet','trainNetwork','imagePretrainedNetwork','dlnetwork', ...
 'imageDatastore','augmentedImageDatastore','trainingOptions', ...
 'minibatchpredict','scores2label','codeIssues','checkcode','alexnet'};
for k=1:numel(names)
 n=names{k}; r.functions.(n)=struct('path',which(n),'exists',exist(n,'file')>0);
end
features={'Neural_Network_Toolbox','Distrib_Computing_Toolbox','Image_Toolbox'};
for k=1:numel(features)
 r.license_available.(features{k})=logical(license('test',features{k}));
end
try
 r.addons=table2struct(matlab.addons.installedAddons);
catch ME
 r.addons_error=ME.identifier;
end
try
 a=imageDatastore(fullfile(matlabroot,'toolbox','matlab','demos')); %#ok<NASGU>
 r.imageDatastore_smoke='success';
catch ME
 r.imageDatastore_smoke=ME.identifier;
end
fid=fopen(output,'w','n','UTF-8'); assert(fid~=-1); c=onCleanup(@()fclose(fid));
fprintf(fid,'%s',jsonencode(r,PrettyPrint=true));
end
