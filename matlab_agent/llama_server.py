"""번들 llama-server 직접 실행 백엔드: loopback 전용, 오프라인, n-gram 추측 디코딩.

Ollama 0.40의 runner와 같은 llama-server.exe·같은 GGUF를 쓰지만, Ollama가 넘기지 않는
--spec-type(n-gram 추측 디코딩)을 지정하고 초안 채택 통계를 응답에서 직접 읽는다.
추측 디코딩은 타깃 모델이 초안을 검증하므로 greedy(temperature 0) 출력이 바뀌지 않는다.
"""
import http.client,json,os,re,socket,subprocess,threading,time
from pathlib import Path
import psutil
from .config import ROOT
from .errors import LocalError
from .cancellation import check_cancelled
from .client import response_schema,prepare_messages,public_answer
from .diagnostics import event
from .processes import hidden_process_options

LIB=ROOT/'.runtime/ollama/lib/ollama'
EXE=LIB/'llama-server.exe'
BLOBS=ROOT/'.runtime/models/blobs'
PID_FILE=ROOT/'.runtime/llama-server.pid'
STATE_FILE=ROOT/'.runtime/llama-server.state.json'
LOG_FILE=ROOT/'logs/llama-server.log'
HOST='127.0.0.1'
SPEC_TYPES={'none','ngram-simple','ngram-mod','ngram-map-k','ngram-map-k4v','ngram-cache'}
_start_lock=threading.Lock()

def cuda_dir():
    """드라이버가 지원하는 CUDA 런타임 폴더. Ollama의 자동 선택과 같은 규칙(13 이상이면 v13)."""
    try:
        out=subprocess.run(['nvidia-smi'],capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=5,**hidden_process_options()).stdout
    except (OSError,subprocess.SubprocessError):
        return None
    # 드라이버 버전에 따라 "CUDA Version: 12.x" 또는 "CUDA UMD Version: 13.x"로 표시된다.
    m=re.search(r'CUDA[^:\n|]*Version:\s*(\d+)',out)
    if not m:return None
    major=int(m[1])
    for name in (['cuda_v13','cuda_v12'] if major>=13 else ['cuda_v12']):
        if (LIB/name/'ggml-cuda.dll').is_file():return LIB/name
    return None

def model_path(config):
    path=(ROOT/config['llama_model_path']).resolve()
    if not path.is_relative_to(BLOBS.resolve()) or not path.is_file():
        raise LocalError('model_missing','설치된 로컬 GGUF(.runtime/models/blobs)를 찾을 수 없습니다. 다운로드하지 않습니다.')
    return path

def spec_types(config):
    value=config.get('llama_spec_type','ngram-simple')
    parts=[p.strip() for p in value.split(',') if p.strip()]
    if not parts or not set(parts)<=SPEC_TYPES:raise ValueError('llama_spec_type은 none 또는 n-gram 계열만 허용됩니다(초안 모델 없음).')
    return ','.join(parts)

def server_args(config,port):
    args=[str(EXE),'--model',str(model_path(config)),'--host',HOST,'--port',str(port),'--offline','--no-webui',
          '-c',str(config['num_ctx']),'-np','1','-ngl','99','--flash-attn','on',
          '-ctk',config.get('llama_kv_cache_type','q8_0'),'-ctv',config.get('llama_kv_cache_type','q8_0'),
          '--spec-type',spec_types(config),'--cache-prompt','--log-verbosity','2']
    if config.get('keep_alive',0)>0:
        # Ollama keep_alive와 같은 의미: 유휴 후 가중치를 VRAM에서 내린다. 다음 요청에서 다시 적재한다.
        args+=['--sleep-idle-seconds',str(int(config['keep_alive']))]
    if config.get('reasoning_budget',0):
        budget=int(config['reasoning_budget'])
        if not 0<budget<config['num_predict']:raise ValueError('reasoning_budget must leave tokens for the final answer')
        args+=['--reasoning','on','--reasoning-format','deepseek','--reasoning-budget',str(budget)]
    return args

def _option(args,key):return args[args.index(key)+1] if key in args else ''

def free_vram_mib():
    try:
        out=subprocess.run(['nvidia-smi','--query-gpu=memory.free','--format=csv,noheader,nounits'],
                           capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=5,**hidden_process_options()).stdout
        return float(out.strip().splitlines()[0])
    except (OSError,subprocess.SubprocessError,ValueError,IndexError):return None

def read_state():
    try:return json.loads(STATE_FILE.read_text(encoding='utf-8'))
    except (OSError,ValueError):return {}

def write_state(**values):
    state=read_state();state.update(values)
    STATE_FILE.write_text(json.dumps(state),encoding='utf-8')

