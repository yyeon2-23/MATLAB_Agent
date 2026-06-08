"""Report measured changes, separating development, regression and holdout data."""
import argparse,collections,difflib,hashlib,json,statistics
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]

def read(name):return json.loads((ROOT/'reports'/name).read_text(encoding='utf-8'))

def score(name):
    rows=read(name)
    if isinstance(rows,dict):rows=[rows]
    rows=[r for r in rows if r['status']!='gui_static_only']
    assert not any(r['status']=='reference_error' for r in rows),'Reference failures are not model scores: '+name
    return dict(file=name,passed=sum(r['status']=='passed' for r in rows),total=len(rows),
                counts=dict(collections.Counter(r['status'] for r in rows)),failures=[r for r in rows if r['status']!='passed'])

def changes(before,after):
    a={r['id']:r['status'] for r in read(before) if r['status']!='gui_static_only'}
    b={r['id']:r['status'] for r in read(after) if r['status']!='gui_static_only'}
    assert a.keys()==b.keys()
    return {'gained':[n for n in a if a[n]!='passed' and b[n]=='passed'],
            'lost':[n for n in a if a[n]=='passed' and b[n]!='passed']}

def latency(predictions):
    values=sorted(r['seconds'] for r in read(predictions)['rows'] if 'seconds' in r and not r.get('reused_from'))
    return {'samples':len(values),'median_seconds':statistics.median(values),
            'mean_seconds':statistics.mean(values),'p90_seconds':values[min(len(values)-1,int(len(values)*.9))]}


