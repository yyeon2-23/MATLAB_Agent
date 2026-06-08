"""Task-independent API and data-shape guidance; no assignment answer lookup."""
import re

def task_text(problem):
    # Output interface declarations specify variable names, not an API topic.
    return re.sub(r'(?im)^.*\b(?:required output variable names|output interface)\b[^\n]*','',problem)


def documentation_query(query,workflow='auto'):
    """Retrieve actual modern API signatures instead of homonyms like train()."""
    query=task_text(query)
    if workflow!='modern':return query
    # Preserve explicit camelCase/qualified calls before conceptual expansion.
    explicit=re.findall(r'\b[a-z]+[A-Z]\w*\b|\b[A-Za-z]\w*(?:\.[A-Za-z]\w*)+(?=\s*\()|\b[A-Za-z]\w*(?=\s*\()',query)
    text=query.lower();apis=[]
    mappings=[
        (r'\btrain(?:ing)?\b|학습|훈련',['trainnet','trainingOptions']),
        (r'option|optimizer|epochs|learning rate',['trainingOptions']),
        (r'predict|classify|accuracy|evaluat|정확도|분류',['minibatchpredict','scores2label']),
        (r'pretrained|googlenet|alexnet|squeezenet|modifying network',['imagePretrainedNetwork','replaceLayer']),
        (r'datastore|image.*folder|folder.*image|데이터스토어',['imageDatastore','augmentedImageDatastore']),
        (r'split|partition|분할',['splitEachLabel']),
        (r'confusion',['confusionchart']),
        (r'activation',['minibatchpredict','mat2gray']),
        (r'bounding|detect|경계|검출',['detect','insertObjectAnnotation','boxLabelDatastore']),
        (r'spectrogram|스펙트로그램',['pspectrum']),
        (r'sequence.*network|lstm',['bilstmLayer','sequenceInputLayer']),
        (r'convolutional|cnn layers',['imageInputLayer','convolution2dLayer','fullyConnectedLayer']),
        (r'(?:analy[sz]e|visually|visualize|view).{0,30}(?:network|layers?)',['analyzeNetwork']),
    ]
    for pattern,names in mappings:
        if re.search(pattern,text):apis.extend(names)
    return ' '.join(dict.fromkeys(explicit+apis)) if explicit or apis else query


def guidance(problem,context=''):
    text=task_text(problem).lower();out=[]
    if re.search(r'datastore|dataset|folder|데이터스토어|폴더',text):
        out.append('For images in class subfolders, imageDatastore needs IncludeSubfolders=true and LabelSource="foldernames". Get classes with categories(ds.Labels), never a foldernames() function. Split once into disjoint outputs with [trainDS,testDS]=splitEachLabel(ds,fraction,"randomized"). read(ds) returns ONE image array (index it with parentheses); readall(ds) returns a cell array of every image.')
    if re.search(r'augment|resize.*dataset|resize.*datastore|리사이즈',text):
        out.append('augmentedImageDatastore takes [height width], not [height width channels]. ColorPreprocessing="gray2rgb" is a supported option. DataAugmentation requires an imageDataAugmenter object, not a string. Resize both train and test inputs to the network input size.')
    if re.search(r'pretrained|googlenet|alexnet|squeezenet|modify.*network|modifying network',text):
        out.append('Use imagePretrainedNetwork for a dlnetwork, not the legacy googlenet/alexnet/squeezenet constructors. With NumClasses, request ONE output and derive class order from training labels; without NumClasses, its second output supplies pretrained class names. To change an existing network use replaceLayer with actual layer names from net.Layers. Preserve input normalization and adapt fixed pooling if changing spatial input size. imagePretrainedNetwork has no InputSize argument: replace its imageInputLayer instead. A MATLAB variable assignment exports the network to the workspace; there is no exportNetwork API.')
    if re.search(r'(?:analy[sz]e|visually|visualize|view).{0,30}(?:network|layers?)',text):
        out.append('To open the network analyzer use analyzeNetwork(networkOrLayers). There is no viewNetwork or visuallyDisplayNetwork function. For a textual list inspect net.Layers.')
    if re.search(r'train|option|학습|훈련',text):
        out.append('Use the modern workflow: trainnet(labeledDatastore,network,"crossentropy",options) or trainnet(X,Y,network,"crossentropy",options). Include Metrics="accuracy" when accuracy progress is requested. Never use the test set as ValidationData; use a separate validation set. Every requested optimizer/option/limit must be implemented, not merely mentioned in comments.')
    if re.search(r'convolutional|cnn|network from layers|assemble.*layer|creating.*network',text):
        out.append('A new CNN starts with imageInputLayer matching actual height, width and channels and ends with fullyConnectedLayer(numClasses),softmaxLayer. Do not append classificationLayer for trainnet. Derive class count from training labels unless the task explicitly specifies it.')
    if re.search(r'sequence|lstm|sort.*length|시퀀스',text) or (re.search(r'sequenceInputLayer|(?:bi)?lstmLayer',context) and re.search(r'train|predict|classify|evaluat',text)):
        out.append('For one class per sequence, use lstmLayer/bilstmLayer with OutputMode="last". For channels-by-time cells set InputDataFormats="CTB" in training and prediction. Sequence length is size(sequence,2). Sort scalar lengths and apply the SAME permutation to observations and labels.')
    if re.search(r'box|detect|threshold|confidence|검출',text):
        out.append('detect returns [boxes,scores,labels]. A confidence mask must index boxes(mask,:),scores(mask),labels(mask) together. Annotation text is string(labels)+": "+string(scores). A combined image/box datastore must preserve table row order. Use transform(combinedDS,@helper), not helper(combinedDS). A non-square resize requires both height and width scale factors. boxLabelDatastore takes only the bounding-box (and label) columns of a ground-truth table; the file-name column goes to imageDatastore. Use the table\'s actual column names.')
    if re.search(r'predict|classify|accuracy|evaluat|정확도|분류',text):
        out.append('Get scores with minibatchpredict and categorical predictions with scores2label(scores,classNames). Use the model/training class order. Compare corresponding labels with mean(pred(:)==truth(:)), not implicit row-column expansion. confusionchart takes truth first, predictions second.')
    if re.search(r'activation|channel|filter|활성화|채널',text):
        out.append('Intermediate activations: minibatchpredict(net,image,Outputs=actualLayerName). A channel is A(:,:,channel), but an RGB convolution filter is weights(:,:,:,filter). Resize a channel to size(originalImage,[1 2]); mat2gray is useful for displaying signed activations/weights. Use imshow/montage for images, not display which prints numeric arrays. imshow shows one MxN or MxNx3 image; show many channels with montage(activations). conv2 accepts only 2-D matrices; for a multichannel image work per channel or use convn. Keep the data class (single/uint8) of an activation unless a conversion is requested.')
    if re.search(r'plot|display|show|표시|영상',text):
        out.append('For image display use imshow or montage. Do not omit a requested display. display/disp print values and do not render an image. For a categorical label count compare to a text label, not a numeric category index.')
    return out


