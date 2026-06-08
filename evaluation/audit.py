"""Audit source preservation, worksheet contents and all exported MATLAB syntax."""
import json
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from evaluation.corpus import inventory
from matlab_agent.matlab import static_check
from matlab_agent.config import load_config

bundle=json.loads((ROOT/'evaluation/corpus.json').read_text(encoding='utf-8'))
sources={x['source']:x['sha256'] for x in inventory(ROOT.parent/'인공지능')['sources']}
rows=[]
def active_lines(text):
    return [line.strip() for line in text.splitlines() if line.strip() and not line.lstrip().startswith('%')]

for record in bundle['records']:
    row={'source':record['source'],'source_unchanged':sources[record['source']]==record['source_sha256']}
    for kind,folder in [('question','문제지'),('answer','답지')]:
        path=ROOT.parent/folder/record[kind]
        content=path.read_text(encoding='utf-8')
        result=static_check(content,load_config()['matlab_exe'])
        row[kind]={'path':str(path),'syntax':result['status'],'errors':result.get('errors',[])}
        if kind=='question':
            provided='\n'.join(c['reference'] for c in bundle['documents'][record['family']]['cases'] if c['given'])
            row['only_provided_code_remains']=active_lines(content)==active_lines(provided)
    rows.append(row)
report={'source_count':len(sources),'question_count':len(rows),'answer_count':len(rows),
        'originals_unchanged':all(r['source_unchanged'] for r in rows),
        'all_answers_removed':all(r['only_provided_code_remains'] for r in rows),
        'all_syntax_passed':all(r[k]['syntax']=='passed' and not r[k]['errors'] for r in rows for k in ('question','answer')),'rows':rows}
(ROOT/'reports/corpus_export_audit.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
print({k:v for k,v in report.items() if k!='rows'})
raise SystemExit(0 if report['originals_unchanged'] and report['all_answers_removed'] and report['all_syntax_passed'] else 1)
