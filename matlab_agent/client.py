import http.client,ipaddress,json,socket,time,threading
from urllib.parse import urlsplit
from .errors import LocalError
from .cancellation import check_cancelled

SCHEMA={'type':'object','properties':{'status':{'type':'string','enum':['ready','needs_context','error']},
 'code':{'type':'string'},'missing_context':{'type':'array','items':{'type':'string'}},
 'source_ids':{'type':'array','items':{'type':'string'}},'notes':{'type':'array','items':{'type':'string'},'maxItems':0}},
 'required':['status','code','missing_context','source_ids','notes'],'additionalProperties':False}

def response_schema(config):
    if not config.get('preflight_plan',False):return SCHEMA
    return dict(SCHEMA,properties={'checks':{'type':'array','items':{'type':'string','maxLength':160},'minItems':2,'maxItems':4},**SCHEMA['properties']},
                required=['checks',*SCHEMA['required']])

def prepare_messages(messages,config):
    if not config.get('preflight_plan',False):return messages
    from .prompts import PREFLIGHT
    return [dict(m,content=m['content']+'\n'+PREFLIGHT) if i==0 and m['role']=='system' else dict(m) for i,m in enumerate(messages)]

def public_answer(answer,config):
    if config.get('preflight_plan',False) and isinstance(answer,dict):
        answer=dict(answer);answer.pop('checks',None)
    return answer

class OllamaClient:
    def __init__(self,config):
        self.config=config;u=urlsplit(config['base_url'])
        try:local=ipaddress.ip_address(u.hostname).is_loopback
        except ValueError:local=False
        if u.scheme!='http' or not local or u.username or u.password or u.path not in ('','/') or u.query or u.fragment:
            raise ValueError('숫자 loopback HTTP 주소만 허용됩니다.')
        if 'cloud' in config['model'].lower():raise ValueError('클라우드 모델 금지')
        self.host=u.hostname;self.port=u.port or 80;self.metrics={}

    def request(self,path,payload=None,cancel=None):
        if path not in ('/api/version','/api/show','/api/ps','/api/chat','/api/generate'):
            raise LocalError('offline_endpoint','설치된 모델의 조회·로컬 추론만 허용됩니다.')
        if payload is not None and payload.get('model',self.config['model'])!=self.config['model']:
            raise LocalError('offline_model','설정된 로컬 모델만 호출할 수 있습니다.')
        check_cancelled(cancel)
        if cancel is None:return self._request(path,payload)
        done=threading.Event();transport={};outcome=[]
        def work():
            try:outcome.append((True,self._request(path,payload,cancel,transport)))
            except Exception as exc:outcome.append((False,exc))
            finally:done.set()
        threading.Thread(target=work,daemon=True).start()
        while not done.wait(.05):
            if cancel.is_set():break
        if cancel.is_set():
            sock=transport.get('socket')
            if sock is not None:
                try:sock.shutdown(socket.SHUT_RDWR)
                except OSError:pass
            if transport.get('started') and path=='/api/chat':
                from .ollama_runtime import stop_runner
                if not stop_runner(self.host,self.port):
                    raise LocalError('cancel_unconfirmed','요청 연결은 끊었지만 추론 프로세스 종료를 확인하지 못했습니다.')
                done.wait(1)
            check_cancelled(cancel)
        ok,value=outcome[0]
        if not ok:raise value
        return value

    def _request(self,path,payload=None,cancel=None,transport=None):
        timeout=self.config.get('timeout_seconds',180)
        conn=http.client.HTTPConnection(self.host,self.port,timeout=min(timeout,2))
        try:
            conn.connect()
            conn.sock.settimeout(timeout)
            if transport is not None:transport['socket']=conn.sock
            check_cancelled(cancel)
            body=json.dumps(payload,ensure_ascii=False).encode('utf-8') if payload is not None else None
            if transport is not None:transport['started']=True
            conn.request('POST' if body else 'GET',path,body,{'Content-Type':'application/json'})
            resp=conn.getresponse();data=resp.read(8_000_001)
            if len(data)>8_000_000:raise LocalError('response_too_large','응답 크기 초과')
            if resp.status>=300:
                msg=data.decode('utf-8','replace').lower()
                kind='model_missing' if resp.status==404 else ('oom' if any(s in msg for s in ('memory','oom','cuda')) else 'http_error')
                raise LocalError(kind,f'로컬 서버 오류: {kind} (HTTP {resp.status})')
            return json.loads(data)
        except (TimeoutError,socket.timeout) as e:raise LocalError('timeout','로컬 모델 시간 제한 초과') from e
        except OSError as e:raise LocalError('server_unavailable','로컬 Ollama 서버에 연결할 수 없습니다.') from e
        except json.JSONDecodeError as e:raise LocalError('invalid_json','서버가 올바른 JSON을 반환하지 않았습니다.') from e
        finally:conn.close()

    def generate(self,messages,keep_alive=None,cancel=None):
        # 설치된 로컬 가중치인지 먼저 확인합니다. pull/클라우드 전환은 하지 않습니다.
        show=self.request('/api/show',{'model':self.config['model']},cancel=cancel)
        if show.get('remote_host') or show.get('remote_model') or not show.get('details',{}).get('parameter_size'):
            raise LocalError('nonlocal_model','로컬 가중치 모델임을 확인할 수 없습니다.')
        start=time.monotonic()
        data=self.request('/api/chat',dict(model=self.config['model'],messages=messages,stream=False,format=SCHEMA,think=False,
             keep_alive=self.config.get('keep_alive',0) if keep_alive is None else keep_alive,
             options={k:self.config[k] for k in ('num_ctx','num_predict','temperature')}),cancel=cancel)
        self.metrics={k:data.get(k) for k in ('total_duration','load_duration','prompt_eval_count','prompt_eval_duration','eval_count','eval_duration','done_reason')}
        self.metrics['wall_seconds']=time.monotonic()-start
        if data.get('done_reason')=='length':raise LocalError('truncated_output','출력 토큰 제한으로 답안이 잘렸습니다.')
        try:return json.loads(data['message']['content'])
        except (ValueError,KeyError,TypeError) as e:raise LocalError('invalid_json','모델 JSON 형식 오류') from e

    def resident_vram_mib(self):
        from .ollama_runtime import owned_server,owned_runners
        server=owned_server(self.host,self.port)
        if server is None:return 0
        import psutil
        try:
            if not owned_runners(server):return 0
            models=self.request('/api/ps').get('models',[])
            if len(models)!=1:return 0
            model=models[0]
            if model.get('name',model.get('model'))!=self.config['model']:return 0
            if model.get('context_length',0)<self.config['num_ctx']:return 0
            return max(0,min(4096,int(model.get('size_vram',0)/1024**2)))
        except (OSError,LocalError,ValueError,TypeError,psutil.Error):return 0

    def unload(self):
        return self.request('/api/generate',{'model':self.config['model'],'keep_alive':0})
