"""Launch bounded, hidden MATLAB verification without touching the open editor."""
import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from matlab_agent.config import load_config
from matlab_agent.processes import hidden_process_options
from matlab_agent.cancellation import communicate


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--expression');parser.add_argument('--label',default='reference_runtime')
    parser.add_argument('--timeout',type=int,default=900);parser.add_argument('--predictions')
    parser.add_argument('--check',choices=['reference','accuracy','holdout'],default='reference');args=parser.parse_args()
    quote=lambda p:str(p).replace('\\','/').replace("'","''")
    expr=args.expression or f"addpath('{quote(ROOT/'evaluation')}');validate_references('{quote(ROOT/'evaluation/corpus.json')}','{quote(ROOT/'reports/reference_runtime.json')}');"
    if args.predictions:
        expr=f"addpath('{quote(ROOT/'evaluation')}');grade_runtime('{quote(ROOT/'evaluation/corpus.json')}','{quote(ROOT/'reports'/args.predictions)}','{quote(ROOT/'reports'/(args.label+'.json'))}');"
    elif args.check=='accuracy':
        expr=f"addpath('{quote(ROOT/'evaluation')}');verify_accuracy('{quote(ROOT/'evaluation/corpus.json')}','{quote(ROOT/'reports'/(args.label+'.json'))}');"
    elif args.check=='holdout':
        expr=f"addpath('{quote(ROOT/'evaluation')}');grade_holdout('{quote(ROOT/'reports/holdout_final.json')}','{quote(ROOT/'reports'/(args.label+'.json'))}');"
    metadata={'predictions':args.predictions,'check':args.check,
              'grader_sha256':hashlib.sha256((ROOT/'evaluation/grade_runtime.m').read_bytes()).hexdigest(),
              'corpus_sha256':hashlib.sha256((ROOT/'evaluation/corpus.json').read_bytes()).hexdigest()}
    metadata['harness_sha256']={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in (ROOT/'evaluation').glob('*.m')}
    if args.predictions:metadata['predictions_sha256']=hashlib.sha256((ROOT/'reports'/args.predictions).read_bytes()).hexdigest()
    (ROOT/'reports'/(args.label+'.meta.json')).write_text(json.dumps(metadata,indent=2),encoding='utf-8')
    with (ROOT/'reports'/f'{args.label}.log').open('wb') as log:
        proc=subprocess.Popen([load_config()['matlab_exe'],'-wait','-noFigureWindows','-batch',expr],cwd=ROOT,
                              stdout=log,stderr=subprocess.STDOUT,**hidden_process_options())
        communicate(proc,timeout=args.timeout)
    print('MATLAB exit',proc.returncode)
    if proc.returncode==0 and args.predictions:
        rows=json.loads((ROOT/'reports'/(args.label+'.json')).read_text(encoding='utf-8'))
        broken=[r['id'] for r in rows if r['status']=='reference_error']
        if broken:
            print('Evaluation invalid: reference setup failed for '+', '.join(broken)+'. Do not feed environment failures to the model.')
            return 2
    return proc.returncode


if __name__=='__main__':raise SystemExit(main())
