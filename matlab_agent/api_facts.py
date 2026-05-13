"""Task-independent API checks derived only from the installed R2026a reference.

Facts come from knowledge/r2026a/documentation.sqlite3 (syntaxes, outputs,
name-value options, closed literal values, class properties and object
functions). Nothing here knows an assignment, a dataset or an answer. Each
check is conservative: unknown names, homonyms and dynamic code are skipped.
"""
import difflib
import json
import re
import sqlite3
from functools import lru_cache
from .config import ROOT

DB=ROOT/'knowledge/r2026a/documentation.sqlite3'
KEYWORDS={'if','else','elseif','end','for','while','switch','case','otherwise','function','return','break','continue',
          'try','catch','global','persistent','parfor','classdef','properties','methods','events','arguments','spmd'}
# Always-available language names that the reference indexes under other spellings.
BUILTIN={'true','false','pi','eps','inf','Inf','nan','NaN','ans','nargin','nargout','varargin','varargout','i','j','end'}
RENDER=re.compile(r'(?<![\w.])(imshow|montage|imagesc|image|imtile|plot|plot3|scatter|bar|histogram|histogram2|stem|stairs|area|'
                  r'confusionchart|heatmap|surf|mesh|contour|pspectrum|spectrogram|stft|melSpectrogram|analyzeNetwork|plotconfusion|'
                  r'imshowpair|showShape|pcshow|semilogx|semilogy|loglog|polarplot|boxchart|swarmchart|errorbar|pie|fplot|waterfall)\s*(\(|$|;)',re.M)


def _connect():
    return sqlite3.connect(DB.resolve().as_uri()+'?mode=ro',uri=True)


@lru_cache(maxsize=1)
def names():
    """Documented names (exact case) and their lower-case index."""
    if not DB.exists():return frozenset(),{}
    with _connect() as db:
        exact=frozenset(r[0] for r in db.execute('SELECT DISTINCT name FROM reference_entities'))
    lower={}
    for n in exact:lower.setdefault(n.lower(),n)
    return exact,lower


def documented(name):
    exact,lower=names()
    return name in exact or name.lower() in lower or name in BUILTIN


@lru_cache(maxsize=512)
def pages(name):
    """All English reference pages whose entity is exactly this name (case-sensitive)."""
    if not DB.exists():return ()
    with _connect() as db:
        rows=db.execute('''SELECT r.raw_json FROM reference_entities e JOIN reference_items r ON e.reference_id=r.id
                           WHERE e.name=? AND r.language='en' ''',(name,)).fetchall()
    out=[]
    for (raw,) in rows:
        data=json.loads(raw)
        if any(x.get('name')==name or x.get('name','').split('.')[-1]==name for x in data.get('refentity',[])):out.append(data)
    return tuple(out)


def _syntax_parts(syntax,name):
    """'[a,b] = f(x,y)' -> (['a','b'], ['x','y']); None for an unrelated syntax line."""
    m=re.match(r'^\s*(?:(\[[^\]]*\]|[A-Za-z_][\w.]*)\s*=\s*)?([\w.]+)\s*\((.*)\)\s*$',syntax)
    if not m or m[2].split('.')[-1]!=name:return None
    lhs=m[1] or '';outs=[x.strip() for x in lhs.strip('[]').split(',') if x.strip()] if lhs else []
    return outs,[x.strip() for x in m[3].split(',') if x.strip()]


@lru_cache(maxsize=512)
def function_facts(name):
    """Merged facts across homonym pages; fields are None when undetermined."""
    docs=pages(name)
    if not docs:return None
    syntaxes=[];options={};inputs={};outputs=[];klass=None;max_out=0;variable_out=False;has_nv_syntax=False;props={};writable={};generic_nv=False
    for d in docs:
        for g in d.get('syntaxgroup',[]):
            for s in g.get('syntax',[]):
                parts=_syntax_parts(s,name)
                if parts is None:
                    if re.search(r'\b'+re.escape(name)+r'\b',s):variable_out=True  # object syntax, method form, etc.
                    continue
                outs,args=parts;syntaxes.append(s)
                if any('___' in o or '...' in o for o in outs):variable_out=True
                max_out=max(max_out,len(outs))
                if re.search(r'\bName\s*(?:=|,)\s*Value\b',s):has_nv_syntax=True;generic_nv=True
        for g in d.get('inputgroup',[]):
            for item in g.get('inputs',[]):inputs.setdefault(item['name'],[]).extend(item.get('value',[]))
            for sec in g.get('namevaluepairs',[]):
                for item in sec.get('inputs',[]):options.setdefault(item['name'],[]).extend(item.get('value',[]))
        for o in d.get('outputs',[]):outputs.append(o)
        for g in d.get('classpropertygroup',[]):
            for p in g.get('classproperty',[]):
                props.setdefault(p['name'],p.get('value',[]))
                if not p.get('readonly'):writable.setdefault(p['name'],p.get('value',[]))
        if d.get('classpropertygroup') and any(x.get('type')=='function' and x.get('fcntype')=='constructor' or x.get('type')=='object' for x in d.get('refentity',[])):
            klass=name
    # Some reference pages document a named option directly in the syntax
    # and describe its value as an ordinary input (e.g. ReconnectBy=mode).
    for syntax in syntaxes:
        for key,value in re.findall(r'\b([A-Za-z]\w*)=([A-Za-z]\w*)',syntax):
            if (key,value)==('Name','Value'):continue
            has_nv_syntax=True
            options.setdefault(key,inputs.get(value,[]))
        parts=_syntax_parts(syntax,name)
        for key,value in zip(parts[1],parts[1][1:]) if parts else []:
            quoted=re.fullmatch(r'''["']([A-Za-z]\w*)["']''',key)
            if quoted and quoted[1] in props and re.fullmatch(r'[A-Za-z]\w*',value):
                has_nv_syntax=True;options.setdefault(quoted[1],inputs.get(value,props[quoted[1]]))
    return {'syntaxes':syntaxes,'options':options,'inputs':inputs,'outputs':outputs,'max_outputs':None if variable_out or not syntaxes else max_out,
            'nv_syntax':has_nv_syntax or bool(options),'class':klass,'props':props,'property_options':writable if generic_nv else {}}


