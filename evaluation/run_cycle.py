"""Repeat an authorized offline execution/repair evaluation without training.

Use a new label. Stops at success, no progress, or --rounds. Failures remain
explicit in the final report; it never substitutes a reference answer.
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from matlab_agent.processes import hidden_process_options

def run(*args):
    subprocess.run([sys.executable,'-X','utf8',*args],cwd=ROOT,check=True,**hidden_process_options())

def main():
    p=argparse.ArgumentParser();p.add_argument('--label',required=True);p.add_argument('--rounds',type=int,default=3)
    p.add_argument('--start-from');p.add_argument('--start-runtime')
    # Continue an interrupted cycle: rounds before --first-round are kept from the existing cycle report.
    p.add_argument('--first-round',type=int,default=1);args=p.parse_args()
    prior=args.start_from;runtime=args.start_runtime;history=[];previous=-1;stalled=0
    if args.first_round>1:
        history=json.loads((ROOT/'reports'/(args.label+'_cycle.json')).read_text(encoding='utf-8'))['history'][:args.first_round-1]
        assert [h['round'] for h in history]==list(range(1,args.first_round)),'Earlier rounds are missing'
        assert prior==history[-1]['prediction'] and runtime==history[-1]['runtime'],'Continue from the last completed round'
    if prior:
        grades=json.loads((ROOT/'reports'/runtime).read_text(encoding='utf-8'))
        previous=sum(r['status']=='passed' or (r['status']=='gui_static_only' and r['checks']) for r in grades)
    for iteration in range(args.first_round,args.rounds+1):
        label=f'{args.label}_{iteration}'
        command=['evaluation/benchmark.py','--label',label]
        if prior:command+=['--repair-from',prior,'--runtime',runtime]
        run(*command)
        grade_label=label+'_runtime'
        run('evaluation/run_matlab.py','--predictions',label+'.json','--label',grade_label,'--timeout','1800')
        grades=json.loads((ROOT/'reports'/(grade_label+'.json')).read_text(encoding='utf-8'))
        passed=sum(r['status']=='passed' or (r['status']=='gui_static_only' and r['checks']) for r in grades)
        history.append({'round':iteration,'prediction':label+'.json','runtime':grade_label+'.json','passed':passed,'total':len(grades)})
        report={'training_performed':False,'reference_substitution':False,'history':history,'all_checked_contracts_passed':passed==len(grades)}
        (ROOT/'reports'/(args.label+'_cycle.json')).write_text(json.dumps(report,indent=2),encoding='utf-8')
        stalled=stalled+1 if passed<=previous else 0
        if passed==len(grades) or stalled>=2:break
        previous=passed;prior=label+'.json';runtime=grade_label+'.json'
    print(json.dumps(report),flush=True)

if __name__=='__main__':main()
