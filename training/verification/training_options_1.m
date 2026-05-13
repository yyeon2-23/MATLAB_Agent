cd(root);

settings = trainingOptions('sgdm','InitialLearnRate',0.0007,'MaxEpochs',5,'MiniBatchSize',16);
assert(isa(settings,'nnet.cnn.TrainingOptionsSGDM')); assert(abs(settings.InitialLearnRate-0.0007)<1e-12); assert(settings.MaxEpochs==5); assert(settings.MiniBatchSize==16);