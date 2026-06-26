# MATLAB 로컬 코딩 도우미

MATLAB 라이브 스크립트의 **회색 코드 영역에 마우스를 올리고 Ctrl+Q**를 누르면, 전체 문제 문맥을 읽어 해당 영역의 코드 후보를 생성합니다. 드래그하거나 먼저 클릭할 필요가 없습니다. 검사에 통과한 코드만 클립보드에 넣고, 사용자가 직접 붙여넣습니다.

### 2026-10-19: 문제지·답지와 일반화 평가

`인공지능`의 MATLAB 원본 27개(압축파일 내부 포함)를 읽어 상위 `문제지`와 `답지` 폴더에 각각 27개를 생성했습니다. 원본은 보존하며, 중복을 묶은 12개 유형을 평가합니다. 사용법은 각 폴더의 `사용방법.txt`, 측정 결과와 남은 실패는 상위 `평가결과.txt`에 있습니다.

현재 버전은 `2026-10-21-current-workspace1`입니다. 현재 스크립트, 설치된 공식 문서와 사전학습 네트워크 구조만 사용합니다. 과제 답안을 검색하거나 파인튜닝하지 않습니다. 로컬 모델을 사용하며 대기 중에는 모델을 해제합니다.

### 2026-10-21: 현재 창의 세션과 작업공간 연결

- 사용자 `startup.m`이 `matlab_agent_startup`을 실행하여 MATLAB 프로세스마다 이름이 다른 로컬 Engine 세션을 등록합니다. 설치된 MATLAB의 Python API를 그대로 사용하며 다운로드하지 않습니다. 인터넷 연결과 무관하게 같은 PC에서 연결합니다.
- Ctrl+Q 요청마다 현재 창의 실제 부모·자식 MATLAB 프로세스를 확인하고, 그 PID에 등록된 세션에 명시적으로 연결한 뒤 실제 PID를 다시 검증합니다. 다른 창에 임의로 연결하거나 MATLAB을 새로 시작하지 않습니다.
- 현재 편집기의 전체 파일 경로와 MATLAB이 보고한 활성 파일을 대조합니다. 실제 현재 폴더와 기본 작업공간의 변수 이름·형식·크기를 매번 읽고 모델 입력에 반영합니다. 변수 값은 읽거나 저장하지 않습니다. 파일을 바꿔도 기본 작업공간을 지우거나 폴더를 강제로 변경하지 않습니다.
- 답안 기억은 파일의 전체 경로로 구분하고, 같은 파일도 MATLAB 세션이나 현재 폴더가 달라지면 이전 기억을 재사용하지 않습니다. 생성 후에도 창과 파일이 같은지 다시 확인하며, 달라졌으면 자동 복사를 중단합니다.
- 현재 GPU 해제의 작업공간 보존·학습 중 보류·만료 요청 차단 조건을 유지합니다. 다른 MATLAB 창의 GPU 자료는 해제하지 않습니다.

아래 채점 수치는 이전 `2026-10-21-native-loading1` 빌드의 측정값입니다. 이번 변경에서는 연결과 작업공간 처리를 검증했으며 모델 성능을 새로 채점하지 않았습니다.

이전 빌드 대비 동일 채점기에서 최초 요청 **89/117 → 92/117**, 실행 피드백 후 누적 **99/117 → 103/117**, 보완 전에 고정한 새 변형 시험 **12/24 → 15/24**, 공개된 회귀 시험 합계 **29/58 → 35/58**입니다. 올바른 앞 코드를 제공하는 영역별 평가이며, 전체 스크립트의 독립 풀이 성공률은 아닙니다. 남은 실행 실패는 **14개**입니다.

문제 문장에 적힌 결과 변수 이름, 대소문자, 테이블 열 이름, 변수 이름과 내용의 일치 같은 MATLAB 일반 규칙을 검사하고, 실패 진단에 올바른 대안을 담아 다음 추론에 반영합니다. 자동 검사 327개 통과, 대기 메모리 67.1 MiB를 확인했습니다. 자세한 결과는 `reports/outputs4_summary.json` 및 상위 `평가결과.txt`에 있습니다.

```powershell
.\.venv\Scripts\python.exe -X utf8 evaluation\benchmark.py --label new_fresh
.\.venv\Scripts\python.exe -X utf8 evaluation\run_matlab.py --predictions new_fresh.json --label new_fresh_runtime --timeout 1800
.\.venv\Scripts\python.exe -X utf8 evaluation\run_cycle.py --label new_repair --rounds 3 --start-from new_fresh.json --start-runtime new_fresh_runtime.json
```

이 명령은 별도의 로컬 평가 작업이며 MATLAB에서 생성 코드를 제한된 데이터로 실행합니다. 운영 Ctrl+Q 기능은 생성 코드를 자동 실행하지 않습니다. 상세 프로토콜·각 답변·검사 결과는 `evaluation`과 `reports`에 있습니다.

