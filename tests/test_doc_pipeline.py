import csv,json,sqlite3
import pytest
from training.local_documents import DocParser,valid_reference_url
from training.data import approved_rows,content_hash,group_split

def valid_row():
    r={'id':'one','group_id':'training_options','review_status':'approved','training_allowed':True,'source_ids':['doc'],
       'messages':[{'role':'user','content':'MATLAB'}],
       'answer':{'status':'ready','code':'x=1;','missing_context':[],'source_ids':['doc'],'notes':[]}}
    r['verification']={'passed':True,'content_sha256':content_hash(r)}
    return r

def test_document_body_only_and_code_preserved():
    p=DocParser();p.feed('<html><title>API</title><nav>ignore</nav><main><h1>sum</h1><pre>a = sum(x);</pre><script>bad()</script><p>end</p></main><footer>ignore</footer></html>')
    assert p.found and 'a = sum(x);' in p.text
    assert 'bad()' not in p.text and 'ignore' not in p.text

@pytest.mark.parametrize('url',['http://www.mathworks.com/help/a.html','https://evil.example/help/a.html',
 'https://www.mathworks.com.evil.test/help/a.html','https://www.mathworks.com@evil.test/help/a.html',
 'https://www.mathworks.com/help/a.html?token=x','file:///help/a.html'])
def test_crawl_scope(url):assert not valid_reference_url(url)

def test_sqlite_and_csv_preserve_verified_rows(tmp_path):
    r=valid_row();p=tmp_path/'data.sqlite3'
    with sqlite3.connect(p) as db:
        db.execute('CREATE TABLE sft_examples(id TEXT,row_json TEXT)')
        db.execute('INSERT INTO sft_examples VALUES(?,?)',('one',json.dumps(r)))
    assert approved_rows(p)==[r]
    p=tmp_path/'data.csv'
    with p.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=['row_json']);w.writeheader();w.writerow({'row_json':json.dumps(r)})
    assert approved_rows(p)==[r]

def test_modified_answer_cannot_reuse_verification(tmp_path):
    r=valid_row();r['answer']['code']='x=99;'
    p=tmp_path/'data.jsonl';p.write_text(json.dumps(r),encoding='utf-8')
    with pytest.raises(ValueError,match='변경'):approved_rows(p)

def test_variants_cannot_override_group_split(tmp_path):
    r=valid_row();r['split']='test' if group_split(r['group_id'])!='test' else 'train'
    p=tmp_path/'data.jsonl';p.write_text(json.dumps(r),encoding='utf-8')
    with pytest.raises(ValueError,match='split'):approved_rows(p)

def test_real_corpus_is_consistent_and_heldout():
    from pathlib import Path
    corpus=Path(__file__).resolve().parents[1]/'training/corpus'
    if not (corpus/'approved_examples.jsonl').exists():pytest.skip('local generated corpus absent')
    sources=[approved_rows(corpus/p) for p in ('approved_examples.jsonl','sft_examples.csv','matlab_docs.sqlite3')]
    assert all({r['id'] for r in rows}=={r['id'] for r in sources[0]} for rows in sources)
    groups={s:{r['group_id'] for r in sources[0] if group_split(r['group_id'])==s} for s in ('train','validation','test')}
    assert all(groups.values())
    assert not (groups['train']&groups['test'] or groups['train']&groups['validation'] or groups['test']&groups['validation'])
