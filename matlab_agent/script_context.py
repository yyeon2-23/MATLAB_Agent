"""단축키를 누른 MATLAB 스크립트(.m/.mlx)를 찾아 폴더 구조와 같은 파일의 앞선 답안을 문맥으로 만든다.

활성 파일: MATLAB이 실행 중 갱신하는 matlab.mlsettings(zip)의 열린 문서 목록·마지막 선택 탭·최근 파일 중
  선택 내용이 실제로 들어 있는 파일을 고른다. 없으면 마지막 선택 탭. MATLAB 쪽 설정·엔진 연결이 필요 없다.
폴더 구조: 스크립트 폴더를 깊이·개수 제한으로 훑어 데이터 폴더(클래스 하위 폴더·장수·확장자), .mat 변수(헤더만),
  CSV 머리글을 요약한다. 선택에 나온 이름('Lucy')과 같은 폴더/파일은 상대 경로를 따로 알려준다.
기억: 같은 파일에서 만든 답안을 선택의 % 주석(소문제) 단위 블록으로 보관한다. 프로세스 메모리만, 디스크 기록 없음.
  고른 소문제 주석이 모두 기억에 있으면 모델을 부르지 않고 그 블록을 돌려준다.
"""
import json,os,re,threading,time,zipfile
from collections import Counter
from dataclasses import dataclass,field
from pathlib import Path
from .config import ROOT

IMAGE_EXT={'.jpg','.jpeg','.png','.bmp','.tif','.tiff','.gif'}
DATA_EXT=IMAGE_EXT|{'.mat','.csv','.txt','.xlsx','.xls','.json','.wav','.mp3','.mp4','.avi','.zip','.m','.mlx','.slx','.pdf'}
SKIP_DIRS={'.git','.venv','venv','__pycache__','node_modules','.runtime','slprj','.ipynb_checkpoints','.pytest_cache','resources'}
SCRIPT_EXT=('.m','.mlx')

# ---------------------------------------------------------------- 활성 파일

def settings_path(config):
    if config.get('matlab_settings_path'):return Path(config['matlab_settings_path'])
    return Path(os.environ.get('APPDATA',''))/'MathWorks'/'MATLAB'/config.get('matlab_release','R2026a')/'matlab.mlsettings'

def _value(z,name,key):
    data=json.loads(z.read(name).decode('utf-8'))
    for s in data.get('settings',[]):
        if s.get('name')==key and s.get('hasValue'):
            v=json.loads(s['value'])
            return json.loads(v) if isinstance(v,str) and v[:1] in '{[' else v
    return None

_state={'key':None,'value':{'active':None,'open':[],'recent':[]}}
_state_lock=threading.Lock()

def editor_state(path):
    """{'active': 마지막 선택 편집기 파일, 'open': 열린 파일, 'recent': 최근 파일}. 읽기 실패 시 마지막 정상값."""
    try:st=Path(path).stat()
    except OSError:return _state['value']
    key=(str(path),st.st_mtime_ns,st.st_size)
    with _state_lock:
        if _state['key']==key:return _state['value']
        try:
            with zipfile.ZipFile(path) as z:
                base='fsroot/settingstree/matlab/'
                docs=_value(z,base+'desktop/settings.json','Documents') or {}
                layout=_value(z,base+'desktop/settings.json','LayoutState') or {}
                try:recent=(_value(z,base+'editor/settings.json','RecentFileList') or {}).get('mwdata',[])
                except KeyError:recent=[]
        except (OSError,zipfile.BadZipFile,KeyError,ValueError,AttributeError):return _state['value']
        opened=[]
        for d in docs.get('documents',[]) if isinstance(docs,dict) else []:
            p=(((d.get('state') or {}).get('File') or {}).get('fileInfo') or {}).get('path')
            if d.get('documentType')=='editorFile' and p:opened.append(p)
        dl=layout.get('documentLayout',{}) if isinstance(layout,dict) else {}
        active=dl.get('lastSelectedDocumentId')
        if not active:
            showing=[t.get('showingChildId','') for t in dl.get('tileOccupancy',[])]
            active=next((s.split('_',1)[1] for s in showing if s.startswith('editorFile_')),None)
        value={'active':active,'open':opened,'recent':[r for r in recent if isinstance(r,str)]}
        _state.update(key=key,value=value)
        return value