### 2026-10-19: 대기 메모리 절약과 자동 실행

- 이 기능은 `2026-10-19-low-idle1`에서 도입되었습니다. Windows 로그인 시 패키지 실행 파일을 시작하도록 사용자별 시작 프로그램 `MATLABLocalAgent`를 등록합니다. 설정에서 자동 시작을 해제할 수 있습니다.
- 대기 중에는 트레이·Ctrl+Q 수신과 스크립트별 문제/풀이 기억만 유지합니다. 모델 서버, 토크나이저와 검색 DB는 로그인 때 적재하지 않습니다.
- 요청마다 별도 프로세스에서 전체 문맥 준비·검색·추론·검사를 수행합니다. 완료·오류·취소 뒤 작업 프로세스와 그 하위 모델 서버를 종료해 RAM/VRAM을 반환합니다. 현재 `keep_alive`는 0이며 트레이 작업 프로세스에서는 항상 0으로 적용합니다. 모델을 매번 다시 읽으므로 연속 요청의 시작은 기존 60초 캐시 방식보다 느릴 수 있습니다.
- 파일별 정리와 답안은 익명 파이프로 트레이 메모리에 돌려줍니다. 같은 스크립트의 두 번째 요청에서도 기억이 유지됩니다. 앱을 완전히 종료하면 기억은 사라집니다.
- 이 PC의 설치된 GGUF·토크나이저·문서/수업 SQLite DB만으로 로컬 추론이 가능합니다. Python 외부 통신은 차단하고 네이티브 서버는 loopback과 `--offline`으로 실행합니다. 검증 명령은 아래와 같습니다. 이 검사는 네트워크 어댑터를 끄거나 사용자 클립보드를 바꾸지 않습니다.
- 실행 파일 하나만 복사하는 휴대용 앱은 아닙니다. `dist`와 `.runtime`, `knowledge`, `config.json` 및 `workspace_root.txt`가 가리키는 작업 폴더가 필요합니다. 현재 추론은 NVIDIA GPU/CUDA를 사용하고, MATLAB 연동에는 설치된 MATLAB과 사용 가능한 라이선스가 필요합니다.

```powershell
.\.venv\Scripts\python.exe scripts\idle_offline_smoke.py --packaged
```

### 2026-10-19: 드래그 없는 코드 영역 입력

- 기본 입력은 `input_mode: "pointer"`입니다. 단축키를 누른 순간의 **마우스 포인터 위치**를 사용합니다. 깜박이는 문자 입력 커서의 위치와는 별개입니다.
- Windows UI Automation으로 Live Editor의 전체 텍스트·코드·빈 코드 줄을 읽습니다. `.m` 형식 라이브 스크립트와 `.mlx`를 지원하며, 저장하지 않은 현재 편집 내용도 반영합니다. Ctrl+A/Ctrl+C나 자동 클릭을 보내지 않습니다.
- 처음 읽은 파일은 전체 문제를 코드 영역별로 정리해 메모리에 보관합니다. 같은 경로와 같은 내용이면 그 정리를 재사용합니다. 문제나 코드가 바뀌면 갱신하며, 제목이 같은 다른 파일과 섞지 않습니다. 앱 종료 시 기억은 사라집니다.
- 모든 처리 단계에서 Windows 기본 대기 커서의 애니메이션을 포인터 옆에 표시합니다. 단계별 색상 구분은 없으며, 현재 단계는 트레이 상태에서 확인합니다.
- 전체 문제 목록, 해당 영역의 정확한 지시문, 그 위에 실제로 적힌 코드와 주변 데이터 파일 정보를 모델에 전달합니다. 답안은 **해당 코드 영역 전체를 채우는 코드**입니다. 이미 코드가 있다면 사용자가 해당 영역을 교체해야 합니다. 기존 코드의 실행 여부는 추정하지 않습니다.
- 텍스트·출력·탭 위에서는 생성하지 않습니다. 새 문서는 한 번 저장해야 하며, 편집기 위쪽의 파일 경로가 표시되어 있어야 합니다. 화면을 읽는 중에는 스크롤·탭 전환·편집을 잠시 멈추세요.
- 입력 한도를 넘으면 문제 목록을 몰래 생략하지 않고 알립니다. 긴 문서는 `num_ctx`를 늘리거나 문서를 나누세요.
- 처리 중 Ctrl+Q는 취소입니다. 생성 중 다른 내용을 복사하면 그 클립보드를 보존하고, 새 답안은 트레이의 **최근 답안 복사**로 가져올 수 있습니다.
- 기존 드래그 방식은 설정의 **선택 텍스트 복사 (기존 방식)**에서 사용할 수 있습니다. 아래의 선택 복사 관련 설명은 이 호환 모드에만 해당합니다.

### 폴더 구조 (2026-10-17 변경)

