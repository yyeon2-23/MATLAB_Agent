"""Conservative data-flow checks using preceding code and declared data only.

No MATLAB execution, answer lookup, guessed dimensions, or rewriting. Unknown
expressions stay unknown. Facts describe syntax, not proof of prior execution.
"""
import re
from dataclasses import dataclass,replace
from .api_facts import Analysis,statements,_significant,_assign_split,context_text,workspace_types
from .validation import call_arguments

IDENT=r'[A-Za-z]\w*'
NUMERIC={'double','single','uint8','uint16','uint32','int8','int16','int32','logical','numeric'}

@dataclass(frozen=True)
class Fact:
    kind:str='unknown'
    shape:tuple=()
    layout:str=''
    origin:str=''
    fmt:str=''
    complex:bool=False
    architecture:str=''
    layer_index:int=0

UNKNOWN=Fact()

# Arrays without properties: name the documented function that gives what a member access was reaching for.
MEMBER_ALTERNATIVES={
    'categorical':'Categorical arrays have no properties: use categories({v}) for the category names, countcats({v}) for counts per category, '
                  'numel(categories({v})) for the number of classes, and string({v}) for text.',
    'numeric':'Numeric arrays have no fields: use size({v}), numel({v}) or indexing {v}(...).',
    'cell':'Cell arrays have no fields: use {v}{{k}} for contents, numel({v}) for the count, or cellfun to apply a function to each cell.',
}

def literal(s):
    m=re.fullmatch(r'''(["'])([^"'\n]*)\1''',s.strip())
    return m[2] if m else None

def option(args,name):
    for k,a in enumerate(args):
        m=re.match(re.escape(name)+r'\s*=(?!=)(.*)',a,re.I|re.S)
        if m:return m[1].strip()
        if (literal(a) or '').lower()==name.lower() and k+1<len(args):return args[k+1]
    return ''

def arguments(expr,fn):
    found=call_arguments(expr,fn)
    return found[0] if found else []

def declarations(text):
    out={}
    for m in re.finditer(r'\b('+IDENT+r')\s*(?:\(\s*)?(double|single|uint8|uint16|logical|categorical|cell|struct|table)\b\s*(?:\[\s*)?([\d xX×,]*)',text):
        dims=tuple(int(x) for x in re.findall(r'\d+',m[3]))
        out[m[1]]=Fact('numeric' if m[2] in NUMERIC else m[2],dims,origin=m[1])
    # Shared declarations: "heldA and heldB [h w c n]" inherit the explicitly
    # typed array immediately before them, never from variable-name guesses.
    pattern=r'\b(double|single|uint8|uint16|logical)\s*\[[\d\s,xX]+\]\s*,\s*((?:'+IDENT+r'\s*(?:,|\band\b)\s*)*'+IDENT+r')\s*\[([\d\s,xX]+)\]'
    for m in re.finditer(pattern,text):
        dims=tuple(int(x) for x in re.findall(r'\d+',m[3]))
        for n in re.findall(IDENT,m[2]):
            if n!='and':out.setdefault(n,Fact('numeric',dims,origin=n))
    for m in re.finditer(r'\btable\s+('+IDENT+r')\s*:',text):out[m[1]]=Fact('table',origin=m[1])
    for name,kind in workspace_types('',text).items():out.setdefault(name,Fact(kind,origin=name))
    if re.search(r'(?i)channels?\s*(?:[-×x]|by|\sby\s)*\s*time',text):
        out={n:replace(f,layout='CT') if f.kind=='cell' else f for n,f in out.items()}
    return out

