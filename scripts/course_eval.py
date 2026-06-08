"""강의 과제 기반 코딩 에이전트 평가: 백엔드·추측 디코딩·강의 검색 조건별 속도와 코드 적합도.

문항: 강의 DB에서 풀이 코드가 있는 task(과제 제출본·족보 풀이)의 지시문을 사용자가 선택한 문제로 쓴다.
정답 유출 방지: held_out_answer는 해당 문항의 풀이 코드만 숨기고(같은 과제의 앞 섹션 변수는 유지),
unseen_assessment는 과제/시험 전체를 검색에서 제외한다.
생성 코드는 실행하지 않는다. mlint 정적 분석과 구조 지표(API·변수·수치 제약)만 본다.
클립보드·에디터를 건드리지 않는다.
"""
import argparse,difflib,json,re,statistics,subprocess,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from matlab_agent.agent import Agent,make_client
from matlab_agent.config import load_config
from matlab_agent.course import CourseKnowledge,called_names,used_identifiers
from matlab_agent.knowledge import Knowledge
from matlab_agent.matlab import static_check
from matlab_agent.diagnostics import setup_logging

TRIVIAL={'imshow','title','disp','figure','fprintf','load','plot','xlabel','ylabel','ylim','bar','subplot','string','num2str','char','cellstr','cell','length','size','numel','imread','height'}

def numbers(text):
    text=re.sub(r'^\s*\d+(?:[.-]\d+)*\.?\s','',text,flags=re.M)      # 섹션 번호
    text=re.sub(r'\(\d+(?: points?[^)]*)?\)','',text)                  # 배점
    return sorted({n for n in re.findall(r'(?<![\w.])(\d+(?:\.\d+)?)(?![\w.])',text) if n not in ('1','2','3','0')})

def cases(course,limit=None):
    out=[]
    for t in course.tasks:
        if t['role'] not in ('assignment_answer','exam_solution_unverified') or not t['code']:continue
        apis=[a for a in t['apis'] if a not in TRIVIAL]
        if not apis or len(t['instruction'])<15:continue
        problem=t['heading'].split(' > ')[-1]+'\n'+t['instruction']+('\n'+t['given_code'] if t['given_code'] else '')
        out.append({'id':t['id'],'kind':'fill','assessment':t['assessment'],'problem':problem,'reference':t['code'],
                    'apis':apis,'uses':t['uses'],'numbers':numbers(t['instruction'])})
    # 편집(edit) 문항: 풀이 코드의 학습 옵션 값을 바꾸라는 요청. 대부분의 줄은 그대로 복사해야 한다.
    for t in course.tasks:
        if t['role']!='assignment_answer' and t['role']!='exam_solution_unverified':continue
        m=re.search(r'''(?m)^(?!\s*%).*?(["']?MaxEpochs["']?\s*[,=]\s*)(\d+)''',t['code'])
        if not m or 'trainingOptions' not in t['code']:continue  # 주석 처리된 코드의 편집은 제외
        new=str(int(m[2])+5)
        ref=t['code'][:m.start(2)]+new+t['code'][m.end(2):]
        out.append({'id':t['id']+':edit','kind':'edit','assessment':t['assessment'],
                    'problem':f'Change MaxEpochs to {new}. Keep everything else unchanged.\n'+t['code'],'reference':ref,
                    'apis':[a for a in t['apis'] if a not in TRIVIAL],'uses':t['uses'],'numbers':[new]})
    return out[:limit] if limit else out

