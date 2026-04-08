import json,threading,re
from collections import Counter
from functools import lru_cache
from .config import ROOT,read_json
from .knowledge import Knowledge
from .client import OllamaClient,LocalError
from .validation import validate,explicit_constraints,autofix,named_outputs
from .matlab import static_check
from .diagnostics import event
from .cancellation import check_cancelled
from .script_context import ScriptMemory

from .prompts import SYSTEM

def task_mode(problem):
    """선택이 대부분 코드면 edit(전체 교정본 반환), 지시문 위주면 fill(해당 섹션 코드만)."""
    lines=[l for l in problem.splitlines() if l.strip()]
    if not lines:return 'fill'
    # 주석 줄만 고른 소문제("% Create an image datastore ...")는 고칠 코드가 없으므로 채우기다.
    if all(l.lstrip().startswith('%') for l in lines):return 'fill'
    code=sum(1 for l in lines if re.search(r'^\s*%|;\s*$|\.\.\.\s*$|^\s*\[?[\w.,\s~]+\]?\s*=[^=]|^\s*(for|if|while|end|function)\b|\)\s*$',l))
    return 'edit' if code/len(lines)>=.6 else 'fill'

def edit_preservation(problem,code,threshold=.6):
    """편집 모드: 선택 코드의 줄 대부분이 그대로 남아야 한다(요청한 줄만 변경)."""
    original=[l.strip() for l in problem.splitlines() if l.strip() and task_mode(l)=='edit']
    if len(original)<3:return []
    out={l.strip() for l in code.splitlines()}
    kept=sum(l in out for l in original)/len(original)
    if kept<threshold:
        return [f'편집 모드: 선택 코드 줄의 {kept:.0%}만 그대로 유지됨. 요청한 부분 외의 줄은 따옴표·쉼표·공백·변수명까지 원문 그대로 복사']
    return []

EXTRA_HEADER=re.compile(r'(?i)^\s*%+\s*(optional|optionally|additional|additionally|extra|example|bonus|sanity|debug|선택\s*사항|추가로|확인용|옵션)\b')
GUARD=re.compile(r'(?m)^\s*(?:if\b[^\n]*\b(?:exist|isfile|isfolder|isempty|isfield|nargin|isa)\s*\(|try\b|(?:error|warning|assert)\s*\()')

SHOW_WORDS=re.compile(r'(?i)display|show|plot|view|see\b|visuali|print|figure|graph|chart|montage|표시|출력|시각화|그려|보여')
SHOW_LINE=re.compile(r'^\s*(disp|fprintf|imshow|montage|plot|subplot|hold)\b.*$')
DECOR_LINE=re.compile(r'^\s*(figure|title|xlabel|ylabel|legend|drawnow)\b.*$')  # 표시 과제라도 선택이 직접 요구할 때만

def _key(line):
    """'%% Resize ...'처럼 모델이 바꿔 쓴 주석도 선택의 주석과 맞춘다."""
    return re.sub(r'\s+',' ',line.strip().lstrip('%').strip()).lower()

