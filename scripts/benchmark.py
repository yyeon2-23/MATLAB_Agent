"""명시적인 평가 실행만 답안을 reports에 기록. 운영 앱은 답안 로그를 남기지 않음."""
import json,threading,time,subprocess,sys,statistics
from pathlib import Path
import psutil
from matlab_agent.config import ROOT,load_config
from matlab_agent.agent import Agent
from matlab_agent.client import OllamaClient

sys.stdout.reconfigure(encoding='utf-8')
cfg=load_config();records=[];samples=[];stop=threading.Event()
def monitor():
    while not stop.is_set():
        sample={'t':time.time(),'system_used_ram':psutil.virtual_memory().used,'system_available_ram':psutil.virtual_memory().available}
        sample['ollama_rss']=sum(p.info['memory_info'].rss for p in psutil.process_iter(['name','memory_info']) if 'ollama' in p.info['name'].lower())
        try:
            q=subprocess.run(['nvidia-smi','--query-gpu=memory.used,memory.free,utilization.gpu','--format=csv,noheader,nounits'],capture_output=True,text=True,timeout=4,creationflags=subprocess.CREATE_NO_WINDOW)
            sample['gpu']=q.stdout.strip()
            sample['models']=OllamaClient(cfg).request('/api/ps').get('models',[])
        except Exception as e:sample['monitor_error']=type(e).__name__
        samples.append(sample);stop.wait(1)
t=threading.Thread(target=monitor,daemon=True);t.start()
try:
    cases=['options_problem','lucy_problem','missing_context']
    for mode in ['none','text','graph']:
        for case in cases:
            start=time.monotonic();agent=Agent(dict(cfg,retrieval=mode,matlab_static_analysis=False))
            try:result=agent.solve((ROOT/f'examples/{case}.txt').read_text(encoding='utf-8'))
            except Exception as e:result={'status':'error','error':getattr(e,'kind',type(e).__name__)}
            records.append({'case':case,'mode':mode,'wall_seconds':time.monotonic()-start,'result':result})
            print(case,mode,result['status'],round(records[-1]['wall_seconds'],2),flush=True)
            (ROOT/'reports/model_benchmark.json').write_text(json.dumps({'records':records,'samples':samples},ensure_ascii=False,indent=2),encoding='utf-8')
    # 동일 입력 cold/warm 비교용으로만 잠시 상주. 마지막 요청은 반드시 keep_alive=0.
    client=OllamaClient(cfg);messages=[{'role':'system','content':'Return JSON with status ready, code x=1;, missing_context [], source_ids [], notes [].'},{'role':'user','content':'Create MATLAB scalar x equal to one.'}]
    timings=[]
    try:
        for label,alive in [('cold',60),('warm',0)]:
            result=client.generate(messages,keep_alive=alive);timings.append({'label':label,'metrics':client.metrics,'status':result['status']});print(label,client.metrics,flush=True)
    finally:client.request('/api/generate',{'model':cfg['model'],'keep_alive':0})
    time.sleep(3)
    unloaded=client.request('/api/ps')
finally:stop.set();t.join(6)
(ROOT/'reports/model_benchmark.json').write_text(json.dumps({'records':records,'cold_warm':timings,'after_unload':unloaded,'samples':samples,'sampling_seconds':1,'network':'loopback only; model already downloaded'},ensure_ascii=False,indent=2),encoding='utf-8')
