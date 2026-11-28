# MATLAB 로컬 코딩 도우미

MATLAB Live Editor의 코드 영역에 마우스를 올리고 **Ctrl+Q**를 누르면, 지금 열린 스크립트와 작업공간, 설치된 R2026a 공식 도움말을 근거로 그 영역에 들어갈 코드를 만들어 클립보드에 넣어 주는 Windows 로컬 코딩 도우미입니다. 모든 추론은 내 PC의 로컬 모델로 처리하며 문제 내용을 외부 LLM으로 보내지 않습니다.

| 항목 | 내용 |
|---|---|
| 형태 | Windows 트레이 앱 (전역 단축키 Ctrl+Q) |
| 대상 | MATLAB R2026a Live Editor (`.mlx`, 라이브 스크립트 형식 `.m`) |
| 추론 | 로컬 Qwen3-4B Thinking (GGUF Q5_K_M), llama.cpp 직접 실행 |
| 근거 자료 | 설치된 R2026a 도움말을 SQLite로 구성한 문서 DB, 현재 스크립트, 작업공간 변수 정보 |
| 외부 통신 | 없음 (loopback 주소만 허용, 다운로드·크롤링 경로 제거) |

## 사용 흐름

1. Live Editor에서 답을 쓸 회색 코드 영역(빈 줄도 가능) 위에 마우스를 올립니다. 드래그나 클릭은 필요 없습니다.
2. **Ctrl+Q**를 누릅니다. 처리하는 동안 포인터 옆에 로딩 커서가 표시됩니다.
3. **READY** 알림이 뜨면 해당 영역에 직접 **Ctrl+V**로 붙여넣습니다.
4. 처리 중에 Ctrl+Q를 한 번 더 누르면 요청을 중단합니다.

생성한 코드는 자동으로 실행하거나 붙여넣지 않습니다. 생성 중에 사용자가 다른 내용을 복사하면 그 클립보드를 그대로 두고, 새 답안은 트레이의 **최근 답안 복사**로 가져올 수 있습니다.

## 동작 구조

```mermaid
flowchart LR
    A["Ctrl+Q<br/>포인터 위치"] --> B["문맥 수집<br/>UI Automation으로<br/>Live Editor 전체 읽기"]
    B --> C["MATLAB 세션 확인<br/>창 PID ↔ Engine 세션<br/>변수 이름·형식·크기"]
    C --> D["로컬 검색<br/>R2026a 도움말 DB<br/>함수·구문·인수"]
    D --> E["로컬 추론<br/>Qwen3-4B · llama.cpp"]
    E --> F{"코드 검증<br/>출력 이름·API 규칙<br/>mlint 정적 분석"}
    F -- 실패 --> E
    F -- 통과 --> G["클립보드<br/>READY 알림"]
```

- **문맥 수집**: Windows UI Automation으로 Live Editor의 전체 문제와 포인터가 가리키는 코드 영역을 읽습니다. 저장하지 않은 편집 내용도 반영합니다. 파일별로 문제 구조와 앞서 만든 답을 메모리에 기억하고, 앱을 종료하면 사라집니다.
- **MATLAB 연동**: 현재 창의 MATLAB 프로세스 PID와 이름이 지정된 Engine 세션을 대조해 그 세션에만 연결합니다. 활성 파일, 현재 폴더, 변수의 이름·형식·크기만 확인하며 변수 값은 읽거나 저장하지 않습니다.
- **검색**: 설치된 R2026a 도움말 136개 파일에서 참조 항목 40,681개, 구문 72,877개, 입출력·옵션 정보 284,106개를 SQLite FTS로 구성했습니다. 텍스트 검색과 명시적 관계 탐색을 함께 사용합니다.
- **검증과 재생성**: 문제에 적힌 결과 변수 이름, 테이블 열 이름, API 사용 규칙을 검사하고, MATLAB `mlint`로 정적 분석합니다. 실패하면 진단 내용을 담아 정해진 횟수 안에서 다시 생성합니다.
- **자원 관리**: 요청마다 별도 작업 프로세스에서 추론하고, 완료·오류·취소 뒤에는 모델 서버를 종료해 RAM과 VRAM을 돌려줍니다. 대기 중에는 트레이와 단축키 수신만 유지합니다.

## 검증 결과

이전 빌드(`2026-10-21-native-loading1`)를 같은 채점기로 측정한 값입니다. 올바른 앞 코드를 준 상태에서 코드 영역 하나씩 채점한 결과이며, 스크립트 전체를 혼자 푼 성공률은 아닙니다.

| 항목 | 결과 |
|---|---|
| 최초 요청 통과 | 92 / 117 |
| 실행 오류 피드백 후 누적 통과 | 103 / 117 |
| 보완 전에 고정한 새 변형 시험 | 15 / 24 |
| 공개 회귀 시험 합계 | 35 / 58 |
| 자동 테스트 | 327개 통과 |
| 대기 메모리 | 67.1 MiB |

