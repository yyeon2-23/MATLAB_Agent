"""Verify the configured local-model expiry without touching MATLAB or clipboard."""
import json
from pathlib import Path
import sys
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from matlab_agent.client import OllamaClient
from matlab_agent.config import ROOT,load_config
from matlab_agent.ollama_runtime import owned_server,owned_runners
from matlab_agent.resources import inference_slot


def main():
    cfg=load_config();client=OllamaClient(cfg)
    report={'keep_alive_seconds':cfg['keep_alive'],'clipboard_accessed':False}
    try:
        with inference_slot(client=client):
            result=client.generate([{'role':'user','content':'Return JSON: status ready, code x=1;, all arrays empty.'}])
        assert result['status']=='ready'
        models=client.request('/api/ps')['models']
        assert len(models)==1 and client.resident_vram_mib()>0
        report['resident_vram_mib']=client.resident_vram_mib()
        start=time.monotonic()
        print('Local model cached; checking automatic expiry.',flush=True)
        while client.request('/api/ps')['models'] and time.monotonic()-start<cfg['keep_alive']+15:
            time.sleep(1)
        report['expiry_observed_seconds']=time.monotonic()-start
        report['models_after_expiry']=client.request('/api/ps')['models']
        server=owned_server(client.host,client.port)
        report['owned_server_preserved']=server is not None
        report['runners_after_expiry']=[p.pid for p in owned_runners(server)] if server else None
        assert report['models_after_expiry']==[] and report['runners_after_expiry']==[] and server
        assert report['expiry_observed_seconds']>=cfg['keep_alive']-3
        report['status']='passed'
    finally:
        client.unload()
        (ROOT/'reports/model_cache_smoke.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(report),flush=True)


if __name__=='__main__':main()
