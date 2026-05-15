import json,zipfile
from contextlib import nullcontext
import pytest
from matlab_agent.config import load_config
from matlab_agent.agent import Agent,task_mode
from matlab_agent.knowledge import Knowledge
from matlab_agent import script_context as S

TEMPLATE='''%[text] # 1. Transfer Learning
%[text] ## Image Datastore
%[text] Instead, you can read image files by creating a datastore.
% Create an image datastore referring to 'Lucy'


% Read and display 'Lucy' images

%%
%[text] ## Preparing Training Data
% Create an image datastore with the images labeled by their folder name


% Split the data into training and test data sets

%[appendix]{"version":"1.0"}
%---
'''
LUCY="% Create an image datastore referring to 'Lucy'\n\n% Read and display 'Lucy' images"
LUCY_CODE="% Create an image datastore referring to 'Lucy'\nimds = imageDatastore(fullfile('petImages','Lucy'));\n% Read and display 'Lucy' images\nI = readimage(imds,1);\nimshow(I)"

@pytest.fixture(autouse=True)
def no_gpu_lock(monkeypatch):monkeypatch.setattr('matlab_agent.resources.inference_slot',lambda **kw:nullcontext())

def setting(name,value):return {'name':name,'hasValue':True,'value':json.dumps(value)}

@pytest.fixture
def workspace(tmp_path):
    script=tmp_path/'week2_template.m';script.write_text(TEMPLATE,encoding='utf-8')
    other=tmp_path/'other.m';other.write_text('% Something else\nx=1;\n',encoding='utf-8')
    for cls,n in (('Lucy',3),('Leo',2)):
        (tmp_path/'petImages'/cls).mkdir(parents=True)
        for i in range(n):(tmp_path/'petImages'/cls/f'{i}.jpg').write_bytes(b'x')
    (tmp_path/'data.csv').write_text('a,b,label\n1,2,x\n',encoding='utf-8')
    docs={'documents':[{'documentType':'editorFile','state':{'File':{'fileInfo':{'path':str(other)}}}},
                       {'documentType':'editorFile','state':{'File':{'fileInfo':{'path':str(script)}}}}]}
    layout={'documentLayout':{'lastSelectedDocumentId':str(other)}}
    settings=tmp_path/'matlab.mlsettings'
    with zipfile.ZipFile(settings,'w') as z:
        # MATLAB은 문서 목록/레이아웃 값을 JSON 문자열로 한 번 더 감싸 저장한다.
        z.writestr('fsroot/settingstree/matlab/desktop/settings.json',json.dumps({'settings':[setting('Documents',json.dumps(docs)),setting('LayoutState',json.dumps(layout))]}))
        z.writestr('fsroot/settingstree/matlab/editor/settings.json',json.dumps({'settings':[setting('RecentFileList',{'mwdata':[str(script)]})]}))
    return tmp_path,script,settings

def test_editor_state_reads_open_and_active(workspace):
    root,script,settings=workspace
    st=S.editor_state(settings)
    assert st['active']==str(root/'other.m') and str(script) in st['open']

def test_resolve_prefers_file_containing_selection(workspace):
    root,script,settings=workspace
    ctx=S.ScriptLocator({'matlab_settings_path':str(settings)}).resolve(LUCY)
    assert ctx.path==script and ctx.score==1 and ctx.span is not None
    assert 'Image Datastore' in ctx.section_text()
    assert "'Lucy' -> folder petImages/Lucy/" in ctx.mentions[0]
    assert 'image dataset' in ctx.tree_text and 'Lucy(3)' in ctx.tree_text and 'header: a,b,label' in ctx.tree_text

def test_unmatched_selection_falls_back_to_active_tab(workspace):
    root,script,settings=workspace
    ctx=S.ScriptLocator({'matlab_settings_path':str(settings)}).resolve('totally new text that is nowhere')
    assert ctx.path==root/'other.m' and ctx.span is None

def test_memory_slices_sub_problem_from_big_answer(workspace):
    root,script,_=workspace
    m=S.ScriptMemory();big='## Image Datastore\n'+LUCY
    m.remember(S.context_for_file(script,big),big,LUCY_CODE)
    sub="% Read and display 'Lucy' images"
    got=m.lookup(S.context_for_file(script,sub),sub)
    assert got=="% Read and display 'Lucy' images\nI = readimage(imds,1);\nimshow(I)"
    assert m.lookup(S.context_for_file(script,sub),sub) is None  # 같은 선택 재요청 = 재생성

def test_previous_code_only_from_sections_above(workspace):
    root,script,_=workspace
    m=S.ScriptMemory();m.remember(S.context_for_file(script,LUCY),LUCY,LUCY_CODE)
    later='% Split the data into training and test data sets'
    assert 'imds = imageDatastore' in m.previous(S.context_for_file(script,later))['code']
    m2=S.ScriptMemory();m2.remember(S.context_for_file(script,later),later,'[a,b] = splitEachLabel(imds,0.8);')
    assert m2.previous(S.context_for_file(script,LUCY))['code']==''

def test_comment_only_selection_is_fill():
    assert task_mode(LUCY)=='fill'

