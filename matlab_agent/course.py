"""강의 자료 통합 DB(SQLite)의 구축과 코딩 에이전트용 검색.

구축: 지정 폴더를 읽기 전용으로 순회한다. zip은 디스크에 풀지 않고 메모리/스트림으로만 읽는다.
  - .mlx (과제·시험 템플릿, 제출 답안, 족보 풀이) -> 번호 섹션 단위 task (지시문 + 코드)
  - .txt 녹음 전사 -> 타임스탬프 조각, .pdf 정리본/교안 -> 페이지 조각, .m -> %% 섹션
  - .mat -> 변수 이름·클래스·크기(헤더만 해석), 이미지 폴더 -> 클래스 폴더와 장수
온톨로지: Assessment-has_task->Task, Task-uses_api->Function, Task-defines/uses->Variable,
  Assessment-uses_dataset->Dataset, Task/Chunk-covers->Concept, Function-next_step->Function.
  코드·구조에서 결정적으로 추출한 관계는 status='extracted', 사전 기반 개념 매칭은 'heuristic'.
검색: 선택한 문제를 같은 과제의 task에 대응시키고, 참고 코드·앞 섹션 변수·데이터셋 정보·
  정리본 개념을 근거로 돌려준다. 근거는 지시가 아니라 참고 자료이다.
"""
import hashlib,io,json,math,re,sqlite3,struct,sys,zipfile,zlib
import xml.etree.ElementTree as ET
from collections import Counter,defaultdict
from functools import lru_cache
from pathlib import Path,PurePosixPath
from .config import ROOT

DB_PATH=ROOT/'knowledge/course/course.sqlite3'
SCHEMA_VERSION='1'
W='{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
IMAGE_EXT={'.jpg','.jpeg','.png','.bmp','.tif','.tiff'}
TRUST={'assignment_answer':'student_submission','exam_solution_unverified':'unverified_solution',
       'assignment_problem':'problem_template','exam_problem':'problem_template'}
KEYWORDS={'if','else','elseif','end','for','while','function','return','break','continue','switch','case','otherwise',
          'try','catch','true','false','figure','hold','on','off','axis','colorbar','clc','clear','close','all','load'}
# 수업 개념 사전: 정리본·전사·과제 지시문에서 같은 개념을 한국어/영어/전사 오기로 찾는다.
CONCEPTS={
 'transfer_learning':['transfer learning','전이학습','전이 학습','트랜스퍼 러닝','스트레스퍼 러닝'],
 'pretrained_network':['pretrained','사전학습','사전 학습','프리 트레인드','googlenet','alexnet','squeezenet','구글넷','알렉스넷'],
 'deep_network_designer':['deep network designer','딥 네트워크 디자이너','network designer'],
 'image_datastore':['imagedatastore','image datastore','이미지 데이터 스토어','데이터스토어','데이터 스토어'],
 'data_split':['spliteachlabel','split','분할','train and test','훈련 데이터','테스트 데이터'],
 'resize_augment':['augmentedimagedatastore','resize','gray2rgb','증강','augment','리사이즈'],
 'convolution':['convolution','합성곱','컨볼루션','콘볼루션','필터','filter'],
 'relu':['relu','렐루'],
 'pooling':['pooling','풀링','maxpooling','맥스 풀링'],
 'fully_connected':['fully connected','fullyconnectedlayer','전결합','완전 연결'],
 'softmax':['softmax','소프트맥스'],
 'batch_normalization':['batchnormalization','batch normalization','배치 정규화'],
 'dropout':['dropout','드롭아웃'],
 'training_options':['trainingoptions','training options','학습 옵션','트레이닝 옵션','solver','솔버'],
 'optimizer':['sgdm','adam','rmsprop','momentum','모멘텀'],
 'learning_rate':['learning rate','learnrate','학습률','러닝 레이트','piecewise'],
 'epoch_iteration':['epoch','iteration','에포크','이터레이션','미니배치','minibatch','mini-batch'],
 'training_progress':['training-progress','training progress','metrics','accuracy plot'],
 'evaluation':['accuracy','정확도','minibatchpredict','scores2label','predict','예측'],
 'confusion_matrix':['confusionchart','confusion','혼동행렬','혼동 행렬','컨퓨전'],
 'cnn_from_scratch':['creating network','create a convolutional','처음부터','from scratch','크리에이팅 네트워크'],
 'object_detection':['object detection','detect(','detector','객체 검출','bounding box','바운딩 박스','boundingbox'],
 'annotation':['insertobjectannotation','annotation','어노테이션','label'],
 'detection_threshold':['threshold','confidence','임계값','신뢰도'],
 'sequence_classification':['sequence','lstm','bilstm','시퀀스','sequenceinputlayer'],
 'spectrogram':['spectrogram','pspectrum','스펙트로그램'],
 'image_array':['size(','h × w','height','width','채널','channel'],
}

# ---------------------------------------------------------------- 추출

def mlx_paragraphs(data):
    tree=ET.fromstring(zipfile.ZipFile(io.BytesIO(data)).read('matlab/document.xml'))
    rows=[]
    for p in tree.iter(W+'p'):
        style=''
        ppr=p.find(W+'pPr')
        if ppr is not None and ppr.find(W+'pStyle') is not None:style=ppr.find(W+'pStyle').get(W+'val') or ''
        rows.append((style,''.join(t.text or '' for t in p.iter(W+'t'))))
    return rows

NUMBERED=re.compile(r'^\s*(\d+(?:[.-]\d+)*)\.?\s+(\S.*)$')

