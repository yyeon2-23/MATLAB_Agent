"""Import the installed reference data used by MATLAB's help command.

These JSON files contain reference summaries, syntax and argument metadata.
Example links are retained as links, never misrepresented as example bodies.
"""
import hashlib
import json
import re
from urllib.parse import urljoin, urlsplit, unquote

RELEASE = 'R2026a'
BASE = f'https://www.mathworks.com/help/releases/{RELEASE}/'


def reference_target(product, href):
    parts = urlsplit(href)
    if parts.scheme or parts.netloc or parts.query or parts.path.startswith('/'):
        return None
    if '..' in unquote(parts.path).split('/') or '\\' in unquote(parts.path):
        return None
    if not parts.path.endswith('.html'):
        return None
    return product + '/' + parts.path + ('#' + parts.fragment if parts.fragment else '')


def named_arguments(value):
    if isinstance(value, list):
        for child in value:
            yield from named_arguments(child)
    elif isinstance(value, dict):
        if isinstance(value.get('name'), str):
            yield value
        else:
            for child in value.values():
                if isinstance(child, (dict, list)):
                    yield from named_arguments(child)


def argument_text(argument):
    text = argument['name'] + ': ' + str(argument.get('purpose', ''))
    for key, label in [('value', 'Values'), ('defaultvalue', 'Default'), ('readonly', 'Read only')]:
        if key in argument:
            value = argument[key]
            text += '\n  ' + label + ': ' + (value if isinstance(value, str) else json.dumps(value, ensure_ascii=False))
    return text


def sections(item):
    overview = [str(item.get('refpurpose', ''))]
    if item.get('description'):
        overview.append(str(item['description']))
    if item.get('introduced'):
        overview.append('Introduced: ' + str(item['introduced']))
    yield 'overview', '\n'.join(overview)
    for i, group in enumerate(item.get('syntaxgroup', [])):
        syntax = group.get('syntax', [])
        if isinstance(syntax, str):
            syntax = [syntax]
        if syntax:
            yield f'syntax:{i}', 'Syntax ' + group.get('title', '') + '\n' + '\n'.join(syntax)
    for field, role in [('inputgroup', 'Input'), ('outputs', 'Output'),
                        ('classpropertygroup', 'Property'), ('parameters', 'Parameter'), ('parametergroup', 'Parameter')]:
        for i, arg in enumerate(named_arguments(item.get(field, []))):
            yield f'{field}:{i}', role + ' ' + argument_text(arg)
    for i, group in enumerate(item.get('objectfunctions', [])):
        for j, function in enumerate(group.get('functions', [])):
            yield f'method:{i}:{j}', 'Object function: ' + function.get('name', '') + '\n' + function.get('description', '')
    for i, example in enumerate(item.get('examples', [])):
        yield f'example:{i}', 'Example reference only (example code not included): ' + example.get('title', '') + '\n' + example.get('url', '')
    if item.get('seealso'):
        yield 'seealso', 'See also: ' + ', '.join(x.get('name', '') for x in item['seealso'])


def chunks(text, limit=900):
    """Keep individual syntax/argument lines intact, even if unusually long."""
    block = []
    length = 0
    for line in text.splitlines():
        if block and length + len(line) + 1 > limit:
            yield '\n'.join(block)
            block, length = [], 0
        block.append(line); length += len(line) + 1
    if block:
        yield '\n'.join(block)


