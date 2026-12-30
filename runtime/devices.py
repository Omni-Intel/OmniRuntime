"""Wave local SDK v2. Metadata only. Public dataset never treated as live input."""
import secrets,time,threading
import device_profiles
from pathlib import Path
from runtime_signal import quality
from emotion_studio import Recording
from acquisition import Sources
from device_adapter import BLEAdapter
BASE=Path(__file__).resolve().parent
REG=device_profiles.registry()
def clip(folder=BASE/'musmet'):
    spec=device_profiles.get(device_profiles.MUSMET)
    r=Recording(folder)
    p=r.plan
    if (p['dataset']!='MUSMET' or p['license']!=spec['license'] or spec['doi'] not in p['credit']
      or p['sha256']!=spec['clip_sha256'] or p['hz']!=spec['hz'] or p['channels']!=spec['channels'] or r.source!='replay'):
        raise ValueError('回放文件不匹配')
    return r

def summary(src):
    rt=src.active();scope=rt.monitor
    with scope.lock:
        f=scope.read(scope.epoch,max(0,scope.cursor-int(scope.hz or 250)),'cleaned')
        sites={v:k for k,v in ((scope.montage or {}).get('sites') or {}).items()}
        rows=quality(f.get('flags',[]),f['names'])
        status='未知' if not rows else '良好'
        for item in rows:
            item['site']=sites.get(item['name'])
            item['quality']='断开' if f['stale'] else '检查中' if 'settling' in item['reasons'] else '较差' if not item['valid'] or item['score']<.5 else '一般' if item['score']<.8 else '良好'
            if item['quality'] in ('断开','较差'):status=item['quality']
            elif status=='良好' and item['quality']!='良好':status=item['quality']
        return dict(channels=rows,overall=status,epoch=f['epoch'],cursor=f['cursor'])

class Discovery:
    # Board.discover may use its entire 10s window. Allow for driver load,
    # OS permission and dispatch overhead, without accepting any late result.
    def __init__(self,scan=None,timeout=25):
        self.lock=threading.Lock();self.job='';self.result=[];self.status='idle'
        self.timeout=timeout;self.worker=None
        self.adapter=BLEAdapter()
        self.scan=scan or self.ble
    def ble(self):
        src=Sources()
        try:
            return self.adapter.discover(src)
        finally:src.close()
    def take(self,job,d):
        with self.lock:
            if not job or self.job!=job or self.status!='found' or not any(x['id']==d for x in self.result):raise PermissionError()
            return self.adapter.take(d)
    def poll(self,op,job=''):
        with self.lock:
            if job and self.job!=job:raise PermissionError('扫描会话已变化')
            if self.status=='scanning' and time.monotonic()>=self.end:self.status='timeout'
            if op=='scan.cancel':self.status='cancelled';self.result=[];self.adapter.records.clear()
            elif op=='scan.start' and self.status!='scanning':
                if self.worker and self.worker.is_alive():return {'state':'busy','results':[]}
                self.status='scanning';self.result=[];self.end=time.monotonic()+self.timeout
                self.job=secrets.token_hex(12);self.worker=threading.Thread(target=self.work,args=(self.job,),daemon=True);self.worker.start()
            return dict(job=self.job,state=self.status,results=self.result)
    def work(self,job):
        try:
            res=self.scan();state='found' if res else 'empty'
        except PermissionError:res=[];state='permission'
        except TimeoutError:res=[];state='timeout'
        except Exception:res=[];state='error'
        with self.lock:
            if self.status=='scanning' and self.job==job:
                if time.monotonic()>=self.end:self.status='timeout'
                else:self.result=res;self.status=state
