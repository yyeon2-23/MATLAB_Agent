"""실제 llama-server에서 생성 중 취소: 요청이 끊기고 서버 작업이 멈추는지 확인한다."""
import json,sys,threading,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from matlab_agent.config import load_config
from matlab_agent.errors import LocalError
from matlab_agent.llama_server import LlamaServerClient,owned_process
from matlab_agent.resources import release_cached_model

def main():
    cfg=dict(load_config(),inference_backend='llamacpp',num_predict=768)
    release_cached_model(keep='llamacpp')
    c=LlamaServerClient(cfg);c.ensure_running()
    msg=[{'role':'user','content':'Write a long MATLAB script with 60 commented lines that builds and trains a CNN. Return JSON {status,code,missing_context,source_ids,notes}.'}]
    cancel=threading.Event();threading.Timer(1.0,cancel.set).start()
    t=time.perf_counter();kind=None
    try:c.generate(msg,cancel=cancel)
    except LocalError as e:kind=e.kind
    elapsed=time.perf_counter()-t
    proc=owned_process(c.port)
    idle=c._idle_within(1.0) if proc else True
    ok_after=None
    if proc:
        c.generate([{'role':'user','content':'Return {"status":"error","code":"","missing_context":[],"source_ids":[],"notes":[]}'}]);ok_after=True
    report={'cancel_kind':kind,'returned_after_s':round(elapsed,2),'server_alive':proc is not None,'server_idle':idle,'next_request_ok':ok_after}
    print(json.dumps(report));c.unload()
    (ROOT/'reports/llama_cancel_smoke.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    return 0 if kind=='cancelled' and idle else 1

if __name__=='__main__':raise SystemExit(main())
