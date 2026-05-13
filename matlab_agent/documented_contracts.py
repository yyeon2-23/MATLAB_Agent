"""Conservative literal-option validation from installed MathWorks metadata.

No task answers or dataset constants. Variables/expressions remain unchecked.
Only APIs with unambiguous positional/name-value boundaries are checked here.
"""
import difflib
from functools import lru_cache
import json
import re
import sqlite3
from .config import ROOT
from .validation import call_arguments

POSITIONAL={'trainingOptions':1,'imageDataAugmenter':0,'imageDatastore':1,
            'imagePretrainedNetwork':1,'imageInputLayer':1,'sequenceInputLayer':1,
            'convolution2dLayer':2,'fullyConnectedLayer':1,'maxPooling2dLayer':1,
            'averagePooling2dLayer':1,'lstmLayer':1,'bilstmLayer':1}

def literal(text):
    match=re.fullmatch(r'''(["'])([^"'\n]*)\1''',text.strip())
    return match[2] if match else None

@lru_cache(maxsize=32)
def contract(api):
    path=ROOT/'knowledge/r2026a/documentation.sqlite3'
    if not path.exists():return {},{}
    with sqlite3.connect(path.as_uri()+'?mode=ro',uri=True) as db:
        row=db.execute('''SELECT r.raw_json FROM reference_entities e
            JOIN reference_items r ON e.reference_id=r.id
            WHERE e.name=? AND r.language='en' LIMIT 1''',(api,)).fetchone()
    if not row:return {},{}
    data=json.loads(row[0]);positional={};options={}
    for group in data.get('inputgroup',[]):
        for item in group.get('inputs',[]):positional[item['name']]=item
        for section in group.get('namevaluepairs',[]):
            for item in section.get('inputs',[]):options[item['name'].casefold()]=item
    return positional,options

def value_errors(api,name,value,item):
    values=item.get('value',[]);got=literal(value)
    if got is None:return []
    closed=[literal(x) for x in values]
    canonical=(got if api=='imagePretrainedNetwork' else got.casefold())
    choices={x if api=='imagePretrainedNetwork' else x.casefold() for x in closed if x is not None}
    if values and all(x is not None for x in closed) and canonical not in choices:
        return [f'{api}: {name}={value} is not documented. Allowed literal values: '+', '.join(values)]
    if values and all(re.fullmatch(r'[01] \((?:true|false)\)',x) for x in values):
        return [f'{api}: {name} requires a logical value (true/false), not quoted text.']
    return []

def errors(code,problem=''):
    active='\n'.join(line for line in code.splitlines() if not line.lstrip().startswith('%'))
    result=[]
    for api,count in POSITIONAL.items():
        calls=call_arguments(active,api)
        if not calls:continue
        positional,options=contract(api)
        if not positional and not options:continue
        for args in calls:
            for (name,item),value in zip(positional.items(),args[:count]):
                result+=value_errors(api,name,value,item)
            if api=='imagePretrainedNetwork' and args and positional:
                names=[literal(x) for x in next(iter(positional.values())).get('value',[])]
                requested=[n for n in names if n and re.search(r'(?<![A-Za-z0-9_])'+re.escape(n)+r'(?![A-Za-z0-9_])',problem,re.I)]
                used=literal(args[0])
                if len(requested)==1 and used and used.casefold()!=requested[0].casefold():
                    result.append(f'The task requests the {requested[0]} architecture; do not substitute {used}.')
            i=count
            while i<len(args):
                named=re.fullmatch(r'([A-Za-z]\w*)\s*=(?!=)(.*)',args[i],re.S)
                if named:name,value=named[1],named[2];i+=1
                else:
                    name=literal(args[i])
                    if name is None:
                        if re.fullmatch(r'[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?',args[i]):
                            result.append(f'{api} accepts {count} positional arguments; use Name=Value options after them, not an extra numeric positional argument.')
                        break
                    if i+1>=len(args):break
                    value=args[i+1];i+=2
                item=options.get(name.casefold())
                if item is None:
                    nearest=difflib.get_close_matches(name.casefold(),options,n=2,cutoff=.45)
                    hint=', '.join(options[x]['name'] for x in nearest)
                    result.append(f'{api}: unknown documented name-value option {name}.'+(f' Related actual options: {hint}.' if hint else ' Consult its installed API signature.'))
                else:result+=value_errors(api,item['name'],value,item)
    return result
