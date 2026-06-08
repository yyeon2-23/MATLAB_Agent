"""Validator false positives on OPENED transfer tests only (references and passing predictions).

Pass the holdout numbers that are already opened; never a blind holdout.
"""
import argparse,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/'evaluation'))
from holdout3 import context
from matlab_agent import api_facts
from matlab_agent.coding_contracts import semantic_errors
from matlab_agent.data_contracts import check as check_data
from matlab_agent.validation import validate


def errors(code,name,setup,problem):
    ctx=context(name,setup,problem);prior='\n'.join(ctx.saved_code_before())
    ans=dict(status='ready',code=code,missing_context=[],source_ids=[],notes=[])
    return (validate(ans,problem,[],'R2026a',context=prior)+api_facts.check(code,problem,prior,ctx)
            +semantic_errors(code,problem,prior)+check_data(code,problem,prior,ctx))


def main():
    p=argparse.ArgumentParser();p.add_argument('--opened',required=True,help='comma-separated opened holdout numbers');a=p.parse_args()
    ref_fp=refs=pass_fp=passes=caught=fails=0
    for k in a.opened.split(','):
        spec={c[0]:c for c in json.loads((ROOT/f'evaluation/holdout{k}_frozen.json').read_text(encoding='utf-8'))}
        for name,setup,problem,_,ref in spec.values():
            refs+=1;e=errors(ref,name,setup,problem)
            if e:ref_fp+=1;print('REF-FP',f'h{k}',name,e[:2])
        for pred in sorted((ROOT/'reports').glob(f'holdout{k}_*.json')):
            if pred.stem.endswith(('_runtime','_reference','_revealed','_eligible')) or '.meta' in pred.name:continue
            grade=pred.with_name(pred.stem+'_runtime.json')
            if not grade.exists():continue
            grades={r['id']:r for r in json.loads(grade.read_text(encoding='utf-8'))}
            for row in json.loads(pred.read_text(encoding='utf-8')).get('rows',[]):
                if row.get('status')!='ready' or row['id'] not in spec or row['id'] not in grades:continue
                name,setup,problem,_,_=spec[row['id']];e=errors(row['code'],name,setup,problem)
                if grades[row['id']]['status']=='passed':
                    passes+=1
                    if e:pass_fp+=1;print('PASS-FLAGGED',pred.stem,row['id'],e[:2])
                else:
                    fails+=1;caught+=bool(e)
    print(f'reference false positives {ref_fp}/{refs}; passing predictions flagged {pass_fp}/{passes}; failing predictions caught {caught}/{fails}')


if __name__=='__main__':main()
