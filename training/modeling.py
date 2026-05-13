"""Windows 6 GiB GPU용 NF4 기반 모델과 소형 LoRA 어댑터."""
import os
from matlab_agent.offline import enable_offline
enable_offline()
os.environ.setdefault('TOKENIZERS_PARALLELISM','false')

def load_base(path):
    import torch
    from transformers import AutoModelForCausalLM,AutoTokenizer,BitsAndBytesConfig
    tok=AutoTokenizer.from_pretrained(path,local_files_only=True,trust_remote_code=False)
    tok.pad_token=tok.eos_token
    model=AutoModelForCausalLM.from_pretrained(path,local_files_only=True,trust_remote_code=False,
        torch_dtype=torch.bfloat16,low_cpu_mem_usage=True,device_map={'':0},attn_implementation='sdpa',
        quantization_config=BitsAndBytesConfig(load_in_4bit=True,bnb_4bit_quant_type='nf4',bnb_4bit_use_double_quant=True,bnb_4bit_compute_dtype=torch.bfloat16))
    model.config.use_cache=False
    return model,tok

def attach_trainable_adapter(model,adapter=None):
    import torch
    from peft import LoraConfig,get_peft_model,PeftModel
    # PEFT 기본 준비 함수가 frozen embedding/head까지 FP32로 바꾸는 메모리 증가를 피한다.
    # 이 둘은 BF16에 두고 norm만 FP32로 유지한다.
    for p in model.parameters():p.requires_grad_(False)
    for name,module in model.named_modules():
        if name.endswith(('layernorm','norm')):module.to(dtype=torch.float32)
    model.enable_input_require_grads()
    model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={'use_reentrant':False})
    if adapter:return PeftModel.from_pretrained(model,adapter,local_files_only=True,is_trainable=True)
    return get_peft_model(model,LoraConfig(r=8,lora_alpha=16,lora_dropout=0.05,target_modules='all-linear',bias='none',task_type='CAUSAL_LM'))

def generate_answer(model,tok,messages,max_new_tokens=256):
    import torch
    encoded=tok.apply_chat_template(messages,tokenize=True,add_generation_prompt=True,return_tensors='pt').to('cuda')
    with torch.inference_mode(),torch.autocast('cuda',dtype=torch.bfloat16):
        ids=model.generate(input_ids=encoded,attention_mask=torch.ones_like(encoded),max_new_tokens=max_new_tokens,do_sample=False,
                           use_cache=True,pad_token_id=tok.pad_token_id,eos_token_id=tok.eos_token_id)
    return tok.decode(ids[0,encoded.shape[1]:],skip_special_tokens=True)
