imdsLucy = imageDatastore('petImages/Lucy', 'IncludeSubfolders', true, 'LabelSource', 'foldernames');
augLucy = augmentedImageDatastore([227 227], imdsLucy, 'ColorPreprocessing', 'gray2rgb');