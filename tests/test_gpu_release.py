import json
import threading
from types import SimpleNamespace

import pytest

from matlab_agent import gpu_release as release, resources
from matlab_agent.errors import LocalError


def test_sufficient_memory_does_not_attach(monkeypatch):
    monkeypatch.setattr(resources, 'check_gpu', lambda *a: None)
    monkeypatch.setattr(release, 'matlab_pids', lambda *a: pytest.fail('Unexpected attachment'))
    release.prepare_gpu({}, 123)


def setup_low_memory(monkeypatch, tmp_path, result=None, utilization=0):
    (tmp_path / '.runtime').mkdir()
    monkeypatch.setattr(release, 'ROOT', tmp_path)
    count = []
    def check(*args):
        count.append(1)
        if len(count) == 1:
            raise LocalError('gpu_memory_low', 'Low memory')
    monkeypatch.setattr(resources, 'check_gpu', check)
    monkeypatch.setattr(resources, 'gpu_query', lambda *a, **k: [['3800', str(utilization)]])
    monkeypatch.setattr(release.time, 'sleep', lambda *a: None)
    monkeypatch.setattr(release, 'matlab_pids', lambda *a: [111, 222])
    monkeypatch.setattr(release.subprocess, 'Popen', lambda *a, **k: SimpleNamespace())
    payloads = []
    def communicate(proc, data, **kwargs):
        payload = json.loads(data)
        payloads.append(payload)
        assert release.Path(payload['ticket']).is_file()
        return json.dumps(result or {'status': 'released'}).encode(), b''
    monkeypatch.setattr(release, 'communicate', communicate)
    return count, payloads


def test_low_idle_memory_releases_then_rechecks(monkeypatch, tmp_path):
    count, payloads = setup_low_memory(monkeypatch, tmp_path)
    release.prepare_gpu({'matlab_exe': 'matlab.exe'}, 123)
    assert len(count) == 2
    assert payloads[0]['pids'] == [111, 222]
    assert not release.Path(payloads[0]['ticket']).exists()


def test_training_utilization_never_releases(monkeypatch, tmp_path):
    _, payloads = setup_low_memory(monkeypatch, tmp_path, utilization=75)
    with pytest.raises(LocalError, match='GPU') as error:
        release.prepare_gpu({'matlab_exe': 'matlab.exe'}, 123)
    assert error.value.kind == 'gpu_busy'
    assert not payloads


def test_cancelled_request_never_attaches(monkeypatch, tmp_path):
    _, payloads = setup_low_memory(monkeypatch, tmp_path)
    cancel = threading.Event()
    cancel.set()
    with pytest.raises(LocalError) as error:
        release.prepare_gpu({'matlab_exe': 'matlab.exe'}, 123, cancel)
    assert error.value.kind == 'cancelled'
    assert not payloads


def test_failed_release_preserves_error_when_memory_still_low(monkeypatch, tmp_path):
    _, payloads = setup_low_memory(monkeypatch, tmp_path, {'status': 'blocked', 'reason': 'wrong_session'})
    def low(*args):
        raise LocalError('gpu_memory_low', 'Low memory')
    monkeypatch.setattr(resources, 'check_gpu', low)
    with pytest.raises(LocalError) as error:
        release.prepare_gpu({'matlab_exe': 'matlab.exe'}, 123)
    assert error.value.kind == 'matlab_release_wrong_session'
    assert not release.Path(payloads[0]['ticket']).exists()
