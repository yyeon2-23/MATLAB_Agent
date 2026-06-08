"""Sequential model comparisons on exposed development tasks, never holdouts."""
import argparse,json,statistics,subprocess,sys
from pathlib import Path
import psutil
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from matlab_agent.processes import hidden_process_options

CASES='assignment1:04,assignment1:06,assignment4:03,assignment4:08,week2:03,week2:07,week3:03,week4:03,week4:16,week7:01,week7:07,final_detection:05,mid_transfer:08,mid_transfer:12,week2:01,week4:01,week3:01,assignment2:02'

def run(*args):
    subprocess.run([sys.executable,'-X','utf8',*args],cwd=ROOT,check=True,**hidden_process_options())

def read(label):return json.loads((ROOT/'reports'/f'{label}.json').read_text(encoding='utf-8'))

def compare(label,config,experimental=False):
    script='evaluation/experimental_model_pilot.py' if experimental else 'evaluation/benchmark.py'
    command=[script,'--label',label,'--config',config,'--only',CASES]
    if experimental:
        run(*command,'--limit','1')
        first=read(label)['rows'][0]
        if first['status']!='ready':return {'label':label,'unsupported_or_failed_screen':True,'screen_status':first['status'],'error':first.get('error')}
    run(*command)
    run('evaluation/run_matlab.py','--predictions',label+'.json','--label',label+'_runtime','--timeout','1800')
    grades=[r for r in read(label+'_runtime') if r['status']!='gui_static_only']
    assert len(grades)==18
    return {'label':label,'passed':sum(r['status']=='passed' for r in grades),'total':len(grades),
            'median_seconds':statistics.median(r['seconds'] for r in read(label)['rows'])}

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--wait-pid',type=int);args=parser.parse_args()
    if args.wait_pid:
        proc=psutil.Process(args.wait_pid)
        assert any(a.endswith('run_grounded_assessment.py') for a in proc.cmdline())
        status=proc.wait()
        assert status==0,f'Development assessment did not finish successfully: {status}'
    results=[]
    destination=ROOT/'reports/model_controls_summary.json'
    def keep(result):
        results.append(result);destination.write_text(json.dumps(results,indent=2),encoding='utf-8');print(result,flush=True)
    keep(compare('grounded_instruct_control','evaluation/grounded_instruct_control.json'))
    source=read('qwen35_model_source');assert source.get('verified'),'Model download is incomplete'
    keep(compare('qwen35_instruct_pilot','evaluation/qwen35_instruct_pilot_config.json',True))
    if results[-1].get('passed',0)<13 and not results[-1].get('unsupported_or_failed_screen'):
        keep(compare('qwen35_thinking_pilot','evaluation/qwen35_thinking_pilot_config.json',True))
