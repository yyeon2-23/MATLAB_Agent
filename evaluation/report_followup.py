"""Preserve the Claude handoff and report measured follow-up results separately."""
import argparse,collections,hashlib,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]

def read(name):
    p=ROOT/'reports'/name
    return json.loads(p.read_text(encoding='utf-8')) if p.exists() else None

def score(name):
    rows=read(name+'.json')
    if not rows:return None
    rows=[r for r in rows if r['status']!='gui_static_only']
    return dict(label=name,passed=sum(r['status']=='passed' for r in rows),total=len(rows),
                counts=dict(collections.Counter(r['status'] for r in rows)),failures=[r for r in rows if r['status']!='passed'])

def changes(before,after):
    a={r['id']:r['status'] for r in read(before+'.json') if r['status']!='gui_static_only'}
    b={r['id']:r['status'] for r in read(after+'.json') if r['status']!='gui_static_only'}
    assert a.keys()==b.keys()
    return {'gained':[n for n in a if a[n]!='passed' and b[n]=='passed'],
            'lost':[n for n in a if a[n]=='passed' and b[n]!='passed']}

def main():
    p=argparse.ArgumentParser();p.add_argument('--fresh',required=True);p.add_argument('--repair',required=True);a=p.parse_args()
    before=score('corpus_claude_before_fresh_runtime');before_repair=score('corpus_claude_before_repair_runtime')
    fresh=score(a.fresh);repair=score(a.repair)
    novel_before=score('holdout3_baseline_runtime');novel_after=score('holdout3_improved_runtime')
    deployment=read('deployment_followup.json')
    cycle=read('corpus_dataflow_repair_cycle.json')
    iteration_scores=[]
    for step in cycle['history']:
        s=score(Path(step['runtime']).stem)
        iteration_scores.append({'round':step['round'],'passed':s['passed'],'total':s['total']})
    labels=['corpus_claude_before_fresh_runtime','corpus_claude_before_repair_runtime',a.fresh,a.repair]
    metadata=[read(label+'.meta.json') for label in labels]
    assert all(m and m['grader_sha256']==metadata[0]['grader_sha256'] and m['corpus_sha256']==metadata[0]['corpus_sha256'] for m in metadata)
    frozen=json.loads((ROOT/'evaluation/followup_frozen.json').read_text(encoding='utf-8'))
    assert frozen['module_sha256']=={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in (ROOT/'matlab_agent').glob('*.py')}
    assert all(read(m['predictions'])['module_sha256']==frozen['module_sha256'] for m in metadata[2:])
    assert read('holdout3_improved.json')['module_sha256']==frozen['module_sha256']
    result={'session_id':'54cb9e4f-ec00-421f-8054-cab098d133e1','session_finished_utc':'2026-10-19T01:18:16.988Z',
            'before':before,'before_repair':before_repair,'fresh':fresh,'repair':repair,
            'holdout_baseline':novel_before,'holdout_improved':novel_after,'deployment':deployment,
            'weights_trained':False,'answer_retrieval':False,'matlab_feedback_round_limit':3,
            'feedback_iterations':iteration_scores,
            'fresh_changes':changes('corpus_claude_before_fresh_runtime',a.fresh),
            'repair_changes':changes('corpus_claude_before_repair_runtime',a.repair),
            'all_executable_regions_passed':repair['passed']==repair['total']}
    assert all(x and x['total']==117 for x in (before,before_repair,fresh,repair))
    assert all(x and x['total']==15 for x in (novel_before,novel_after))
    (ROOT/'reports/claude_followup_summary.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    def display(s):return f"{s['passed']}/{s['total']} ({s['passed']/s['total']:.1%})"
    lines=['[클로디 최신 세션 후속 보완 — 2026-10-19]',
           '기준 기록: 54cb9e4f-ec00-421f-8054-cab098d133e1 (2026-10-19 10:18 KST 종료).',
           '원본·문제지·답지는 이번 후속 작업에서 변경하지 않았습니다.','',
           f"최초 요청: {display(before)} → {display(fresh)}",
           f"MATLAB 실행 오류 피드백을 최대 3회 받은 누적 보정: {display(before_repair)} → {display(repair)}",
           '전후 답변 모두 같은 최종 MATLAB 채점기로 다시 검사했습니다.',
           '기존 보고의 76/117·85/117과 재검사 수치 차이는 채점 수정 효과이며 모델 개선으로 계산하지 않습니다.','',
           '보완한 내용',
           '- MAT 파일명만 보고 구조체 접근을 바꾸던 자동 수정을 제거했습니다. 정상적인 S=load(...)와 저장된 구조체를 보존합니다.',
           '- 앞 코드와 명시된 자료에서 확인 가능한 자료형·배열 형태를 추적합니다. 숫자 배열의 중괄호 접근, 시퀀스 CTB 형식, 검출 상자 열 손실, 복소수 이미지 표시, 예측값끼리 비교하는 정확도 등을 검사합니다.',
           '- 근거가 없는 자료형·동적 식에는 추측에 의한 오류 판정을 하지 않습니다.',
           '- 재시도는 원문 요청 / 실패한 모델 답 / 오류 피드백을 별도 대화 차례로 전달합니다. 원문 문제와 전체 스크립트는 유지합니다.',
           '- 공식 문서가 구문 자체에 적은 ReconnectBy=mode 같은 옵션도 검사합니다. 줄 이음 뒤 잘못 이중 이스케이프된 줄바꿈은 복원하며, 문자열·주석·역슬래시 연산은 보존합니다.',
           '- 채점에서 에포크 상한을 특정 정답 값과의 일치로 검사하던 오류를 고쳤습니다. 허용 경계 50은 통과하고 51은 실패하는 실제 MATLAB 회귀 검사를 추가했습니다.',
           '- 데이터스토어에 추가 라벨이 있어도 같은 영상이면 허용하고, 영상 경로가 바뀌면 거부합니다. 두 경우를 실제 실행으로 검증했습니다.','',
           '평가 범위와 과적합 방지',
           '- 정답 앞부분 코드와 변수 이름을 제공한 영역별 평가입니다. 스크립트 전체를 독립적으로 푼 성공률이 아닙니다.',
           '- 최초 요청에도 최대 3회의 내부 검사·재생성이 포함됩니다. 누적 보정은 별도의 MATLAB 실행 오류 피드백을 받습니다.',
           '- 모델 가중치는 학습하지 않았으며 현재 스크립트와 공식 문서만 검색합니다. 새 검사에는 과제 ID·정답·과제별 상수를 넣지 않았습니다.',
           '- 기존 12개·16개 변형 시험은 다시 튜닝에 사용하지 않았습니다. 새 문제를 개선 전에 고정하고 이전 앱으로 기준 답변을 생성했습니다.',
           '- 새 16개 중 1개는 모델 답변을 보기 전 참조 풀이 자체에서 잘못된 초기 설정이 발견되어 양쪽 평가에서 제외했습니다. 같은 15개만 비교합니다.']
    if novel_before and novel_after:lines.append(f'- 새 변형 시험: {display(novel_before)} → {display(novel_after)}. 이 결과 확인 후 추가 튜닝은 하지 않았습니다.')
    if novel_before['passed']==novel_after['passed']:lines.append('- 새 변형 문제의 총 성공 수는 같았습니다. 이번 결과로 일반화 정답률 향상을 입증하지 못했습니다.')
    lines += [f"- 최초 요청에서 새로 통과한 영역 {len(result['fresh_changes']['gained'])}개, 이전에는 통과했지만 이번에는 실패한 영역 {len(result['fresh_changes']['lost'])}개. 항목별 변화는 JSON 보고에 보존했습니다."]
    if deployment:lines+=['',f"앱 반영: {deployment['build']}, Ctrl+Q 등록·포인터 입력 설정·자동 시작 등록 확인.",
                         f"대기 작업 집합 {deployment['rss_mib']:.1f} MiB, 전용 메모리 {deployment['private_mib']:.1f} MiB. 요청/모델 자식 프로세스 없음.",
                         '패키지에서 외부 Python 통신 차단·네이티브 --offline 상태의 실제 추론과 요청 종료 후 해제를 확인했습니다.',
                         f"자동 검사 {deployment['tests']['passed']}개 통과. 기존 Live Editor 전체 GUI 경로는 이번에 별도 재검사하지 않았습니다."]
    lines+=['',f"남은 실행 영역: {repair['total']-repair['passed']}개. 전체 자동 풀이 목표의 달성 여부는 위 실측 결과로 판단해야 합니다.",
            '입력 데이터의 의미, 복잡한 인덱싱, 학습 설정 선택은 아직 완전하게 검증할 수 없습니다. 수치·변수명을 바꾼 일부 시험만으로 모든 새 문제에 대한 일반화를 보장하지 않습니다.','']
    lines += [f"- {r['id']}: {r['status']} | {r['message']}" for r in repair['failures']]
    lines += ['','상세 결과: MATLAB_Agent/reports/claude_followup_summary.json',
              '소스 변경 비교: MATLAB_Agent/reports/claude_followup_source.diff',
              '공식 API 근거: https://www.mathworks.com/help/matlab/ref/load.html ; https://www.mathworks.com/help/deeplearning/ref/minibatchpredict.html',
              '', '[보존한 이전 클로디·Codex 보고]','']
    old=(ROOT/'evaluation/backups/claude_followup_before/workspace_report.txt').read_text(encoding='utf-8-sig')
    (ROOT.parent/'평가결과.txt').write_text('\n'.join(lines)+old,encoding='utf-8-sig')
    readme=ROOT/'README_KO.md';text=readme.read_text(encoding='utf-8')
    begin=text.index('현재 버전은 ');end=text.index('```powershell',begin)
    latest=(f"현재 버전은 `{deployment['build']}`입니다. 최신 클로디 세션(2026-10-19 10:18 KST 종료)의 후속 보완입니다. "
        '운영 모델은 현재 스크립트와 설치된 공식 문서만 사용합니다(`retrieval_sources=official`, `allow_course_answers=false`). '
        '답지로 가중치를 학습하거나 다른 과제 답안을 검색하지 않습니다. 문맥 8192토큰과 요청 후 모델 해제를 유지합니다.\n\n'
        'MAT 파일명에 근거한 위험한 변수 재작성은 제거했습니다. 앞 코드와 데이터 설명에서 자료형·배열 차원을 추적하고, '
        '오류 재시도에는 실패한 코드와 구체적인 진단을 별도 대화 차례로 전달합니다. 공식 구문에 적힌 이름-값 옵션과 이중 이스케이프된 줄바꿈도 처리합니다.\n\n'
        '평가는 올바른 앞 코드와 데이터 정보를 제공하는 **영역별 완성** 방식이며, 현재·뒤 문항의 답은 전달하지 않습니다. '
        f'같은 채점기로 비교한 최초 요청은 {display(before)} → **{display(fresh)}**, MATLAB 실행 피드백을 받은 누적 보정은 '
        f'{display(before_repair)} → **{display(repair)}**입니다. 최초 요청도 최대 3회 내부 재생성을 포함합니다. '
        '기존 클로디 보고 76/117·85/117이 재채점에서 77/117·86/117이 된 것은 채점 오류 수정 효과입니다.\n\n'
        f'개선 전에 고정한 별도 변형 문제는 {display(novel_before)} → **{display(novel_after)}**입니다. '
        '참조 초기 설정이 잘못된 1문항을 양쪽에서 제외한 15문항이며, 결과 확인 후 튜닝하지 않았습니다. '
        f'**전체 자동 풀이 목표는 아직 미달**이며 {repair["total"]-repair["passed"]}개 실행 영역이 남았습니다. '
        '스크립트 전체의 독립 실행이나 모든 새 문제에 대한 성공률을 뜻하지 않습니다. GUI 전용 2영역은 실행 점수에서 제외합니다.\n\n'
        f'자동 검사 {deployment["tests"]["passed"]}개 통과, 대기 작업 집합 {deployment["rss_mib"]:.1f} MiB·전용 메모리 {deployment["private_mib"]:.1f} MiB, '
        '대기 중 모델/요청 자식 프로세스 없음과 패키지의 로컬 추론을 확인했습니다. '
        '전후 결과·남은 실패·배포 확인은 `reports/claude_followup_summary.json`, 상세 설명은 상위 `평가결과.txt`에 있습니다.\n\n')
    updated=text[:begin]+latest+text[end:]
    updated=updated.replace('.\\.venv\\Scripts\\python.exe -X utf8 evaluation\\run_cycle.py --label new_cycle --rounds 3',
        '.\\.venv\\Scripts\\python.exe -X utf8 evaluation\\benchmark.py --label new_fresh\n'
        '.\\.venv\\Scripts\\python.exe -X utf8 evaluation\\run_matlab.py --predictions new_fresh.json --label new_fresh_runtime --timeout 1800\n'
        '.\\.venv\\Scripts\\python.exe -X utf8 evaluation\\run_cycle.py --label new_repair --rounds 3 --start-from new_fresh.json --start-runtime new_fresh_runtime.json')
    updated=updated.replace('4096 토큰 문맥, 동시 요청 1개를 사용합니다.','8192토큰 문맥, 동시 요청 1개를 사용합니다.')
    marker='### 2026-10-17 업데이트: 강의 DB + n-gram 추측 디코딩 (`2026-10-17-course-ngram1`)'
    historical='아래는 당시 기능 이력입니다. 현재 운영 설정에서는 강의 답안 검색과 답안 유래 규칙을 사용하지 않습니다.'
    if historical not in updated:updated=updated.replace(marker,marker+'\n\n'+historical)
    readme.write_text(updated,encoding='utf-8')
    print({k:display(v) for k,v in [('before',before),('fresh',fresh),('before_repair',before_repair),('repair',repair)]})

if __name__=='__main__':main()
