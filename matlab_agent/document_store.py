"""Read-only, bounded R2026a documentation retrieval without loading a model."""
import json
from pathlib import Path
import re
import sqlite3

def signature_details(raw,query,budget=750):
    """Bounded facts from the same installed reference, never synthesized code."""
    lines=[]
    if raw.get('description') and len(raw['description'])<=budget:lines.append(raw['description'])
    fields=[]
    for output in raw.get('outputs',[]):
        fields.append(('Output',output))
    for group in raw.get('inputgroup',[]):
        fields.extend(('Input',x) for x in group.get('inputs',[]))
        for options in group.get('namevaluepairs',[]):
            items=options.get('inputs',[])
            items=sorted(items,key=lambda x:x.get('name','').lower() not in query.lower())
            fields.extend(('Option',x) for x in items)
    for kind,item in fields:
        values=item.get('value',[])
        if isinstance(values,str):values=[values]
        detail=f"{kind} {item.get('name','')}: "+(', '.join(values) or item.get('purpose',''))
        if sum(map(len,lines))+len(detail)+len(lines)<budget:lines.append(detail)
    return '\n'.join(lines)


class DocumentStore:
    def __init__(self, path):
        self.path = Path(path)

    def retrieve(self, query, release='R2026a', budget=2200, limit=8, graph=True):
        if release != 'R2026a' or not self.path.is_file() or budget <= 0:
            return []
        # Quote every token; user text is never FTS syntax or SQL.
        terms = list(dict.fromkeys(re.findall(r'[A-Za-z_][A-Za-z_0-9]{1,63}|[가-힣]{2,32}', query.lower())))[:32]
        if not terms:
            return []
        match = ' OR '.join('"' + t + '"' for t in terms)
        with sqlite3.connect(self.path.resolve().as_uri() + '?mode=ro', uri=True, timeout=1) as db:
            db.row_factory = sqlite3.Row
            metadata = dict(db.execute('SELECT key,value FROM metadata'))
            schema = metadata.get('schema')
            if metadata.get('release') != release or schema not in ('1','2'):
                raise ValueError('Documentation store release/schema mismatch')
            rows = db.execute('''SELECT d.*, bm25(search,5.0,1.0) AS rank FROM search
                JOIN documents d ON d.id=search.rowid WHERE search MATCH ? AND d.release=?
                ORDER BY rank,d.id LIMIT 64''', (match, release)).fetchall()
            exact = set()
            ambiguous = set()
            if schema == '2':
                names = list(dict.fromkeys(re.findall(r'[A-Za-z_][A-Za-z_0-9]*(?:\.[A-Za-z_][A-Za-z_0-9]*)*', query)))[:32]
                if names:
                    slots = ','.join('?' for _ in names)
                    matches = db.execute(f'''SELECT e.name,e.reference_id,r.product,r.raw_json
                        FROM reference_entities e JOIN reference_items r ON e.reference_id=r.id
                        WHERE e.name IN ({slots})''', names).fetchall()
                    groups = {}
                    for hit in matches:
                        groups.setdefault(hit['name'].lower(), []).append(hit)
                    query_words = set(terms)
                    for candidates in groups.values():
                        qualified = []
                        for hit in candidates:
                            aliases = json.loads(hit['raw_json']).get('refentity', [])
                            if any('.' in e.get('name','') and set(e['name'].lower().split('.')) <= query_words for e in aliases):
                                qualified.append(hit)
                        preferred = qualified or [r for r in candidates if r['product']=='matlab'] or candidates
                        exact.update(r['reference_id'] for r in preferred)
                    ambiguous = {r['reference_id'] for r in matches} - exact
                if exact:
                    slots = ','.join('?' for _ in exact)
                    # Exact API lookup keeps signatures available even when a long problem contains common words.
                    extra = db.execute(f'''SELECT d.*, bm25(search,5.0,1.0) AS rank FROM search
                        JOIN documents d ON d.id=search.rowid WHERE search MATCH ? AND d.release=?
                        AND d.reference_id IN ({slots}) ORDER BY rank,d.id LIMIT 128''', (match, release, *sorted(exact))).fetchall()
                    rows = list({r['id']:r for r in list(rows)+list(extra)}.values())
            language = 'ko_KR' if re.search('[가-힣]',query) else 'en'
            def order(row):
                if row['kind'] == 'local_reference':
                    return (row['reference_id'] not in exact, 0, row['language'] != language,
                            0 if row['section']=='syntax:0:0' else (1 if row['section'].startswith('syntax:') else 2), row['rank'])
                return (True, 1 if row['kind']=='documentation' else 2, False, True, row['rank'])
            rows = sorted(rows, key=order)
            result, used, seen = [], 0, set()
            seen_sections = set()
            syntax_seen = set()
            for row in rows:
                proof = []
                text = row['text']
                section_key = None
                if row['kind'] == 'local_reference':
                    if row['reference_id'] in ambiguous:
                        continue
                    if exact and row['reference_id'] not in exact:continue
                    if row['section'].startswith('seealso:'):continue
                    # Search examples as references only when explicitly requested; do not turn web/open commands into code.
                    if row['section'].startswith('example:') and not re.search(r'example|예제',query,re.I):
                        continue
                    section_key = (row['url'],row['section'])
                    if section_key in seen_sections:
                        continue
                    if row['section'].startswith('syntax:') and row['url'] in syntax_seen:
                        continue
                    if row['section'].startswith('syntax:') and schema=='2':
                        raw=db.execute('SELECT raw_json FROM reference_items WHERE id=?',(row['reference_id'],)).fetchone()
                        if raw:
                            detail=signature_details(json.loads(raw[0]),query,budget=min(750,max(0,budget-used-len(text)-1)))
                            if detail:text+='\n'+detail
                    if graph:
                        page = 'reference:' + row['url'].split('/releases/R2026a/',1)[1]
                        slots = ','.join('?' for _ in terms)
                        proof = [dict(e) for e in db.execute(f'''SELECT e.predicate,n.name,e.source_id
                            FROM edges e JOIN nodes n ON e.object=n.id WHERE e.subject=?
                            AND n.name COLLATE NOCASE IN ({slots}) ORDER BY e.predicate LIMIT 6''', (page,*terms))]
                if graph and row['kind'] == 'api_catalog':
                    fn = 'function:' + row['key'].removeprefix('catalog:')
                    proof = [dict(e) for e in db.execute('''SELECT e.predicate,n.name,e.source_id
                        FROM edges e JOIN nodes n ON e.object=n.id
                        WHERE e.subject=? AND e.predicate='in_category'
                        ORDER BY length(n.id) DESC LIMIT 3''', (fn,))]
                    if proof:
                        expanded = text + '\nOfficial categories: ' + ' | '.join(dict.fromkeys(e['name'] for e in proof))
                        if used + len(expanded) <= budget:
                            text = expanded
                if row['text'] in seen or used + len(text) > budget:
                    continue
                result.append(dict(source_id='r2026a_doc_' + str(row['id']),
                                   chunk_id=row['key'], location=row['url'], text=text,
                                   release=release, kind=row['kind'], product=row['product'],
                                   score=round(-row['rank'], 6), graph_evidence=proof))
                seen.add(row['text']); used += len(text)
                if section_key:
                    seen_sections.add(section_key)
                    if row['section'].startswith('syntax:'):
                        syntax_seen.add(row['url'])
                if len(result) >= limit:
                    break
            return result


def main():
    import argparse
    from .config import ROOT
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('query')
    parser.add_argument('--database', default=str(ROOT / 'knowledge/r2026a/documentation.sqlite3'))
    args = parser.parse_args()
    print(json.dumps(DocumentStore(args.database).retrieve(args.query), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