## 학습 실험 (QLoRA)

자체 작성하고 MATLAB으로 검증한 문답으로 NF4 4bit QLoRA를 소규모로 학습했습니다(rank 8, alpha 16, BF16, completion-only). 일부 과제에서 성능이 오히려 떨어져서 실험 어댑터로만 보존하고, 현재 운영 모델에는 적용하지 않았습니다. 학습 파이프라인은 [`training/`](training/README_KO.md)에 있습니다.

## 기술 스택

- **앱**: Python 3.11, PySide6, Windows API·UI Automation (comtypes), psutil, PyInstaller
- **MATLAB**: MATLAB R2026a, MATLAB Engine API for Python, mlint·checkcode
- **검색**: SQLite FTS, R2026a 로컬 도움말(`help/docCatalog/referenceapi`)
- **추론**: llama.cpp `llama-server`, GGUF, Qwen3-4B (q8_0 KV 캐시, Flash Attention)
- **학습 실험**: PyTorch, PEFT, bitsandbytes
- **테스트**: pytest, MATLAB 실행 기반 채점 스크립트

## 저장소 구성

| 경로 | 내용 |
|---|---|
| [`matlab_agent/`](matlab_agent/) | 트레이 앱, 단축키, 문맥 수집, MATLAB 세션 연결, 검색, 추론, 검증 |
| [`training/`](training/) | R2026a 도움말 반입, 학습 데이터 구성, QLoRA 학습 |
| [`evaluation/`](evaluation/) | MATLAB 실행 채점, 변형(holdout) 시험, 보고서 생성 |
| [`scripts/`](scripts/) | 진단, 벤치마크, 스모크 테스트, 빌드 스크립트 |
| [`tests/`](tests/) | pytest 단위 테스트 |
| [`knowledge/`](knowledge/) | 문서 반입 보고서, 네트워크 구조 정보, 승인된 관계 그래프 |

## 실행 방법

필요 환경: Windows, MATLAB R2026a와 라이선스, Python 3.11 이상, NVIDIA GPU(CUDA)

```powershell
# 1. 가상환경과 앱 설치
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .

# 2. 설치된 R2026a 도움말로 문서 DB 만들기 (원본은 읽기만 합니다)
.\.venv\Scripts\python.exe -m training.r2026a_corpus --docroot 'C:\Program Files\MATLAB\R2026a\help'

# 3. 환경 점검과 실행
.\.venv\Scripts\matlab-agent.exe doctor
.\.venv\Scripts\matlab-agent.exe tray
```

로컬 모델(GGUF)과 llama.cpp 런타임은 `.runtime/`에 직접 준비해야 합니다. 앱은 모델을 자동으로 내려받지 않습니다. 모델 경로와 추론 설정은 [`config.json`](config.json)에서 바꿀 수 있습니다.

```powershell
# 터미널에서 한 문제만 풀어 보기 (클립보드는 바꾸지 않음)
.\.venv\Scripts\matlab-agent.exe solve --file examples/options_problem.txt

# 테스트
.\.venv\Scripts\python.exe -m pytest -q
```

## 저장소에 포함하지 않은 것

| 항목 | 이유 | 다시 만드는 방법 |
|---|---|---|
| R2026a 문서 DB (`documentation.sqlite3` 826MB, `documents.csv` 231MB) | GitHub 파일 크기 제한, MathWorks 문서 | 위 2번 명령으로 설치된 MATLAB에서 생성 |
| 모델 가중치·런타임 (`.runtime/`) | 용량 | 로컬에 직접 준비 |
| 수업 자료에서 만든 데이터 (`knowledge/course/` 등) | 저작권·개인정보 | 공개하지 않음 |

## 한계

- 정규식 기반 검사는 완전한 MATLAB 파서나 보안 샌드박스가 아닙니다. READY는 코드가 준비되었다는 뜻이며 정답을 보증하지 않습니다.
- 실행 파일 하나만 복사해서 쓰는 휴대용 앱이 아닙니다. 모델, 문서 DB, 설정이 있는 작업 폴더가 함께 필요합니다.
- 추론에는 NVIDIA GPU가, MATLAB 연동에는 설치된 MATLAB과 유효한 라이선스가 필요합니다.

## 문서

- [상세 개발 기록](README_KO.md): 버전별 변경 내역, 측정값, 설정 설명. 일부 보고서 파일은 저장소에 포함되지 않았습니다.
- [구현 설계](PROJECT_DESIGN_KO.md): 요청 흐름, 모듈 구성, 검색과 온톨로지
- [학습 안내](training/README_KO.md): 로컬 도움말 반입과 QLoRA 실행 방법
