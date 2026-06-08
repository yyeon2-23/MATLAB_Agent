from pathlib import Path
import subprocess,json,sys
sys.stdout.reconfigure(encoding='utf-8')
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
from matlab_agent.config import COURSE_DIR,load_config
quote=lambda p:str(p).replace('\\','/').replace("'","''")
# 수업 자료(petImages, harper.jpg)는 COURSE_DIR, 스크립트와 보고서는 에이전트 폴더에 있다.
expr=f"addpath('{quote(root/'scripts')}');test_course_material('{quote(COURSE_DIR)}','{quote(root/'reports/course_test.json')}')"
p=subprocess.run([load_config()['matlab_exe'],'-wait','-batch',expr],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=240)
(root/'reports/course_test.log').write_bytes(p.stdout)
print('exit',p.returncode);print(p.stdout.decode('utf-8','replace'))
raise SystemExit(p.returncode)
