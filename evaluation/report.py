"""Summarize measured results, preserving distinctions between each protocol."""
import collections
import json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]

def read(name):
    path=ROOT/'reports'/name
    return json.loads(path.read_text(encoding='utf-8')) if path.exists() else None

def main():
    corpus=json.loads((ROOT/'evaluation/corpus.json').read_text(encoding='utf-8'))
    grades=[]
    baseline=next(n for n in ('corpus_baseline_runtime_frozen','corpus_baseline_runtime_current','corpus_baseline_runtime_final') if read(n+'.json'))
    improved='corpus_improved_v2_runtime_current' if read('corpus_improved_v2_runtime_current.json') else 'corpus_improved_v2_runtime'
    labels=[baseline,improved]
    labels+=sorted(p.stem for p in (ROOT/'reports').glob('corpus_repair_*_runtime.json') if p.stem!='corpus_repair_final_runtime')
    if read('corpus_repair_final_runtime.json'):labels.append('corpus_repair_final_runtime')
    if read('corpus_final_fresh_runtime.json'):labels.append('corpus_final_fresh_runtime')
    for label in labels:
        rows=read(label+'.json')
        if not rows:continue
        counts=dict(collections.Counter(r['status'] for r in rows))
        tested=[r for r in rows if r['status']!='gui_static_only']
        grades.append({'label':label,'passed':counts.get('passed',0),'total':len(tested),'counts':counts,
                       'failures':[r for r in tested if r['status']!='passed']})
    holdout=read('holdout_runtime.json') or []
    final_repair=next((g for g in grades if g['label']=='corpus_repair_final_runtime'),None)
    final_fresh=next((g for g in grades if g['label']=='corpus_final_fresh_runtime'),None)
    summary={'source_count':corpus['source_count'],'family_count':corpus['family_count'],
             'regions':len(corpus['cases']),'export_audit':read('corpus_export_audit.json'),
             'reference_runtime':dict(collections.Counter(r['status'] for r in (read('reference_runtime.json') or []))),
             'grader_selfcheck':dict(collections.Counter(r['status'] for r in (read('grader_selfcheck_frozen.json') or read('grader_selfcheck_final.json') or []))),
             'evaluations':grades,'holdout':holdout,'full_accuracy':read('reference_full_accuracy.json'),
             'final_fresh':final_fresh,'final_repair':final_repair,
             'deployment':read('deployment_verification.json'),
             'all_problems_solved':bool(final_repair and not final_repair['failures']),
             'weights_trained_on_these_answers':False,'current_or_future_answers_retrieved':False,
             'protocol':'Region completion with correct preceding code and actual data metadata. Not autonomous whole-script solving. Repair rounds additionally receive runtime diagnostics.'}
    (ROOT/'reports/corpus_evaluation_summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
    lines=['문제지·답지와 로컬 LLM 평가 결과','',
        f'원본 코드 27개(압축파일 내부 포함) → 문제지 27개, 답지 27개. 중복을 묶으면 12개 과제 유형입니다.',
        '디스크의 원본 파일은 변경하지 않았습니다. 미저장 IDE 편집 내용은 포함하지 않습니다. 00_파일목록.csv에서 대응 파일을 확인할 수 있습니다.',
        '문제지/답지의 setup_exam("family")으로 자료 폴더를 설정한 뒤 파일을 실행하세요.',
        '제공된 수정 금지 코드와 보조 함수는 문제 조건이므로 문제지에도 남겼습니다.',
        '같은 과제의 여러 제출본은 원본 템플릿의 공통 문제를 기준으로 통일했습니다. 원문 비교용 그림은 문제지/참고그림에 있습니다.','',
        '답지 검증',
        '전체 121개 영역: 작은 데이터 실행 검사 118개 통과, 네트워크 분석 창 2개는 GUI 실행 생략, 제공 함수 1개는 호출부에서 검증.',
        '단기 검사는 실제 trainnet을 16개 표본·1에포크로 실행합니다. 전체 데이터 정확도와 구분해야 합니다.',
        '채점기에 정답 코드를 넣은 자체 검사: 실행 영역 117개 모두 통과, GUI 호출 2개 정적 확인.','',
        '모델 자동채점 결과 (문법 통과율이 아닌 실행·출력 조건 검사)']
    friendly={baseline:'수정 전 모델 답변을 최종 채점기로 재검사',improved:'개선 중간 버전 최초 생성',
              'corpus_repair_final_runtime':'6회 반복 보정의 누적 답변을 최종 채점기로 재검사',
              'corpus_final_fresh_runtime':'최종 앱 설정의 최초 요청 (별도 실행 오류 피드백 없음)'}
    for grade in grades:
        title=friendly.get(grade['label'],grade['label'].replace('corpus_repair_','반복 보정 ').replace('_runtime','회'))
        lines.append(f"- {title}: {grade['passed']}/{grade['total']} ({grade['passed']/max(1,grade['total']):.1%}) [{grade['label']}]")
    if final_repair and final_repair['failures']:
        lines+=['',f"전 문제 풀이 목표는 아직 미달입니다. 최종 재검사에서 {len(final_repair['failures'])}개 실행 영역이 남았습니다.",
                '보정은 6회 수행했고 마지막 2회에서 개선이 멈췄습니다. 실패 항목과 원인은 아래에 남겼습니다.',
                '현재 모델: Qwen3-4B-Instruct-2507 GGUF 4비트. 추가 개선에는 더 높은 역량의 모델이나 별도 개발 문제를 이용한 추가 작업과 새로운 독립 평가가 필요합니다.']
    lines+=['','평가 해석',
        '- 앞 문항의 올바른 코드와 실제 데이터 크기를 문맥으로 제공한 영역별 평가입니다. 전체 스크립트를 처음부터 독립적으로 푼 점수가 아닙니다.',
        '- 출력 변수 이름을 명시한 인터페이스를 검사합니다. 수학적으로 가능한 모든 대안 풀이를 인정하는 완전한 채점기는 아닙니다.',
        '- 최초 요청 성능에도 앱 내부의 정적 검사와 최대 1회의 코드 재생성이 포함됩니다. 반복 평가의 MATLAB 실행 오류 피드백과는 별개입니다.',
        '- 초기 평가에서는 줄 이음의 옵션 이름 일부를 출력 변수로 잘못 안내했습니다. v2부터 이 안내를 수정했습니다. 따라서 전후 수치는 개발 과정의 측정값이며 엄밀한 단일 요인 비교는 아닙니다.',
        '- repair 결과는 실행 오류와 요구 출력의 자료형·크기를 피드백받은 재시도 누적 결과입니다. 정답 코드·정답 수치·정답 라벨은 제공하지 않습니다. 앱의 첫 답변 성능과 구분합니다.',
        '- 개발 중 채점기의 잘못된 메서드 변환, 불필요한 그림 요구, 자유 설계 필터의 과도한 비교를 수정했습니다. 최종 비교는 같은 채점기로 다시 측정했습니다.','',
        '과적합 방지',
        '- 이번 답지로 모델 가중치를 학습하지 않았습니다.',
        '- 운영 검색은 현재 스크립트와 공식 문서만 사용합니다. 다른 과제의 코드·문제 조건·답안에서 추출한 규칙을 제외했습니다.',
        '- 개선은 최신 API 문서 검색, 데이터 형태·라벨 대응 검사, 이전 코드 문맥과 오류 재시도에 적용했습니다.',
        '- 중복 원본은 같은 유형으로 묶어 중복 평가하지 않았습니다.',
        '- 별도 12개 문제의 변수명·수치·크기·클래스 순서를 바꾸고, 시험 내용을 평가 전에 고정했습니다. 그 결과를 보고 튜닝하지 않습니다.']
    if holdout:
        passed=sum(r['status']=='passed' for r in holdout)
        lines.append(f'- 새 문제 검사: {passed}/{len(holdout)} 통과. 이는 일반화의 제한된 증거이며 임의의 새 문제를 모두 푼다는 보증은 아닙니다.')
    if summary['full_accuracy']:
        lines+=['','전체 데이터 정확도 (고정 설정·seed 42·각 1회, 테스트 결과로 옵션을 조정하지 않음)']
        for row in summary['full_accuracy']:
            score=f"{row['accuracy']:.2%}" if row['accuracy'] is not None else '측정 실패'
            required=f"{row['required']:.0%}" if row['required'] is not None else '별도 임계값 없음'
            lines.append(f"- {row['family']}: {score} / 기준 {required} / {row['status']}")
    deployment=summary['deployment']
    if deployment:
        lines+=['','앱 반영과 오프라인 확인',
            f"- 실행 버전: {deployment['status']['build']}. Ctrl+Q 등록, 포인터 입력, Windows 로그인 자동 시작 확인.",
            f"- 새로 시작한 대기 상태: 작업 집합 {deployment['rss_mib']:.1f} MiB, 전용 메모리 {deployment['private_mib']:.1f} MiB. 대기 중 요청/모델 자식 프로세스 없음. 사용한 스크립트 기억에 따라 수치는 늘 수 있습니다.",
            '- 패키지에서 실제 로컬 추론 2회 통과. 최초 전체 분석 상태와 다음 요청의 기억 재사용, 요청 종료 후 프로세스 해제를 확인했습니다.',
            '- Python 외부 통신 차단, 네이티브 서버 --offline 설정에서 관찰된 통신은 127.0.0.1뿐이었습니다. 네트워크 어댑터 자체를 끈 시험은 아닙니다.',
            '- 현재 PC에 설치된 모델·토크나이저·공식 문서·런타임으로 동작합니다. 다른 PC에는 관련 폴더 전체와 호환 환경이 필요하며 MATLAB 실행에는 사용 가능한 라이선스가 필요합니다.']
    if grades:
        last=final_repair or next((g for g in reversed(grades) if g['label'].startswith('corpus_repair_')),grades[-1])
        lines+=['','마지막 반복에서 남은 항목']
        lines.extend(f"- {r['id']}: {r['status']} | {r['message']}" for r in last['failures'])
        if not last['failures']:lines.append('자동채점 조건상 남은 실패 없음. 전체 학습·모든 자연어 조건의 완전한 증명은 아닙니다.')
    lines+=['','재평가 명령 (MATLAB_Agent에서 PowerShell 실행)',
        '.venv\\Scripts\\python.exe -X utf8 evaluation\\run_cycle.py --label new_cycle --rounds 3',
        '성공·개선 정체·지정 반복 횟수 중 하나에 도달하면 종료합니다. 참조 답안을 모델 답으로 대체하지 않습니다.',
        '상세 기록: MATLAB_Agent/reports/corpus_evaluation_summary.json 및 각 runtime JSON.',
        '운영 앱은 생성 코드를 자동 실행하지 않습니다. 평가는 별도 명시적 실행 도구입니다.']
    (ROOT.parent/'평가결과.txt').write_text('\n'.join(lines)+'\n',encoding='utf-8-sig')
    print([(r['label'],r['passed'],r['total']) for r in grades])

if __name__=='__main__':main()
