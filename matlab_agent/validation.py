"""보수적 형식/제약 검사. MATLAB 파서 또는 보안 샌드박스가 아닙니다."""
import re,math
from functools import lru_cache
from .knowledge import release_key

MIN_RELEASE={'trainnet':'R2023b','imagePretrainedNetwork':'R2024a','minibatchpredict':'R2024a','scores2label':'R2024a','dlnetwork':'R2019b'}

def explicit_constraints(problem):
    result={'options':{},'forbidden_functions':[],'required_functions':[],'preserve_assignments':{},'required_assignments':[]}
    outputs=re.findall(r'(?im)\brequired output(?: variable names|s)\s*\)?\s*:\s*([^\n.]+)',problem)
    if outputs:result['required_outputs']=list(dict.fromkeys(n for line in outputs for n in re.findall(r'[A-Za-z]\w*',line) if n!='and'))
    # Narrow, explicit instruction form. Do not guess names from arbitrary prose.
    for name,api in re.findall(r'\bcreate\s+([A-Za-z]\w*)\s+using\s+([A-Za-z]\w*)\b',problem,re.I):
        result['required_assignments'].append(name)
        result['required_functions'].append(api)
    for option,alias in [('InitialLearnRate',r'initial learning rate|learning rate|학습률'),('MaxEpochs',r'epochs?|에포크')]:
        # "Change MaxEpochs to 15" / "학습률을 0.001로": 지시문의 값이 코드 속 기존 값보다 먼저 나온다.
        p=rf'(?:{option}|{alias})(?:[\s\x27\x22,:=은는을를]|\bto\b|->)*([0-9]+(?:\.[0-9]+)?(?:[eE][-+]?[0-9]+)?)'
        uncommented='\n'.join(l for l in problem.splitlines() if not l.lstrip().startswith('%'))  # 주석 속 값은 요구 사항이 아님
        values=re.findall(p,uncommented,re.I)
        ranged=bool(re.search(r'\b\d+(?:\.\d+)?\s+(?:to|through)\s+\d',uncommented,re.I))
        changed=re.search(rf'(?i)\b(?:change|set|update)\s+{option}\s+to\s+([0-9.eE+\-]+)',uncommented)
        if changed:result['options'][option]=float(changed[1].rstrip('.'))
        elif values and not ranged and len(set(values))==1:result['options'][option]=float(values[0])
    solvers=set(re.findall(r'\b(sgdm|adam|rmsprop)\b',problem,re.I))
    if len(solvers)==1:result['solver']=next(iter(solvers)).lower()
    prose='\n'.join(l for l in problem.splitlines() if not re.search(r'=|;\s*$|\.\.\.\s*$',l))
    for name,value in re.findall(r'(?m)^\s*([A-Za-z]\w*)\s*=\s*([0-9]+(?:\.[0-9]+)?(?:e[-+]?\d+)?)\s*;',problem):
        # 지시문이 그 변수를 바꾸라고 언급하면 보존 대상이 아니다.
        # "lr를"처럼 조사가 붙어도 변수 이름을 인식한다.
        if not re.search(rf'(?<![A-Za-z0-9_]){re.escape(name)}(?![A-Za-z0-9_])',prose):result['preserve_assignments'][name]=float(value)
    return result

# Result variables named in prose ("Return X", "Store ... in X", "... as X"). Conservative:
# a name must follow a result verb or a destination preposition and look like a variable.
RESULT_VERBS={'store','return','produce','create','build','make','compute','obtain','collect','give','save','define'}
DESTINATION_VERBS={'store','save','put','place','return','load','compute','convert','extract','take','encode','split','resize','rescale',
                   'average','select','decode','apply','collect','list','obtain','build','make','produce','create','give','assign','record'}
ARTICLES={'a','an','the'}
TYPE_WORDS={'scalar','numeric','logical','categorical','string','cell','single','double','uint8','column','row','vector','matrix','array',
            'table','struct','structure','variable','new','binary','integer','boolean','real','complex','text','character'}