@lru_cache(maxsize=512)
def class_facts(name):
    """Properties/object functions of a documented class (by short or package name)."""
    short=name.split('.')[-1]
    for cand in (name,short):
        for d in pages(cand):
            props={}
            for g in d.get('classpropertygroup',[]):
                for p in g.get('classproperty',[]):props.setdefault(p['name'],p.get('value',[]))
            funcs=[f['name'] for g in d.get('objectfunctions',[]) for f in g.get('functions',[])]
            if props:return {'name':short,'props':props,'methods':funcs}
    return None


def _page_output(page,index):
    outs=page.get('outputs',[])
    if index>=len(outs) or ',' in outs[index]['name']:return None
    return [v.strip() for v in outs[index].get('value',[])]


NUMERIC=re.compile(r'(?i)\b(matrix|vector|scalar|numeric|array|image)\b')
NON_NUMERIC=re.compile(r'(?i)\b(cell|struct|table|object|string|categorical|character|logical|function|handle|datastore)\b')


def returned_class(fn,index):
    """Documented class of output `index` of fn when every homonym page agrees, else None."""
    facts=function_facts(fn)
    if not facts:return None
    docs=pages(fn)
    if facts['class'] and index==0 and len(docs)==1 and class_facts(fn):return fn
    classes=set()
    for page in docs:
        values=_page_output(page,index)
        if not values:return None
        found={m[1] for v in values for m in [re.fullmatch(r'([A-Za-z][\w.]*) object',v)] if m}
        if len(found)!=1 or len(values)!=1:return None
        classes|=found
    if len(classes)==1:
        c=next(iter(classes))
        return c if class_facts(c) else None
    return None


def returned_numeric(fn,index):
    """True when every documented page says output `index` is a plain numeric array."""
    docs=pages(fn)
    if not docs:return False
    for page in docs:
        values=_page_output(page,index)
        if not values or not all(NUMERIC.search(v) and not NON_NUMERIC.search(v) for v in values):return False
    return True


GRAPHICS=re.compile(r'\b(Bar|Line|Stem|Stair|Area|Scatter|Histogram\w*|Surface|Patch|Text|Axes|Figure|Chart|Contour|Quiver|ErrorBar|Pie|Polygon|Rectangle|Group|Graphics)\b')


def graphics_output(fn):
    return any(GRAPHICS.search(v) for page in pages(fn) for o in page.get('outputs',[]) for v in o.get('value',[]))


def min_positional(facts,fn):
    """Smallest number of positional arguments in any documented call form, or None."""
    counts=[]
    for s in facts['syntaxes']:
        parts=_syntax_parts(s,fn)
        if not parts:continue
        args=[a for a in parts[1] if '=' not in a and a not in ('Name','Value') and not ('Name' in a and 'Value' in a)]
        if any('___' in a or '...' in a or a.startswith("'") or a.startswith('"') for a in args):continue
        counts.append(len(args))
    return min(counts) if counts else None


# ---------------------------------------------------------------- lexer

TOKEN=re.compile(r'''(?P<ws>[ \t]+)|(?P<num>(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?[ij]?)|(?P<id>[A-Za-z]\w*)|(?P<dq>"(?:[^"\n]|"")*"?)|'''
                 r'''(?P<op>==|~=|<=|>=|&&|\|\||\.\*|\./|\.\^|\.'|\.\\|[-+*/\\^<>=&|~@:;,.()\[\]{}!?'])''')


def strip_comment(line):
    """Remove a trailing % comment that is outside strings."""
    quote=None;prev=''
    for k,ch in enumerate(line):
        if quote:
            if ch==quote:quote=None
        elif ch=='"':quote='"'
        elif ch=="'" and not (prev and (prev.isalnum() or prev in '_)]}.\'')):quote="'"
        elif ch=='%':return line[:k]
        if ch not in ' \t':prev=ch
    return line


def logical_lines(code):
    """Comment-free lines with ... continuations joined."""
    out=[];cur=''
    for raw in code.splitlines():
        s=raw.strip()
        if s.startswith('%') or s.startswith('#'):continue
        line=strip_comment(raw)
        if '...' in line:
            cur+=line[:line.index('...')]+' ';continue
        out.append(cur+line);cur=''
    if cur:out.append(cur)
    return out


