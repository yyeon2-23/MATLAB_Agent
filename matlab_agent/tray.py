import json,os,sys,threading,subprocess
from PySide6.QtCore import QObject,Signal,QLockFile,QTimer
from PySide6.QtGui import QIcon,QPixmap,QPainter,QColor,QFont
from PySide6.QtWidgets import QApplication,QSystemTrayIcon,QMenu,QMessageBox,QDialog,QVBoxLayout,QCheckBox,QPushButton,QLabel,QComboBox,QWidget
from .config import ROOT,load_config
from .request_worker import ProcessAgent as Agent
from .autostart import autostart
from .client import LocalError
from .session import Session
from .script_context import ScriptLocator
from .capture_win import Capture,HotkeyFilter,sequence,write_text_if_unchanged
from .diagnostics import BUILD,event,exception,setup_logging,timestamp,write_status
from .busy_pointer import BusyPointer
from .processes import hidden_process_options
from .hotkeys import hotkey_spec,hotkey_label
from .live_capture import pointer_request,capture as capture_live
from .cancellation import check_cancelled
from .gpu_release import prepare_gpu,workspace_snapshot

class Bridge(QObject):
    done=Signal(int,object)
    state=Signal(int,str)

class Tray:
    def __init__(self,app,config):
        self.started_at=timestamp();self.last_hotkey_at=None;self.error_code='';self.smoke=os.environ.get('MATLAB_AGENT_SMOKE_TEST')=='1'
        self.busy_pointer=BusyPointer();self.processing_request_id=None
        self.app=app;self.config=config;self.session=Session();self.cancel_event=threading.Event();self.message='MATLAB 코드 영역 위에 마우스를 놓고 '+hotkey_label(config);self.closing=False
        self.agent=Agent(config);self.scripts=ScriptLocator(config);self.bridge=Bridge();self.bridge.done.connect(self.finished);self.bridge.state.connect(self.progress)
        self.clipboard_owner=QWidget();self.clipboard_owner_id=int(self.clipboard_owner.winId())
        self.capture=Capture(app.clipboard(),config['matlab_exe'],hotkey_spec(config)[1]);self.capture.captured.connect(self.captured);self.capture.failed.connect(self.failed_capture);self.capture.guidance.connect(self.capture_guidance)
        pix=QPixmap(64,64);pix.fill(QColor('#173b52'));p=QPainter(pix);p.setPen(QColor('#71e3ca'));p.setFont(QFont('Segoe UI',28,QFont.Weight.Bold));p.drawText(pix.rect(),0x84,'M');p.end()
        self.icon=QSystemTrayIcon(QIcon(pix));menu=QMenu();self.menu=menu
        for title,callback in [('상태 보기',self.status),('최근 답안 복사',self.copy_latest),('현재 요청 취소',self.cancel),('설정',self.settings),('환경 재진단',self.doctor),('오류 로그 열기',self.open_log),('종료',self.quit)]:menu.addAction(title,callback)
        self.icon.setContextMenu(menu);self.icon.activated.connect(lambda reason:self.status() if reason==QSystemTrayIcon.ActivationReason.DoubleClick else None);self.icon.messageClicked.connect(self.status);self.icon.show()
        self.hotkey=HotkeyFilter(self.trigger,*hotkey_spec(config));app.installNativeEventFilter(self.hotkey)
        try:self.hotkey.register()
        except OSError as e:
            self.session.state='ERROR';self.error_code='hotkey_conflict';self.message=str(e)+' 설정에서 대체 단축키를 선택하세요.'
            self.icon.showMessage('단축키 충돌',self.message)
        event('hotkey_registration',registered=self.hotkey.registered,modifiers=self.hotkey.modifiers,key=self.hotkey.key)
        self.update()
    def update(self):
        loading=not self.closing and self.session.busy and self.processing_request_id==self.session.request_id
        self.busy_pointer.set_initial_analysis(loading and self.session.state=='ANALYZING_SCRIPT')
        self.busy_pointer.set_active(loading)
        hotkey=hotkey_label(self.config)
        detail=self.error_code or hotkey
        self.icon.setToolTip(('MATLAB 로컬 도우미 | '+self.session.state+' | '+detail+'\n'+self.message)[:127])
        write_status({'build':BUILD,'pid':os.getpid(),'started_at':self.started_at,'updated_at':timestamp(),
                      'state':self.session.state,'busy':self.session.busy,'loading_visible':self.busy_pointer.active,'error_code':self.error_code,
                      'last_hotkey_at':self.last_hotkey_at,'hotkey':hotkey,'hotkey_registered':self.hotkey.registered,
                      'input_mode':self.config.get('input_mode','pointer'),
                      'loading_style':'windows_wait' if loading else None,
                      'loading_color':None,
                      'backend':self.config.get('inference_backend','ollama'),'frozen':bool(getattr(sys,'frozen',False))},self.smoke)
    def trigger(self):
        self.last_hotkey_at=timestamp();event('hotkey_received',busy=self.session.busy)
        if self.session.busy:self.cancel();return
        rid=self.session.begin()
        if rid is None:self.update();self.icon.showMessage('처리 중','기존 요청이 끝난 뒤 다시 시도하세요.');return
        if self.config.get('input_mode','pointer')=='pointer':
            self.start_pointer(rid);return
        self.error_code='';self.message='선택 내용을 복사하고 있습니다. 단축키를 놓아주세요.'
        self.rid=rid;self.cancel_event=threading.Event();self.update();self.capture.start()
        # 선택 복사를 기다리는 동안 활성 파일·폴더 구조를 미리 읽어 둔다.
        threading.Thread(target=self.scripts.prefetch,daemon=True).start()
    def start_pointer(self,rid):
        self.rid=rid;self.cancel_event=threading.Event();self.error_code=''
        try:request=pointer_request(self.config['matlab_exe'])
        except LocalError as exc:
            self.failed_capture(exc.kind+': '+str(exc));return
        self.session.clipboard_sequence=request['sequence']
        self.processing_request_id=rid;self.session.state='LOCATING_REGION'
        self.message='마우스 아래 코드 영역과 라이브 스크립트를 읽고 있습니다.';self.update()
        cancel=self.cancel_event
        def work():
            try:
                snapshot=capture_live(request,self.config['matlab_exe'],cancel)
                check_cancelled(cancel)
                self.bridge.state.emit(rid,'RELEASING_GPU')
                prepare_gpu(self.config,request['hwnd'],cancel)
                snapshot['workspace']=workspace_snapshot(self.config,request['hwnd'],snapshot['path'],cancel)
                if not self.agent.memory.has_live(snapshot['path']):
                    self.bridge.state.emit(rid,'ANALYZING_SCRIPT')
                result=self.agent.solve_snapshot(snapshot,cancel,lambda state:self.bridge.state.emit(rid,state))
                if result.get('status')=='ready':
                    workspace_snapshot(self.config,request['hwnd'],snapshot['path'],cancel)
            except Exception as exc:
                kind=exception('pointer_solve',exc)
                message=str(exc) if isinstance(exc,LocalError) else '코드 영역 처리 중 오류가 발생했습니다 ('+kind+').'
                result={'status':'error','code':'','notes':[message],'missing_context':[],'source_ids':[],'error_kind':kind}
            self.bridge.done.emit(rid,result)
        self.worker=threading.Thread(target=work,daemon=True);self.worker.start()
    def captured(self,text,seq):
        rid=self.rid;self.session.clipboard_sequence=seq;event=self.cancel_event
        from .capture_win import foreground
        matlab_hwnd=foreground()
        self.processing_request_id=rid;self.update()
        def work():
            try:script=self.scripts.resolve(text)
            except Exception as e:exception('script_context',e);script=None
            try:
                self.bridge.state.emit(rid,'RELEASING_GPU')
                prepare_gpu(self.config,matlab_hwnd,event)
                workspace=workspace_snapshot(self.config,matlab_hwnd,str(script.path) if script else None,event)
                if script is not None:script.workspace=workspace
                result=self.agent.solve(text,event,lambda state:self.bridge.state.emit(rid,state),script=script)
                if result.get('status')=='ready':
                    workspace_snapshot(self.config,matlab_hwnd,str(script.path) if script else None,event)
            except Exception as e:
                kind=exception('solve',e)
                message=str(e) if isinstance(e,LocalError) else '내부 오류가 발생했습니다 ('+kind+'). 오류 로그에서 위치를 확인할 수 있습니다.'
                result={'status':'error','code':'','notes':[message], 'missing_context':[],'source_ids':[],'error_kind':kind}
            self.bridge.done.emit(rid,result)
        self.worker=threading.Thread(target=work,daemon=True);self.worker.start()
    def progress(self,rid,state):
        if state=='RELEASING_GPU' and rid==self.session.request_id:
            self.session.state=state;self.message='GPU 점유 상태를 확인하고, 필요하면 MATLAB 결과를 CPU로 보존한 뒤 메모리를 해제합니다.';self.update();return
        if rid==self.session.request_id:
            self.session.state=state;event('request_stage',request=rid,state=state)
            self.message={'LOCATING_REGION':'마우스 아래 코드 영역을 찾고 있습니다.','ANALYZING_SCRIPT':'처음 보는 스크립트의 전체 문제와 문맥을 분석하고 있습니다.','READING_SCRIPT':'전체 라이브 스크립트의 문제를 정리하고 파일별 기억을 확인하고 있습니다.','RETRIEVING':'수업 자료를 검색하고 있습니다.','CHECKING_RESOURCES':'GPU 사용률과 여유 메모리를 확인하고 있습니다.','GENERATING':'로컬 모델이 해당 코드 영역의 코드를 생성하고 있습니다.','GENERATING_BASE_REPAIR':'QLoRA 검사 실패: 로컬 기본 모델로 한 번 교정하고 있습니다.','VALIDATING':'응답과 MATLAB 정적 분석을 검사하고 있습니다.'}.get(state,state);self.update()
    def finished(self,rid,answer):
        was_active=rid==self.session.active_request_id
        copy=self.session.complete(rid,answer,sequence())
        if rid!=self.session.request_id:
            if not was_active:return
            confirmed=answer.get('error_kind') not in ('cancel_failed','cancel_unconfirmed')
            self.error_code='' if confirmed else answer['error_kind']
            self.session.state='CANCELLED' if confirmed else 'ERROR'
            self.message=('강제 중단 완료. 답안을 복사하지 않았습니다. '+hotkey_label(self.config)+'로 새 요청을 시작하세요.'
                          if confirmed else '요청은 취소했지만 계산 종료를 확인하지 못했습니다. 상태와 오류 로그를 확인하세요.')
            event('request_cancel_completed',request=rid,confirmed=confirmed)
            self.capture.restore();self.update()
            if not self.closing:self.icon.showMessage('MATLAB 도우미: '+self.session.state,self.message)
            if self.closing:self.app.quit()
            return
        if copy:
            copy=write_text_if_unchanged(answer['code'],self.session.clipboard_sequence,self.clipboard_owner_id)
        if copy:
            self.capture.snapshot=None
            self.message=('같은 파일에서 이미 만든 답안의 해당 소문제 코드를 바로 복사했습니다. 다시 생성하려면 같은 선택으로 한 번 더 누르세요.'
                          if answer.get('from_memory') else '코드만 복사했습니다. 실행 정답 검증은 별도입니다.')
            if answer.get('script'):self.message+='\n파일: '+os.path.basename(answer['script'])
            if answer.get('region'):
                self.message=f"전체 {answer['problem_count']}개 코드 영역 중 {answer['region']}번 영역의 코드를 복사했습니다. 해당 영역에 붙여넣으세요.\n"+('같은 스크립트의 문제 정리를 재사용했습니다.' if answer.get('script_memory_reused') else '전체 스크립트의 문제 정리를 기억했습니다.')
        elif answer['status']=='ready':
            self.capture.snapshot=None;self.message='사용자의 새 클립보드를 보존했습니다. 최근 답안 복사를 누르세요.'
        else:
            self.capture.restore();self.message='\n'.join(answer.get('missing_context',[])+answer.get('notes',[])) or '응답 검사 실패'
            if answer['status']=='error':
                self.error_code=answer.get('error_kind','validation_failed')
                attempts=answer.get('validation',{}).get('attempts',[])
                if attempts:self.message+='\n'+'\n'.join(attempts[-1].get('errors',[])[:4])
            self.message='새 답안이 생성되지 않았습니다. 이전 클립보드 내용을 보존했습니다.\n'+self.message
        if answer.get('base_repair_used') and answer['status']=='ready':self.message+='\nQLoRA 검사 실패 후 로컬 기본 모델이 교정한 답안입니다.'
        event('request_finished',request=rid,state=self.session.state,copied=copy,error_code=self.error_code,base_repair_used=answer.get('base_repair_used',False))
        self.update();self.icon.showMessage('MATLAB 도우미: '+self.session.state,self.message)
        if self.closing:self.app.quit()
    def failed_capture(self,message):
        self.session.active_request_id=None
        self.session.busy=False;self.session.state='ERROR';self.error_code=message.split(':',1)[0];self.message='새 답안이 생성되지 않았습니다. 이전 클립보드 내용을 보존했습니다.\n'+message
        event('request_capture_failed',request=self.session.request_id,kind=self.error_code)
        self.update();self.icon.showMessage('입력 수집 중단',self.message)
    def capture_guidance(self,message):
        self.message=message;self.update();self.icon.showMessage('MATLAB에서 직접 Ctrl+C',message)
    def cancel(self):
        if not self.session.busy:return
        if self.session.state=='CANCELLING':
            self.icon.showMessage('중단 처리 중','추론 프로세스 종료를 확인하고 있습니다.');return
        capturing=self.session.state=='CAPTURING';self.cancel_event.set();self.session.cancel();self.capture.cancel()
        if capturing:self.session.busy=False;self.session.active_request_id=None;self.session.state='CANCELLED'
        self.message='선택 수집을 취소했습니다.' if capturing else '요청한 추론과 검사를 강제 중단하고 있습니다.'
        event('request_cancelled',stop_pending=not capturing);self.update()
        if not self.closing:self.icon.showMessage('요청 중단',self.message)
    def copy_latest(self):
        if self.session.latest:self.app.clipboard().setText(self.session.latest);self.message='최근 답안 코드를 복사했습니다.'
        else:self.message='아직 준비된 답안이 없습니다.'
        self.icon.showMessage('MATLAB 도우미',self.message)
    def status(self):QMessageBox.information(None,'MATLAB 로컬 도우미',f'{self.session.state}\n{self.message}\n\n단축키 등록: {"정상" if self.hotkey.registered else "실패"}\n최근 단축키 수신: {self.last_hotkey_at or "없음"}\n모델: {"문서 QLoRA (실험)" if self.config.get("inference_backend")=="lora" else (self.config["model"]+(" / llama-server "+self.config.get("llama_spec_type","ngram-simple") if self.config.get("inference_backend")=="llamacpp" else " / Ollama"))}\nMATLAB: {self.config["matlab_release"]}\n버전: {BUILD}\n자동 붙여넣기/코드 실행 없음')
    def settings(self):
        if self.session.busy:self.icon.showMessage('설정 보류','현재 요청을 마친 뒤 설정을 변경하세요.');return
        d=QDialog();d.setWindowTitle('MATLAB 도우미 설정');layout=QVBoxLayout(d)
        layout.addWidget(QLabel('상세 모델/문맥 설정: config.json\n변경 후 앱을 다시 시작하세요.\nWindows 클립보드 기록·동기화는 별도 설정입니다.'))
        box=QCheckBox('Windows 로그인 시 자동 시작');box.setChecked(self.config.get('autostart',False));layout.addWidget(box)
        alternative=QComboBox()
        for label,value in [('Ctrl+Q',[2,0x51]),('Alt+M (MATLAB R2026a Home 키와 중복)',[1,0x4D]),('Ctrl+Alt+M',[3,0x4D]),('Ctrl+Alt+Shift+M',[7,0x4D])]:alternative.addItem(label,value)
        alternative.setCurrentIndex(alternative.findData(list(hotkey_spec(self.config))));layout.addWidget(alternative)
        backend=QComboBox();backend.addItem('가속 모델(llama-server n-gram) + 강의 검색','llamacpp');backend.addItem('기본 모델(Ollama) + 강의 검색','ollama');backend.addItem('MATLAB 문서 QLoRA + 검색 (실험)','lora')
        backend.setCurrentIndex(backend.findData(self.config.get('inference_backend','ollama')));layout.addWidget(backend)
        input_mode=QComboBox();input_mode.addItem('마우스 위치의 코드 영역 (드래그 없음)','pointer');input_mode.addItem('선택 텍스트 복사 (기존 방식)','selection')
        input_mode.setCurrentIndex(input_mode.findData(self.config.get('input_mode','pointer')));layout.addWidget(input_mode)
        if self.config.get('lora_repair_with_base',False):layout.addWidget(QLabel('QLoRA 검사 실패 시 로컬 기본 모델로 1회 교정합니다.'))
        save=QPushButton('저장');layout.addWidget(save)
        def commit():
            new_config=dict(self.config,inference_backend=backend.currentData(),input_mode=input_mode.currentData())
            try:new_agent=Agent(new_config)
            except Exception as e:QMessageBox.warning(d,'모델 변경 실패',str(e));return
            previous=(self.hotkey.modifiers,self.hotkey.key)
            self.hotkey.close();self.hotkey.modifiers,self.hotkey.key=alternative.currentData()
            try:self.hotkey.register()
            except OSError as error:
                event('hotkey_change_rejected',modifiers=self.hotkey.modifiers,key=self.hotkey.key)
                self.hotkey.modifiers,self.hotkey.key=previous
                try:
                    self.hotkey.register();self.error_code='';self.session.state='IDLE'
                    self.message='새 단축키가 충돌하여 기존 단축키를 유지했습니다.'
                except OSError:
                    self.error_code='hotkey_conflict';self.session.state='ERROR';self.message='기존 단축키 재등록도 실패했습니다. 다른 단축키를 선택하세요.'
                self.update();QMessageBox.warning(d,'단축키 변경 실패',str(error)+'\n'+self.message);return
            new_agent.memory=self.agent.memory  # 모델을 바꿔도 파일별 풀이 기억은 유지
            self.config.update(new_config);self.agent=new_agent
            autostart(box.isChecked());self.config['autostart']=box.isChecked();self.config['hotkey_modifiers'],self.config['hotkey_key']=alternative.currentData()
            self.capture.hotkey_key=self.hotkey.key
            self.session.state='IDLE';self.error_code='';self.message='단축키 설정을 적용했습니다.'
            event('hotkey_registration',registered=self.hotkey.registered,modifiers=self.hotkey.modifiers,key=self.hotkey.key)
            self.update();(ROOT/'config.json').write_text(json.dumps(self.config,ensure_ascii=False,indent=2),encoding='utf-8');d.accept()
        save.clicked.connect(commit);d.exec()
    def doctor(self):
        if self.session.busy:self.icon.showMessage('진단 보류','현재 요청 완료 후 실행하세요.');return
        subprocess.Popen([str(ROOT/'.venv/Scripts/python.exe'),'-m','matlab_agent','doctor'],cwd=ROOT,**hidden_process_options())
        self.icon.showMessage('환경 진단','reports 폴더에서 결과를 확인하세요.')
    def open_log(self):os.startfile(str(ROOT/'logs/app.log'))
    def quit(self):
        self.busy_pointer.set_active(False)
        self.closing=True;self.hotkey.close();self.cancel();self.icon.hide()
        if not self.session.busy:self.app.quit()
    def unhandled_exception(self,exc_type,exc,tb):
        kind=exception('ui_callback',exc)
        self.cancel_event.set();self.session.cancel()
        try:self.capture.cancel()
        except Exception as restore_error:exception('clipboard_restore',restore_error)
        self.session.busy=bool(getattr(self,'worker',None) and self.worker.is_alive())
        self.session.state='ERROR';self.error_code='ui_'+kind
        self.message='처리 중 오류가 발생했습니다 ('+kind+'). 오류 로그에 위치를 기록했습니다.'
        self.update();self.icon.showMessage('도우미 오류',self.message)

