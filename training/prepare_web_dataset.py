"""실제 수집 DB의 관련 문단 + 검증된 자체 문답을 새 학습 DB로 결합."""
import csv,hashlib,json,sqlite3
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from training.data import approved_rows,content_hash,group_split

ROOT=Path(__file__).resolve().parents[1]
SYMBOLS={'training_options':'trainOpts = trainingOptions','invalid_label_source':'imds = imageDatastore',
         'augmentation':'augimdsTrain = augmentedImageDatastore','label_split':'[imdsTrain,imdsValidation,imdsTest]',
         'labels_property':'classNames = categories(imds.Labels)','image_files':'numTestObservations = numel',
         'count_classes':'numClasses = numel','missing_network':'newLearnableLayer = fullyConnectedLayer',
         'missing_path':'imds = imageDatastore','insufficient_input_size':'inputSize = net.Layers'}

def main():
    folder=ROOT/'training/web_corpus';source=folder/'official_examples.sqlite3'
    with sqlite3.connect(source) as db:
        docs=[dict(zip(['source_id','url','path','revision','sha256','text','metadata_json'],r)) for r in db.execute('SELECT * FROM documents ORDER BY path')]
    parent=ROOT/'training/corpus/approved_examples.jsonl';rows=approved_rows(parent);selected=[]
    for r in rows:
        symbol=SYMBOLS.get(r['group_id'])
        if not symbol:continue
        matches=[d for d in docs if symbol in d['text']]
        if not matches:raise ValueError('실제 수집 문서에 관련 API가 없습니다: '+symbol)
        doc=matches[0];start=doc['text'].index(symbol);excerpt=doc['text'][start:start+280]
        payload=json.loads(r['messages'][1]['content'])
        payload['evidence'].append({'source_id':doc['source_id'],'location':doc['path'],'text':excerpt})
        parent_hash=content_hash(r)
        r['messages'][1]['content']=json.dumps(payload,ensure_ascii=False)
        r['source_ids'].append(doc['source_id'])
        r['web_source']={k:doc[k] for k in ('source_id','url','revision','sha256')}
        r['verification'].update(parent_content_sha256=parent_hash,content_sha256=content_hash(r),
                                 evidence_review='fixed API anchor checked; problem and verified answer unchanged')
        selected.append(r)
    dest=folder/'training.sqlite3'
    with sqlite3.connect(dest) as db:
        db.execute('CREATE TABLE IF NOT EXISTS sft_examples (id TEXT PRIMARY KEY,group_id TEXT,split TEXT,row_json TEXT)')
        db.executemany('INSERT OR REPLACE INTO sft_examples VALUES (?,?,?,?)',[(r['id'],r['group_id'],group_split(r['group_id']),json.dumps(r,ensure_ascii=False)) for r in selected])
    jsonl=folder/'approved_web_examples.jsonl'
    jsonl.write_text('\n'.join(json.dumps(r,ensure_ascii=False) for r in selected)+'\n',encoding='utf-8')
    with (folder/'training_examples.csv').open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=['id','group_id','split','source_url','problem','answer_json','row_json']);writer.writeheader()
        for r in selected:writer.writerow({'id':r['id'],'group_id':r['group_id'],'split':r['split'],'source_url':r['web_source']['url'],
             'problem':json.loads(r['messages'][1]['content'])['problem'],'answer_json':json.dumps(r['answer'],ensure_ascii=False),'row_json':json.dumps(r,ensure_ascii=False)})
    report={'rows':len(selected),'splits':{s:sum(r['split']==s for r in selected) for s in ('train','validation','test')},
            'source_db_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),'parent_dataset_sha256':hashlib.sha256(parent.read_bytes()).hexdigest(),
            'dataset_sha256':hashlib.sha256(jsonl.read_bytes()).hexdigest(),'web_records_used':len({r['web_source']['source_id'] for r in selected}),
            'answer_verification':'same MATLAB-tested answers and policy cases; new evidence reviewed by fixed API anchor; not raw document pretraining'}
    (folder/'dataset_report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(report,ensure_ascii=False))

if __name__=='__main__':main()
