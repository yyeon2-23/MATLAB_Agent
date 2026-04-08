import io
import json
import logging

from matlab_agent import diagnostics


def test_exception_log_excludes_message_and_frame_locals(monkeypatch):
    stream=io.StringIO()
    logger=logging.Logger('privacy_test')
    logger.addHandler(logging.StreamHandler(stream))
    monkeypatch.setattr(diagnostics,'log',logger)
    selection='PRIVATE_SELECTED_CODE'
    try:
        raise ValueError(selection)
    except ValueError as exc:
        assert diagnostics.exception('test',exc)=='ValueError'
    text=stream.getvalue()
    assert selection not in text
    assert 'ValueError' in text and 'test_runtime_diagnostics.py:' in text


def test_status_is_atomic_and_smoke_keeps_live_status(tmp_path,monkeypatch):
    monkeypatch.setattr(diagnostics,'ROOT',tmp_path)
    (tmp_path/'.runtime').mkdir()
    diagnostics.write_status({'state':'IDLE','pid':123})
    diagnostics.write_status({'state':'STOPPED','pid':456},smoke=True)
    assert json.loads((tmp_path/'.runtime/tray-status.json').read_text())=={'state':'IDLE','pid':123}
    assert not list((tmp_path/'.runtime').glob('*.tmp'))
