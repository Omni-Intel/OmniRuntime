"""One installed OmniRuntime, independent host sessions. Local IPC only.

The stream carries JSON, never pickle or arbitrary paths. The kernel peer and
the pinned client are verified separately from per-play consent. The latter
does NOT confer permission to use BLE, a microphone, raw EEG or another host.
"""
import contextlib
import ctypes as C
import hashlib
import math
import json
from multiprocessing.connection import Client, Listener
import os
from pathlib import Path
import re
import secrets
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time

WIN = sys.platform == 'win32'
V = '2026.12.30.1'
LINK = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
MANIFEST = 'ff45c07b0a20e8fc1100b93c6588f6aa1b78a19e29ebe3e2fc2cbf80a501f596'
BASE = (Path(os.environ['LOCALAPPDATA']) if WIN else Path.home()/'Library/Application Support')/'OmniRuntime'
ROOT = BASE/V
STATE = BASE/'service'
RECORD = STATE/'shared-v1.json'
FAMILY = 'AF_PIPE' if WIN else 'AF_UNIX'
TAG = 'omni.local-link/1'
ROLES = ('device', 'skill', 'wave', 'app', 'example', 'reader')
READER = 'dev.omni.reader/1.0.0/' + LINK
EXAMPLE = 'dev.omni.example/1.0.0/' + LINK
IDLE = 6


def require(ok):
    if not ok:
        raise PermissionError('Unverified local Runtime peer or package')


def ordinary(path):
    return not path.is_symlink() and not (getattr(path.lstat(), 'st_file_attributes', 0) & 1024)


def check_install(full=False):
    require(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode)
    require(sys.platform == 'darwin' and os.uname().machine == 'arm64' and
            sys.implementation.name == 'cpython' and sys.version_info[:2] == (3,12))
    require(ROOT == Path(sys.argv[1]) and ordinary(BASE) and ordinary(ROOT))
    m = ROOT/'runtime.json'
    require(ordinary(m) and hashlib.sha256(m.read_bytes()).hexdigest() == MANIFEST)
    if full:
        expected = json.loads(m.read_bytes())['files']
        for p in ROOT.rglob('*'):
            require(ordinary(p))
            if p != m and not p.is_dir():
                require(p.is_file() and expected.pop(p.relative_to(ROOT).as_posix(), None)
                        == hashlib.sha256(p.read_bytes()).hexdigest())
        require(not expected)
    if STATE.parent!=BASE:
        STATE.parent.mkdir(mode=0o700,exist_ok=True)
        require(ordinary(STATE.parent) and STATE.parent.stat().st_uid==os.getuid()
                and STATE.parent.stat().st_mode & 0o077 == 0)
    STATE.mkdir(mode=0o700, exist_ok=True)
    require(ordinary(STATE) and (WIN or (STATE.stat().st_uid == os.getuid() and
                                        STATE.stat().st_mode & 0o077 == 0)))


def mac_peer(conn, role):
    # Both ends check the kernel audit token and the loaded executable. Never
    # rely on a JSON PID. Confine an interpreter client to the locked launcher.
    with socket.fromfd(conn.fileno(), socket.AF_UNIX, socket.SOCK_STREAM) as s:
        token = struct.unpack('=8I', s.getsockopt(0, 6, 32))
    pid = token[5]
    require(token[1] == os.getuid() and pid > 1)
    lib = C.CDLL(None)
    def image(n):
        b = C.create_string_buffer(4096)
        require(lib.proc_pidpath(n, b, len(b)) > 0)
        return b.value
    require(image(pid) == image(os.getpid()))
    # KERN_PROCARGS2: read only executable and argv, never log the environment.
    buf = C.create_string_buffer(262144)
    size = C.c_size_t(len(buf))
    require(lib.sysctl((C.c_int*3)(1,49,pid),3,buf,C.byref(size),None,0) == 0)
    require(struct.unpack_from('i',buf)[0] == 7)
    args = buf.raw[4:size.value].split(b'\0',1)[1].lstrip(b'\0').split(b'\0',7)[:7]
    require(args[1:4] == [b'-ISB', b'-X', b'pycache_prefix=/dev/null'])
    require(args[5:] == [os.fsencode(ROOT),role.encode()])
    file = Path(os.fsdecode(args[4]))
    require(file.is_absolute() and ordinary(file)
            and file.name == Path(__file__).name and file.name in ('runtime_link.pyc','runtime_link.py')
            and hashlib.sha256(file.read_bytes()).hexdigest() == LINK)
    with socket.fromfd(conn.fileno(), socket.AF_UNIX, socket.SOCK_STREAM) as s:
        require(struct.unpack('=8I', s.getsockopt(0, 6, 32)) == token)
    return pid


def win_peer(conn, role):
    # Local named pipe: require an OS-reported peer with the same owner,
    # terminal session and signed interpreter image. No process supplied paths.
    from ctypes import wintypes as W
    k = C.WinDLL('kernel32',use_last_error=True)
    a = C.WinDLL('advapi32',use_last_error=True)
    pid = W.DWORD()
    call = k.GetNamedPipeServerProcessId if role == 'owner' else k.GetNamedPipeClientProcessId
    require(call(W.HANDLE(conn.fileno()), C.byref(pid)) and pid.value > 1)
    k.OpenProcess.restype = W.HANDLE
    @contextlib.contextmanager
    def user(n):
        proc = W.HANDLE(k.OpenProcess(0x1000,False,n))
        require(proc.value)
        tok = W.HANDLE()
        try:
            session = W.DWORD()
            require(k.ProcessIdToSessionId(n,C.byref(session)))
            name = C.create_unicode_buffer(32768)
            length = W.DWORD(len(name))
            require(k.QueryFullProcessImageNameW(proc,0,name,C.byref(length)))
            require(a.OpenProcessToken(proc,8,C.byref(tok)))
            info = C.create_string_buffer(1024)
            require(a.GetTokenInformation(tok,1,info,len(info),C.byref(length)))
            yield session.value, Path(name.value), C.c_void_p.from_buffer(info)
        finally:
            if tok.value:
                k.CloseHandle(tok)
            k.CloseHandle(proc)
    with user(os.getpid()) as me, user(pid.value) as them:
        require(me[:2] == them[:2] and a.EqualSid(me[2],them[2]))
    return pid.value


peer = win_peer if WIN else mac_peer


def address(instance):
    require(re.fullmatch('[a-f0-9]{32}', instance))
    if WIN:
        return r'\\.\pipe\OmniRuntime-' + instance
    local=STATE/('v1-' + instance[:16] + '.sock')
    if len(os.fsencode(local))<104:
        return str(local)
    # Darwin's sockaddr_un counts bytes, so a Unicode home can exceed sun_path.
    # Keep the discovery record in STATE. Only shorten the local socket address.
    directory=Path('/private/tmp')/('omni-ipc-'+str(os.getuid()))
    directory.mkdir(mode=0o700,exist_ok=True)
    st=directory.lstat()
    require(ordinary(directory) and directory.is_dir() and st.st_uid==os.getuid()
            and st.st_mode & 0o077==0)
    return str(directory/(instance+'.sock'))


