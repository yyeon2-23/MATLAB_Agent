cd(root);

opts = trainingOptions('sgdm','InitialLearnRate',0.0002,'MaxEpochs',3,'MiniBatchSize',8);
assert(isa(opts,'nnet.cnn.TrainingOptionsSGDM')); assert(abs(opts.InitialLearnRate-0.0002)<1e-12); assert(opts.MaxEpochs==3); assert(opts.MiniBatchSize==8);