def expression(s,state):
    s=s.strip().rstrip(';').strip()
    if s in state:return state[s]
    member=re.fullmatch(r'(.+)\.(Layers|Weights|Name|InputSize)',s)
    if member:
        base=expression(member[1],state)
        if member[2]=='Layers' and base.kind=='dlnetwork' and base.architecture:
            return Fact('layers',architecture=base.architecture)
        if base.kind=='layer' and base.architecture:
            from .network_facts import layer
            info=layer(base.architecture,base.layer_index)
            if member[2]=='Weights' and info.get('weights_size'):
                return Fact('numeric',tuple(info['weights_size']),origin=s)
            if member[2]=='Name' and info:return Fact('char',origin=s)
        return UNKNOWN
    indexed_layer=re.fullmatch(r'(.+\.Layers)\((\d+)\)',s)
    if indexed_layer:
        base=expression(indexed_layer[1],state)
        if base.kind=='layers':return Fact('layer',architecture=base.architecture,layer_index=int(indexed_layer[2]))
    method=re.match(r'^('+IDENT+r')\.detect\s*\(',s)
    if method and 'objectdetector' in state.get(method[1],UNKNOWN).kind.lower():return Fact('numeric',layout='boxes',origin=s)
    if literal(s) is not None:return Fact('string' if s.startswith('"') else 'char')
    if re.fullmatch(r'[-+]?\d+(?:\.\d+)?',s):return Fact('numeric',(1,1))
    if s.startswith('{') and s.endswith('}'):return Fact('cell')
    if s.startswith('[') and s.endswith(']') and re.fullmatch(r'[\d\s.,;+\-eE\[\]]+',s):return Fact('numeric')
    member=re.fullmatch(r'('+IDENT+r')\.(Labels|Files)',s)
    if member and state.get(member[1],UNKNOWN).kind=='imageDatastore':
        return Fact('categorical' if member[2]=='Labels' else 'cell',origin=s)
    m=re.match(r'^('+IDENT+r')\s*\(',s)
    if not m:return UNKNOWN
    fn=m[1];args=arguments(s,fn)
    if fn in state:
        src=state[fn]
        if src.kind=='layers' and len(args)==1 and re.fullmatch(r'\d+',args[0]):
            return Fact('layer',architecture=src.architecture,layer_index=int(args[0]))
        layout='linear_boxes' if src.layout=='boxes' and len(args)==1 else src.layout
        if src.kind=='cell':return replace(src,shape=(),layout=layout)
        return replace(src,shape=(),layout=layout)
    first=expression(args[0],state) if args else UNKNOWN
    if fn in NUMERIC|{'zeros','ones','rand','randn','size','numel','length','mean','sum','max','min','cellfun','imread','imresize','mat2gray','reshape','squeeze'}:
        if fn=='cellfun' and (literal(option(args,'UniformOutput'))=='false' or option(args,'UniformOutput')=='false'):return Fact('cell')
        if fn in ('imresize','mat2gray','reshape','squeeze') and first.kind!='unknown':return replace(first,shape=())
        shape=()
        if fn in ('zeros','ones','rand','randn'):
            sizes=[a for a in args if re.fullmatch(r'\d+',a)]
            shape=tuple(map(int,sizes)) if sizes else ()
        return Fact('numeric',shape,layout='image' if fn=='imread' else '',origin=s)
    if fn in ('abs','real','imag'):return replace(first,complex=False)
    if fn in ('fft','fft2','spectrogram','stft'):return Fact('numeric',complex=True,origin=s)
    if fn=='scores2label':return Fact('categorical',origin='prediction:'+args[0].strip() if args else '')
    if fn=='categorical':return Fact('categorical',origin=s)
    if fn in ('string','cellstr','cell','struct','table'):return Fact({'cellstr':'cellchar'}.get(fn,fn),origin=s)
    if fn=='load':return Fact('struct',origin=s) if not any(literal(a)=='-ascii' for a in args) else Fact('numeric')
    if fn=='imageDatastore':return Fact('imageDatastore',origin=s)
    if fn=='augmentedImageDatastore':return Fact('augmentedImageDatastore',origin=s)
    if fn=='combine':return Fact('CombinedDatastore',origin=s)
    if fn=='readall' and first.kind in ('imageDatastore','CombinedDatastore'):return Fact('cell',origin=s)
    if fn=='readimage' and first.kind=='imageDatastore':return Fact('numeric',layout='image',origin=s)
    if fn=='trainingOptions':
        fmt=option(args,'InputDataFormats')
        return Fact('trainingOptions',fmt=literal(fmt) or ('dynamic' if fmt else ''))
    if fn=='minibatchpredict' and len(args)>1 and (expression(args[1],state).kind=='numeric' or first.layout=='image_network'):
        return Fact('cell' if option(args,'UniformOutput')=='false' else 'numeric',origin=s)
    if fn=='imagePretrainedNetwork':return Fact('dlnetwork',layout='image_network',origin=s,
        architecture=(literal(args[0]) or '') if args and not option(args,'NumClasses') and not option(args,'NumResponses') else '')
    if fn=='trainnet':return Fact('dlnetwork',layout='image_network' if first.kind in ('numeric','imageDatastore','augmentedImageDatastore') else '',origin=s)
    if fn in ('dlnetwork','replaceLayer'):return Fact('dlnetwork',layout=first.layout,origin=s)
    if fn=='detect' and 'objectdetector' in first.kind.lower():return Fact('numeric',layout='boxes',origin=s)
    return UNKNOWN

