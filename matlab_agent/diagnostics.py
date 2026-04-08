"""동작 메타데이터만 기록. 문제/코드/예외 메시지/로컬 변수는 기록하지 않는다."""
import json
import logging
import os
import re
from datetime import datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path

from .config import ROOT

BUILD = '2026-10-21-current-workspace1'
log = logging.getLogger('matlab_agent.runtime')


def timestamp():
    return datetime.now().astimezone().isoformat(timespec='seconds')


def setup_logging():
    (ROOT / 'logs').mkdir(exist_ok=True)
    (ROOT / '.runtime').mkdir(exist_ok=True)
    if not log.handlers:
        handler = RotatingFileHandler(ROOT / 'logs/app.log', maxBytes=1_000_000,
                                      backupCount=2, encoding='utf-8')
        handler.setFormatter(logging.Formatter('%(asctime)s %(levelname)s %(message)s'))
        log.addHandler(handler)
    log.setLevel(logging.INFO)
    log.propagate = False


def event(name, **fields):
    log.info('%s %s', name, json.dumps(fields, ensure_ascii=False, sort_keys=True))


def exception(stage, exc):
    # str(exc) / traceback.format_exc() may contain selected text or model output.
    frames = []
    tb = exc.__traceback__
    while tb:
        frames.append(f'{Path(tb.tb_frame.f_code.co_filename).name}:{tb.tb_lineno}')
        tb = tb.tb_next
    kind = re.sub('[^a-zA-Z0-9_]', '', str(getattr(exc, 'kind', type(exc).__name__)))[:60]
    event('exception', stage=stage, kind=kind, frames=frames)
    return kind


def write_status(status, smoke=False):
    path = ROOT / '.runtime' / ('tray-status-smoke.json' if smoke else 'tray-status.json')
    tmp = path.with_suffix(f'.{os.getpid()}.tmp')
    try:
        tmp.write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding='utf-8')
        tmp.replace(path)
    except OSError as exc:
        exception('status_write', exc)

