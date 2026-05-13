"""명시된 로컬 시험 문제에서 기본 GGUF와 저장·재로딩 LoRA를 비교."""
import argparse,json,sys,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from matlab_agent.config import ROOT,load_config
from matlab_agent.agent import Agent

def main():
    p=argparse.ArgumentParser();p.add_argument('--backend',choices=['ollama','lora']);p.add_argument('--case');p.add_argument('--output',default='reports/adapter_benchmark.json');args=p.parse_args()
    rows=[]
    for backend in ([args.backend] if args.backend else ('ollama','lora')):
        cfg=dict(load_config(),inference_backend=backend,lora_adapter_path=str(ROOT/'training/checkpoints/docs-web/adapter'))
        agent=Agent(cfg)
        for filename in ([args.case] if args.case else ('options_problem.txt','lucy_problem.txt','missing_context.txt')):
            start=time.monotonic();problem=(ROOT/'examples'/filename).read_text(encoding='utf-8')
            try:
                result=agent.solve(problem)
                row={'backend':backend,'case':filename,'seconds':time.monotonic()-start,'result':result}
            except Exception as e:
                row={'backend':backend,'case':filename,'seconds':time.monotonic()-start,'error':type(e).__name__+': '+str(e)}
            rows.append(row)
            (ROOT/args.output).write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8')
            print(backend,filename,row.get('result',{}).get('status',row.get('error')),round(row['seconds'],2),flush=True)
    return 0 if all(r.get('result',{}).get('status') in ('ready','needs_context') for r in rows) else 2

if __name__=='__main__':raise SystemExit(main())
