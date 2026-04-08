import json,sys
from matlab_agent.client import OllamaClient,SCHEMA
from matlab_agent.config import load_config,ROOT
sys.stdout.reconfigure(encoding='utf-8');c=OllamaClient(load_config())
payload=dict(model=c.config['model'],messages=[dict(role='user',content='Return JSON: '+json.dumps(dict(status='ready',code='x=1;',missing_context=[],source_ids=[],notes=[])))],stream=False,format=SCHEMA,think=False,keep_alive=0,options=dict(num_ctx=4096,num_predict=768,temperature=0.2))
r=c.request('/api/chat',payload);print(json.dumps(r,ensure_ascii=False,indent=2))
(ROOT/'reports/model_debug.json').write_text(json.dumps(r,ensure_ascii=False,indent=2),encoding='utf-8')
show=c.request('/api/show',{'model':c.config['model']});(ROOT/'reports/model_show.json').write_text(json.dumps(show,ensure_ascii=False,indent=2),encoding='utf-8')
print('template',show.get('template'))