def lex(line):
    toks=[];i=0;prev=None
    while i<len(line):
        if line[i]=="'" and not (prev and (prev[0] in ('id','num') or prev[1] in (')',']','}',"'",".'"))):
            j=i+1
            while j<len(line):
                if line[j]=="'":
                    if j+1<len(line) and line[j+1]=="'":j+=2;continue
                    break
                j+=1
            tok=('sq',line[i:j+1],i);toks.append(tok);prev=tok;i=j+1;continue
        m=TOKEN.match(line,i)
        if not m:i+=1;continue
        kind=m.lastgroup;text=m[0]
        if kind!='ws':
            tok=(kind,text,i);toks.append(tok);prev=tok
        else:toks.append(('ws',text,i))
        i=m.end()
    return toks


def statements(code):
    """Split logical lines into statements at depth-0 ; and , (token lists without whitespace info kept)."""
    for line in logical_lines(code):
        toks=lex(line);cur=[];depth=0
        for t in toks:
            if t[0]=='op' and t[1] in '([{':depth+=1
            elif t[0]=='op' and t[1] in ')]}':depth=max(0,depth-1)
            if t[0]=='op' and t[1] in (';',',') and depth==0:
                if any(x[0]!='ws' for x in cur):yield cur
                cur=[];continue
            cur.append(t)
        if any(x[0]!='ws' for x in cur):yield cur


def _significant(stmt):
    return [t for t in stmt if t[0]!='ws']


def _assign_split(sig):
    depth=0
    for k,t in enumerate(sig):
        if t[0]=='op' and t[1] in '([{':depth+=1
        elif t[0]=='op' and t[1] in ')]}':depth-=1
        elif t[0]=='op' and t[1]=='=' and depth==0:return k
    return None


def _is_command(stmt):
    """MATLAB command syntax: `hold on`, `axis xy`, `load data.mat`."""
    sig=_significant(stmt)
    if len(sig)<2 or sig[0][0]!='id' or sig[0][1] in KEYWORDS:return False
    if _assign_split(sig) is not None:return False
    k=stmt.index(sig[0])
    if k+1>=len(stmt) or stmt[k+1][0]!='ws':return False
    nxt=sig[1]
    if nxt[0]=='op' and nxt[1] in ('(','=','.','{'):return False
    if nxt[0]=='op':
        # `a - b` is an expression; `a -b` is a command argument; keep it simple: operators with a space after → expression
        pos=nxt[2]+len(nxt[1])
        return False if pos>=len(''.join(x[1] for x in stmt)) else False
    return True


class Analysis:
    """Assignments, reads, calls and member accesses of a code fragment."""

    def __init__(self,code):
        self.assigned=[];self.reads=[];self.calls=[];self.members=[];self.braces=[];self.functions=set();self.params=set()
        self.multi=[];self.statements=[]
        for stmt in statements(code):
            sig=_significant(stmt)
            if not sig:continue
            self.statements.append(sig)
            if _is_command(stmt):
                self.reads.append((sig[0][1],True));continue
            if sig[0][1]=='function':
                ids=[t[1] for t in sig if t[0]=='id']
                eq=_assign_split(sig)
                after=sig[eq+1:] if eq is not None else sig[1:]
                if after and after[0][0]=='id':self.functions.add(after[0][1])
                for t in sig[1:]:
                    if t[0]=='id':self.params.add(t[1])
                continue
            if sig[0][1]=='for' and len(sig)>2 and sig[1][0]=='id':
                self.assigned.append((sig[1][1],None,None));sig=sig[3:]
            elif sig[0][1] in ('for','parfor') and len(sig)>2 and sig[1][1]=='(' and sig[2][0]=='id':
                self.assigned.append((sig[2][1],None,None));sig=sig[4:]
            eq=_assign_split(sig)
            rhs=sig
            if eq is not None:
                lhs=sig[:eq];rhs=sig[eq+1:]
                call=rhs[0][1] if rhs and rhs[0][0]=='id' and len(rhs)>1 and rhs[1][1]=='(' else (rhs[0][1] if len(rhs)==1 and rhs[0][0]=='id' else None)
                if (call is None and len(rhs)>3 and rhs[0][0]=='id' and rhs[1][1]=='.' and rhs[2][0]=='id' and rhs[3][1]=='('
                        and rhs[-1][1]==')' and sum(t[1]=='(' for t in rhs)==sum(t[1]==')' for t in rhs)):
                    call=rhs[2][1]  # obj.method(args) is method(obj,args)
                if lhs and lhs[0][1]=='[':
                    outs=[];depth=0
                    for t in lhs[1:]:
                        if t[1] in '([{':depth+=1
                        elif t[1] in ')]}':
                            if depth==0:break
                            depth-=1
                        elif depth==0 and t[0]=='id':outs.append(t[1])
                        elif depth==0 and t[1]=='~':outs.append('~')
                    for k,n in enumerate(outs):
                        if n!='~':self.assigned.append((n,call,k))
                    if call:self.multi.append((call,len(outs),rhs))
                    self._scan(lhs[1:],lhs_mode=True)
                elif lhs and lhs[0][0]=='id':
                    plain=len(lhs)==1
                    self.assigned.append((lhs[0][1],call if plain else None,0 if plain else None))
                    if plain and len(rhs)==1 and rhs[0][0]=='id':self.assigned[-1]=(lhs[0][1],'=',rhs[0][1])
                    self._scan(lhs[1:],lhs_mode=True)
            self._scan(rhs)

    def _scan(self,sig,lhs_mode=False):
        depth=0;lam=False
        for k,t in enumerate(sig):
            prev=sig[k-1] if k else None;nxt=sig[k+1] if k+1<len(sig) else None
            if t[0]=='op' and t[1] in '([{':
                depth+=1
                if prev and prev[1]=='@' and t[1]=='(':lam=True
                continue
            if t[0]=='op' and t[1] in ')]}':
                depth-=1
                if lam:lam=False
                continue
            if t[0]!='id':continue
            name=t[1]
            if lam:self.params.add(name);continue
            if prev and prev[0]=='op' and prev[1] in ('.',):
                continue
            if nxt and nxt[0]=='op' and nxt[1]=='=' and depth>0:continue  # Name=Value option
            if name in KEYWORDS:continue
            if prev and prev[1]=='@':self.reads.append((name,True));continue
            called=bool(nxt and nxt[1]=='(')
            self.reads.append((name,called))
            if called:self.calls.append(name)
            # member chain x.A or x(1).A
            j=k+1
            if j<len(sig) and sig[j][1]=='(':
                d=0
                while j<len(sig):
                    if sig[j][1] in '([{':d+=1
                    elif sig[j][1] in ')]}':
                        d-=1
                        if d==0:break
                    j+=1
                j+=1
            if j+1<len(sig) and sig[j][1]=='.' and sig[j+1][0]=='id':
                after=sig[j+2] if j+2<len(sig) else None
                self.members.append((name,sig[j+1][1],bool(after and after[1]=='{')))
            if nxt and nxt[1]=='{':self.braces.append(name)

    def defined(self):
        return {n for n,_,_ in self.assigned}|self.functions|self.params