def send(c, data):
    c.send_bytes(json.dumps(data,allow_nan=False,separators=(',',':')).encode())


def receive(c, size=4096, timeout=12):
    if not c.poll(timeout):
        raise TimeoutError()
    return json.loads(c.recv_bytes(size))


def write_record(record):
    with tempfile.NamedTemporaryFile(dir=STATE, delete=False) as f:
        f.write(json.dumps(record).encode())
    os.replace(f.name, RECORD)


def load_record():
    if not RECORD.exists():
        return None
    require(ordinary(RECORD) and RECORD.is_file() and RECORD.stat().st_size < 1024)
    if not WIN:
        require(RECORD.stat().st_uid == os.getuid() and not RECORD.stat().st_mode & 0o077)
    data = json.loads(RECORD.read_bytes())
    require(type(data['pid']) is int and data['pid'] > 1)
    address(data['instance'])
    return data


def host_pid(pid):
    if not WIN:
        buf = (C.c_uint32*128)()
        require(C.CDLL(None).proc_pidinfo(pid,3,0,buf,C.sizeof(buf)) >= 20 and buf[3] == pid)
        return buf[4]
    from ctypes import wintypes as W
    k = C.WinDLL('kernel32')
    k.OpenProcess.restype = W.HANDLE
    handle = W.HANDLE(k.OpenProcess(0x1000,False,pid))
    require(handle.value)
    try:
        info = (C.c_size_t*6)()
        require(C.WinDLL('ntdll').NtQueryInformationProcess(handle,0,info,C.sizeof(info),None)==0)
        require(info[4]==pid)
        return info[5]
    finally:
        k.CloseHandle(handle)


def scoped_access(core):
    # One verified native foreground publisher per RPC connection. A daemon
    # cannot treat its original launcher as the owner of every future session.
    class Access(threading.local,core.PhysicalAccess):
        def __init__(self):
            self.pid = 0
            self.consented = False
            self.channel = None

        def bind(self,channel,role,relay_pid,partner):
            self.partner=partner
            self.wave_check=None
            self.role=role
            if role=='device':
                import device_adapter
                require(not WIN and sys.platform=='darwin')
                self.channel=channel
                self.relay_pid=relay_pid
                self.pid=host_pid(relay_pid)
                self.rule=device_adapter.native_host(self.pid)
                require(self.trusted())
            if partner:
                self.pid=partner.pid
            if role == 'wave':
                self.channel = channel
                self.relay_pid = relay_pid
                self.pid = host_pid(relay_pid)

        def request(self):
            import device_adapter
            self.refusal='permission'
            if self.role=='wave' and self.wave_check is None:
                self.refusal='host_mismatch'
                try:
                    if not self.bound() or not self.foreground():return False
                    try:approval=device_adapter.release_hashes()
                    except device_adapter.HostUnavailable:
                        if not self.bound() or not self.foreground():return False
                        approval=device_adapter.release_hashes()
                    if not self.bound() or not self.foreground():return False
                    self.wave_check=(device_adapter.win_wave(self.pid,approval,host_pid) if WIN
                                     else device_adapter.mac_wave(self.pid,approval))
                except device_adapter.HostUnavailable:
                    self.refusal='host_unavailable'
                    return False
                except Exception:
                    return False
            self.refusal='permission'
            if not self.partner:
                return super().request()
            if not self.trusted() or not self.foreground():return False
            if not self.consented:
                self.partner.approve('本次搜索蓝牙设备，并在选择后连接和查看信号质量')
                self.consented=True
            return self.trusted() and self.foreground()

        def bound(self):
            return (self.channel is not None and self.pid>1
                    and peer(self.channel,self.role)==self.relay_pid
                    and host_pid(self.relay_pid)==self.pid)

        def trusted(self):
            import device_adapter
            try:
                if self.partner:
                    return bool('devices.ble' in self.partner.scopes and self.partner.valid())
                if not self.bound():return False
                if self.role=='device':return device_adapter.valid_code(self.pid,self.rule)
                return bool(self.role=='wave' and self.wave_check and self.wave_check())
            except Exception:return False
    return Access()


def new_session(core, hub):
    class Session(core.Consumer):
        """One connection owns its manager and distinct application grants."""
        def __init__(self):
            self.hub = hub
            self.library = hub.admit('wave.device-manager', ('manage','quality'))
            self.current = self.library
            self.apps = {}
            self.preference = ''
            self.revision = 0
            self.seen = {}
            self.listed = {}
            self.listed_until = 0
            self.offered = ''

        def connected_devices(self):
            """Offer only live devices after this foreground host's own consent."""
            access = hub.access
            if not (access.consented and access.trusted() and access.foreground()):
                return {}
            with hub.lock:
                return {k:s for k,s in hub.devices.items()
                        if k.startswith('ble-') and not s.src.runtime.done.is_set()}

        def attach_live(self, key):
            with hub.lock:
                require(time.monotonic()<self.listed_until and hub.access.consented and
                        hub.access.trusted() and hub.access.foreground())
                target = self.listed.pop(key)
                require(hub.devices.get(key) is target and not target.src.runtime.done.is_set())
                p = self.library
                p.grant = None
                if p.device != key:
                    hub.release(p)
                p.device = self.preference = key
                self.revision += 1
                return hub.info(p)

        def discover(self, op, key):
            require(self.current is self.library)
            if op == 'scan.start':
                self.listed.clear()
                self.listed_until = 0
                if not hub.access.request():
                    return dict(state=getattr(hub.access,'refusal','permission'),job='',results=[],reason='请在前台应用中发起搜索并核对蓝牙权限')
                # Ask the actual Runtime first. Connected headsets need not
                # advertise again. Explicit "search again" also discovers new ones.
                if not self.offered:
                    existing = self.connected_devices()
                    if existing:
                        self.offered = secrets.token_hex(16)
                        self.listed = existing
                        self.listed_until = time.monotonic()+120
                        return self.listing(self.offered)
                self.offered = ''
            elif self.offered and self.offered == key:
                if op == 'scan.cancel':
                    self.listed.clear()
                    self.offered = ''
                    return dict(job=key,state='cancelled',results=[])
                require(hub.access.trusted() and hub.access.foreground())
                return self.listing(key)
            if op == 'scan.cancel':
                self.listed.clear()
            result = super().command(op,key)
            if result['state'] in ('found','empty'):
                self.listed = self.connected_devices()
                self.listed_until = time.monotonic()+120
                if self.listed:
                    other = [r for r in result['results'] if r['id'] not in self.listed]
                    result = self.listing(result['job'])
                    result['results'].extend(other)
            return result

        def listing(self, job):
            return dict(job=job,state='found',results=[
                dict(id=k,model=station.label.split(' · ')[0],connected=True,label='已连接 · '+station.label)
                for k,station in self.listed.items()])

        def end_app(self):
            for app in self.apps.values():
                app.close()
            self.apps.clear()
            self.seen.clear()
            self.current = self.library

        def release_scan(self):
            with hub.lock:
                if hub.scan_owner is self.library:
                    ticket=getattr(self.library,'ticket','')
                    if ticket:
                        with contextlib.suppress(PermissionError):
                            hub.scan.poll('scan.cancel',ticket)
                    hub.scan_owner=None
            self.listed.clear()
            self.offered=''

        def command(self, op, key=''):
            if op == 'app':
                require(core.KEY.fullmatch(key) and self.library.device)
                self.end_app()
            if op in ('library','connect','disconnect'):
                self.end_app()
            if op in ('scan.start','scan.results','scan.status','scan.cancel'):
                result=self.discover(op,key)
                if op=='scan.cancel' or result.get('state') in ('timeout','error','empty','permission','host_unavailable','host_mismatch'):
                    self.release_scan()
                return result
            if op=='disconnect':
                self.release_scan()
            if op=='connect' and key in self.listed:
                result=self.attach_live(key)
                self.release_scan()
                return result
            if op == 'forget' and not (hub.access.trusted() and hub.access.foreground()):
                raise PermissionError()
            if op in ('allow','event') and self.current is self.library:
                return None
            if op=='app':
                # A work receives read privileges only. Device management stays
                # with the separate per-connection manager.
                c=self.hub.admit(key,('control','metrics','quality'))
                self.apps[key]=c
                self.hub.share(c,self.library)
                self.current=c
                return True
            result=super().command(op,key)
            if op=='connect':
                self.release_scan()
            return result

        def close(self):
            self.end_app()
            self.release_scan()
            self.library.close()
    return Session()