def semantic_errors(code,problem,context=''):
    """Reject only concrete API/requirement contradictions; never match a key."""
    from .validation import call_arguments
    active='\n'.join(line for line in code.splitlines() if not line.lstrip().startswith('%'))
    errors=[]
    for args in call_arguments(active,'trainnet'):
        if len(args)==4 and re.fullmatch(r'(?i)(?:\w*net\w*|layers\w*)',args[2]):
            errors.append('Array predictors and labels require FIVE trainnet arguments: X,Y,network,"crossentropy",options. The loss argument is missing.')
    for args in call_arguments(active,'imagePretrainedNetwork'):
        if args and re.fullmatch(r'''["'](?:AlexNet|GoogLeNet|GoogleNet|SqueezeNet)["']''',args[0]):
            errors.append('The architecture identifier is case-sensitive: use lowercase "alexnet", "googlenet" or "squeezenet" as appropriate.')
    for name in re.findall(r'(?m)^\s*([A-Za-z]\w*)\s*=\s*imagePretrainedNetwork\s*\(',active+'\n'+context):
        if re.search(r'\bcategories\s*\(\s*'+re.escape(name)+r'\s*\)',active):
            errors.append('categories() cannot read a network. Get pretrained class names from the second imagePretrainedNetwork output, or new class names from categories(trainingLabels).')
    if re.search(r'''imageDataAugmenter\([^;]*?["']RandomFlip["']''',active,re.S):
        errors.append('imageDataAugmenter has no RandomFlip option. For horizontal random reflection use RandXReflection=true; omit augmentation if not requested.')
    if not re.search(r'(?i)legacy|DAGNetwork|SeriesNetwork|trainNetwork\s*\(',problem):
        if re.search(r'(?i)=\s*(?:googlenet|alexnet|squeezenet)\s*(?:\(|;|$)',active):
            errors.append('Use imagePretrainedNetwork("architecture") for a modern dlnetwork; the bare architecture constructor returns a legacy network.')
    if re.search(r'\[\s*(?:(?:classes\w*|labels\w*)\s*,\s*scores\w*|scores\w*\s*,\s*(?:classes\w*|labels\w*))\s*\]\s*=\s*minibatchpredict',active):
        errors.append('minibatchpredict returns scores as its FIRST output, not classes. Use scores=minibatchpredict(...), then labels=scores2label(scores,classNames).')
    for match in re.finditer(r'\[([^\]]+)\]\s*=\s*minibatchpredict\s*\(',active):
        outs=[x for x in re.split(r'[,\s]+',match[1].strip()) if x]
        args=call_arguments(active[match.start():],'minibatchpredict')[0]
        layers=next((a for a in args if re.match(r'''Outputs\s*=|["']Outputs["']''',a)),'')
        if len(outs)>1 and not re.search(r'[\[{].*[,;\s].*[\]}]',layers):
            errors.append('minibatchpredict returns ONE output per network output; a single-output classifier gives only scores. Write scores = minibatchpredict(net,X) with exactly one output.')
    for args in call_arguments(active,'augmentedImageDatastore'):
        if args and re.fullmatch(r'\[\s*\d+\s*[, ]\s*\d+\s*[, ]\s*\d+\s*\]',args[0]):
            errors.append('augmentedImageDatastore outputSize must be [height width], without channels.')
    if re.search(r'''DataAugmentation["']?\s*[,=]\s*["']''',active):
        errors.append('DataAugmentation requires imageDataAugmenter, not a text value.')
    if re.search(r'(?<![\w.])(?:foldernames|imresizeI)\s*\(',active):
        errors.append('Unsupported API: use categories(datastore.Labels) for classes and imresize for resizing.')
    for match in re.finditer(r'\[([^\]]+)\]\s*=\s*imagePretrainedNetwork\s*\(',active):
        args=call_arguments(active[match.start():],'imagePretrainedNetwork')[0]
        if len(re.split(r'[,\s]+',match[1].strip()))>1 and any(re.search(r'\bNum(?:Classes|Responses)\b',a) for a in args):
            errors.append('imagePretrainedNetwork with NumClasses/NumResponses permits only one output.')
    if re.search(r'accuracy',problem,re.I) and re.search(r'progress',problem,re.I) and 'trainingOptions' in active:
        if not re.search(r'''Metrics["']?\s*[,=]\s*[\[{]?[^)\n]{0,40}?["']accuracy["']''',active,re.I):
            errors.append('Requested training accuracy progress requires Metrics="accuracy".')
    if re.search(r'(?i)ValidationData["\x27]?\s*[,=]\s*(?:\{\s*)?\w*test\w*',active) and not re.search(r'(?i)use.*test.*validation',problem):
        errors.append('Test data must not be used for ValidationData; reserve an independent validation set.')
    # Variable names state their content; these conventions hold for any dataset.
    for name,fn in re.findall(r'(?m)(?:^|[;,])\s*(classes|classNames|classList|class_names)\s*=\s*(scores2label|classify|predict|minibatchpredict)\s*\(',active):
        # "classes" may legitimately mean predicted classes; it is a name list when the predictions are also copied elsewhere.
        if name=='classes' and not re.search(r'(?m)(?:^|[;,])\s*(?!classes\b)[A-Za-z]\w*\s*=\s*classes\s*(?:;|$)',active):continue
        errors.append(f'{name} is the list of class names (e.g. {name} = categories(trainingLabels)), not the output of {fn}. '
                      f'Store predicted labels or scores in their own variable and pass {name} to scores2label.')
    for name in re.findall(r'(?m)(?:^|[;,])\s*([A-Za-z]\w*)\s*=\s*sort\s*\(',active):
        if re.search(r'(?i)order|perm',name):
            errors.append(f'sort returns the sorted values first; the permutation is its SECOND output: [sortedValues, {name}] = sort(...). '
                          f'Apply {name} to every array that must stay aligned.')
    axes={'gca'}|set(re.findall(r'(?m)(?:^|[;,])\s*([A-Za-z]\w*)\s*=\s*(?:gca|axes|subplot|nexttile)\b',context+'\n'+active))
    receiver='|'.join(map(re.escape,sorted(axes)))
    if (re.search(rf'''(?i)\bset\s*\(\s*(?:{receiver})\b[^;\n]*["'](?:title|xlabel|ylabel|zlabel)["']\s*,''',active)
            or re.search(rf'''(?<![\w.])(?:{receiver})(?:\(\))?\s*\.\s*(?:Title|XLabel|YLabel|ZLabel)\s*=(?!=)''',active)):
        errors.append('Axes Title, XLabel, YLabel and ZLabel are Text objects, not text values. Use title(ax,"text"), xlabel(...), ylabel(...) '
                      '(title("") removes a title), or set ax.Title.String.')
    if re.search(r'(?i)last\s+(?:time\s*)?step',problem):
        for api in ('lstmLayer','bilstmLayer'):
            for args in call_arguments(active,api):
                if not any(re.search(r'''OutputMode["']?\s*[,=]\s*["']last["']''',','.join(args)) for _ in [0]):
                    errors.append(api+' must use OutputMode="last" for the requested sequence classification.')
    return errors