NOT_NAMES={'it','them','its','their','this','that','these','those','each','every','all','both','one','two','only','also','then','just','and','or',
           'result','results','value','values','output','outputs','answer','data','number','numbers','total','average','sum','mean','maximum',
           'minimum','max','min','size','length','order','place','position','time','case','way','use','first','last','second','third','same',
           'any','some','none','following','follows','above','below','previous','next','other','another','most','least','more','less',
           'datastore','datastores','network','networks','layer','layers','image','images','figure','figures','plot','plots','chart','charts',
           'model','models','function','functions','object','objects','file','files','folder','folders','copy','list','version','field','fields'}
NAME_FOLLOWERS={'and','or','as','with','without','for','from','using','whose','that','which','so','to','in','into','on','by','over','per',
                'after','before','holding','containing','where','then','keeping','preserving','only',','}


def _result_names(tokens,i,documented):
    """Names starting at tokens[i]: optional article and type words, a name, then ', name' / 'and name'."""
    j=i
    if j<len(tokens) and tokens[j].lower() in ARTICLES:j+=1
    skipped=0
    while (j<len(tokens) and tokens[j].lower() in TYPE_WORDS and skipped<4
           and not (j+1>=len(tokens) or tokens[j+1].lower() in NAME_FOLLOWERS)):
        j+=1;skipped+=1

    def is_name(k):
        if k>=len(tokens) or tokens[k]==',':return False
        w=tokens[k]
        # A variable is a MATLAB identifier; hyphenated size phrases (2-by-1), type words and prose nouns are not.
        if not re.fullmatch(r'[A-Za-z]\w*',w) or w.lower() in ARTICLES|NOT_NAMES|TYPE_WORDS:return False
        if re.search(r'[a-z][A-Z]|\d|_',w):return True  # code-shaped: camelCase, digits, underscores
        if not re.fullmatch(r'[a-z][a-z0-9]*',w) or documented(w):return False
        return k+1>=len(tokens) or tokens[k+1].lower() in NAME_FOLLOWERS

    names=[]
    if not is_name(j):return names
    names.append(tokens[j]);j+=1
    while j<len(tokens):
        k=j
        if tokens[k]==',':k+=1
        if k<len(tokens) and tokens[k].lower()=='and':k+=1
        if k==j or not is_name(k):break
        names.append(tokens[k]);j=k+1
    return names


def named_outputs(problem,prior=''):
    """Variables the problem prose asks to produce, excluding names that already exist in earlier code."""
    from .api_facts import documented
    lines=[l for l in problem.splitlines() if not re.search(r'(?i)required output|=|;\s*$',l) and not l.lstrip().startswith('%')]
    text=re.sub(r'\([^()]*\)',' ',' '.join(lines))
    text=re.sub(r'\b[\w-]+\.(?:mat|csv|png|jpe?g|wav|mlx?|txt)\b',' ',text,flags=re.I)
    existing=set(re.findall(r'[A-Za-z]\w*',prior))
    found=[]
    for clause in re.split(r'[.;:!?\n]',text):
        tokens=re.findall(r"[A-Za-z][\w-]*|,",clause);verbs=set()
        for i,t in enumerate(tokens):
            low=t.lower()
            if low in RESULT_VERBS:found+=_result_names(tokens,i+1,documented)
            if low in ('in','into','as') and verbs&DESTINATION_VERBS:found+=_result_names(tokens,i+1,documented)
            verbs.add(low)
    return [n for n in dict.fromkeys(found) if n not in existing]


@lru_cache(maxsize=1)
def known_api_names():
    """설치된 R2026a 도움말의 함수/클래스 이름(소문자). DB가 없으면 빈 집합 → 검사 생략."""
    try:
        from .course import known_functions
        return frozenset(known_functions() or ())
    except Exception:return frozenset()

# 소형 모델이 자주 지어내는 생성자 이름 → R2026a 실제 이름. 대상이 설치 도움말에 있을 때만 바꾼다.
ALIASES={'bidirectionalLSTMLayer':'bilstmLayer','biLSTMLayer':'bilstmLayer','BiLSTMLayer':'bilstmLayer','bilstmlayer':'bilstmLayer',
         'LSTMLayer':'lstmLayer','LstmLayer':'lstmLayer','denseLayer':'fullyConnectedLayer','fullyconnectedLayer':'fullyConnectedLayer',
         'conv2dLayer':'convolution2dLayer','convolutionLayer':'convolution2dLayer','maxPool2dLayer':'maxPooling2dLayer',
         'maxPoolingLayer':'maxPooling2dLayer','batchNormLayer':'batchNormalizationLayer','imageInput':'imageInputLayer',
         'augmentedImageDataStore':'augmentedImageDatastore','imageDataStore':'imageDatastore'}

