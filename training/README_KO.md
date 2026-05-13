# 로컬 R2026a 도움말과 QLoRA

## 강의 자료 학습 데이터 (2026-10-17 추가)

`인공지능` 폴더의 과제 제출본·족보 풀이로 코딩 에이전트용 SFT 문답을 만듭니다. 입력은 앱이 실제로 보내는 프롬프트(강의 규칙·앞 섹션 변수·데이터셋 정보·R2026a 구문)와 같고, 해당 문항의 풀이 코드는 근거에서 숨깁니다. 모델이 정답을 베끼지 않고 workspace 이름과 지시문으로 코드를 쓰도록 하기 위해서입니다.

```powershell
.\.venv\Scripts\python.exe -m matlab_agent.course build      # 강의 DB 재구축(약 7초)
.\.venv\Scripts\python.exe training\course_sft.py             # training/course_sft*.jsonl 생성
.\training\.venv\Scripts\python.exe -m training.pipeline --stage train --data training/course_sft.approved.jsonl --steps 20
```

현재 38행(작성형 35, 편집형 3)이며, mlint 구문 검사와 에이전트 정책 검사를 통과한 **본인 과제 제출본 23행만 approved**입니다(문항 단위 그룹 분할: train 19 / validation 3 / test 1, 기존 `training/data.py` 검증기 통과). 족보 풀이(틀릴 수 있음) 13행은 `pending_review`이며 `--approve-exam-solutions`를 줄 때만 승인합니다. 과제4 2행은 지시된 학습 옵션이 주석 처리되어 있어 검사에서 제외됐습니다. 코드 실행 검증은 하지 않았습니다.

예시가 수십 개뿐이라 QLoRA 단독으로 수업 적합도를 크게 올리기는 어렵습니다. 실측으로 확인한 개선은 강의 DB 검색·규칙에서 나왔습니다(`reports/course_eval_held_out_answer.json`). 이 데이터는 출력 형식과 수업 관례를 맞추는 보조 용도로 쓰고, 학습 후에는 같은 평가 스크립트로 어댑터를 비교하세요. 이번 작업에서는 새 학습을 실행하지 않았습니다.

현재 파이프라인은 외부 호출 없이 설치된 MATLAB R2026a 도움말, 자체 작성한 검증 문답, 로컬 Qwen3 모델·토크나이저만 사용합니다. 웹 크롤러·공식 워크숍 수집기·모델 다운로드 스크립트는 제거했습니다. 모델 파일이 없으면 다운로드하지 않고 실패합니다. 공식 URL은 출처 정보이며 접속하지 않습니다.

## 실행

`Train MATLAB QLoRA.cmd`의 기본 동작은 **로컬 도움말 인덱싱**입니다. 학습은 아래처럼 명시적으로 선택합니다. 현재 가상환경을 사용하며 패키지 설치나 외부 조회를 수행하지 않습니다.

```powershell
# 설치된 R2026a 도움말을 SQLite/CSV로 반입
.\training\.venv\Scripts\python.exe -m training.pipeline --stage index

# 로컬 도움말 출처 연결 → 자체 작성 문답 → 별도 MATLAB 프로세스에서 검증
.\training\.venv\Scripts\python.exe -m training.pipeline --stage prepare

# 검증을 통과해 저장된 DB로 20 optimizer-step 학습
.\training\.venv\Scripts\python.exe -m training.pipeline --stage train --steps 20

# 같은 검증 데이터를 CSV로 입력
.\training\.venv\Scripts\python.exe -m training.pipeline --stage train --data training/corpus/sft_examples.csv

# 인덱싱·데이터 구성·학습 전체 (장시간 소요)
.\training\.venv\Scripts\python.exe -m training.pipeline --stage all --steps 20

# 기존 어댑터 가중치에서 추가 학습, optimizer 상태는 새로 시작
.\training\.venv\Scripts\python.exe -m training.pipeline --stage train --steps 5 --resume-adapter training/checkpoints/docs-smoke/adapter
```

새 결과는 날짜별 `training/checkpoints/local-*` 폴더에 저장합니다. 기존 어댑터는 덮어쓰지 않습니다. 학습과 앱 추론은 같은 잠금을 사용하며, 학습 전에는 앱의 상주 기본 모델을 해제합니다. 다른 Python GPU 작업 또는 MATLAB GPU 세션이 있으면 보류합니다. 다른 앱의 프로세스는 종료하지 않습니다.

## 데이터 범위

