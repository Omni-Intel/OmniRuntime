"""Private embedded Omni EEG Runtime. No sockets, cloud account, recordings or grants on disk."""
import sys, os, time, json, re, threading, tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from acquisition import Sources
from devices import summary,clip
from device_adapter import BLEAdapter
import secrets
import runtime_sources
from runtime_control import Stream
from model_profiles import CONTROL_MIN_HZ, CONTROL_SITES

KEY=re.compile(r'[a-z][a-z0-9-]*(?:\.[a-z][a-z0-9-]*){2,6}/[0-9]{1,5}\.[0-9]{1,5}\.[0-9]{1,5}/[0-9a-f]{64}')
def match(c,e):
    sites=(c.get('montage') or {}).get('sites',{})
    missing=[p for p in CONTROL_SITES if p not in sites]
    if c['stale']:return '没有新信号，请重新连接'
    if missing:return '未确认 '+ '、'.join(missing)+'，请检查设备佩戴位置或换设备'
    if c['hz']<CONTROL_MIN_HZ:return f'采样不足 {CONTROL_MIN_HZ} Hz，请换设备'
    if not e or e.get('state') in ('reject','unavailable'):return '信号不稳定，请检查佩戴或重新连接'
    if e.get('progress',0)<5:return '正在检查信号'
    if e.get('remaining_ms',0)<=0:return '没有新信号，请重新连接'
    if e.get('signal_quality')!='usable' or e.get('positions')!=list(CONTROL_SITES):return '信号不符合应用要求'
    return ''