# The owner runs this dispatcher, never the untrusted application process.
# Keep the relay self contained: hosts pin the complete file, not an import path.
API = '1.0'
ERRORS = {
    'NOT_AUTHORIZED': '请先选择设备，并为当前应用授权。',
    'REVOKED': '授权已撤销，请重新确认。',
    'EXPIRED': '本次授权已到期，请重新确认。',
    'IDENTITY_MISMATCH': '应用或会话已变化，请重新打开作品。',
    'STALE': '数据已过期或中断，请等待新信号。',
    'DISCONNECTED': '设备已断开，请重新连接并授权。',
    'QUALITY_INSUFFICIENT': '信号质量不足，请检查佩戴和校准。',
    'MAPPING_REQUIRED': '请先核对设备点位，不能根据通道顺序推断。',
    'INCOMPATIBLE': '接口或指标版本不兼容，已保留原连接。',
    'INVALID_REQUEST': '请求格式或参数不正确。',
    'DEVICE_BUSY': '设备正在使用，请稍后重试。',
    'UNSUPPORTED': '当前设备或服务不支持这项操作。',
    'NO_NEW_EVENT': '尚未产生新的有效事件。',
    'CALIBRATING': '请保持稳定，等待新的校准窗口。',
    'INTERNAL': '本机服务无法完成请求，已停止读取。',
}
RETRY = {'CALIBRATING','DEVICE_BUSY','NO_NEW_EVENT'}
METHODS = {
    'channels.subscribe':'channel.start','channels.next':'channel.read','channels.revoke':'channel.stop',
    'runtime.negotiate':'health', 'runtime.health':'health',
    'runtime.capabilities':'capabilities', 'devices.list':'list',
    'devices.scan.start':'scan.start','devices.scan.status':'scan.status',
    'devices.scan.results':'scan.results','devices.scan.cancel':'scan.cancel',
    'devices.connect':'connect','devices.status':'status','devices.quality':'quality',
    'devices.confirmMapping':'confirm.mapping','devices.release':'disconnect',
    'devices.history':'history','devices.forget':'forget','sessions.open':'app',
    'sessions.close':'library','permissions.request':'allow','permissions.revoke':'revoke',
    'streams.next':'event','streams.subscribe':'begin','streams.unsubscribe':'end',
    'metrics.list':'catalog',
}


class Fault(Exception):
    def __init__(self,code):
        self.code = code
        super().__init__(code)


def failure(code):
    return dict(code=code,message=ERRORS[code],retryable=code in RETRY)


def check(test,code='INVALID_REQUEST'):
    if not test:
        raise Fault(code)


def strict_json(line):
    def pairs(items):
        result = dict(items)
        if len(items)!=len(result):
            raise ValueError('duplicate field')
        return result
    def invalid(_):
        raise ValueError('non-finite')
    return json.loads(line,object_pairs_hook=pairs,parse_constant=invalid)


class EnrolledMac:
    """Independent signed native applications. Only a system administrator can
    enroll a release. No caller-selected files, self-issued identity or secrets.
    Windows continues to consume validated third-party packages via Wave.
    """
    directory = Path('/Library/Application Support/OmniRuntime/Applications')

    def __init__(self,channel,relay,core):
        require(not WIN and sys.platform=='darwin')
        self.channel, self.relay = channel,relay
        self.pid = host_pid(relay)
        require(self.pid>1)
        self.image = self.executable()
        self.stamp = self.image.stat()
        with self.image.open('rb') as f:
            digest = hashlib.file_digest(f,'sha256').hexdigest()
        self.file = self.directory/(digest+'.json')
        self.registration = self.read_policy()
        self.key = self.registration['release']
        require(core.KEY.fullmatch(self.key) and self.key.endswith('/'+digest))
        self.bundle = self.key.split('/')[0]
        self.team = self.registration['team']
        require(re.fullmatch('[A-Z0-9]{10}',self.team))
        self.cdhash = self.registration['cdhash']
        require(re.fullmatch('[a-f0-9]{40}',self.cdhash))
        self.scopes = self.registration['scopes']
        require(type(self.scopes) is list and self.scopes and
                set(self.scopes)<={'control.read','metrics.read','devices.ble'})
        self.valid()

    def executable(self):
        buf = C.create_string_buffer(4096)
        require(C.CDLL(None).proc_pidpath(self.pid,buf,len(buf))>0)
        path = Path(os.fsdecode(buf.value))
        require(path.is_absolute() and path.resolve(strict=True)==path and ordinary(path))
        return path

    def read_policy(self):
        for path in (self.file,*self.file.parents):
            st=path.lstat()
            require(ordinary(path) and st.st_uid==0 and not st.st_mode & 0o022)
        require(self.file.is_file() and self.file.stat().st_size<=1024)
        return strict_json(self.file.read_bytes())

    def valid(self):
        require(peer(self.channel,'app')==self.relay and host_pid(self.relay)==self.pid)
        require(self.image==self.executable() and self.read_policy()==self.registration)
        st=self.image.stat()
        require(os.path.samestat(self.stamp,st) and st.st_ctime_ns==self.stamp.st_ctime_ns)
        # Check the running code against its registered Team ID and bundle ID.
        # Reuse the system Security framework, never trust a path supplied over IPC.
        cf=C.CDLL('/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation')
        sec=C.CDLL('/System/Library/Frameworks/Security.framework/Security')
        ptr=C.c_void_p
        refs=[]
        def own(x):
            require(x)
            refs.append(ptr(x))
            return refs[-1]
        try:
            cf.CFStringCreateWithCString.restype=cf.CFNumberCreate.restype=cf.CFDictionaryCreate.restype=ptr
            rule=(f'anchor apple generic and identifier "{self.bundle}" and cdhash H"{self.cdhash}" and '
                  f'certificate leaf[subject.OU] = "{self.team}" and '
                  'certificate leaf[field.1.2.840.113635.100.6.1.13] exists')
            txt=own(cf.CFStringCreateWithCString(None,rule.encode(),0x08000100))
            k=ptr.in_dll(sec,'kSecGuestAttributePid')
            n=own(cf.CFNumberCreate(None,3,C.byref(C.c_int(self.pid))))
            attrs=own(cf.CFDictionaryCreate(None,C.byref(k),C.byref(n),C.c_long(1),None,None))
            guest,req=ptr(),ptr()
            require(sec.SecCodeCopyGuestWithAttributes(None,attrs,0,C.byref(guest))==0)
            own(guest.value)
            require(sec.SecRequirementCreateWithString(txt,0,C.byref(req))==0)
            own(req.value)
            require(sec.SecCodeCheckValidity(guest,0,req)==0)
        finally:
            for ref in reversed(refs):cf.CFRelease(ref)
        return True

    def approve(self,detail):
        self.valid()
        from device_adapter import PhysicalAccess
        check(PhysicalAccess.foreground(self),'NOT_AUTHORIZED')
        # The enrolled host presents the action. Scope and foreground checks remain mandatory.


