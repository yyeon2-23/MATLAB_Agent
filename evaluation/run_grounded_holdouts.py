"""Run the predeclared transfer tests only after development is frozen.

This script does not tune, train or revise production from test outcomes.
"""
import argparse,hashlib,json,subprocess,sys
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from matlab_agent.processes import hidden_process_options


def run(*args):
    subprocess.run([sys.executable,'-X','utf8',*args],cwd=ROOT,check=True,**hidden_process_options())


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--label',required=True);parser.add_argument('--freeze',required=True)
    args=parser.parse_args();frozen=json.loads((ROOT/args.freeze).read_text(encoding='utf-8'))
    modules={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in (ROOT/'matlab_agent').glob('*.py')}
    assert modules==frozen['module_sha256'],'Production changed after freeze'
    assert json.loads((ROOT/'config.json').read_text(encoding='utf-8-sig'))==frozen['config']
    for name,digest in frozen['assets_sha256'].items():assert hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==digest,name
    for number in (3,4):run(f'evaluation/holdout{number}.py','--label',args.label)
    # The old holdout4 predictions were generated before any production change.
    # Both conditions are opened together, after the frozen candidate exists.
    opening={'opened_utc':datetime.now(timezone.utc).isoformat(),'freeze':args.freeze,
             'production_sha256':modules,'post_holdout_tuning_allowed':False}
    (ROOT/'reports'/f'holdout_opening_{args.label}.json').write_text(json.dumps(opening,indent=2),encoding='utf-8')
    names=[('holdout4_baseline','holdout4_baseline_runtime'),
           (f'holdout3_{args.label}',f'holdout3_{args.label}_runtime'),
           (f'holdout4_{args.label}',f'holdout4_{args.label}_runtime')]
    for source,label in names:
        expr=f"addpath('evaluation');grade_holdout('reports/{source}.json','reports/{label}.json');"
        run('evaluation/run_matlab.py','--expression',expr,'--label',label,'--timeout','900')


if __name__=='__main__':main()