# ---------------------------------------------------------------- 스크립트 줄

def norm(line):
    s=re.sub(r'\s*%\[output:[^\]]*\]','',line).replace('`','')
    return re.sub(r'\s+',' ',s).strip().lstrip('#').strip()

def is_comment(line):
    s=line.strip()
    return s.startswith('%') and not s.startswith(('%%','%['))

@dataclass
class Script:
    path:Path
    lines:list  # (kind, text): heading/text/code/section
    normed:list=field(default_factory=list)
    def __post_init__(self):self.normed=[norm(t) for _,t in self.lines]

def parse_m(text):
    rows=[]
    for line in text.split('%[appendix]')[0].splitlines():
        s=line.strip()
        if s.startswith('%[text]'):
            body=s[len('%[text]'):].strip()
            rows.append(('heading' if body.startswith('#') else 'text',body))
        elif s.startswith('%[output'):continue
        elif s.startswith('%%'):rows.append(('section',''))
        else:rows.append(('code',re.sub(r'\s*%\[output:[^\]]*\]','',line).rstrip()))
    return rows

def parse_mlx(data):
    from .course import mlx_paragraphs
    rows=[]
    for style,text in mlx_paragraphs(data):
        if style=='code':rows+=[('code',l.rstrip()) for l in text.split('\n')]
        else:rows.append(('heading' if style in ('heading','title') else 'text',text))
    return rows

_scripts={}
_scripts_lock=threading.Lock()

def load_script(path):
    path=Path(path)
    try:st=path.stat()
    except OSError:return None
    key=(st.st_mtime_ns,st.st_size)
    with _scripts_lock:
        hit=_scripts.get(str(path))
        if hit and hit[0]==key:return hit[1]
    try:
        if path.suffix.lower()=='.mlx':rows=parse_mlx(path.read_bytes())
        else:rows=parse_m(path.read_text(encoding='utf-8-sig',errors='replace'))
    except (OSError,zipfile.BadZipFile,KeyError,ValueError):return None
    script=Script(path,rows)
    with _scripts_lock:
        _scripts[str(path)]=(key,script)
        while len(_scripts)>16:_scripts.pop(next(iter(_scripts)))
    return script

def locate(selection,script):
    """선택 줄이 파일에 순서대로 나타나는 비율과 (시작, 끝) 줄 번호. 긴 줄은 부분 선택도 허용."""
    sel=[n for n in (norm(l) for l in selection.splitlines()) if n]
    if not sel or script is None:return 0.0,None
    best=(0.0,None)
    starts=[i for i,f in enumerate(script.normed) if f==sel[0] or (len(sel[0])>=12 and sel[0] in f)][:20] or [0]
    for start in starts:
        p=start;hit=[]
        for s in sel:
            for i in range(p,len(script.normed)):
                f=script.normed[i]
                if f==s or (len(s)>=12 and s in f):hit.append(i);p=i+1;break
        score=len(hit)/len(sel)
        if score>best[0]:best=(score,(hit[0],hit[-1]))
        if score==1:break
    return best

# ---------------------------------------------------------------- 폴더 구조

@dataclass
class Node:
    name:str
    rel:str
    dirs:list=field(default_factory=list)
    files:list=field(default_factory=list)  # (name, size)
    total:int=0  # 하위 전체 파일 수
    exts:Counter=field(default_factory=Counter)
    truncated:bool=False

def _skip(entry):
    if entry.name.startswith('.') or entry.name.lower() in SKIP_DIRS:return True
    try:
        p=Path(entry.path).resolve()
        return p==ROOT or (p/'pyvenv.cfg').exists()
    except OSError:return True

