"""Read-only verification of the rebuilt tray after the offline smoke run."""
import argparse,hashlib,json,sys,winreg
from datetime import datetime,timezone
from pathlib import Path
import psutil

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from matlab_agent.autostart import startup_command
from matlab_agent.config import load_config
from matlab_agent.diagnostics import BUILD

def read(path):return json.loads((ROOT/path).read_text(encoding='utf-8'))

parser=argparse.ArgumentParser()
parser.add_argument('--freeze',default='evaluation/followup_frozen.json')
parser.add_argument('--predictions',default='reports/corpus_dataflow_final_fresh.json')
parser.add_argument('--output',default='reports/deployment_followup.json')
args=parser.parse_args()

status=read('.runtime/tray-status.json')
assert status['build']==BUILD and status['state']=='IDLE' and not status['busy']
assert status['hotkey']=='Ctrl+Q' and status['hotkey_registered'] and status['input_mode']=='pointer'
exe=ROOT/'dist/MATLABLocalAgentQLoRA/MATLABLocalAgentQLoRA.exe'
proc=psutil.Process(status['pid'])
assert Path(proc.exe()).resolve()==exe.resolve()
children=[{'pid':p.pid,'name':p.name()} for p in proc.children(recursive=True)]
assert not children,children
with winreg.OpenKey(winreg.HKEY_CURRENT_USER,r'Software\Microsoft\Windows\CurrentVersion\Run') as key:
    startup=winreg.QueryValueEx(key,'MATLABLocalAgent')[0]
assert startup==startup_command()
offline=read('reports/idle_offline_smoke.json')
assert offline['build']==BUILD and offline['packaged_worker'] and offline['passed']
cfg=load_config()
assert cfg['keep_alive']==0 and cfg['retrieval_sources']=='official' and not cfg['allow_course_answers']
assert dict(cfg,keep_alive=120)==read(args.predictions)['config']
server=(ROOT/'.runtime/ollama/lib/ollama/llama-server.exe').resolve()
idle_servers=[]
for candidate in psutil.process_iter(['pid','name','exe']):
    if (candidate.info['name'] or '').lower()=='llama-server.exe' and candidate.info['exe'] and Path(candidate.info['exe']).resolve()==server:idle_servers.append(candidate.info['pid'])
assert not idle_servers,idle_servers
frozen=read(args.freeze)
current={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in (ROOT/'matlab_agent').glob('*.py')}
assert current==frozen['module_sha256'],'Production source changed after the final evaluation was frozen'
mem=proc.memory_info()
report={'checked_utc':datetime.now(timezone.utc).isoformat(),'build':BUILD,'pid':proc.pid,
        'rss_mib':mem.rss/1048576,'private_mib':getattr(mem,'private',mem.vms)/1048576,
        'status':status,'idle_children':children,'idle_project_model_servers':idle_servers,'autostart_command':startup,'offline_smoke_passed':True,
        'tests':frozen['tests'],'exe_sha256':hashlib.sha256(exe.read_bytes()).hexdigest(),
        'module_sha256':current,'keep_alive':cfg['keep_alive'],'retrieval_sources':cfg['retrieval_sources'],
        'allow_course_answers':cfg['allow_course_answers']}
(ROOT/args.output).write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({k:report[k] for k in ('build','rss_mib','private_mib','offline_smoke_passed','idle_children')},indent=2))