def code_statements(code):
    for raw in statements(code):
        sig=_significant(raw)
        if not sig:continue
        # Preserve spaces so numeric vectors and command syntax remain valid.
        text=''.join(t[1] for t in raw).strip();eq=_assign_split(sig)
        yield text,sig,eq

def apply_statement(text,sig,eq,state):
    if eq is None:return
    lhs=sig[:eq];rhs=text[sig[eq][2]-sig[0][2]+1:].strip()
    if lhs and lhs[0][1]=='[':
        outs=[t[1] for t in lhs if t[0]=='id' or t[1]=='~']
        method=re.match(r'('+IDENT+r')\.detect\s*\(',rhs)
        det_args=arguments(rhs,'detect')
        detector=method[1] if method else det_args[0] if det_args else ''
        if re.match(r'(?:'+IDENT+r'\.)?detect\s*\(',rhs) and 'objectdetector' in state.get(detector,UNKNOWN).kind.lower():
            for n,f in zip(outs,[Fact('numeric',layout='boxes'),Fact('numeric'),Fact('categorical')]):
                if n!='~':state[n]=f
        elif rhs.startswith('imagePretrainedNetwork('):
            for n,f in zip(outs,[expression(rhs,state),Fact('cellchar')]):
                if n!='~':state[n]=f
        else:
            for n in outs:
                if n!='~':state.pop(n,None)
    elif len(lhs)==1 and lhs[0][0]=='id':
        name=lhs[0][1];f=expression(rhs,state)
        if f.kind!='unknown':state[name]=f
        else:state.pop(name,None)
    elif len(lhs)>2 and lhs[1][1]=='{' and lhs[0][1] in state:
        if expression(rhs,state).kind=='string':state[lhs[0][1]]=Fact('cellstring')
    elif len(lhs)==3 and lhs[1][1]=='.' and lhs[2][1]=='InputDataFormats' and lhs[0][1] in state:
        state[lhs[0][1]]=replace(state[lhs[0][1]],fmt=literal(rhs) or 'dynamic')
    elif lhs and lhs[0][1] in state and state[lhs[0][1]].architecture:
        # Unknown indexed/property mutations invalidate baseline layer facts.
        state[lhs[0][1]]=replace(state[lhs[0][1]],architecture='')

def workspace(prior,text=''):
    state=declarations(text)
    for stmt,sig,eq in code_statements(prior):apply_statement(stmt,sig,eq,state)
    return state

def describe(prior,text='',problem=''):
    state=workspace(prior,text);names=list(state)
    relevant=[n for n in names if re.search(r'\b'+re.escape(n)+r'\b',problem)]
    chosen=list(dict.fromkeys(relevant+names[-10:]))[:14]
    return [f'{n}: {state[n].kind}'+(f' shape={list(state[n].shape)}' if state[n].shape else '')+
            (f' layout={state[n].layout}' if state[n].layout else '')+
            (f' from {state[n].origin[:100]}' if state[n].origin.startswith('prediction:') else '') for n in chosen]

