"""Validator precision/recall on the development corpus only (never holdouts).

false positives: errors raised on reference code (must be zero)
recall: graded-failing predictions that the validators now reject
"""
import argparse
import json
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from matlab_agent import api_facts
from evaluation.benchmark import METADATA,context


def check(code,case,ctx):
    from matlab_agent.coding_contracts import semantic_errors
    prior='\n'.join(ctx.saved_code_before())
    from matlab_agent.data_contracts import check as check_data
    from matlab_agent.validation import validate
    answer=dict(status='ready',code=code,missing_context=[],source_ids=[],notes=[])
    return validate(answer,ctx.problem(),[],'R2026a',context=prior)+api_facts.check(code,ctx.problem(),prior,ctx)+semantic_errors(code,ctx.problem(),prior)+check_data(code,ctx.problem(),prior,ctx)


def main():
    p=argparse.ArgumentParser();p.add_argument('--predictions');p.add_argument('--runtime');args=p.parse_args()
    bundle=json.loads((ROOT/'evaluation/corpus.json').read_text(encoding='utf-8'))
    cases=[c for c in bundle['cases'] if not c['given']]
    fp=0
    for c in cases:
        ctx=context(c,bundle['documents'][c['family']])
        errs=check(c['reference'],c,ctx)
        if errs:fp+=1;print('FP',c['id'],errs)
    print(f'false positives on references: {fp}/{len(cases)}')
    if args.predictions:
        P={r['id']:r for r in json.loads((ROOT/'reports'/args.predictions).read_text(encoding='utf-8'))['rows']}
        G={r['id']:r for r in json.loads((ROOT/'reports'/args.runtime).read_text(encoding='utf-8'))}
        caught=bad=wrong_on_pass=0
        for c in cases:
            r=P.get(c['id']);g=G.get(c['id'])
            if not r or not g or r['status']!='ready':continue
            ok=g['status']=='passed' or (g['status']=='gui_static_only' and g.get('checks'))
            errs=check(r['code'],c,context(c,bundle['documents'][c['family']]))
            if ok and errs:wrong_on_pass+=1;print('PASSED-BUT-FLAGGED',c['id'],errs)
            if not ok:
                bad+=1
                if errs:caught+=1;print('CAUGHT',c['id'],errs[:2])
                else:print('MISSED',c['id'],g.get('message','')[:120])
        print(f'caught {caught}/{bad} failing ready answers; flagged {wrong_on_pass} passing answers')


if __name__=='__main__':main()
