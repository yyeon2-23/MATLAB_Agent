"""Finish this evaluation in sequence; local inference and full GPU training never overlap."""
import json
import subprocess
import sys
import time
from pathlib import Path
import psutil
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from matlab_agent.processes import hidden_process_options

def run(*args):
    print('RUN',' '.join(args),flush=True)
    subprocess.run([sys.executable,'-X','utf8',*args],cwd=ROOT,check=True,**hidden_process_options())

def main():
    processes=[]
    for proc in psutil.process_iter(['cmdline']):
        cmd=proc.info['cmdline'] or []
        if 'corpus_improved_v2' in cmd and any(x.endswith('benchmark.py') for x in cmd):processes.append(proc)
    if processes:
        print('Waiting for owned v2 benchmark processes', [p.pid for p in processes],flush=True)
        _,alive=psutil.wait_procs(processes,timeout=1200)
        if alive:raise RuntimeError('Benchmark did not finish; later stages were not started.')
    report=json.loads((ROOT/'reports/corpus_improved_v2.json').read_text(encoding='utf-8'))
    if len(report['rows'])!=119:raise RuntimeError('Incomplete benchmark.')
    if not (ROOT/'reports/reference_full_accuracy.json').exists():
        run('evaluation/run_matlab.py','--check','accuracy','--label','reference_full_accuracy','--timeout','1800')
    if not (ROOT/'reports/corpus_improved_v2_runtime.json').exists():
        run('evaluation/run_matlab.py','--predictions','corpus_improved_v2.json','--label','corpus_improved_v2_runtime','--timeout','1800')
    run('evaluation/run_cycle.py','--label','corpus_repair','--rounds','8','--start-from','corpus_improved_v2.json','--start-runtime','corpus_improved_v2_runtime.json')
    if not (ROOT/'reports/holdout_final.json').exists():run('evaluation/holdout.py')
    run('evaluation/run_matlab.py','--check','holdout','--label','holdout_runtime','--timeout','300')
    run('evaluation/audit.py')
    run('evaluation/report.py')

if __name__=='__main__':main()
