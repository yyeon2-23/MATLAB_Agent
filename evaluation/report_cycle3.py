"""Report the third cycle against the previous build with the same graders.

Development (117 regions), regression (holdout3, holdout4: already opened) and
the blind holdout5 are reported separately.
"""
import argparse,collections,hashlib,json,statistics
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
PREVIOUS='grounded_thinking2'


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
    assert a.keys()==b.keys(),(before,after)
    return {'gained':[n for n in a if a[n]!='passed' and b[n]=='passed'],'lost':[n for n in a if a[n]=='passed' and b[n]!='passed']}


def latency(predictions):
    values=sorted(r['seconds'] for r in read(predictions)['rows'] if 'seconds' in r and not r.get('reused_from'))
    return {'samples':len(values),'median_seconds':statistics.median(values),'p90_seconds':values[min(len(values)-1,int(len(values)*.9))]}


def main():
    p=argparse.ArgumentParser();p.add_argument('--label',required=True);p.add_argument('--prefix',required=True);p.add_argument('--freeze',required=True)
    a=p.parse_args();frozen=json.loads((ROOT/a.freeze).read_text(encoding='utf-8'))
    modules={f.name:hashlib.sha256(f.read_bytes()).hexdigest() for f in (ROOT/'matlab_agent').glob('*.py')}
    assert modules==frozen['module_sha256'],'Production changed since freeze'
    assert json.loads((ROOT/'config.json').read_text(encoding='utf-8-sig'))==frozen['config']
    for name,digest in frozen['assets_sha256'].items():assert hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==digest,name
    deployment=read(f'deployment_{a.label}.json');assert deployment['build']==frozen['build']
    old_cycle=read('corpus_grounded_thinking2_repair_cycle.json');new_cycle=read(f'{a.prefix}_repair_cycle.json')
    dev=['corpus_grounded_thinking2_fresh_runtime.json',old_cycle['history'][-1]['runtime'],f'{a.prefix}_fresh_runtime.json',new_cycle['history'][-1]['runtime']]
    metadata=[read(Path(n).stem+'.meta.json') for n in dev]
    assert not any(m.get('invalid_for_scoring') for m in metadata)
    assert len({m['grader_sha256'] for m in metadata})==1 and len({m['corpus_sha256'] for m in metadata})==1
    for meta in metadata[2:]:assert read(meta['predictions'])['module_sha256']==modules
    for n in (3,4,5):assert read(f'holdout{n}_{a.label}.json')['module_sha256']==modules
    before_fresh,before_repair,fresh,repair=map(score,dev)
    assert all(x['total']==117 for x in (before_fresh,before_repair,fresh,repair))
    pairs={'holdout3':(f'holdout3_{PREVIOUS}_runtime.json',f'holdout3_{a.label}_runtime.json'),
           'holdout4':(f'holdout4_{PREVIOUS}_runtime.json',f'holdout4_{a.label}_runtime.json'),
           'holdout5':('holdout5_baseline_runtime.json',f'holdout5_{a.label}_runtime.json')}
    held={k:(score(b),score(c),changes(b,c)) for k,(b,c) in pairs.items()}
    rounds=[dict(round=s['round'],passed=score(s['runtime'])['passed']) for s in new_cycle['history']]
    result=dict(build=frozen['build'],previous_build='2026-10-19-grounded-thinking2',selected_model=frozen['config']['model'],
                fresh_before=before_fresh,fresh_after=fresh,repair_before=before_repair,repair_after=repair,feedback_rounds=rounds,
                fresh_changes=changes(dev[0],dev[2]),repair_changes=changes(dev[1],dev[3]),
                holdouts={k:dict(before=v[0],after=v[1],changes=v[2]) for k,v in held.items()},
                latency_before=latency(metadata[0]['predictions']),latency_after=latency(metadata[2]['predictions']),
                deployment=deployment,fine_tuning_performed=False,course_answer_retrieval=False)
    (ROOT/'reports'/f'{a.label}_summary.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    fmt=lambda s:f"{s['passed']}/{s['total']}"
    h3,h4,h5=(held[k] for k in ('holdout3','holdout4','holdout5'))
    lines=['[일반 규칙 보완 3차 — 실측 결과]',f"빌드: {frozen['build']} (이전: 2026-10-19-grounded-thinking2)",f"모델: {frozen['config']['model']} (변경 없음)",'',
           f'최초 요청: {fmt(before_fresh)} → {fmt(fresh)}',
           f'MATLAB 실행 오류 피드백 3회 후 누적 통과: {fmt(before_repair)} → {fmt(repair)} (회차별 '+', '.join(str(r['passed']) for r in rounds)+'개)',
           f'기존 변형 15개 (회귀 시험): {fmt(h3[0])} → {fmt(h3[1])}',
           f'지난 차수 새 변형 19개 (이번에는 회귀 시험): {fmt(h4[0])} → {fmt(h4[1])}',
           f'이번 보완 전에 고정한 새 변형 24개: {fmt(h5[0])} → {fmt(h5[1])}  (새로 통과 {len(h5[2]["gained"])}, 새로 실패 {len(h5[2]["lost"])})','',
           '평가 방법',
           '- 새 변형 24개는 소스를 고치기 전에 작성하고, 정답 예제를 MATLAB에서 검증한 뒤 고정했습니다. 이전 빌드의 답안도 수정 전에 생성했고, 두 결과는 개발 평가를 고정한 뒤 함께 채점했습니다.',
           '- 이전 빌드와 새 빌드를 같은 채점기·같은 자료로 실행했습니다. 파인튜닝·과제 답안 검색은 하지 않았습니다.',
           '- 각 영역에 올바른 앞 코드와 자료 설명을 제공하는 영역별 평가입니다. 전체 스크립트를 혼자 푼 성공률은 아닙니다.',
           '- GUI 전용 2영역은 실행 점수 117개에 포함하지 않습니다.','',
           '보완 내용 (특정 과제가 아닌 MATLAB 일반 규칙)',
           '- 함수 이름 대소문자 검사: 문서의 camelCase API를 다른 대소문자로 쓰면 실제 이름을 알려 다시 생성합니다.',
           '- 테이블 열 이름: 자료 설명이나 앞 코드에 없는 열 이름은 추측으로 판단해 거부합니다. 열 일부를 수정해도 테이블로 계속 인식합니다.',
           '- 테이블 안내 오류 수정: 테이블의 메타 속성만 멤버라고 안내하던 문구를 열 접근 안내로 바꿨습니다.',
           '- boxLabelDatastore에 파일명 열까지 포함한 테이블을 넘기면 상자 열만 넘기도록 진단합니다.',
           '- 변수 이름과 내용: classNames에 예측 결과를 넣거나, 예측을 classes와 다른 변수에 중복 저장하거나, order/perm에 sort의 첫 출력(정렬 값)을 넣으면 진단합니다.',
           '- 축 Title/XLabel/YLabel에 문자열을 직접 대입하면 title/xlabel/ylabel 사용을 안내합니다.',
           '- 일반 안내 추가: read(ds)와 readall(ds)의 반환 형태, imshow/montage 채널 수, conv2의 2차원 입력, 요청 없는 무작위 표본 금지.',
           '- 새 검사는 개발 정답 119개와 이미 연 변형 문제 정답 36개에서 오탐 0, 기존 통과 답안 오탐 0을 확인했습니다.','',
           '운영 확인',
           f"- 자동 검사 {frozen['tests']['passed']}개 통과.",
           f"- 실제 실행파일 대기 메모리: 작업 집합 {deployment['rss_mib']:.1f} MiB, 전용 {deployment['private_mib']:.1f} MiB. 오프라인 추론·작업 종료 검사 통과.",
           f"- 최초 요청 시간 중앙값 {result['latency_before']['median_seconds']:.1f}초 → {result['latency_after']['median_seconds']:.1f}초 (상위 10% {result['latency_after']['p90_seconds']:.1f}초, 요청 사이 모델 유지 기준).",
           '- 포인터 코드 영역, 첫 분석 보라색, Ctrl+Q, Windows 시작 시 자동 실행을 유지합니다.','',
           f"남은 실행 실패: {repair['total']-repair['passed']}개."]
    lines+=[f"- {r['id']}: {r['status']} | {r['message'][:220]}" for r in repair['failures']]
    lines+=['',f'새 변형 24개 중 실패: {h5[1]["total"]-h5[1]["passed"]}개.']+[f"- {r['id']}: {r['message'][:160]}" for r in h5[1]['failures']]
    lines+=['','상세 보고: MATLAB_Agent/reports/'+a.label+'_summary.json','소스 변경: MATLAB_Agent/reports/conventions3_source.diff','','','']
    target=ROOT.parent/'평가결과.txt'
    old=target.read_text(encoding='utf-8-sig') if target.exists() else ''
    target.write_text('\n'.join(lines)+'[이전 평가 보고]\n'+old,encoding='utf-8-sig')
    readme=ROOT/'README_KO.md';text=readme.read_text(encoding='utf-8');begin=text.index('현재 버전은 ');end=text.index('```powershell',begin)
    intro=(f"현재 버전은 `{frozen['build']}`입니다. 현재 스크립트, 설치된 공식 문서와 사전학습 네트워크 구조만 사용합니다. "
           "과제 답안을 검색하거나 파인튜닝하지 않습니다. 로컬 모델을 사용하며 대기 중에는 모델을 해제합니다.\n\n"
           f"이전 빌드 대비 동일 채점기에서 최초 요청 **{fmt(before_fresh)} → {fmt(fresh)}**, 실행 피드백 후 누적 **{fmt(before_repair)} → {fmt(repair)}**, "
           f"보완 전에 고정한 새 변형 시험 **{fmt(h5[0])} → {fmt(h5[1])}**, 회귀 시험 **{fmt(h3[0])} → {fmt(h3[1])}**, **{fmt(h4[0])} → {fmt(h4[1])}**입니다. "
           "올바른 앞 코드를 제공하는 영역별 평가이며, 전체 스크립트의 독립 풀이 성공률은 아닙니다. "
           f"남은 실행 실패는 **{repair['total']-repair['passed']}개**입니다.\n\n"
           "대소문자, 테이블 열 이름, 변수 이름과 내용의 일치, 축 제목 설정 같은 MATLAB 일반 규칙을 검사하고 실패 진단을 다음 추론에 반영합니다. "
           f"자동 검사 {frozen['tests']['passed']}개 통과, 대기 메모리 {deployment['rss_mib']:.1f} MiB를 확인했습니다. "
           f"자세한 결과는 `reports/{a.label}_summary.json` 및 상위 `평가결과.txt`에 있습니다.\n\n")
    readme.write_text(text[:begin]+intro+text[end:],encoding='utf-8')
    print({'fresh':f'{fmt(before_fresh)}->{fmt(fresh)}','repair':f'{fmt(before_repair)}->{fmt(repair)}',
           'holdout3':f'{fmt(h3[0])}->{fmt(h3[1])}','holdout4':f'{fmt(h4[0])}->{fmt(h4[1])}','holdout5':f'{fmt(h5[0])}->{fmt(h5[1])}'})


if __name__=='__main__':main()
