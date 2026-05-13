"""원형별 분리와 completion-only 손실용 토큰 마스킹."""
import csv,hashlib,json,sqlite3
from pathlib import Path

def content_hash(row):
    value={'messages':row['messages'],'answer':row['answer']}
    return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True).encode()).hexdigest()

def group_split(group_id):
    n=int(hashlib.sha256(group_id.encode()).hexdigest()[:8],16)%10
    return 'test' if n==0 else ('validation' if n==1 else 'train')

def approved_rows(path):
    path=Path(path)
    if path.suffix in ('.sqlite3','.db','.sqlite'):
        uri=path.resolve().as_uri()+'?mode=ro'
        with sqlite3.connect(uri,uri=True) as db:
            rows=[json.loads(x[0]) for x in db.execute('SELECT row_json FROM sft_examples ORDER BY id')]
    elif path.suffix=='.csv':
        with path.open(encoding='utf-8-sig',newline='') as f:
            rows=[json.loads(r['row_json']) for r in csv.DictReader(f)]
    else:
        with path.open(encoding='utf-8') as f:rows=[json.loads(l) for l in f if l.strip()]
    for r in rows:
        if r.get('review_status')!='approved' or not r.get('training_allowed'):
            raise ValueError('검증/학습 권한이 승인되지 않은 데이터가 포함되어 있습니다.')
        if not r.get('group_id') or not r.get('source_ids'):raise ValueError('원형 그룹과 출처가 필요합니다.')
        proof=r.get('verification',{})
        if not proof.get('passed') or proof.get('content_sha256')!=content_hash(r):
            raise ValueError('문답 내용에 대응하는 검증 기록이 없거나 내용이 변경되었습니다.')
        if r.get('split',group_split(r['group_id']))!=group_split(r['group_id']):
            raise ValueError('원형 그룹의 split이 일치하지 않습니다.')
        answer=r['answer']
        if set(answer)!={'status','code','missing_context','source_ids','notes'}:
            raise ValueError('정답 JSON 필드 오류')
        if answer['status']=='needs_context' and (answer['code'] or not answer['missing_context']):
            raise ValueError('문맥 부족 정답에 코드가 있거나 질문이 없습니다.')
        if not set(answer['source_ids'])<=set(r['source_ids']):raise ValueError('정답 출처 오류')
    if not rows:raise ValueError('학습 데이터가 비어 있습니다.')
    if len({r.get('id') for r in rows})!=len(rows):raise ValueError('문답 ID 중복')
    return rows

def completion_example(tokenizer,row,max_length):
    prompt=tokenizer.apply_chat_template(row['messages'],tokenize=True,add_generation_prompt=True)
    completion=tokenizer.encode(json.dumps(row['answer'],ensure_ascii=False,separators=(',',':'))+'<|im_end|>\n',add_special_tokens=False)
    ids=prompt+completion
    if len(ids)>max_length:raise ValueError('데이터가 sequence length를 초과합니다. 조용히 자르지 않습니다.')
    return {'input_ids':ids,'attention_mask':[1]*len(ids),'labels':[-100]*len(prompt)+completion}