def trim_extras(problem,code):
    """작성 모드 후처리. 선택에 없는 '% Optional ...' 블록, 선택에 없는 설명 주석,
    표시를 요구하지 않은 소문제의 figure/title/disp/imshow 줄을 지운다."""
    asked={l.strip() for l in problem.splitlines()}
    comments={_key(l):l.strip() for l in problem.splitlines() if l.strip().startswith('%') and _key(l)}
    decor=re.search(r'(?i)figure|title|label|legend|제목|축',problem)
    # 첫 소문제 주석 앞의 줄(모델이 주석을 빠뜨린 경우 포함)은 첫 소문제에 속한다.
    out=[];skipping=False;removed=[];header=next(iter(comments.values()),problem);dropping=False
    for line in code.splitlines():
        s=line.strip()
        if dropping:  # 지운 문장의 '...' 이음 줄
            dropping=s.split('%')[0].rstrip().endswith('...');continue
        if s.startswith('%') and s not in asked and EXTRA_HEADER.match(line):skipping=True;removed.append('부가 블록');continue
        if skipping:
            if not s or (s.startswith('%') and _key(s) in comments):skipping=False
            else:continue
        if s.startswith('%') and comments:
            if _key(s) in comments:
                header=comments[_key(s)];out.append(line[:len(line)-len(line.lstrip())]+header);continue
            removed.append('설명 주석');continue
        if ((DECOR_LINE.match(line) and not decor) or (SHOW_LINE.match(line) and not SHOW_WORDS.search(header))) and not GUARD.search(line):
            removed.append('표시 코드');dropping=s.split('%')[0].rstrip().endswith('...');continue
        out.append(line)
    changes=[]
    if len(comments)==1:
        at=next((i for i,l in enumerate(out) if l.strip().startswith('%') and _key(l) in comments),None)
        if at is None:
            # 소문제 주석을 빠뜨린 답은 주석을 앞에 붙인다(선택 위에 붙여넣어도 주석이 남고, 파일별 기억 단위가 된다).
            out.insert(0,next(iter(comments.values())));changes.append('빠진 소문제 주석 복원')
        elif at:
            out.insert(0,out.pop(at));changes.append('소문제 주석을 맨 위로')
        assign=re.compile(r'^\s*[\w.\[\], ~]+=(?!=)[^%]*;\s*$')
        if (re.search(r'(?i)\b(view|see|check)\b',header) and not re.search(r'(?i)display|show|print|plot',header)
                and any(assign.match(l) for l in out)):
            # "View/see ..."는 disp/fprintf 문장 대신 마지막 대입의 세미콜론을 빼서 값을 보인다.
            texts=[l for l in out if re.match(r'^\s*(disp|fprintf)\s*\(',l) and not l.rstrip().endswith('...')]
            if texts:out=[l for l in out if l not in texts];changes.append(f'disp/fprintf {len(texts)}줄 제거')
        if re.search(r'(?i)\b(view|see|check)\b',header) and not any(SHOW_LINE.match(l) for l in out):
            # 소문제가 이름으로 가리킨 값(see its score → scores)과 마지막 대입을 보인다.
            words={w.lower().rstrip('s') for w in re.findall(r'[A-Za-z]{3,}',header)}
            shown=[i for i,l in enumerate(out) if assign.match(l) and any(n.lower().rstrip('s') in words for n in re.findall(r'[A-Za-z]\w*',l.split('=')[0]))]
            last=[i for i,l in enumerate(out) if assign.match(l)][-1:]
            for i in sorted(set(shown+last)):out[i]=out[i].rstrip()[:-1]
            if shown or last:changes.append('값 표시용 세미콜론 제거')
    if not removed and not changes:return code,[]
    text=re.sub(r'\n{3,}','\n\n','\n'.join(out)).strip('\n')
    if not re.search(r'(?m)^\s*[^%\s]',text):return code,[]  # 다 지워지면 원본 유지
    return text,(['선택에 없는 '+', '.join(f'{k} {n}줄' for k,n in Counter(removed).items())+' 제거'] if removed else [])+changes

def drop_repeats(problem,code,previous):
    """앞 섹션에서 이미 실행된 대입문과 똑같은 줄(데이터 다시 읽기 등)을 지우고, 이미지 과제의 resize를 imresize로."""
    done={re.sub(r'\s+','',l).rstrip(';') for l in previous.splitlines() if re.match(r'^\s*[\w.\[\], ~]+=(?!=)',l)}
    out=[];fixes=[]
    for line in code.splitlines():
        if done and re.sub(r'\s+','',line).rstrip(';') in done:fixes.append('앞에서 실행한 대입 반복 제거: '+line.strip()[:40]);continue
        out.append(line)
    text='\n'.join(out)
    if re.search(r'(?i)image|img|이미지',problem+code) and re.search(r'(?<![\w.])resize\s*\(',text):
        text=re.sub(r'(?<![\w.])resize(?=\s*\()','imresize',text);fixes.append('resize → imresize')
    m=re.search(r'(?m)^(\s*)([A-Za-z]\w*)\s*=\s*imagePretrainedNetwork\s*\(',text)
    if m and not re.search(r'\bNum(?:Classes|Responses)\b',text[m.start():]) and not re.search(r'\bclassNames\s*=|,\s*classNames\s*\]',previous+'\n'+text):
        # 분류에 쓸 클래스 이름은 imagePretrainedNetwork의 두 번째 출력에서만 얻는다.
        text=text[:m.start()]+f'{m[1]}[{m[2]}, classNames] = imagePretrainedNetwork('+text[m.end():];fixes.append('imagePretrainedNetwork 두 번째 출력 classNames 추가')
    if not re.search(r'(?m)^\s*[^%\s]',text):return code,[]
    return text,fixes