def physical_layout(station,state):
    check(state.get('connected') and state.get('provenance')=='sdk' and state.get('virtual') is False,'DISCONNECTED')
    check(state.get('mapping_confirmed') is True,'MAPPING_REQUIRED')
    with station.lock:
        stream = station.src.runtime
        check(stream and not stream.done.is_set() and stream.stream.source == 'sdk', 'DISCONNECTED')
        mon = stream.monitor
        with mon.lock:
            layout = mon.montage or {}
            sites = [k for k,v in layout.get('sites',{}).items() if mon.names and v == mon.names[0]]
            check(layout.get('evidence') == 'fixed' and len(sites) == 1 and
                  re.fullmatch('[A-Za-z0-9]{1,8}', sites[0]) and sites[0] in state['sites']
                  and mon.hz == state['hz'] and mon.hz in (250,500,1000), 'MAPPING_REQUIRED')
            rows = state.get('channels') or []
            check(state.get('overall') in ('良好','一般') and rows and
                  rows[0].get('site') == sites[0] and rows[0].get('name') == mon.names[0]
                  and rows[0].get('valid') is True and rows[0].get('quality') == '良好',
                  'QUALITY_INSUFFICIENT')
            return stream, mon.epoch, sites[0], mon.names[0], mon.hz

class SharedData:
    """Read a running source. This handle never owns or prolongs acquisition."""
    def __init__(self, hub):
        from types import SimpleNamespace
        self.hub = hub
        self.client = SimpleNamespace(name=READER, session=secrets.token_hex(16), device='')
        self.station = self.reader = None

    def stop(self):
        if self.reader:
            self.reader.close()
            self.reader = None

    def clear(self):
        self.stop()
        self.client.device = ''
        self.station = None

    def available(self):
        with self.hub.lock:
            return [key for key,station in self.hub.devices.items()
                    if station.src.runtime and not station.src.runtime.done.is_set()]

    def details(self):
        with self.hub.lock:
            rows=[]
            for key in self.available():
                station=self.hub.devices[key]
                state=station.status()
                if state.get('connected'):
                    rows.append(dict(id=key,label=station.label,provenance=state['provenance'],connected=True))
            return rows

    def select(self, key):
        self.clear()
        with self.hub.lock:
            check(key in self.available(), 'DISCONNECTED')
            self.station = self.hub.devices[key]
            self.client.device = key
            return self.status()

    def status(self):
        with self.hub.lock:
            station = self.station
            check(station and self.hub.devices.get(self.client.device) is station, 'DISCONNECTED')
            data = station.status()
            check(data.get('connected'), 'DISCONNECTED')
            return {k:data[k] for k in ('connected','provenance','sites','hz','channels','overall',
                    'mapping_confirmed','virtual','ready','reason','cursor','epoch') if k in data}

    def start(self, fields, ttl, model):
        from neuro import MetricReader
        self.stop()
        with self.hub.lock:
            status = self.status()
            if status['provenance'] == 'sdk':
                binding = physical_layout(self.station,status)
                self.reader = PhysicalMetrics(self.station,self.client,fields,ttl,model,binding)
            else:
                check(status['provenance'] in ('virtual','replay'), 'UNSUPPORTED')
                self.reader = MetricReader(self.station,self.client,fields,ttl,model)

    def read(self):
        with self.hub.lock:
            check(self.reader, 'REVOKED')
            state = self.status()
            if isinstance(self.reader,PhysicalMetrics):
                check(self.reader.binding == physical_layout(self.station,state), 'MAPPING_REQUIRED')
            return self.reader.read()


class PhysicalMetrics:
    """Only instantiated by the verified owner, after foreground consent."""
    def __init__(self, station, client, fields, ttl, model, binding):
        from neuro_bridge import Bridge
        self.station = station
        self.binding = binding
        self.stream, self.epoch, self.site, self.channel, self.hz = binding
        self.monitor = self.stream.monitor
        self.identity = (client.name, client.session, client.device, 'feedback')
        self.bridge = Bridge(allow_runtime=True)
        self.bridge.sources = ('sdk',)
        self.bridge.switch(model)
        with self.monitor.lock:
            self.cursor = self.monitor.cursor
        self.bridge.grant(self.identity, fields, ttl)

    def close(self):
        self.bridge.pause()

    def read(self):
        with self.station.lock, self.monitor.lock:
            check(self.stream is self.station.src.runtime and not self.stream.done.is_set()
                  and self.stream.stream.source == 'sdk', 'DISCONNECTED')
            f = self.monitor.read(self.epoch, self.cursor)
            check(f['epoch'] == self.epoch and not f['stale'] and
                  f['cursor'] - self.cursor == len(f['rows']), 'STALE')
            layout = f.get('montage') or {}
            check(layout.get('evidence') == 'fixed' and f['hz'] == self.hz and
                  f['names'][0] == self.channel and layout['sites'].get(self.site) == self.channel,
                  'MAPPING_REQUIRED')
            if f['rows']:
                f.update(schema='omni.eeg.v1', unit='uV', mode='raw', source='sdk',
                         session_id=self.stream.stream.session, start=self.cursor, gap=False)
                self.bridge.ingest(f)
                self.cursor = f['cursor']
            card = self.bridge.read(self.identity)
            if card['available']:
                card.update(input=dict(hz=self.hz, channel=self.channel, site=self.site,
                                       reference=layout.get('reference')))
            return card


