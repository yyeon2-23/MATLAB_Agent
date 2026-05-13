cd(root);

trainOpts = trainingOptions('sgdm','InitialLearnRate',0.002,'MaxEpochs',7,'MiniBatchSize',24);
assert(isa(trainOpts,'nnet.cnn.TrainingOptionsSGDM')); assert(abs(trainOpts.InitialLearnRate-0.002)<1e-12); assert(trainOpts.MaxEpochs==7); assert(trainOpts.MiniBatchSize==24);