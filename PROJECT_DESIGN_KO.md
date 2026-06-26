# 구현 설계

## 요청 흐름

Windows RegisterHotKey → MATLAB 전면 프로세스 검사 → modifier 해제 대기 → 클립보드 snapshot/nonce → Ctrl+C → 새 clipboard sequence와 owner 확인 → BM25/승인된 그래프 2홉 → 로컬 Ollama JSON → 제약 검사 → 별도 MATLAB checkcode → UI 스레드에서 조건부 코드 쓰기.

UI는 Qt 메인 스레드에 있습니다. 검색/HTTP/정적 분석은 작업 스레드입니다. 요청 번호로 늦은 결과를 폐기하고, 취소 후 실제 작업이 끝날 때까지 다음 작업을 받지 않습니다. 모델 호출에는 별도 프로세스 간 잠금도 있습니다. 클립보드 최종 쓰기는 Win32 OpenClipboard로 잠근 뒤 sequence를 다시 검사합니다. 복사 확인 실패 시 후속 사용자 변경이 없을 때만 Qt MIME snapshot을 복원합니다.

## 모듈

| 파일 | 책임 |
|---|---|
| capture_win.py | 단축키, 창/프로세스 검증, 비동기 캡처, 클립보드 |
| tray.py / session.py | UI, 요청 상태, 취소, 최근 답안, 설정 |
| client.py / resources.py | loopback HTTP, 로컬 모델 검증, 오류 분류, 요청 직렬화 |
| ingest.py / knowledge.py | 범위 제한 반입, manifest, BM25, 승인 관계 탐색 |
| agent.py / validation.py | 입력 예산, 문맥 부족 처리, 출력/제약 검사, 최대 1회 재생성 |
| matlab.py | 생성 코드를 실행하지 않는 독립 프로세스 정적 분석 |
| training/ | 공식 웹 문서 수집, CSV/SQLite, MATLAB 검증 SFT, 그룹 분리, completion mask, NF4 QLoRA 학습/평가/체크포인트 |
| adapter_client.py / training/adapter_bridge.py | 별도 CUDA 환경의 로컬 LoRA 추론, 요청 종료 시 GPU 해제 |
| llama_server.py | 번들 llama-server 직접 실행(loopback·offline), n-gram 추측 디코딩, 유휴 슬립, 소유 확인 후 종료·취소 |
| course.py | 강의 자료 통합 SQLite 구축(mlx/zip/pdf/전사/MAT 헤더/이미지 폴더), 온톨로지 관계, 과제 task 매칭·workspace 근거 |
| training/course_sft.py, scripts/course_eval.py, scripts/spec_bench.py | 강의 SFT 내보내기, 풀이 숨김 평가, 추측 디코딩 비교 |

기본 상태는 IDLE, CAPTURING, RETRIEVING, GENERATING, VALIDATING, READY, NEEDS_CONTEXT, ERROR, CANCELLED입니다. READY는 후보 준비일 뿐입니다. GUI 취소와 서버 계산 중단은 구분합니다.

## 검색/온톨로지

Course, Lecture, Concept, Problem, Constraint, Function, CodeExample, DataType, Workflow, Release, Error, Source 타입과 uses_api, has_constraint, illustrates, prerequisite_of, compatible_with, requires, fixes, mentions 관계 이름을 정의했습니다. 현재 자료에서 확인한 관계는 함수의 명시적인 mentions 10건입니다. 같은 페이지라는 이유로 requires 관계를 만들지 않았습니다. pending 관계는 운영 확장에 사용하지 않습니다. 관계에는 출처, 페이지, 문맥, 검토 상태가 있습니다.

문제는 온전히 보존하고 근거를 먼저 줄입니다. 로컬 Qwen tokenizer를 사용하며 없으면 보수적인 UTF-8 byte 상한을 사용합니다. 답안 및 대화 템플릿 공간을 별도로 예약합니다. release는 최소 릴리스 필터이며 완전한 API 호환성 데이터베이스는 아닙니다. legacy/modern 흐름을 구분합니다. 자료에 릴리스가 없으면 unknown(null)을 유지합니다.

## 사용하지 않는 권한

모델에 셸, 도구 호출, 파일 쓰기, 코드 실행 권한을 제공하지 않습니다. 서버는 loopback에 바인딩하고 cloud 기능을 끕니다. 자동시작은 명시적 UI 설정으로만 HKCU Run 항목을 변경합니다. 관리자 권한·드라이버·방화벽·WSL 설치는 필요하지 않습니다.

## 남은 검증

Live Editor 접근성/클립보드 형식은 실제 버전과 선택 유형별 확인이 필요합니다. Windows native pipe 도구가 없어 end-to-end GUI 검증을 완료하지 못했습니다. 복사 이벤트가 전혀 없으면 '선택 없음'과 '앱의 복사 무응답'은 확정 구분할 수 없어 copy_unconfirmed로 보류합니다. 새 빈 데이터는 empty_selection, 전송 실패는 copy_failed로 구분합니다.

API/변수 검사는 보수적 규칙이며 일반 MATLAB 의미 분석을 대체하지 않습니다. GPU QLoRA 학습과 체크포인트 저장은 실제 검증했고 세부 결과는 reports/finetuning_report.md에 기록합니다. 완전한 MLX 렌더링/OCR, 임의 함수 호출 그래프, 학습 모델 GGUF 변환, 대규모 독립 평가, 서명된 설치 프로그램은 미완료입니다.
