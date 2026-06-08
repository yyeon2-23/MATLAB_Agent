"""Full frozen development assessment; independent holdouts remain unopened."""
import sys,json,subprocess,argparse
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from matlab_agent.processes import hidden_process_options

def run(*args):
    subprocess.run([sys.executable,'-X','utf8',*args],cwd=ROOT,check=True,**hidden_process_options())

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--label-prefix',default='corpus_grounded_thinking2');args=parser.parse_args()
    fresh=args.label_prefix+'_fresh';repair=args.label_prefix+'_repair'
    run('evaluation/benchmark.py','--label',fresh)
    run('evaluation/run_matlab.py','--predictions',fresh+'.json','--label',fresh+'_runtime','--timeout','1800')
    run('evaluation/run_cycle.py','--label',repair,'--rounds','3',
        '--start-from',fresh+'.json','--start-runtime',fresh+'_runtime.json')