# ---------------------------------------------------------------- checks

def context_text(script):
    """Data description + prose ABOVE the target. Later regions cannot define names used now."""
    if script is None:return ''
    parts=[getattr(script,'tree_text','') or '','; '.join(getattr(script,'mentions',None) or [])]
    span=getattr(script,'span',None);rows=getattr(getattr(script,'script',None),'lines',[]) or []
    parts+=[t for k,t in rows[:span[0] if span else len(rows)] if k!='code']
    return '\n'.join(p for p in parts if p)


def check(code,problem,prior='',script=None):
    text=context_text(script)
    return errors(code,problem,prior,text)+display_errors(code,problem)+load_errors(code,prior)


def _context_words(text):
    text=re.sub(r'\b[A-Za-z_][\w.-]*\.(?:mat|csv|png|jpe?g|wav|mlx?)\b','',text or '',flags=re.I)
    return set(re.findall(r'[A-Za-z]\w*',text))


TABLE_SOURCES={'table','readtable','array2table','cell2table','struct2table'}
# Table members that are not data columns.
TABLE_MEMBERS={'Properties','Variables','Row'}


def workspace_types(prior,context_text=''):
    """Variable -> documented class name, from earlier code and data descriptions."""
    types={}
    for m in re.finditer(r'\bcontains\s+([A-Za-z][\w.]*)\s+([A-Za-z]\w*)\b',context_text or ''):
        if class_facts(m[1]):types[m[2]]=m[1].split('.')[-1]
    for m in re.finditer(r'\b([A-Za-z]\w*)\s*\(\s*([A-Za-z][\w.]*)(?=[\s)\],;])',context_text or ''):
        if class_facts(m[2]):types[m[1]]=m[2].split('.')[-1]
        elif m[2] in ('categorical','cell','struct','table','double','single','uint8','logical','string','char'):types[m[1]]=m[2]
    for m in re.finditer(r'((?:[A-Za-z]\w*\s*(?:,|\band\b)\s*)*[A-Za-z]\w*)\s+(?:are\s+|is\s+)?(categorical)\b',context_text or ''):
        for n in re.findall(r'[A-Za-z]\w*',m[1]):
            if n not in ('and','are','is','labels','contains'):types.setdefault(n,'categorical')
    a=Analysis(prior)
    for n,src,k in a.assigned:
        if src is None and k is None and types.get(n)=='table':continue  # T.col=... or T(i,:)=... keeps a table
        if src=='=':
            if k in types:types[n]=types[k]
            else:types.pop(n,None)
            continue
        c=None
        if src=='categorical' or src=='scores2label':c='categorical'
        elif src in TABLE_SOURCES and k==0:c='table'
        elif src and k is not None:c=returned_class(src,k)
        if c:types[n]=c
        else:types.pop(n,None)
    return types


