"""이미 검토한 벤치마크 출력 두 종류만 고정된 예상 코드와 대조하여 실행 시험.
일반 앱에는 생성 코드 실행 경로가 없습니다.
"""
import json,re,subprocess,sys
from pathlib import Path
from matlab_agent.config import ROOT,COURSE_DIR,load_config
from matlab_agent.matlab import matlab_quote,static_check
sys.stdout.reconfigure(encoding='utf-8')
data=json.loads((ROOT/'reports/model_benchmark.json').read_text(encoding='utf-8'))
expected={
 'options_problem':"opts=trainingOptions('sgdm','InitialLearnRate',0.0001,'MaxEpochs',3,'ExecutionEnvironment','cpu');",
 'lucy_problem':"imdsLucy=imageDatastore('petImages/Lucy','IncludeSubfolders',true,'LabelSource','foldernames');augLucy=augmentedImageDatastore([227227],imdsLucy,'ColorPreprocessing','gray2rgb');"
}
def normalized(code):return re.sub(r'\s+','',code.replace('...',''))
rows=[];folder=ROOT/'tests/검증 자료';folder.mkdir(exist_ok=True)
for item in data['records']:
    if item['case']=='missing_context':continue
    code=item['result']['code'];assert normalized(code)==expected[item['case']], '검토한 코드와 달라 실행을 보류합니다.'
    p=folder/(item['case']+'_'+item['mode']+'.m');p.write_text(code,encoding='utf-8');rows.append({'case':item['case'],'mode':item['mode'],'file':str(p)})
lines=[f"cd('{matlab_quote(COURSE_DIR)}');r=struct;"]  # petImages가 있는 수업 폴더
for i,row in enumerate(rows):
    path=matlab_quote(row['file']);lines.append(f"issues=checkcode('{path}','-id');");lines.append(Path(row['file']).read_text(encoding='utf-8'))
    if row['case']=='options_problem':lines.append("assert(opts.InitialLearnRate==0.0001 && opts.MaxEpochs==3);assert(strcmp(opts.ExecutionEnvironment,'cpu'));")
    else:lines.append("assert(numel(imdsLucy.Files)==32);assert(all(imdsLucy.Labels=='Lucy'));assert(isequal(augLucy.OutputSize,[227 227]));b=read(augLucy);assert(height(b)>0);")
    lines.append(f"r.case{i}=struct('case','{row['case']}','mode','{row['mode']}','passed',true,'issues',issues);")
lines.append(f"f=fopen('{matlab_quote(ROOT/'reports/generated_code_tests.json')}','w','n','UTF-8');fprintf(f,'%s',jsonencode(r));fclose(f);")
driver=folder/'run_reviewed_tests.m';driver.write_text('\n'.join(lines),encoding='utf-8')
p=subprocess.run([load_config()['matlab_exe'],'-wait','-batch',f"run('{matlab_quote(driver)}')"],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=240)
(ROOT/'reports/generated_code_tests.log').write_bytes(p.stdout);print('MATLAB exit',p.returncode);print(p.stdout.decode('utf-8','replace'));raise SystemExit(p.returncode)
