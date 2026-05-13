import json
import sqlite3
import pytest
from training.r2026a_corpus import import_docset, local_target, release_markers
from training.local_documents import valid_reference_url
from matlab_agent.document_store import DocumentStore


def fixture_root(tmp_path, release='R2026a'):
    root = tmp_path / 'help'
    (root / 'matlab/ref').mkdir(parents=True)
    (root / 'docset.json').write_text(json.dumps({'documentation_set': {
        'release': release, 'product_list': [{'product': {'help_location': 'matlab', 'display_name': 'MATLAB'}}]
    }}), encoding='utf-8')
    (root / 'matlab/helpfuncbycat.xml').write_text('''<toc><tocitem target="arrays.html">Arrays
      <tocitem target="ref/zeros.html"><name>zeros</name><purpose>Create array of zeros</purpose></tocitem>
      <tocitem target="ref/ones.html"><name>ones</name><purpose>Create array of ones</purpose></tocitem>
      </tocitem></toc>''', encoding='utf-8')
    return root


def test_catalog_is_not_full_documentation_or_training(tmp_path):
    root = fixture_root(tmp_path)
    out = tmp_path / 'out'
    report = import_docset(root, out)
    assert report['status'] == 'catalog_only'
    assert report['counts']['api_catalog'] == 2
    assert report['counts']['full_document_pages'] == 0
    assert not report['full_documentation_complete'] and not report['training_started']
    with sqlite3.connect(out / 'documentation.sqlite3') as db:
        assert db.execute('SELECT sum(training_allowed) FROM documents').fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM edges WHERE predicate='in_category'").fetchone()[0] == 2
        assert db.execute("SELECT count(*) FROM documents WHERE release!='R2026a'").fetchone()[0] == 0
    result = DocumentStore(out / 'documentation.sqlite3').retrieve('zeros')
    assert 'zeros' in result[0]['text']
    assert result[0]['kind'] == 'api_catalog' and 'summary only' in result[0]['text']
    assert result[0]['graph_evidence'][0]['predicate'] == 'in_category'
    assert 'Official categories: Arrays' in result[0]['text']
    assert not DocumentStore(out / 'documentation.sqlite3').retrieve('zeros', release='R2026b')
    assert not DocumentStore(out / 'documentation.sqlite3').retrieve('zeros', budget=2)


@pytest.mark.parametrize('release', ['R2025b', 'R2026b', '', None])
def test_wrong_release_rejected_before_writing(tmp_path, release):
    root = fixture_root(tmp_path, release)
    with pytest.raises(ValueError, match='R2026a'):
        import_docset(root, tmp_path / 'out')
    assert not (tmp_path / 'out').exists()


def test_rebuild_is_atomic_and_conflict_cannot_replace_existing_db(tmp_path):
    root = fixture_root(tmp_path)
    out = tmp_path / 'out'
    import_docset(root, out)
    before = (out / 'documentation.sqlite3').read_bytes()
    (root / 'matlab/ref/bad.html').write_text('<meta name="release" content="R2026b"><main>' + 'Incorrect release. ' * 30 + '</main>')
    with pytest.raises(ValueError, match='Conflicting release'):
        import_docset(root, out)
    assert (out / 'documentation.sqlite3').read_bytes() == before
    assert not list(out.glob('building-*'))


def test_full_page_indexed_separately_and_search_is_read_only(tmp_path):
    root = fixture_root(tmp_path)
    (root / 'matlab/ref/zeros.html').write_text('<html><title>zeros documentation</title><main><pre>A = zeros(3);</pre><p>' + 'Create a numeric array with zero elements. ' * 12 + '</p></main></html>')
    out = tmp_path / 'out'
    report = import_docset(root, out)
    assert report['counts']['full_document_pages'] == 1
    store = DocumentStore(out / 'documentation.sqlite3')
    before = (out / 'documentation.sqlite3').read_bytes()
    result = store.retrieve('zeros") OR * NOT (')
    assert result[0]['kind'] == 'documentation'
    assert 'A = zeros(3);' in result[0]['text']
    assert (out / 'documentation.sqlite3').read_bytes() == before


@pytest.mark.parametrize('target', ['../R2026b/ref/a.html', '%2e%2e/a.html', 'https://evil/a.html', '//evil/a.html', '/a.html', r'..\a.html', 'C:/a.html'])
def test_catalog_targets_cannot_escape_release(target):
    assert local_target('matlab', target) is None


def test_history_mentions_are_not_release_metadata():
    assert not release_markers('<p>Introduced in R2020a; improved in R2026a. Beginning in release R2009a.</p>')
    assert release_markers('<meta name="release" content="R2026a">') == {'R2026a'}
    assert release_markers('<meta content="R2026b" name="release">') == {'R2026b'}


@pytest.mark.parametrize('path', ['/help/matlab/index.html', '/help/releases/R2025b/matlab/index.html',
                                 '/help/releases/R2026a/../R2026b/matlab/index.html',
                                 '/help/releases/R2026a/%2e%2e/R2026b/index.html'])
def test_reference_url_rejects_unpinned_and_other_release(path):
    assert not valid_reference_url('https://www.mathworks.com' + path)


def test_reference_url_accepts_exact_release_scope():
    assert valid_reference_url('https://www.mathworks.com/help/releases/R2026a/matlab/ref/zeros.html')


def test_knowledge_integration_respects_total_budget_and_disabled_search(tmp_path):
    from matlab_agent.knowledge import Knowledge
    root = fixture_root(tmp_path)
    import_docset(root, tmp_path / 'out')
    store = DocumentStore(tmp_path / 'out/documentation.sqlite3')
    index = {'sources': [{'source_id': 'course', 'retrieval_allowed': True}],
             'chunks': [{'source_id': 'course', 'chunk_id': 'one', 'text': 'zeros creates a matrix'}], 'edges': []}
    knowledge = Knowledge(index, [], store)
    result = knowledge.retrieve('zeros', budget=400)
    assert any(r['source_id'].startswith('r2026a_doc_') for r in result)
    assert sum(len(r['text']) for r in result) <= 400
    assert knowledge.retrieve('zeros', mode='none') == []
    assert all(r['source_id']=='course' for r in knowledge.retrieve('zeros',release='R2026b'))