```
2026인공지능\                 ← MATLAB 현재 폴더로 쓰는 곳 (petImages, harper.jpg, week2 교안)
├─ 인공지능\                 ← 수업·과제·시험·족보 자료 (에이전트가 읽기만 함)
│   ├─ 과제2024_족보\  과제2026\  수업2026\  수업녹음본\  시험2024_족보\
└─ MATLAB_Agent\             ← 에이전트 전부 (이 README, 코드, .venv, .runtime 모델, DB, 보고서)
```

에이전트는 `MATLAB_Agent` 기준 상대경로로 동작합니다. 강의 자료 위치는 `config.json`의 `course_roots`(기본 `../인공지능`)와 `course_extra_files`로 정합니다. 폴더 역할은 이름 접두어로 판단합니다(`과제*` 아래 `답`=제출 답안, 그 밖=문제, `시험*` 아래 `원본`=시험 문제, `족보/풀이` 폴더=미검증 풀이, `*녹음*`=전사·정리본, `수업*` 등=수업 자료). `인공지능`에 자료를 추가하거나 이름을 바꾼 뒤에는 `.\.venv\Scripts\python.exe -m matlab_agent.course build`를 다시 실행하세요. MATLAB 검증 스크립트는 `petImages`가 있는 상위 폴더에서 실행합니다.

### 선택 텍스트 호환 모드의 파일별 풀이 기억

Ctrl+Q를 누르면 선택 내용 외에 **지금 편집 중인 .m/.mlx 파일**을 찾아 함께 씁니다. MATLAB 쪽 설정은 필요 없습니다.

- **파일 찾기**: MATLAB이 실행 중 갱신하는 `%APPDATA%\MathWorks\MATLAB\R2026a\matlab.mlsettings`에서 열린 편집기 파일·마지막 선택 탭·최근 파일을 읽습니다(약 2 ms). 그중 선택한 줄이 실제로 들어 있는 파일을 고르고, 없으면 마지막 선택 탭을 씁니다. 다른 경로면 `config.json`에 `matlab_settings_path`를 지정하세요.
- **작업 공간 구조**: 스크립트 폴더(= 실행 시 MATLAB 현재 폴더)를 깊이 4, 3만 항목까지 훑습니다. 클래스 하위 폴더로 된 이미지 데이터셋(클래스별 장수), `.mat` 변수(헤더만), CSV 머리글, 깊은 폴더의 파일 수를 요약합니다. 선택에 나온 이름(예: `'Lucy'`)과 같은 폴더는 상대 경로(`petImages/Lucy/`)를 따로 알려줍니다. `MATLAB_Agent`, `.venv`, 숨김 폴더는 건너뜁니다.
- **대문제 문맥**: 소문제 주석 한 줄만 골라도 같은 파일에서 그 소문제가 속한 제목·지시문을 찾아 넣습니다.
- **풀이 기억**: 같은 파일에서 만든 답안을 소문제 `%` 주석 단위로 기억합니다. 대문제를 한 번 풀고 나서 그 안의 소문제를 고르면 **모델을 부르지 않고** 해당 블록을 바로 복사합니다. 뒤쪽 소문제를 풀 때는 위쪽에서 만든 코드(기억 + 파일에 저장된 코드)를 넣어 변수 이름을 이어 씁니다. **같은 선택으로 연달아 누르면 기억을 쓰지 않고 다시 생성**합니다. 기억은 트레이 프로세스 메모리에만 있고 디스크에 쓰지 않습니다(종료 시 사라짐).
- **짧은 답**: 프롬프트로 "소문제당 1~3줄, 방어 코드·부가 출력 없이"를 지시하고, 작성 모드 답은 모델 호출 없이 다음처럼 정리합니다. 선택에 없는 설명 주석·`% Optional` 블록, 표시를 요구하지 않은 소문제의 `imshow/disp/plot`, 선택이 요구하지 않은 `figure/title/xlabel/legend`, 앞 섹션에서 이미 실행한 똑같은 대입(데이터 다시 읽기)을 지웁니다. "View/see" 소문제는 `disp` 대신 세미콜론 없는 대입으로 값을 보입니다. 소문제 주석은 맨 위에 둡니다. `if exist/isfolder/isempty`, `try`, `error` 같은 방어 코드는 첫 답에서만 한 번 다시 쓰게 합니다(두 번째 답은 다른 검사를 통과하면 채택).
- 속도: 단축키를 누르는 순간 활성 파일·폴더 구조를 미리 읽기 시작하므로(처음 약 0.2 s, 이후 캐시) 선택 복사가 끝난 뒤 추가 지연은 수 ms입니다. 문맥은 입력 예산을 넘으면 압축본(대입문만), 그래도 넘으면 생략합니다(`script_context_chars`, 기본 2200자).

```powershell
.\.venv\Scripts\python.exe -m matlab_agent solve --file sel.txt --script ..\week2_1TransferLearning1_template.m
```

### 2026-10-17 업데이트: 강의 DB + n-gram 추측 디코딩 (`2026-10-17-course-ngram1`)

