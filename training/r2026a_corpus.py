"""Index an official, locally installed R2026a docset; never fetch web pages.

Catalogue descriptions are explicitly distinguished from full documentation.
Rebuild into a temporary database and atomically replace only after validation.
"""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import sqlite3
import tempfile
from urllib.parse import unquote, urlsplit
import xml.etree.ElementTree as ET

from training.local_documents import DocParser, release_markers
from training.reference_help import import_reference_help

RELEASE = 'R2026a'
BASE = f'https://www.mathworks.com/help/releases/{RELEASE}/'
ROOT = Path(__file__).resolve().parents[1]

SCHEMA = """
PRAGMA foreign_keys=ON;
CREATE TABLE metadata(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE sources(
 id TEXT PRIMARY KEY, path TEXT NOT NULL, sha256 TEXT NOT NULL,
 release TEXT NOT NULL CHECK(release='R2026a'), kind TEXT NOT NULL);
CREATE TABLE documents(
 id INTEGER PRIMARY KEY, source_id TEXT NOT NULL REFERENCES sources(id),
 key TEXT NOT NULL UNIQUE, product TEXT NOT NULL, title TEXT NOT NULL,
 url TEXT NOT NULL, text TEXT NOT NULL,
 release TEXT NOT NULL CHECK(release='R2026a'),
 kind TEXT NOT NULL CHECK(kind IN ('api_catalog','documentation','local_reference')),
 reference_id TEXT, section TEXT NOT NULL DEFAULT '', language TEXT NOT NULL DEFAULT 'en',
 training_allowed INTEGER NOT NULL DEFAULT 0 CHECK(training_allowed=0));
CREATE TABLE reference_items(
 id TEXT PRIMARY KEY, source_id TEXT NOT NULL REFERENCES sources(id),
 product TEXT NOT NULL, language TEXT NOT NULL, url TEXT NOT NULL, sha256 TEXT NOT NULL, raw_json TEXT NOT NULL);
CREATE TABLE reference_entities(name TEXT COLLATE NOCASE NOT NULL, reference_id TEXT NOT NULL REFERENCES reference_items(id),
 PRIMARY KEY(name,reference_id));
CREATE INDEX reference_chunks ON documents(reference_id);
CREATE VIRTUAL TABLE search USING fts5(title, text, content='documents', content_rowid='id');
CREATE TABLE nodes(id TEXT PRIMARY KEY, kind TEXT NOT NULL, name TEXT NOT NULL);
CREATE TABLE edges(
 subject TEXT NOT NULL REFERENCES nodes(id), predicate TEXT NOT NULL,
 object TEXT NOT NULL REFERENCES nodes(id), source_id TEXT NOT NULL REFERENCES sources(id),
 PRIMARY KEY(subject,predicate,object,source_id));
CREATE INDEX document_product ON documents(product,kind);
CREATE INDEX edge_subject ON edges(subject);
"""


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def local_target(product, target):
    """Accept relative docset links, not URLs or paths escaping the docset."""
    p = urlsplit(target)
    if p.scheme or p.netloc or p.query or not p.path or p.path.startswith('/'):
        return None
    path = PurePosixPath(product) / unquote(p.path)
    if '..' in path.parts or '\\' in str(path) or ':' in str(path):
        return None
    return str(path) if path.suffix.lower() == '.html' else None


def verify_docset(root):
    root = Path(root).resolve(strict=True)
    raw = (root / 'docset.json').read_bytes()
    info = json.loads(raw)['documentation_set']
    if info.get('release') != RELEASE:
        raise ValueError('Only a docset.json declaring R2026a is accepted')
    products = {}
    for item in info.get('product_list', []):
        product = item['product']
        location = product.get('help_location', '')
        if re.fullmatch(r'[A-Za-z0-9_-]+', location):
            folder = (root / location).resolve()
            if folder.is_dir() and folder.is_relative_to(root):
                products[location] = product.get('display_name', location)
    if not products:
        raise ValueError('No product folders from the release manifest are present')
    return root, raw, products


