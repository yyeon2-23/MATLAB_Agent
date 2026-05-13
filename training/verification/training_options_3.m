cd(root);

opt = trainingOptions('sgdm','InitialLearnRate',0.003,'MaxEpochs',9,'MiniBatchSize',32);
assert(isa(opt,'nnet.cnn.TrainingOptionsSGDM')); assert(abs(opt.InitialLearnRate-0.003)<1e-12); assert(opt.MaxEpochs==9); assert(opt.MiniBatchSize==32);