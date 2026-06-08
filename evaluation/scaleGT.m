function data=scaleGT(data)
% Instructor-provided helper, available to isolated region execution as well.
targetSize=[224 224];scale=targetSize./size(data{1},[1 2]);
data{1}=imresize(data{1},targetSize);data{2}=bboxresize(data{2},scale);
end
