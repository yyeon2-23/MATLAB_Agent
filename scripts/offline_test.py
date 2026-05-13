"""Offline-policy and installed-model smoke; no external request is attempted."""
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from matlab_agent.config import ROOT,load_config
from matlab_agent.client import OllamaClient,LocalError
from matlab_agent.offline import local_address
from matlab_agent.resources import inference_slot

cfg=load_config();client=OllamaClient(cfg)
assert local_address('127.0.0.1') and not local_address('example.com')
try:client.request('/api/pull',{'model':cfg['model']})
except LocalError as exc:assert exc.kind=='offline_endpoint'
else:raise AssertionError('Download endpoint must be rejected before any HTTP request')
with inference_slot(client=client):
    result=client.generate([{'role':'user','content':'Return JSON with MATLAB code x=1; and status ready. source_ids, notes and missing_context are empty arrays.'}],keep_alive=0)
assert result['status']=='ready'
report={'external_request_attempted':False,'download_endpoint_rejected_locally':True,
        'local_inference_passed':True,'metrics':client.metrics,'response':result,
        'scope':'Python process loopback-only policy; Ollama cloud disabled; no OS-wide firewall changes.'}
(ROOT/'reports/offline_test.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(report,ensure_ascii=True))
