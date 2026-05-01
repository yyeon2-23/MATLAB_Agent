from pathlib import Path
import hashlib, json, re, zipfile, xml.etree.ElementTree as ET
from pypdf import PdfReader
from .config import ROOT

APIS = ['alexnet','imageDatastore','augmentedImageDatastore','trainingOptions',
        'trainNetwork','trainnet','classify','dlnetwork','imagePretrainedNetwork',
        'minibatchpredict','scores2label','splitEachLabel','fullyConnectedLayer']

def sha256(path):
    with Path(path).open('rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()

def extract(path):
    path=Path(path)
    if path.suffix.lower()=='.pdf':
        for i,p in enumerate(PdfReader(path).pages):
            text=p.extract_text() or ''
            yield f'page:{i+1}', text, ['PDF의 이미지/스크린샷 코드는 누락될 수 있음; OCR 미적용']
    elif path.suffix.lower()=='.mlx':
        with zipfile.ZipFile(path) as z:
            # XML만 메모리에서 읽으며 압축 파일을 디스크에 풀지 않습니다.
            if z.getinfo('matlab/document.xml').file_size > 20_000_000:
                raise ValueError('MLX XML too large')
            tree=ET.fromstring(z.read('matlab/document.xml'))
            yield 'document.xml', '\n'.join(tree.itertext()), ['MLX 텍스트 추출; 수식/이미지 검토 필요']
    elif path.suffix.lower() in ('.m','.txt','.md'):
        yield 'file',path.read_text(encoding='utf-8-sig'),[]
    else: raise ValueError('지원하지 않는 자료 형식')

def ingest(paths, dest, allowed_roots, release=None, workflow='any', training_allowed=False):
    roots=[Path(r).resolve() for r in allowed_roots]
    chunks=[];sources=[];edges=[]
    for filename in paths:
        p=Path(filename).resolve()
        if not any(p.is_relative_to(r) for r in roots): raise ValueError('허용 폴더 밖 자료')
        if any(p.is_relative_to(ROOT/folder) for folder in ('tests','training','reports')):
            raise ValueError('평가 답안/학습 데이터/보고서는 검색 인덱스에 반입할 수 없습니다.')
        digest=sha256(p); sid='src-'+digest[:16]
        source=dict(source_id=sid,path=str(p),sha256=digest,release=release,toolbox=[],
                    review_status='pending',retrieval_allowed=True,training_allowed=training_allowed,
                    kind='learning_material',split='reference')
        sources.append(source)
        for location,text,warnings in extract(p):
            # 섹션 경계를 우선하며 긴 섹션도 명시적으로 여러 조각으로 나눕니다.
            parts=re.split(r'(?m)^%%\s*$',text)
            for j,part in enumerate(parts):
                for start in range(0,len(part),1400):
                    body=part[start:start+1400].strip()
                    if not body: continue
                    cid=f'{sid}:{location}:{j}:{start}'
                    chunks.append(dict(source_id=sid,chunk_id=cid,location=location,text=body,
                        release=release,workflow=workflow,warnings=warnings))
                    for api in APIS:
                        if re.search(r'\b'+api+r'\b',body):
                            edges.append(dict(subject=cid,predicate='mentions',object='Function:'+api,
                                source_id=sid,location=location,review_status='pending',context=workflow))
    dest=Path(dest); dest.mkdir(parents=True,exist_ok=True)
    result={'sources':sources,'chunks':chunks,'edges':edges}
    (dest/'index.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    (dest/'manifest.json').write_text(json.dumps(sources,ensure_ascii=False,indent=2),encoding='utf-8')
    return result
