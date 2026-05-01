import io,json,struct,zipfile,zlib
from pathlib import Path
import pytest
from matlab_agent import course as C
from matlab_agent.agent import task_mode,system_prompt
from matlab_agent.validation import validate,explicit_constraints
from matlab_agent.knowledge import Knowledge

W='http://schemas.openxmlformats.org/wordprocessingml/2006/main'

def mlx(paragraphs):
    body=''.join(f'<w:p><w:pPr><w:pStyle w:val="{s}"/></w:pPr><w:r><w:t>{t}</w:t></w:r></w:p>' if s else f'<w:p><w:r><w:t>{t}</w:t></w:r></w:p>' for s,t in paragraphs)
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,'w') as z:z.writestr('matlab/document.xml',f'<w:document xmlns:w="{W}"><w:body>{body}</w:body></w:document>')
    return buf.getvalue()

PROBLEM=[('title','Assignment9_Transfer'),('text','Classify images into 1 of 4 categories.'),
         ('heading','1. Create an image datastore'),('text','Create a datastore for the folder.'),('code',''),
         ('heading','2. Train'),('','2.1. Create training options'),('ListParagraph','Max Epochs: 7'),('code',''),
         ('','2.2. Train network'),('code','')]
ANSWER=[('title','Assignment9_Transfer'),('text','Classify images into 1 of 4 categories.'),
        ('heading','1. Create an image datastore'),('text','Create a datastore for the folder.'),('code','imDS=imageDatastore("Pics","IncludeSubfolders",true,"LabelSource","foldernames");'),
        ('heading','2. Train'),('','2.1. Create training options'),('ListParagraph','Max Epochs: 7'),('code','opts=trainingOptions("sgdm","MaxEpochs",7);'),
        ('','2.2. Train network'),('code','net=trainnet(imDS,net_1,"crossentropy",opts);')]

def test_empty_code_cell_is_task_boundary():
    title,tasks=C.parse_live_script([(s,t) for s,t in PROBLEM])
    assert title=='Assignment9_Transfer'
    assert [t['number'] for t in tasks if t['number']]==['1','2.1','2.2']

def mat_bytes():
    def el(t,data):
        pad=(-len(data))%8;return struct.pack('<II',t,len(data))+data+b'\0'*pad
    name=b'x'
    inner=el(6,struct.pack('<II',6,0))+el(5,struct.pack('<ii',2,3))+struct.pack('<HH',1,len(name))+name+b'\0'*3+el(9,struct.pack('<6d',*range(6)))
    matrix=struct.pack('<II',14,len(inner))+inner
    comp=zlib.compress(matrix)
    head=b'MATLAB 5.0 MAT-file, test'.ljust(116,b' ')+b'\0'*8+struct.pack('<H',0x0100)+b'IM'
    return head+struct.pack('<II',15,len(comp))+comp

@pytest.mark.parametrize('rel,role',[
    ('과제/답/a/x.mlx','assignment_answer'),('과제2024_족보/답/a/x.mlx','assignment_answer'),
    ('과제2024_족보/문제 및 자료/A1.zip','assignment_problem'),('과제2026/week5/x.mlx','assignment_problem'),
    ('시험2024_족보/원본/week8_midterm.zip','exam_problem'),
    ('시험2024_족보/족보(풀이는 있지만 틀렸을 수도 있음)/week8_midterm/Q2.mlx','exam_solution_unverified'),
    ('수업녹음본/a.m4a.txt','lecture_transcript'),('수업녹음본/정리.pdf','study_summary'),
    ('수업2026/week3/w3.m','course_material')])
def test_folder_roles_follow_prefixes(rel,role):assert C.classify_path(rel)==role

def test_mat_header_metadata_without_values():
    v=C.mat_variables(io.BytesIO(mat_bytes()))
    assert v==[{'name':'x','class':'double','size':[2,3]}]

def test_not_a_mat_file():assert C.mat_variables(io.BytesIO(b'hello'*40)) is None

@pytest.fixture
def db(tmp_path):
    root=tmp_path/'인공지능';(root/'과제'/'답').mkdir(parents=True);(root/'과제'/'문제 및 자료').mkdir(parents=True)
    (root/'과제'/'답'/'assignment9_Transfer_template.mlx').write_bytes(mlx(ANSWER))
    with zipfile.ZipFile(root/'과제'/'문제 및 자료'/'Assignment9.zip','w') as z:
        z.writestr('assignment9_Transfer_template.mlx',mlx(PROBLEM))
        for c in ('a','b'):z.writestr(f'Pics/{c}/1.jpg',b'x')
        z.writestr('data9.mat',mat_bytes())
    path=tmp_path/'course.sqlite3'
    b=C.Builder([root]);b.functions={'imagedatastore','trainingoptions','trainnet'}
    report=b.run().write(path)
    return path,report

def test_build_links_problem_answer_and_dataset(db):
    path,report=db
    k=C.CourseKnowledge(path)
    assert report['solution_tasks']==3 and k.profile['workflow']=='modern'
    keys={t['assessment'] for t in k.tasks}
    assert keys=={'assignment9_transfer'}          # 문제 템플릿과 답안이 같은 과제로 합쳐짐
    assert k.datasets['Pics']['detail']['classes']=={'a':1,'b':1}
    assert k.datasets['data9.mat']['detail']['variables'][0]['name']=='x'

