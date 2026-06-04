"""Local inference, retained script memory, network policy and worker teardown.

Does not change network adapters or the user's clipboard. Reports metadata only.
"""
import argparse
import json
import socket
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import psutil
from matlab_agent.config import ROOT, load_config
from matlab_agent import request_worker
from matlab_agent.offline import local_address
from matlab_agent.diagnostics import BUILD
from matlab_agent.llama_server import server_args


def main():
    parser = argparse.ArgumentParser(); parser.add_argument('--packaged', action='store_true')
    args = parser.parse_args(); cfg = load_config()
    if args.packaged:
        exe = ROOT / 'dist/MATLABLocalAgentQLoRA/MATLABLocalAgentQLoRA.exe'
        request_worker.worker_command = lambda: [str(exe), '--solve-request']
    denied = []
    for operation in ('dns', 'connect'):
        try:
            if operation == 'dns': socket.getaddrinfo('example.invalid', 443)
            else:
                with socket.socket() as sock: sock.connect(('203.0.113.1', 443))
        except OSError as exc: denied.append('Offline policy' in str(exc))
    snapshot = {'path': str(ROOT / 'reports/local_smoke_fixture.m'), 'target': 2,
                'rows': [['heading', '1. Initialize'], ['text', 'Create scalar x with value 1.'], ['code', '']]}
    agent = request_worker.ProcessAgent(cfg); root = psutil.Process()
    seen = {}; identities = {}; remotes = set(); errors = []; stop = threading.Event()
    def watch():
        while not stop.wait(.1):
            for proc in root.children(recursive=True):
                try:
                    mem = proc.memory_info()
                    identities[proc.pid] = proc
                    item = seen.setdefault(proc.pid, {'name': proc.name(), 'peak_rss_mib': 0, 'peak_private_mib': 0})
                    item['peak_rss_mib'] = max(item['peak_rss_mib'], round(mem.rss / 1048576, 2))
                    item['peak_private_mib'] = max(item['peak_private_mib'], round(getattr(mem, 'private', mem.vms) / 1048576, 2))
                    for conn in proc.net_connections(kind='inet'):
                        if conn.raddr: remotes.add(conn.raddr.ip)
                except psutil.NoSuchProcess: pass
                except psutil.Error as exc: errors.append(type(exc).__name__)
    monitor = threading.Thread(target=watch, daemon=True); monitor.start(); runs = []
    try:
        for expected in (False, True):
            states = []; start = time.monotonic()
            answer = agent.solve_snapshot(snapshot, progress=states.append)
            runs.append({'status': answer['status'], 'seconds': round(time.monotonic()-start, 2),
                         'memory_reused': answer.get('script_memory_reused'), 'states': states,
                         'static_check': answer.get('validation'), 'code_correct': answer.get('code', '').replace(' ', '').strip(';\r\n') == 'x=1',
                         'expected_reuse': expected})
    finally: stop.set(); monitor.join(timeout=3)
    # Windows releases hidden console hosts just after their owning process.
    # Process objects include creation times, so PID reuse is not a false leak.
    _, alive = psutil.wait_procs(list(identities.values()), timeout=3)
    remaining = [proc.pid for proc in alive]
    # Validation reports can contain source excerpts; retain only outcomes.
    for run in runs:
        validation = run.pop('static_check') or {}
        run['validation_passed'] = bool(validation.get('attempts')) and not validation['attempts'][-1].get('errors')
    assets = {name: (ROOT / path).is_file() for name, path in {
        'gguf': cfg['llama_model_path'], 'tokenizer': '.runtime/tokenizer.json',
        'native_server': '.runtime/ollama/lib/ollama/llama-server.exe',
        'documentation': 'knowledge/r2026a/documentation.sqlite3',
        'course_index': 'knowledge/course/course.sqlite3'}.items()}
    report = {'build': BUILD, 'packaged_worker': args.packaged, 'external_python_io_blocked': all(denied),
              'native_offline_flag': '--offline' in server_args(cfg, cfg['llama_port']),
              'network_adapters_disabled': False, 'observed_remote_addresses': sorted(remotes),
              'socket_monitor_errors': errors, 'assets': assets, 'runs': runs,
              'worker_processes': seen, 'remaining_request_processes': remaining,
              'script_memory_bytes': len(json.dumps(request_worker.dump_memory(agent.memory)).encode('utf-8'))}
    report['passed'] = (all(denied) and all(assets.values()) and not remaining and not errors
        and all(local_address(ip) for ip in remotes)
        and all(r['status']=='ready' and r['code_correct'] and r['validation_passed'] and r['memory_reused']==r['expected_reuse'] for r in runs)
        and 'ANALYZING_SCRIPT' in runs[0]['states'] and 'ANALYZING_SCRIPT' not in runs[1]['states'])
    destination = ROOT / 'reports/idle_offline_smoke.json'
    destination.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({k: v for k, v in report.items() if k != 'worker_processes'}, ensure_ascii=True, indent=2))
    return 0 if report['passed'] else 1


if __name__ == '__main__': raise SystemExit(main())
