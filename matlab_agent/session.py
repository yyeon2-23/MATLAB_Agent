from dataclasses import dataclass

@dataclass
class Session:
    request_id:int=0
    busy:bool=False
    state:str='IDLE'
    latest:str=''
    clipboard_sequence:int=0
    active_request_id:int|None=None

    def begin(self):
        if self.busy:return None
        self.request_id+=1;self.busy=True;self.state='CAPTURING';self.latest=''
        self.active_request_id=self.request_id
        return self.request_id

    def cancel(self):
        if self.state=='CANCELLING':return
        self.request_id+=1;self.state='CANCELLING'
        # 서버 응답이 끝나기 전에는 busy를 해제하지 않습니다.

    def complete(self,rid,answer,current_sequence):
        if rid!=self.active_request_id:return False
        self.busy=False;self.active_request_id=None
        if rid!=self.request_id:
            if self.state=='CANCELLING':self.state='CANCELLED'
            return False
        self.state=answer['status'].upper()
        if answer['status']!='ready':return False
        self.latest=answer['code']
        return current_sequence==self.clipboard_sequence