def test_workspace_and_answer_hiding(db):
    path,_=db;k=C.CourseKnowledge(path)
    train=next(t for t in k.tasks if t['number']=='2.2')
    q='2.2. Train network'
    ev,apis=k.retrieve(q)
    assert any('net=trainnet' in e['text'] for e in ev) and 'trainnet' in apis
    hidden,_=k.retrieve(q,exclude={'task:'+train['id']})
    text='\n'.join(e['text'] for e in hidden)
    assert 'net=trainnet' not in text                       # 평가 시 해당 문항 풀이는 숨김
    assert 'imDS' in text and 'opts' in text                # 앞 섹션 변수는 유지
    assert 'Assignment description' in text

def test_unseen_assessment_excluded(db):
    path,_=db;k=C.CourseKnowledge(path)
    ev,_=k.retrieve('2.2. Train network',exclude={'assignment9_transfer'})
    assert not [e for e in ev if e['kind'].startswith('course_task')]

def test_knowledge_without_course_db_keeps_legacy_path():
    k=Knowledge({'sources':[],'chunks':[],'edges':[]},[],course=False)
    assert k.course is None and k.retrieve('x')==[]

def test_task_mode():
    assert task_mode('Create an image datastore for the folder.')=='fill'
    assert task_mode('Change lr\nopts = trainingOptions("sgdm", ...\n  "InitialLearnRate", 0.01);\nnet = trainnet(ds,net_1,"crossentropy",opts);')=='edit'

def test_course_rules_in_fixed_prefix():
    s=system_prompt('R2026a',['trainnet'],['rule A'])
    assert s.endswith('- rule A') and 'trainnet' in s

def answer(code):return dict(status='ready',code=code,missing_context=[],source_ids=[],notes=[])

@pytest.mark.parametrize('code',['net=trainnet(ds,net_1,opts);','net=trainnet(trainDS_aug,testDS_aug,net_1,"crossentropy",opts);',
                                  'y=scores2label(s);','trainDS, testDS = splitEachLabel(ds,0.8);','layers=[convolution2dLayer(3,8)\nreluLayer\nfullyConnectedLayer(2)\nsoftmaxLayer];'])
def test_course_api_misuse_rejected(code):assert validate(answer(code),'',[],'R2026a')

@pytest.mark.parametrize('code',['net=trainnet(ds,net_1,"crossentropy",opts);','net=trainnet(XTrain,YTrain,layers,"crossentropy",opts);',
                                  'y=scores2label(s,categories(YTest));','layers=[imageInputLayer([28 28 1])\nconvolution2dLayer(3,8)\nfullyConnectedLayer(10)\nsoftmaxLayer];',
                                  'lg=replaceLayer(lg,"fc",fullyConnectedLayer(5));'])
def test_course_api_valid(code):assert not validate(answer(code),'',[],'R2026a')

def test_edit_request_value_wins_over_selected_code():
    p='Change MaxEpochs to 15. Keep everything else unchanged.\nopts=trainingOptions("sgdm","MaxEpochs",10);'
    assert explicit_constraints(p)['options']=={'MaxEpochs':15.0}
    assert not validate(answer('opts=trainingOptions("sgdm","MaxEpochs",15);'),p,[],'R2026a')
    assert validate(answer('opts=trainingOptions("sgdm","MaxEpochs",10);'),p,[],'R2026a')

def test_edit_preservation_retries_once_then_accepts(monkeypatch):
    from contextlib import nullcontext
    from matlab_agent.agent import Agent
    from matlab_agent.config import load_config
    monkeypatch.setattr('matlab_agent.resources.inference_slot',lambda **kw:nullcontext())
    sel='Change MaxEpochs to 15.\nopt=trainingOptions("sgdm",...\n    "MaxEpochs",10,...\n    "Plots","none");\nx = 1;'
    reformatted='opts = trainingOptions("sgdm", MaxEpochs=15, Plots="none");\nx=1;'
    class Fake:
        metrics={}
        def __init__(self):self.calls=[]
        def generate(self,messages,cancel=None):self.calls.append(messages);return answer(reformatted)
    f=Fake();cfg=dict(load_config(),matlab_static_analysis=False,inference_backend='ollama')
    r=Agent(cfg,f,Knowledge({'sources':[],'chunks':[],'edges':[]},[],course=False)).solve(sel)
    assert len(f.calls)==2 and r['status']=='ready'
    assert f.calls[1][-1]['role']=='user'
    assert '편집 모드' in f.calls[1][-1]['content']

def test_autofix_obvious_mistakes():
    from matlab_agent.validation import autofix,known_api_names
    code,fixes=autofix('trainDS, testDS = splitEachLabel(ds,0.8,"randomized");')
    assert code=='[trainDS, testDS] = splitEachLabel(ds,0.8,"randomized");' and fixes
    keep='opts = trainingOptions("adam", ...\n    Verbose=false, Plots="none");'
    assert autofix(keep)==(keep,[])                     # 이어진 줄의 name=value 인수는 그대로
    if known_api_names():
        assert autofix('l=bidirectionalLSTMLayer(100);')[0]=='l=bilstmLayer(100);'

def test_comment_values_are_not_constraints():
    assert explicit_constraints('% options = trainingOptions("adam", MaxEpochs=300)\nload("net1.mat")')['options']=={}

def test_mentioned_variable_not_preserved():
    assert explicit_constraints('lr를 0.01로 바꿔줘\nlr = 0.1;')['preserve_assignments']=={}