def parse_live_script(paragraphs):
    """번호 섹션 단위 task 목록. 코드 셀이 붙은 지시문이 하나의 task이다."""
    title='';part='';heading='';tasks=[];cur=None
    def flush():
        nonlocal cur
        # 빈 코드 셀도 "여기에 답을 쓰라"는 경계이므로 지시문이 제목뿐이어도 task로 남긴다.
        if cur and (cur['instruction'].strip() or cur['code'].strip() or cur['cell']):
            del cur['cell'];tasks.append(cur)
        cur=None
    def start(number,label):
        nonlocal cur
        flush()
        cur={'number':number,'heading':' > '.join(x for x in (part,heading if label!=heading else '',label) if x),
             'instruction':'','code':'','ord':len(tasks),'cell':False}
    for style,text in paragraphs:
        if style=='title':
            if not title:title=text.strip();continue
            flush();part=text.strip();heading='';continue
        if style=='heading':
            heading=text.strip();m=NUMBERED.match(heading)
            start(m[1] if m else '',heading);continue
        if style=='code':
            if cur is None:start('',heading or title)
            cur['code']+=('\n' if cur['code'].strip() else '')+text.strip('\n');cur['cell']=True
            continue
        if not text.strip():continue
        m=NUMBERED.match(text)
        if style=='' and m and len(text.strip())<120:
            # "3.2. Augment data (3)" 같은 소제목. 앞 소제목에 아무 내용도 없을 때만 합친다.
            if cur is not None and not cur['cell'] and not cur['instruction'].strip():
                cur['number']=m[1];cur['heading']+=' > '+text.strip()
            else:start(m[1],text.strip())
            continue
        if cur is None:start('',heading or title)
        bullet='- ' if style=='ListParagraph' else ''
        if cur['cell']:
            # 코드 셀 뒤 지시문은 같은 번호의 다음 하위 단계로 분리한다(예: 1.1 코드 뒤 "Sort the training data").
            start(cur['number'],text.strip()[:80])
        cur['instruction']+=bullet+text.strip()+'\n'
    flush()
    return title,tasks

def parse_m_script(text):
    """일반 .m과 R2025+ 텍스트형 라이브 스크립트(%[text], %[output:..], %[appendix])의 %% 섹션."""
    title='';tasks=[];heading=''
    text=text.split('%[appendix]')[0]
    for i,section in enumerate(re.split(r'(?m)^%%[^\n]*$',text)):
        notes=[];code=[]
        for line in section.splitlines():
            s=line.strip()
            if not s or s.startswith('%[output'):continue
            if s.startswith('%[text]'):
                body=s[len('%[text]'):].strip()
                if body.startswith('#'):
                    heading=body.lstrip('#').strip();title=title or heading
                    continue
                notes.append(body)
            elif s.startswith('%'):notes.append(s.lstrip('%').strip())
            else:code.append(line.rstrip())
        notes=[n for n in notes if n and not re.fullmatch(r'[A-Za-z0-9+/=]{60,}',n)]
        if notes or code:
            m=NUMBERED.match(heading)
            tasks.append({'number':m[1] if m else '','heading':heading or f'section {i}','instruction':'\n'.join(notes)[:1500],
                          'code':'\n'.join(code).strip()[:4000],'ord':len(tasks)})
    return title,tasks

MX={1:'cell',2:'struct',3:'object',4:'char',5:'sparse',6:'double',7:'single',8:'int8',9:'uint8',10:'int16',
    11:'uint16',12:'int32',13:'uint32',14:'int64',15:'uint64',16:'function_handle',17:'object'}

