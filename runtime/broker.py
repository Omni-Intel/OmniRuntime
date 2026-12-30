"""Device Hub v2 • preview. Inherited private pipes only. No listening port or discovery secrets."""
import os,sys,time,json,threading,secrets
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from device_adapter import PhysicalAccess
from station import Station,KEY
from devices import Discovery,REG,clip
from runtime_sources import SYNTHETIC
from runtime_transport import exclusive
PROTOCOL='omni.device-hub/2'
VERSION='2026.12.30.1'
SCOPES=frozenset(('manage','quality','control','metrics'))
class Client:
    def __init__(self,hub,name,scopes):
        self.hub=hub;self.name=name;self.scopes=scopes
        self.session=secrets.token_hex(24);self.device='';self.grant=None
        self.reader=None;self.ticket='';self.sequence=0;self.lock=threading.RLock()
    def command(self,op,key=''):
        with self.lock:return self.hub.handle(self,self.sequence+1,op,key)
    def close(self):
        with self.hub.lock:
            self.hub.release(self)
            self.hub.sessions.discard(self)
class Hub:
    def __init__(self,root):
        self.root=root;self.lock=threading.RLock();self.devices={}
        self.access=PhysicalAccess();self.scan_owner=None
        self.scan=Discovery();self.sessions=set();self.loading={}
        try:clip();self.available=True
        except Exception:self.available=False
    def admit(self,identity,scopes):
        # Called only by the native host, never exposed as an RPC.
        if not identity or set(scopes)-SCOPES:raise PermissionError()
        p=Client(self,identity,frozenset(scopes))
        with self.lock:self.sessions.add(p)
        return p
    def authorize_metrics(self,p,fields,ttl,model='A'):
        # No dispatcher or web route to this operation.
        from neuro import MetricReader
        with self.lock:
            if p not in self.sessions or 'metrics' not in p.scopes or p.device not in self.devices:raise PermissionError()
            self.drop_reader(p)
            p.reader=MetricReader(self.devices[p.device],p,fields,ttl,model)
    def drop_reader(self,p):
        if p.reader:p.reader.close();p.reader=None
    def release(self,p):
        if self.scan_owner is p:
            if p.ticket:
                try:self.scan.poll('scan.cancel',p.ticket)
                except PermissionError:pass
            self.scan_owner=None
            p.ticket=''
        self.drop_reader(p)
        p.grant=None;d=p.device;p.device=''
        if d in self.devices and not any(c.device==d for c in self.sessions):
            self.devices.pop(d).close()
    def history(self):
        rows=[]
        for d in (*SYNTHETIC,'musmet'):
            try:
                record=json.loads((self.root/d/'devices.json').read_bytes())[0]
                rows.append(dict(device_id=d,label=record['label'],sites=record['sites'],hz=record['hz'],connected=False))
            except Exception:pass
        return rows
    def info(self,p):
        if p.device in self.devices:result=self.devices[p.device].status()
        else:result=dict(connected=False,ready=False,mapping_confirmed=False,label='',sites=[],hz=0,reason='未连接设备',channels=[],overall='未连接')
        result.update(device_id=p.device,history=self.history(),replay_available=self.available)
        return result
    def select(self,p,d):
        physical=d.startswith('ble-')
        item=None
        if physical:
            if not self.can_manage(p) or not self.access.consented or not self.access.trusted() or not self.access.foreground():raise PermissionError()
            if self.scan_owner is not p:raise PermissionError()
            item=self.scan.take(p.ticket,d)
        elif d not in SYNTHETIC and not (d=='musmet' and self.available):raise PermissionError()
        with self.lock:
            p.grant=None
            self.drop_reader(p)
            if p.device!=d:self.release(p)
            if d in self.devices and self.devices[d].src.runtime.done.is_set():
                for other in self.sessions:
                    if other.device==d:self.drop_reader(other);other.grant=None;other.device=''
                self.devices.pop(d).close()
            gate=self.loading.setdefault(d,threading.Lock())
        with gate:
            with self.lock:
                if d in self.devices:p.device=d;return self.info(p)
            s=Station(self.root/d)
            try:
                if physical:s.connect_ble(d,item)
                else:s.command('connect',d)
            except Exception:s.close();raise
            with self.lock:
                if p not in self.sessions:s.close();raise PermissionError()
                self.devices[d]=s;p.device=d
                return self.info(p)
    def can_manage(self,p):
        return p in self.sessions and p.name=='wave.device-manager' and {'manage','quality'}<=p.scopes
    def share(self,p,library):
        with self.lock:
            if not self.can_manage(library) or p not in self.sessions or not KEY.fullmatch(p.name):raise PermissionError()
            d=library.device
            if not d or d not in self.devices or self.devices[d].src.runtime.done.is_set():raise PermissionError()
            if d.startswith('ble-') and not self.access.trusted():raise PermissionError()
            self.release(p)
            p.device=d
    def handle(self,p,seq,op,key):
        with self.lock:
            if p not in self.sessions or seq!=p.sequence+1:raise PermissionError()
            p.sequence=seq
            if not isinstance(key,str) or len(key)>200:raise PermissionError()
            if op=='health':return dict(protocol=PROTOCOL,version=VERSION,pid=os.getpid(),devices=len(self.devices))
            if op=='capabilities':return REG
            if op=='neuro/0.1':
                if not p.reader or p.device not in self.devices:raise PermissionError()
                return p.reader.read()
            if op in ('disconnect','stop','revoke'):
                self.drop_reader(p)
                p.grant=None
                if op=='disconnect':self.release(p)
                return True
            if p.device.startswith('ble-') and not self.access.trusted():
                self.release(p)
                raise PermissionError()
            if op in ('event','allow','subscribe'):
                if p.device.startswith('ble-') and not self.access.foreground():
                    p.grant=None
                    raise PermissionError()
                if 'control' not in p.scopes or p.name!=key or not KEY.fullmatch(key):
                    p.grant=None;raise PermissionError()
                if p.device not in self.devices:return None
                s=self.devices[p.device]
                with s.lock:
                    now=time.monotonic()
                    binding=(p.session,p.device,key,s.identity(),'play','control')
                    if op=='allow':
                        p.grant=None
                        if not s.status()['ready']:return False
                        p.grant=binding,now+900,now
                        return True
                    if not p.grant or p.grant[0]!=binding or now>=p.grant[1] or now-p.grant[2]>2:
                        p.grant=None;return None
                    s.grant=key,s.identity(),now
                    try:event=s.command('event',key)
                    finally:s.grant=None
                    p.grant=(binding,p.grant[1],now) if event else None
                    return event
            if op in ('status','quality','metrics'):
                if 'quality' not in p.scopes:raise PermissionError()
                data=self.info(p)
                if op!='status':return {k:data.get(k) for k in ('overall','channels','connected','provenance','cursor','epoch','hz')}
                if 'manage' not in p.scopes:data.pop('history',None)
                if not self.can_manage(p):data.pop('mapping_token',None)
                return data
            if 'manage' not in p.scopes:raise PermissionError()
            if op=='list':return list(SYNTHETIC)+(['musmet'] if self.available else [])
            if op=='history':return self.history()
            if op=='forget':
                for station in self.devices.values():station.command('forget')
                for d in (*SYNTHETIC,'musmet'):(self.root/d/'devices.json').unlink(missing_ok=True)
                return True
            if op=='confirm.mapping':
                if not self.can_manage(p) or not p.device.startswith('ble-') or not self.access.foreground():raise PermissionError()
                self.devices[p.device].command(op,key)
                return self.info(p)
            if op in ('scan.start','scan.status','scan.results','scan.cancel'):
                if not self.can_manage(p):raise PermissionError()
                if op!='scan.start' and op!='scan.cancel' and not self.access.trusted():raise PermissionError()
                if op=='scan.start' and not self.access.request():
                    return dict(state='permission',job='',results=[],reason='请在应用前台发起搜索并核对系统蓝牙权限')
                if self.scan_owner is not None and self.scan_owner is not p and self.scan_owner in self.sessions:raise PermissionError()
                if op=='scan.start':
                    result=self.scan.poll(op)
                    self.scan_owner=p
                    p.ticket=result.get('job','')
                else:
                    if self.scan_owner is not p or not p.ticket or key!=p.ticket:raise PermissionError()
                    result=self.scan.poll(op,key)
                if result.get('state') not in ('scanning','found'):
                    p.ticket=''
                    self.scan_owner=None
                return result
            if op not in ('select','connect','add'):raise PermissionError()
        return self.select(p,key)
    def close(self):
        for c in list(self.sessions):c.close()
