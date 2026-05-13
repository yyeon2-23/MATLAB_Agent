import json
import sqlite3
import pytest
from training.r2026a_corpus import import_docset
from matlab_agent.document_store import DocumentStore
from tests.test_r2026a_corpus import fixture_root


def reference_fixture(root, version='doc26a.test.r2026a', language='en'):
    folder = root/'docCatalog/referenceapi'
    folder.mkdir(parents=True,exist_ok=True)
    item = {'href':'ref/zeros.html','refentity':[{'type':'function','name':'zeros'}],
            'refpurpose':'Create an array of zeros','introduced':'R2006a',
            'syntaxgroup':[{'syntax':['A = zeros(n)','A = zeros(m,n)']}],
            'inputgroup':[{'inputs':[{'name':'n','purpose':'Matrix size','value':['positive integer'],'defaultvalue':'1'}]}],
            'outputs':[{'name':'A','purpose':'Zero matrix'}],
            'examples':[{'title':'Create matrix','url':'zeros.html#example'}],
            'seealso':[{'name':'ones','url':'ones.html'}]}
    data={'schemaVersion':'1.0','docVersion':version,'helpLocation':'matlab','refItems':[item]}
    path=folder/('matlab.json' if language=='en' else 'matlab_'+language+'.json')
    path.write_text(json.dumps(data,ensure_ascii=False),encoding='utf-8')
    return path


def test_installed_reference_import_preserves_facts_and_distinguishes_links(tmp_path):
    root=fixture_root(tmp_path);reference_fixture(root)
    report=import_docset(root,tmp_path/'out')
    assert report['status']=='local_reference'
    assert report['counts']['reference_items']==1
    assert report['counts']['reference_syntaxes']==2
    assert report['counts']['reference_argument_records']==2
    assert report['counts']['reference_example_links']==1
    assert report['counts']['full_document_pages']==0
    with sqlite3.connect(tmp_path/'out/documentation.sqlite3') as db:
        raw=json.loads(db.execute('SELECT raw_json FROM reference_items').fetchone()[0])
        assert raw['inputgroup'][0]['inputs'][0]['defaultvalue']=='1'
        assert db.execute("SELECT count(*) FROM edges WHERE predicate='has_input'").fetchone()[0]==1
        assert db.execute("SELECT count(*) FROM edges WHERE predicate='has_output'").fetchone()[0]==1
        assert db.execute("SELECT count(*) FROM edges WHERE predicate='see_also'").fetchone()[0]==1
    result=DocumentStore(tmp_path/'out/documentation.sqlite3').retrieve('zeros n',budget=700)
    assert result[0]['kind']=='local_reference'
    assert 'A = zeros(n)' in result[0]['text']
    assert sum(len(x['text']) for x in result)<=700
    assert all('Example reference' not in x['text'] for x in result)


@pytest.mark.parametrize('version',['doc26b.test.r2026b','doc25b.test.r2025b','','R2026a-unconfirmed'])
def test_reference_release_checked_before_replacing_database(tmp_path,version):
    root=fixture_root(tmp_path);out=tmp_path/'out'
    import_docset(root,out)
    original=(out/'documentation.sqlite3').read_bytes()
    reference_fixture(root,version)
    with pytest.raises(ValueError,match='release/schema'):import_docset(root,out)
    assert original==(out/'documentation.sqlite3').read_bytes()


def test_translations_do_not_duplicate_syntax_and_korean_query_uses_korean_source(tmp_path):
    root=fixture_root(tmp_path);reference_fixture(root);reference_fixture(root,language='ko_KR')
    import_docset(root,tmp_path/'out')
    result=DocumentStore(tmp_path/'out/documentation.sqlite3').retrieve('zeros 행렬')
    syntax=[r for r in result if 'A = zeros(n)' in r['text']]
    assert len(syntax)==1
    assert ':ko_KR:' in syntax[0]['chunk_id']


def test_actual_help_gets_space_even_with_large_course_chunk(tmp_path):
    from matlab_agent.knowledge import Knowledge
    root=fixture_root(tmp_path);reference_fixture(root)
    import_docset(root,tmp_path/'out')
    knowledge=Knowledge({'sources':[{'source_id':'course','retrieval_allowed':True}],
                         'chunks':[{'source_id':'course','chunk_id':'c','text':'zeros '*300}], 'edges':[]},
                        [],DocumentStore(tmp_path/'out/documentation.sqlite3'))
    result=knowledge.retrieve('zeros',budget=1000)
    assert result[0]['kind']=='local_reference'
    assert 'A = zeros(n)' in result[0]['text']
    assert sum(len(r['text']) for r in result)<=1000


def test_unqualified_core_function_does_not_select_a_toolbox_overload(tmp_path):
    root=fixture_root(tmp_path);reference_fixture(root)
    (root/'parallel').mkdir()
    manifest=json.loads((root/'docset.json').read_text())
    manifest['documentation_set']['product_list'].append({'product':{'help_location':'parallel','display_name':'Parallel'}})
    (root/'docset.json').write_text(json.dumps(manifest))
    data={'schemaVersion':'1.0','docVersion':'doc26a.test.r2026a','helpLocation':'parallel',
          'refItems':[{'href':'ref/gpuarray.zeros.html','refentity':[{'name':'zeros'},{'name':'gpuArray.zeros'}],
                       'syntaxgroup':[{'syntax':['A = zeros(n,"gpuArray")']}]}]}
    (root/'docCatalog/referenceapi/parallel.json').write_text(json.dumps(data))
    import_docset(root,tmp_path/'out');store=DocumentStore(tmp_path/'out/documentation.sqlite3')
    normal=store.retrieve('zeros')
    assert normal[0]['product']=='matlab'
    assert not any(r['product']=='parallel' for r in normal)
    qualified=store.retrieve('zeros gpuArray')
    assert qualified[0]['product']=='parallel'

def test_reference_signatures_include_input_types_without_following_example_links(tmp_path):
    root=fixture_root(tmp_path);reference_fixture(root)
    import_docset(root,tmp_path/'out')
    result=DocumentStore(tmp_path/'out/documentation.sqlite3').retrieve('zeros',budget=1200)
    assert 'Input n: positive integer' in result[0]['text']
    assert 'Output A: Zero matrix' in result[0]['text']
    assert all('See also:' not in r['text'] for r in result)