def import_docset(docroot, output):
    root, manifest, products = verify_docset(docroot)
    output = Path(output).resolve()
    if output.is_relative_to(root):
        raise ValueError('Output must be outside the original documentation directory')
    output.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix='building-', suffix='.sqlite3', dir=output)
    os.close(fd)
    db = sqlite3.connect(temporary)
    counts = {'catalog_files': 0, 'html_seen': 0, 'html_skipped': 0}
    try:
        db.executescript(SCHEMA)
        db.executemany('INSERT INTO metadata VALUES (?,?)', [
            ('release', RELEASE), ('schema', '2'), ('docroot', str(root)),
            ('manifest_sha256', digest(manifest)), ('full_documentation_complete', 'false')])
        db.execute('INSERT INTO nodes VALUES (?,?,?)', (RELEASE, 'Release', RELEASE))

        def node(key, kind, name):
            db.execute('INSERT OR IGNORE INTO nodes VALUES (?,?,?)', (key, kind, name))
            return key

        def edge(subject, predicate, obj, source):
            db.execute('INSERT OR IGNORE INTO edges VALUES (?,?,?,?)', (subject, predicate, obj, source))

        def source(path, raw, kind):
            relative = path.relative_to(root).as_posix()
            sid = 'r2026a:' + relative
            db.execute('INSERT INTO sources VALUES (?,?,?,?,?)', (sid, relative, digest(raw), RELEASE, kind))
            return sid

        def document(sid, key, product, title, target, text, kind):
            db.execute('''INSERT OR IGNORE INTO documents
                (source_id,key,product,title,url,text,release,kind) VALUES (?,?,?,?,?,?,?,?)''',
                (sid, key, product, title, BASE + target, text, RELEASE, kind))

        for product, display in sorted(products.items()):
            folder = root / product
            product_id = node('product:' + product, 'Product', display)
            catalog = folder / 'helpfuncbycat.xml'
            if catalog.is_file() and catalog.resolve().is_relative_to(root):
                raw = catalog.read_bytes()
                tree = ET.fromstring(raw)
                sid = source(catalog, raw, 'api_catalog')
                counts['catalog_files'] += 1
                edge(product_id, 'documented_in_release', RELEASE, sid)

                def visit(element, parents=()):
                    title = (element.text or '').strip()
                    name = ''.join(element.find('name').itertext()).strip() if element.find('name') is not None else ''
                    target = local_target(product, element.get('target', ''))
                    next_parents = parents
                    if name and target:
                        purpose = ' '.join(element.find('purpose').itertext()).strip() if element.find('purpose') is not None else ''
                        fn = node('function:' + target + ':' + name, 'Function', name)
                        edge(fn, 'documented_by_product', product_id, sid)
                        for cat_id, _ in parents:
                            edge(fn, 'in_category', cat_id, sid)
                        text = f'R2026a API catalogue (summary only; syntax and examples unavailable here).\n{name}: {purpose}\nProduct: {display}'
                        document(sid, 'catalog:' + target + ':' + name, product, name, target, text, 'api_catalog')
                    elif title:
                        hierarchy = '/'.join([label for _, label in parents] + [title])
                        cat = node('category:' + product + ':' + hierarchy, 'Category', title)
                        edge(cat, 'subcategory_of' if parents else 'category_of', parents[-1][0] if parents else product_id, sid)
                        next_parents = parents + ((cat, title),)
                    for child in element.findall('tocitem'):
                        visit(child, next_parents)
                visit(tree)

            for path in sorted(folder.rglob('*.html')):
                counts['html_seen'] += 1
                if not path.resolve().is_relative_to(root) or path.stat().st_size > 8 * 1024**2:
                    counts['html_skipped'] += 1
                    continue
                raw = path.read_bytes()
                html = raw.decode('utf-8', errors='replace')
                declared = release_markers(html)
                if any(r.lower() != RELEASE.lower() for r in declared):
                    raise ValueError(f'Conflicting release declaration: {path.relative_to(root)}')
                parser = DocParser()
                parser.feed(html)
                if not parser.found or len(parser.text) < 200 or re.search(r'<meta[^>]+http-equiv=["\']refresh', html, re.I):
                    counts['html_skipped'] += 1
                    continue
                sid = source(path, raw, 'documentation')
                relative = path.relative_to(root).as_posix()
                title = ''.join(parser.title).strip() or path.stem
                # Keep whole paragraphs; do not split MATLAB code lines midway.
                chunks, current = [], []
                for line in parser.text.splitlines():
                    if current and len('\n'.join(current)) + len(line) > 1100:
                        chunks.append('\n'.join(current)); current = []
                    current.append(line)
                if current:
                    chunks.append('\n'.join(current))
                for number, chunk in enumerate(chunks):
                    document(sid, f'page:{relative}:{number}', product, title, relative, chunk, 'documentation')

        counts.update(import_reference_help(db, root, products))
        db.execute("INSERT INTO search(search) VALUES ('rebuild')")
        db.execute("INSERT INTO search(search) VALUES ('integrity-check')")
        counts.update({kind: n for kind, n in db.execute('SELECT kind,count(*) FROM documents GROUP BY kind')})
        counts['full_document_pages'] = db.execute("SELECT count(*) FROM sources WHERE kind='documentation'").fetchone()[0]
        counts['ontology_edges'] = db.execute('SELECT count(*) FROM edges').fetchone()[0]
        counts['ontology_nodes'] = db.execute('SELECT count(*) FROM nodes').fetchone()[0]
        counts['reference_unique_pages'] = db.execute('SELECT count(DISTINCT url) FROM reference_items').fetchone()[0]
        report = dict(release=RELEASE, docroot=str(root), manifest_sha256=digest(manifest), counts=counts,
                      status='local_reference' if counts['reference_items'] else ('partial_documents' if counts['full_document_pages'] else 'catalog_only'),
                      full_documentation_complete=False, training_started=False, raw_document_training=False,
                      products_with_catalog=counts['catalog_files'],
                      documentation_source='installed_R2026a_help',
                      local_reference_import_complete=bool(counts['reference_files']) and counts['reference_rejected_targets']==0,
                      coverage_note='Local reference summaries, syntax and argument metadata; example links do not contain full example bodies.',
                      next_step='Use installed reference data for RAG and verified coding examples; optional full HTML docs only for missing detail.')
        db.execute('INSERT INTO metadata VALUES (?,?)', ('report', json.dumps(report, ensure_ascii=False)))
        db.commit()
        if db.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
            raise ValueError('SQLite integrity check failed')
        with (output / 'documents.csv.tmp').open('w', encoding='utf-8-sig', newline='') as stream:
            cur = db.execute('SELECT source_id,key,product,title,url,text,release,kind,section,language FROM documents ORDER BY id')
            writer = csv.writer(stream); writer.writerow([d[0] for d in cur.description]); writer.writerows(cur)
        db.close()
        os.replace(temporary, output / 'documentation.sqlite3')
        os.replace(output / 'documents.csv.tmp', output / 'documents.csv')
        (output / 'import_report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
        return report
    finally:
        db.close()
        Path(temporary).unlink(missing_ok=True)
        (output / 'documents.csv.tmp').unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--docroot', default=r'C:\Program Files\MATLAB\R2026a\help')
    parser.add_argument('--output', default=str(ROOT / 'knowledge/r2026a'))
    args = parser.parse_args()
    print(json.dumps(import_docset(args.docroot, args.output), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
