"""Grade only the cases whose reference setup passed before development."""
import argparse,hashlib,json,subprocess,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from matlab_agent.processes import hidden_process_options
p=argparse.ArgumentParser();p.add_argument('--label',required=True);a=p.parse_args()
eligibility=json.loads((ROOT/'evaluation/holdout3_eligibility.json').read_text(encoding='utf-8'))
source=ROOT/'reports'/f'holdout3_{a.label}.json';data=json.loads(source.read_text(encoding='utf-8'))
assert data['spec_sha256']==eligibility['frozen_sha256']
data['rows']=[r for r in data['rows'] if r['id'] in eligibility['eligible_ids']]
assert len(data['rows'])==len(eligibility['eligible_ids'])
data['source_sha256']=hashlib.sha256(source.read_bytes()).hexdigest();data['eligibility']=eligibility
filtered=source.with_name(source.stem+'_eligible.json');filtered.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
label=f'holdout3_{a.label}_runtime'
expr=f"addpath('evaluation');grade_holdout('reports/{filtered.name}','reports/{label}.json');"
subprocess.run([sys.executable,'-X','utf8','evaluation/run_matlab.py','--label',label,'--expression',expr],cwd=ROOT,check=True,**hidden_process_options())
