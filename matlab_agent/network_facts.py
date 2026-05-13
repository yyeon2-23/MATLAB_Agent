"""Read-only installed architecture metadata; no learned values or answers."""
import json,re
from functools import lru_cache
from .config import ROOT

@lru_cache(maxsize=1)
def catalogue():
    try:
        data=json.loads((ROOT/'knowledge/r2026a/network_facts.json').read_text(encoding='utf-8'))
        return data['models'] if data.get('release') in ('2026a','R2026a') else {}
    except (OSError,ValueError,KeyError):return {}

def layer(architecture,index):
    rows=catalogue().get(architecture,[])
    return rows[index-1] if 1<=index<=len(rows) else {}

def describe(problem,prior):
    text=problem+'\n'+prior;out=[]
    for name,rows in catalogue().items():
        if not re.search(r'\b'+re.escape(name)+r'\b',text,re.I):continue
        # Include explicitly indexed layers, the input, first convolution and
        # classifiers. Facts describe the installed baseline, not edited nets.
        indices={1,2}|{int(x) for x in re.findall(r'(?:\.Layers|\blayers)\s*\(\s*(\d+)\s*\)',text)}
        indices|={r['index'] for r in rows if 'FullyConnected' in r['class']}
        chosen=[r for r in rows if r['index'] in indices]
        out.append({'architecture':name,'source':'installed imagePretrainedNetwork metadata',
                    'scope':'Baseline architecture only. Any editor modifications override these facts.',
                    'layers':chosen})
    return out