def run(config):
    if os.name!='nt':raise RuntimeError('Windows 사용자 세션 전용입니다.')
    smoke=os.environ.get('MATLAB_AGENT_SMOKE_TEST')=='1'
    if smoke:config=dict(config,hotkey_modifiers=7,hotkey_key=0x4D,inference_backend=os.environ.get('MATLAB_AGENT_SMOKE_BACKEND',config.get('inference_backend','ollama')))
    setup_logging()
    event('app_starting',build=BUILD,pid=os.getpid(),backend=config.get('inference_backend'),smoke=smoke)
    app=QApplication.instance() or QApplication(sys.argv[:1]);app.setQuitOnLastWindowClosed(False)
    lock=QLockFile(str(ROOT/('.runtime/tray-smoke.lock' if smoke else '.runtime/tray.lock')));lock.setStaleLockTime(0)
    if not lock.tryLock(0):event('duplicate_instance');return 2
    tray=Tray(app,config)
    previous_hook=sys.excepthook;sys.excepthook=tray.unhandled_exception
    event('app_ready',pid=os.getpid(),hotkey_registered=tray.hotkey.registered)
    if not smoke and tray.hotkey.registered:
        tray.icon.showMessage('MATLAB 도우미 준비됨',tray.message)
    if smoke:
        def smoke_done():
            report={'status':'passed' if tray.hotkey.registered else 'failed','build':BUILD,'hotkey_registered':tray.hotkey.registered,'hotkey_modifiers':tray.hotkey.modifiers,'hotkey_key':tray.hotkey.key,'tray_visible':tray.icon.isVisible(),'frozen':bool(getattr(sys,'frozen',False)),'backend':config.get('inference_backend'),'workspace':str(ROOT)}
            (ROOT/'reports/packaged_qlora_smoke.json').write_text(json.dumps(report,indent=2),encoding='utf-8');tray.quit()
        QTimer.singleShot(1200,smoke_done)
    try:return app.exec()
    finally:
        sys.excepthook=previous_hook;tray.busy_pointer.close();tray.hotkey.close();tray.capture.cancel();tray.icon.hide()
        tray.session.state='STOPPED';tray.update();event('app_stopped',pid=os.getpid());lock.unlock()