def main():
    p=argparse.ArgumentParser();p.add_argument('--fresh',required=True);p.add_argument('--repair',required=True)
    p.add_argument('--cycle',required=True);p.add_argument('--holdout-label',required=True);p.add_argument('--freeze',required=True)
    a=p.parse_args();frozen=json.loads((ROOT/a.freeze).read_text(encoding='utf-8'))
    modules={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in (ROOT/'matlab_agent').glob('*.py')}
    assert modules==frozen['module_sha256'],'Production changed since freeze'
    deployment=read('deployment_grounded.json');assert deployment['build']==frozen['build']
    assert json.loads((ROOT/'config.json').read_text(encoding='utf-8-sig'))==frozen['config']
    for name,digest in frozen['assets_sha256'].items():assert hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==digest,name
    labels=['grounded_baseline_fresh_runtime.json','grounded_baseline_repair_runtime.json',a.fresh,a.repair]
    metadata=[read(Path(n).stem+'.meta.json') for n in labels]
    assert not any(m.get('invalid_for_scoring') for m in metadata)
    assert len({m['grader_sha256'] for m in metadata})==1
    assert len({m['corpus_sha256'] for m in metadata})==1
    for meta in metadata[2:]:assert read(meta['predictions'])['module_sha256']==modules
    for meta in metadata[2:]:assert not read(meta['predictions']).get('development_only_runtime_overrides'),'Integrate experimental changes before production evaluation'
    for number in (3,4):assert read(f'holdout{number}_{a.holdout_label}.json')['module_sha256']==modules
    before,old_repair,fresh,repair=map(score,labels)
    old_transfer=score('holdout3_improved_runtime.json');transfer=score(f'holdout3_{a.holdout_label}_runtime.json')
    blind_before=score('holdout4_baseline_runtime.json');blind_after=score(f'holdout4_{a.holdout_label}_runtime.json')
    assert all(x['total']==117 for x in (before,old_repair,fresh,repair))
    assert old_transfer['total']==transfer['total']==15 and blind_before['total']==blind_after['total']==19
    cycle=read(a.cycle)
    rounds=[dict(round=step['round'],**score(step['runtime'])) for step in cycle['history']]
    result=dict(build=frozen['build'],baseline_fresh=before,baseline_repair=old_repair,fresh=fresh,repair=repair,
                feedback_iterations=rounds,regression_before=old_transfer,regression_after=transfer,
                holdout_before=blind_before,holdout_after=blind_after,
                fresh_changes=changes(labels[0],a.fresh),repair_changes=changes(labels[1],a.repair),
                deployment=deployment,selected_model=frozen['config']['model'],fine_tuning_performed=False,course_answer_retrieval=False,
                protocol='Region completion with correct preceding code, data metadata and instructor-provided helpers. No current/future answers.',
                latency_before=latency(metadata[0]['predictions']),latency_after=latency(metadata[2]['predictions']),
                autonomous_whole_script_test=False,all_executable_regions_passed=repair['passed']==117)
    (ROOT/'reports/grounded_summary.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    fmt=lambda s:f"{s['passed']}/{s['total']}"
    model_url=('https://huggingface.co/Qwen/Qwen3.5-9B' if 'qwen35' in frozen['config']['model'] else
               'https://huggingface.co/Qwen/Qwen3-4B-Thinking-2507' if 'thinking' in frozen['config']['model'] else
               'https://huggingface.co/Qwen/Qwen3-4B-Instruct-2507')
    lines=['[남은 실패와 일반화 보완 — 실측 결과]',f"빌드: {frozen['build']}",f"선택 모델: {frozen['config']['model']}",'',
           f'최초 요청: {fmt(before)} → {fmt(fresh)}',
           f'MATLAB 실행 오류 피드백 후 누적 통과: {fmt(old_repair)} → {fmt(repair)}',
           f'기존 변형 문제(개발에 노출된 회귀 시험): {fmt(old_transfer)} → {fmt(transfer)}',
           f'개선 전에 고정한 새 변형 문제: {fmt(blind_before)} → {fmt(blind_after)}','',
           '평가 방법',
           '- 최초 요청에도 최대 3회의 내부 정적 검사와 재생성이 포함됩니다.',
           '- 각 영역에 올바른 앞 코드와 자료 메타데이터를 제공합니다. 전체 스크립트를 독립적으로 해결한 성공률은 아닙니다.',
           '- 현재·뒤 문항의 정답 코드는 입력하지 않습니다. 수업에서 제공한 로컬 보조 함수만 예외적으로 전달합니다.',
           '- 학습은 CPU에서 작은 표본과 1에포크로 제한합니다. 출력과 의미 조건을 검사하며 학습 모델의 실제 분류 정확도 측정은 아닙니다.',
           '- GUI 전용 2영역은 실행 점수 117개에 포함하지 않습니다.',
           '- 이전 답안과 새 답안을 같은 최종 채점기로 실행했습니다. 주석 오인, 학습 옵션 검사, 오류 설명 개선은 모델 개선과 구분합니다.',
           '- 새 변형 20개 중 참조 초기 설정에 오류가 있는 1개를 모델 결과 확인 전에 양쪽에서 제외했습니다. 결과를 본 뒤 이 19개에 맞춰 수정하지 않았습니다.','',
           '보완 내용',
           '- 개발 문제에서 비교한 로컬 모델과 검증 설정을 사용합니다. 파인튜닝은 하지 않았습니다.',
           '- 문서 검색에서 출력 변수 안내를 검색 주제와 분리하고, 설치된 공식 도움말의 입력·출력 자료형을 함께 제공합니다.',
           '- 설치된 사전학습 네트워크에서 실제 레이어 이름과 가중치 크기만 읽어 사용합니다. 가중치 값이나 과제 답안을 저장하지 않습니다.',
           '- 배열 범위, 필수 출력, MAT 파일명과 변수명의 혼동, 중복 네트워크 변환, 생성자 옵션과 객체 속성의 혼동을 검사합니다.',
           '- 변경된 레이어에는 원래 네트워크 구조 정보를 단정하지 않으며, 알 수 없는 타입/차원은 추측으로 거부하지 않습니다.',
           '- 재시도에는 원 문제와 실패한 코드, 값/형태/옵션 진단을 제공합니다. 정답 값이나 정답 코드는 피드백에 넣지 않습니다.','',
           '운영 확인',
           f"- 자동 검사 {deployment['tests']['passed']}개 통과.",
           f"- 대기 작업 집합 {deployment['rss_mib']:.1f} MiB, 전용 메모리 {deployment['private_mib']:.1f} MiB.",
           f"- 최초 요청 시간 중앙값 {result['latency_before']['median_seconds']:.1f}초 → {result['latency_after']['median_seconds']:.1f}초. 상위 10% 경계 {result['latency_after']['p90_seconds']:.1f}초. 모델과 검증 설정에 따른 시간 비용을 포함합니다.",
           '- 위 시간은 요청 사이 모델을 유지한 반복 평가입니다. 실제 앱은 요청마다 모델을 해제하므로 재적재 시간이 추가될 수 있습니다.',
           '- 포인터의 코드 영역, 첫 스크립트 분석 보라색, Ctrl+Q, 수동 붙여넣기, Windows 시작 시 자동 실행을 유지합니다.',
           '- 요청이 없으면 모델과 작업 프로세스를 해제합니다. 실제 패키지에서 외부 통신 차단 상태의 추론과 작업 종료를 검사합니다.',
           '- 모델 설치에는 다운로드가 필요했지만, 설치된 모델·문서·MATLAB을 사용한 추론에는 인터넷을 요구하지 않습니다.','',
           f"남은 실행 실패: {repair['total']-repair['passed']}개.",
           '새 문제 19개의 결과만으로 모든 새 과제에 대한 성공을 보장하지 않습니다.']
    lines += [f"- {r['id']}: {r['status']} | {r['message']}" for r in repair['failures']]
    lines += ['', '상세 보고: MATLAB_Agent/reports/grounded_summary.json',
              '소스 변경: MATLAB_Agent/reports/grounded_source.diff',
              '모델 원본 설명: '+model_url,
              '', '[보존한 이전 평가 보고]', '']
    old=(ROOT/'evaluation/backups/generalization_before/workspace_report.txt').read_text(encoding='utf-8-sig')
    (ROOT.parent/'평가결과.txt').write_text('\n'.join(lines)+old,encoding='utf-8-sig')
    path=ROOT/'README_KO.md';text=path.read_text(encoding='utf-8');begin=text.index('현재 버전은 ');end=text.index('```powershell',begin)
    intro=(f"현재 버전은 `{frozen['build']}`입니다. 현재 스크립트, 설치된 공식 문서와 사전학습 네트워크 구조만 사용합니다. "
           "과제 답안을 검색하거나 파인튜닝하지 않습니다. 로컬 모델을 사용하며 대기 중에는 모델을 해제합니다.\n\n"
           f"동일 채점기에서 영역별 최초 요청 **{fmt(before)} → {fmt(fresh)}**, 실행 피드백 후 누적 통과 **{fmt(old_repair)} → {fmt(repair)}**입니다. "
           f"기존 변형 회귀 시험 **{fmt(old_transfer)} → {fmt(transfer)}**, 사전에 고정한 새 변형 시험 **{fmt(blind_before)} → {fmt(blind_after)}**입니다. "
           "올바른 앞 코드를 제공하는 영역별 평가이며, 전체 스크립트의 독립 풀이 성공률은 아닙니다. "
           f"남은 실행 실패는 **{repair['total']-repair['passed']}개**입니다.\n\n"
           "필수 출력, 데이터 차원, 실제 레이어 이름, 생성자 옵션을 확인하고 실패 진단을 다음 추론에 반영합니다. "
           "전체 스크립트의 문제와 이미 제공된 보조 함수를 읽되 대상 영역의 코드만 반환합니다. "
           f"자동 검사 {deployment['tests']['passed']}개 통과, 대기 메모리 {deployment['rss_mib']:.1f} MiB를 확인했습니다. "
           "자세한 범위·결과·남은 실패는 `reports/grounded_summary.json` 및 상위 `평가결과.txt`에 있습니다.\n\n")
    path.write_text(text[:begin]+intro+text[end:],encoding='utf-8')
    diff=[];backup=ROOT/'evaluation/backups/generalization_before/matlab_agent'
    for p in sorted((ROOT/'matlab_agent').glob('*.py')):
        oldp=backup/p.name;old=oldp.read_text(encoding='utf-8').splitlines(keepends=True) if oldp.exists() else []
        diff.extend(difflib.unified_diff(old,p.read_text(encoding='utf-8').splitlines(keepends=True),fromfile='before/'+p.name,tofile='after/'+p.name))
    (ROOT/'reports/grounded_source.diff').write_text(''.join(diff),encoding='utf-8')
    print({k:fmt(v) for k,v in [('fresh',fresh),('repair',repair),('regression',transfer),('new_holdout',blind_after)]})

if __name__=='__main__':main()