class Consumer:
    """Private preview adapter. Only a host-selected application can receive events."""
    def __init__(self,root):
        if (root/'registry.json').exists():raise RuntimeError('发现旧版登记，请检查原服务后再迁移')
        self.lock=exclusive(root)
        self.lock.__enter__()
        from runtime_transport import ROOT
        self.legacy=exclusive(ROOT)
        try:self.legacy.__enter__()
        except Exception:
            self.lock.__exit__(None,None,None)
            raise
        self.hub=Hub(root)
        self.library=self.hub.admit('wave.device-manager',('manage','quality'))
        self.current=self.library;self.apps={};self.preference='';self.revision=0;self.seen={}
    def command(self,op,key=''):
        if op=='app':
            if not KEY.fullmatch(key):raise PermissionError()
            self.current.command('stop')
            if key not in self.apps:self.apps[key]=self.hub.admit(key,SCOPES)
            self.current=self.apps[key]
            if self.preference and (not self.current.device or self.seen.get(key)!=self.revision):
                self.hub.share(self.current,self.library)
                self.seen[key]=self.revision
            return True
        if op=='library':
            self.current.command('stop');self.current=self.library;return True
        if op=='connect' and self.current is self.library:
            data=self.current.command(op,key);self.preference=key;self.revision+=1;return data
        if op=='disconnect' and self.current is self.library:
            self.preference=''
        return self.current.command(op,key)
    def status(self):return self.command('status')
    def close(self):
        self.hub.close()
        self.legacy.__exit__(None,None,None)
        self.lock.__exit__(None,None,None)
if __name__=='__main__':
    if len(sys.argv)!=2:raise SystemExit(2)
    client=Consumer(Path(sys.argv[1]))
    try:
        for line in sys.stdin:
            try:
                if len(line)>1024:raise ValueError()
                op,key=json.loads(line);value=client.command(op,key)
            except Exception:value=None
            print(json.dumps(dict(result=value),allow_nan=False),flush=True)
    finally:client.close()