def autofix(code):
    """의도가 명백한 실수만 결정적으로 고친다. (고친 코드, 수정 목록)."""
    fixes=[]
    if '\\"' in code and not re.search(r"'[^'\n]*\\\"[^'\n]*'",code):
        # JSON 이스케이프가 코드에 남은 경우(disp(\"x\")). MATLAB에는 \" 이스케이프가 없어 구문 오류가 된다.
        code=code.replace('\\"','"');fixes.append('\\" → "')
    from .api_facts import escaped_continuation_fix,escaped_statement_fix
    code,more=escaped_continuation_fix(code);fixes+=more
    code,more=escaped_statement_fix(code);fixes+=more
    lines=code.split('\n');continued=False
    for i,line in enumerate(lines):
        # 앞 줄이 ...로 이어지면 함수 인수(name=value)일 수 있으므로 건드리지 않는다.
        m=None if continued else re.match(r'^(\s*)([A-Za-z]\w*\s*,\s*[A-Za-z]\w*(?:\s*,\s*[A-Za-z]\w*)*)\s*=(?!=)(.*)$',line)
        if m:
            lines[i]=f'{m[1]}[{m[2].strip()}] ={m[3]}';fixes.append('다중 출력 대괄호 추가: '+m[2].strip())
        continued=bool(re.search(r'\.\.\.',line.split('%')[0]))
    code='\n'.join(lines)
    from .api_facts import continuation_fix
    code,more=continuation_fix(code);fixes+=more
    def lower_arch(m):
        # imagePretrainedNetwork identifiers are lower-case; "GoogLeNet" errors at run time.
        return m[1]+m[2]+m[3].lower()+m[2]
    fixed=re.sub(r'''(imagePretrainedNetwork\s*\(\s*)(["'])([A-Za-z][\w-]*)\2''',lambda m:lower_arch(m) if m[3]!=m[3].lower() else m[0],code)
    if fixed!=code:code=fixed;fixes.append('imagePretrainedNetwork 이름 소문자화')
    known=known_api_names()
    for wrong,right in ALIASES.items():
        if known and right.lower() in known and wrong.lower() not in known and re.search(rf'(?<![\w.]){wrong}\s*\(',code):
            code=re.sub(rf'(?<![\w.]){wrong}(?=\s*\()',right,code);fixes.append(f'{wrong} → {right}')
    return code,fixes

def call_arguments(code,name):
    """최상위 쉼표로 나눈 호출 인수 목록(문자열·괄호 안 쉼표 무시). 줄 이음(...)을 허용한다."""
    code=re.sub(r'\.\.\.[^\n]*\n',' ',code);out=[]
    for m in re.finditer(r'(?<![\w.])'+re.escape(name)+r'\s*\(',code):
        depth=0;args=[];cur='';quote=None;i=m.end()
        while i<len(code):
            ch=code[i]
            if quote:
                cur+=ch
                if ch==quote:quote=None
            elif ch in '"\'' and (ch=='"' or not cur.strip() or cur.rstrip()[-1] in ',(=[{ '):
                quote=ch;cur+=ch
            elif ch in '([{':depth+=1;cur+=ch
            elif ch in ')]}':
                if depth==0:
                    args.append(cur.strip());break
                depth-=1;cur+=ch
            elif ch==',' and depth==0:args.append(cur.strip());cur=''
            else:cur+=ch
            i+=1
        out.append([a for a in args if a])
    return out