def score(case,result):
    code=result.get('code','') or ''
    calls=set(called_names(code));idents=set(used_identifiers(code))|calls
    api_recall=sum(a in calls for a in case['apis'])/len(case['apis']) if case['apis'] else None
    var_recall=sum(v in idents for v in case['uses'])/len(case['uses']) if case['uses'] else None
    nums=[n for n in case['numbers']]
    num_recall=sum(bool(re.search(rf'(?<![\w.]){re.escape(n)}(?![\w])',code)) for n in nums)/len(nums) if nums else None
    legacy=bool(calls&{'trainNetwork','classify'})
    sim=difflib.SequenceMatcher(None,re.sub(r'\s+',' ',case['reference']),re.sub(r'\s+',' ',code)).ratio() if code else 0.0
    exact=case['kind']=='edit' and re.sub(r'\s+','',code)==re.sub(r'\s+','',case['reference'])
    return {'ready':result.get('status')=='ready','api_recall':api_recall,'var_recall':var_recall,'num_recall':num_recall,
            'legacy_api':legacy,'similarity':round(sim,3),'edit_exact':exact if case['kind']=='edit' else None}

def summarize(rows):
    def avg(key,kind=None):
        vals=[r['score'][key] for r in rows if r['score'].get(key) is not None and (kind is None or r['kind']==kind)]
        return round(sum(vals)/len(vals),3) if vals else None
    warm=[r for r in rows if not r.get('cold')]
    secs=sorted(r['seconds'] for r in warm) or [0]
    gen=[r['gen_seconds'] for r in warm if r.get('gen_seconds') is not None]
    tps=[r['eval_count']/r['eval_seconds'] for r in warm if r.get('eval_seconds')]
    drafts=sum(r.get('draft_n',0) for r in rows);acc=sum(r.get('draft_n_accepted',0) for r in rows)
    def p95(v):return sorted(v)[min(len(v)-1,int(round(.95*(len(v)-1))))] if v else None
    return {'n':len(rows),'ready_rate':round(sum(r['score']['ready'] for r in rows)/len(rows),3),
            'static_pass_rate':round(sum(r['static_ok'] for r in rows)/len(rows),3),
            'api_recall':avg('api_recall'),'var_recall':avg('var_recall'),'num_recall':avg('num_recall'),
            'legacy_api_rate':round(sum(r['score']['legacy_api'] for r in rows)/len(rows),3),
            'similarity':avg('similarity'),'edit_exact_rate':avg('edit_exact','edit'),
            'e2e_median_s':round(statistics.median(secs),2),'e2e_p95_s':round(p95(secs),2),
            'gen_median_s':round(statistics.median(gen),2) if gen else None,
            'gen_tokens_per_s_median':round(statistics.median(tps),1) if tps else None,
            'fill_gen_tps':round(statistics.median([r['eval_count']/r['eval_seconds'] for r in warm if r.get('eval_seconds') and r['kind']=='fill']),1) if any(r['kind']=='fill' and r.get('eval_seconds') for r in warm) else None,
            'edit_gen_tps':round(statistics.median([r['eval_count']/r['eval_seconds'] for r in warm if r.get('eval_seconds') and r['kind']=='edit']),1) if any(r['kind']=='edit' and r.get('eval_seconds') for r in warm) else None,
            'draft_acceptance':round(acc/drafts,3) if drafts else None,'retries':sum(r['attempts']>1 for r in rows),
            'errors':sum(1 for r in rows if r.get('error'))}

CONDITIONS={
 # 강의 DB 없이(기존 index.json + R2026a 도움말, 이전 근거 예산) 같은 에이전트를 돌리는 대조군.
 'nocourse_ollama':{'inference_backend':'ollama','course':False,'course_rules':False,'max_evidence_chars':2200},
 'course_ollama':{'inference_backend':'ollama','course':True},
 'course_llama_none':{'inference_backend':'llamacpp','llama_spec_type':'none','course':True},
 'course_llama_ngram_simple':{'inference_backend':'llamacpp','llama_spec_type':'ngram-simple','course':True},
 'course_llama_ngram_mod':{'inference_backend':'llamacpp','llama_spec_type':'ngram-mod','course':True},
 'course_llama_ngram_simple_mod':{'inference_backend':'llamacpp','llama_spec_type':'ngram-simple,ngram-mod','course':True},
 'course_llama_ngram_map_k':{'inference_backend':'llamacpp','llama_spec_type':'ngram-map-k','course':True},
}