def describe_types(types,limit=6):
    """Short property/method lists for typed workspace variables (prompt guidance)."""
    out=[]
    for var,cls in list(types.items())[-limit:]:
        if cls=='table':
            # Table metadata lives in .Properties; data columns are members too.
            out.append(f'{var} is a table: read a data column as {var}.ColumnName using only column names given in the data '
                       f'description or earlier code (list them with {var}.Properties.VariableNames); {var}(rows,columns) keeps a table.')
            continue
        f=class_facts(cls)
        if not f:continue
        props=', '.join(list(f['props'])[:14]);meths=', '.join(f['methods'][:10])
        out.append(f'{var} is a {f["name"]}: properties {props}'+(f'; object functions {meths}' if meths else '')+'. Other names are not members.')
    return out


def _literal(text):
    m=re.fullmatch(r'''(["'])([^"'\n]*)\1''',text.strip())
    return m[2] if m else None


def _closed(values):
    lits=[_literal(v) for v in values]
    return [x for x in lits if x is not None] if values and all(x is not None for x in lits) else None


def call_errors(code,defined):
    from .validation import call_arguments
    errors=[]
    for fn in sorted(set(re.findall(r'(?<![\w.])([A-Za-z]\w*)\s*\(',code))):
        if fn in defined or fn in KEYWORDS:continue
        facts=function_facts(fn)
        if not facts or not facts['syntaxes']:continue
        options={k.casefold():(k,v) for k,v in facts['options'].items()}
        for k,v in facts.get('property_options',{}).items():options.setdefault(k.casefold(),(k,v))
        open_options=graphics_output(fn)  # graphics functions also accept every object property
        least=min_positional(facts,fn)
        for args in call_arguments(code,fn):
            if least and options:
                for pos,arg in enumerate(args[:least]):
                    lit=_literal(arg);named=re.fullmatch(r'([A-Za-z]\w*)\s*=(?!=)',arg[:len(arg.split('=')[0])+1]) if '=' in arg else None
                    key=(lit or (named[1] if named else '')).casefold()
                    if key in options and len(args)>pos+(0 if named else 1):
                        errors.append(f'{fn} needs at least {least} positional argument(s) before any options, but option {options[key][0]} appears as argument {pos+1}. Documented: '+'; '.join(facts['syntaxes'][:2])+'.')
                        break
            # positional literal choices, e.g. shape in insertObjectAnnotation(I,shape,...)
            for pos,arg in enumerate(args):
                lit=_literal(arg)
                if lit is None or re.fullmatch(r'[A-Za-z]\w*\s*=.*',arg):continue
                slots=set()
                for s in facts['syntaxes']:
                    parts=_syntax_parts(s,fn)
                    if not parts or pos>=len(parts[1]) or any(x.startswith('___') for x in parts[1][:pos+1]):continue
                    a=parts[1][pos]
                    if '___' in a or 'Name' in a or '...' in a:slots=None;break
                    slots.add(a)
                if not slots:continue
                choice=[]
                for a in slots:
                    c=_closed(facts['inputs'].get(a,[]))
                    if c is None:choice=None;break
                    choice+=c
                if choice and lit.casefold() not in {x.casefold() for x in choice} and lit.casefold() not in options:
                    errors.append(f'{fn}: argument {pos+1} "{lit}" is not a documented value. Allowed: '+', '.join(dict.fromkeys(choice))+'.')
            if not options and facts['nv_syntax'] is False:
                named=[a.split('=')[0].strip() for a in args if re.fullmatch(r'[A-Za-z]\w*\s*=(?!=).*',a,re.S)]
                named += [_literal(a) for i,a in enumerate(args[:-1]) if _literal(a) in facts['props']]
                if named:errors.append(f'{fn} has no name-value options ({", ".join(named)}). Documented syntax: '+'; '.join(facts['syntaxes'][:3])+'. Put training settings such as '+named[0]+' in the object that owns them (e.g. trainingOptions).' )
                continue
            if not options:continue
            i=0
            while i<len(args):
                arg=args[i]
                m=re.fullmatch(r'([A-Za-z]\w*)\s*=(?!=)(.*)',arg,re.S)
                if m:name,value=m[1],m[2].strip();i+=1
                else:
                    lit=_literal(arg)
                    bare=re.fullmatch(r'[A-Za-z]\w*',arg) and arg.casefold() in options and arg not in defined
                    if bare and i+1<len(args):
                        errors.append(f'{fn}: option name {arg} must be written {options[arg.casefold()][0]}=value (or quoted "{options[arg.casefold()][0]}",value); a bare {arg} is read as an undefined variable.')
                        i+=2;continue
                    documented_name=lit is not None and lit.casefold() in options and (least is None or i>=least)
                    if lit is None or i+1>=len(args) or not (documented_name or re.fullmatch(r'[A-Z][a-z0-9]+(?:[A-Z][a-z0-9]*)+',lit)):i+=1;continue
                    name,value=lit,args[i+1].strip();i+=2
                item=options.get(name.casefold())
                if item is None and open_options:continue
                if item is None:
                    near=difflib.get_close_matches(name.casefold(),list(options),n=3,cutoff=.5)
                    errors.append(f'{fn} has no documented option {name}.'+(' Closest actual options: '+', '.join(options[x][0] for x in near)+'.' if near else ' Documented options: '+', '.join(v[0] for v in list(options.values())[:12])+'.'))
                    continue
                closed=_closed(item[1])
                if closed:
                    got=_literal(value)
                    if got is not None and got.casefold() not in {x.casefold() for x in closed}:
                        errors.append(f'{fn}: {item[0]}="{got}" is invalid. Allowed values: '+', '.join(closed)+'.')
                    elif got is None and re.fullmatch(r'true|false|[-+]?\d+(?:\.\d+)?',value):
                        errors.append(f'{fn}: {item[0]} takes one of the text values '+', '.join(closed)+f', not {value}.')
    return errors