def _tag(b,off):
    t,n=struct.unpack_from('<II',b,off)
    if t>>16:return t&0xFFFF,t>>16,off+4,off+8
    return t,n,off+8,off+8+((n+7)//8)*8

def _matrix_meta(b):
    t,n,off,_=_tag(b,0)
    if t!=14:return None
    _,_,fs,off=_tag(b,off);flags=struct.unpack_from('<I',b,fs)[0];cls=flags&0xFF
    if cls==17:
        _,nn,ns,off=_tag(b,off);name=b[ns:ns+nn].decode('latin1')
        _,_,_,off=_tag(b,off)
        _,cn,cs,off=_tag(b,off)
        return {'name':name,'class':b[cs:cs+cn].decode('latin1') or 'object','size':None}
    _,dn,ds,off=_tag(b,off);dims=list(struct.unpack_from(f'<{dn//4}i',b,ds))
    _,nn,ns,off=_tag(b,off);name=b[ns:ns+nn].decode('latin1')
    meta={'name':name,'class':'logical' if flags&0x200 else MX.get(cls,str(cls)),'size':dims}
    if cls in (2,3):
        try:
            if cls==3:
                _,cn,cs,off=_tag(b,off);meta['class']=b[cs:cs+cn].decode('latin1')
            t,ln,ls,off=_tag(b,off);width=struct.unpack_from('<i',b,ls)[0]
            _,fn,fs,off=_tag(b,off)
            meta['fields']=[b[fs+i:fs+i+width].split(b'\0')[0].decode('latin1') for i in range(0,fn,width)][:30]
        except struct.error:pass
    return meta

def mat_variables(stream):
    """MAT v5/v7 헤더만 해석해 변수 메타데이터를 얻는다. 값은 읽지 않는다."""
    head=stream.read(128)
    if len(head)<128 or not head.startswith(b'MATLAB 5.0 MAT-file') or head[126:128]!=b'IM':
        return None
    out=[]
    while True:
        tag=stream.read(8)
        if len(tag)<8:break
        t,n=struct.unpack('<II',tag)
        remaining=n;meta=None
        try:
            if t==15:
                d=zlib.decompressobj();buf=b''
                while remaining and len(buf)<512:
                    piece=stream.read(min(65536,remaining));remaining-=len(piece)
                    if not piece:break
                    buf+=d.decompress(piece,65536)
                meta=_matrix_meta(buf)
            elif t==14:
                piece=stream.read(min(65536,n));remaining-=len(piece)
                meta=_matrix_meta(tag+piece)
        except (zlib.error,struct.error,UnicodeDecodeError):meta=None
        while remaining>0:
            piece=stream.read(min(1<<20,remaining))
            if not piece:break
            remaining-=len(piece)
        if t==14 and n%8:stream.read(8-n%8)
        if meta:out.append(meta)
    return out

def transcript_chunks(text,size=900):
    lines=text.splitlines()
    header=' / '.join(l.strip() for l in lines[:4] if l.strip())
    blocks=[];stamp='00:00';buf=''
    for line in lines[4:]:
        m=re.match(r'^참석자\s*\d+\s+(\d{1,2}:\d{2}(?::\d{2})?)\s*$',line.strip())
        if m:stamp=stamp if buf else m[1];continue
        if not line.strip():continue
        buf+=line.strip()+' '
        if len(buf)>=size:blocks.append((stamp,buf.strip()));buf=''
    if buf.strip():blocks.append((stamp,buf.strip()))
    return header,blocks

def pdf_pages(data):
    from pypdf import PdfReader
    for i,page in enumerate(PdfReader(io.BytesIO(data)).pages):
        text=page.extract_text() or ''
        text='\n'.join(l for l in text.splitlines() if not re.match(r'^\s*인공지능\s*·\s*\d+\s*/\s*\d+\s*$',l)
                       and '강의·교안 통합 학습서' not in l)
        if text.strip():yield i+1,text

def split_text(text,size=1100):
    out=[];buf=''
    for line in text.splitlines():
        if len(buf)+len(line)>size and buf:out.append(buf.strip());buf=''
        buf+=line+'\n'
    if buf.strip():out.append(buf.strip())
    return out

# ---------------------------------------------------------------- 코드 분석

def strip_comments(code):
    out=[]
    for line in code.splitlines():
        s=re.sub(r'(".*?"|\'[^\']*?\')',lambda m:'"'+'_'*(len(m[0])-2)+'"',line)
        i=s.find('%')
        out.append(line[:i] if i>=0 else line)
    return '\n'.join(out)

def assigned_names(code):
    # A continuation's name=value arguments are not workspace assignments.
    active=re.sub(r'\.\.\.[^\n]*\n',' ',strip_comments(code));names=[]
    for m in re.finditer(r'(?m)^\s*\[([^\]=]+)\]\s*=(?!=)',active):
        names+= [x for x in re.split(r'[\s,]+',m[1]) if re.fullmatch(r'[A-Za-z]\w*',x) and x!='~']
    for m in re.finditer(r'(?m)(?:^|;)\s*([A-Za-z]\w*)\s*(?:\([^=\n]*\))?\s*=(?!=)',active):names.append(m[1])
    return list(dict.fromkeys(n for n in names if n not in KEYWORDS))

def called_names(code):
    active=re.sub(r'(".*?"|\'[^\'\n]*?\')','""',strip_comments(code))
    return list(dict.fromkeys(m[1] for m in re.finditer(r'(?<![\w.])([A-Za-z]\w*)\s*\(',active)))

def used_identifiers(code):
    active=re.sub(r'(".*?"|\'[^\'\n]*?\')','""',strip_comments(code))
    active=re.sub(r'\b\w+\s*=(?!=)','',active)  # name=value 인수 이름 제외
    return list(dict.fromkeys(m[1] for m in re.finditer(r'(?<![\w.])([A-Za-z]\w*)\b(?!\s*=(?!=))',active) if m[1] not in KEYWORDS))

def defining_line(code,name):
    for line in strip_comments(code).splitlines():
        if re.search(rf'(?:^|\[|,|\s){re.escape(name)}\b[^=\n]*=(?!=)',line) and '=' in line:
            return re.sub(r'\s+',' ',line.strip())[:140]
    return ''

def concepts_in(text):
    low=text.lower()
    return [k for k,words in CONCEPTS.items() if any(w in low for w in words)]

# ---------------------------------------------------------------- 구축

def classify_path(rel):
    """폴더 이름의 접두어/의미로 역할을 정한다(예: 과제, 과제2024_족보, 과제2026 / 시험2024_족보 / 수업2026)."""
    parts=[x.lower() for x in PurePosixPath(rel.replace('\\','/')).parts]
    dirs=parts[:-1];sub=dirs[1:]
    if any('녹음' in x for x in dirs):
        if rel.lower().endswith('.txt'):return 'lecture_transcript'
        if rel.lower().endswith('.pdf'):return 'study_summary'
    if dirs and dirs[0].startswith('과제'):
        # 최상위 이름의 '족보'는 묶음 이름일 뿐이고, 답안 여부는 하위의 답/풀이 폴더로 판단한다.
        return 'assignment_answer' if any(x.startswith(('답','풀이','solution','answer')) for x in sub) else 'assignment_problem'
    if dirs and dirs[0].startswith('시험'):
        if any(x.startswith('원본') for x in sub):return 'exam_problem'
        return 'exam_solution_unverified' if any('족보' in x or '풀이' in x for x in sub) else 'exam_problem'
    return 'course_material'

def assessment_key(role,rel,member=''):
    stem=PurePosixPath((member or rel).replace('\\','/')).stem.lower()
    stem=re.sub(r'_template$','',stem)
    if role.startswith('exam'):
        parts=PurePosixPath(rel.replace('\\','/')).parts
        exam=next((re.sub(r'\.zip$','',x.lower()) for x in parts if re.match(r'week\d+_',x.lower())),'')
        if not exam and rel.lower().endswith('.zip'):exam=PurePosixPath(rel).stem.lower()
        return f'{exam}/{stem}' if exam else stem
    return stem

def sid(*parts):return 'course-'+hashlib.sha256('|'.join(parts).encode()).hexdigest()[:14]

def known_functions(doc_db=ROOT/'knowledge/r2026a/documentation.sqlite3'):
    if not Path(doc_db).is_file():return None
    uri=Path(doc_db).resolve().as_uri()+'?mode=ro'
    with sqlite3.connect(uri,uri=True) as db:
        return {r[0].lower() for r in db.execute('SELECT DISTINCT name FROM reference_entities')}

class Builder:
    def __init__(self,roots,extra_files=()):
        self.roots=[Path(r).resolve() for r in roots];self.extra=[Path(f).resolve() for f in extra_files]
        self.sources=[];self.tasks=[];self.chunks=[];self.datasets=[];self.edges=set();self.nodes={}
        self.images=defaultdict(Counter);self.functions=known_functions()

    def node(self,kind,name):
        nid=f'{kind}:{name}';self.nodes[nid]=(kind,name);return nid

    def edge(self,s,p,o,source,status='extracted',evidence=''):self.edges.add((s,p,o,source,status,evidence[:200]))

    def add_source(self,path,member,data,role):
        rel=str(path) if not member else f'{path}!{member}'
        digest=hashlib.sha256(data).hexdigest()
        s=dict(id=sid(rel,digest),path=str(path),member=member,sha256=digest,role=role,
               assessment=None,bytes=len(data),title='',trust=TRUST.get(role,'reference'))
        self.sources.append(s);return s

    def run(self):
        files=[]
        for root in self.roots:files+=[(root,p) for p in sorted(root.rglob('*')) if p.is_file()]
        files+=[(None,f) for f in self.extra]
        for root,path in files:
            rel=str(path.relative_to(root)) if root else path.name
            ext=path.suffix.lower()
            if ext in IMAGE_EXT:
                # 이미지 자체는 LLM 입력에 넣지 않는다. 클래스 폴더 구조와 장수만 기록한다.
                self.images[str(path.parent.parent)][path.parent.name]+=1;continue
            role=classify_path(rel) if root else 'course_material'
            if ext=='.zip':self.zip(path,rel,role)
            elif ext=='.mat':
                with path.open('rb') as f:self.mat(path,'',f,role,rel)
            elif ext in ('.mlx','.m','.txt','.pdf'):self.file(path,'',path.read_bytes(),rel,role)
        for parent,classes in self.images.items():
            self.image_dataset(parent,Path(parent).name,classes)
        self.link_tasks()
        return self

    def zip(self,path,rel,role):
        with zipfile.ZipFile(path) as z:
            images=defaultdict(Counter)
            for info in z.infolist():
                if info.is_dir():continue
                member=info.filename;ext=PurePosixPath(member).suffix.lower()
                if ext in IMAGE_EXT:
                    parts=PurePosixPath(member).parts
                    if len(parts)>=2:images['/'.join(parts[:-2])][parts[-2]]+=1
                    continue
                if ext=='.mat':
                    with z.open(info) as f:self.mat(path,member,f,role,rel)
                elif ext in ('.mlx','.m','.txt','.pdf'):
                    if info.file_size>30_000_000:continue
                    self.file(path,member,z.read(info),rel,role)
            for folder,classes in images.items():
                self.image_dataset(f'{path}!{folder}',folder.rstrip('/').split('/')[-1] or path.stem,classes)

    def file(self,path,member,data,rel,role):
        name=member or path.name;ext=PurePosixPath(name).suffix.lower()
        if ext=='.mlx':
            src=self.add_source(path,member,data,role)
            title,tasks=parse_live_script(mlx_paragraphs(data))
            key=assessment_key(role,rel,member);src['assessment']=key;src['title']=title
            for t in tasks:self.add_task(src,key,t)
        elif ext=='.m':
            src=self.add_source(path,member,data,'course_material')
            title,tasks=parse_m_script(data.decode('utf-8-sig',errors='replace'))
            key=assessment_key('course_material',rel,member);src['assessment']=key;src['title']=title
            for t in tasks:self.add_task(src,key,t)
        elif ext=='.txt':
            text=data.decode('utf-8-sig',errors='replace')
            if role=='lecture_transcript' or len(text)>2000:
                src=self.add_source(path,member,data,'lecture_transcript')
                header,blocks=transcript_chunks(text);src['title']=header
                for i,(stamp,body) in enumerate(blocks):self.add_chunk(src,'transcript',f'{name} {stamp}',body)
            else:
                src=self.add_source(path,member,data,'link');src['title']=text.strip()[:200]
                src['assessment']=assessment_key('exam_problem' if role.startswith('exam') else role,rel,'')
                self.add_chunk(src,'link',name,f'{name}: {text.strip()}')
        elif ext=='.pdf':
            kind='summary' if role=='study_summary' else 'material_pdf'
            src=self.add_source(path,member,data,role if role=='study_summary' else 'course_material')
            for page,text in pdf_pages(data):
                for part in split_text(text):self.add_chunk(src,kind,f'{name} p.{page}',part)

    def mat(self,path,member,stream,role,rel):
        h=hashlib.sha256((str(path)+'!'+member).encode()).hexdigest()
        try:variables=mat_variables(stream)
        except (OSError,zlib.error,struct.error):variables=None
        if variables is not None:variables=[v for v in variables if v['name']]  # 이름 없는 subsystem 블록 제외
        name=PurePosixPath(member).name if member else path.name
        key=assessment_key(role,rel,'') if role.startswith('exam') else None
        src=dict(id=sid('mat',str(path),member),path=str(path),member=member,sha256=h,role='dataset',assessment=key,
                 bytes=0,title=name,trust='data')
        self.sources.append(src)
        ds={'id':'dataset:'+name,'name':name,'kind':'mat','source_id':src['id'],'container':str(path),
            'detail':{'variables':variables} if variables is not None else {'variables':[],'note':'헤더 해석 불가'}}
        self.datasets.append(ds);self.node('Dataset',name)
        for v in variables or []:
            self.edge('Dataset:'+name,'has_variable',self.node('Variable',v['name']),src['id'],evidence=f"{v['class']} {v.get('size')}")

    def image_dataset(self,container,folder,classes):
        # 같은 폴더 이름이 zip과 디스크에 모두 있으면 컨테이너로 구분한다.
        name=folder if not any(d['name']==folder for d in self.datasets) else f'{folder}@{hashlib.sha256(container.encode()).hexdigest()[:6]}'
        ds={'id':'dataset:'+name,'name':name,'folder':folder,'kind':'image_folders','source_id':None,'container':container,
            'detail':{'folder':folder,'classes':dict(sorted(classes.items())),'images':sum(classes.values())}}
        self.datasets.append(ds);self.node('Dataset',name)

    def add_task(self,src,key,t):
        tid=f"{src['id']}:t{t['ord']:02d}"
        code=t['code'].strip()
        row=dict(id=tid,source_id=src['id'],assessment=key,role=src['role'],ord=t['ord'],number=t['number'],
                 heading=t['heading'],instruction=t['instruction'].strip(),code=code,given_code='',
                 defines=assigned_names(code),calls=called_names(code))
        self.tasks.append(row)
        text=f"{row['heading']}\n{row['instruction']}"
        self.add_chunk(src,'task',f"{key} {row['number'] or row['heading'][:40]}",text+('\n'+code if code else ''),task_id=tid)

    def add_chunk(self,src,kind,location,text,task_id=None):
        cid=f"{src['id']}:c{len(self.chunks):05d}"
        self.chunks.append(dict(id=cid,source_id=src['id'],kind=kind,location=location,text=text,task_id=task_id))
        for c in concepts_in(text):self.edge(cid,'covers',self.node('Concept',c),src['id'],'heuristic')

    def link_tasks(self):
        """같은 assessment의 문제 템플릿 task와 답안 task를 섹션 번호/제목으로 맞추고, 주어진 코드를 보존한다."""
        by=defaultdict(list)
        for t in self.tasks:by[t['assessment']].append(t)
        drop=set()
        for key,rows in by.items():
            problems=[t for t in rows if t['role'] in ('assignment_problem','exam_problem')]
            answers=[t for t in rows if t['role'] in ('assignment_answer','exam_solution_unverified')]
            for p in problems:
                match=next((a for a in answers if a['heading']==p['heading'] and a['number']==p['number']),None)
                if match is not None:
                    # 문제 템플릿에 이미 있던 코드는 "주어진 코드"로 답안 task에 보존하고 중복 task는 지운다.
                    match['given_code']=p['code'];drop.add(p['id'])
                    if match['code'].strip()==p['code'].strip():
                        # 답안 셀이 주어진 코드 그대로면 풀이 예시가 아니다.
                        match['code']='';match['defines']=assigned_names(p['code']);match['calls']=called_names(p['code'])
            # 답안이 없는 문제는 그대로 남겨 지시문 검색에 쓴다.
        self.tasks=[t for t in self.tasks if t['id'] not in drop]
        self.chunks=[c for c in self.chunks if c['task_id'] not in drop]
        functions=self.functions
        for key,rows in by.items():
            rows=[t for t in rows if t['id'] not in drop];rows.sort(key=lambda t:(t['role'],t['ord']))
            anode=self.node('Assessment',key);defined={}
            prev=None
            for t in rows:
                tnode=self.node('Task',t['id'])
                self.edge(anode,'has_task',tnode,t['source_id'],evidence=t['heading'])
                if prev and prev['source_id']==t['source_id']:self.edge(self.node('Task',prev['id']),'next_task',tnode,t['source_id'])
                prev=t
                apis=[c for c in t['calls'] if c not in defined and c not in t['defines'] and (functions is None or c.lower() in functions)]
                t['apis']=apis
                for api in apis:self.edge(tnode,'uses_api',self.node('Function',api),t['source_id'],evidence=t['heading'])
                for i in range(len(apis)-1):self.edge('Function:'+apis[i],'next_step','Function:'+apis[i+1],t['source_id'])
                for v in t['defines']:
                    self.edge(tnode,'defines',self.node('Variable',v),t['source_id'],evidence=defining_line(t['code'] or t['given_code'],v))
                    defined.setdefault(v,t['id'])
                uses=[u for u in used_identifiers(t['code']+'\n'+t['given_code']) if u in defined and defined[u]!=t['id']]
                t['uses']=uses
                for u in uses:self.edge(tnode,'uses_variable','Variable:'+u,t['source_id'])
                for c in concepts_in(t['heading']+' '+t['instruction']+' '+t['code']):
                    self.edge(tnode,'covers',self.node('Concept',c),t['source_id'],'heuristic')
                alltext=t['instruction']+'\n'+t['code']+'\n'+t['given_code']
                for m in re.finditer(r'\b([\w]+\.mat)\b',alltext):
                    if any(d['name']==m[1] for d in self.datasets):
                        self.edge(anode,'uses_dataset','Dataset:'+m[1],t['source_id'],evidence=m[0])
                for m in re.finditer(r'imageDatastore\s*\(\s*["\']([^"\']+)["\']',t['code']+'\n'+t['given_code']):
                    folder=m[1].replace('\\','/').strip('/').split('/')[-1]
                    for ds in self.datasets:
                        if ds['kind']=='image_folders' and ds['folder'].lower()==folder.lower():
                            self.edge(anode,'uses_dataset','Dataset:'+ds['name'],t['source_id'],evidence=m[0][:80])
        # 이미지 폴더는 같은 zip/시험 폴더 안에 있고, 이미지 datastore를 만드는 과제에만 연결한다.
        for ds in self.datasets:
            if ds['kind']!='image_folders':continue
            where=ds['container'].replace('\\','/').lower()
            for key,rows in by.items():
                prefix=key.split('/')[0] if '/' in key else key.split('_')[0]
                text=' '.join(t['instruction']+t['code']+t['given_code'] for t in rows)
                image_task='imagedatastore' in text.lower().replace(' ','')
                explicit=re.search(r'imageDatastore\s*\(\s*["\']',text)  # 폴더가 코드에 명시되면 그 연결만 쓴다
                if image_task and not explicit and re.search(rf'(^|/){re.escape(prefix)}(\.zip|/|!|$|_)',where):
                    self.edge('Assessment:'+key,'uses_dataset','Dataset:'+ds['name'],'folder',evidence='same archive/folder')

    def profile(self):
        sol=[t for t in self.tasks if t['role'] in ('assignment_answer','exam_solution_unverified') and t['code']]
        calls=Counter(c for t in sol for c in t.get('apis',t['calls']))
        text=' '.join(t['heading']+' '+t['instruction'] for t in self.tasks).lower()
        allcode='\n'.join(t['code'] for t in sol)
        def count(pattern,s=allcode):return len(re.findall(pattern,s))
        workflow='modern' if calls['trainnet']>calls['trainNetwork'] else ('legacy' if calls['trainNetwork'] else 'unknown')
        rules=[]
        def rule(n,text):
            if n>0:rules.append({'rule':text,'evidence_count':n})
        rule(calls['trainnet'],'Train with trainnet(data, net_or_layers, "crossentropy", options) (X,Y form: trainnet(X, Y, layers, "crossentropy", options)). Do not use trainNetwork/classify unless the selection itself uses them.')
        rule(calls['minibatchpredict']+calls['scores2label'],'Predict with scores = minibatchpredict(net, data); YPred = scores2label(scores, classNames) where classNames = categories(<labels>).')
        rule(sum(1 for t in sol if 'softmaxLayer' in t['code'] and 'classificationLayer' not in t['code']),'Classification layer arrays for trainnet end with softmaxLayer; do not add classificationLayer.')
        rule(count(r'(?i)metrics\W+accuracy'),'Show training progress with accuracy: Plots="training-progress" and Metrics="accuracy".')
        rule(len(re.findall(r'deep network designer',text)),"When the task/workspace says a network was exported from Deep Network Designer (e.g. net_1), pass that variable to trainnet; do not rebuild or re-import it. If the workspace instead has a layer array (e.g. layers), train that. The output of trainnet is a new trained network variable used for prediction.")
        rule(count(r'LabelSource\W+foldernames'),'imageDatastore(folder, "IncludeSubfolders", true, "LabelSource", "foldernames"); split with splitEachLabel(imds, p, "randomized") when asked; resize with augmentedImageDatastore([h w], imds) and add "ColorPreprocessing","gray2rgb" when the task says so.')
        rule(count(r'mean\s*\(\s*\w+\s*==')+count(r'nnz\s*\('),'Accuracy = mean(YPred == YTrue); confusion chart with confusionchart(YTrue, YPred).')
        rule(calls['detect']+calls['insertObjectAnnotation'],'Object detection: [bboxes, scores, labels] = detect(detector, I); annotate with insertObjectAnnotation(I, "rectangle", bboxes, annotations); threshold with logical indexing on scores.')
        rule(count(r'InputDataFormats'),'Sequence data stored in cell arrays: minibatchpredict(net, XTest, InputDataFormats="CTB").')
        rule(len(re.findall(r'do not modify',text)),'Keep every variable name that given template code (marked DO NOT modify) relies on, and keep the variable names the task or earlier sections already use.')
        nets=Counter(n for n in ('googlenet','alexnet','squeezenet','resnet') for _ in re.finditer(n,text))
        return {'schema':SCHEMA_VERSION,'workflow':workflow,'api_counts':dict(calls.most_common(40)),
                'pretrained_networks_mentioned':dict(nets),'rules':rules,
                'solution_tasks':len(sol),'tasks':len(self.tasks)}

    def write(self,dest=DB_PATH):
        dest=Path(dest);dest.parent.mkdir(parents=True,exist_ok=True)
        tmp=dest.with_suffix('.tmp')
        if tmp.exists():tmp.unlink()
        db=sqlite3.connect(tmp)
        db.executescript('''
        CREATE TABLE metadata(key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE sources(id TEXT PRIMARY KEY, path TEXT NOT NULL, member TEXT NOT NULL, sha256 TEXT NOT NULL,
          role TEXT NOT NULL, trust TEXT NOT NULL, assessment TEXT, title TEXT, bytes INTEGER);
        CREATE TABLE tasks(id TEXT PRIMARY KEY, source_id TEXT NOT NULL REFERENCES sources(id), assessment TEXT NOT NULL,
          role TEXT NOT NULL, ord INTEGER NOT NULL, number TEXT, heading TEXT NOT NULL, instruction TEXT NOT NULL,
          code TEXT NOT NULL, given_code TEXT NOT NULL, defines TEXT NOT NULL, uses TEXT NOT NULL, apis TEXT NOT NULL);
        CREATE TABLE chunks(id TEXT PRIMARY KEY, source_id TEXT NOT NULL REFERENCES sources(id), kind TEXT NOT NULL,
          location TEXT NOT NULL, text TEXT NOT NULL, task_id TEXT REFERENCES tasks(id));
        CREATE TABLE datasets(id TEXT PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL, source_id TEXT,
          container TEXT NOT NULL, detail TEXT NOT NULL);
        CREATE TABLE nodes(id TEXT PRIMARY KEY, kind TEXT NOT NULL, name TEXT NOT NULL);
        CREATE TABLE edges(subject TEXT NOT NULL, predicate TEXT NOT NULL, object TEXT NOT NULL, source_id TEXT NOT NULL,
          status TEXT NOT NULL CHECK(status IN ('extracted','heuristic')), evidence TEXT NOT NULL,
          PRIMARY KEY(subject,predicate,object,source_id));
        CREATE INDEX edge_subject ON edges(subject); CREATE INDEX edge_object ON edges(object);
        CREATE INDEX task_assessment ON tasks(assessment,ord);
        CREATE VIRTUAL TABLE chunk_search USING fts5(location, text, content='chunks', tokenize='trigram');
        ''')
        db.executemany('INSERT INTO sources VALUES (?,?,?,?,?,?,?,?,?)',[(s['id'],s['path'],s['member'],s['sha256'],s['role'],s['trust'],s['assessment'],s['title'],s['bytes']) for s in self.sources])
        db.executemany('INSERT INTO tasks VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)',[(t['id'],t['source_id'],t['assessment'],t['role'],t['ord'],t['number'],t['heading'],t['instruction'],t['code'],t['given_code'],
            json.dumps(t['defines']),json.dumps(t.get('uses',[])),json.dumps(t.get('apis',[]))) for t in self.tasks])
        db.executemany('INSERT INTO chunks VALUES (?,?,?,?,?,?)',[(c['id'],c['source_id'],c['kind'],c['location'],c['text'],c['task_id']) for c in self.chunks])
        db.execute("INSERT INTO chunk_search(chunk_search) VALUES('rebuild')")
        db.executemany('INSERT OR REPLACE INTO datasets VALUES (?,?,?,?,?,?)',[(d['id'],d['name'],d['kind'],d['source_id'],d['container'],json.dumps(d['detail'],ensure_ascii=False)) for d in self.datasets])
        db.executemany('INSERT INTO nodes VALUES (?,?,?)',[(k,v[0],v[1]) for k,v in self.nodes.items()])
        db.executemany('INSERT OR IGNORE INTO edges VALUES (?,?,?,?,?,?)',sorted(self.edges))
        profile=self.profile()
        db.executemany('INSERT INTO metadata VALUES (?,?)',[('schema',SCHEMA_VERSION),('profile',json.dumps(profile,ensure_ascii=False)),
            ('roots',json.dumps([str(r) for r in self.roots]+[str(f) for f in self.extra],ensure_ascii=False))])
        db.commit()
        report={'sources':len(self.sources),'tasks':len(self.tasks),'solution_tasks':profile['solution_tasks'],'chunks':len(self.chunks),
                'datasets':len(self.datasets),'nodes':len(self.nodes),'edges':len(self.edges),
                'roles':dict(Counter(s['role'] for s in self.sources)),'chunk_kinds':dict(Counter(c['kind'] for c in self.chunks)),
                'edge_predicates':dict(Counter(e[1] for e in self.edges)),'workflow':profile['workflow'],'rules':len(profile['rules'])}
        db.execute("INSERT INTO metadata VALUES ('build_report',?)",(json.dumps(report,ensure_ascii=False),))
        db.commit();db.close()
        tmp.replace(dest)
        return report

# ---------------------------------------------------------------- 검색

def search_tokens(text):
    out=[]
    for m in re.finditer(r'[A-Za-z_][A-Za-z_0-9]*|\d+(?:\.\d+)?|[가-힣]+',text):
        w=m[0]
        if re.match(r'[가-힣]',w):
            out+= [w[i:i+2] for i in range(len(w)-1)] or [w]
        else:
            low=w.lower();out.append(low)
            parts=[p.lower() for p in re.findall(r'[A-Z]?[a-z]+|[A-Z]+(?![a-z])|\d+',w)]
            if len(parts)>1:out+=parts
    return out

class BM25:
    def __init__(self,docs):
        self.terms=[Counter(search_tokens(d)) for d in docs];self.len=[sum(t.values()) for t in self.terms]
        self.avg=sum(self.len)/max(1,len(self.len));self.df=Counter(w for t in self.terms for w in t);self.n=len(docs)
    def scores(self,query):
        q=set(search_tokens(query));out=[]
        for t,l in zip(self.terms,self.len):
            s=0.0
            for w in q:
                f=t.get(w)
                if f:
                    idf=math.log(1+(self.n-self.df[w]+.5)/(self.df[w]+.5))
                    s+=idf*f*2.2/(f+1.2*(.25+.75*l/max(self.avg,1)))
            out.append(s)
        return out

def compact(code,limit=900):
    lines=[l.rstrip() for l in code.splitlines() if l.strip()]
    text='\n'.join(lines)
    return text if len(text)<=limit else text[:limit].rsplit('\n',1)[0]+'\n% ...'

class CourseKnowledge:
    """읽기 전용 강의 DB 검색. 구축 결과가 없으면 빈 결과를 돌려준다."""
    def __init__(self,path=DB_PATH,allow_solutions=True):
        self.allow_solutions=allow_solutions
        self.path=Path(path);self.ok=self.path.is_file()
        if not self.ok:self.profile={'rules':[],'workflow':'unknown'};return
        uri=self.path.resolve().as_uri()+'?mode=ro'
        with sqlite3.connect(uri,uri=True) as db:
            db.row_factory=sqlite3.Row
            meta=dict(db.execute('SELECT key,value FROM metadata'))
            if meta.get('schema')!=SCHEMA_VERSION:raise ValueError('강의 DB 스키마 불일치: course-build를 다시 실행하세요.')
            self.profile=json.loads(meta['profile'])
            self.sources={r['id']:dict(r) for r in db.execute('SELECT * FROM sources')}
            self.tasks=[dict(r) for r in db.execute('SELECT * FROM tasks ORDER BY assessment,role,ord')]
            for t in self.tasks:
                for k in ('defines','uses','apis'):t[k]=json.loads(t[k])
            self.chunks=[dict(r) for r in db.execute("SELECT * FROM chunks WHERE kind IN ('summary','transcript','material_pdf')")]
            self.datasets={r['name']:dict(r,detail=json.loads(r['detail'])) for r in db.execute('SELECT * FROM datasets')}
            self.assessment_datasets=defaultdict(list)
            for r in db.execute("SELECT subject,object FROM edges WHERE predicate='uses_dataset'"):
                self.assessment_datasets[r['subject'].split(':',1)[1]].append(r['object'].split(':',1)[1])
        if not self.allow_solutions:
            # Runtime retrieval contains problem descriptions only. Corrected
            # answer keys and student answers are never used as model examples.
            self.tasks=[dict(t,code='',given_code='',defines=[],uses=[],apis=[]) for t in self.tasks
                        if t['role'] in ('assignment_problem','exam_problem','course_material')]
            self.chunks=[]
            self.profile=dict(self.profile,rules=[])
        self.task_index=BM25([f"{t['heading']}\n{t['instruction']}\n{t['given_code']}" for t in self.tasks])
        self.code_index=BM25([t['code'] for t in self.tasks])
        self.chunk_index=BM25([c['text'] for c in self.chunks])

    def rules(self):return [r['rule'] for r in self.profile.get('rules',[])]

    @staticmethod
    def excluded(task,exclude):
        """평가용 제외: 'assessment 키'는 과제 전체, 'task:<id>'는 그 문항의 풀이 코드만 숨긴다."""
        return task['assessment'] in exclude or task['assessment'].split('/')[-1] in exclude

    def view(self,task,exclude):
        if 'task:'+task['id'] in exclude:return dict(task,code='',apis=[])
        return task

    def match_task(self,query,exclude=()):
        if not self.ok or not self.tasks:return None,0.0,[]
        a=self.task_index.scores(query);b=self.code_index.scores(query)
        hidden={i for i,t in enumerate(self.tasks) if 'task:'+t['id'] in exclude}
        scored=sorted(((x+(0 if i in hidden else .35*y),i) for i,(x,y) in enumerate(zip(a,b)) if not self.excluded(self.tasks[i],exclude)),reverse=True)
        if not scored or scored[0][0]<=0:return None,0.0,scored
        best=self.view(self.tasks[scored[0][1]],exclude)
        q=set(search_tokens(query));inst=set(search_tokens(best['heading']+' '+best['instruction']))
        coverage=len(q&inst)/max(1,len(inst))
        return best,coverage,scored

    def workspace(self,task):
        """같은 과제에서 앞 섹션이 만든 변수, 템플릿이 요구하는 이름, 데이터셋 정보."""
        rows=[t for t in self.tasks if t['assessment']==task['assessment'] and t['source_id']==task['source_id'] and t['ord']<task['ord']]
        lines=[]
        defined={}
        exported=[]
        intro=next((t for t in rows if t['ord']==0 and not t['number'] and t['instruction'] and not t['code']),None)
        if intro:lines.append('Assignment description: '+re.sub(r'\s+',' ',intro['instruction'])[:300])
        for t in rows:
            for v in t['defines']:
                line=defining_line(t['code'] or t['given_code'],v)
                if line:defined[v]=line
            if re.search(r'deep network designer',t['heading']+' '+t['instruction'],re.I):
                exported+=re.findall(r"""(?:name|named|save[d]?)[^'"\n]{0,30}['"](\w+)['"]""",t['instruction'],re.I)
        if exported:
            lines.append('Network already exported to the workspace from Deep Network Designer: '+', '.join(dict.fromkeys(exported))+' (use it as the network argument; it is not a trained network yet).')
        if defined:
            shown=list(dict.fromkeys(l.rstrip(';') for l in defined.values()))[-12:]
            lines.append('Variables already created by earlier sections: '+'; '.join(shown))
            lines.append('Use exactly these existing names when this section needs them: '+', '.join(list(defined)[-16:]))
        given='\n'.join(t['given_code'] or (t['code'] if t['role'] in ('assignment_problem','exam_problem') else '') for t in self.tasks if t['assessment']==task['assessment'])
        if given.strip():
            required=[u for u in used_identifiers(given) if u not in assigned_names(given) and not re.search(rf'\b{u}\s*\(',given)
                      and u not in ('end',) and len(u)>2]
            if required:lines.append('Given template code uses these names, so the code must create them with exactly these names: '+', '.join(required[:10]))
        for name in dict.fromkeys(self.assessment_datasets.get(task['assessment'],[])):
            ds=self.datasets.get(name)
            if not ds:continue
            d=ds['detail'];line=''
            if ds['kind']=='mat' and d.get('variables'):
                vs=', '.join(f"{v['name']} ({v['class']}{' '+'x'.join(map(str,v['size'])) if v.get('size') else ''})" for v in d['variables'][:8])
                line=f'{name} contains: {vs}'
            elif ds['kind']=='image_folders':
                cls=d.get('classes',{})
                line=f"Image folder {d.get('folder',name)}: {len(cls)} class subfolders ({', '.join(list(cls)[:12])}), {d.get('images')} images"
            if line and line not in lines:lines.append(line)
        return lines

    def retrieve(self,query,budget=2400,exclude=()):
        """반환: (근거 목록, 관련 API 이름). 예산은 문자 수."""
        if not self.ok:return [],[]
        evidence=[];apis=[];used=0
        def add(kind,sid,location,text,score):
            nonlocal used
            if used+len(text)>budget:return False
            evidence.append({'source_id':'course:'+sid,'chunk_id':f'course:{kind}:{location}','location':location,'text':text,
                             'kind':kind,'score':round(score,3),'release':None,'graph_evidence':[]});used+=len(text);return True
        best,coverage,scored=self.match_task(query,exclude)
        trust_label={'student_submission':'student submission (worked, not an official key)',
                     'unverified_solution':'past-exam solution (may be wrong)','problem_template':'problem only (no solution)',
                     'reference':'course material'}
        def task_card(t,score,prefix):
            src=self.sources[t['source_id']]
            head=f"[{prefix}] {t['assessment']} :: {t['heading']}\nInstruction: {t['instruction'][:500]}"
            body=(f"\nReference code ({trust_label.get(src['trust'],src['trust'])}):\n{compact(t['code'])}" if t['code']
                  else ('' if t['given_code'] else '\nNo reference code (done in an app, or unsolved).'))
            if t['given_code'] and t['given_code']!=t['code']:body+=f"\nGiven template code:\n{compact(t['given_code'],400)}"
            return add('course_task',t['source_id'],f"{t['assessment']} {t['number'] or t['ord']}",head+body,score)
        same=best is not None and coverage>=.5
        if best is not None:
            if same and self.allow_solutions:
                # 앞 섹션이 만든 변수 이름이 가장 중요한 근거이므로 맨 앞에 둔다.
                ws=self.workspace(best)
                if ws:add('course_workspace',best['source_id'],f"{best['assessment']} workspace",'[course workspace for this live script]\n'+'\n'.join(ws),scored[0][0])
            task_card(best,scored[0][0],'matched course task' if same else 'similar course task')
            apis+=best['apis']
            if not best['code'] or not same:
                # 같은 과제 해답이 없으면 다른 과제의 같은 유형 해답 코드를 예시로 준다.
                base=best['assessment'].split('/')[-1]
                for s,i in scored[1:40]:
                    t=self.view(self.tasks[i],exclude)
                    if t['code'] and t['assessment'].split('/')[-1]!=base and s>scored[0][0]*.2:
                        if task_card(t,s,'similar solved task from another assignment/exam'):apis+=t['apis'];break
        if not apis:
            # 표시하지 않더라도 가장 비슷한 풀이들이 쓰는 API로 R2026a 구문을 찾게 한다(Task-uses_api 관계).
            for s,i in scored[:8]:
                t=self.view(self.tasks[i],exclude)
                if t['code']:apis+=t['apis']
                if len(set(apis))>=6:break
        if self.chunks and budget-used>300:
            cs=self.chunk_index.scores(query)
            ranked=sorted(((s,i) for i,s in enumerate(cs) if s>0),reverse=True)
            summaries=[(s,i) for s,i in ranked if self.chunks[i]['kind']=='summary']
            for s,i in summaries[:1]:
                c=self.chunks[i];add('course_summary',c['source_id'],c['location'],'[course study notes]\n'+c['text'][:900],s)
            if not same:
                for s,i in [(s,i) for s,i in ranked if self.chunks[i]['kind']=='transcript'][:1]:
                    c=self.chunks[i]
                    if budget-used>700:add('course_transcript',c['source_id'],c['location'],'[lecture transcript, speech-to-text, may contain recognition errors]\n'+c['text'][:600],s)
        return evidence,list(dict.fromkeys(apis))

@lru_cache(maxsize=2)
def default_course(allow_solutions=False):
    return CourseKnowledge(allow_solutions=allow_solutions)

# ---------------------------------------------------------------- CLI

def configured_sources():
    """config.json의 course_roots/course_extra_files(에이전트 폴더 기준 상대경로 허용)."""
    try:
        from .config import load_config
        cfg=load_config()
    except (OSError,ValueError):cfg={}
    roots=[str((ROOT/r).resolve()) for r in cfg.get('course_roots',['../인공지능'])]
    extra=[str((ROOT/f).resolve()) for f in cfg.get('course_extra_files',[]) if (ROOT/f).is_file()]
    return roots,extra

def main(argv=None):
    import argparse
    if hasattr(sys.stdout,'reconfigure'):sys.stdout.reconfigure(encoding='utf-8')
    p=argparse.ArgumentParser(description='강의 자료 통합 DB 구축/조회 (읽기 전용 반입, 다운로드 없음)')
    sub=p.add_subparsers(dest='cmd',required=True)
    b=sub.add_parser('build');b.add_argument('--root',action='append',default=None);b.add_argument('--extra',action='append',default=[])
    b.add_argument('--db',default=str(DB_PATH))
    q=sub.add_parser('query');q.add_argument('text');q.add_argument('--budget',type=int,default=2400);q.add_argument('--db',default=str(DB_PATH))
    s=sub.add_parser('search');s.add_argument('text');s.add_argument('--db',default=str(DB_PATH))
    args=p.parse_args(argv)
    if args.cmd=='build':
        roots,extra=configured_sources()
        roots=args.root or roots;extra=args.extra or extra
        missing=[r for r in roots if not Path(r).is_dir()]
        if missing:raise SystemExit(f'강의 자료 폴더 없음: {missing} (config.json course_roots 확인)')
        report=Builder(roots,extra).run().write(args.db)
        (ROOT/'reports').mkdir(exist_ok=True)
        (ROOT/'reports/course_db_report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps(report,ensure_ascii=False,indent=2));return 0
    if args.cmd=='query':
        ev,apis=CourseKnowledge(args.db).retrieve(args.text,args.budget)
        print(json.dumps({'apis':apis,'evidence':ev},ensure_ascii=False,indent=2));return 0
    uri=Path(args.db).resolve().as_uri()+'?mode=ro'
    with sqlite3.connect(uri,uri=True) as db:
        for row in db.execute("SELECT c.location,snippet(chunk_search,1,'[',']','…',12) FROM chunk_search JOIN chunks c ON c.rowid=chunk_search.rowid WHERE chunk_search MATCH ? ORDER BY rank LIMIT 10",('"'+args.text.replace('"','')+'"',)):
            print(row[0],'|',row[1])
    return 0

if __name__=='__main__':raise SystemExit(main())
