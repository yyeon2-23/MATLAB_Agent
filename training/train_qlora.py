"""로컬 HF 원본에서 completion-only NF4 QLoRA 학습과 독립 평가."""
import argparse, hashlib, json, math, random, subprocess, sys, threading, time, traceback
from datetime import datetime, timezone
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from training.data import approved_rows,group_split,completion_example
from matlab_agent.resources import inference_slot

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--data',default='training/corpus/approved_examples.jsonl')
    p.add_argument('--model-path',default='.runtime/hf/Qwen3-4B-Instruct-2507')
    p.add_argument('--output',default='training/checkpoints/docs-smoke')
    p.add_argument('--sequence-length',type=int,choices=[512,1024],default=1024)
    p.add_argument('--steps',type=int,default=20);p.add_argument('--accumulation',type=int,default=16)
    p.add_argument('--resume-adapter',help='어댑터 가중치에서 추가 학습; optimizer 상태는 새로 시작')
    p.add_argument('--preflight-only',action='store_true');a=p.parse_args()
    if not 1<=a.steps<=10000 or not 1<=a.accumulation<=64:p.error('steps/accumulation 범위 오류')
    out=Path(a.output);out.mkdir(parents=True,exist_ok=True)
    if (out/'adapter/adapter_model.safetensors').exists():p.error('기존 어댑터 보존: 새 output 폴더를 지정하세요.')
    report={'status':'preflight','started_at':datetime.now(timezone.utc).isoformat(),'optimizer_steps':0,'micro_steps':0,
            'training_complete':False,'production_activated':False,'settings':vars(a),'blockers':[],
            'quantization':{'type':'NF4','bits':4,'double_quant':True,'compute':'bfloat16'},
            'lora':{'rank':8,'alpha':16,'target':'all-linear','dropout':0.05},
            'memory_policy':'frozen embeddings/head BF16, norms FP32, checkpointing non-reentrant, batch 1'}
    def save():
        tmp=out/'training_report.tmp';tmp.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8');tmp.replace(out/'training_report.json')
    def stage(s):
        report['status']=s;save();print(s,flush=True)
    stop=threading.Event();monitor=None
    try:
        with inference_slot(purpose='training'):
            import torch,psutil
            from transformers import AutoTokenizer
            from training.modeling import load_base,attach_trainable_adapter,generate_answer
            report.update(torch=torch.__version__,torch_cuda=torch.version.cuda,cuda_available=torch.cuda.is_available())
            if not torch.cuda.is_available():raise RuntimeError('CUDA PyTorch가 필요합니다.')
            rows=approved_rows(a.data)
            report['dataset_sha256']=hashlib.sha256(Path(a.data).read_bytes()).hexdigest()
            manifest=Path(a.model_path)/'download_manifest.json'
            report['model_provenance']=json.loads(manifest.read_text()) if manifest.exists() else {'path':a.model_path,'upstream_revision':'unverified'}
            splits={s:[r for r in rows if group_split(r['group_id'])==s] for s in ('train','validation','test')}
            if any(not x for x in splits.values()):raise ValueError('train/validation/test 그룹 모두 필요')
            report['splits']={s:len(r) for s,r in splits.items()}
            tok=AutoTokenizer.from_pretrained(a.model_path,local_files_only=True,trust_remote_code=False)
            encoded={s:[completion_example(tok,r,a.sequence_length) for r in values] for s,values in splits.items()}
            report['token_lengths']={s:{'min':min(len(e['input_ids']) for e in values),'max':max(len(e['input_ids']) for e in values)} for s,values in encoded.items()}
            messages=rows[0]['messages']
            rendered=''.join('<|im_start|>'+m['role']+'\n'+m['content']+'<|im_end|>\n' for m in messages)+'<|im_start|>assistant\n'
            if tok.apply_chat_template(messages,tokenize=False,add_generation_prompt=True)!=rendered:raise ValueError('운영/학습 chat template 불일치')
            report['chat_template_matches_runtime']=True
            if a.preflight_only:stage('preflight_passed');return 0
            random.seed(712);torch.manual_seed(712);torch.set_num_threads(4)
            report.update(peak_system_ram_used=0,min_system_ram_available=psutil.virtual_memory().available,peak_process_rss=0,peak_total_gpu_mib=0)
            def sample():
                proc=psutil.Process()
                while not stop.is_set():
                    vm=psutil.virtual_memory()
                    report['peak_system_ram_used']=max(report['peak_system_ram_used'],vm.used)
                    report['min_system_ram_available']=min(report['min_system_ram_available'],vm.available)
                    report['peak_process_rss']=max(report['peak_process_rss'],proc.memory_info().rss)
                    try:
                        q=subprocess.check_output(['nvidia-smi','--query-gpu=memory.used','--format=csv,noheader,nounits'],text=True,timeout=5,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
                        report['peak_total_gpu_mib']=max(report['peak_total_gpu_mib'],max(int(x) for x in q.splitlines()))
                    except Exception:pass
                    stop.wait(2)
            monitor=threading.Thread(target=sample,daemon=True);monitor.start()
            stage('loading_model');start=time.monotonic();torch.cuda.reset_peak_memory_stats()
            model,tok=load_base(a.model_path);model=attach_trainable_adapter(model,a.resume_adapter)
            report['baseline_source']=a.resume_adapter or 'original_base_zero_initialized_adapter'
            params={n:p for n,p in model.named_parameters() if p.requires_grad}
            if not params or any('lora_' not in n for n in params):raise ValueError('LoRA 이외의 학습 파라미터 감지')
            report['trainable_parameters']=sum(p.numel() for p in params.values())
            before={n:p.detach().cpu().clone() for n,p in params.items()}
            def batch(e):return {k:torch.tensor([v],device='cuda') for k,v in e.items()}
            def loss_eval(data):
                model.eval();values=[]
                with torch.no_grad(),torch.autocast('cuda',dtype=torch.bfloat16):
                    for e in data:
                        v=float(model(**batch(e)).loss)
                        if not math.isfinite(v):raise ValueError('nonfinite eval loss')
                        values.append(v)
                return sum(values)/len(values)
            probe_rows=list({r['group_id']:r for r in reversed(splits['test'])}.values())
            def probes():
                model.eval();answers=[]
                for r in probe_rows:
                    text=generate_answer(model,tok,r['messages'])
                    try:
                        answer=json.loads(text)
                        schema=set(answer)=={'status','code','missing_context','source_ids','notes'}
                        status=answer.get('status')==r['answer']['status']
                    except Exception:answer=None;schema=False;status=False
                    answers.append({'id':r['id'],'text':text,'json_schema_ok':schema,'status_matches':status})
                return answers
            stage('baseline_evaluation')
            report['baseline_validation_loss']=loss_eval(encoded['validation'])
            report['baseline_test_loss']=loss_eval(encoded['test'])
            report['baseline_generations']=probes();save()
            opt=torch.optim.AdamW(list(params.values()),lr=1e-4)
            report['step_losses']=[];report['micro_losses_finite']=True
            order=list(range(len(encoded['train'])));random.shuffle(order)
            stage('training');model.train();model.config.use_cache=False
            for step in range(a.steps):
                opt.zero_grad(set_to_none=True);total=0.0
                for micro in range(a.accumulation):
                    index=order[(step*a.accumulation+micro)%len(order)]
                    with torch.autocast('cuda',dtype=torch.bfloat16):loss=model(**batch(encoded['train'][index])).loss
                    if not torch.isfinite(loss):raise ValueError('Nonfinite training loss')
                    total+=float(loss.detach());(loss/a.accumulation).backward();report['micro_steps']+=1
                    if micro%4==3:save();print(f'micro {report["micro_steps"]} loss {float(loss.detach()):.4f}',flush=True)
                norm=torch.nn.utils.clip_grad_norm_(list(params.values()),1.0)
                if not torch.isfinite(norm):raise ValueError('Nonfinite gradient norm')
                opt.step();report['optimizer_steps']+=1;report['step_losses'].append(total/a.accumulation)
                report['elapsed_seconds']=time.monotonic()-start
                report.update(peak_allocated=torch.cuda.max_memory_allocated(),peak_reserved=torch.cuda.max_memory_reserved())
                save();print(f'optimizer {step+1}/{a.steps} loss {total/a.accumulation:.4f}',flush=True)
                if (step+1)%5==0:
                    model.save_pretrained(out/'intermediate_adapter');tok.save_pretrained(out/'intermediate_adapter')
            stage('adapter_evaluation')
            report['validation_loss']=loss_eval(encoded['validation']);report['test_loss']=loss_eval(encoded['test'])
            report['adapter_generations']=probes()
            report['changed_adapter_tensors']=sum(not torch.equal(before[n],p.detach().cpu()) for n,p in params.items())
            if not report['changed_adapter_tensors']:raise ValueError('어댑터 갱신되지 않음')
            model.save_pretrained(out/'adapter');tok.save_pretrained(out/'adapter')
            report.update(status='smoke_passed' if a.steps==20 else 'training_run_passed',training_complete=True,
                          elapsed_seconds=time.monotonic()-start,peak_allocated=torch.cuda.max_memory_allocated(),peak_reserved=torch.cuda.max_memory_reserved(),
                          production_activated=False,quality_claim='small held-out smoke evaluation only; not evidence of general MATLAB improvement')
            (out/'successful_dependencies.txt').write_bytes(subprocess.check_output([sys.executable,'-m','pip','freeze']))
    except Exception as e:
        report.update(status='failed',error=type(e).__name__+': '+str(e));traceback.print_exc()
    finally:
        stop.set()
        if monitor:monitor.join(timeout=8)
        report['finished_at']=datetime.now(timezone.utc).isoformat();save()
    print(json.dumps({k:v for k,v in report.items() if k not in ('model_provenance','baseline_generations','adapter_generations')},ensure_ascii=False),flush=True)
    return 0 if report['status'] in ('smoke_passed','training_run_passed') else 2

if __name__=='__main__':raise SystemExit(main())
