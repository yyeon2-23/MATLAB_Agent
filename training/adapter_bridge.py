"""앱이 GPU 잠금을 획득한 상태에서만 실행하는 일회용 자식 프로세스."""
import json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

def main():
    request=json.loads(sys.stdin.read(2_000_000))
    import torch
    from peft import PeftModel
    from training.modeling import load_base
    model,tok=load_base(request['model_path'])
    model=PeftModel.from_pretrained(model,request['adapter'],local_files_only=True,is_trainable=False);model.eval()
    tokens=tok.apply_chat_template(request['messages'],tokenize=True,add_generation_prompt=True,return_tensors='pt').to('cuda')
    limit=int(request['max_new_tokens'])
    if not 1<=limit<=2048 or tokens.shape[1]+limit>16384:raise ValueError('요청 토큰 범위 초과')
    with torch.inference_mode(),torch.autocast('cuda',dtype=torch.bfloat16):
        result=model.generate(input_ids=tokens,attention_mask=torch.ones_like(tokens),max_new_tokens=limit,do_sample=False,
                              use_cache=True,pad_token_id=tok.pad_token_id,eos_token_id=tok.eos_token_id)
    completion=result[0,tokens.shape[1]:]
    print(json.dumps({'text':tok.decode(completion,skip_special_tokens=True),
                      'truncated':len(completion)>=limit and int(completion[-1])!=tok.eos_token_id,
                      'peak_allocated':torch.cuda.max_memory_allocated()},ensure_ascii=False))

if __name__=='__main__':main()