class ChannelLease:
    """Scoped to one verified native connection and the stream selected there."""
    def __init__(self, host, params):
        check(set(params)=={'input','consent','ttl_seconds'})
        check(params['consent'] is True,'NOT_AUTHORIZED')
        ttl=params['ttl_seconds']
        check(type(ttl) is int and 1<=ttl<=300)
        spec=params['input']
        fields={'sites','minHz','unit','reference','quality'}
        check(type(spec) is dict and fields<=set(spec)<=fields|{'window_ms'})
        self.window_ms=spec.get('window_ms',1000)
        check(type(self.window_ms) is int and 20<=self.window_ms<=1000)
        sites=spec['sites']
        check(type(sites) is list and 1<=len(sites)<=64 and
              all(type(k) is str and re.fullmatch('[A-Z][A-Z0-9]{0,11}',k) for k in sites)
              and len(set(sites))==len(sites))
        check(type(spec['minHz']) is int and 50<=spec['minHz']<=1000)
        check((spec['unit'],spec['reference'],spec['quality'])==('uV','device','valid'),'INCOMPATIBLE')
        self.sites=tuple(sites)
        self.minimum=spec['minHz']
        self.host=host
        self.key=host.library.device
        self.token=secrets.token_hex(16)
        self.until=time.monotonic()+ttl
        self.frame(True)

    def frame(self, start=False):
        check(time.monotonic()<self.until,'EXPIRED')
        host=self.host
        hub=host.hub
        check(host.current is host.library and self.key and host.library.device==self.key,'DISCONNECTED')
        with hub.lock:
            station=hub.devices.get(self.key)
            check(station,'DISCONNECTED')
            with station.lock:
                stream=station.src.runtime
                check(stream and not stream.done.is_set(),'DISCONNECTED')
                mon=stream.monitor
                with mon.lock:
                    state=station.status()
                    check(state.get('connected') and mon.at is not None and
                          0<=time.monotonic()-mon.at<=1.5,'STALE')
                    source=stream.stream.source
                    check(source in ('sdk','virtual') and source==state.get('provenance') and
                          state.get('virtual') is (source=='virtual'),'DISCONNECTED')
                    if source=='sdk':
                        check(hub.access.consented and hub.access.trusted(),'NOT_AUTHORIZED')
                        if start:
                            check(hub.access.foreground(),'NOT_AUTHORIZED')
                    layout=mon.montage or {}
                    check(state.get('mapping_confirmed') is True and
                          layout.get('evidence')==('fixed' if source=='sdk' else 'synthetic'),'MAPPING_REQUIRED')
                    if source=='sdk':
                        reference=layout.get('reference')
                        check(type(reference) is str and reference.strip().casefold() not in
                              ('','unknown','unspecified','n/a','none','*','?','未知','未确认','未核实'),
                              'MAPPING_REQUIRED')
                    mapping=layout.get('sites',{})
                    by_site={k.upper():v for k,v in mapping.items()}
                    check(len(by_site)==len(mapping)==len(set(mapping.values())) and
                          all(s in by_site and mon.names.count(by_site[s])==1 for s in self.sites),
                          'MAPPING_REQUIRED')
                    hz=mon.hz
                    check(type(hz) is int and self.minimum<=hz<=1000 and hz==state['hz'],'INCOMPATIBLE')
                    # Exact integral sample count at the actual device rate.
                    # No time-to-sample rounding, interpolation or resampling.
                    product=hz*self.window_ms
                    check(product%1000==0,'INCOMPATIBLE')
                    count=product//1000
                    check(1<=count<=hz and count*len(self.sites)<=8192,'INCOMPATIBLE')
                    binding=(stream,mon.epoch,source,hz,tuple(mon.names),tuple(sorted(mapping.items())),
                             layout.get('reference'))
                    if not start:
                        check(stream is self.binding[0] and binding==self.binding,'DISCONNECTED')
                    if start:
                        self.binding=binding
                        self.after=mon.cursor
                        return
                    check(mon.cursor>=self.after+count,'NO_NEW_EVENT')
                    quality={r['name']:r for r in state['channels']}
                    indices={}
                    for site in self.sites:
                        name=by_site[site]
                        row=quality.get(name,{})
                        check(row.get('valid') is True and row.get('quality') in ('良好','一般') and
                              (row.get('site') or '').upper()==site,'QUALITY_INSUFFICIENT')
                        indices[site]=mon.names.index(name)
                    # Scope retains at most five seconds. Read exactly from the
                    # lease cursor, never silently jump to the newest window.
                    # Scope.read clamps old cursors, so verify full coverage.
                    end=self.after+count
                    check(mon.cursor-len(mon.samples)<=self.after<=mon.cursor and
                          end<=mon.cursor,'STALE')
                    f=mon.read(mon.epoch,self.after)
                    check(not f['stale'] and len(f['rows'])==mon.cursor-self.after and
                          f['epoch']==mon.epoch and f['cursor']==mon.cursor and
                          f['names']==mon.names,'STALE')
                    rows=f['rows'][:count]
                    check(len(rows)==count,'STALE')
                    # Timestamp is an estimated Unix end time: latest arrival
                    # time minus the queued sample interval (not a hardware clock).
                    def age():
                        return time.monotonic()-mon.at+(mon.cursor-end)/hz
                    check(0<=age()<=1.0,'STALE')
                    samples={s:[float(r[i]) for r in rows] for s,i in indices.items()}
                    check(all(math.isfinite(v) for values in samples.values() for v in values),'QUALITY_INSUFFICIENT')
                    check(time.monotonic()<self.until,'EXPIRED')
                    age_seconds=age()
                    check(0<=age_seconds<=1.0,'STALE')
                    self.after=end
                    return dict(source=source,epoch=str(mon.epoch),cursor=end,
                                timestamp=time.time()-age_seconds,hz=hz,unit='uV',
                                reference='device',quality='valid',samples=samples)