def scan(root,max_depth=4,max_entries=30000):
    budget=[max_entries]
    def walk(path,rel,depth):
        node=Node(Path(path).name,rel)
        try:entries=sorted(os.scandir(path),key=lambda e:e.name.lower())
        except OSError:return node
        for e in entries:
            if budget[0]<=0:node.truncated=True;break
            budget[0]-=1
            try:
                if e.is_dir(follow_symlinks=False):
                    if _skip(e):continue
                    if depth<max_depth:
                        child=walk(e.path,f'{rel}/{e.name}' if rel else e.name,depth+1)
                        node.dirs.append(child);node.total+=child.total;node.exts.update(child.exts)
                    else:node.dirs.append(Node(e.name,f'{rel}/{e.name}',truncated=True))
                elif e.is_file(follow_symlinks=False):
                    ext=os.path.splitext(e.name)[1].lower()
                    node.files.append((e.name,e.stat().st_size));node.total+=1;node.exts[ext or '(none)']+=1
            except OSError:continue
        return node
    return walk(str(root),'',0)

_trees={}
_trees_lock=threading.Lock()

def tree(root,ttl=20.0):
    """폴더 스캔 결과를 짧게 캐시한다(단축키 직전 미리 읽기와 실제 요청이 같은 결과를 공유)."""
    key=str(Path(root).resolve())
    with _trees_lock:
        hit=_trees.get(key)
        if hit and time.monotonic()-hit[0]<ttl:return hit[1]
    node=scan(root)
    with _trees_lock:
        _trees[key]=(time.monotonic(),node)
        while len(_trees)>8:_trees.pop(next(iter(_trees)))
    return node

def _exts(counter,limit=4):
    return ', '.join(f'{n} {e}' for e,n in counter.most_common(limit))

def is_image_dataset(node):
    """하위 폴더마다 이미지만 있는 폴더(폴더 이름 = 레이블)."""
    return len(node.dirs)>=2 and all(d.files and not d.dirs and all(os.path.splitext(f)[1].lower() in IMAGE_EXT for f,_ in d.files) for d in node.dirs)

_mats={}

def mat_summary(path):
    try:st=path.stat()
    except OSError:return ''
    key=(str(path),st.st_mtime_ns)
    if key not in _mats:
        from .course import mat_variables
        try:
            with path.open('rb') as f:vs=mat_variables(f) or []
        except OSError:vs=[]
        _mats[key]=', '.join(f"{v['name']} ({v['class']}{' '+'x'.join(map(str,v['size'])) if v.get('size') else ''})" for v in vs if v['name'])[:160]
    return _mats[key]

def csv_header(path):
    try:
        with path.open('r',encoding='utf-8-sig',errors='replace') as f:return f.readline().strip()[:120]
    except OSError:return ''

