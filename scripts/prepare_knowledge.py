"""이번 자료를 검토한 관계만 명시적으로 승인. 자동 반입 결과는 pending 유지."""
import json
from pathlib import Path
root=Path(__file__).resolve().parents[1]
p=root/'knowledge/index.json';idx=json.loads(p.read_text(encoding='utf-8'))
approved=[]
for e in idx['edges']:
    if e['location'] in ('page:1','page:4','page:7','page:8','page:9'):
        approved.append(dict(e,review_status='approved',reviewer='implementation_review',review_note='해당 페이지의 함수 언급을 원문과 대조; 의존/정답 관계 아님'))
for s in idx['sources']:
    s['toolbox']=['Deep Learning Toolbox','Image Processing Toolbox']
    s['review_status']='reviewed_with_caveats';s['training_allowed']=False
for c in idx['chunks']:
    if c['location']=='page:9':c['warnings'].append('원문 오타: imTest.Labelsc. MATLAB 속성은 Labels. 원문 미수정.')
    if c['location']=='page:8':c['warnings'].append('0.005는 예시 값이며 현재 문제의 학습률을 덮어쓸 수 없음.')
p.write_text(json.dumps(idx,ensure_ascii=False,indent=2),encoding='utf-8')
(root/'knowledge/manifest.json').write_text(json.dumps(idx['sources'],ensure_ascii=False,indent=2),encoding='utf-8')
(root/'knowledge/approved_graph.json').write_text(json.dumps(approved,ensure_ascii=False,indent=2),encoding='utf-8')
print('approved mentions',len(approved))