class ApplicationAPI:
    """One strictly sequenced connection, one selected source and one grant.
    Device references, streams and permission state never cross connections.
    """
    def __init__(self,core,hub,health,partner=None,*,example=False,reader=False,device=False,wave=False):
        self.channel_host=(wave or device) and not (reader or example or partner)
        self.lease=None
        self.device_host=device
        self.host=new_session(core,hub)
        self.health=health
        self.partner=partner
        self.shared=SharedData(hub) if reader else None
        self.example=example
        self.negotiated=False
        self.key=''
        self.grant=None
        self.reason='NOT_AUTHORIZED'
        self.subscription=None

    def close(self):
        self.lease=None
        if self.shared:self.shared.clear()
        self.host.close()

    def revoke(self,reason='REVOKED'):
        self.lease=None
        if self.shared:self.shared.stop()
        self.grant=self.subscription=None
        self.reason=reason
        self.host.command('revoke')
        return True

    def identity(self,key):
        check(self.key,'NOT_AUTHORIZED')
        if key!=self.key:
            self.revoke()
            raise Fault('IDENTITY_MISMATCH')

    def scope(self):
        check(self.grant is not None,self.reason)
        if time.monotonic()>=self.grant['until']:
            self.revoke('EXPIRED')
            raise Fault('EXPIRED')
        return self.grant['scope']

    def begin(self):
        scope=self.scope()
        self.subscription=secrets.token_hex(16)
        return dict(subscription=self.subscription,scope=scope,policy='latest')

    def physical_binding(self, state):
        hub, client = self.host.hub, self.host.current
        access = hub.access
        check(self.partner and not self.example and 'devices.ble' in self.partner.scopes
              and 'metrics.read' in self.partner.scopes and access.consented
              and access.trusted() and access.foreground(), 'NOT_AUTHORIZED')
        check(state.get('connected') and state.get('provenance') == 'sdk'
              and state.get('virtual') is False, 'DISCONNECTED')
        check(state.get('mapping_confirmed') is True, 'MAPPING_REQUIRED')
        with hub.lock:
            check(client in hub.sessions and client.name == self.partner.key and
                  'metrics' in client.scopes and client.device.startswith('ble-') and
                  client.device == self.host.library.device, 'IDENTITY_MISMATCH')
            station = hub.devices.get(client.device)
            check(station is not None, 'DISCONNECTED')
            return physical_layout(station,state)

    def authorize(self,p):
        self.revoke('NOT_AUTHORIZED')
        check(p.get('consent') is True,'NOT_AUTHORIZED')
        ttl=p.get('ttl_seconds',900)
        check(type(ttl) is int and 1<=ttl<=900)
        control=p.get('scopes')==['control.read'] and p.get('purpose')=='play'
        metrics=p.get('scopes')==['metrics.read'] and p.get('purpose')=='feedback'
        check(control or metrics,'NOT_AUTHORIZED')
        scope=p['scopes'][0]
        if self.partner:
            check(scope in self.partner.scopes,'NOT_AUTHORIZED')
        state=self.shared.status() if self.shared else self.host.command('status')
        check(state.get('connected'),'DISCONNECTED')
        binding=None
        if control:
            check(not {'metrics','model','metric_version'}.intersection(p))
            check(state.get('mapping_confirmed'),'MAPPING_REQUIRED')
            check(state.get('ready'),'QUALITY_INSUFFICIENT')
        else:
            from neuro_bridge import REGISTRY, QUALITY, BAND, CHANGE
            if self.shared:
                pass
            elif state.get('provenance') == 'sdk':
                binding=self.physical_binding(state)
            else:
                check(state.get('provenance') in ('virtual','replay'),'UNSUPPORTED')
            check(p.get('metric_version')=='1.0','INCOMPATIBLE')
            fields=p.get('metrics')
            check(type(fields) is list and 1<=len(fields)<=3 and all(type(x) is str for x in fields))
            check(QUALITY in fields and len(set(fields))==len(fields) and set(fields)<=REGISTRY.keys()
                  and (CHANGE not in fields or BAND in fields),'UNSUPPORTED')
            model=p.get('model','A')
            check(model in ('A','B'),'INCOMPATIBLE')
        if self.partner:
            label='本局控制事件' if control else '反馈指标 '+', '.join(fields)
            if binding:
                names={QUALITY:'信号初筛', BAND:'相对 α 功率', CHANGE:'本次基线偏差'}
                label=f'真实设备 {self.host.current.device[-5:]}，请核对首通道点位 {binding[2]}，仅提供'+ '、'.join(names[k] for k in fields)
            self.partner.approve(f'在 {ttl} 秒内读取所选设备的{label}')
        start=time.monotonic()
        if control:
            check(self.host.command('allow',self.key) is True,'QUALITY_INSUFFICIENT')
        elif self.shared:
            self.shared.start(fields,ttl,model)
        elif binding:
            hub,client=self.host.hub,self.host.current
            check(binding == self.physical_binding(self.host.command('status')), 'MAPPING_REQUIRED')
            with hub.lock:
                station=hub.devices.get(client.device)
                check(station and station.src.runtime is binding[0], 'DISCONNECTED')
                hub.drop_reader(client)
                client.reader=PhysicalMetrics(station,client,fields,ttl,model,binding)
        else:
            self.host.hub.authorize_metrics(self.host.current,fields,ttl,model)
        self.grant=dict(scope=scope,until=start+ttl,binding=binding)
        self.begin()
        return True

    def sample(self):
        if self.scope()=='control.read':
            grant=self.host.current.grant
            if grant and time.monotonic()-grant[2]>2:
                self.revoke('EXPIRED')
                raise Fault('EXPIRED')
            out=self.host.command('event',self.key)
            if not out:
                status=self.host.command('status')
                reason=('DISCONNECTED' if not status.get('connected') else
                        'MAPPING_REQUIRED' if not status.get('mapping_confirmed') else
                        'QUALITY_INSUFFICIENT' if not status.get('ready') else 'STALE')
                self.revoke(reason)
                raise Fault(reason)
            out.update(confidence=None,abstain=out['state'] not in ('idle','release','trigger'),
                       metric='relative-alpha-v1',metric_version='1.0')
            seq=out['event_id']
        else:
            binding=self.grant.get('binding')
            if binding:
                check(binding == self.physical_binding(self.host.command('status')), 'MAPPING_REQUIRED')
            out=self.shared.read() if self.shared else self.host.command('neuro/0.1')
            check(self.shared or (out.get('source')=='sdk') == bool(binding) or not out['available'], 'IDENTITY_MISMATCH')
            if not out['available']:
                reason=out['reason']
                if reason in ('recalibrate','waiting_for_new_window','new_grant','no_window','starting'):
                    raise Fault('CALIBRATING')
                code=('STALE' if reason in ('expired','discontinuity','no_signal') else
                      'DISCONNECTED' if reason in ('paused','not_authorized') else 'QUALITY_INSUFFICIENT')
                self.revoke(code)
                raise Fault(code)
            seq=(self.shared.reader if self.shared else self.host.current.reader).bridge.sequence
            out.update(schema='omni.metrics.v1',metric_version='1.0',
                       confidence=None,abstain=False,remaining_ms=out.pop('valid_for_ms'))
            out.pop('summary',None)
            out.pop('action',None)
        self.scope()
        out['remaining_ms']=min(out['remaining_ms'],int((self.grant['until']-time.monotonic())*1000))
        check(out['remaining_ms']>0,'STALE')
        out.update(subscription=self.subscription,sequence=seq)
        return out

    def read(self,p):
        self.scope()
        check(self.subscription and p.get('subscription',self.subscription)==self.subscription,
              'IDENTITY_MISMATCH')
        after=p.get('after',-1)
        wait=p.get('wait_ms',0)
        check(type(after) is int and -1<=after<2**53 and type(wait) is int and 0<=wait<=500)
        deadline=time.monotonic()+wait/1000
        while True:
            out=self.sample()
            if out['sequence']>after:
                return out
            check(time.monotonic()<deadline,'NO_NEW_EVENT')
            time.sleep(.02)

    def dispatch(self,method,p):
        check(isinstance(method,str) and method in METHODS,'UNSUPPORTED')
        check(type(p) is dict)
        op=METHODS[method]
        if op.startswith('channel.'):
            check(self.negotiated,'INCOMPATIBLE')
            check(self.channel_host,'NOT_AUTHORIZED')
            if op=='channel.start':
                self.lease=None
                self.lease=ChannelLease(self.host,p)
                return dict(subscription=self.lease.token)
            check(set(p)=={'subscription'})
            check(self.lease is not None,'REVOKED')
            check(p['subscription']==self.lease.token,'IDENTITY_MISMATCH')
            if op=='channel.stop':
                self.lease=None
                return dict(revoked=True)
            try:
                return self.lease.frame()
            except Fault as exc:
                if exc.code!='NO_NEW_EVENT':
                    self.lease=None
                raise
            except Exception:
                self.lease=None
                raise
        if op in ('connect','disconnect','app','library','confirm.mapping','revoke'):
            self.lease=None
        if self.device_host:
            check(op in ('health','capabilities','scan.start','scan.status','scan.results','scan.cancel','connect',
                         'disconnect','status','quality','confirm.mapping'),'NOT_AUTHORIZED')
            if op=='connect':
                check(isinstance(p.get('key'),str) and re.fullmatch('ble-[a-f0-9]{32}',p['key']),'NOT_AUTHORIZED')
        if self.partner:
            self.partner.valid()
            check(op not in ('forget','history'),'NOT_AUTHORIZED')
        if method=='runtime.negotiate':
            check(not self.negotiated and set(p)=={'versions'})
            versions=p['versions']
            check(type(versions) is list and all(type(x) is str for x in versions) and API in versions,
                  'INCOMPATIBLE')
            self.negotiated=True
        else:
            check(self.negotiated,'INCOMPATIBLE')
            valid={'key'}
            if op=='allow':
                valid.update(('consent','purpose','scopes','ttl_seconds','model','metrics','metric_version'))
            if op=='event':
                valid.update(('subscription','after','wait_ms'))
            if op=='end':
                valid.add('subscription')
            check(p.keys()<=valid)
        key=p.get('key','')
        check(isinstance(key,str) and len(key)<=200)
        if self.shared:
            check(op in ('health','list','catalog','status','quality','connect','disconnect','app',
                         'library','allow','revoke','begin','end','event'),'NOT_AUTHORIZED')
            if op=='list':
                check(key in ('','details'))
                return self.shared.details() if key=='details' else self.shared.available()
            if op in ('status','quality'):
                return self.shared.status()
            if op in ('connect','disconnect','library','app'):
                self.revoke('NOT_AUTHORIZED')
                self.key=''
                if op=='connect':
                    return self.shared.select(key)
                if op=='disconnect':
                    self.shared.clear()
                if op=='app':
                    check(key==READER,'IDENTITY_MISMATCH')
                    self.shared.status()
                    self.key=key
                return True
            if op=='begin' and not self.grant:
                self.identity(key)
                from neuro_bridge import QUALITY, BAND, CHANGE
                self.shared.start([QUALITY,BAND,CHANGE],900,'A')
                self.grant=dict(scope='metrics.read',until=time.monotonic()+900)
            if op=='allow':
                check(p.get('scopes')==['metrics.read'],'NOT_AUTHORIZED')
        if self.example:
            # This SDK walkthrough cannot claim a product identity or obtain BLE.
            check(op not in ('forget','history','confirm.mapping'),'NOT_AUTHORIZED')
            if op=='connect':
                profiles=self.host.command('capabilities')['profiles']
                check(key=='musmet' or any(r.get('category')=='synthetic' and
                      r.get('device_id')==key and re.fullmatch(r'virtual2?|sim-[a-z0-9][a-z0-9-]{0,23}',key)
                      for r in profiles),'NOT_AUTHORIZED')
            if op=='app':
                check(key==EXAMPLE,'IDENTITY_MISMATCH')
        if op=='health':
            info=self.health(self.host)
            if self.partner or self.example or self.shared:
                info={k:info[k] for k in ('version','protocol','session','devices')}
                info['release']=READER if self.shared else EXAMPLE if self.example else self.partner.key
            return dict(info,api_version=API)
        if op=='capabilities':
            profiles=self.host.command('capabilities')
            # Support is distinct from the current, per-connection grant.
            available=[method for method,operation in METHODS.items()
                       if self.channel_host or not operation.startswith('channel.')]
            if self.device_host:
                available=[name for name in available if name.startswith(
                    ('runtime.','channels.','devices.scan.')) or name in
                    ('devices.connect','devices.release','devices.status','devices.quality','devices.confirmMapping')]
            result=dict(profiles,api_version=API,methods=sorted(available),
                        request_limit_bytes=2048,stream_policy='latest',
                        raw_eeg=False,requires_physical_consent=True)
            if self.channel_host:
                result['channels']=dict(capability='channels.local',version='1.0',unit='uV',
                    reference='device',window_ms=1000,window_ms_configurable=True,
                    window_ms_min=20,window_ms_max=1000,window_exact_samples=True,
                    stream_policy='contiguous',max_sites=64,max_hz=1000,max_samples_per_frame=8192,
                    max_ttl_seconds=300,permission='explicit',source_selection='user',
                    status_method='devices.status',requires_confirmed_mapping=True,
                    raw_by_default=False)
            return result
        if op=='catalog':
            from neuro_bridge import REGISTRY
            sources=['virtual','replay']
            if self.shared or self.partner and {'metrics.read','devices.ble'} <= set(self.partner.scopes) and self.host.hub.access.trusted():
                sources.append('sdk')
            return [dict(id=k,version='1.0',definition=v[0],unit=v[1],range=v[2],
                         sources=sources,window_ms=2000,validated_state=False)
                    for k,v in REGISTRY.items()]
        if op in ('app','library','disconnect','connect'):
            self.revoke('NOT_AUTHORIZED')
            self.key=''
            if op=='app':
                check(not self.partner or key==self.partner.key,'IDENTITY_MISMATCH')
                check(self.host.library.device,'DISCONNECTED')
                result=self.host.command('app',key)
                self.key=key
                return result
            self.host.end_app()
            if op=='connect':
                check(key in self.host.library.command('list') or re.fullmatch('ble-[0-9a-f]{32}',key),
                      'UNSUPPORTED')
                if self.partner and key.startswith('ble-'):
                    access=self.host.hub.access
                    check(access.consented and access.trusted() and access.foreground(),'NOT_AUTHORIZED')
                    self.partner.approve('连接本次选择的真实设备 '+key[-5:]+' 并查看通道质量')
                if self.partner and not key.startswith('ble-'):
                    labels={r['device_id']:'虚拟 · '+r['model'] for r in self.host.command('capabilities')['profiles']
                            if r.get('category')=='synthetic' and r.get('device_id')}
                    labels['musmet']='公开回放'
                    check(key in labels,'UNSUPPORTED')
                    self.partner.approve('本次使用'+labels[key]+'并查看通道质量')
        if op in ('event','allow','begin','end'):
            self.identity(key)
            if op=='allow':
                return self.authorize(p)
            if op=='begin':
                return self.begin()
            if op=='end':
                check(self.subscription and p.get('subscription')==self.subscription,'IDENTITY_MISMATCH')
                self.subscription=None
                return True
            return self.read(p)
        if op=='revoke':
            if key:
                self.identity(key)
            return self.revoke()
        if op in ('list','history'):
            return self.host.library.command(op,key)
        if self.partner and op=='confirm.mapping':
            state=self.host.command('status')
            check(key and key==state.get('mapping_token'),'MAPPING_REQUIRED')
            sites=state.get('sites',[])
            check(sites and all(re.fullmatch('[A-Za-z0-9]{1,8}',s) for s in sites),'MAPPING_REQUIRED')
            self.partner.approve('确认当前设备佩戴点位为 '+ '、'.join(sites))
        result=self.host.command(op,key)
        if self.partner and op in ('disconnect','scan.cancel'):
            self.host.hub.access.consented=False
        if (self.partner or self.example or self.device_host) and isinstance(result,dict):
            result.pop('history',None)
        return result

    def request(self,packet,seq):
        try:
            check(type(packet) is dict and set(packet)=={'api','method','params','id'})
            check(type(packet['id']) is int and packet['id']==seq)
            check(packet['api']==API,'INCOMPATIBLE')
            result=self.dispatch(packet['method'],packet['params'])
            return dict(api=API,id=seq,result=result)
        except Fault as e:
            code=e.code
        except PermissionError:
            code='NOT_AUTHORIZED'
        except (TimeoutError,BlockingIOError):
            code='DEVICE_BUSY'
        except Exception:
            code='INTERNAL'
        if code not in RETRY and self.grant:
            self.revoke()
        return dict(api=API,id=seq,error=failure(code))