def render_tree(root,node,script_name='',limit=900):
    out=[]
    def file_line(rel_dir,name,size,indent):
        ext=os.path.splitext(name)[1].lower();note=''
        if name==script_name:note=' (this script)'
        elif ext=='.mat':
            s=mat_summary(Path(root)/rel_dir/name);note=f' vars: {s}' if s else ''
        elif ext=='.csv':
            h=csv_header(Path(root)/rel_dir/name);note=f' header: {h}' if h else ''
        out.append(f'{indent}{name}{note}')
    def walk(n,depth):
        indent='  '*depth
        if depth:
            if is_image_dataset(n):
                classes=', '.join(f'{d.name}({len(d.files)})' for d in n.dirs[:16])+(f', +{len(n.dirs)-16} more' if len(n.dirs)>16 else '')
                out.append(f'{indent}{n.name}/ image dataset, label = subfolder name: {len(n.dirs)} classes, {n.total} images ({_exts(n.exts,2)}): {classes}')
                return
            out.append(f'{indent}{n.name}/ ({n.total} files'+(f': {_exts(n.exts)}' if n.total else '')+(', not fully scanned' if n.truncated else '')+')')
            if depth>=2 or n.total>400:
                # 깊은 폴더·큰 자료 묶음(강의 폴더 등)은 개수와 하위 폴더 이름만. 단, 이미지 데이터셋은 깊이와 무관하게 보인다.
                if n.dirs and depth<3:out.append(indent+'  subfolders: '+', '.join(d.name for d in n.dirs[:10])+(' ...' if len(n.dirs)>10 else ''))
                for d in n.dirs:
                    if depth<3 and is_image_dataset(d):walk(d,depth+1)
                return
        files=[f for f in n.files if os.path.splitext(f[0])[1].lower() in DATA_EXT]
        if depth and len(n.files)>6:
            # 하위 폴더에서는 문서·압축·전사 대신 코드가 바로 읽을 데이터 파일만 이름을 보인다.
            files=[f for f in files if os.path.splitext(f[0])[1].lower() not in ('.pdf','.zip','.txt')]
        images=[f for f in files if os.path.splitext(f[0])[1].lower() in IMAGE_EXT]
        if len(images)>8:
            # 이미지가 많은 폴더는 이름 몇 개만 보인다.
            files=[f for f in files if f not in images]
            out.append(f'{indent}  {len(images)} images ({_exts(Counter(os.path.splitext(f)[1].lower() for f,_ in images),2)}), e.g. '+', '.join(f for f,_ in images[:3]))
        shown=14 if not depth else 6
        for name,size in files[:shown]:file_line(n.rel,name,size,indent+('  ' if depth else ''))
        if len(files)>shown:out.append(f'{indent}  ... +{len(files)-shown} more files')
        for d in n.dirs:walk(d,depth+1)
    walk(node,0)
    text='\n'.join(out)
    return text if len(text)<=limit else text[:limit].rsplit('\n',1)[0]+'\n  ...'

def mentioned(selection,node,limit=5):
    """선택에 나온 이름과 같은 폴더/파일(대소문자 무시)의 스크립트 기준 상대 경로."""
    index={}
    def walk(n):
        for d in n.dirs:
            index.setdefault(d.name.lower(),[]).append(('dir',d));walk(d)
        for f,_ in n.files:
            index.setdefault(f.lower(),[]).append(('file',n.rel+'/'+f if n.rel else f))
            index.setdefault(os.path.splitext(f)[0].lower(),[]).append(('file',n.rel+'/'+f if n.rel else f))
    walk(node)
    words=re.findall(r'''["']([^"'\n]{2,60})["']''',selection)+re.findall(r'[A-Za-z][\w.-]{2,}',selection)
    out=[]
    for w in dict.fromkeys(words):
        for kind,item in index.get(w.lower(),[])[:2]:
            if kind=='dir':line=f"'{w}' -> folder {item.rel}/ ({item.total} files"+(f': {_exts(item.exts,2)}' if item.total else '')+')'
            else:line=f"'{w}' -> file {item}"
            if line not in out:out.append(line)
        if len(out)>=limit:break
    return out

# ---------------------------------------------------------------- 문맥