`knowledge/r2026a/documentation.sqlite3`는 설치된 `help/docCatalog/referenceapi`의 136개 파일에서 가져온 참조 항목 40,681개, 구문 72,877개, 인수 정보 284,106개 등을 보관합니다. R2026a 버전과 원본 해시를 확인합니다. 예제 제목·링크는 예제 코드가 아니며, 모든 튜토리얼의 HTML 본문을 보유한 것은 아닙니다.

`--stage prepare`는 `build_dataset.py`의 자체 작성 문답 44개를 로컬 도움말 출처에 연결합니다. 코드 정답 32개는 MATLAB R2026a에서 고정된 assertion으로 검증하고, 12개는 필수 문맥이 없어 답안을 보류하는 정책 예제입니다. 이는 학습 데이터 제작 단계의 검증이며, 앱이 사용자의 생성 코드를 자동 실행한다는 뜻은 아닙니다.

11개 문제 계열의 숫자·변수명 변형을 같은 그룹으로 묶어 train/validation/test 사이의 중복을 막습니다. 입력은 문제·제약·환경·근거이고 학습 정답은 코드가 포함된 구조화 JSON입니다. 원문 전체나 모델의 새 답안을 자동으로 정답 승인하지 않습니다. 작은 입문용 시험 데이터이며 MATLAB 전체를 학습한 모델로 해석할 수 없습니다.

- `training/corpus/matlab_docs.sqlite3`: 출처 메타데이터 및 검증된 SFT 문답.
- `training/corpus/reference_notes.csv`: 출처가 연결된 자체 요약.
- `training/corpus/sft_examples.csv`, `approved_examples.jsonl`: 동일 문답의 내보내기.
- `training/corpus/dataset_report.json`, `matlab_validation.json`: 데이터 해시·분할·검증 결과.

## 토크나이저·양자화·학습 설정

`.runtime/hf/Qwen3-4B-Instruct-2507`의 원본 가중치와 토크나이저를 `local_files_only=True`, `trust_remote_code=False`로 읽습니다. HF Hub·Transformers 오프라인 모드와 텔레메트리 비활성화를 적용합니다. 토큰 수와 chat template를 확인하며 입력을 조용히 자르지 않습니다.

- NF4 4bit + double quantization, BF16 연산, SDPA attention.
- LoRA rank 8, alpha 16, dropout 0.05, all-linear.
- batch 1, gradient accumulation 16, learning rate 1e-4.
- gradient checkpointing, 최대 sequence 1024, 길이별 처리.
- 문제·근거의 label은 -100으로 마스킹하고 답안 completion만 학습.

별도 `training/.venv`에는 PyTorch 2.8.0+cu128, Transformers 4.57.6, PEFT 0.18.1, bitsandbytes 0.49.2, Accelerate 1.12.0이 준비되어 있습니다. TRL 없이 PyTorch 학습 루프를 사용합니다. 의존성 기록은 체크포인트의 `successful_dependencies.txt`에 있습니다.

## 운영 추론과 기존 실험

속도와 기존 평가 결과를 고려해 현재 기본 추론은 별도의 **Q4_K_M 기본 모델 + 로컬 검색**입니다. Flash Attention·q8_0 KV 캐시·60초 모델 유지 설정은 이 경로에 적용합니다. LoRA 실험 경로는 NF4 원본+어댑터를 요청 전용 프로세스로 읽고 종료 후 해제합니다. GGUF에 LoRA가 병합됐다고 표시하지 않습니다.

이전에는 문답 44개로 20 optimizer-step을 학습한 `checkpoints/docs-smoke/adapter`, 저장된 공식 워크숍 자료를 연결해 5단계 더 학습한 `checkpoints/docs-web/adapter`를 만들었습니다. 이 과거 데이터와 라이선스·출처·보고서는 보존했습니다. 현재 실행에서 다시 수집하지 않습니다. 이번 오프라인·가속 변경으로 새 어댑터를 학습한 것은 아닙니다. 기존 어댑터는 일부 과제에서 실패했으며 일반 성능 향상이 입증되지 않은 실험본입니다.

트레이 설정에서 실험 어댑터를 선택할 수 있으며 `config.json`의 `lora_adapter_path`가 위치를 지정합니다. 문제가 있으면 **기본 모델 + 검색**으로 돌아갈 수 있습니다. 생성 코드는 제약 검사와 MATLAB 정적 분석을 통과한 경우에만 클립보드에 기록합니다. Ctrl+Q를 다시 누르면 요청을 강제 중단합니다.
