import json
import os
import subprocess
import sys
import threading
import time
from types import SimpleNamespace

import psutil
import pytest

from matlab_agent import request_worker as worker
from matlab_agent.config import ROOT, load_config
from matlab_agent.errors import LocalError
from matlab_agent.live_script import context_from_snapshot
from matlab_agent.script_context import ScriptMemory


def context(tmp_path):
    return context_from_snapshot({'path': str(tmp_path/'한글 문제.m'), 'target': 2,
        'rows': [['heading', '1. Assignment'], ['text', 'Set x to 1.'], ['code', '']]})


def test_memory_and_live_context_survive_json_transport(tmp_path):
    from dataclasses import asdict
    original = context(tmp_path); memory = ScriptMemory(); memory.prepare_live(original)
    memory.remember(original, original.problem(), 'x = 1;')
    encoded = json.dumps({'memory': worker.dump_memory(memory), 'context': asdict(original)}, default=str)
    data = json.loads(encoded); restored = ScriptMemory()
    worker.restore_memory(restored, data['memory']); ctx = worker.read_context(data['context'])
    assert restored.has_live(original.path) and restored.prepare_live(ctx)
    assert ctx.render() == original.render() and ctx.target.number == 1
    assert restored.entry(ctx.path)['answers'][0]['code'] == 'x = 1;'


def test_tray_import_does_not_load_inference_dependencies():
    code = 'import sys; import matlab_agent.tray; print([n for n in ("matlab_agent.agent","tokenizers","torch","matlab_agent.knowledge","matlab_agent.course") if n in sys.modules])'
    result = subprocess.run([sys.executable, '-c', code], cwd=ROOT, capture_output=True, text=True, timeout=15)
    assert result.returncode == 0 and result.stdout.strip() == '[]'


@pytest.mark.parametrize('fail', [False, True])
def test_worker_reclaims_child_on_success_and_error(monkeypatch, fail):
    import matlab_agent.agent
    children = []
    class Agent:
        def __init__(self, cfg): self.memory = ScriptMemory()
        def solve(self, *args, **kwargs):
            children.append(subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']))
            if fail: raise LocalError('fixture_error', 'fixture')
            return {'status': 'ready', 'code': 'x=1;'}
    monkeypatch.setattr(matlab_agent.agent, 'Agent', Agent)
    reply = worker.execute({'config': dict(load_config(), inference_backend='llamacpp'), 'problem': 'fixture'}, threading.Event(), lambda x: None)
    assert (reply.get('error') == 'fixture_error') if fail else reply['answer']['status'] == 'ready'
    assert children[0].wait(timeout=3) is not None


def test_process_transport_preserves_memory_and_progress(tmp_path, monkeypatch):
    # Exercise actual anonymous pipes and worker shutdown without loading a GPU.
    bootstrap = '''
import matlab_agent.agent as a
from matlab_agent.script_context import ScriptMemory
class Fake:
    def __init__(self, config): self.memory = ScriptMemory()
    def solve(self, problem, cancel, progress, script=None):
        reused = self.memory.prepare_live(script)
        progress('READING_SCRIPT' if reused else 'ANALYZING_SCRIPT')
        self.memory.remember(script, problem, 'x=1;')
        return dict(status='ready', code='x=1;', script_memory_reused=reused)
a.Agent=Fake
from matlab_agent.request_worker import main
raise SystemExit(main())
'''
    monkeypatch.setattr(worker, 'worker_command', lambda: [sys.executable, '-c', bootstrap])
    agent = worker.ProcessAgent(load_config()); ctx = context(tmp_path); states = []
    for expected in (False, True):
        answer = agent.solve(ctx.problem(), progress=states.append, script=ctx)
        assert answer['script_memory_reused'] is expected
    assert states == ['ANALYZING_SCRIPT', 'READING_SCRIPT'] and agent.memory.has_live(ctx.path)


def test_cancellation_kills_worker_descendants(tmp_path, monkeypatch):
    # A deliberately stuck worker ignores cooperative cancellation; the parent
    # must confirm both it and its child are gone before returning cancelled.
    child_file = tmp_path/'child.pid'
    bootstrap = '''
import sys, subprocess, time
from pathlib import Path
sys.stdin.readline()
p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'], stdout=subprocess.DEVNULL)
Path(sys.argv[1]).write_text(str(p.pid))
print('{"type":"state","state":"GENERATING"}', flush=True)
time.sleep(60)
'''
    monkeypatch.setattr(worker, 'worker_command', lambda: [sys.executable, '-c', bootstrap, str(child_file)])
    cancel = threading.Event()
    with pytest.raises(LocalError) as exc:
        worker.ProcessAgent(load_config()).solve('fixture', cancel, lambda state: cancel.set())
    assert exc.value.kind == 'cancelled'
    assert not psutil.pid_exists(int(child_file.read_text()))


def test_autostart_prefers_packaged_program(monkeypatch):
    from matlab_agent import autostart
    monkeypatch.setattr(sys, 'frozen', True, raising=False)
    monkeypatch.setattr(sys, 'executable', r'C:\My App\도우미.exe')
    assert autostart.startup_command() == '"C:\\My App\\도우미.exe"'
