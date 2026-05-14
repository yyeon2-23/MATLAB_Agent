"""Fixed local cases, measured end to end; never touches user clipboard or editor."""
import argparse
import json
from pathlib import Path
import sys
import time

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from matlab_agent.agent import Agent
from matlab_agent.client import OllamaClient
from matlab_agent.config import load_config
from matlab_agent.diagnostics import setup_logging


def main():
    setup_logging()
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--label',required=True)
    parser.add_argument('--repeat',type=int,default=1)
    args=parser.parse_args()
    cfg=load_config();client=OllamaClient(cfg);agent=Agent(cfg)
    output=ROOT/'reports'/('acceleration_'+args.label+'.json')
    report={'label':args.label,'config':{k:cfg.get(k) for k in ('model','num_ctx','num_predict','keep_alive','temperature')},
            'cases':[],'clipboard_accessed':False,'generated_code_executed':False}
    try:
        for case in ('options_problem','lucy_problem'):
            client.request('/api/generate',{'model':cfg['model'],'keep_alive':0})
            problem=(ROOT/'examples'/f'{case}.txt').read_text(encoding='utf-8')
            for repeat in range(args.repeat):
                start=time.perf_counter();stages=[]
                def progress(stage):stages.append({'stage':stage,'seconds':time.perf_counter()-start})
                try:result=agent.solve(problem,progress=progress,static=True)
                except Exception as exc:result={'status':'error','error_kind':getattr(exc,'kind',type(exc).__name__)}
                record={'case':case,'repeat':repeat,'seconds':time.perf_counter()-start,'stages':stages,'result':result}
                report['cases'].append(record)
                output.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
                print(json.dumps({k:v for k,v in record.items() if k not in ('result','stages')}|{'status':result['status']},ensure_ascii=True),flush=True)
    finally:
        client.request('/api/generate',{'model':cfg['model'],'keep_alive':0})
    if any(r['result']['status']!='ready' for r in report['cases']):raise SystemExit(1)


if __name__=='__main__':main()