def test_optional_blocks_trimmed_and_guards_flagged():
    from matlab_agent.agent import trim_extras,verbosity
    code=LUCY_CODE+"\n\n% Optional: Display image properties\ndisp(size(I));"
    trimmed,fixes=trim_extras(LUCY,code)
    assert trimmed==LUCY_CODE and fixes
    resize="% Resize the image so that it can be applied to AlexNet"
    noisy="%% Resize the image so that it can be applied to AlexNet\n% AlexNet needs 227x227\nimg = imresize(img,[227 227]);\nfigure;\nimshow(img);\ntitle('Resized', ...\n  'FontSize',12);"
    assert trim_extras(resize,noisy)[0]==resize+"\nimg = imresize(img,[227 227]);"
    # 표시를 요구한 소문제의 imshow는 남기고, 요구하지 않은 figure/title은 지운다.
    assert 'imshow(I)' in trim_extras(LUCY,LUCY_CODE)[0]
    shown=trim_extras('% Display an image',"img = imread('harper.jpg');\nfigure;\nimshow(img);\ntitle('Harper');")[0]
    assert shown=="% Display an image\nimg = imread('harper.jpg');\nimshow(img);"
    view='% View the input size of AlexNet'
    assert trim_extras(view,"inputSize = layers(1).InputSize;\n"+view)[0]==view+"\ninputSize = layers(1).InputSize"
    assert trim_extras(view,view+"\ninputSize = layers(1).InputSize;\ndisp(['Input size: ', num2str(inputSize)]);")[0]==view+"\ninputSize = layers(1).InputSize"
    from matlab_agent.validation import autofix
    assert autofix('disp(\\"Score\\")')[0]=='disp("Score")'
    from matlab_agent.agent import drop_repeats
    got,_=drop_repeats('% Resize the image',"% Resize the image\nimg = imread('harper.jpg');\nimg2 = resize(img,[227 227]);","img = imread('harper.jpg');\nimshow(img)")
    assert got=="% Resize the image\nimg2 = imresize(img,[227 227]);"
    got,_=drop_repeats('% View the layers of AlexNet',"net = imagePretrainedNetwork('alexnet');\nlayers = net.Layers",'')
    assert got.startswith("[net, classNames] = imagePretrainedNetwork('alexnet');")
    assert drop_repeats('x',"net = imagePretrainedNetwork('alexnet');","[n2, classNames] = imagePretrainedNetwork('alexnet');")[1]==[]
    from matlab_agent.validation import validate
    def ans(c):return dict(status='ready',code=c,missing_context=[],source_ids=[],notes=[])
    assert validate(ans("y = scores2label(s, {'Harper'});"),'',[],'R2026a')
    assert not validate(ans("y = scores2label(s, classNames);"),'',[],'R2026a')
    # 주석을 빠뜨린 답도 첫 소문제의 요청(see)을 따른다: disp 대신 세미콜론 없는 대입으로 값을 보인다.
    see='% Classify the image and see its score'
    assert trim_extras(see,"s = predict(net,img);\ndisp(s)")[0]==see+'\ns = predict(net,img)'
    assert 'imshow(img)' in trim_extras('% Show the image',"imshow(img)")[0]
    assert trim_extras(see,"scores = minibatchpredict(net, single(img));\nlabel = scores2label(scores, classNames);")[0]==see+'\nscores = minibatchpredict(net, single(img))\nlabel = scores2label(scores, classNames)'
    guarded="% Read and display 'Lucy' images\nif ~isempty(imds.Files)\n    imshow(readimage(imds,1));\nelse\n    error('no images');\nend"
    assert verbosity(LUCY,guarded) and not verbosity(LUCY,LUCY_CODE)
    assert not verbosity('Use try/catch to handle a missing file.\ntry',"try\n x=1;\ncatch\nend")

def test_guarded_answer_rewritten_once(workspace):
    root,script,_=workspace
    cfg=dict(load_config(),matlab_static_analysis=False,lora_repair_with_base=False)
    guarded="% Create an image datastore referring to 'Lucy'\nif isfolder(fullfile('petImages','Lucy'))\n imds=imageDatastore(fullfile('petImages','Lucy'));\nend"
    f=Fake([answer(guarded),answer("% Create an image datastore referring to 'Lucy'\nimds = imageDatastore(fullfile('petImages','Lucy'));")])
    agent=Agent(cfg,f,Knowledge({'sources':[],'chunks':[],'edges':[]},[],course=False))
    r=agent.solve("% Create an image datastore referring to 'Lucy'",static=False)
    assert r['status']=='ready' and len(f.calls)==2 and 'if ' not in r['code']

class Fake:
    def __init__(self,responses):self.responses=iter(responses);self.calls=[];self.metrics={}
    def generate(self,messages,cancel=None):self.calls.append(messages);return next(self.responses)

def answer(code):return dict(status='ready',code=code,missing_context=[],source_ids=[],notes=[])

def test_agent_reuses_memory_and_passes_script_context(workspace):
    root,script,_=workspace
    cfg=dict(load_config(),matlab_static_analysis=False,lora_repair_with_base=False)
    f=Fake([answer(LUCY_CODE),answer("imdsAll = imageDatastore('petImages','IncludeSubfolders',true,'LabelSource','foldernames');")])
    agent=Agent(cfg,f,Knowledge({'sources':[],'chunks':[],'edges':[]},[],course=False))
    r=agent.solve(LUCY,static=False,script=S.context_for_file(script,LUCY))
    assert r['status']=='ready' and len(f.calls)==1
    payload=json.loads(f.calls[0][1]['content'])
    assert list(payload)[0]=='script_context' and 'petImages/Lucy' in payload['script_context']
    sub="% Create an image datastore referring to 'Lucy'"
    r=agent.solve(sub,static=False,script=S.context_for_file(script,sub))
    assert r.get('from_memory') and len(f.calls)==1 and 'imageDatastore' in r['code']
    later='% Create an image datastore with the images labeled by their folder name'
    agent.solve(later,static=False,script=S.context_for_file(script,later))
    assert len(f.calls)==2 and 'imds = imageDatastore' in json.loads(f.calls[1][1]['content'])['script_context']