@dataclass
class ScriptContext:
    path:Path
    script:Script
    span:tuple|None
    score:float
    tree_text:str=''
    mentions:list=field(default_factory=list)
    workspace:dict|None=None

    def section_text(self,limit=600):
        """선택이 속한 대문제(가장 가까운 제목부터 선택 직전까지)의 지시문. 코드 줄은 뺀다."""
        if self.span is None:return ''
        rows=self.script.lines;i=self.span[0]-1;out=[]
        while i>=0:
            kind,text=rows[i]
            if kind in ('heading','text') and text.strip():out.append(text.strip())
            if kind=='heading':break
            i-=1
        text='\n'.join(reversed(out))
        return text if len(text)<=limit else text[-limit:]

    def saved_code_before(self):
        """이 파일에 이미 저장된(사용자가 붙여넣고 저장한) 선택 위쪽 실행 코드."""
        if self.span is None:return []
        return [t for k,t in self.script.lines[:self.span[0]] if k=='code' and t.strip() and not t.strip().startswith('%')]

    def render(self,memory=None,compact=False,limit=2200):
        parts=[f'Script: {self.path.name}; script folder: {self.path.parent}. Actual MATLAB current folder and existing variables are in current_workspace when available.']
        section=self.section_text(300 if compact else 600)
        if section:parts.append('Section around the selection (the larger problem this sub-problem belongs to):\n'+section)
        if self.tree_text:parts.append('Files and folders next to the script:\n'+(self.tree_text[:450].rsplit('\n',1)[0] if compact else self.tree_text))
        if self.mentions:parts.append('Names in the selection found on disk: '+'; '.join(self.mentions))
        prior=(memory or ScriptMemory()).previous(self)
        if prior['code']:
            code=prior['code'] if not compact else prior['assignments']
            parts.append('Code already written above this selection in the same script (execution unverified; current_workspace reports actual existing variables):\n'+code)
        text='\n\n'.join(parts)
        return text if len(text)<=limit else text[:limit].rsplit('\n',1)[0]

class ScriptLocator:
    """단축키 시점의 활성 스크립트를 찾는다. prefetch는 복사 대기 중에 캐시를 데운다."""
    def __init__(self,config):
        self.config=config;self.settings=settings_path(config)

    def candidates(self):
        st=editor_state(self.settings)
        paths=[st['active']]+st['open']+st['recent'][:6]
        out=[]
        for p in paths:
            if p and p.lower().endswith(SCRIPT_EXT) and p not in out and Path(p).is_file():out.append(p)
        return out,st['active']

    def prefetch(self):
        try:
            paths,active=self.candidates()
            for p in paths[:4]:load_script(p)
            if active and Path(active).is_file():tree(Path(active).parent)
        except Exception:pass  # 미리 읽기는 최적화일 뿐이다

    def resolve(self,selection):
        paths,active=self.candidates()
        best=(0.0,None,None,None)
        for p in paths:
            s=load_script(p)
            score,span=locate(selection,s)
            if score>best[0]:best=(score,p,s,span)
            if score==1:break
        score,path,script,span=best
        if score<.6:
            if not active or not Path(active).is_file():return None
            path=active;script=load_script(active);span=None
            if script is None:return None
        return build_context(path,script,span,score,selection)

def build_context(path,script,span,score,selection):
    path=Path(path)
    node=tree(path.parent)
    return ScriptContext(path,script,span,score,render_tree(path.parent,node,path.name),mentioned(selection,node))

def context_for_file(path,selection):
    """CLI/테스트용: 파일을 직접 지정한다."""
    script=load_script(path)
    if script is None:return None
    score,span=locate(selection,script)
    return build_context(path,script,span if score>=.6 else None,score,selection)

# ---------------------------------------------------------------- 기억

def selection_comments(selection):
    return [(norm(l),l.strip()) for l in selection.splitlines() if is_comment(l) and norm(l).strip('%').strip()]

def looks_like_code(line):
    return bool(re.search(r'[=;]\s*|\w\s*\(.*\)\s*;?\s*$',line)) and not is_comment(line)

