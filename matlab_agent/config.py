from pathlib import Path
import json, os, sys
from .offline import enable_offline
enable_offline()

_default=Path(sys.executable).parent if getattr(sys,'frozen',False) else Path(__file__).resolve().parents[1]
if getattr(sys,'frozen',False) and (_default/'workspace_root.txt').exists():_default=Path((_default/'workspace_root.txt').read_text(encoding='utf-8').strip())
ROOT = Path(os.environ.get('MATLAB_AGENT_ROOT', _default)).resolve()
# 수업 자료(petImages, harper.jpg, week2 교안 등)가 있는 폴더 = MATLAB 현재 폴더로 쓰는 곳.
# 에이전트를 하위 폴더로 옮긴 구조에서는 상위 폴더, 예전 단일 폴더 구조에서는 ROOT 자신.
COURSE_DIR = ROOT.parent if (ROOT.parent/'petImages').is_dir() and not (ROOT/'petImages').is_dir() else ROOT

def load_config(path=None):
    path=Path(path or ROOT/'config.json')
    cfg=json.loads(path.read_text(encoding='utf-8-sig'))
    cfg.setdefault('input_mode','pointer')
    if cfg['input_mode'] not in ('pointer','selection'):
        raise ValueError('input_mode는 pointer 또는 selection입니다.')
    if cfg.get('persist_content'):
        raise ValueError('이 버전은 원문/답안 자동 디스크 기록을 지원하지 않습니다.')
    if not 1024 <= cfg['num_ctx'] <= 16384:
        raise ValueError('num_ctx 범위: 1024..16384')
    if cfg.get('inference_backend','ollama') not in ('ollama','llamacpp','lora'):
        raise ValueError('inference_backend는 ollama, llamacpp 또는 lora입니다.')
    if cfg.get('inference_backend')=='llamacpp' and not cfg.get('llama_model_path'):
        raise ValueError('llamacpp 백엔드에는 llama_model_path(.runtime/models/blobs의 GGUF)가 필요합니다.')
    if not isinstance(cfg.get('keep_alive',0),(int,float)) or not 0<=cfg.get('keep_alive',0)<=120:
        raise ValueError('keep_alive는 0~120초만 허용됩니다.')
    return cfg

def read_json(path, default):
    return json.loads(Path(path).read_text(encoding='utf-8-sig')) if Path(path).exists() else default