def owned_process(port):
    """이 작업 폴더의 llama-server.exe가 지정 loopback 포트에서 오프라인으로 실행 중일 때만 반환."""
    try:
        proc=psutil.Process(int(PID_FILE.read_text().strip()))
        args=proc.cmdline()
        if Path(proc.exe()).resolve()!=EXE.resolve():return None
        if _option(args,'--host')!=HOST or _option(args,'--port')!=str(port) or '--offline' not in args:return None
        if not Path(_option(args,'--model')).resolve().is_relative_to(BLOBS.resolve()):return None
        return proc
    except (OSError,ValueError,psutil.Error):return None

class LlamaServerClient:
    backend='llamacpp'
    def __init__(self,config):
        self.config=config;self.port=int(config.get('llama_port',11436))
        if not 1024<self.port<65536 or self.port==11435:raise ValueError('llama_port는 1025~65535 (11435 제외)')
        spec_types(config);self.metrics={}
        if config.get('keep_alive',0)<0:raise ValueError('keep_alive 오류')

    # ---- 프로세스 관리
    def _http(self,method,path,body=None,timeout=5,transport=None):
        conn=http.client.HTTPConnection(HOST,self.port,timeout=min(timeout,2))
        try:
            conn.connect();conn.sock.settimeout(timeout)
            if transport is not None:transport['socket']=conn.sock
            data=json.dumps(body,ensure_ascii=False).encode('utf-8') if body is not None else None
            conn.request(method,path,data,{'Content-Type':'application/json'} if data else {})
            resp=conn.getresponse();raw=resp.read(8_000_001)
            if len(raw)>8_000_000:raise LocalError('response_too_large','응답 크기 초과')
            return resp.status,raw
        finally:conn.close()

    def healthy(self):
        try:return self._http('GET','/health',timeout=2)[0]==200
        except (OSError,LocalError):return False

    def ensure_running(self,cancel=None):
        with _start_lock:
            proc=owned_process(self.port)
            if proc is not None and self.healthy():
                args=proc.cmdline()
                if (Path(_option(args,'--model')).resolve()==model_path(self.config)
                        and _option(args,'-c')==str(self.config['num_ctx'])
                        and _option(args,'--reasoning-budget')==(str(self.config['reasoning_budget']) if self.config.get('reasoning_budget',0) else '')):return 0.0
            if proc is not None:self._kill(proc)
            # 같은 포트를 다른 프로세스가 쓰고 있으면 접속하지 않는다(소유 확인 불가).
            try:
                with socket.create_connection((HOST,self.port),timeout=.3):pass
                raise LocalError('server_unavailable',f'포트 {self.port}를 다른 프로그램이 사용 중입니다.')
            except OSError:pass
            if not EXE.is_file():raise LocalError('server_unavailable','번들 llama-server.exe가 없습니다. 다운로드하지 않습니다.')
            gpu=cuda_dir()
            if gpu is None:raise LocalError('gpu_status_unavailable','CUDA 백엔드를 찾지 못했습니다. CPU로 느리게 실행하지 않습니다.')
            env=dict(os.environ,PATH=os.pathsep.join([str(LIB),str(gpu),os.environ.get('PATH','')]),
                     GGML_BACKEND_PATH=str(gpu/'ggml-cuda.dll'),HF_HUB_OFFLINE='1',LLAMA_OFFLINE='1',
                     HTTP_PROXY='http://127.0.0.1:9',HTTPS_PROXY='http://127.0.0.1:9',ALL_PROXY='http://127.0.0.1:9',
                     NO_PROXY='127.0.0.1,localhost,::1')
            LOG_FILE.parent.mkdir(exist_ok=True)
            before=free_vram_mib()
            start=time.monotonic()
            with LOG_FILE.open('w',encoding='utf-8') as log:
                proc=subprocess.Popen(server_args(self.config,self.port),cwd=ROOT,env=env,stdin=subprocess.DEVNULL,
                                      stdout=subprocess.DEVNULL,stderr=log,**hidden_process_options())
            PID_FILE.write_text(str(proc.pid))
            event('llama_server_start',pid=proc.pid,port=self.port,spec_type=spec_types(self.config),cuda=gpu.name)
            deadline=start+float(self.config.get('llama_load_timeout',90))
            while time.monotonic()<deadline:
                if cancel is not None and cancel.is_set():
                    self._kill(psutil.Process(proc.pid));check_cancelled(cancel)
                if proc.poll() is not None:
                    raise LocalError('server_unavailable','llama-server가 시작 중 종료되었습니다. logs/llama-server.log를 확인하세요.')
                if self.healthy():
                    log=LOG_FILE.read_text(encoding='utf-8',errors='replace')
                    if 'no usable GPU' in log:
                        self._kill(psutil.Process(proc.pid))
                        raise LocalError('gpu_status_unavailable','llama-server가 GPU를 찾지 못했습니다. CPU 실행은 하지 않습니다.')
                    # Windows WDDM은 프로세스별 VRAM을 보고하지 않으므로 적재 전후 여유 VRAM 차이를 기록한다.
                    after=free_vram_mib()
                    used=int(before-after) if before is not None and after is not None and before>after else 0
                    write_state(pid=proc.pid,vram_mib=used,last_used=time.time())
                    return time.monotonic()-start
                time.sleep(.1)
            self._kill(psutil.Process(proc.pid))
            raise LocalError('timeout','llama-server 모델 적재 시간 초과')

    @staticmethod
    def _kill(proc):
        try:proc.kill();proc.wait(5)
        except psutil.Error:pass
        for path in (PID_FILE,STATE_FILE):
            try:path.unlink()
            except OSError:pass

    def unload(self):
        proc=owned_process(self.port)
        if proc is not None:self._kill(proc);event('llama_server_stop',pid=proc.pid)
        return {}

    def resident_vram_mib(self):
        """적재 시 측정한 VRAM. 유휴 슬립(keep_alive) 이후에는 가중치가 내려가 있으므로 0."""
        proc=owned_process(self.port);state=read_state()
        if proc is None or state.get('pid')!=proc.pid:return 0
        keep=self.config.get('keep_alive',0)
        if keep and time.time()-state.get('last_used',0)>=keep-1:return 0
        return max(0,min(4096,int(state.get('vram_mib',0))))

    # ---- 추론
    def generate(self,messages,keep_alive=None,cancel=None):
        check_cancelled(cancel)
        load=self.ensure_running(cancel)
        body={'messages':prepare_messages(messages,self.config),'temperature':self.config.get('temperature',0),'max_tokens':self.config['num_predict'],
              'cache_prompt':True,'seed':0,
              'response_format':{'type':'json_schema','json_schema':{'name':'matlab_answer','schema':response_schema(self.config)}}}
        for key in ('top_p','top_k','min_p'):
            if key in self.config:body[key]=self.config[key]
        start=time.monotonic();transport={};outcome=[];done=threading.Event()
        timeout=self.config.get('timeout_seconds',180)
        def work():
            try:outcome.append((True,self._http('POST','/v1/chat/completions',body,timeout,transport)))
            except Exception as exc:outcome.append((False,exc))
            finally:done.set()
        threading.Thread(target=work,daemon=True).start()
        while not done.wait(.05):
            if cancel is not None and cancel.is_set():break
        if cancel is not None and cancel.is_set():
            sock=transport.get('socket')
            if sock is not None:
                try:sock.shutdown(socket.SHUT_RDWR)
                except OSError:pass
            # 연결 종료 시 서버가 작업을 중단한다. 확인되지 않으면 서버 프로세스를 종료한다.
            if not self._idle_within(2.0):
                self.unload();event('llama_cancel',confirmed=True,method='process_kill')
            else:event('llama_cancel',confirmed=True,method='disconnect')
            check_cancelled(cancel)
        ok,value=outcome[0]
        if not ok:
            if isinstance(value,(TimeoutError,socket.timeout)):raise LocalError('timeout','로컬 모델 시간 제한 초과') from value
            if isinstance(value,OSError):raise LocalError('server_unavailable','llama-server에 연결할 수 없습니다.') from value
            raise value
        status,raw=value
        if status>=300:
            msg=raw.decode('utf-8','replace').lower()
            kind='oom' if any(s in msg for s in ('memory','oom','cuda')) else 'http_error'
            raise LocalError(kind,f'llama-server 오류: {kind} (HTTP {status})')
        try:data=json.loads(raw)
        except ValueError as e:raise LocalError('invalid_json','서버가 올바른 JSON을 반환하지 않았습니다.') from e
        write_state(last_used=time.time())
        t=data.get('timings',{});choice=(data.get('choices') or [{}])[0]
        ns=lambda ms:int((ms or 0)*1e6)
        self.metrics={'backend':'llamacpp','spec_type':spec_types(self.config),'load_duration':ns(load*1000),
            'prompt_eval_count':t.get('prompt_n'),'prompt_cached_count':t.get('cache_n'),'prompt_eval_duration':ns(t.get('prompt_ms')),
            'eval_count':t.get('predicted_n'),'eval_duration':ns(t.get('predicted_ms')),
            'draft_n':t.get('draft_n',0),'draft_n_accepted':t.get('draft_n_accepted',0),
            'reasoning_char_count':len(choice.get('message',{}).get('reasoning_content') or ''),
            'done_reason':choice.get('finish_reason'),'wall_seconds':time.monotonic()-start}
        if self.config.get('keep_alive',0)==0:self.unload()
        if choice.get('finish_reason')=='length':raise LocalError('truncated_output','출력 토큰 제한으로 답안이 잘렸습니다.')
        try:return public_answer(json.loads(choice['message']['content']),self.config)
        except (ValueError,KeyError,TypeError) as e:raise LocalError('invalid_json','모델 JSON 형식 오류') from e

    def _idle_within(self,seconds):
        deadline=time.monotonic()+seconds
        while time.monotonic()<deadline:
            try:
                status,raw=self._http('GET','/slots',timeout=1)
                if status==200 and not any(s.get('is_processing') for s in json.loads(raw)):return True
            except (OSError,ValueError,LocalError):return False
            time.sleep(.1)
        return False
