"""저장한 LoRA를 로컬에서 불러와 기존 검색/검증 흐름으로 답안 생성."""
import argparse, gc, json, sys, time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from matlab_agent.agent import Agent
from matlab_agent.client import LocalError
from matlab_agent.config import load_config

class AdapterClient:
    def __init__(self,model_path,adapter,max_new_tokens):
        self.model_path=model_path;self.adapter=adapter;self.max_new_tokens=max_new_tokens;self.metrics={}
    def generate(self,messages,cancel=None):
        import torch
        from peft import PeftModel
        from training.modeling import load_base,generate_answer
        started=time.monotonic();model=None
        try:
            model,tok=load_base(self.model_path)
            model=PeftModel.from_pretrained(model,self.adapter,local_files_only=True,is_trainable=False)
            model.eval();response=generate_answer(model,tok,messages,self.max_new_tokens)
            self.metrics={'backend':'local_nf4_lora','seconds':time.monotonic()-started}
            try:return json.loads(response)
            except json.JSONDecodeError as e:raise LocalError('invalid_json','어댑터 응답의 JSON 형식 오류') from e
        finally:
            if model is not None:del model
            gc.collect();torch.cuda.empty_cache()

def main():
    p=argparse.ArgumentParser();p.add_argument('--problem-file',required=True)
    p.add_argument('--model-path',default='.runtime/hf/Qwen3-4B-Instruct-2507')
    p.add_argument('--adapter',default='training/checkpoints/docs-smoke/adapter')
    p.add_argument('--skip-static',action='store_true');p.add_argument('--max-new-tokens',type=int,default=768)
    a=p.parse_args()
    if not Path(a.adapter,'adapter_model.safetensors').exists():p.error('어댑터 파일이 없습니다.')
    problem=Path(a.problem_file).read_text(encoding='utf-8-sig')
    result=Agent(load_config(),client=AdapterClient(a.model_path,a.adapter,a.max_new_tokens)).solve(problem,static=not a.skip_static)
    print(json.dumps(result,ensure_ascii=False,indent=2))
    return 0 if result['status'] in ('ready','needs_context') else 2

if __name__=='__main__':raise SystemExit(main())