def errors(code,problem='',prior='',context_text=''):
    """Concrete contradictions with the installed reference. Never compares to an answer."""
    if not DB.exists():return []
    out=[]
    here=Analysis(code);before=Analysis(prior)
    defined=here.defined()|before.defined()
    words=_context_words(problem)|_context_words(context_text)|_context_words(prior)
    # 1. names that are neither defined, described nor documented. A bare load/run of a
    # file whose variables are not listed makes the workspace unknown: skip this check.
    reported=set()
    hidden=False
    for m in re.finditer(r'''(?m)(?:^|[;,])\s*(?:load|run|importdata|evalin|eval|assignin)\s*(?:\(\s*["']?([^"')]*)|\s+(\S+))''',_active(prior)+'\n'+_active(code)):
        target=(m[1] or m[2] or '').strip().split('/')[-1].split('\\')[-1]
        if not target or not re.search(re.escape(target)+r'''["']?\s*(?:vars:|contains|:)''',context_text or ''):hidden=True
    # MATLAB resolves function names case-sensitively; a case variant of a camelCase API does not exist.
    # (The index is not exhaustive for plain lower-case built-ins, so only camelCase names are compared.)
    exact,lower=names()
    for name,called in here.reads:
        proper=lower.get(name.lower())
        if (not called or not proper or proper==name or name in exact or name in BUILTIN or not re.search(r'[A-Z]',proper[1:])
                or name in defined or name in words or name in reported):continue
        # In an unknown workspace a variable could shadow a function; still check camelCase APIs written in lower case.
        if hidden and not (name.islower() and proper!=proper.lower()):continue
        reported.add(name)
        out.append(f'MATLAB names are case-sensitive: {name} does not exist; the documented function is {proper}.')
    for name,called in ([] if hidden else here.reads):
        if name in defined or name in words or name in reported or documented(name):continue
        reported.add(name)
        if called:
            exact,lower=names()
            pool=[n for n in exact if n[:3].lower()==name[:3].lower()] or list(exact)
            near=difflib.get_close_matches(name,pool,n=3,cutoff=.6)
            out.append(f'{name} is neither a documented R2026a function nor a variable defined earlier.'+(' Real functions with similar names: '+', '.join(near)+'.' if near else '')+' Use only documented APIs and existing variables.')
        else:
            near=difflib.get_close_matches(name,sorted(defined|{w for w in _context_words(prior)}),n=3,cutoff=.5)
            existing=sorted(before.defined()) or sorted(n for n in _context_words(context_text) if n in workspace_types('',context_text))
            out.append(f'Variable {name} is not defined by this code, the code above, or the data description.'+(' Similar names: '+', '.join(near)+'.' if near else '')
                       +(' Variables that exist now: '+', '.join(existing[:15])+'.' if existing else '')+' Use only these, or create the value from them in this code.')
    # 2. output count
    for fn,count,_ in here.multi:
        if fn in defined:continue
        facts=function_facts(fn)
        if facts and facts['max_outputs'] is not None and count>facts['max_outputs']>0:
            out.append(f'{fn} returns at most {facts["max_outputs"]} output(s), but {count} were requested. Documented: '+'; '.join(facts['syntaxes'][:3]))
    # 3. members of documented classes
    types=workspace_types(prior,context_text)
    local=Analysis(code)
    for n,src,k in local.assigned:
        if src is None and k is None and types.get(n)=='table':continue
        if src=='=':types[n]=types.get(k) if k in types else None
        else:
            c='categorical' if src in ('categorical','scores2label') and k==0 else (returned_class(src,k) if src and k is not None else None)
            types[n]='table' if src in TABLE_SOURCES and k==0 else c
    for var,member,brace in here.members:
        cls=types.get(var)
        f=class_facts(cls) if cls and cls not in ('categorical','cell','struct','table','double','single','uint8','logical','string','char') else None
        if not f:continue
        if member not in f['props'] and member not in f['methods']:
            near=difflib.get_close_matches(member,list(f['props'])+f['methods'],n=2,cutoff=.6)
            hint=''
            owners=[f'{v}.{member}' for v,c in types.items() if v!=var and c and (class_facts(c) or {}).get('props',{}).get(member) is not None]
            if owners:hint+=' The workspace variable '+' or '.join(owners[:2])+' has it; use that instead.'
            made=[(src,k) for n,src,k in before.assigned+here.assigned if n==var and src and src!='=' and k is not None]
            if made:
                src=made[-1][0];outs=(function_facts(src) or {}).get('outputs',[])
                for idx,o in enumerate(outs):
                    if o['name'].casefold()==member.casefold() and idx>0:
                        hint+=f' {member} is output {idx+1} of {src}: write [{var}, {o["name"]}] = {src}(...) and use {o["name"]}.'
                        break
            out.append(f'{var} is a {f["name"]}, which has no property or object function {member}.'+(f' Did you mean {" or ".join(near)}?' if near and not hint else '')+hint+' Its properties: '+', '.join(list(f['props'])[:14])+'.')
        elif brace and member in f['props'] and not any('cell' in v.lower() or 'table' in v.lower() for v in f['props'][member]):
            out.append(f'{var}.{member} is a {" or ".join(f["props"][member][:2])}, not a cell array: index it with parentheses, e.g. {var}.{member}(k).')
    # Table columns come from the data, never from a guess.
    for var,member,_ in here.members:
        if types.get(var)!='table' or member in TABLE_MEMBERS or member in words:continue
        created=rf'(?<![\w.]){re.escape(var)}\s*\.\s*{re.escape(member)}\s*(?:\([^)\n]*\)|\{{[^}}\n]*\}})?\s*=(?!=)'
        if re.search(created,prior+'\n'+code):continue
        out.append(f'{var} is a table, but {member} is not a column named in the data description or earlier code. '
                   f'Do not guess column names: use the listed columns, or inspect {var}.Properties.VariableNames.')
    from .validation import call_arguments
    for args in call_arguments(_active(code),'boxLabelDatastore'):
        t=args[0].strip() if args else ''
        names_files=rf'(?<![\w.]){re.escape(t)}\b[^\n]{{0,160}}?(?i:\bimageFilename\b|\bimage\s*file\s*names?\b|\bfile\s*names?\b)'
        if re.fullmatch(r'[A-Za-z]\w*',t) and types.get(t)=='table' and re.search(names_files,(context_text or '')+'\n'+prior):
            out.append(f'boxLabelDatastore needs a table of only bounding-box (and label) columns, but {t} also holds image file names. '
                       f'Keep the file names for imageDatastore and pass only the box columns (e.g. {t}(:,2:end) when the file names are the first column).')
    sources={}
    for n,src,k in before.assigned+here.assigned:sources.setdefault(n,[]).append((src,k))
    numeric={n for n,s in sources.items() if all(src and src!='=' and k is not None and src not in defined and returned_numeric(src,k) for src,k in s)}
    for var,member,_ in here.members:
        if var in numeric and var not in types:
            src=sources[var][-1][0]
            out.append(f'{var} is the numeric array returned by {src}, so it has no field {member}. Check the documented outputs of {src}: '+'; '.join((function_facts(src) or {}).get('syntaxes',[])[:3]))
    for var in set(here.braces):
        if var in numeric and var not in types:
            out.append(f'{var} is a numeric array (output of {sources[var][-1][0]}), not a cell array: index it with parentheses.')
        cls=types.get(var)
        if cls and cls not in ('cell','table','struct') and (cls=='categorical' or class_facts(cls)):
            out.append(f'{var} is a {cls}, not a cell array: use parentheses for indexing, not braces.')
    # 4. categorical compared with a number
    for m in re.finditer(r'(?<![\w.])([A-Za-z]\w*)\s*(==|~=)\s*(\d+(?:\.\d+)?)(?![\w.])',code):
        if types.get(m[1])=='categorical':
            out.append(f'{m[1]} is categorical; compare it with a text category such as {m[1]} {m[2]} "{m[3]}", not with the number {m[3]}.')
    out+=call_errors(_active(code),defined)
    return list(dict.fromkeys(out))