class Station:
    def __init__(self,folder):
        self.src=Sources();self.src.embedded=True
        self.lock=threading.RLock()
        self.file=Path(folder)/'devices.json'
        try:self.history=json.loads(self.file.read_text())
        except Exception:self.history=[]
        if not isinstance(self.history,list):self.history=[]
        self.event={};self.grant=None;self.label='';self.quit=threading.Event()
        self.mapping=None;self.token=None;self.confirmed=False
        self.last=0;self.current=None
        self.thread=threading.Thread(target=self.pump,daemon=True)
        self.thread.start()
    def pump(self):
        reader=Stream()
        while not self.quit.wait(.08):
            with self.lock:
                if not self.src.runtime:continue
                try:
                    e=reader.read(self.src)
                    self.event=e;self.last=time.monotonic()
                    if self.grant and (self.grant[1]!=self.identity() or match(self.src.capabilities(),e)):
                        self.grant=None
                except Exception:self.event={};self.grant=None
    def identity(self):
        return tuple(self.event.get(k) for k in ('source','session','epoch','generation'))
    def status(self):
        with self.lock:
            result=dict(ready=False,history=self.history,label=self.label,sites=[],hz=0,virtual=False,
                        reason='未连接设备',connected=False,channels=[],overall='未连接',mapping_confirmed=False)
            if not self.src.runtime:return result
            try:
                c=self.src.capabilities()
                detail=summary(self.src)
                if c['epoch']!=detail['epoch']:return dict(result,reason='设备布局已变化，请重新检查')
            except PermissionError:return dict(result,reason=self.src.message)
            reason=match(c,self.event)
            if not reason and time.monotonic()-self.last>.35:reason='信号已中断'
            result.update(detail)
            mont=c.get('montage') or {}
            sites=[row['site'] for row in result['channels'] if row['site']]
            connected=not c['stale'] and bool(result['channels']) and result['overall']!='断开'
            if result['overall'] in ('未知','检查中'):reason='正在检查通道质量'
            if result['overall'] in ('较差','断开'):reason='信号质量较差，请重新检查设备'
            if c['source']=='replay':reason='公开回放未核实 '+'、'.join(CONTROL_SITES)+'，仅供查看质量'
            result['provenance']=c['source']
            if c['source']=='virtual':
                result['mapping_confirmed']=connected and bool(sites)
                missing=[p for p in CONTROL_SITES if p not in sites]
                if not sites:reason='模拟设备点位与通道声明不一致'
                elif missing and result['overall'] in ('良好','一般'):
                    reason='当前设备可按点位读取，内置控制模型缺少 '+'、'.join(missing)
            if c['source']=='sdk':
                identity=(c['session'],c['epoch'],c['hz'],tuple(sorted((mont.get('sites') or {}).items())))
                if self.mapping!=identity or not connected or not sites:
                    self.mapping=identity;self.token=None;self.confirmed=False;self.grant=None
                if connected and sites and mont.get('evidence')=='fixed' and c['hz'] in (250,500,1000):
                    if not self.confirmed:
                        self.token=self.token or secrets.token_hex(24)
                        result['mapping_token']=self.token
                        reason='请核对实际佩戴点位并确认'
                    else:result['mapping_confirmed']=True
                elif not mont or mont.get('evidence')!='fixed':
                    reason='未绑定电极点位，仅共享通道质量。放大器未接电极时不能解读脑状态。'
                else:reason='设备点位或采样率不可用，请检查连接。'

            if not connected:reason='没有新信号，请重新连接'
            result.update(ready=not reason and result['mapping_confirmed'],sites=sites,hz=c['hz'],
                          virtual=c['simulated'],reason=reason,connected=connected,progress=self.event.get('progress',0))
            if (sites or c['source']=='replay') and c['hz'] and connected:
                entry={k:result[k] for k in ('label','sites','hz','virtual')}
                if self.current!=entry:
                    self.current=entry
                    self.history=[entry]+[x for x in self.history if isinstance(x,dict) and x.get('label')!=self.label][:7]
                    try:
                        self.file.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
                        with tempfile.NamedTemporaryFile('w',dir=self.file.parent,delete=False) as f:json.dump(self.history,f)
                        os.replace(f.name,self.file)
                    except OSError:pass
            result['history']=self.history
            return result
    def connect_ble(self,d,item):
        with self.lock:
            self.label=BLEAdapter.display(item,d)
            BLEAdapter.connect(self.src,item)
    def command(self,op,key=''):
        with self.lock:
            if op=='status':return self.status()
            if op=='confirm.mapping':
                state=self.status()
                if not key or not state.get('connected') or key!=state.get('mapping_token'):raise PermissionError()
                self.confirmed=True;self.token=None
                return self.status()
            if op=='stop':self.grant=None;return True
            if op=='disconnect':
                self.grant=None;self.src.change({'mode':'stop'});self.event={};self.label='';return True
            if op=='forget':
                self.history=[];self.file.unlink(missing_ok=True);return True
            if op=='connect':
                self.grant=None
                if key in runtime_sources.SYNTHETIC:
                    if self.src.recording:
                        self.src.change({'mode':'stop'})
                        self.src.recording=None
                    self.src.change(dict(mode='virtual',device_id=key,profile='game'))
                    self.label='随机模拟 · '+runtime_sources.SYNTHETIC[key]['model']
                elif key=='musmet':
                    r=clip()
                    if self.src.recording:self.src.change({'mode':'stop'})
                    self.src.recording=r
                    self.src.change(dict(mode='virtual'));self.label='MUSMET · 公开回放'
                else:raise PermissionError('请先扫描并选择设备')
                self.event={};self.current=None
            elif op=='allow':
                self.grant=None
                if not KEY.fullmatch(key) or not self.status()['ready']:return False
                self.grant=(key,self.identity(),time.monotonic());return True
            elif op=='event':
                if not self.grant or self.grant[:2]!=(key,self.identity()) or time.monotonic()-self.grant[2]>2 or not self.status()['ready']:
                    self.grant=None;return None
                self.grant=(key,self.identity(),time.monotonic())
                out={k:v for k,v in self.event.items() if k in ('source','schema','epoch','session','generation','event_id','progress','state','signal_quality','value','hz','positions')}
                out['remaining_ms']=self.event['expires_at']-time.monotonic()*1000
                if out['remaining_ms']<=0:self.grant=None;return None
                return out
            else:raise ValueError()
        for i in range(65):
            time.sleep(.1)
            state=self.status()
            if state['ready'] or (key=='musmet' and i>=45):break
            # Device readiness for scoped channel reads is independent of
            # the optional control decoder's input requirements.
            if (state['mapping_confirmed'] and state['overall'] in ('良好','一般') and
                (not set(CONTROL_SITES)<=set(state['sites']) or state['hz']<CONTROL_MIN_HZ)):break
        return self.status()
    def close(self):
        self.quit.set();self.grant=None;self.src.close()