def main():
    setup_logging()
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--conditions',default=','.join(CONDITIONS));p.add_argument('--limit',type=int)
    p.add_argument('--split',default='held_out_answer',choices=['held_out_answer','unseen_assessment'])
    p.add_argument('--label',default='course_eval');p.add_argument('--only')
    args=p.parse_args()
    base=load_config();course=CourseKnowledge()
    items=cases(course,args.limit)
    if args.only:items=[c for c in items if c['id'] in args.only.split(',')]
    out=ROOT/'reports'/f'{args.label}_{args.split}.json'
    report={'split':args.split,'cases':len(items),'case_ids':[c['id'] for c in items],'conditions':{},'generated_code_executed':False,'clipboard_accessed':False}
    if out.exists():
        old=json.loads(out.read_text(encoding='utf-8'))
        if old.get('case_ids')==report['case_ids']:report['conditions']=old.get('conditions',{})
    for name in args.conditions.split(','):
        spec=CONDITIONS[name];cfg=dict(base,**{k:v for k,v in spec.items() if k!='course'})
        if spec['inference_backend']=='ollama':
            subprocess.run(['powershell','-NoProfile','-ExecutionPolicy','Bypass','-File',str(ROOT/'scripts/start-server.ps1')],cwd=ROOT,capture_output=True)
        knowledge=Knowledge(course=course if spec['course'] else False)
        client=make_client(cfg)
        try:client.unload()
        except Exception:pass
        from matlab_agent.resources import release_cached_model
        release_cached_model(keep=None)
        agent=Agent(cfg,client=client,knowledge=knowledge)
        rows=[]
        print(f'== {name}',flush=True)
        for i,case in enumerate(items):
            exclude={'task:'+case['id'].removesuffix(':edit')} if args.split=='held_out_answer' else {case['assessment'],case['assessment'].split('/')[-1]}
            start=time.perf_counter();marks=[]
            def progress(stage):marks.append((stage,time.perf_counter()))
            try:
                result=agent.solve(case['problem'],progress=progress,static=True,exclude=exclude);error=None
            except Exception as exc:
                result={'status':'error','code':''};error=getattr(exc,'kind',type(exc).__name__)
            seconds=time.perf_counter()-start
            stages={}
            for (stage,t0),(_,t1) in zip(marks,marks[1:]+[('END',start+seconds)]):stages[stage]=round(stages.get(stage,0)+t1-t0,3)
            atts=result.get('validation',{}).get('attempts',[])
            m=[a.get('metrics',{}) for a in atts]
            ev=sum((x.get('eval_duration') or 0) for x in m)/1e9;cnt=sum((x.get('eval_count') or 0) for x in m)
            static_ok=bool(result.get('code')) and static_check(result['code'],cfg['matlab_exe']).get('status')=='passed'
            row={'id':case['id'],'kind':case['kind'],'cold':i==0,'seconds':round(seconds,3),'stages':stages,'attempts':len(atts),'error':error,
                 'gen_seconds':round(sum((x.get('wall_seconds') or 0) for x in m),3) if m else None,
                 'eval_count':cnt,'eval_seconds':ev,'prompt_tokens':sum((x.get('prompt_eval_count') or 0) for x in m),
                 'draft_n':sum((x.get('draft_n') or 0) for x in m),'draft_n_accepted':sum((x.get('draft_n_accepted') or 0) for x in m),
                 'static_ok':static_ok,'score':score(case,result),'code':result.get('code',''),'status':result.get('status'),
                 'validation_errors':[a.get('errors') for a in atts]}
            rows.append(row)
            print(json.dumps({k:row[k] for k in ('id','kind','seconds','stages','attempts','error','status','eval_count')}|{'tps':round(cnt/ev,1) if ev else None},ensure_ascii=True),flush=True)
        report['conditions'][name]={'config':{k:v for k,v in spec.items()},'summary':summarize(rows),'rows':rows}
        print(json.dumps(report['conditions'][name]['summary'],ensure_ascii=False),flush=True)
        out.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        try:client.unload()
        except Exception:pass
    print(out)

if __name__=='__main__':main()
