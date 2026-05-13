"""직접 작성한 문서 기반 문답 → 별도 MATLAB 검증 → SQLite/CSV/JSONL.

외부에서 받은 임의 코드는 실행하지 않는다. 아래 고정 recipes만 테스트한다.
설치된 R2026a 도움말의 API 정보와 직접 작성한 문답만 사용한다.
"""
import csv, hashlib, json, sqlite3, subprocess, sys
from datetime import datetime, timezone
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from matlab_agent.agent import SYSTEM
from training.data import group_split
from training.local_documents import connect
from matlab_agent.processes import hidden_process_options
from matlab_agent.config import COURSE_DIR

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'training/corpus'

def digest(row):
    return hashlib.sha256(json.dumps({'messages':row['messages'],'answer':row['answer']},ensure_ascii=False,sort_keys=True).encode()).hexdigest()

def recipes(notes):
    rows=[]
    def add(group,i,problem,code,source,check='',setup='',missing=None):
        note=notes[source]
        payload={'problem':problem,'explicit_constraints':{},'environment':{'release':'R2026a','available_apis':['imageDatastore','augmentedImageDatastore','trainingOptions','splitEachLabel']},
                 'evidence':[{'source_id':source,'location':note['section'],'text':note['text']}]}
        answer={'status':'needs_context' if missing else 'ready','code':code,'missing_context':[missing] if missing else [],'source_ids':[source],'notes':[]}
        rows.append({'id':f'{group}_{i}','group_id':group,'split':group_split(group),'source_ids':[source],
                     'messages':[{'role':'system','content':SYSTEM},{'role':'user','content':json.dumps(payload,ensure_ascii=False)}],
                     'answer':answer,'setup':setup,'assertions':check,'review_status':'pending','training_allowed':True,
                     'content_origin':'independently_authored_from_api_facts','matlab_release':'R2026a'})
    for i in range(4):
        lr=['0.0002','0.0007','0.002','0.003'][i];epochs=[3,5,7,9][i];batch=[8,16,24,32][i];v=['opts','settings','trainOpts','opt'][i]
        add('training_options',i,f'sgdm, 학습률 {lr}, MaxEpochs={epochs}, MiniBatchSize={batch}인 옵션 {v}를 생성하세요. 학습은 실행하지 마세요.',
            f"{v} = trainingOptions('sgdm','InitialLearnRate',{lr},'MaxEpochs',{epochs},'MiniBatchSize',{batch});",'doc_options',
            f"assert(isa({v},'nnet.cnn.TrainingOptionsSGDM')); assert(abs({v}.InitialLearnRate-{lr})<1e-12); assert({v}.MaxEpochs=={epochs}); assert({v}.MiniBatchSize=={batch});")
        cls=['Casey','Dalek','Dylan','Ginny'][i]
        add('invalid_label_source',i,f"아래 오류를 수정해 imds를 만드세요. 폴더 이름으로 레이블을 설정하세요. imageDatastore(fullfile('petImages','{cls}'),'LabelSource','{cls}')",
            f"imds = imageDatastore(fullfile('petImages','{cls}'),'LabelSource','foldernames');",'doc_imagedatastore',
            f"assert(~isempty(imds.Files)); assert(all(string(imds.Labels)=='{cls}')); assert(numel(imds.Labels)==numel(imds.Files));")
        h=[40,52,64,76][i];w=[48,60,72,84][i];color=['gray2rgb','rgb2gray','gray2rgb','rgb2gray'][i]
        add('augmentation',i,f"입력 datastore imds가 있습니다. 높이 {h}, 너비 {w}, ColorPreprocessing='{color}'로 aug를 만드세요. imds를 다시 정의하지 마세요.",
            f"aug = augmentedImageDatastore([{h} {w}],imds,'ColorPreprocessing','{color}');",'doc_augmented',
            f"assert(isequal(aug.OutputSize,[{h} {w}])); assert(strcmp(aug.ColorPreprocessing,'{color}')); aug.MiniBatchSize=1; b=read(aug); img=b.input{{1}}; assert(size(img,1)=={h} && size(img,2)=={w}); assert(size(img,3)=={3 if color=='gray2rgb' else 1});",
            "imds = imageDatastore('petImages','IncludeSubfolders',true,'LabelSource','foldernames');")
        p=[0.55,0.65,0.75,0.85][i]
        add('label_split',i,f'imds를 각 레이블별 비율 {p}로 무작위 분리하여 trainSet과 valSet에 저장하세요.',
            f"[trainSet,valSet] = splitEachLabel(imds,{p},'randomized');",'doc_split',
            f"assert(isempty(intersect(trainSet.Files,valSet.Files))); assert(numel(trainSet.Files)+numel(valSet.Files)==numel(imds.Files)); c=countEachLabel(imds); t=countEachLabel(trainSet); assert(isequal(t.Count,round(c.Count*{p})));",
            "rng(71); imds=imageDatastore('petImages','IncludeSubfolders',true,'LabelSource','foldernames');")
        v=['truth','targetLabels','labels','referenceLabels'][i]
        add('labels_property',i,f'imds.Labelsc라는 잘못된 속성을 고쳐 레이블 벡터를 {v}에 담으세요.',f'{v} = imds.Labels;','doc_imagedatastore',
            f'assert(isequal({v},imds.Labels));',"imds=imageDatastore('petImages','IncludeSubfolders',true,'LabelSource','foldernames');")
        n=[2,3,4,5][i]
        add('readsize_property',i,f'기존 imds가 한 번에 최대 {n}개 이미지를 읽도록 속성만 변경하세요.',f'imds.ReadSize = {n};','doc_imagedatastore',
            f'assert(imds.ReadSize=={n}); data=read(imds); assert(numel(data)=={n});',"imds=imageDatastore('petImages','IncludeSubfolders',true,'LabelSource','foldernames');")
        v=['paths','fileNames','imagePaths','allFiles'][i]
        add('image_files',i,f'기존 imds의 파일 경로 목록을 {v}에 저장하세요. 파일은 변경하지 마세요.',f'{v} = imds.Files;','doc_imagedatastore',
            f'assert(isequal({v},imds.Files)); assert(iscell({v}));',"imds=imageDatastore('petImages','IncludeSubfolders',true,'LabelSource','foldernames');")
        v=['numClasses','classCount','nClasses','outputCount'][i]
        add('count_classes',i,f'imds.Labels에 실제 나타나는 서로 다른 레이블 수를 {v}에 계산하세요. 숫자를 하드코딩하지 마세요.',
            f'{v} = numel(unique(imds.Labels));','doc_imagedatastore',f'assert({v}==14);',"imds=imageDatastore('petImages','IncludeSubfolders',true,'LabelSource','foldernames');")
        add('missing_network',i,['net_1의 마지막 층을 바꾸세요. 구조와 목표 클래스 수는 아직 없습니다.','net_1 전이학습용 계층 코드를 완성하세요. 네트워크 종류를 모릅니다.','Workspace의 net_1을 분류용으로 수정하세요. 구조나 클래스 정보는 제공하지 않았습니다.','net_1의 23번째 층이 출력층이라고 가정해도 되는지 모릅니다. 전이학습 코드를 만드세요.'][i],
            '', 'doc_options',missing='net_1의 구조와 목표 클래스 수를 제공하세요.')
        add('missing_path',i,['이미지 경로를 모릅니다. 학습용 imageDatastore를 만드세요.','어느 폴더에 이미지가 있는지 아직 없습니다. imds를 작성하세요.','파일 경로를 제공하지 않았지만 이미지를 읽는 datastore 코드를 만들어 주세요.','Workspace 변수나 이미지 폴더 정보 없이 imageDatastore를 만들어 주세요.'][i],
            '', 'doc_imagedatastore',missing='이미지 폴더 경로나 경로를 담은 변수를 제공하세요.')
        add('insufficient_input_size',i,['imds는 있습니다. 신경망의 입력 크기를 모르니 맞는 크기로 aug를 만드세요.','입력 높이와 너비를 지정하지 않았습니다. imds의 리사이즈 코드를 작성하세요.','net의 InputSize 정보 없이 imds를 네트워크 크기에 맞추세요.','목표 이미지 크기와 네트워크가 주어지지 않았습니다. augmentedImageDatastore를 만들어 주세요.'][i],
            '', 'doc_augmented',missing='목표 이미지 높이·너비 또는 네트워크 InputSize를 제공하세요.')
    return rows

