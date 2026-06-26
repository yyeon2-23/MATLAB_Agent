from pathlib import Path
import json,subprocess,sys,datetime,xml.etree.ElementTree as ET,hashlib
root=Path(__file__).resolve().parents[1]
# Windows PowerShell 5.1은 한글 스크립트에 BOM을 요구합니다.
for p in (root/'scripts').glob('*.ps1'):
    s=p.read_text(encoding='utf-8-sig');p.write_text(s,encoding='utf-8-sig')
env=json.loads((root/'reports/environment_report.json').read_text(encoding='utf-8-sig'))
lines=['# 환경 진단','',f"확인 시각: {env['checked_at']}",'','실제 Windows 호스트 조회. 진단 전역 패키지 설치 없음. GPU 공유 메모리는 전용 VRAM에 합산하지 않음.','']
for k,v in env['items'].items():
    lines += ['## '+k,'',f"상태: {v['status']} / 시각: {v['checked_at']}",'조회: `'+v['command']+'`','','```json',json.dumps(v.get('value',v.get('error')),ensure_ascii=False,indent=2),'```','']
lines+=['## MATLAB 실행 검증','','별도 `matlab_diagnostics.json`, `matlab_diagnostics_status.json`, `course_test.json`에 절대 경로·버전·함수·라이선스 가용성·실행 결과를 기록했습니다. 라이선스 번호는 수집하지 않았습니다.','']
(root/'reports/environment_report.md').write_text('\n'.join(lines),encoding='utf-8')
freeze=subprocess.check_output([sys.executable,'-m','pip','freeze'],text=True)
(root/'requirements.lock.txt').write_text('\n'.join(l for l in freeze.splitlines() if not l.startswith('-e ') and not l.startswith('#'))+'\n',encoding='utf-8')
b=json.loads((root/'reports/model_benchmark.json').read_text(encoding='utf-8'))
suite=ET.parse(root/'reports/unit_tests.xml').getroot();tests=sum(int(s.get('tests',0)) for s in suite.findall('testsuite'));failures=sum(int(s.get('failures',0))+int(s.get('errors',0)) for s in suite.findall('testsuite'))
gpu=max(int(s['gpu'].split(',')[0]) for s in b['samples'] if s.get('gpu'));ram=max(s['system_used_ram'] for s in b['samples'])/1024**3
table='\n'.join('| '+r['case']+' | '+r['mode']+' | '+r['result']['status']+' | '+f"{r['wall_seconds']:.2f}"+' |' for r in b['records'])
integrity=[]
for s in json.loads((root/'knowledge/manifest.json').read_text(encoding='utf-8')):
    digest=hashlib.file_digest(Path(s['path']).open('rb'),'sha256').hexdigest();integrity.append({'source_id':s['source_id'],'unchanged':digest==s['sha256']})
