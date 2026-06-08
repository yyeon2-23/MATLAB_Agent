"""Reviewed reference solutions, kept outside every inference retrieval index.

References demonstrate one valid solution; unrestricted design choices are
identified separately. No answer-key module is imported by matlab_agent.
"""
from textwrap import dedent


def codes(*values): return [dedent(value).strip() for value in values]


CNN = '''layers = [
    imageInputLayer([28 28 4])
    convolution2dLayer(3,20)
    reluLayer
    maxPooling2dLayer(3)
    fullyConnectedLayer(6)
    softmaxLayer];'''

CLASSIFY = '''classes = categories(YTrain);
scores = minibatchpredict(landnet,XTest);
testPred = scores2label(scores,classes);
testAcc = mean(testPred(:) == YTest(:))
confusionchart(YTest,testPred);'''

FAMILIES = {
'assignment1': {'source':4, 'answers':codes(
'''imDS = imageDatastore("Images",IncludeSubfolders=true,LabelSource="foldernames");''',
'''img1 = readimage(imDS,1);
imshow(img1)
img1_size = size(img1)''',
'''[trainDS,testDS] = splitEachLabel(imDS,0.6,"randomized");
trainDS_aug = augmentedImageDatastore([224 224],trainDS,ColorPreprocessing="gray2rgb");
testDS_aug = augmentedImageDatastore([224 224],testDS,ColorPreprocessing="gray2rgb");
classNames = categories(trainDS.Labels);
testClasses = categories(testDS.Labels)''',
'''options = trainingOptions("sgdm",InitialLearnRate=0.001,MaxEpochs=10, ...
    MiniBatchSize=32,Metrics="accuracy",Plots="training-progress");
net = trainnet(trainDS_aug,net_1,"crossentropy",options);''',
'''scores = minibatchpredict(net,testDS_aug);
YPred = scores2label(scores,classNames);
accuracy = mean(YPred(:) == testDS.Labels(:))
confusionchart(testDS.Labels,YPred);'''),
'extras': {'4. Import and Modify': '''net_1 = imagePretrainedNetwork("googlenet",NumClasses=numel(classNames));'''},
'notes':['분할 비율은 원문에 없어 예시로 학습 60%, 평가 40%를 선택했습니다.',
         '원문의 Deep Network Designer 작업을 재현 가능한 동등 코드로 함께 제시했습니다. 앱에서 GoogLeNet을 열고 출력 클래스를 5개로 바꿔 net_1로 내보내도 됩니다.',
         'augmentedImageDatastore의 출력 크기는 [높이 너비] 두 값입니다. 불필요한 추가 예측 그림은 제거했습니다.']},
'assignment2': {'source':5, 'answers':codes(
'''load("dataAssignment2.mat")''',
'''img = xTrain(:,:,:,10000);
imshow(img)
label = yTrain(10000)''',
'''sizeTrain = size(xTrain)''',
'''layers = [
    imageInputLayer([32 32 3])
    convolution2dLayer(3,32,Padding="same")
    batchNormalizationLayer
    reluLayer
    maxPooling2dLayer(2,Stride=2)
    convolution2dLayer(3,64,Padding="same")
    batchNormalizationLayer
    reluLayer
    maxPooling2dLayer(2,Stride=2)
    fullyConnectedLayer(numel(categories(yTrain)))
    softmaxLayer];''',
'''options = trainingOptions("adam",InitialLearnRate=0.001,MaxEpochs=10, ...
    MiniBatchSize=128,Shuffle="every-epoch",Metrics="accuracy",Plots="training-progress");
net = trainnet(xTrain,yTrain,layers,"crossentropy",options);''',
'''classNames = categories(yTrain);
scores = minibatchpredict(net,xTest);
YPred = scores2label(scores,classNames);
accuracy = mean(YPred(:) == yTest(:))'''),
'notes':['CNN 구조와 학습 옵션은 자유 설계입니다. 제시한 구조는 유일한 정답이 아닙니다.',
         '기존의 과도한 채널 수와 배치 800 대신 작은 CNN과 배치 128을 사용합니다. 테스트 라벨은 학습·튜닝에 쓰지 않습니다.']},
'assignment3': {'source':6, 'answers':codes(
'''load("detector.mat")
testImage = imread("assignment3_testImage.JPG");
imshow(testImage)''',
'''[boundingBoxes,scores,labels] = detect(detector,testImage)''',
'''annotations = string(labels) + ": " + string(scores);
annotatedImage = insertObjectAnnotation(testImage,"rectangle",boundingBoxes,annotations);
imshow(annotatedImage)''',
'''keep = scores > 0.85;
filteredBoxes = boundingBoxes(keep,:);
filteredScores = scores(keep);
filteredLabels = labels(keep);
annotations = string(filteredLabels) + ": " + string(filteredScores);
filteredImage = insertObjectAnnotation(testImage,"rectangle",filteredBoxes,annotations);
imshow(filteredImage)'''),
'notes':['원문이 지정한 testImage 이름을 사용하며, 상자·점수·라벨에 같은 마스크를 적용합니다.']},
'assignment4': {'source':7, 'answers':codes(
'''load("classify3InstrumentsData_SequenceLength.mat")''',
'''layers = [
    sequenceInputLayer(1)
    bilstmLayer(100,OutputMode="last")
    fullyConnectedLayer(numel(categories(YTrain)))
    softmaxLayer];''',
'''options1 = trainingOptions("adam",MaxEpochs=300,GradientThreshold=1, ...
    LearnRateSchedule="piecewise",InitialLearnRate=0.002,LearnRateDropPeriod=100, ...
    Verbose=false,Metrics="accuracy",Plots="training-progress",InputDataFormats="CTB");
% 원문은 학습 코드를 작성하되 평가에는 제공된 네트워크를 사용하도록 지정합니다.
% net1 = trainnet(XTrain,YTrain,layers,"crossentropy",options1);
load("net1.mat")''',
'''classes = categories(YTrain);
scores1 = minibatchpredict(net1,XTest,InputDataFormats="CTB");
pred1 = scores2label(scores1,classes);''',
'''accuracy1 = mean(pred1(:) == YTest(:))''',
'''confusionchart(YTest,pred1)''',
'''trainLengths = cellfun(@(x) size(x,2),XTrain);''',
'''[trainLengths,trainOrder] = sort(trainLengths,"ascend");
XTrain = XTrain(trainOrder);
YTrain = YTrain(trainOrder);''',
'''bar(trainLengths)''',
'''options2 = trainingOptions("adam",MaxEpochs=300,GradientThreshold=1, ...
    LearnRateSchedule="piecewise",InitialLearnRate=0.002,LearnRateDropPeriod=100, ...
    Verbose=false,Shuffle="never",Metrics="accuracy",Plots="training-progress",InputDataFormats="CTB");
% net2 = trainnet(XTrain,YTrain,layers,"crossentropy",options2);
load("net2.mat")''',
'''testLengths = cellfun(@(x) size(x,2),XTest);''',
'''[testLengths,testOrder] = sort(testLengths,"ascend");
XTest = XTest(testOrder);
YTest = YTest(testOrder);''',
'''scores2 = minibatchpredict(net2,XTest,InputDataFormats="CTB");
pred2 = scores2label(scores2,classes);''',
'''accuracy2 = mean(pred2(:) == YTest(:))''',
'''confusionchart(YTest,pred2)'''),
'extras': {'2. Creating LSTM Network': '% 위에서 만든 layers를 그대로 사용합니다.'},
'notes':['BiLSTM에 빠진 OutputMode="last"를 보완했습니다.',
         '원본 MAT의 각 시퀀스는 1×시간 형식이므로 InputDataFormats="CTB"를 지정합니다.',
         '훈련·테스트 정렬 때 라벨에도 동일한 순열을 적용하고, 학습 옵션 이외의 변수 이름 혼용을 수정했습니다.',
         '원문 지시에 따라 학습 호출은 주석으로 제시하고 평가에는 제공된 net1/net2를 로드합니다. 직접 재학습하려면 해당 호출을 실행합니다.']},
'week2': {'source':14, 'answers':codes(
'''[net,classNames] = imagePretrainedNetwork("alexnet");''',
'''layers = net.Layers
firstLayer = layers(1);
lastLayer = layers(end);''',
'''img = imread("harper.jpg");
imshow(img)
inputSize = net.Layers(1).InputSize
imgResized = imresize(img,inputSize(1:2));
scores = minibatchpredict(net,imgResized);
[label,score] = scores2label(scores,classNames)''',
'''lucyDS = imageDatastore(fullfile("petImages","Lucy"));
lucyImages = readall(lucyDS);
montage(lucyImages)''',
'''augLucy = augmentedImageDatastore(inputSize(1:2),lucyDS,ColorPreprocessing="gray2rgb");''',
'''net = imagePretrainedNetwork("alexnet");
layers = net.Layers''',
'''imds = imageDatastore("petImages",IncludeSubfolders=true,LabelSource="foldernames");
numClasses = numel(categories(imds.Labels));
net = replaceLayer(net,layers(23).Name,fullyConnectedLayer(numClasses,Name=layers(23).Name));''',
'''[trainDS,testDS] = splitEachLabel(imds,0.8,"randomized");
augTrain = augmentedImageDatastore([227 227],trainDS,ColorPreprocessing="gray2rgb");
augTest = augmentedImageDatastore([227 227],testDS,ColorPreprocessing="gray2rgb");''',
'''options = trainingOptions("sgdm",InitialLearnRate=0.0001,MaxEpochs=10,MiniBatchSize=32);''',
'''trainedNet = trainnet(augTrain,net,"crossentropy",options);''',
'''classes = categories(trainDS.Labels);
scores = minibatchpredict(trainedNet,augTest);
predictions = scores2label(scores,classes);
truth = testDS.Labels;
accuracy = mean(predictions(:) == truth(:))
confusionchart(truth,predictions)'''),
'notes':['원문에 없는 분할 비율은 학습 80%로, 학습 횟수는 10회로 선택했습니다.',
         '수정할 클래스 수는 petImages의 실제 폴더 라벨에서 계산합니다. dlnetwork 흐름에서는 classificationLayer를 추가하지 않습니다.']},
'week3': {'source':15, 'answers':codes(
'''image = imread("face.jpg");
sz = size(image)
imshow(image)
net = imagePretrainedNetwork("squeezenet");
layers = net.Layers''',
'''analyzeNetwork(net)''',
'''layers(2)
actvn1 = minibatchpredict(net,image,Outputs="conv1");
montage(mat2gray(actvn1))''',
'''channel41 = imresize(actvn1(:,:,41),size(image,[1 2]));
montage({image,mat2gray(channel41)})''',
'''channel22 = imresize(actvn1(:,:,22),size(image,[1 2]));
montage({image,mat2gray(channel22)})''',
'''deepActivations = minibatchpredict(net,image,Outputs="fire6-squeeze1x1");
montage(mat2gray(deepActivations))''',
'''channel47 = imresize(deepActivations(:,:,47),size(image,[1 2]));
montage({image,mat2gray(channel47)})''',
'''reluActivations = minibatchpredict(net,image,Outputs="fire6-relu_squeeze1x1");''',
'''cnnLayerBehavior = imread("cnnLayerBehavior.jpg");
imshow(cnnLayerBehavior)'''),
'notes':['존재하지 않는 imresizeI를 imresize로 수정했습니다.',
         '빈 채널 22·47, 깊은 합성곱층 및 ReLU 활성화 답을 보완했습니다. 크기는 384로 고정하지 않고 원본 영상에서 구합니다.']},
'week4': {'source':17, 'answers':codes(
'''load("satData.mat")''',
'''categories(YTrain)
size(XTrain)''',
'''infrared = XTrain(:,:,4,507);
imshow(infrared,[])''',
CNN,
'''analyzeNetwork(dlnetwork(layers))''',
'''options = trainingOptions("sgdm",MaxEpochs=5,InitialLearnRate=0.0001);''',
'''landnet = trainnet(XTrain,YTrain,layers,"crossentropy",options);''',
CLASSIFY,
'''im = imread("sunflower.jpg");
redIm = im(:,:,1);
imshow(redIm)''',
'''blurKernel = ones(3)/9;
blurred = conv2(double(redIm),blurKernel,"same");''',
'''imshow(blurred,[])''',
'''edgeKernel = [-1 -1 -1; -1 8 -1; -1 -1 -1];
edges = conv2(double(redIm),edgeKernel,"same");
imshow(edges,[])''',
'''im = imread("roses.JPG");
imshow(im)''',
'''net = imagePretrainedNetwork("googlenet");
layers = net.Layers;''',
'''weights = layers(2).Weights''',
'''filter11 = weights(:,:,:,11);
imshow(mat2gray(filter11))''',
'''activations = minibatchpredict(net,im,Outputs=layers(2).Name);
activation11 = activations(:,:,11);
imshow(activation11,[])'''),
'notes':['conv2 입력을 double로 바꾸고 원본과 같은 출력 크기를 사용합니다.',
         '11번째 RGB 필터는 세 번째 축 전체를 유지해 추출합니다. 적외선 채널은 제공된 4채널 자료의 4번째 채널입니다.']},
'week7': {'source':18, 'answers':codes(
'''load("satData.mat")''',
'''categories(YTrain)
size(XTrain)''',
CNN,
'''solvers = ["sgdm","adam","rmsprop"];
epochCounts = [5 100];
learnRates = [0.0001 0.001];
optionSets = cell(numel(solvers),numel(epochCounts),numel(learnRates));
for s = 1:numel(solvers)
    for e = 1:numel(epochCounts)
        for r = 1:numel(learnRates)
            optionSets{s,e,r} = trainingOptions(solvers(s),MaxEpochs=epochCounts(e), ...
                MiniBatchSize=200,InitialLearnRate=learnRates(r),GradientThreshold=1, ...
                Metrics="accuracy",Plots="training-progress");
        end
    end
end
options = optionSets{1,1,1};''',
'''landnet = trainnet(XTrain,YTrain,layers,"crossentropy",options);''',
CLASSIFY,
'''options = trainingOptions("sgdm",MaxEpochs=100,InitialLearnRate=0.001, ...
    MiniBatchSize=200,GradientThreshold=1,ValidationData={XVal,YVal}, ...
    ValidationFrequency=15,ValidationPatience=5,OutputNetwork="best-validation", ...
    Metrics="accuracy",Plots="training-progress");
landnet = trainnet(XTrain,YTrain,layers,"crossentropy",options);
classes = categories(YTrain);
scores = minibatchpredict(landnet,XTest);
testPred = scores2label(scores,classes);
testAcc = mean(testPred(:) == YTest(:))
confusionchart(YTest,testPred)'''),
'notes':['3종 옵티마이저·에포크 양 끝값·2종 학습률의 옵션을 모두 구성합니다. options의 선택 인덱스를 바꿔 각각 학습하고 결과를 비교합니다.',
         'NaN 완화를 위해 GradientThreshold=1을 적용합니다. 이것만으로 모든 원인의 NaN이 해결됨을 보장하지는 않습니다.',
         '검증에는 제공된 XVal/YVal을 쓰고 테스트 세트를 조기 종료나 옵션 선택에 사용하지 않습니다.']},
'final_spectrogram': {'source':19, 'answers':codes(
'''load("fluteSound.mat")''',
'''plot((0:numel(flute)-1)/fs,flute)''',
'''pspectrum(flute,fs,"spectrogram")''',
'''axis off
colorbar off
title("")
xlabel("")
ylabel("")''',
'''imds = imageDatastore("Q2_Spectrograms",IncludeSubfolders=true,LabelSource="foldernames");''',
'''[trainDS,testDS] = splitEachLabel(imds,0.8,"randomized");
classNames = categories(trainDS.Labels);
augTrain = augmentedImageDatastore([227 227],trainDS,ColorPreprocessing="gray2rgb");
augTest = augmentedImageDatastore([227 227],testDS,ColorPreprocessing="gray2rgb");''',
'''options = trainingOptions("sgdm",MaxEpochs=10,InitialLearnRate=0.001, ...
    MiniBatchSize=32,Metrics="accuracy",Plots="training-progress");''',
'''trainedNet = trainnet(augTrain,net_1,"crossentropy",options);''',
'''scores = minibatchpredict(trainedNet,augTest);
predictions = scores2label(scores,classNames);''',
'''accuracy = mean(predictions(:) == testDS.Labels(:))''',
'''confusionchart(testDS.Labels,predictions)'''),
'extras': {'3. Modifying Network': '''net_1 = imagePretrainedNetwork("googlenet",NumClasses=numel(classNames));
net_1 = replaceLayer(net_1,"data",imageInputLayer([227 227 3],Name="data",Normalization="zerocenter"));
net_1 = replaceLayer(net_1,"pool5-7x7_s1",globalAveragePooling2dLayer(Name="pool5-7x7_s1"));'''},
'notes':['원문은 GoogLeNet의 기본 224가 아닌 227×227 입력을 명시합니다. 입력층과 데이터 크기를 함께 수정합니다.',
         'confusionchart의 첫 인수는 실제 라벨, 두 번째는 예측 라벨입니다.',
         '정확도 배점의 임계값은 코드를 작성하는 것만으로 달성했다고 주장할 수 없습니다. 실제 학습 결과를 별도로 측정해야 합니다.']},
'final_detection': {'source':20, 'answers':codes(
'''load("petGT.mat")''',
'''addpath(genpath(fullfile(pwd,"petImages")));
% 원본 표에 저장된 다른 PC의 경로를 현재 자료 폴더에 맞춥니다.
for i = 1:height(petGT)
    oldPath = replace(string(petGT.imageFilename{i}),"\\","/");
    pieces = split(oldPath,"/");
    petGT.imageFilename{i} = char(fullfile(pwd,"petImages",pieces(end-1),pieces(end)));
end''',
'''sample = imread(petGT.imageFilename{33});
imshow(sample)''',
'''sampleBoxes = petGT.Ginny{33};
annotated = insertObjectAnnotation(sample,"rectangle",sampleBoxes,"Ginny");
imshow(annotated)''',
'''imds = imageDatastore(petGT.imageFilename);
blds = boxLabelDatastore(petGT(:,2:end));''',
'''combinedDS = combine(imds,blds);''',
'''resizedDS = transform(combinedDS,@scaleGT);''',
'''resizedData = readall(resizedDS);
scaledSample = resizedData{33,1};
scaledBoxes = resizedData{33,2};
scaledLabels = resizedData{33,3};
scaledAnnotated = insertObjectAnnotation(scaledSample,"rectangle",scaledBoxes,string(scaledLabels));
imshow(scaledAnnotated)''',
'''load("detector.mat")''',
'''[boxes,scores,labels] = detect(detector,sample)''',
'''annotations = string(labels) + ": " + string(scores);
detectedImage = insertObjectAnnotation(sample,"rectangle",boxes,annotations);
imshow(detectedImage)''',
'''keep = scores > 0.90;
highBoxes = boxes(keep,:);
highScores = scores(keep);
highLabels = labels(keep);
annotations = string(highLabels) + ": " + string(highScores);
highImage = insertObjectAnnotation(sample,"rectangle",highBoxes,annotations);
imshow(highImage)''',
'''function data = scaleGT(data)
    targetSize = [224 224];
    scale = targetSize./size(data{1},[1 2]);
    data{1} = imresize(data{1},targetSize);
    data{2} = bboxresize(data{2},scale);
end'''),
'notes':['표의 33번째 행에서 이미지를 읽고 다른 PC의 절대 경로를 사용하지 않습니다.',
         '이미지·상자 datastore는 같은 표의 행 순서로 만들고 combine→transform→readall을 사용합니다.',
         '90% 필터 뒤 상자·점수·라벨의 대응을 유지합니다. 답안 그림 파일을 표시하는 것만으로 풀이를 대신하지 않습니다.']},
'mid_transfer': {'source':21, 'answers':codes(
'''net = imagePretrainedNetwork("googlenet");''',
'''inputSize = net.Layers(1).InputSize''',
'''imageDS = imageDatastore("q2_data",IncludeSubfolders=true,LabelSource="foldernames");''',
'''classNames = categories(imageDS.Labels)''',
'''selectedClass = "squirrel";
classRows = find(imageDS.Labels == selectedClass);
classRandIm = readimage(imageDS,classRows(randi(numel(classRows))));
imshow(classRandIm)''',
'''[trainDS,testDS] = splitEachLabel(imageDS,0.8,"randomized");''',
'''augTrain = augmentedImageDatastore([110 110],trainDS,ColorPreprocessing="gray2rgb");
augTest = augmentedImageDatastore([110 110],testDS,ColorPreprocessing="gray2rgb");''',
'''options = trainingOptions("sgdm",MaxEpochs=10,InitialLearnRate=0.001, ...
    MiniBatchSize=32,Metrics="accuracy",Plots="training-progress");''',
'''trainedNet = trainnet(augTrain,net_1,"crossentropy",options);''',
'''scores = minibatchpredict(trainedNet,augTest);
predictions = scores2label(scores,classNames);''',
'''accuracy = mean(predictions(:) == testDS.Labels(:))''',
'''confusionchart(testDS.Labels,predictions)'''),
'extras': {'4. Modifying Network': '''net_1 = imagePretrainedNetwork("googlenet",NumClasses=numel(classNames));
net_1 = replaceLayer(net_1,"pool5-7x7_s1",globalAveragePooling2dLayer(Name="pool5-7x7_s1"));
net_1 = replaceLayer(net_1,"data",imageInputLayer([110 110 3],Name="data",Normalization="zerocenter"));'''},
'notes':['수정 금지로 지정된 sample-view 코드는 문제지와 답지 모두 원문 그대로 보존합니다.',
         '110×110 입력에 맞게 입력층을 바꾸고 출력 쪽에 전역 평균 풀링을 사용합니다. 설치된 R2026a GoogLeNet에는 이미 전역 평균 풀링이 있으며 같은 종류로 명시적으로 교체합니다.']},
'mid_cnn': {'source':22, 'answers':codes(
'''load("q3_data.mat")''',
'''img = xTrain(:,:,:,1000);
imshow(img,[])
label = yTrain(1000)''',
'''imageSize = size(xTrain,[1 2 3])''',
'''countClass4 = nnz(yTrain == "4")''',
'''layers = [
    imageInputLayer([28 28 1])
    convolution2dLayer(3,32,Padding="same")
    batchNormalizationLayer
    reluLayer
    maxPooling2dLayer(2,Stride=2)
    convolution2dLayer(3,64,Padding="same")
    batchNormalizationLayer
    reluLayer
    maxPooling2dLayer(2,Stride=2)
    fullyConnectedLayer(10)
    softmaxLayer];
net_2 = dlnetwork(layers);''',
'''options = trainingOptions("adam",MaxEpochs=20,InitialLearnRate=0.001, ...
    MiniBatchSize=128,Shuffle="every-epoch",Metrics="accuracy",Plots="training-progress");
trainedNet = trainnet(xTrain,yTrain,net_2,"crossentropy",options);''',
'''classNames = categories(yTrain);
scores = minibatchpredict(trainedNet,xTest);
predictions = scores2label(scores,classNames);
accuracy = mean(predictions(:) == yTest(:))'''),
'notes':['비어 있던 전체 풀이를 작성했습니다. 20에포크는 원문의 50 이하 조건을 만족하는 설계 선택입니다.',
         '테스트 정확도 85% 달성 여부는 학습 후 실측해야 하며 코드의 구문 통과와 구분합니다.']},
}

SOURCE_FAMILIES = {**dict.fromkeys([0,4,8,9],'assignment1'), **dict.fromkeys([1,5,10,11],'assignment2'),
    **dict.fromkeys([2,6],'assignment3'), **dict.fromkeys([3,7],'assignment4'), 14:'week2',
    **dict.fromkeys([12,13,15,16],'week3'),17:'week4',18:'week7',
    **dict.fromkeys([19,23],'final_spectrogram'),**dict.fromkeys([20,24],'final_detection'),
    **dict.fromkeys([21,25],'mid_transfer'),**dict.fromkeys([22,26],'mid_cnn')}