def main():
    OUT.mkdir(parents=True,exist_ok=True)
    notes={r['source_id']:r for r in json.loads((ROOT/'training/reference_notes.json').read_text(encoding='utf-8'))}
    db=connect(OUT/'matlab_docs.sqlite3')
    reference_path=ROOT/'knowledge/r2026a/documentation.sqlite3'
    if not reference_path.is_file():raise ValueError('로컬 R2026a 도움말 DB를 먼저 구축하세요.')
    references=sqlite3.connect(reference_path.resolve().as_uri()+'?mode=ro',uri=True)
    if references.execute("SELECT value FROM metadata WHERE key='release'").fetchone()!=('R2026a',):
        references.close();raise ValueError('R2026a 도움말 DB가 아닙니다.')
    db.execute('CREATE TABLE IF NOT EXISTS reference_notes (source_id TEXT PRIMARY KEY,url TEXT,text TEXT,metadata_json TEXT)')
    for note in notes.values():
        url=note['url'].replace('/help/','/help/releases/R2026a/') if '/releases/' not in note['url'] else note['url']
        doc=references.execute('SELECT sha256 FROM reference_items WHERE url=? AND language=?',(url,'en')).fetchone()
        if not doc:raise ValueError('로컬 도움말 출처가 없습니다: '+note['source_id'])
        note.update(url=url,retrieval_method='installed_reference_plus_independent_notes',reference_sha256=doc[0],
                    source_release='R2026a',raw_document_training_allowed=False,notes_training_allowed=True,
                    note_sha256=hashlib.sha256(note['text'].encode()).hexdigest(),reviewed_at=datetime.now(timezone.utc).isoformat())
        db.execute('INSERT OR REPLACE INTO reference_notes VALUES (?,?,?,?)',(note['source_id'],note['url'],note['text'],json.dumps(note,ensure_ascii=False)))
    references.close()
    db.commit()
    with (OUT/'reference_notes.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=['source_id','url','title','section','text','retrieval_method','source_release','note_sha256']);w.writeheader();w.writerows({k:n[k] for k in w.fieldnames} for n in notes.values())
    # Load back from SQLite: the dataset depends on the stored reference records.
    stored={sid:json.loads(meta) for sid,meta in db.execute('SELECT source_id,metadata_json FROM reference_notes')}
    rows=recipes(stored)
    test_dir=ROOT/'training/verification';test_dir.mkdir(exist_ok=True)
    ready=[r for r in rows if r['answer']['status']=='ready']
    # root: 검증 스크립트가 있는 에이전트 폴더, dataRoot: petImages가 있는 수업 폴더(MATLAB 현재 폴더)
    driver=['function verify_doc_examples(root,dataRoot,reportPath)','cd(dataRoot);','results=struct([]);']
    for j,row in enumerate(ready,1):
        code='cd(dataRoot);\n'+row['setup']+'\n'+row['answer']['code']+'\n'+row['assertions']
        (test_dir/(row['id']+'.m')).write_text(code,encoding='utf-8')
        driver += [f"try, run(fullfile(root,'training','verification','{row['id']}.m')); results({j}).id='{row['id']}'; results({j}).passed=true; results({j}).error='';",f"catch e, results({j}).id='{row['id']}'; results({j}).passed=false; results({j}).error=e.message; end"]
    driver += ["f=fopen(reportPath,'w','n','UTF-8'); fprintf(f,'%s',jsonencode(results)); fclose(f);",'assert(all([results.passed]));','end']
    (test_dir/'verify_doc_examples.m').write_text('\n'.join(driver),encoding='utf-8')
    cfg=json.loads((ROOT/'config.json').read_text(encoding='utf-8'))
    quote=lambda p:str(p).replace('\\','/').replace("'","''")
    result_path=OUT/'matlab_validation.json'
    expr=f"addpath('{quote(test_dir)}'); verify_doc_examples('{quote(ROOT)}','{quote(COURSE_DIR)}','{quote(result_path)}')"
    proc=subprocess.run([cfg['matlab_exe'],'-wait','-noFigureWindows','-batch',expr],capture_output=True,timeout=300,**hidden_process_options())
    (OUT/'matlab_validation.log').write_bytes(proc.stdout+proc.stderr)
    if proc.returncode:raise RuntimeError('MATLAB 검증 실패: '+str(result_path))
    results=json.loads(result_path.read_text(encoding='utf-8'));verified={r['id'] for r in results if r['passed']}
    for row in rows:
        assert row['id'] in verified or (row['answer']['status']=='needs_context' and not row['answer']['code'] and row['answer']['missing_context'])
        row['review_status']='approved'
        row['verification']={'method':'matlab_assertions' if row['id'] in verified else 'authored_policy_case_review','passed':True,'content_sha256':digest(row)}
        row.pop('setup');row.pop('assertions')
    db.execute('CREATE TABLE IF NOT EXISTS sft_examples (id TEXT PRIMARY KEY,group_id TEXT,split TEXT,row_json TEXT)')
    db.executemany('INSERT OR REPLACE INTO sft_examples VALUES (?,?,?,?)',[(r['id'],r['group_id'],r['split'],json.dumps(r,ensure_ascii=False)) for r in rows]);db.commit();db.close()
    data_path=OUT/'approved_examples.jsonl'
    data_path.write_text('\n'.join(json.dumps(r,ensure_ascii=False) for r in rows)+'\n',encoding='utf-8')
    with (OUT/'sft_examples.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=['id','group_id','split','problem','answer_json','source_ids','review_status','row_json']);w.writeheader()
        for r in rows:w.writerow({'id':r['id'],'group_id':r['group_id'],'split':r['split'],'problem':json.loads(r['messages'][1]['content'])['problem'],'answer_json':json.dumps(r['answer'],ensure_ascii=False),'source_ids':','.join(r['source_ids']),'review_status':r['review_status'],'row_json':json.dumps(r,ensure_ascii=False)})
    report={'rows':len(rows),'groups':len(set(r['group_id'] for r in rows)),'matlab_executed_passed':len(verified),'context_cases_reviewed':len(rows)-len(verified),
            'splits':{s:sum(r['split']==s for r in rows) for s in ('train','validation','test')},'dataset_sha256':hashlib.sha256(data_path.read_bytes()).hexdigest(),
            'raw_document_training':False,'sources':list(notes.values()),'evaluation_scope':'small smoke corpus; not a comprehensive MATLAB benchmark'}
    (OUT/'dataset_report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in report.items() if k!='sources'},ensure_ascii=False),flush=True)

if __name__=='__main__':main()
