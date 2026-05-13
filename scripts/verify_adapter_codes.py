"""검토한 고정 함수 호출만 별도 MATLAB 프로세스에서 검증한다."""
import json,re,subprocess,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from matlab_agent.config import ROOT,COURSE_DIR,load_config
from matlab_agent.matlab import matlab_quote

ALLOWED={
 "opts=trainingOptions('sgdm','InitialLearnRate',0.0001,'MaxEpochs',3,'ExecutionEnvironment','cpu');",
 "imdsLucy=imageDatastore('petImages/Lucy','IncludeSubfolders',true,'LabelSource','foldernames');augLucy=augmentedImageDatastore([227227],imdsLucy,'ColorPreprocessing','gray2rgb');",
 "[imdsLucy,augLucy]=imageDatastore('petImages/Lucy','IncludeSubfolders',true,'LabelSource','foldernames'),augLucy=augmentedImageDatastore([227227],[],augLucy,'ColorPreprocessing','gray2rgb');"
}

def main():
    rows=json.loads((ROOT/'reports/adapter_benchmark.json').read_text(encoding='utf-8'))
    folder=ROOT/'tests/검증 자료';folder.mkdir(exist_ok=True)
    lines=[f"cd('{matlab_quote(COURSE_DIR)}'); results=struct([]);"]  # petImages가 있는 수업 폴더
    index=0
    for row in rows:
        code=row.get('result',{}).get('code','')
        if not code:continue
        normalized=re.sub(r'\s+','',code.replace('...',''))
        if normalized not in ALLOWED:raise ValueError('검토하지 않은 코드: 자동 실행하지 않습니다.')
        index+=1
        checks="assert(opts.InitialLearnRate==0.0001 && opts.MaxEpochs==3); assert(strcmp(opts.ExecutionEnvironment,'cpu'));" if row['case']=='options_problem.txt' else "assert(numel(imdsLucy.Files)==32); assert(all(imdsLucy.Labels=='Lucy')); assert(isequal(augLucy.OutputSize,[227 227])); t=read(augLucy); assert(height(t)>0);"
        lines += [f"results({index}).backend='{row['backend']}'; results({index}).testcase='{row['case']}';",'try',code,checks,
                  f"results({index}).passed=true; results({index}).error='';",f"catch e, results({index}).passed=false; results({index}).error=e.message; end"]
    dest=ROOT/'reports/adapter_execution.json'
    lines.append(f"f=fopen('{matlab_quote(dest)}','w','n','UTF-8'); fprintf(f,'%s',jsonencode(results)); fclose(f);")
    script=folder/'run_reviewed_adapter_tests.m';script.write_text('\n'.join(lines),encoding='utf-8')
    proc=subprocess.run([load_config()['matlab_exe'],'-wait','-batch',f"run('{matlab_quote(script)}')"],capture_output=True,timeout=240)
    (ROOT/'reports/adapter_execution.log').write_bytes(proc.stdout+proc.stderr)
    if proc.returncode:raise SystemExit(proc.returncode)
    print(dest.read_text(encoding='utf-8'))

if __name__=='__main__':main()
