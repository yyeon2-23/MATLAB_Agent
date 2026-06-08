"""Development-only model comparison; explicit overrides, no production edits.

Run with benchmark.py arguments, including --config and a new --label.
These reports must not be presented as deployed production evaluations.
"""
import hashlib,json,sys
from functools import lru_cache
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from matlab_agent.config import load_config
from matlab_agent import agent,llama_server
from evaluation import benchmark

cfg_path=sys.argv[sys.argv.index('--config')+1]
cfg=load_config(cfg_path)
token_path=(ROOT/cfg['tokenizer_path']).resolve()
assert token_path.is_relative_to(ROOT/'.runtime') and token_path.is_file()

@lru_cache(maxsize=1)
def model_tokenizer():
    from tokenizers import Tokenizer
    return Tokenizer.from_file(str(token_path))

original_args=llama_server.server_args
def experimental_args(config,port):
    args=original_args(config,port)
    if config.get('reasoning_enabled') is False:
        assert not config.get('reasoning_budget')
        args+=['--reasoning','off','--chat-template-kwargs','{"enable_thinking":false}']
    return args

if __name__=='__main__':
    agent.tokenizer=model_tokenizer
    llama_server.server_args=experimental_args
    try:benchmark.main()
    finally:
        label=sys.argv[sys.argv.index('--label')+1];path=ROOT/'reports'/f'{label}.json'
        if path.exists():
            data=json.loads(path.read_text(encoding='utf-8'))
            data['development_only_runtime_overrides']={'tokenizer':str(token_path.relative_to(ROOT)),
                'tokenizer_sha256':hashlib.sha256(token_path.read_bytes()).hexdigest(),
                'reasoning_enabled':cfg.get('reasoning_enabled'),
                'entry_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
            path.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
