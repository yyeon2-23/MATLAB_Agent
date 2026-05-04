from pathlib import Path
import subprocess,tempfile,json,hashlib,threading,copy,re
from collections import OrderedDict
from .processes import hidden_process_options
from .cancellation import check_cancelled,communicate

# checkcode와 같은 Code Analyzer 엔진. MATLAB 전체 기동(6~12초) 대신 약 0.8초.
SYNTAX_IDS=('SYNER','PARSE','MLEXP','EOLERR','EOLPAR','STRIN','EOLBRK')
MLINT_LINE=re.compile(r'^L (\d+) \(C ([\d-]+)\): (\w+): (?:ML(\d): )?(.*)$')

def matlab_quote(path):return str(path).replace('\\','/').replace("'","''")

def mlint_path(exe):
    path=Path(exe).resolve().parent/'win64'/'mlint.exe'
    return path if path.is_file() else None

def is_syntax(row):
    rid=row.get('id','')
    # mlint -severity: ML3은 구문/파싱 오류(EOLPAR 괄호 누락, STRIN 문자열 미종료, ENDCT2 end 누락 등).
    # 강의 풀이·생성 코드 조사에서 경고는 ML0/ML1(NOPTS, NASGU 등)만 나왔다.
    if row.get('severity') is not None:return row['severity']>=3
    return rid in SYNTAX_IDS or rid.startswith('ENDCT') or 'parse error' in row.get('message','').lower() or '구문 분석 오류' in row.get('message','')

_cache=OrderedDict()
_cache_lock=threading.Lock()

def static_check(code,exe,timeout=90,cancel=None):
    check_cancelled(cancel)
    if not exe or not Path(exe).is_file():return {'status':'unavailable','errors':[],'notes':['MATLAB 실행 파일 없음']}
    path=Path(exe).resolve();stamp=path.stat()
    version=path.parent.parent/'VersionInfo.xml'
    version_stamp=version.stat().st_mtime_ns if version.is_file() else 0
    key=(hashlib.sha256(code.encode('utf-8')).hexdigest(),str(path),stamp.st_mtime_ns,stamp.st_size,version_stamp)
    with _cache_lock:
        if key in _cache:
            result=copy.deepcopy(_cache[key]);_cache.move_to_end(key)
            result['cache_hit']=True
            check_cancelled(cancel)
            return result
    result=_static_check(code,exe,timeout,cancel)
    check_cancelled(cancel)
    result['cache_hit']=False
    if result.get('status')=='passed':
        with _cache_lock:
            _cache[key]=copy.deepcopy(result)
            while len(_cache)>32:_cache.popitem(last=False)
    return result

def _static_check(code,exe,timeout=90,cancel=None):
    check_cancelled(cancel)
    if not exe or not Path(exe).is_file():return {'status':'unavailable','errors':[],'notes':['MATLAB 실행 파일 없음']}
    fast=mlint_path(exe)
    if fast is not None:
        result=_mlint_check(code,fast,cancel)
        if result is not None:return result
    return _batch_check(code,exe,timeout,cancel)

def _mlint_check(code,mlint,cancel=None):
    """설치된 mlint.exe로 직접 분석. 형식을 해석할 수 없으면 None을 반환해 MATLAB 경로로 넘긴다."""
    with tempfile.TemporaryDirectory(prefix='matlab_agent_') as tmp:
        f=Path(tmp)/'candidate.m';f.write_text(code,encoding='utf-8')
        try:
            p=subprocess.Popen([str(mlint),'-id','-severity',str(f)],stdout=subprocess.PIPE,stderr=subprocess.PIPE,**hidden_process_options())
            out,err=communicate(p,timeout=20,cancel=cancel)
        except subprocess.TimeoutExpired:return None
        text=((out or b'')+(err or b'')).decode('utf-8',errors='replace')
        rows=[]
        for line in text.splitlines():
            if not line.strip():continue
            m=MLINT_LINE.match(line.strip())
            if not m:return None
            rows.append({'line':int(m[1]),'column':m[2],'id':m[3],'severity':int(m[4]) if m[4] else None,'message':m[5]})
        if p.returncode:return None
        syntax=[r for r in rows if is_syntax(r)]
        return {'status':'passed' if not syntax else 'failed','errors':[f"L{r['line']}: {r['id']}: {r['message']}" for r in syntax],
                'issues':rows,'execution_tested':False,'analyzer':'mlint'}

def _batch_check(code,exe,timeout=90,cancel=None):
    check_cancelled(cancel)
    # checkcode가 파일을 요구하므로 임시 파일을 사용하고 종료 시 삭제합니다. 코드를 실행하지 않습니다.
    with tempfile.TemporaryDirectory(prefix='matlab_agent_') as tmp:
        d=Path(tmp);f=d/'candidate.m';out=d/'analysis.json'
        f.write_text(code,encoding='utf-8')
        expr=f"r=checkcode('{matlab_quote(f)}','-id');f=fopen('{matlab_quote(out)}','w','n','UTF-8');fprintf(f,'%s',jsonencode(r));fclose(f);"
        try:
            args=[exe,'-wait','-noFigureWindows','-batch',expr]
            if cancel is None:
                p=subprocess.run(args,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=timeout,**hidden_process_options())
            else:
                p=subprocess.Popen(args,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,**hidden_process_options())
                communicate(p,timeout=timeout,cancel=cancel)
        except subprocess.TimeoutExpired:return {'status':'timeout','errors':['MATLAB 정적 분석 시간 초과']}
        if p.returncode or not out.exists():return {'status':'failed','errors':['MATLAB 정적 분석 프로세스 실패']}
        rows=json.loads(out.read_text(encoding='utf-8'))
        if isinstance(rows,dict):rows=[rows]
        syntax=[r for r in rows if is_syntax(r)]
        return {'status':'passed' if not syntax else 'failed','errors':[r['message'] for r in syntax],'issues':rows,'execution_tested':False,'analyzer':'matlab_checkcode'}
