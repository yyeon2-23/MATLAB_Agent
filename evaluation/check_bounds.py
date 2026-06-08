"""Execute a valid alternative and an invalid bound under the real grader."""
import json,subprocess,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from matlab_agent.processes import hidden_process_options
b=json.loads((ROOT/'evaluation/corpus.json').read_text(encoding='utf-8'))
cases=b['documents']['mid_cnn']['cases'][:6]
target=cases[-1]
variants=[dict(target,id='mid_cnn:97'),dict(target,id='mid_cnn:98')]
fixture=ROOT/'evaluation/grader_bounds_fixture.json'
images=b['documents']['week2']['cases'][:4]
image_variants=[dict(images[-1],id='week2:97'),dict(images[-1],id='week2:98')]
fixture.write_text(json.dumps({'documents':{'mid_cnn':{'cases':cases+variants},'week2':{'cases':images+image_variants}}},ensure_ascii=False),encoding='utf-8')
template=target['reference']
assert 'MaxEpochs=20' in template
rows=[dict(id='mid_cnn:97',status='ready',code=template.replace('MaxEpochs=20','MaxEpochs=50')),
      dict(id='mid_cnn:98',status='ready',code=template.replace('MaxEpochs=20','MaxEpochs=51'))]
rows += [dict(id='week2:97',status='ready',code=images[-1]['reference']+'\nlucyDS.Labels=categorical(repmat("extraLabel",numel(lucyDS.Files),1));'),
         dict(id='week2:98',status='ready',code=images[-1]['reference']+'\nlucyDS.Files=repmat(lucyDS.Files(1),numel(lucyDS.Files),1);')]
(ROOT/'reports/grader_bounds_predictions.json').write_text(json.dumps({'rows':rows}),encoding='utf-8')
expr="addpath('evaluation');grade_runtime('evaluation/grader_bounds_fixture.json','reports/grader_bounds_predictions.json','reports/grader_bounds_runtime.json');"
subprocess.run([sys.executable,'-X','utf8','evaluation/run_matlab.py','--label','grader_bounds_runtime','--expression',expr],cwd=ROOT,check=True,**hidden_process_options())
r=json.loads((ROOT/'reports/grader_bounds_runtime.json').read_text(encoding='utf-8'))
assert {x['id']:x['status'] for x in r}=={'mid_cnn:97':'passed','mid_cnn:98':'semantic_failure','week2:97':'passed','week2:98':'semantic_failure'},r
print('Valid epoch boundary/additional labels accepted; out-of-range epochs/wrong source images rejected.')