class ScriptMemory:
    """파일별 소문제 답안 블록. 키 = 정규화한 % 주석 줄."""
    def __init__(self):self.files={};self.lock=threading.Lock()

    def entry(self,path):
        return self.files.setdefault(os.path.normcase(str(path)),{'blocks':{},'answers':[],'last':''})

    def context_entry(self,ctx):
        entry=self.entry(ctx.path)
        workspace=getattr(ctx,'workspace',None)
        if workspace:
            identity=[workspace['pid'],workspace.get('current_folder','')]
            if entry.get('workspace_identity')!=identity:
                entry.clear()
                entry.update(blocks={},answers=[],last='',workspace_identity=identity)
        return entry

    def has_live(self,path):
        """Seen in this app session, even if its code has since been edited."""
        with self.lock:
            return self.files.get(os.path.normcase(str(path)),{}).get('survey') is not None

    def prepare_live(self,ctx):
        """Cache the complete inventory by file and live content, not basename."""
        with self.lock:
            entry=self.context_entry(ctx)
            old=entry.get('survey')
            if old and old.fingerprint==ctx.survey.fingerprint:
                ctx.survey=old
                return True
            entry.update(survey=ctx.survey,blocks={},answers=[],last='')
            return False

    def lookup(self,ctx,selection):
        """선택의 소문제 주석이 모두 기억에 있으면 조합한 코드. 같은 선택을 연달아 요청하면 재생성(None)."""
        with self.lock:
            e=self.context_entry(ctx);key=norm(selection);retry=e['last']==key;e['last']=key
            if retry:return None
            comments=selection_comments(selection)
            if not comments or any(looks_like_code(l) for l in selection.splitlines() if l.strip()):return None
            blocks=[e['blocks'].get(n) for n,_ in comments]
            if any(b is None or not b['code'].strip() for b in blocks):return None
            return '\n'.join(f"{raw}\n{b['code']}" for (_,raw),b in zip(comments,blocks))

    def remember(self,ctx,selection,code):
        comments=selection_comments(selection);keys={n for n,_ in comments}
        segments=[];current=None;pre=[]
        for line in code.splitlines():
            n=norm(line)
            if is_comment(line) and n in keys:
                current=[n,[]];segments.append(current)
            elif current is None:pre.append(line)
            else:current[1].append(line)
        if not segments and len(comments)==1:segments=[[comments[0][0],pre]];pre=[]
        if segments and pre:segments[0][1]=pre+segments[0][1]
        with self.lock:
            e=self.context_entry(ctx);e['last']=norm(selection)
            for n,lines in segments:
                body='\n'.join(lines).strip('\n')
                if body.strip():e['blocks'][n]={'code':body,'pos':self.position(ctx,n),'comment':next(r for k,r in comments if k==n)}
            if not segments:
                start=ctx.span[0] if ctx.span else None
                e['answers']=[a for a in e['answers'] if a['pos']!=start]+[{'pos':start,'code':code.strip()}]

    @staticmethod
    def position(ctx,key):
        try:return ctx.script.normed.index(key)
        except ValueError:return None

    def previous(self,ctx,limit=1100):
        """선택 위쪽에서 이미 만든 코드(파일에 저장된 코드 + 기억). 길면 대입문만, 그래도 길면 뒤쪽만."""
        start=ctx.span[0] if ctx.span else None
        with self.lock:
            e=self.context_entry(ctx)
            items=[(b['pos'],b['comment']+'\n'+b['code']) for b in e['blocks'].values()]+[(a['pos'],a['code']) for a in e['answers']]
        before=sorted(((p if p is not None else -1),c) for p,c in items if start is None or (p is not None and p<start))
        saved=ctx.saved_code_before();seen={l.strip() for l in saved}
        lines=list(saved)
        for _,c in before:
            for l in c.splitlines():
                if l.strip() and (l.strip() not in seen or is_comment(l)):lines.append(l);seen.add(l.strip())
        code='\n'.join(lines)
        from .course import assigned_names
        assigns=[l for l in lines if re.search(r'^\s*(\[[^\]]*\]|[A-Za-z]\w*(\([^)]*\))?)\s*=(?!=)',l)]
        assign_text='\n'.join(assigns)
        if len(assign_text)>limit//2:assign_text='\n'.join(assign_text[-(limit//2):].split('\n')[1:])
        if len(code)>limit:code=assign_text if len(assign_text)<=limit else '\n'.join(code[-limit:].split('\n')[1:])
        return {'code':code,'assignments':assign_text,'variables':assigned_names(code)}