def serve(record, core, hub, c):
    nonce = secrets.token_hex(16)
    send(c, [TAG,nonce])
    tag, proof, role, digest, echo = receive(c,1024,3)
    require(tag == TAG and echo == nonce and role in ROLES and digest == LINK
            and secrets.compare_digest(proof,record['proof']))
    pid = peer(c,role)
    partner=EnrolledMac(c,pid,core) if role=='app' else None
    hub.access.bind(c,role,pid,partner)
    send(c,[nonce,record['instance'],pid])
    channel_id = secrets.token_hex(16)
    def health(host):
        with hub.lock:
            result=host.command('health')
            users=sum(bool(p.device) and hub.can_manage(p) for p in hub.sessions)
            result.update(client_pid=pid,instance=record['instance'],link_sha256=LINK,
                          active_sources=result['devices'],devices=int(bool(host.library.device)),
                          consumers=users,session=channel_id)
            return result
    api=ApplicationAPI(core,hub,health,partner,example=role=='example',reader=role=='reader',device=role=='device',wave=role=='wave')
    try:
        seq=0
        while True:
            msg=strict_json(c.recv_bytes(4096))
            require(isinstance(msg,list) and len(msg)==3)
            token,next_seq,cmd=msg
            require(token==nonce and type(next_seq) is int and next_seq==seq+1)
            seq=next_seq
            require(type(cmd) is dict)
            answer=api.request(cmd,seq)
            send(c,[nonce,seq,answer])
    finally:
        api.close()


