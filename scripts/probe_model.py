import http.client,json
from matlab_agent.config import load_config
from matlab_agent.client import SCHEMA
c=load_config()
for path,data in [('/api/show',{'model':c['model']}),('/api/chat',{'model':c['model'],'messages':[{'role':'user','content':'Return JSON code for x=1;'}],'stream':False,'think':False,'format':SCHEMA,'keep_alive':0,'options':{'num_ctx':4096,'num_predict':768}})]:
 h=http.client.HTTPConnection('127.0.0.1',11435,timeout=120);h.request('POST',path,json.dumps(data),{'Content-Type':'application/json'});r=h.getresponse();body=r.read();print(r.status,body.decode('utf-8')[:2500]);h.close()
