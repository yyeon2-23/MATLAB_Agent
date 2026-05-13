"""CUDA + NF4 forward/backward/optimizer 실제 확인."""
import json, sys, traceback
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from matlab_agent.resources import inference_slot

def main():
    report={}
    try:
        with inference_slot(purpose='training'):
            import torch, bitsandbytes as bnb
            report.update(torch=torch.__version__,cuda_runtime=torch.version.cuda,bitsandbytes=bnb.__version__,cuda_available=torch.cuda.is_available())
            if not torch.cuda.is_available():raise RuntimeError('CUDA unavailable')
            report.update(device=torch.cuda.get_device_name(),capability=torch.cuda.get_device_capability(),bf16=torch.cuda.is_bf16_supported())
            base=bnb.nn.Linear4bit(256,256,bias=False,compute_dtype=torch.bfloat16,quant_type='nf4',compress_statistics=True).to('cuda')
            base.requires_grad_(False)
            adapter=torch.nn.Linear(256,256,bias=False,device='cuda',dtype=torch.bfloat16)
            before=adapter.weight.detach().clone();opt=torch.optim.AdamW(adapter.parameters(),lr=1e-3)
            x=torch.randn(1,32,256,device='cuda',dtype=torch.bfloat16,requires_grad=True)
            loss=(base(x)+adapter(x)).float().square().mean()
            loss.backward();opt.step();torch.cuda.synchronize()
            assert torch.isfinite(loss) and torch.isfinite(x.grad).all() and not torch.equal(before,adapter.weight)
            report.update(status='passed',loss=loss.item(),optimizer_updated=True,peak_allocated=torch.cuda.max_memory_allocated(),peak_reserved=torch.cuda.max_memory_reserved())
    except Exception as e:
        report.update(status='failed',error=type(e).__name__+': '+str(e));traceback.print_exc()
    (Path(__file__).resolve().parent/'gpu_probe.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(report),flush=True)
    return 0 if report.get('status')=='passed' else 1

if __name__=='__main__':raise SystemExit(main())