def run_service():
    check_install(True)
    sys.path.insert(0,str(ROOT))
    import broker
    require(broker.VERSION == V and broker.PROTOCOL == 'omni.device-hub/2')
    # This is the sole owner of both original runtime locks. Never kill an older owner.
    owner = broker.Consumer(STATE)
    owner.hub.access = scoped_access(broker)
    record = dict(instance=secrets.token_hex(16), proof=secrets.token_hex(32),
                  pid=os.getpid(), digest=LINK, version=V)
    lock = threading.Condition()
    connections = set()
    last = time.monotonic()
    exiting = False

    def worker(c):
        nonlocal last
        try:
            with c:
                serve(record,broker,owner.hub,c)
        except (OSError,EOFError,ValueError,TypeError,RecursionError,KeyError):
            pass
        finally:
            with lock:
                connections.discard(c)
                last = time.monotonic()
                lock.notify_all()

    def listen(listener):
        while True:
            try:
                conn = listener.accept()
            except (OSError,EOFError):
                return
            with lock:
                if exiting or len(connections) >= 32:
                    conn.close()
                    continue
                connections.add(conn)
                threading.Thread(target=worker,args=(conn,),daemon=True).start()

    try:
        with Listener(address(record['instance']),family=FAMILY,backlog=32) as listener:
            threading.Thread(target=listen,args=(listener,),daemon=True).start()
            write_record(record)
            with lock:
                while connections or time.monotonic()-last < IDLE:
                    lock.wait(timeout=0.25)
                exiting = True
                if load_record() == record:
                    RECORD.unlink()
    finally:
        owner.close()


@contextlib.contextmanager
def starting():
    # Serialize check-and-start. The service never waits on this client lock.
    path = STATE/'join.lock'
    if path.exists():
        require(ordinary(path))
    with path.open('a+b') as f:
        if WIN:
            import msvcrt
            msvcrt.locking(f.fileno(),msvcrt.LK_LOCK,1)
        else:
            import fcntl
            fcntl.flock(f,fcntl.LOCK_EX)
        yield


def join(role):
    with starting():
        deadline = time.monotonic()+9
        child = None
        while time.monotonic() < deadline:
            try:
                record = load_record()
            except FileNotFoundError:
                continue
            if record:
                try:
                    c = Client(address(record['instance']),family=FAMILY)
                except (FileNotFoundError, ConnectionRefusedError):
                    pass
                else:
                    try:
                        require(record['digest']==LINK and record['version']==V)
                        require(peer(c,'owner') == record['pid'])
                        tag, nonce = receive(c,1024,3)
                        require(tag == TAG and re.fullmatch('[a-f0-9]{32}',nonce))
                        send(c,[TAG,record['proof'],role,LINK,nonce])
                        require(receive(c,1024,3) == [nonce,record['instance'],os.getpid()])
                        return c, nonce, record
                    except BaseException:
                        c.close()
                        raise
            if child is None:
                opts = dict(creationflags=subprocess.CREATE_NO_WINDOW) if WIN else dict(start_new_session=True)
                child = subprocess.Popen([sys.executable,'-ISB','-X','pycache_prefix=/dev/null',
                                          str(Path(__file__).absolute()),str(ROOT),'owner'],
                                         stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,
                                         stderr=subprocess.DEVNULL,cwd=ROOT,close_fds=True,**opts)
            if child.poll() is not None:
                raise BlockingIOError('Existing service busy or incompatible')
            time.sleep(0.04)
        raise TimeoutError('Runtime startup timeout')


def relay(role):
    check_install()
    c,nonce,record = join(role)
    with c:
        for seq,line in enumerate(iter(lambda:sys.stdin.buffer.readline(2049), b''),1):
            require(len(line)<=2048 and line.endswith(b'\n'))
            cmd=strict_json(line)
            require(type(cmd) is dict)
            send(c,[nonce,seq,cmd])
            limit=262144 if role in ('device','wave') and cmd.get('method')=='channels.next' else 65536
            answer,num,packet=receive(c,limit,65)
            require(answer==nonce and num==seq)
            require(packet['api']==API and packet['id']==seq)
            health=cmd.get('method') in ('runtime.negotiate','runtime.health')
            if health and 'result' in packet and role in ('skill','wave','device'):
                result=packet['result']
                require(result['pid']==record['pid'] and result['client_pid']==os.getpid()
                        and result['instance']==record['instance'] and result['link_sha256']==LINK)
            print(json.dumps(packet,allow_nan=False,separators=(',',':')),flush=True)


if __name__=='__main__':
    if not WIN:
        os.umask(0o077)
    require(len(sys.argv)==3 and sys.argv[2] in (*ROLES,'owner'))
    if sys.argv[2]=='owner':
        run_service()
    else:
        relay(sys.argv[2])