def check(code,problem='',prior='',script=None,text=None):
    text=context_text(script) if text is None else text
    state=workspace(prior,text);errors=[]
    channel_time=bool(re.search(r'(?i)channels?\s*(?:[-×x]|by|\sby\s)*\s*time|channels?\s*[×x]\s*time',text+'\n'+problem))
    for stmt,sig,eq in code_statements(code):
        analysis=Analysis(stmt)
        for name in set(analysis.calls):
            f=state.get(name,UNKNOWN)
            if f.kind!='numeric' or not f.shape:continue
            for args in call_arguments(stmt,name):
                for k,arg in enumerate(args):
                    if not re.fullmatch(r'\d+',arg):continue
                    if k==len(args)-1:
                        import math
                        bound=math.prod(f.shape[k:])
                    else:bound=f.shape[k] if k<len(f.shape) else 1
                    if int(arg)<1 or int(arg)>bound:
                        errors.append(f'{name} has declared shape {list(f.shape)}; index {arg} in dimension {k+1} is out of bounds (maximum {bound}). Preserve the intended observation/channel/filter axes.')
        for var in set(analysis.braces):
            if state.get(var,UNKNOWN).kind in ('numeric','categorical','dlnetwork'):
                errors.append(f'{var} is {state[var].kind}, not a cell array. Index with parentheses, preserving the intended dimensions.')
        for var,member,_ in analysis.members:
            f=state.get(var,UNKNOWN)
            if f.kind in ('numeric','categorical','cell','cellstring','cellchar'):
                errors.append(f'{var} is {f.kind}; dot access .{member} is invalid. '+MEMBER_ALTERNATIVES.get(f.kind,MEMBER_ALTERNATIVES['cell']).format(v=var))
        for fn in ('insertObjectAnnotation','boxLabelDatastore','imagesc','imshow','cellfun','trainingOptions','minibatchpredict','trainnet','reshape','scores2label','dlnetwork','whos','replaceLayer'):
            for args in call_arguments(stmt,fn):
                if fn=='replaceLayer' and len(args)>=3:
                    if expression(args[1],state).kind in ('numeric','layer','layers'):
                        errors.append('replaceLayer requires the existing layer NAME as text, not a number or layer object. Read the appropriate network.Layers(index).Name.')
                    if expression(args[2],state).kind=='numeric':
                        errors.append('The replacement in replaceLayer must be a Layer object/array, not numeric sizes or weights. Construct the appropriate layer with the requested dimensions.')
                    net=expression(args[0],state);name=literal(args[1])
                    if net.architecture and name is not None:
                        from .network_facts import catalogue
                        rows=catalogue().get(net.architecture,[])
                        if rows and name not in {r['name'] for r in rows}:
                            errors.append(f'{name} is not a layer of the unmodified {net.architecture} network. Read the actual name from its Layers; its input layer is named {rows[0]["name"]}.')
                if fn=='dlnetwork' and args and expression(args[0],state).kind=='dlnetwork':
                    errors.append(f'{args[0]} is already a dlnetwork. Do not call dlnetwork on it again. Keep the existing network or use replaceLayer to modify its layers.')
                if fn=='whos' and args and expression(args[0],state).kind=='numeric':
                    errors.append('whos takes variable NAMES as text, not their numeric contents. Quote the variable name, or inspect its size with size(variable).')
                if fn=='insertObjectAnnotation' and len(args)>=4:
                    boxes=expression(args[2],state);labels=expression(args[3],state)
                    if boxes.layout=='linear_boxes':errors.append('Rectangle positions lost their four columns through linear indexing. Filter the box matrix as boxes(mask,:), and scores/labels with the same mask.')
                    if labels.kind in ('categorical','cellstring'):errors.append('Annotation labels must be a string array or cell array of character vectors, not categorical or cells containing strings. Use string(labels) or a string annotation vector.')
                if fn=='boxLabelDatastore' and args and expression(args[0],state).kind in ('cell','numeric','categorical'):
                    errors.append('boxLabelDatastore requires an annotation TABLE with one box-label column per class. Parentheses T(:,columns) preserve a table; braces/dot indexing extract its contents.')
                if fn=='scores2label' and args and expression(args[0],state).layout=='boxes':
                    errors.append('detect returns box coordinates as its first output, not classification probabilities. Request [boxes,scores,labels]=detect(detector,image); preserve the detector labels instead of applying scores2label to boxes.')
                if fn in ('imagesc','imshow') and args and expression(args[0],state).complex:
                    errors.append('Image color data must be real. A spectral transform is complex: render abs(S) or power, or use the plotting form of the spectral function.')
                if fn=='cellfun' and len(args)>1 and expression(args[1],state).kind in ('numeric','categorical'):
                    errors.append(f'{args[1]} is not a cell array. Use array operations rather than cellfun.')
                if fn=='trainingOptions':
                    value=option(args,'ValidationData')
                    if value.startswith('[') and value.endswith(']'):
                        kinds={state[n].kind for n in re.findall(IDENT,value) if n in state}
                        if 'numeric' in kinds and 'categorical' in kinds:errors.append('ValidationData cannot concatenate images and categorical labels in [...]. Pass predictors and responses as a cell pair {XValidation,YValidation}.')
                if fn in ('minibatchpredict','trainnet') and len(args)>1 and channel_time:
                    data=args[1] if fn=='minibatchpredict' else args[0]
                    if expression(data,state).layout=='CT':
                        fmt_expr=option(args,'InputDataFormats')
                        fmt=(literal(fmt_expr) or ('dynamic' if fmt_expr else '')) if fn=='minibatchpredict' else state.get(args[-1],UNKNOWN).fmt
                        known=fn=='minibatchpredict' or state.get(args[-1],UNKNOWN).kind=='trainingOptions'
                        if known and fmt not in ('CTB','dynamic'):errors.append('The declared sequence cells are channels-by-time. Use InputDataFormats="CTB" for minibatchpredict, or in the trainingOptions passed to trainnet. Do not transpose or reinterpret time as channels.')
                if fn=='reshape' and args and not call_arguments(code,'imresize') and re.search(r'(?i)resize.*(?:activation|channel)|resize the activation',problem):
                    errors.append('Spatial resizing needs interpolation with imresize(channel,size(originalImage,[1 2])). reshape only rearranges existing elements and cannot resize an activation map.')
        if channel_time and re.search(r'(?i)length|time steps',problem) and re.search(r'cellfun\s*\(\s*@size\s*,',stmt):
            errors.append('For channels-by-time cells, each sequence length is one scalar size(x,2). Use cellfun(@(x)size(x,2),sequences); size(x) returns both dimensions.')
        for m in re.finditer(r'('+IDENT+r'(?:\(:\))?)\s*(?:==|~=)\s*('+IDENT+r'(?:\(:\))?)',stmt):
            kinds={expression(m[1],state).kind,expression(m[2],state).kind}
            if kinds=={'numeric','categorical'}:errors.append('Numeric prediction scores cannot be compared directly to categorical labels. Convert scores with scores2label using the correct class order, then compare corresponding labels.')
        if re.search(r'(?i)accuracy|fraction.*correct',problem):
            for m in re.finditer(r'('+IDENT+r')\s*==\s*(scores2label\([^;]+\)|'+IDENT+r')',stmt):
                left=expression(m[1],state);right=expression(m[2],state)
                if left.origin.startswith('prediction:') and left.origin==right.origin:
                    errors.append('This compares predictions with the same predictions, producing a tautological accuracy. Compare predicted labels to the independent ground-truth labels for those observations.')
        apply_statement(stmt,sig,eq,state)
    return list(dict.fromkeys(errors))
