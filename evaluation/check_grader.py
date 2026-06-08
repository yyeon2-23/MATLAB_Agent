"""Regression checks for permissive valid alternatives and invalid outputs."""
import json
import hashlib
import subprocess
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from matlab_agent.processes import hidden_process_options

b=json.loads((ROOT/'evaluation/corpus.json').read_text(encoding='utf-8'))
edge=[c for c in b['cases'] if c['id'] in ('week4:09','week4:12')]
edge.append(dict(edge[-1],id='week4:99'))
detection=[c for c in b['cases'] if c['id'] in ('assignment3:01','assignment3:02')]
validation=b['documents']['week7']['cases']
docs={'week4':{'cases':edge},'assignment3':{'cases':detection},'week7':{'cases':validation}}
rows=[{'id':c['id'],'status':'ready','code':c['reference']} for group in (edge,detection) for c in group]
rows[1]['code']='edgeKernel=[1 0 -1;1 0 -1;1 0 -1]; edges=conv2(double(redIm),edgeKernel,"same");'
rows[2]['code']='edgeKernel=ones(3); edges=conv2(double(redIm),edgeKernel,"same");'
rows[-1]['code']='[boundingBoxes,scores,labels]=detector.detect(testImage);'
rows[-1]['reused_from']='heterogeneous_metadata_fixture'
rows.extend({'id':c['id'],'status':'ready','code':c['reference']} for c in validation)
(ROOT/'evaluation/grader_contract_fixture.json').write_text(json.dumps({'documents':docs}),encoding='utf-8')
prior=[{'id':c['id'],'status':'ready','code':c['reference']} for group in (edge,detection,validation) for c in group]
(ROOT/'reports/grader_contract_previous.json').write_text(json.dumps({'rows':prior}),encoding='utf-8')
(ROOT/'reports/grader_contract_previous_runtime.json').write_text(json.dumps([{'id':r['id'],'status':'passed','checks':1} for r in prior]),encoding='utf-8')
meta={k:hashlib.sha256((ROOT/p).read_bytes()).hexdigest() for k,p in [('grader_sha256','evaluation/grade_runtime.m'),('corpus_sha256','evaluation/corpus.json')]}
(ROOT/'reports/grader_contract_previous_runtime.meta.json').write_text(json.dumps(meta),encoding='utf-8')
(ROOT/'reports/grader_contract_predictions.json').write_text(json.dumps({'rows':rows,'repair_from':'grader_contract_previous.json','prior_runtime':'grader_contract_previous_runtime.json'}),encoding='utf-8')
expr="addpath('evaluation');grade_runtime('evaluation/grader_contract_fixture.json','reports/grader_contract_predictions.json','reports/grader_contract_results.json');"
subprocess.run([sys.executable,'-X','utf8','evaluation/run_matlab.py','--label','grader_contract_results','--expression',expr],cwd=ROOT,check=True,**hidden_process_options())
results=json.loads((ROOT/'reports/grader_contract_results.json').read_text(encoding='utf-8'))
assert all(r['status']==('semantic_failure' if r['id']=='week4:99' else 'passed') for r in results),results
assert any('Reused an identical' in r['message'] for r in results)
print('Alternative edge filter, invalid edge filter, method-call wrapping, and heterogeneous JSON: passed.')