def import_reference_help(db, root, products):
    counts = {'reference_files': 0, 'reference_items': 0, 'reference_syntaxes': 0,
              'reference_argument_records': 0, 'reference_example_links': 0, 'reference_rejected_targets': 0}
    base = root / 'docCatalog/referenceapi'
    for path in sorted(base.glob('*.json')):
        if not path.resolve().is_relative_to(root):
            raise ValueError('Reference file escapes docroot')
        raw = path.read_bytes()
        data = json.loads(raw)
        version = data.get('docVersion', '')
        if not re.search(r'(?:^|\.)r2026a$', version, re.I) or data.get('schemaVersion') != '1.0':
            raise ValueError(f'Unknown or conflicting reference release/schema: {path.name}')
        product = data.get('helpLocation')
        if product not in products:
            raise ValueError(f'Reference product absent from release manifest: {path.name}')
        language = 'en' if path.stem == product else path.stem.removeprefix(product + '_')
        if not re.fullmatch(r'en|[a-z]{2}_[A-Z]{2}', language):
            raise ValueError('Unknown reference language')
        source_id = 'r2026a:' + path.relative_to(root).as_posix()
        db.execute('INSERT INTO sources VALUES (?,?,?,?,?)',
                   (source_id, path.relative_to(root).as_posix(), hashlib.sha256(raw).hexdigest(), RELEASE, 'local_reference'))
        counts['reference_files'] += 1
        for item in data.get('refItems', []):
            target = reference_target(product, item.get('href', ''))
            names = [e['name'] for e in item.get('refentity', []) if isinstance(e.get('name'), str)]
            if not target or not names:
                counts['reference_rejected_targets'] += 1
                continue
            ref_id = f'{product}:{language}:{item["href"]}'
            payload = json.dumps(item, ensure_ascii=False, separators=(',', ':'))
            db.execute('INSERT INTO reference_items VALUES (?,?,?,?,?,?,?)',
                       (ref_id, source_id, product, language, BASE + target, hashlib.sha256(payload.encode()).hexdigest(), payload))
            counts['reference_items'] += 1
            for name in names:
                db.execute('INSERT OR IGNORE INTO reference_entities VALUES (?,?)', (name, ref_id))
            page = 'reference:' + target
            db.execute('INSERT OR IGNORE INTO nodes VALUES (?,?,?)', (page, 'Reference', names[0]))
            db.execute('INSERT OR IGNORE INTO edges VALUES (?,?,?,?)', (page, 'documented_in_release', RELEASE, source_id))
            for field, predicate, node_kind in [('inputgroup', 'has_input', 'Input'), ('outputs', 'has_output', 'Output'),
                                                ('classpropertygroup', 'has_property', 'Property'),
                                                ('parameters', 'has_parameter', 'Parameter'), ('parametergroup', 'has_parameter', 'Parameter')]:
                for argument in named_arguments(item.get(field, [])):
                    node_id = page + ':' + node_kind + ':' + argument['name']
                    db.execute('INSERT OR IGNORE INTO nodes VALUES (?,?,?)', (node_id, node_kind, argument['name']))
                    db.execute('INSERT OR IGNORE INTO edges VALUES (?,?,?,?)', (page, predicate, node_id, source_id))
                    counts['reference_argument_records'] += 1
            for related in item.get('seealso', []):
                target_url = urljoin(BASE + target, related.get('url', ''))
                if target_url.startswith(BASE) and urlsplit(target_url).path.endswith('.html'):
                    related_id = 'reference:' + target_url.removeprefix(BASE)
                    db.execute('INSERT OR IGNORE INTO nodes VALUES (?,?,?)', (related_id, 'Reference', related.get('name', '')))
                    db.execute('INSERT OR IGNORE INTO edges VALUES (?,?,?,?)', (page, 'see_also', related_id, source_id))
            counts['reference_example_links'] += len(item.get('examples', []))
            counts['reference_syntaxes'] += sum(len(g.get('syntax', [])) for g in item.get('syntaxgroup', []))
            title = ' / '.join(names)
            header = f'{RELEASE} installed MATLAB help | {products[product]} | {title}\n'
            if item.get('deprecationstatus'):
                header += 'Deprecation status: ' + str(item['deprecationstatus']) + '\n'
            for section, body in sections(item):
                for n, body_chunk in enumerate(chunks(body)):
                    key = f'reference:{ref_id}:{section}:{n}'
                    db.execute('''INSERT INTO documents
                        (source_id,key,product,title,url,text,release,kind,reference_id,section,language)
                        VALUES (?,?,?,?,?,?,?,?,?,?,?)''',
                        (source_id, key, product, title, BASE + target, header + body_chunk, RELEASE,
                         'local_reference', ref_id, section + ':' + str(n), language))
    return counts
