import json,threading,time
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import pytest
from matlab_agent.client import OllamaClient,LocalError
from matlab_agent.config import load_config

@pytest.fixture
def server():
    class H(BaseHTTPRequestHandler):
        code=200;body={};delay=0
        def log_message(self,*a):pass
        def do_GET(self):
            time.sleep(self.delay);self.send_response(self.code);self.end_headers()
            try:self.wfile.write(self.body if isinstance(self.body,bytes) else json.dumps(self.body).encode())
            except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError):pass
    s=ThreadingHTTPServer(('127.0.0.1',0),H);t=threading.Thread(target=s.serve_forever,daemon=True);t.start()
    yield s,H
    s.shutdown();s.server_close()

@pytest.mark.parametrize('status,body,kind',[(404,{'error':'missing'},'model_missing'),(500,{'error':'out of memory'},'oom'),(503,{'error':'busy'},'http_error'),(200,b'not-json','invalid_json')])
def test_http_failures(server,status,body,kind):
    s,h=server;h.code=status;h.body=body;c=OllamaClient(dict(load_config(),base_url=f'http://127.0.0.1:{s.server_port}'))
    with pytest.raises(LocalError) as e:c.request('/api/version')
    assert e.value.kind==kind
def test_timeout(server):
    s,h=server;h.delay=.2;c=OllamaClient(dict(load_config(),base_url=f'http://127.0.0.1:{s.server_port}',timeout_seconds=.03))
    with pytest.raises(LocalError) as e:c.request('/api/version')
    assert e.value.kind=='timeout'
def test_unavailable(monkeypatch):
    import http.client
    def refused(*a,**kw):raise ConnectionRefusedError('refused')
    monkeypatch.setattr(http.client.HTTPConnection,'connect',refused)
    c=OllamaClient(dict(load_config(),base_url='http://127.0.0.1:1',timeout_seconds=.1))
    with pytest.raises(LocalError) as e:c.request('/api/version')
    assert e.value.kind=='server_unavailable'

def test_cancel_interrupts_blocked_http_receive(server):
    s,h=server;h.delay=1.5;h.body={'ok':True}
    c=OllamaClient(dict(load_config(),base_url=f'http://127.0.0.1:{s.server_port}'))
    cancel=threading.Event();timer=threading.Timer(.1,cancel.set);timer.start();start=time.monotonic()
    with pytest.raises(LocalError) as error:c.request('/api/version',cancel=cancel)
    timer.join()
    assert error.value.kind=='cancelled' and time.monotonic()-start<.8
