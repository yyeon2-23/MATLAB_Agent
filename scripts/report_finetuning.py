"""실측 JSON으로 후속 보고서 작성. 실행하지 않은 학습/검증은 완료로 표시하지 않음."""
import hashlib,json,subprocess,sys,xml.etree.ElementTree as ET
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def read(path):return json.loads((ROOT/path).read_text(encoding='utf-8-sig'))
first=read('training/checkpoints/docs-smoke/training_report.json')
second=read('training/checkpoints/docs-web/training_report.json')
bench=read('reports/adapter_benchmark.json')
execution=read('reports/adapter_execution.json')
recheck=read('reports/adapter_recheck.json') if (ROOT/'reports/adapter_recheck.json').exists() else []
suite=ET.parse(ROOT/'reports/unit_tests.xml').getroot()
tests=sum(int(s.get('tests',0)) for s in suite.findall('testsuite'))
failures=sum(int(s.get('failures',0))+int(s.get('errors',0)) for s in suite.findall('testsuite'))
integrity=[]
for source in read('knowledge/manifest.json'):
    with Path(source['path']).open('rb') as f:digest=hashlib.file_digest(f,'sha256').hexdigest()
    integrity.append({'source_id':source['source_id'],'unchanged':digest==source['sha256']})
(ROOT/'reports/source_integrity_after_training.json').write_text(json.dumps(integrity,indent=2),encoding='utf-8')
gpu=subprocess.check_output(['nvidia-smi','--query-gpu=memory.used,memory.free','--format=csv'],text=True)
(ROOT/'reports/gpu_after_training.txt').write_text(gpu,encoding='utf-8')
(ROOT/'training/requirements.lock.txt').write_bytes((ROOT/'training/checkpoints/docs-web/successful_dependencies.txt').read_bytes())
table='\n'.join(f'| {r["backend"]} | {r["case"]} | {r.get("result",{}).get("status","error")} | {r["seconds"]:.2f} |' for r in bench)
statuses='; '.join(r.get('result',{}).get('status',r.get('error','unknown')) for r in recheck) or '미완료'
text=f'''# MATLAB 문서 수집·QLoRA 실측 보고

작성: {datetime.now(timezone.utc).isoformat()}

이 Windows PC에서 공식 문서를 수집하고 CSV/SQLite로 저장한 뒤 Qwen3-4B의 실제 GPU QLoRA 학습을 수행했습니다. 학습 절차는 완료됐지만, 작은 데이터에 대한 시험이며 일반 MATLAB 코딩 성능 향상은 입증되지 않았습니다. 실제 Lucy 과제에서 퇴행을 확인해 **기본 Ollama 모델을 유지**합니다.

## 수집과 데이터

MathWorks Help Center의 직접 HTTP 수집은 robots.txt 요청부터 403으로 실패했습니다. 오류는 `training/corpus/crawl_report.json`에 보존했습니다. 접근 제한을 우회하지 않았습니다. 공식 웹 API 문서의 확인된 사실을 자체 요약하여 별도 저장했습니다.

[MathWorks 공식 워크숍](https://github.com/mathworks/deep-learning-workshop)에서는 HTTP로 README와 MLX 문서 2개를 실제 수집했습니다. 총 3개 문서, 10,961 문자입니다. 원본의 커밋·SHA-256·URL·라이선스를 `training/web_corpus/collection_report.json`에 기록했습니다. 라이선스 원문은 같은 폴더의 `MathWorks_license.txt`에 있으며 MathWorks 제품과 함께 사용하는 조건을 보존합니다.

원문 DB/CSV는 `official_examples.sqlite3`, `official_examples.csv`입니다. 실행 검증한 자체 문답과 관련 문단을 결합한 **40개 SFT 문답**은 `training.sqlite3`, `training_examples.csv`, `approved_web_examples.jsonl`에 저장했습니다. 학습기는 SQLite와 CSV를 직접 읽을 수 있습니다.

처음 작성한 문답 44개 중 코드 32개는 MATLAB R2026a 별도 프로세스의 assert를 통과했습니다. 나머지 12개는 부족한 문맥을 요청하도록 작성·검토했습니다. 웹 문서와 결합한 파생 데이터는 40개이며 원래 문제/답안은 그대로 보존했습니다. train 28 / validation 4 / test 8, 원형 그룹 기준 분리입니다. 학습/평가 답안은 운영 검색 인덱스에서 제외합니다. 원문 전체를 그대로 예측하는 학습은 수행하지 않았습니다.

## 학습 설정과 실측

공식 원본: Qwen/Qwen3-4B-Instruct-2507, revision `{first['model_provenance']['revision']}`. GGUF에 학습하지 않았습니다. 토크나이저와 운영 채팅 형식 일치 확인, completion-only label masking, 긴 입력의 무단 절단 방지를 확인했습니다.

NF4 4bit + double quantization, BF16 연산, LoRA rank 8 / alpha 16 / all-linear, batch 1 / accumulation 16 / learning rate 1e-4 / gradient checkpointing입니다. 최대 길이는 1024이며 실제 예제는 첫 시험 470~522 토큰, 웹 데이터 588~647 토큰입니다. 학습 파라미터 {first['trainable_parameters']:,}개, 각 시험에서 LoRA 텐서 504개가 실제 변경됐습니다.

| 실행 | optimizer / micro | 소요 시간 | allocated 최대 | reserved 최대 | GPU 전체 점유 최대 |
|---|---:|---:|---:|---:|---:|
| 최초 문서 문답 | {first['optimizer_steps']} / {first['micro_steps']} | {first['elapsed_seconds']:.1f}초 | {first['peak_allocated']/1024**3:.2f} GiB | {first['peak_reserved']/1024**3:.2f} GiB | {first['peak_total_gpu_mib']} MiB |
| 웹 DB 추가 학습 | {second['optimizer_steps']} / {second['micro_steps']} | {second['elapsed_seconds']:.1f}초 | {second['peak_allocated']/1024**3:.2f} GiB | {second['peak_reserved']/1024**3:.2f} GiB | {second['peak_total_gpu_mib']} MiB |

전체 시스템 RAM 사용 관측 최대는 첫 시험 {first['peak_system_ram_used']/1024**3:.2f} GiB, 추가 시험 {second['peak_system_ram_used']/1024**3:.2f} GiB였습니다. 학습 프로세스 RSS 관측 최대는 각각 {first['peak_process_rss']/1024**3:.2f}, {second['peak_process_rss']/1024**3:.2f} GiB입니다. GPU/RAM은 약 2초 간격 샘플이며 순간 피크와 다를 수 있습니다. dedicated VRAM 총량은 6141 MiB이며 공유 메모리를 합산하지 않았습니다. OOM은 발생하지 않았습니다.

모든 학습 손실과 평가 손실은 유한했습니다. 첫 시험은 validation {first['baseline_validation_loss']:.4f} → {first['validation_loss']:.4f}, test {first['baseline_test_loss']:.4f} → {first['test_loss']:.4f}였습니다. 웹 근거를 추가한 시험은 이전 어댑터 대비 validation {second['baseline_validation_loss']:.4f} → {second['validation_loss']:.4f}, test {second['baseline_test_loss']:.4f} → {second['test_loss']:.4f}로 **test 손실이 소폭 증가**했습니다. 두 시험은 입력 근거가 달라 손실 절댓값을 직접 동일 조건처럼 비교하지 않습니다.

두 실행의 보고서는 `training/checkpoints/docs-smoke/training_report.json`, `docs-web/training_report.json`입니다. 어댑터와 토크나이저는 각 `adapter/` 폴더에 있습니다. 추가 학습은 이전 어댑터 가중치를 불러오되 optimizer는 새로 만들었습니다. 첫 시험은 20단계 절차 검증, 두 번째는 실제 수집 DB 경로의 5단계 추가 시험입니다. 대규모 본 학습 완료로 표시하지 않습니다.

## 재로딩과 실제 과제

별도 CUDA Python 자식 프로세스에서 최종 웹 어댑터를 재로딩하고 앱의 검색/제약/정적 분석을 사용했습니다. 아래 시간은 모델 로딩과 MATLAB 정적 분석까지 포함합니다.

| 모델 | 문제 | 최초 앱 상태 | 전체 초 |
|---|---|---|---:|
{table}

별도로 검토한 함수 호출만 MATLAB에서 실행했을 때 기본 모델은 2/2, 웹 어댑터는 1/2 코드 과제를 통과했습니다. 웹 어댑터의 Lucy 답안은 imageDatastore에서 출력 두 개를 받으려 하여 **출력 인수가 너무 많음** 오류가 발생했습니다. 이는 MATLAB 정적 분석을 통과했더라도 실행 정답이라는 뜻은 아님을 보여줍니다. 문맥 부족 과제는 앱의 net_1 사전 규칙이므로 모델 정답률로 계산하지 않습니다.

발견한 다중 출력 및 빈 augmentedImageDatastore 입력 오류를 검사 규칙과 회귀 테스트에 추가했습니다. 동일 LoRA 과제의 재시험 상태: **{statuses}**. 세부 시도/보류는 `reports/adapter_recheck.json`에 있습니다. 기본 모델은 그대로 유지하며 어댑터를 자동 승격하지 않았습니다.

## 사용 방법

`Train MATLAB QLoRA.cmd`를 실행하면 수집→CSV/DB→문답→토크나이저→QLoRA 파이프라인을 재실행합니다. 상세 명령은 [학습 안내](../training/README_KO.md)를 참고하세요. 성공 의존성을 `training/requirements.lock.txt`와 체크포인트 안에 고정했습니다.

기존 트레이를 종료하고 `Start MATLAB Agent.vbs` 또는 `dist/MATLABLocalAgentQLoRA/MATLABLocalAgentQLoRA.exe`로 다시 시작하세요. 설정에서 실험용 문서 QLoRA와 기본 모델을 선택할 수 있습니다. Alt+M 설정은 유지합니다. 어댑터는 요청 종료 시 해제되며 원문/답안은 자동 디스크 기록하지 않습니다. 학습 중 앱 추론은 같은 GPU 잠금으로 보류됩니다. 로컬 문제를 외부 LLM으로 전송하지 않습니다.

## 검증 범위

단위 테스트 {tests}개, 실패/오류 {failures}개. 새 EXE의 LoRA backend 초기화·트레이 표시·단축키 등록 smoke는 별도 `packaged_qlora_smoke.json`에 기록했습니다. 기존 트레이를 방해하지 않도록 smoke에서만 Ctrl+Alt+Shift+M을 사용했고 실제 설정의 Alt+M은 바꾸지 않았습니다. 실제 Live Editor 선택→Alt+M→클립보드 전체 GUI 경로는 여전히 미검증입니다.

원본 수업 자료 해시는 `source_integrity_after_training.json`에 재검증했습니다. 종료 후 GPU 점유는 `gpu_after_training.txt`에 있습니다. LoRA 병합/GGUF 변환은 수행하지 않았고 로컬 NF4+LoRA 추론을 제공합니다. 원문 Help Center 전체 수집, 임의 MATLAB 과제 정답률, 대규모 독립 평가와 GUI E2E 완료를 주장하지 않습니다.
'''
(ROOT/'reports/finetuning_report.md').write_text(text,encoding='utf-8')
print('report generated',tests,failures,'recheck',statuses)
