"""추측 디코딩 방식별 생성 속도·초안 채택률·출력 동일성(무손실) 측정. 편집형 요청 중심.

편집 요청: 강의 풀이 코드에서 숫자 하나를 바꾸라는 요청(출력 대부분이 선택 코드 복사).
각 요청을 2회 보낸다(2회째 = 같은 요청 재시도; ngram-mod는 이전 출력도 초안으로 쓴다).
Ollama 기준선도 같은 메시지로 잰다. 검사·클립보드 없음, 생성 코드는 실행하지 않는다.
"""
import json,re,statistics,subprocess,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from matlab_agent.agent import Agent
from matlab_agent.client import OllamaClient
from matlab_agent.config import load_config
from matlab_agent.course import CourseKnowledge
from matlab_agent.knowledge import Knowledge
from matlab_agent.llama_server import LlamaServerClient
from matlab_agent.resources import release_cached_model

def requests(course):
    out=[]
    for t in course.tasks:
        code=t['code']
        if t['role'] not in ('assignment_answer','exam_solution_unverified') or len(code)<150:continue
        for m in re.finditer(r'(?m)^(?!\s*%)[^\n]*?\b(\d+(?:\.\d+)?)\b',code):
            value=m[1]
            if value in ('0','1','2','3'):continue
            new=str(int(value)*2) if value.isdigit() else str(float(value)/2)
            line=code[code.rfind('\n',0,m.start(1))+1:code.find('\n',m.end(1)) if code.find('\n',m.end(1))>=0 else len(code)].strip()
            out.append({'id':t['id'],'problem':f'In the line `{line}`, change {value} to {new}. Keep everything else unchanged.\n{code}'})
            break
    return out[:8]

def main():
    if hasattr(sys.stdout,'reconfigure'):sys.stdout.reconfigure(encoding='utf-8')
    cfg=dict(load_config(),keep_alive=120);course=CourseKnowledge()
    agent=Agent(cfg,client=object(),knowledge=Knowledge(course=course))
    reqs=requests(course)
    msgs=[agent.build_messages(r['problem'],exclude={'task:'+r['id']})[0] for r in reqs]
    report={'requests':len(reqs),'runs':{}}
    specs=['ollama','none','ngram-simple','ngram-mod','ngram-simple,ngram-mod']
    outputs={}
    for spec in specs:
        release_cached_model(keep=None)
        if spec=='ollama':
            subprocess.run(['powershell','-NoProfile','-ExecutionPolicy','Bypass','-File',str(ROOT/'scripts/start-server.ps1')],cwd=ROOT,capture_output=True)
            client=OllamaClient(cfg)
        else:client=LlamaServerClient(dict(cfg,llama_spec_type=spec))
        client.generate([{'role':'user','content':'Return {"status":"error","code":"","missing_context":[],"source_ids":[],"notes":[]}'}])  # 적재(측정 제외)
        rows=[]
        for i,m in enumerate(msgs):
            for rep in range(2):
                t=time.perf_counter()
                try:ans=client.generate(m);err=None
                except Exception as e:ans={};err=getattr(e,'kind',type(e).__name__)
                x=client.metrics
                ev=(x.get('eval_duration') or 0)/1e9
                rows.append({'i':i,'rep':rep,'wall':round(time.perf_counter()-t,3),'eval_count':x.get('eval_count'),'tps':round(x['eval_count']/ev,1) if ev else None,
                             'draft_n':x.get('draft_n',0),'draft_n_accepted':x.get('draft_n_accepted',0),'error':err,'code':ans.get('code','')})
                outputs.setdefault((i,rep),{})[spec]=ans.get('code','')
        def med(rep,key):
            v=[r[key] for r in rows if r['rep']==rep and r[key] is not None]
            return round(statistics.median(v),2) if v else None
        dn=sum(r['draft_n'] for r in rows);da=sum(r['draft_n_accepted'] for r in rows)
        report['runs'][spec]={'first_tps_median':med(0,'tps'),'repeat_tps_median':med(1,'tps'),'first_wall_median':med(0,'wall'),
                              'repeat_wall_median':med(1,'wall'),'draft_acceptance':round(da/dn,3) if dn else None,'errors':sum(bool(r['error']) for r in rows),'rows':rows}
        print(spec,json.dumps({k:v for k,v in report['runs'][spec].items() if k!='rows'}),flush=True)
        client.unload()
    # 무손실 확인: 같은 llama-server에서 추측 디코딩 유무와 관계없이 greedy 출력이 같아야 한다.
    same=[all(o.get(s)==o.get('none') for s in specs[2:]) for o in outputs.values()]
    report['identical_output_vs_none']={'requests':len(same),'identical':sum(same)}
    report['identical_output_ollama_vs_llama_none']=sum(o.get('ollama')==o.get('none') for o in outputs.values())
    print('identical (llama spec vs none):',report['identical_output_vs_none'],'ollama==llama-none:',report['identical_output_ollama_vs_llama_none'])
    (ROOT/'reports/spec_bench.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')

if __name__=='__main__':main()