아래는 당시 기능 이력입니다. 현재 운영 설정에서는 강의 답안 검색과 답안 유래 규칙을 사용하지 않습니다.

자세한 측정과 한계는 [강의·가속 보고](reports/course_acceleration_report.md)에 있습니다.

- **기본 백엔드 `llamacpp`**: Ollama에 들어 있는 `llama-server.exe`를 같은 GGUF로 직접 실행합니다(127.0.0.1:11436, `--offline`). Ollama가 넘기지 않는 n-gram 추측 디코딩(`ngram-simple,ngram-mod`)을 켭니다. 당시 편집 요청의 생성 시간은 6.0 → 3.3 s, 캐시 재사용은 0.8 s였습니다. 현재는 대기 메모리 절약을 위해 매 요청 후 모델 서버를 종료하므로 캐시 재사용 수치는 적용되지 않습니다. 트레이 설정에서 Ollama로 되돌릴 수 있습니다.
- **정적 분석 고속화**: MATLAB `-batch checkcode` 기동(6–12 s) 대신 같은 엔진의 `mlint.exe`를 직접 호출합니다(약 0.85 s). 없으면 기존 경로를 씁니다.
- **강의 자료 통합 DB** `knowledge/course/course.sqlite3`: `인공지능` 폴더의 과제·시험 템플릿, 제출 답안, 족보 풀이, 녹음 전사, 정리본 PDF, MAT 변수 정보, 이미지 클래스 폴더를 과제 단위 task와 온톨로지 관계로 저장합니다. 선택한 섹션을 같은 과제의 task에 맞춘 뒤, 앞 섹션이 만든 변수 이름, 템플릿이 요구하는 이름(예: `imageDS`), 데이터셋 정보, 관련 R2026a 구문을 근거로 넣습니다.
- **코딩 에이전트 규칙**: 작성형/편집형을 구분하고, 수업 풀이에서 추출한 관례(`trainnet` + `"crossentropy"`, `minibatchpredict` + `scores2label` 등)를 고정 프롬프트에 넣습니다. 수업에서 안 쓰는 구형 API를 금지하고, 자주 나오는 API 오용을 검사·자동 교정합니다.
- 25문항 평가(풀이 숨김): 검사 통과 0.76 → 0.92, 수업 API 재현율 0.41 → 0.77, 앞 섹션 변수 사용 0.20 → 0.80, 문항 중앙값 5.2 s. 생성 코드는 실행하지 않은 정적 지표입니다.

```powershell
.\.venv\Scripts\python.exe -m matlab_agent.course build                 # 강의 DB 재구축(자료 추가 후)
.\.venv\Scripts\python.exe -m matlab_agent.course query "3.2. Augment data ..."  # 검색 근거 확인
.\.venv\Scripts\python.exe scripts\course_eval.py --conditions course_llama_ngram_simple_mod
.\.venv\Scripts\python.exe scripts\spec_bench.py                         # 추측 디코딩 방식 비교
.\.venv\Scripts\python.exe training\course_sft.py                        # 학습 데이터 내보내기
```

새 자료는 `인공지능` 폴더에 넣고 `course build`를 다시 실행하면 됩니다. 아래 이전 섹션의 `ingest`/`index.json` 경로는 강의 DB가 없을 때만 쓰입니다.

### 로컬 전용 실행과 추론 가속

`2026-10-16-offline-fast1`에서 외부 크롤러·문서 수집기·모델 및 런타임 다운로드 스크립트를 제거했습니다. 설치된 R2026a 도움말 DB, 수업 자료, `.runtime`의 모델과 토크나이저만 사용합니다. 앱의 Python 네트워크 연결은 loopback으로 제한하고, Ollama 클라우드 기능과 Hugging Face 온라인 조회·텔레메트리를 끕니다. 모델이 없으면 오류를 표시하며 다운로드하거나 외부 모델로 전환하지 않습니다. DB의 공식 문서 URL은 출처 식별자이며 접속하지 않습니다. 이는 앱 설정이며 PC 전체의 네트워크를 차단하는 OS 방화벽 설정은 아닙니다.

기본 추론은 로컬 Qwen3 4B **Q4_K_M** 모델입니다. Flash Attention과 **q8_0 KV 캐시**, 8192토큰 문맥, 동시 요청 1개를 사용합니다. 현재는 `keep_alive: 0`으로 매번 모델을 해제합니다. LoRA 추론·학습 전에도 기본 모델을 먼저 해제합니다.

MATLAB `checkcode` 검사에 통과한 결과는 동일 코드·동일 MATLAB 실행 파일/버전인 경우에만 메모리에서 재사용합니다(최대 32개). 새 코드는 계속 검사하고, 실패한 검사는 캐시하지 않습니다. 생성 답안을 재사용하는 캐시는 아니며 요청마다 추론합니다. 모델 출력에서 설명을 줄이고 클립보드에는 코드만 기록합니다. GPU 검사에서는 이 앱이 올린 모델의 VRAM만 재사용 가능 메모리로 계산합니다. 사용률과 최소 여유 메모리 검사는 유지합니다.