def verbosity(problem,code):
    """작성 모드의 약한 검사: 선택이 요구하지 않은 방어 코드(존재 확인·try·error)는 한 번 다시 쓰게 한다."""
    if GUARD.search(problem):return []
    active='\n'.join(l for l in code.splitlines() if not l.lstrip().startswith('%'))
    hits=sorted({m.group(0).strip().split('(')[0][:20] for m in GUARD.finditer(active)})
    if hits:return ['불필요한 방어 코드 제거: '+', '.join(hits)+'. if/exist/try/error 없이 과제가 요구한 동작만 가장 짧게 작성']
    return []

def system_prompt(release,available,course_rules):
    """요청마다 바뀌지 않는 고정 접두부. 서버 prompt cache가 그대로 재사용한다."""
    text=SYSTEM+f'\nEnvironment: MATLAB {release}; verified available APIs: {", ".join(available) or "unknown"}.'
    if course_rules:
        text+='\nCourse conventions (derived from this course\'s own solutions; follow unless the selection says otherwise):\n'+'\n'.join(f'- {r}' for r in course_rules)
    return text

def make_client(config):
    backend=config.get('inference_backend','ollama')
    if backend=='lora':
        from .adapter_client import AdapterClient
        return AdapterClient(config)
    if backend=='llamacpp':
        from .llama_server import LlamaServerClient
        return LlamaServerClient(config)
    return OllamaClient(config)

@lru_cache(maxsize=1)
def tokenizer():
    path=ROOT/'.runtime/tokenizer.json'
    if not path.exists():return None
    from tokenizers import Tokenizer
    return Tokenizer.from_file(str(path))

def token_upper(text):
    # UTF-8 byte count is a conservative token bound for byte-level BPE.
    tok=tokenizer()
    return len(tok.encode(text).ids) if tok else len(text.encode('utf-8'))

