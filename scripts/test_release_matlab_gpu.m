function test_release_matlab_gpu(root)
% Isolated session only: never reset a user's existing MATLAB context.
addpath(root);
x = gpuArray(single(1:16));
try
    release_matlab_gpu(x);
    error('Test:MissingFailure','Expected output-count error.');
catch exc
    assert(strcmp(exc.identifier,'MatlabAgent:OutputCount'));
end
assert(isequal(gather(x),single(1:16)));
try
    unsupported = release_matlab_gpu(containers.Map);
    error('Test:MissingFailure','Expected unsupported-type error.');
catch exc
    assert(strcmp(exc.identifier,'MatlabAgent:UnsupportedResult'));
end
assert(isequal(gather(x),single(1:16)));
net = dlnetwork([featureInputLayer(2); fullyConnectedLayer(3); batchNormalizationLayer]);
net = dlupdate(@gpuArray,net);
state = net.State;
for k = 1:height(state)
    state.Value{k} = gpuArray(state.Value{k});
end
net.State = state;
input = dlarray(single([1;2]),'CB');
expected = gather(extractdata(predict(net,gpuArray(input))));
bundle = struct('x',{{x,dlarray(gpuArray(single(7)))}});
[net,bundle] = release_matlab_gpu(net,bundle);
assert(~existsOnGPU(x));
assert(isequal(bundle.x{1},single(1:16)));
assert(~isa(extractdata(bundle.x{2}),'gpuArray'));
for k = 1:height(net.Learnables)
    assert(~isa(extractdata(net.Learnables.Value{k}),'gpuArray'));
end
for k = 1:height(net.State)
    assert(~isa(extractdata(net.State.Value{k}),'gpuArray'));
end
actual = extractdata(predict(net,input));
assert(max(abs(expected-actual),[],'all') < 1e-4);
release_matlab_gpu;
disp('PASS: GPU results preserved, CPU inference works, invalid calls do not reset.');
end