실측은 `reports/acceleration_final.json`, 변경 전 측정은 `reports/acceleration_before.json`에 있습니다. 첫 요청과 모델·검사 캐시가 있는 반복 요청을 구분해야 합니다. 정적 분석은 실행 검증이나 정답 보증이 아닙니다.

현재 단축키는 사용자 요청에 따라 **Ctrl+Q**입니다. 트레이 설정에서 이전 Ctrl+Alt+Shift+M도 선택할 수 있습니다. Ctrl+Alt+M은 다른 앱과 Windows 등록 충돌이 있었고, 앞서 사용한 Alt+M은 [MATLAB R2026a 공식 문서](https://www.mathworks.com/help/releases/R2026a/matlab/matlab_env/change-the-desktop-layout.html)의 MATLAB Home 열기 단축키와 겹칩니다.

### R2026a 문서 DB — 설치된 MATLAB 도움말 사용

`C:\Program Files\MATLAB\R2026a\help\docCatalog\referenceapi`는 MATLAB `help` 명령이 사용하는 구조화된 로컬 참조 자료입니다. `docset.json`과 각 JSON의 `docVersion`을 확인하고 **136개 파일 전체**를 `knowledge/r2026a/documentation.sqlite3`와 `documents.csv`에 반입했습니다. 언어별 항목을 포함해 참조 항목 40,681개, 구문 72,877개, 입출력·옵션 정보 284,106개를 보유합니다. 전체 관계는 535,783개입니다. 기존 함수 카탈로그 21,364개도 유지합니다.

현재 앱은 로컬 도움말의 구문·인수 정보와 현재 스크립트를 사용합니다. 다른 수업 자료 검색은 별도 실험 설정에서만 사용할 수 있습니다. 일반 `zeros`나 `fft`를 검색했을 때 별도 클래스의 동명 메서드가 먼저 나오지 않도록 MATLAB 기본 함수를 우선하며, `gpuArray` 등 타입을 명시하면 해당 메서드를 찾습니다. 한국어 질의에는 한국어 자료를 우선합니다. 함수 카탈로그 요약과 실제 도움말을 구분하고, 예제 링크를 예제 코드로 취급하지 않습니다. 사용자 클립보드에는 검사한 MATLAB 코드만 출력합니다.

웹 크롤링이나 문서 ISO 다운로드 없이 설치된 도움말을 주 자료로 사용합니다. `import_report.json`의 상태는 `local_reference`입니다. `full_document_pages: 0`은 HTML 전체 본문이 없다는 뜻이며, 도움말이 없다는 뜻이 아닙니다. 예제 참조 57,881개는 제목·링크이며 전체 튜토리얼이나 예제 본문은 아닙니다. 빠진 상세 설명이 필요할 때만 전체 문서를 추가하면 됩니다. 이전 `reports/r2026a_feasibility.json`은 이 구조화 자료를 발견하기 전의 조사 기록이며, 현 상태는 `reports/local_help_report.json`을 참고하세요.

아래 명령은 현재 설치 폴더에서 DB를 재구축합니다. 원본은 읽기만 하고 DB는 임시 파일로 검증한 뒤 교체합니다. 잘못된 릴리스는 거부합니다.

```powershell
.\.venv\Scripts\python.exe -m training.r2026a_corpus --docroot 'C:\Program Files\MATLAB\R2026a\help'
.\.venv\Scripts\python.exe -m matlab_agent.document_store 'imageDatastore'
```

현재 LoRA는 이전의 소규모 실험 어댑터입니다. 이번 가속 작업에서 새 모델을 학습하지는 않았습니다. `Train MATLAB QLoRA.cmd`는 이제 로컬 도움말 반입을 기본 동작으로 하며, `--stage prepare`와 `--stage train`으로 검증 문답 구성과 학습을 별도로 실행합니다. 사용법은 [학습 안내](training/README_KO.md)에 있습니다. 원문이나 예제 링크를 그대로 정답 코드로 학습시키지 않습니다.

### 단축키 / ERROR 점검

`2026-10-16-gpu-idle1`에서 MATLAB의 GPU 연결만으로 `gpu_busy`가 발생하던 문제를 수정했습니다. GPU 사용률과 메모리를 0.5초 간격으로 확인하고, 연속 3회 사용률 10% 이하·여유 VRAM 4608 MiB 이상일 때만 추론을 시작합니다. 창 표시 등에 따른 순간적인 사용률 상승은 최대 3초 동안 안정화를 기다립니다. 다른 Python GPU 작업과 앱/CLI/QLoRA 학습 간 동시 실행은 계속 차단합니다. 학습은 MATLAB GPU 세션이 있으면 보류합니다. 이는 시작 시 자원 검사이며, 추론 도중 다른 프로그램이 GPU 학습을 시작하는 것까지 막지는 못합니다.

짧게 로딩한 뒤 이전 코드가 계속 붙여넣어졌던 원인은 새 생성 실패 후 기존 클립보드가 보존되었기 때문입니다. 이제 실패 알림에 **새 답안이 생성되지 않음·클립보드 보존·실제 오류 사유**를 함께 표시합니다. 새 요청을 시작하면 메모리의 ‘최근 답안’도 비워 과거 요청의 코드를 새 답안으로 가져오지 않도록 했습니다. **READY 알림이 난 후에** 붙여넣으세요. 선택 원문과 생성 코드는 여전히 운영 로그에 저장하지 않습니다.

실험용 QLoRA 백엔드에는 `lora_repair_with_base: true`를 적용했습니다. 현재 기본 백엔드는 GGUF를 사용하는 `llamacpp`입니다. QLoRA를 별도로 선택한 상태에서 JSON/코드 검증이 실패하면 두 번째이자 마지막 생성은 로컬 기본 모델로 교정합니다. QLoRA 프로세스 종료 후 GPU 자원을 다시 검사하므로 두 모델을 동시에 올리지 않습니다. 교정 중 표시와 완료 알림에서 기본 모델 사용 여부를 알 수 있습니다. 설정을 false로 바꾸면 QLoRA 자체 재시도만 사용합니다. GPU 부족·타임아웃 등의 실행 오류는 다른 모델로 무작정 재시도하지 않습니다.

`copy_unconfirmed`는 단축키는 수신했지만 MATLAB의 새 복사 결과를 받지 못했다는 뜻입니다. 이때는 모델을 호출하지 않습니다. 설정 창을 닫고 Editor/Live Editor **본문의 텍스트**를 다시 선택한 뒤 시도하세요. 직접 Ctrl+C가 되는지도 확인합니다.

2026-10-16 수정본(`2026-10-16-hotkey4`)은 Ctrl+C에 물리 키 스캔 코드를 제공하고, modifier 해제 후 150ms 대기·80ms 키 누름·5초 복사 응답 시간을 적용합니다. Windows 메뉴 활성 상태를 감지하면 선택을 지울 수 있는 Esc를 자동 전송하지 않고 `menu_active`로 안내합니다. 이 경우 메뉴를 닫고 본문을 다시 선택하세요. 다른 앱과 충돌하는 단축키로 변경하면 기존 단축키로 복원합니다.

자동 복사 응답이 없으면 **직접 Ctrl+C 안내 후 20초 더 기다립니다.** MATLAB 선택을 유지한 채 Ctrl+C를 누르면 그때 발생한 새 복사만 수집합니다. 이전 클립보드를 그대로 문제로 사용하지 않습니다. 복사가 끝나기 전에 알림·상태 창·다른 앱을 클릭하면 `focus_changed`로 중단합니다. Ctrl+Q 직후 키를 모두 놓고 직접 Ctrl+C를 눌러도 됩니다. 이 호환 경로는 단위 테스트가 통과했으며, 실제 MATLAB 연동 결과는 별도 확인이 필요합니다.

트레이 → **상태 보기**에서 단축키 등록 여부·최근 수신 시각·원인·버전을 볼 수 있습니다. 알림을 클릭해도 상태가 열립니다. `logs/app.log`는 시작/등록/수신/복사/오류 단계만 기록하며 문제 원문이나 생성 코드는 저장하지 않습니다. `.runtime/tray-status.json`에는 마지막 상태와 PID가 있으므로 종료된 프로세스의 옛 상태인지 함께 확인하세요. `Ctrl+Alt+M`은 이 PC에서 Windows 등록 충돌이 확인됐으므로 사용하지 않습니다.

## 바로 실행

`MATLAB_Agent` 폴더의 **`Start MATLAB Agent.vbs`**를 더블클릭하거나 **`dist/MATLABLocalAgentQLoRA/MATLABLocalAgentQLoRA.exe`**를 실행하세요. Windows 알림 영역에 M 아이콘이 나타납니다. 같은 앱을 두 번 실행하면 두 번째 인스턴스는 종료됩니다. Windows 로그인 시 자동 시작을 설정했습니다.

1. MATLAB R2026a를 엽니다. 새 문제지·답지는 해당 폴더에서 `setup_exam("week3")`처럼 과제의 family를 지정해 자료 폴더를 설정합니다. 기존 상위 `2026인공지능` 폴더에는 별도의 week2 연습용 `petImages/Lucy` 자료가 있습니다.
2. Live Editor에서 답을 쓸 회색 코드 영역(빈 줄도 가능) 위에 마우스를 놓습니다. 드래그는 필요 없습니다.
3. **Ctrl+Q**를 누르고 두 키를 모두 놓습니다.
   처리 중 **Ctrl+Q를 한 번 더 누르면 강제 중단**합니다. `CANCELLING`에서 실제 중단을 확인한 뒤 `CANCELLED`로 바뀌며, 그다음 Ctrl+Q로 새 요청을 시작할 수 있습니다. 중단 처리 중의 추가 입력은 새 요청을 만들지 않습니다.
4. READY 알림이 뜨면 해당 코드 영역에 직접 Ctrl+V로 붙여넣습니다. 코드가 이미 있으면 그 영역을 교체합니다. READY는 코드 준비 상태이며 정답 보증이 아닙니다.
5. 생성 중 다른 내용을 복사했다면 그 클립보드를 보존합니다. 트레이 → **최근 답안 복사**로 생성 코드를 가져오세요.

처리 중에는 **마우스 포인터 옆에 Windows 기본 로딩 커서 애니메이션**이 나타납니다. 설치된 Windows 커서 리소스를 사용하며 흰 배경과 단계별 색상 변경은 없습니다. 시스템 커서 설정을 변경하지 않고 투명 창에 표시하며 완료·오류·취소 시 사라집니다. 표시 위의 클릭은 아래 창으로 전달되며 입력 포커스를 바꾸지 않습니다. 앱이 여는 MATLAB 검사·모델·진단 하위 프로세스는 터미널 창을 숨겨 실행합니다.

2026-10-16 01:41 실제 사용 중인 MATLAB에서 Ctrl+Alt+Shift+M 수신 → 선택 346자 수집 → 검색/생성/검사 → READY 및 답안 클립보드 기록까지 로그로 확인했습니다. 약 37.1초가 걸렸고 수동 복사 대기는 없었습니다. 선택한 화면이 Live Editor인지 일반 Editor인지는 별도 확인하지 못했습니다. Windows Computer Use의 native pipe 연결 실패로 개발 에이전트가 직접 드래그한 시험은 아닙니다. [단축키 진단 보고](reports/hotkey_fix_report.md)를 참고하세요.

## 실행 명령

PowerShell에서 이 폴더를 열고 실행합니다. 전역 Python 대신 프로젝트 가상환경을 사용합니다.

```powershell
.\.venv\Scripts\matlab-agent.exe doctor
.\.venv\Scripts\matlab-agent.exe retrieve --file examples/lucy_problem.txt
.\.venv\Scripts\matlab-agent.exe solve --file examples/options_problem.txt
.\.venv\Scripts\matlab-agent.exe tray
```

서버만 시작하려면 `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/start-server.ps1`을 사용합니다. 서버 주소는 `http://127.0.0.1:11435`, 모델은 `matlab-qwen3-4b:q4km`입니다. `solve`는 JSON을 터미널에 출력하며 클립보드를 변경하지 않습니다. `--no-static`은 MATLAB 정적 분석을 생략합니다. `--mode none|text|graph`는 검색 조건을 선택합니다.

## 자료 추가

현재 운영 설정은 공식 문서만 사용합니다. 아래 수업 자료 반입/검색은 별도 실험 경로이며, 현재 Ctrl+Q 모델 입력에는 반입 자료를 넣지 않습니다.

현재 `1 Transfer Learning.pdf`와 `week2_1TransferLearning1_template.m`이 반입되어 있습니다. 이미지 1,356장은 LLM 입력에 넣지 않고 MATLAB 자료 검증에만 사용했습니다. 새 PDF/.m/.mlx/.txt/.md 자료는 `knowledge/inbox`에 넣고 다음처럼 **반입할 파일을 명시**합니다.

```powershell
.\.venv\Scripts\matlab-agent.exe ingest 'knowledge/inbox/새 자료.pdf' --allow-root knowledge/inbox --workflow legacy
```

현재 반입 명령은 인덱스를 재구축합니다. 기존 자료도 함께 유지하려면 반입 명령에 기존 파일을 모두 포함하세요. 임의 폴더나 PC 전체를 스캔하지 않습니다. `.mlx`는 압축 내부 XML을 읽기만 하며 원본을 고치지 않습니다. PDF 그림 속 코드는 누락될 수 있고 OCR은 아직 없습니다.

출처·해시·페이지·권한은 `knowledge/manifest.json`, 검색 조각은 `knowledge/index.json`, 검토한 관계는 `knowledge/approved_graph.json`에 있습니다. 자동 관계는 pending이며 승인 관계만 탐색에 사용합니다. 수업 자료의 학습·재배포 권한은 확인되지 않아 training_allowed는 false입니다.

## 동작과 설정

- 입력은 설치된 로컬 모델에만 전달합니다. 클라우드 모델과 loopback 이외 주소를 거부합니다. 다운로드·크롤링 경로는 제거했습니다.
- 파일 수정, 자동 붙여넣기, 생성 코드 자동 실행 기능은 없습니다. `scripts/verify_generated.py`는 이번 평가에서 사람이 검토한 정확히 두 코드 패턴만 허용하는 별도 시험 도구입니다.
- `config.json`: num_ctx=8192, num_predict=1024, temperature=0, keep_alive=0. 코드 응답의 변동을 줄이는 설정이며 문제를 조용히 자르지 않고 초과하면 안내합니다.
- 기본적으로 원문·답안을 로그에 저장하지 않습니다. 정적 분석에는 임시 `.m` 파일이 필요하며 분석 종료 후 삭제합니다. `reports/model_benchmark*.json`은 명시적으로 실행한 평가 산출물이라 문제 답안이 들어 있습니다.
- Windows 클립보드 기록·기기 간 동기화는 앱 설정과 별개입니다. 이 앱이 해당 OS 설정을 변경하지 않습니다.
- 취소는 QLoRA 요청 전용 프로세스와 자식 프로세스를 강제 종료합니다. 기본 모델은 요청 연결을 끊고, 이 작업 폴더의 PID·실행 경로·loopback 포트로 확인한 전용 Ollama 서버의 runner만 종료합니다. 서버는 유지되어 다음 요청에서 모델을 다시 로드합니다. MATLAB 정적 검사 중에는 해당 요청이 만든 검사 프로세스만 종료하며, 사용자가 열어 둔 MATLAB 창은 건드리지 않습니다. 종료 확인에 실패하면 성공으로 표시하지 않습니다. 취소된 답안은 복사하지 않으며, 중단 확인 전에는 새 요청을 받지 않습니다.
- 전면 창은 제목이 아니라 설정한 MATLAB 실행 파일/자식 프로세스 관계로 확인합니다. 다른 릴리스의 MATLAB을 쓰면 `config.json`의 경로를 명시적으로 변경한 뒤 doctor를 실행하세요. 최신 릴리스로 임의 전환하지 않습니다.
- 트레이가 만든 추론 작업과 하위 모델 서버는 매 요청 완료·오류·취소 시 종료됩니다. 다른 앱의 GPU 작업은 종료하지 않습니다.

## 확인된 범위와 한계

실제 결과는 [최종 보고](reports/final_report.md), [환경](reports/environment_report.md), [호환표](reports/compatibility_matrix.md), [코드 검토](reports/code_audit.md)를 참고하세요.

이전 실험에서 MATLAB 문서 기반 **QLoRA 학습을 실제 실행했습니다**. 별도 CUDA 환경에서 Qwen3-4B 원본과 토크나이저, NF4 4bit 양자화와 LoRA를 사용했습니다. 당시 결과는 [파인튜닝 보고](reports/finetuning_report.md)에 보존했습니다. 현재 파이프라인은 설치된 도움말과 자체 작성한 검증 문답만 사용합니다. [학습 안내](training/README_KO.md)의 오프라인 명령으로 실행할 수 있습니다.

업데이트된 앱을 재시작하면 트레이 설정에서 **MATLAB 문서 QLoRA + 검색 (실험)**을 선택할 수 있습니다. 소스 실행은 `Start MATLAB Agent.vbs`, 새 패키지는 `dist/MATLABLocalAgentQLoRA/MATLABLocalAgentQLoRA.exe`입니다. 이전 EXE는 기본 모델용 버전으로 보존했습니다. 실행 중인 기존 트레이를 종료한 뒤 새 버전을 실행하세요. 기본 모델로 돌아가려면 설정에서 **기본 모델 + 검색**을 선택합니다. 작은 학습 시험이므로 MATLAB 전체 코딩 성능 향상을 보장하지 않습니다.

정규식 검사는 완전한 MATLAB 파서나 보안 샌드박스가 아닙니다. 임의 과제의 모든 자연어 제약을 보장하지 않습니다. 모델 초안의 `augmentedImageDatastore(227,227,...)` 오류를 발견했고 검사/1회 재생성으로 고쳤습니다. 이 작은 시험으로 모델 전반의 정답률이나 온톨로지의 성능 개선을 주장하지 않습니다.

## 개발 및 재설치

`requirements.lock.txt`는 이번에 설치한 개발 환경의 버전 목록입니다. 최소 앱 의존성은 `pyproject.toml`에 있습니다. 다운로드 없이 현재 폴더에서 실행할 수 있습니다. 다른 PC에서는 Python 3.11 이상과 해당 MATLAB을 별도로 준비해야 합니다.

```powershell
# 이 PC에 이미 준비된 로컬 환경 사용
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/start-server.ps1
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe scripts/offline_test.py
```

의존성·모델·런타임이 없는 다른 PC에서는 필요한 파일을 별도로 오프라인 반입해야 합니다. 자동 설치나 다운로드 명령은 제공하지 않습니다. 단축키 테스트는 실행 중인 트레이를 종료한 상태에서 수행합니다.

모델·런타임은 `.runtime`에 있습니다. EXE 패키지는 현재 작업 폴더의 설정·모델·자료를 사용하며, `dist/MATLABLocalAgentQLoRA/workspace_root.txt`에 그 위치가 기록되어 있습니다. EXE 하나만 다른 곳으로 옮기면 완전한 설치본이 되지 않습니다. 디렉터리를 옮긴 경우 경로를 갱신해야 합니다. 서명된 설치 프로그램/MSIX는 만들지 않았습니다.
