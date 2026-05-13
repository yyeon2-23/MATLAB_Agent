"""강의 DB의 풀이 task를 추론 프롬프트와 같은 형식의 SFT(문답) 데이터로 내보낸다.

- 입력: 에이전트가 실제로 보내는 system/user 메시지(강의 규칙·workspace·R2026a 구문 근거 포함).
  해당 문항의 풀이 코드는 근거에서 숨겨, 모델이 정답 복사가 아니라 workspace 이름과 지시문을 쓰도록 한다.
- 출력: {status, code, missing_context, source_ids, notes} JSON. 기존 train_qlora.py가 그대로 읽는 형식.
- 검증: 코드 실행은 하지 않는다. mlint 구문 검사 + 에이전트 정책 검사(validate)를 통과해야 verification.passed.
- 승인: 사용자 본인 과제 제출본(student_submission)은 검사 통과 시 approved. 족보 풀이(틀릴 수 있음)는
  pending_review로 두며 --approve-exam-solutions를 줄 때만 승인한다. 학습기는 approved 행만 받는다.
- 편집형 문항: 풀이 코드의 학습 옵션 값을 바꾸는 결정적 변형을 추가한다(정답을 기계적으로 만들 수 있음).
"""
import argparse,json,re,sys
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from matlab_agent.config import load_config
from matlab_agent.agent import Agent
from matlab_agent.course import CourseKnowledge
from matlab_agent.knowledge import Knowledge
from matlab_agent.matlab import static_check
from matlab_agent.validation import validate
from training.data import content_hash,group_split

def rows(approve_exam=False):
    cfg=load_config();course=CourseKnowledge()
    agent=Agent(cfg,client=object(),knowledge=Knowledge(course=course))
    out=[];skipped=Counter()
    for t in course.tasks:
        if t['role'] not in ('assignment_answer','exam_solution_unverified') or not t['code'].strip():continue
        if len(t['instruction'])<10:skipped['no_instruction']+=1;continue
        problem=t['heading'].split(' > ')[-1]+'\n'+t['instruction']+('\n'+t['given_code'] if t['given_code'] else '')
        variants=[('fill',problem,t['code'])]
        m=re.search(r'''(?m)^(?!\s*%).*?(["']?MaxEpochs["']?\s*[,=]\s*)(\d+)''',t['code'])
        if m and 'trainingOptions' in t['code']:
            new=str(int(m[2])+5)
            variants.append(('edit',f'Change MaxEpochs to {new}. Keep everything else unchanged.\n'+t['code'],t['code'][:m.start(2)]+new+t['code'][m.end(2):]))
        for kind,prob,code in variants:
            built=agent.build_messages(prob,exclude={'task:'+t['id']})
            if built is None:skipped['over_budget']+=1;continue
            messages,payload,kept,constraints=built
            answer={'status':'ready','code':code.strip(),'missing_context':[],'source_ids':[],'notes':[]}
            errors=validate(answer,prob,kept,cfg['matlab_release'],agent.environment.get('functions'),constraints)
            analysis=static_check(answer['code'],cfg['matlab_exe'])
            passed=not errors and analysis.get('status')=='passed'
            trust=course.sources[t['source_id']]['trust']
            approved=passed and (trust=='student_submission' or approve_exam)
            # 문항 단위 그룹: 같은 문항의 작성형/편집형 변형은 같은 분할에 들어가 중복 누출을 막는다.
            # (과제 단위로 묶으면 과제 수가 적어 validation/test가 비어 학습기가 거부한다.)
            group='course:'+t['id']
            row={'id':f"{t['id']}:{kind}",'group_id':group,'split':group_split(group),'source_ids':[t['source_id']],
                 'messages':messages,'answer':answer,'kind':kind,'trust':trust,
                 'review_status':'approved' if approved else 'pending_review','training_allowed':True,
                 'rights_note':'사용자 본인 수업 자료·제출물을 개인 학습용 로컬 모델에만 사용(재배포 금지)'}
            row['verification']={'method':'mlint_static_and_agent_policy','passed':passed,'errors':errors+analysis.get('errors',[]),
                                 'execution_tested':False,'content_sha256':content_hash(row)}
            out.append(row)
    # 분할은 기존 규칙(그룹 이름 해시) 그대로다. 승인 행이 train/validation/test에 모두 들어가는
    # 첫 접두어를 결정적으로 고른다(학습기는 세 분할이 모두 있어야 실행된다).
    for salt in range(100):
        prefix=f'course{salt}:'
        splits=Counter(group_split(prefix+r['group_id'].split(':',1)[1]) for r in out if r['review_status']=='approved')
        if all(splits[s] for s in ('train','validation','test')):break
    for r in out:
        r['group_id']=prefix+r['group_id'].split(':',1)[1];r['split']=group_split(r['group_id'])
    skipped['group_prefix']=prefix
    return out,skipped

def main():
    if hasattr(sys.stdout,'reconfigure'):sys.stdout.reconfigure(encoding='utf-8')
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--out',default=str(ROOT/'training/course_sft.jsonl'))
    p.add_argument('--approved-out',default=str(ROOT/'training/course_sft.approved.jsonl'))
    p.add_argument('--approve-exam-solutions',action='store_true')
    args=p.parse_args()
    data,skipped=rows(args.approve_exam_solutions)
    with open(args.out,'w',encoding='utf-8') as f:
        for r in data:f.write(json.dumps(r,ensure_ascii=False)+'\n')
    approved=[r for r in data if r['review_status']=='approved']
    with open(args.approved_out,'w',encoding='utf-8') as f:
        for r in approved:f.write(json.dumps(r,ensure_ascii=False)+'\n')
    report={'rows':len(data),'approved':len(approved),'pending_review':len(data)-len(approved),
            'by_kind':dict(Counter(r['kind'] for r in data)),'by_trust':dict(Counter(r['trust'] for r in data)),
            'approved_split':dict(Counter(r['split'] for r in approved)),'verification_failed':sum(not r['verification']['passed'] for r in data),
            'skipped':dict(skipped),'execution_tested':False,
            'note':'예시 수가 적어(수십 개) QLoRA 단독 효과는 제한적. 기본 성능 향상은 강의 DB 검색·규칙으로 얻고, 이 데이터는 형식·관례 정렬용.'}
    (ROOT/'reports/course_sft_report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False,indent=2))

if __name__=='__main__':main()
