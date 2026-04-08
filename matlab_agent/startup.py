"""콘솔 없는 실행에서도 시작 실패를 확인할 수 있는 공통 진입점."""
import ctypes

from .config import ROOT, load_config
from .diagnostics import event, exception, setup_logging


def launch(config_path=None):
    setup_logging()
    try:
        cfg=load_config(config_path)
        from .tray import run
        return run(cfg)
    except Exception as exc:
        kind=exception('startup',exc)
        ctypes.windll.user32.MessageBoxW(None,
            f'앱을 시작하지 못했습니다 ({kind}).\nlogs/app.log에서 오류 위치를 확인하세요.',
            'MATLAB 도우미 시작 오류',0x10)
        return 1