def _active(code):
    return '\n'.join(l for l in code.splitlines() if not l.lstrip().startswith('%'))


VISUAL=re.compile(r'(?i)\b(image|img|picture|photo|activation|channel|filter|signal|spectrogram|montage|figure|chart|graph|confusion|histogram)\w*|영상|이미지|그림|그래프|차트')
VALUE=re.compile(r'(?i)\b(size|sizes|dimension|dimensions|shape|label|labels|score|scores|value|values|number|count|accuracy|name|names|class|classes|hyperparameters?|parameters?|weights)\b')


def display_errors(code,problem):
    """The task explicitly asks to show something visual but nothing is rendered."""
    lines=[l for l in problem.splitlines() if not l.lstrip().startswith('%') and not l.startswith('Evaluation interface')]
    # A numbered sub-problem (3.1., 1.2.) owns only its own text, not its parent section's.
    subs=[k for k,l in enumerate(lines) if re.match(r'^\s*\d+(?:\.\d+)+\.?\s',l)]
    if subs:lines=lines[subs[-1]:]
    if 'Current code in this code region:' in '\n'.join(lines):
        lines=lines[:next(k for k,l in enumerate(lines) if l.startswith('Current code in this code region:'))]
    wants=False
    text=re.sub(r'(?i)\bimages?\s+(size|sizes|dimensions?|data)\b',r'\1',' \n'.join(lines))
    for sentence in re.split(r'(?<=[.!?;\n])\s+',text):
        if re.search(r"(?i)\b(do not|don't|never|without|remove|delete|hide|turn off)\b|training[- ]progress",sentence):continue
        for verb in re.finditer(r'(?i)\b(display|show|plot|visuali[sz]e|view|draw)\b|표시|보여|그려|시각화',sentence):
            window=sentence[verb.end():][:80]
            # "draw boxes on img into marked" writes into an image array; it is not a display request.
            if verb[0].lower()=='draw' and re.search(r'(?i)\b(?:on|onto|into)\s+[A-Za-z]\w*',window):continue
            visual=VISUAL.search(window);value=VALUE.search(window)
            if visual and (not value or visual.start()<value.start()):wants=True
            elif not visual and not value and VISUAL.search(sentence) and not VALUE.search(sentence):wants=True
            if wants:break
        if wants:break
    if wants and not RENDER.search(_active(code)) and not re.search(r'''Plots["']?\s*[=,]''',code):
        return ['The task asks to display/plot something visual, but no rendering call (imshow, montage, plot, pspectrum, confusionchart, ...) is present. Add the display statement.']
    return []