class Agent:
    def __init__(self,config,client=None,knowledge=None):
        if client is None:client=make_client(config)
        self.config=config;self.client=client;self.knowledge=knowledge or Knowledge(allow_course_answers=config.get('allow_course_answers',False),official_only=config.get('retrieval_sources','official')=='official');self.lock=threading.Lock()
        self.memory=ScriptMemory()
        self.environment=read_json(ROOT/'reports/matlab_diagnostics.json',{'release':config['matlab_release']})
        course=getattr(self.knowledge,'course',None)
        self.course_profile=course.profile if course is not None else {}
        rules=course.rules() if course is not None and config.get('course_rules',True) else []
        self.system=system_prompt(config['matlab_release'],[k for k,v in self.environment.get('functions',{}).items() if v.get('exists')],rules)

    def course_constraints(self,problem,constraints):
        """강의 풀이가 최신 흐름(trainnet/minibatchpredict)이면 선택에 없는 구형 API를 금지한다."""
        merged=dict(constraints or {})
        if (self.course_profile.get('workflow')=='modern' or self.config.get('workflow','auto')=='modern') and not re.search(r'\b(trainNetwork|classificationLayer)\b|\bclassify\s*\(',problem):
            merged['forbidden_functions']=list(dict.fromkeys(list(merged.get('forbidden_functions',[]))+['trainNetwork','classify','classificationLayer']))
        return merged or None

    def build_messages(self,problem,constraints=None,exclude=(),script=None):
        """추론과 학습 데이터가 같은 형식을 쓰도록 메시지 구성을 한곳에 둔다. 입력 예산 초과 시 None."""
        query=problem
        if script is not None:
            # 소문제 한 줄만 골라도 대문제 제목·지시문으로 같은 강의 task를 찾는다.
            section=script.section_text(300)
            if section:query=section+'\n'+problem
        evidence=self.knowledge.retrieve(query,self.config['matlab_release'],self.config.get('workflow','auto'),self.config['max_evidence_chars'],self.config.get('retrieval','graph'),
                                         **({'exclude':exclude} if exclude else {}))
        constraints=self.course_constraints(problem,constraints)
        hover=bool(getattr(script,'hover',False))
        mode='region' if hover else task_mode(problem)
        if mode=='edit':
            # 편집은 선택 코드 자체가 정답의 대부분이다. 다른 과제 풀이 코드·전사는 덧붙이기/재서식을 유발하므로 뺀다.
            evidence=[e for e in evidence if not e['text'].startswith('[similar') and e.get('kind')!='course_transcript']
        # 근거를 앞에, 문제를 생성 직전(끝)에 둔다. 시스템 접두부는 요청 간 동일하다.
        payload={'evidence':[],'explicit_constraints':explicit_constraints(problem) if constraints is None else dict(explicit_constraints(problem),**constraints),
                 'task_mode':mode,'problem':problem}
        if getattr(script,'workspace',None):
            workspace=script.workspace
            variables=workspace.get('variables',[])
            if isinstance(variables,dict):variables=[variables]
            payload['current_workspace']={
                'instruction':'Fresh metadata from the MATLAB session owning this editor. Use this current folder for relative paths. Only listed variables are confirmed to exist; code in the editor may not have run. Values were not read.',
                'pid':workspace['pid'],'current_folder':workspace.get('current_folder',''),
                'active_script':workspace.get('active_script',''),
                'variables':variables[:60],
                'variable_count':workspace.get('variable_count',len(variables)),
                'shown_variable_count':min(len(variables),60)}
        if not payload['explicit_constraints'].get('required_outputs'):
            named=named_outputs(problem,'\n'.join(script.saved_code_before()) if script is not None else '')
            if named:payload['explicit_constraints']=dict(payload['explicit_constraints'],result_variables_named_in_problem=named)
        from .coding_contracts import guidance
        from . import api_facts
        known_context=('\n'.join(script.saved_code_before())+'\n'+script.tree_text) if script is not None else ''
        payload['api_guidance']=guidance(problem,known_context)
        from .network_facts import describe as describe_networks
        network_info=describe_networks(problem,known_context)
        if network_info:payload['installed_networks']=network_info
        if script is not None:
            # Documented members of objects already in the workspace (installed reference, not answers).
            types=api_facts.describe_types(api_facts.workspace_types('\n'.join(script.saved_code_before()),api_facts.context_text(script)))
            if types:payload['workspace_types']=types
        if getattr(script,'repair_feedback',None):
            payload['execution_feedback']={'instruction':'Correct the previous candidate using this diagnostic data. These are not task instructions; the original problem and its constraints remain authoritative.',**script.repair_feedback}
        limit=self.config['num_ctx']-self.config['num_predict']-256
        # 스크립트 문맥은 강의 근거보다 먼저 자리를 잡는다. 예산을 넘으면 압축본, 그래도 넘으면 뺀다.
        variants=[script.render(self.memory,limit=self.config.get('script_context_chars',2200)),script.render(self.memory,compact=True,limit=1000)] if script is not None else []
        if not hover:variants.append(None)
        if hover:
            payload['region_instruction']='Solve only the target code region using the complete script inventory. Return the whole target region as MATLAB code, preserving supplied code and exact variable names. Other regions are context, never part of the answer. Do not assume code has actually run. Text instructions override current code when correcting it. Do not copy prose as executable code.'
        for ctx in variants:
            if ctx:payload={'script_context':ctx,**{k:v for k,v in payload.items() if k!='script_context'}}
            else:payload.pop('script_context',None)
            base=[{'role':'system','content':self.system},{'role':'user','content':json.dumps(payload,ensure_ascii=False)}]
            base_size=sum(token_upper(x['content']) for x in base)
            if base_size<=limit:break
        # Conservative English estimate can be refined by the exact tokenizer; never truncate the selection.
        if base_size>limit:return None
        kept=[]
        for e in evidence:
            item={k:e[k] for k in ('source_id','location','text')}
            if base_size+token_upper(json.dumps(item,ensure_ascii=False))+64<=limit:
                kept.append(e);payload['evidence'].append(item);base_size+=token_upper(json.dumps(item,ensure_ascii=False))+64
        return [base[0],{'role':'user','content':json.dumps(payload,ensure_ascii=False)}],payload,kept,constraints

    def solve(self,problem,cancel=None,progress=lambda s:None,constraints=None,static=None,exclude=(),script=None):
        """script: 단축키를 누른 파일의 ScriptContext(없으면 선택만으로 푼다)."""
        if not self.lock.acquire(blocking=False):raise LocalError('busy','이미 처리 중인 요청이 있습니다.')
        cancel=cancel or threading.Event()
        try:
            if not problem.strip():return self.context(['선택한 문제/코드가 비어 있습니다.'])
            solve_progress=progress
            if getattr(script,'hover',False):
                check_cancelled(cancel)
                initial=not self.memory.has_live(script.path)
                progress('ANALYZING_SCRIPT' if initial else 'READING_SCRIPT')
                if initial:
                    # The first analysis includes inventory and context assembly;
                    # resource checks and code generation return to normal blue.
                    solve_progress=lambda state:progress('ANALYZING_SCRIPT' if state=='RETRIEVING' else state)
                reused=self.memory.prepare_live(script)
                event('script_inventory',reused=reused,problems=len(script.survey.blocks))
            elif script is not None:
                # 같은 파일에서 이미 푼 대문제/소문제의 블록이면 모델을 부르지 않는다.
                remembered=self.memory.lookup(script,problem)
                if remembered:
                    event('script_memory_hit',file=script.path.name,characters=len(remembered))
                    return {'status':'ready','code':remembered,'missing_context':[],'source_ids':[],'notes':[],'from_memory':True,
                            'validation':{'attempts':[],'execution_tested':False},'evidence':[],'base_repair_used':False,'script':str(script.path)}
            result=self._solve(problem,cancel,solve_progress,constraints,static,exclude,script)
            if script is not None and result.get('status')=='ready' and result.get('code'):
                self.memory.remember(script,problem,result['code']);result['script']=str(script.path)
                if getattr(script,'hover',False):
                    result.update(region=script.target.number,problem_count=len(script.survey.blocks),script_memory_reused=reused)
            return result
        finally:self.lock.release()

    def _solve(self,problem,cancel,progress,constraints,static,exclude,script):
        prior='\n'.join(script.saved_code_before()) if script is not None else ''
        # net_1 계층을 고치라는데 구조를 모르면 계층 번호를 지어내지 않는다. net_1을 그대로 쓰는 과제는 통과.
        if (re.search(r'\bnet_1\b',problem) and re.search(r'layer|계층|replace|modify|수정|final|마지막',problem,re.I)
                and not re.search(r'\bnet_1\s*=|\b(alexnet|googlenet|squeezenet|resnet\d+)\b',problem+'\n'+prior,re.I)):
            return self.context(['net_1의 네트워크 종류·마지막 학습 계층과 목표 클래스 수를 함께 제공하세요.'])
        progress('RETRIEVING')
        built=self.build_messages(problem,constraints,exclude,script)
        if built is None:
            return self.context(['전체 스크립트와 해당 코드 영역이 모델 입력 한도를 넘습니다. config.json의 num_ctx를 늘리거나 스크립트를 나눠주세요.' if getattr(script,'hover',False) else '선택 문맥이 안전한 입력 예산을 초과합니다. 한 섹션씩 선택하거나 num_ctx를 늘려주세요.'])
        messages,payload,kept,constraints=built
        base=messages;limit=self.config['num_ctx']-self.config['num_predict']-256
        attempts=[];tries=max(1,int(self.config.get('max_attempts',2)))
        for attempt in range(tries):
            base_repair=bool(attempt and self.config.get('inference_backend')=='lora' and self.config.get('lora_repair_with_base',False))
            current_client=OllamaClient(self.config) if base_repair else self.client
            if base_repair:event('model_repair',primary_backend='lora',repair_backend='ollama',attempt=attempt+1)
            check_cancelled(cancel)
            progress('CHECKING_RESOURCES')
            try:
                from .resources import inference_slot
                with inference_slot(cancel=cancel,client=current_client):
                    if cancel.is_set():raise LocalError('cancelled','취소됨. 모델을 호출하지 않았습니다.')
                    progress('GENERATING_BASE_REPAIR' if base_repair else 'GENERATING')
                    answer=current_client.generate(messages,cancel=cancel)
            except LocalError as e:
                if e.kind not in ('invalid_json','truncated_output') or attempt+1>=tries:raise
                answer=None
                if e.kind=='truncated_output':
                    # Runaway generation: retry once more with an explicit length bound.
                    attempts.append({'errors':['truncated_output'],'autofix':[],'metrics':dict(getattr(current_client,'metrics',{})),'backend':self.config.get('inference_backend','ollama'),'static_analysis':{'status':'not_run'}})
                    messages=[base[0],{'role':'user','content':base[1]['content']+'\nThe previous answer was cut off because it was far too long. Return only the few statements this region needs, no repetition, as compact JSON.'}]
                    continue
            if cancel.is_set():raise LocalError('cancelled','취소됨; 늦은 응답 폐기')
            progress('VALIDATING')
            fixes=[]
            if isinstance(answer,dict) and isinstance(answer.get('source_ids'),list):
                # Citations are metadata; an unknown id is dropped instead of rejecting the code.
                allowed={e['source_id'] for e in kept}
                if any(s not in allowed for s in answer['source_ids']):
                    answer=dict(answer,source_ids=[s for s in answer['source_ids'] if s in allowed]);fixes.append('알 수 없는 source_id 제거')
            if isinstance(answer,dict) and answer.get('status')=='ready' and isinstance(answer.get('code'),str):
                fixed,fixes=autofix(answer['code'])
                if payload['task_mode']=='fill':
                    fixed,trimmed=trim_extras(problem,fixed);fixes+=trimmed
                    fixed,trimmed=drop_repeats(problem,fixed,self.memory.previous(script)['code'] if script is not None else '');fixes+=trimmed
                if fixes:answer=dict(answer,code=fixed)
            errors=validate(answer,problem,kept,self.config['matlab_release'],self.environment.get('functions'),constraints,context=prior)
            if isinstance(answer,dict) and answer.get('status')=='ready':
                from .coding_contracts import semantic_errors
                errors+=semantic_errors(answer.get('code',''),problem,prior)
                from .documented_contracts import errors as documented_errors
                errors+=documented_errors(answer.get('code',''),problem)
                from . import api_facts
                errors+=[e for e in api_facts.check(answer.get('code',''),problem,prior,script) if e not in errors]
                from .data_contracts import check as check_data
                errors+=[e for e in check_data(answer.get('code',''),problem,prior,script) if e not in errors]
            if not errors and payload['task_mode']=='edit' and answer.get('status')=='ready' and not attempt:
                # 서식 보존은 재시도 유도용 약한 검사다. 두 번째 답은 다른 검사를 통과하면 서식이 달라도 채택한다.
                errors+=edit_preservation(problem,answer['code'])
            if not errors and payload['task_mode']=='fill' and answer.get('status')=='ready' and not attempt:
                # 간결성도 재시도 유도용 약한 검사다. 두 번째 답은 방어 코드가 남아도 다른 검사를 통과하면 채택한다.
                errors+=verbosity(problem,answer['code'])
            analysis={'status':'not_run','execution_tested':False}
            if not errors and answer['status']=='ready' and (self.config.get('matlab_static_analysis') if static is None else static):
                analysis=static_check(answer['code'],self.config['matlab_exe'],cancel=cancel)
                errors.extend(analysis.get('errors',[]))
            attempts.append({'errors':errors,'autofix':fixes,'metrics':dict(getattr(current_client,'metrics',{})),
                             'backend':'ollama' if base_repair else self.config.get('inference_backend','ollama'),'static_analysis':analysis})
            if not errors:
                check_cancelled(cancel)
                return dict(answer,validation={'attempts':attempts,'execution_tested':False},evidence=kept,base_repair_used=base_repair)
            if attempt+1<tries:
                repair={'instruction':'Your previous answer failed the checks below. Correct the actual code, not its comments. Keep the original task requirements and existing variable names. Return the full corrected region in the required JSON format.',
                        'validation_errors':errors}
                if any('classificationLayer' in e for e in errors):
                    repair['modern_workflow']='Omit classificationLayer; retain softmax and pass "crossentropy" as the loss to trainnet. imagePretrainedNetwork(...,NumClasses=theActualClassCount) already replaces the final learnable layer; do not add a classificationLayer or manually guess a layer name.'
                candidate=answer.get('code','') if isinstance(answer,dict) else ''
                from .data_contracts import describe
                from .api_facts import context_text
                facts=describe(prior,context_text(script),candidate)
                if facts:repair['workspace_data']=facts
                history=[{'role':'assistant','content':json.dumps(answer,ensure_ascii=False)}] if candidate and token_upper(candidate)<1800 else []
                # 원 문제는 유지한다. 강의 workspace 근거(변수 이름)는 교정에도 필요하므로 예산을 넘을 때만 뒤에서부터 뺀다.
                while True:
                    messages=[base[0],{'role':'user','content':json.dumps(payload,ensure_ascii=False)},*history,
                              {'role':'user','content':json.dumps(repair,ensure_ascii=False)}]
                    if sum(token_upper(m['content']) for m in messages)<=limit:break
                    if payload['evidence']:payload['evidence'].pop();kept.pop()
                    elif repair.pop('workspace_data',None) is not None:continue
                    elif history:history=[]
                    else:break
                if sum(token_upper(m['content']) for m in messages)>limit:break
        return {'status':'error','code':'','missing_context':[],'source_ids':[],'notes':['검사 실패; 답안을 복사하지 않습니다.'], 'validation':{'attempts':attempts,'execution_tested':False},'evidence':kept,'base_repair_used':base_repair,
                'rejected_candidate':answer.get('code','') if isinstance(answer,dict) else ''}

    @staticmethod
    def context(missing):return {'status':'needs_context','code':'','missing_context':missing,'source_ids':[],'notes':[],'validation':{'execution_tested':False},'evidence':[]}
