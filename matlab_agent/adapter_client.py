"""분리된 CUDA 환경에서 요청마다 LoRA 추론; 종료하면 모델 메모리도 해제."""
import json,os,subprocess,time
from pathlib import Path
from .config import ROOT
from .client import LocalError
from .processes import hidden_process_options
from .cancellation import check_cancelled,communicate

class AdapterClient:
    def __init__(self,config):
        self.config=config;self.metrics={}
        self.python=ROOT/'training/.venv/Scripts/python.exe'
        def local_path(value):
            p=Path(value)
            return (p if p.is_absolute() else ROOT/p).resolve()
        self.base=local_path(config.get('hf_model_path','.runtime/hf/Qwen3-4B-Instruct-2507'))
        self.adapter=local_path(config.get('lora_adapter_path','training/checkpoints/docs-smoke/adapter'))
        if not self.python.exists() or not (self.base/'config.json').exists() or not (self.adapter/'adapter_model.safetensors').exists():
            raise LocalError('adapter_missing','학습 환경, 원본 모델 또는 완료된 LoRA 어댑터가 없습니다.')
    def generate(self,messages,cancel=None):
        check_cancelled(cancel)
        env=dict(os.environ,HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',HF_HUB_DISABLE_TELEMETRY='1',PYTHONIOENCODING='utf-8')
        request={'messages':messages,'model_path':str(self.base),'adapter':str(self.adapter),'max_new_tokens':self.config['num_predict']}
        start=time.monotonic()
        proc=subprocess.Popen([str(self.python),str(ROOT/'training/adapter_bridge.py')],cwd=ROOT,env=env,
            stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,encoding='utf-8',**hidden_process_options())
        try:
            stdout,stderr=communicate(proc,json.dumps(request,ensure_ascii=False),timeout=self.config.get('timeout_seconds',180),cancel=cancel)
        except subprocess.TimeoutExpired as e:
            raise LocalError('timeout','로컬 LoRA 요청 시간 초과; 해당 요청 프로세스를 종료했습니다.') from e
        if proc.returncode:raise LocalError('adapter_error','로컬 LoRA 추론 실패. 모델/VRAM/학습 결과를 확인하세요.')
        try:
            result=json.loads(stdout)
            self.metrics={'backend':'local_nf4_lora','wall_seconds':time.monotonic()-start,'peak_allocated':result['peak_allocated']}
            if result.get('truncated'):raise LocalError('truncated_output','LoRA 출력 토큰 한도 초과')
            return json.loads(result['text'])
        except (ValueError,KeyError,TypeError) as e:raise LocalError('invalid_json','LoRA 응답 JSON 형식 오류') from e