def _blank_strings(code):
    return re.sub(r'"[^"\n]*"|(?<![\w)\]}.\'])\'[^\'\n]*\'',lambda m:m[0][0]+' '*(len(m[0])-2)+m[0][0],code)


def load_errors(code,prior=''):
    """Track direct MAT load structures until a plain assignment changes them."""
    out=[];loaded=set()
    for source,checking in ((prior,False),(code,True)):
        for raw in statements(source):
            sig=_significant(raw);text=''.join(t[1] for t in raw)
            if not sig:continue
            if checking:
                for var in loaded:
                    if re.search(r'(?<![\w.])(?:detect|predict|minibatchpredict)\s*\(\s*'+re.escape(var)+r'\s*[,)]',text):
                        out.append(f'{var}=load(...) returns a structure, not a network/detector. Extract its stored model field before inference, or load the stored variables without an output.')
            eq=_assign_split(sig)
            if eq==1 and sig[0][0]=='id':
                var=sig[0][1];rhs=sig[eq+1:];loaded.discard(var)
                if len(rhs)>1 and rhs[0][1]=='load' and rhs[1][1]=='(' and not any(t[1].strip('\"\'')=='-ascii' for t in rhs):loaded.add(var)
    # Keeping a structure for a later region is valid. The file may itself
    # contain a structure named after the file: never infer names from a stem.
    return out


def load_struct_fix(code):
    """Compatibility shim: file stems cannot justify rewriting workspace names."""
    return code,[]


def escaped_continuation_fix(code):
    """Repair JSON double-escaped line breaks only immediately after ... .

    Ordinary MATLAB backslash division, quoted text and comments are untouched.
    """
    count=0;lines=[]
    for line in code.split('\n'):
        active=strip_comment(line)
        quoted=[(t[2],t[2]+len(t[1])) for t in lex(active) if t[0] in ('sq','dq')]
        positions=[m.end()-2 for m in re.finditer(r'\.\.\.[ \t]*\\n',active)
                   if not any(a<=m.start()<b for a,b in quoted)]
        for pos in reversed(positions):line=line[:pos]+'\n'+line[pos+2:]
        count+=len(positions);lines.append(line)
    return ('\n'.join(lines),[f'Escaped continuation newlines repaired: {count}']) if count else (code,[])


def escaped_statement_fix(code):
    """Decode double-escaped newlines only at clear statement boundaries.

    Strings, comments and ordinary matrix left division are untouched. This
    is not a unicode-escape decoder: paths and format strings are MATLAB data.
    """
    count=0;lines=[]
    for line in code.split('\n'):
        active=strip_comment(line)
        quoted=[(t[2],t[2]+len(t[1])) for t in lex(active) if t[0] in ('sq','dq')]
        positions=[]
        for m in re.finditer(r'\\n',active):
            pos=m.start()
            if any(a<=pos<b for a,b in quoted):continue
            before=active[:pos].rstrip();after=active[m.end():].lstrip()
            # A backslash cannot begin a statement after a semicolon. In all
            # other cases require a following assignment or block keyword.
            boundary=before.endswith(';') or re.match(
                r'(?:[A-Za-z]\w*\s*=(?!=)|\[[^\]\n]+\]\s*=(?!=)|(?:for|parfor|if|elseif|else|while|switch|case|otherwise|try|catch|end|function)\b)',after)
            if boundary:positions.append(pos)
        for pos in reversed(positions):line=line[:pos]+'\n'+line[pos+2:]
        count+=len(positions);lines.append(line)
    return ('\n'.join(lines),[f'Escaped statement newlines repaired: {count}']) if count else (code,[])


def continuation_fix(code):
    """Add a missing `...` when a line ends inside an open parenthesis (a MATLAB syntax error)."""
    lines=code.split('\n');fixed=0;depth=[]
    for k,line in enumerate(lines):
        body=strip_comment(line)
        if body.rstrip().endswith('...'):
            for t in lex(body[:body.rstrip().rfind('...')]):
                if t[0]=='op' and t[1] in '([{':depth.append(t[1])
                elif t[0]=='op' and t[1] in ')]}' and depth:depth.pop()
            continue
        for t in lex(body):
            if t[0]=='op' and t[1] in '([{':depth.append(t[1])
            elif t[0]=='op' and t[1] in ')]}' and depth:depth.pop()
        if depth and depth[-1]=='(' and k+1<len(lines) and body.strip():
            lines[k]=body.rstrip()+' ...'+line[len(body):];fixed+=1
        elif not depth:pass
    return ('\n'.join(lines),[f'줄 이음(...) {fixed}곳 추가']) if fixed else (code,[])
