function verify_doc_examples(root,reportPath)
cd(root);
results=struct([]);
try, run(fullfile(root,'training','verification','training_options_0.m')); results(1).id='training_options_0'; results(1).passed=true; results(1).error='';
catch e, results(1).id='training_options_0'; results(1).passed=false; results(1).error=e.message; end
try, run(fullfile(root,'training','verification','invalid_label_source_0.m')); results(2).id='invalid_label_source_0'; results(2).passed=true; results(2).error='';
catch e, results(2).id='invalid_label_source_0'; results(2).passed=false; results(2).error=e.message; end
try, run(fullfile(root,'training','verification','augmentation_0.m')); results(3).id='augmentation_0'; results(3).passed=true; results(3).error='';
catch e, results(3).id='augmentation_0'; results(3).passed=false; results(3).error=e.message; end
try, run(fullfile(root,'training','verification','label_split_0.m')); results(4).id='label_split_0'; results(4).passed=true; results(4).error='';
catch e, results(4).id='label_split_0'; results(4).passed=false; results(4).error=e.message; end
try, run(fullfile(root,'training','verification','labels_property_0.m')); results(5).id='labels_property_0'; results(5).passed=true; results(5).error='';
catch e, results(5).id='labels_property_0'; results(5).passed=false; results(5).error=e.message; end
try, run(fullfile(root,'training','verification','readsize_property_0.m')); results(6).id='readsize_property_0'; results(6).passed=true; results(6).error='';
catch e, results(6).id='readsize_property_0'; results(6).passed=false; results(6).error=e.message; end
try, run(fullfile(root,'training','verification','image_files_0.m')); results(7).id='image_files_0'; results(7).passed=true; results(7).error='';
catch e, results(7).id='image_files_0'; results(7).passed=false; results(7).error=e.message; end
try, run(fullfile(root,'training','verification','count_classes_0.m')); results(8).id='count_classes_0'; results(8).passed=true; results(8).error='';
catch e, results(8).id='count_classes_0'; results(8).passed=false; results(8).error=e.message; end
try, run(fullfile(root,'training','verification','training_options_1.m')); results(9).id='training_options_1'; results(9).passed=true; results(9).error='';
catch e, results(9).id='training_options_1'; results(9).passed=false; results(9).error=e.message; end
try, run(fullfile(root,'training','verification','invalid_label_source_1.m')); results(10).id='invalid_label_source_1'; results(10).passed=true; results(10).error='';
catch e, results(10).id='invalid_label_source_1'; results(10).passed=false; results(10).error=e.message; end
try, run(fullfile(root,'training','verification','augmentation_1.m')); results(11).id='augmentation_1'; results(11).passed=true; results(11).error='';
catch e, results(11).id='augmentation_1'; results(11).passed=false; results(11).error=e.message; end
try, run(fullfile(root,'training','verification','label_split_1.m')); results(12).id='label_split_1'; results(12).passed=true; results(12).error='';
catch e, results(12).id='label_split_1'; results(12).passed=false; results(12).error=e.message; end
try, run(fullfile(root,'training','verification','labels_property_1.m')); results(13).id='labels_property_1'; results(13).passed=true; results(13).error='';
catch e, results(13).id='labels_property_1'; results(13).passed=false; results(13).error=e.message; end
try, run(fullfile(root,'training','verification','readsize_property_1.m')); results(14).id='readsize_property_1'; results(14).passed=true; results(14).error='';
catch e, results(14).id='readsize_property_1'; results(14).passed=false; results(14).error=e.message; end
try, run(fullfile(root,'training','verification','image_files_1.m')); results(15).id='image_files_1'; results(15).passed=true; results(15).error='';
catch e, results(15).id='image_files_1'; results(15).passed=false; results(15).error=e.message; end
try, run(fullfile(root,'training','verification','count_classes_1.m')); results(16).id='count_classes_1'; results(16).passed=true; results(16).error='';
catch e, results(16).id='count_classes_1'; results(16).passed=false; results(16).error=e.message; end
try, run(fullfile(root,'training','verification','training_options_2.m')); results(17).id='training_options_2'; results(17).passed=true; results(17).error='';
catch e, results(17).id='training_options_2'; results(17).passed=false; results(17).error=e.message; end
try, run(fullfile(root,'training','verification','invalid_label_source_2.m')); results(18).id='invalid_label_source_2'; results(18).passed=true; results(18).error='';
catch e, results(18).id='invalid_label_source_2'; results(18).passed=false; results(18).error=e.message; end
try, run(fullfile(root,'training','verification','augmentation_2.m')); results(19).id='augmentation_2'; results(19).passed=true; results(19).error='';
catch e, results(19).id='augmentation_2'; results(19).passed=false; results(19).error=e.message; end
try, run(fullfile(root,'training','verification','label_split_2.m')); results(20).id='label_split_2'; results(20).passed=true; results(20).error='';
catch e, results(20).id='label_split_2'; results(20).passed=false; results(20).error=e.message; end
try, run(fullfile(root,'training','verification','labels_property_2.m')); results(21).id='labels_property_2'; results(21).passed=true; results(21).error='';
catch e, results(21).id='labels_property_2'; results(21).passed=false; results(21).error=e.message; end
try, run(fullfile(root,'training','verification','readsize_property_2.m')); results(22).id='readsize_property_2'; results(22).passed=true; results(22).error='';
catch e, results(22).id='readsize_property_2'; results(22).passed=false; results(22).error=e.message; end
try, run(fullfile(root,'training','verification','image_files_2.m')); results(23).id='image_files_2'; results(23).passed=true; results(23).error='';
catch e, results(23).id='image_files_2'; results(23).passed=false; results(23).error=e.message; end
try, run(fullfile(root,'training','verification','count_classes_2.m')); results(24).id='count_classes_2'; results(24).passed=true; results(24).error='';
catch e, results(24).id='count_classes_2'; results(24).passed=false; results(24).error=e.message; end
try, run(fullfile(root,'training','verification','training_options_3.m')); results(25).id='training_options_3'; results(25).passed=true; results(25).error='';
catch e, results(25).id='training_options_3'; results(25).passed=false; results(25).error=e.message; end
try, run(fullfile(root,'training','verification','invalid_label_source_3.m')); results(26).id='invalid_label_source_3'; results(26).passed=true; results(26).error='';
catch e, results(26).id='invalid_label_source_3'; results(26).passed=false; results(26).error=e.message; end
try, run(fullfile(root,'training','verification','augmentation_3.m')); results(27).id='augmentation_3'; results(27).passed=true; results(27).error='';
catch e, results(27).id='augmentation_3'; results(27).passed=false; results(27).error=e.message; end
try, run(fullfile(root,'training','verification','label_split_3.m')); results(28).id='label_split_3'; results(28).passed=true; results(28).error='';
catch e, results(28).id='label_split_3'; results(28).passed=false; results(28).error=e.message; end
try, run(fullfile(root,'training','verification','labels_property_3.m')); results(29).id='labels_property_3'; results(29).passed=true; results(29).error='';
catch e, results(29).id='labels_property_3'; results(29).passed=false; results(29).error=e.message; end
try, run(fullfile(root,'training','verification','readsize_property_3.m')); results(30).id='readsize_property_3'; results(30).passed=true; results(30).error='';
catch e, results(30).id='readsize_property_3'; results(30).passed=false; results(30).error=e.message; end
try, run(fullfile(root,'training','verification','image_files_3.m')); results(31).id='image_files_3'; results(31).passed=true; results(31).error='';
catch e, results(31).id='image_files_3'; results(31).passed=false; results(31).error=e.message; end
try, run(fullfile(root,'training','verification','count_classes_3.m')); results(32).id='count_classes_3'; results(32).passed=true; results(32).error='';
catch e, results(32).id='count_classes_3'; results(32).passed=false; results(32).error=e.message; end
f=fopen(reportPath,'w','n','UTF-8'); fprintf(f,'%s',jsonencode(results)); fclose(f);
assert(all([results.passed]));
end