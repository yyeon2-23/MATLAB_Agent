"""Read-only inventory of every MATLAB source, including nested ZIP members."""
import hashlib
import io
import json
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from matlab_agent.script_context import parse_m, parse_mlx


def inventory(root):
    items = []; archives = []
    def add(rel, data):
        rows = parse_mlx(data) if rel.lower().endswith('.mlx') else parse_m(data.decode('utf-8-sig', errors='replace'))
        items.append(dict(source=rel, sha256=hashlib.sha256(data).hexdigest(), rows=rows))
    def walk_zip(blob, rel, depth=0):
        with zipfile.ZipFile(blob) as z:
            archives.append(dict(source=rel, members=len(z.infolist())))
            for member in z.infolist():
                if member.is_dir(): continue
                name = member.filename
                if name.lower().endswith(('.m', '.mlx')): add(rel+'!/'+name, z.read(member))
                elif name.lower().endswith('.zip'):
                    if depth >= 4: raise ValueError('Nested ZIP depth exceeded: '+rel)
                    walk_zip(io.BytesIO(z.read(member)), rel+'!/'+name, depth+1)
    for path in sorted(Path(root).rglob('*')):
        if not path.is_file(): continue
        rel = path.relative_to(root).as_posix()
        if path.suffix.lower() in ('.m', '.mlx'): add(rel, path.read_bytes())
        elif path.suffix.lower() == '.zip': walk_zip(path, rel)
    if not items: raise ValueError('No MATLAB sources found')
    return {'sources': items, 'archives': archives}


if __name__ == '__main__':
    data = inventory(ROOT.parent/'인공지능')
    (ROOT/'evaluation/source_inventory.json').write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    print('sources', len(data['sources']), 'archives', len(data['archives']))
    for i, item in enumerate(data['sources']):
        prose = sum(k!='code' and bool(t.strip()) for k,t in item['rows'])
        code = sum(k=='code' and bool(t.strip()) for k,t in item['rows'])
        print(i, prose, code, item['source'])