def validate(answer,problem,evidence,release,functions=None,constraints=None,context=''):
    errors=[]
    if not isinstance(answer,dict):return ['응답은 JSON 객체여야 함']
    expected={'status','code','missing_context','source_ids','notes'}
    if set(answer)!=expected:return ['JSON 필드 불일치']
    if answer['status'] not in ('ready','needs_context','error') or not isinstance(answer['code'],str):return ['JSON status/code 형식 오류']
    for field in ('missing_context','source_ids','notes'):
        if not isinstance(answer[field],list) or any(not isinstance(x,str) for x in answer[field]):return [field+' 형식 오류']
    known={e['source_id'] for e in evidence}
    if set(answer['source_ids'])-known:errors.append('허용되지 않은 source_id')
    code=answer['code']
    if answer['status']!='ready':
        if code:errors.append('ready 이외의 응답은 code가 비어 있어야 함')
        if answer['status']=='needs_context' and not answer['missing_context']:errors.append('부족한 문맥을 명시해야 함')
        return errors
    if not code.strip():errors.append('빈 코드')
    if answer['missing_context']:errors.append('부족한 문맥이 있으면 ready 불가')
    if '```' in code or '<think>' in code:errors.append('코드펜스/내부 메모 금지')
    active='\n'.join(l for l in code.splitlines() if not l.lstrip().startswith('%'))
    requested=(constraints or {}).get('required_outputs',explicit_constraints(problem).get('required_outputs',[]))
    if requested and not re.search(r'(?m)(?:^|[;,])\s*load\s*\(',active):
        from .api_facts import Analysis
        defined=Analysis(code).defined()|Analysis(context).defined()
        missing=[n for n in requested if n not in defined]
        if missing:errors.append('Missing explicitly required output variables: '+', '.join(missing)+'. Compute every requested output using the given inputs.')
    elif not requested and not re.search(r'(?m)(?:^|[;,])\s*load\s*\(',active):
        named=named_outputs(problem,context)
        if named:
            from .api_facts import Analysis
            defined=Analysis(code).defined()|Analysis(context).defined()
            missing=[n for n in named if n not in defined]
            if missing:errors.append('The problem names these result variables, but the code never assigns them: '+', '.join(missing)
                                     +'. Assign each result to exactly that name; do not rename it.')
    calls=set(re.findall(r'\b([a-zA-Z]\w*)\s*\(',active))
    for api,min_release in MIN_RELEASE.items():
        if api in calls and release_key(release)<release_key(min_release):errors.append(f'{api}: {min_release} 이상 필요')
    if functions:
        for api in calls & set(functions):
            if not functions[api].get('exists'):errors.append(f'설치 환경에 {api} 없음')
    if 'trainNetwork' in calls and calls & {'trainnet','dlnetwork','imagePretrainedNetwork'}:errors.append('legacy/modern 학습 흐름 혼용')
    if 'trainnet' in calls and 'classificationLayer' in calls:errors.append('trainnet에 구형 classificationLayer 사용')
    for args in call_arguments(active,'trainnet'):
        # trainnet(ds,net,lossFcn,options) 또는 trainnet(X,Y,net,lossFcn,options). 손실 인수를 빠뜨리면 실행 오류.
        if len(args)<4:errors.append('trainnet 인수 부족: trainnet(data, net, "crossentropy", options) 형식(손실 함수 필요)')
        elif len(args)>=5 and re.search(r'(?i)(ds|aug|datastore|imds)\w*$',args[0]) and not re.search(r'(?i)^[xy]',args[0]):
            # datastore는 이미 레이블을 포함한다. 두 번째 인수에 레이블/테스트 데이터를 넣으면 잘못된 호출.
            errors.append(f'trainnet 형식 오류: datastore({args[0]})는 레이블을 포함하므로 trainnet({args[0]}, net, "crossentropy", options) 4개 인수 사용')
    if autofix(code)[1] and any(f.startswith('다중') for f in autofix(code)[1]):
        errors.append('다중 출력은 대괄호가 필요함: [a, b] = f(...) (a, b = f(...)는 a를 표시하고 b에만 대입)')
    known=known_api_names()
    if known:
        for name in sorted(calls):
            # 계층/데이터저장소/네트워크 생성자 이름을 지어내는 경우(예: bidirectionalLSTMLayer)를 잡는다.
            if (re.search(r'(Layer|Datastore|Network|Detector)$',name) and name.lower() not in known
                    and not re.search(rf'(?<![\w.]){re.escape(name)}\s*=(?!=)',active) and name not in problem):
                errors.append(f'R2026a 도움말에 없는 함수: {name}')
    layer_calls=calls&{'convolution2dLayer','fullyConnectedLayer','lstmLayer','bilstmLayer','reluLayer','maxPooling2dLayer'}
    if (layer_calls and re.search(r'=\s*\[',active) and not calls&{'imageInputLayer','sequenceInputLayer','featureInputLayer','inputLayer','image3dInputLayer'}
            and not re.search(r'\b(replaceLayer|addLayers|removeLayers|connectLayers)\b|\.Layers\b|\blayers\s*\(\s*\d+',active)):
        errors.append('새 계층 배열은 입력 계층(imageInputLayer/sequenceInputLayer 등)으로 시작해야 함')
    for args in call_arguments(active,'scores2label'):
        if len(args)<2:errors.append('scores2label(scores, classNames) 형식: 클래스 이름 인수 필요')
        elif re.match(r'''^(\{|\[|["']|(string|categorical)\s*\(\s*[\{\["'])''',args[1]) and args[1] not in problem:
            errors.append('클래스 이름을 직접 지어냄: [net, classNames] = imagePretrainedNetwork(...)의 classNames 또는 categories(labels) 사용')
    if re.search(r'\baugmentedImageDatastore\s*\(\s*\d+\s*,\s*\d+',active):errors.append('augmentedImageDatastore([height width], imds, ...) 형식 필요: 이미지 크기는 벡터이고 두 번째 인수는 datastore')
    for outputs in re.findall(r'\[([^\]]+)\]\s*=\s*imageDatastore\s*\(',active):
        if len([x for x in re.split(r'[,\s]+',outputs.strip()) if x])>1:
            errors.append('imageDatastore는 출력 하나만 반환함: imds=imageDatastore(...); aug=augmentedImageDatastore([h w],imds,...)를 별도로 작성')
    if re.search(r'\baugmentedImageDatastore\s*\(\s*\[[^\]]+\]\s*,\s*\[\s*\]\s*[,)]',active):
        errors.append('augmentedImageDatastore 입력 데이터가 비어 있음: 두 번째 인수로 실제 이미지 datastore 또는 이미지 배열 필요')
    if re.search(r'''LabelSource["']?\s*[,=]\s*["'](?!foldernames["']|none["'])''',active,re.I):errors.append('LabelSource는 foldernames 또는 none이어야 함')
    if re.search(r'\blayers\s*\(\s*23\s*\)',active) and not re.search(r'\balexnet\b',problem+'\n'+context,re.I):errors.append('AlexNet 확인 없이 고정 layers(23) 사용')
    c=explicit_constraints(problem)
    if constraints:
        for k,v in constraints.items():
            if isinstance(v,dict):c.setdefault(k,{}).update(v)
            else:c[k]=v
    for option,value in c['options'].items():
        vals=re.findall(rf'''\b{option}["']?\s*[,=]\s*([0-9.eE+\-]+)''',active)
        try:ok=bool(vals) and all(math.isclose(float(v),value,rel_tol=1e-9) for v in vals)
        except ValueError:ok=False
        if not ok:errors.append(f'{option}={value} 제약 불일치')
    if c.get('solver') and not re.search(r'''trainingOptions\s*\(\s*["']'''+re.escape(c['solver'])+r'''["']''',active,re.I):errors.append('solver 제약 불일치')
    for api in c['forbidden_functions']:
        if api in calls:errors.append(f'금지 함수: {api}')
    for api in c['required_functions']:
        if api not in calls:errors.append(f'필수 함수 누락: {api}')
    for name in c['required_assignments']:
        single=rf'(?:^|[;\n])\s*{re.escape(name)}\s*=(?!=)'
        multi=rf'(?:^|[;\n])\s*\[[^\]\n]*\b{re.escape(name)}\b[^\]\n]*\]\s*=(?!=)'
        if not re.search(single,active) and not re.search(multi,active):
            errors.append(f'요청한 출력 변수에 대입 필요: {name}')
    for name,value in c['preserve_assignments'].items():
        for got in re.findall(rf'\b{re.escape(name)}\s*=\s*([0-9.eE+\-]+)\s*;',active):
            if not math.isclose(float(got),value):errors.append(f'제공 변수 변경: {name}')
    return errors