(root/'reports/source_integrity.json').write_text(json.dumps(integrity,indent=2),encoding='utf-8')
report=f'''# 구현 및 실측 최종 보고

작성: {datetime.datetime.now().astimezone().isoformat()}

## 완료 구분

| 구분 | 결과 |
|---|---|
| 구현됨 | Windows 트레이, Alt+M, 선택 수집, 로컬 모델, 검색/승인 관계, JSON/제약 검사, MATLAB 정적 분석, 취소/클립보드 충돌 처리, CLI, EXE 빌드 |
| 단위 테스트 | {tests}개 실행, 실패/오류 {failures}개 (unit_tests.xml) |
| 실제 PC 실행 | MATLAB 진단·자료 검사, 로컬 모델 추론, 승인 코드 6건 MATLAB 실행/정적 분석, 트레이/단축키 등록, 실제 클립보드 잠금 쓰기 시험 |
| Live Editor E2E | 미검증. Windows Computer Use native pipe 연결이 3회 실패: os error 2 |
| 학습 완료 | 아니오. preflight 수행, optimizer-step 0 / micro-step 0 |

## 환경과 결정

Windows 11 Home 10.0.26100 x64, i5-12450HX, 물리 RAM 16,890,322,944 bytes(약 15.73 GiB), RTX 4050 Laptop 전용 6,141 MiB. 최초 GPU 사용 0 MiB. 드라이버 617.42. MATLAB R2026a Update 5와 Python 3.13.3. WSL 명령은 있으나 설치된 배포판 없음. nvcc/Toolkit은 확인되지 않음. 기존 Torch는 2.7.1+cpu이고 CUDA runtime은 null.

앱 전용 .venv, 공식 Ollama portable v0.40.4, Qwen/Qwen3-4B-Instruct-2507의 bartowski 커뮤니티 Q4_K_M 양자화 약 2.5GB를 사용합니다. 원본 Qwen 모델 카드의 라이선스는 Apache-2.0입니다. 커뮤니티 페이지의 별도 라이선스 표기는 확인되지 않았습니다. 출처는 compatibility_matrix.md에 연결했습니다. 별칭 matlab-qwen3-4b:q4km. 4096 문맥/768 출력/온도 0.2/동시 요청 1/keep_alive 0입니다. 7B 추가 모델은 평가하지 않았습니다.

MATLAB은 Engine 설치 없이 독립 -batch로 연결합니다. 설치/라이선스 test와 실사용 검사 결과를 구분했습니다. 사용 중이던 MATLAB 세션은 최초 조회에 없었습니다. 원본 자료를 수정하지 않았으며 반입 때 기록한 두 자료의 SHA256 재검증도 통과했습니다.

## 자료 검증

PDF 9쪽 + .m 템플릿 2개 출처, 21 검색 조각, 자동 pending 관계 14건, 별도 검토/승인 mentions 관계 10건. 이미지 자료는 1,356장, 14클래스, Lucy 32장. MATLAB에서 imageDatastore, 227x227x3 이미지 resize, augmentedImageDatastore 읽기, SGDM/0.0001/3epoch 옵션, AlexNet 25개 계층과 23번째 학습 계층, 14클래스 출력 계층 교체를 검증했습니다. 네트워크 학습은 실행하지 않았습니다.

## 모델 평가

아래 시간은 로컬 추론과 앱 검사까지의 시간이며 이 비교에서는 MATLAB 정적 분석 시간을 제외했습니다. 동일 두 코드 과제와 문맥 부족 한 건의 작은 개발 평가입니다. 독립적인 대규모 정확도 평가는 아닙니다.

| 문제 | 검색 | 상태 | 전체 초 |
|---|---|---|---:|
{table}

최종 코드 6건을 검토한 고정 예상 코드와 대조한 후, 별도 MATLAB 프로세스에서 실행했습니다. 6/6 assert 통과, checkcode issue 0. Lucy 과제는 세 조건 모두 최초 초안의 잘못된 함수 인자를 감지한 뒤 1회 재생성했습니다. 문맥 부족 처리는 net_1 사전 규칙의 결과이며 LLM 능력으로 계산하지 않습니다. 검색/관계망의 품질 우월성은 입증되지 않았습니다. 미세조정 모델 비교는 학습하지 않아 해당 없음입니다.

동일 짧은 요청의 cold/warm 실측: {b['cold_warm'][0]['metrics']['wall_seconds']:.2f}초 / {b['cold_warm'][1]['metrics']['wall_seconds']:.2f}초. 일반 과제의 속도 보장이 아닙니다. GPU 전체 사용량 관측 최대 {gpu} MiB, 시스템 전체 RAM 사용 관측 최대 {ram:.2f} GiB. 샘플 간격 목표 1초이나 nvidia-smi/API 조회 시간을 포함하므로 순간 최대를 보장하지 않습니다. Ollama /api/ps에서 모델 size와 size_vram이 동일한 상태를 관찰하여 해당 시험은 전체 GPU 적재로 확인했습니다. 세션 종료 뒤 /api/ps models=[]를 확인했습니다. 초기 측정의 ollama_rss는 별도 runner 자식을 누락할 수 있어 프로세스 전체 RAM 피크로 해석하지 않습니다.

외부 HTTP/HTTPS 프록시를 닫힌 loopback 포트로 지정한 별도 시험 서버에서 신규 다운로드 실패와 보유 모델 추론 성공을 확인했습니다. OS 네트워크 어댑터를 물리적으로 끄는 시험은 하지 않았습니다. cloud disabled 로그, loopback 바인딩, 비로컬 URL 거부 테스트를 확인했습니다.

## 실행과 산출물

`Start MATLAB Agent.vbs` 또는 `dist/MATLABLocalAgent/MATLABLocalAgent.exe`. 사용자 제안에 따라 Alt+M입니다. 현재 폴더/자료 위치는 README_KO.md를 보세요. EXE 패키지는 workspace_root.txt로 현재 프로젝트의 설정/자료/모델을 참조합니다. 서명된 설치 프로그램은 아닙니다.

실제 실행한 핵심 명령:

```powershell
.\\.venv\\Scripts\\python.exe -m pytest -q --junitxml=reports/unit_tests.xml
.\\.venv\\Scripts\\python.exe scripts/run_diagnostics.py
.\\.venv\\Scripts\\matlab-agent.exe ingest '1 Transfer Learning.pdf' week2_1TransferLearning1_template.m --allow-root . --workflow legacy
.\\.venv\\Scripts\\python.exe scripts/prepare_knowledge.py
.\\.venv\\Scripts\\python.exe scripts/run_course_test.py
.\\.venv\\Scripts\\python.exe scripts/benchmark.py
.\\.venv\\Scripts\\python.exe scripts/verify_generated.py
.\\.venv\\Scripts\\python.exe scripts/verify_static_clipboard.py
.\\.venv\\Scripts\\python.exe scripts/offline_test.py
.\\.venv\\Scripts\\python.exe scripts/gui_smoke.py
python training/train_qlora.py --data training/draft_examples.jsonl --model-path .runtime/hf/Qwen3-4B-Instruct-2507 --preflight-only
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/build.ps1
```

## 미완료와 한계

QLoRA 학습은 CUDA PyTorch/학습 의존성, HF 원본 가중치, 검증/학습 권한 승인 데이터가 준비되지 않아 preflight에서 보류했습니다. 현재 하드웨어가 원천적으로 학습 불가능하다는 뜻은 아닙니다. 20-step·본 학습·학습 모델 GGUF 변환·변환 전후 비교·본격 독립 평가는 미완료입니다. 20-step 손실 마스킹/그룹 분리 코드는 단위 테스트했으나 GPU 학습 코드는 검증되지 않았습니다.

Live Editor의 실제 선택 내용 캡처, 여러 MATLAB 릴리스가 설치된 PC, 복합 MLX/이미지 OCR, 설치 프로그램 서명은 검증/구현하지 않았습니다. 클립보드에 복사 이벤트가 없으면 선택 없음과 앱 무응답은 copy_unconfirmed로 함께 보류합니다. 오류 로그에는 원문/답안을 남기지 않지만, 평가 보고서는 명시적으로 저장한 예제 답안을 포함합니다. 정적 분석 임시 파일과 OS 클립보드 기록은 README에 설명했습니다.
'''
if (root/'reports/finetuning_report.md').exists():
    report=report.replace('# 구현 및 실측 최종 보고','# 기본 앱 구현 및 실측 보고 (초기 상태 보존)\n\n후속 GPU 학습과 웹 수집 결과는 [파인튜닝 보고](finetuning_report.md)를 참고하세요. 아래 학습 미완료 설명은 초기 기본 앱 평가 당시의 기록입니다.',1)
(root/'reports/final_report.md').write_text(report,encoding='utf-8')
print('reports finalized',tests,failures)
