"""로컬 태그 전환 및 롤백. 모델을 자동 변환/다운로드하지 않습니다."""
import argparse,json
from matlab_agent.config import ROOT,load_config
from matlab_agent.client import OllamaClient
p=argparse.ArgumentParser();p.add_argument('action',choices=['activate','rollback']);p.add_argument('--model');a=p.parse_args();cfg=load_config()
history=ROOT/'reports/model_history.json';rows=json.loads(history.read_text(encoding='utf-8')) if history.exists() else []
if a.action=='rollback':
    if not rows:raise SystemExit('롤백 이력이 없습니다.')
    target=rows[-1]['previous']
else:
    if not a.model:raise SystemExit('--model 필요')
    target=a.model
candidate=dict(cfg,model=target);client=OllamaClient(candidate);show=client.request('/api/show',{'model':target})
if show.get('remote_host') or not show.get('details',{}).get('parameter_size'):raise SystemExit('로컬 모델 확인 실패')
rows.append({'previous':cfg['model'],'new':target,'action':a.action});cfg['model']=target
(ROOT/'config.json').write_text(json.dumps(cfg,ensure_ascii=False,indent=2),encoding='utf-8');history.write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8')
print('설정 변경 완료; 트레이를 다시 시작하세요.')
