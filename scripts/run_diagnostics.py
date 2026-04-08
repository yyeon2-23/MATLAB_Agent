from pathlib import Path
import subprocess, json, datetime
from matlab_agent.processes import hidden_process_options
root=Path(__file__).resolve().parents[1]
config=json.loads((root/'config.json').read_text(encoding='utf-8-sig'))
exe=config['matlab_exe']
quote=lambda p: str(p).replace('\\','/').replace("'","''")
command=[exe,'-wait','-noFigureWindows','-batch',f"addpath('{quote(root/'scripts')}');matlab_diagnostics('{quote(root/'reports/matlab_diagnostics.json')}')"]
try:
 p=subprocess.run(command,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=240,**hidden_process_options())
 (root/'reports/matlab_diagnostics_run.log').write_bytes(p.stdout)
 result={'status':'success' if p.returncode==0 else 'failed','exit_code':p.returncode}
 print(p.stdout.decode('utf-8','replace'))
except subprocess.TimeoutExpired:
 result={'status':'failed','error':'240 second timeout'}
result.update(command=command,checked_at=datetime.datetime.now().astimezone().isoformat())
(root/'reports/matlab_diagnostics_status.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
if result['status']=='success':
 info=json.loads((root/'reports/matlab_diagnostics.json').read_text(encoding='utf-8'))
 config['matlab_release']='R'+info['release'].lstrip('R')
 (root/'config.json').write_text(json.dumps(config,ensure_ascii=False,indent=2),encoding='utf-8')
print(result)
