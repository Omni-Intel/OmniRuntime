"""Host identity and one-shot BLE discovery records. No raw IPC or user-selected trust roots."""
import ctypes as ct
import hashlib, os, re, secrets, subprocess, sys, time

# Device discovery is a user action, independent of the OS publisher
# certificate. Validate the *actual* foreground host against the public
# release inventory. No app path, hash or device information comes from RPC.
class HostUnavailable(Exception):
    pass

def release_hashes():
    import http.client, ssl, json
    # Only public, versioned product data is fetched. No query, redirects,
    # credentials, device ids, telemetry or caller-selected trust roots.
    context=ssl.create_default_context(cafile='/etc/ssl/cert.pem' if sys.platform=='darwin' else None)
    conn=http.client.HTTPSConnection('raw.githubusercontent.com',timeout=7,context=context)
    try:
        conn.request('GET','/Omni-Intel/OmniRuntime/main/hosts/2026.12.29.7.json')
        resp=conn.getresponse()
        if resp.status!=200:raise HostUnavailable()
        raw=resp.read(4097)
        if len(raw)>4096:raise HostUnavailable()
        info=json.loads(raw)
        if set(info)!={'version','mac','cdhash','windows','desktop'} or info['version']!='2026.12.29.7':
            raise HostUnavailable()
        for k in ('mac','windows','desktop','cdhash'):
            if not re.fullmatch('[a-f0-9]{40}' if k=='cdhash' else '[a-f0-9]{64}',info[k]):
                raise HostUnavailable()
        return info
    except Exception as exc:
        raise HostUnavailable() from exc
    finally:conn.close()

def verify_image(image,digest):
    if image.resolve(strict=True)!=image or not image.is_file():raise PermissionError()
    stamp=image.stat()
    with image.open('rb') as stream:
        if not secrets.compare_digest(hashlib.file_digest(stream,'sha256').hexdigest(),digest):
            raise PermissionError()
    if stamp.st_ctime_ns!=image.stat().st_ctime_ns:raise PermissionError()
    return stamp

def mac_wave(pid,approval):
    from pathlib import Path
    import plistlib
    buf=ct.create_string_buffer(4096)
    if ct.CDLL(None).proc_pidpath(pid,buf,len(buf))<=0:raise PermissionError()
    image=Path(os.fsdecode(buf.value))
    if image.name!='Wave' or image.parent.parts[-2:]!=('Contents','MacOS'):raise PermissionError()
    bundle=image.parents[2]
    meta=plistlib.loads((bundle/'Contents/Info.plist').read_bytes())
    if (meta.get('CFBundleIdentifier')!='cn.omni.workshop.trial19768' or meta.get('CFBundleExecutable')!='Wave'
          or not str(meta.get('NSBluetoothAlwaysUsageDescription','')).strip()):raise PermissionError()
    verify_image(image,approval['mac'])
    rule='identifier "cn.omni.workshop.trial19768" and cdhash H"'+approval['cdhash']+'"'
    subprocess.run(['/usr/bin/codesign','--verify','--strict',bundle],check=True,capture_output=True,timeout=6)
    if not valid_code(pid,rule):raise PermissionError()
    return lambda:valid_code(pid,rule)

def win_wave(pid,approval,parent):
    # Wave.exe holds a verified desktop.py open while the system PowerShell
    # launcher waits for the foreground Python GUI. A generic python.exe alone
    # or a process named Wave never establishes identity.
    from pathlib import Path
    from ctypes import wintypes as W
    k=ct.WinDLL('kernel32')
    k.OpenProcess.restype=W.HANDLE
    def image(n):
        h=W.HANDLE(k.OpenProcess(0x1000,False,n))
        if not h.value:raise PermissionError()
        try:
            name=ct.create_unicode_buffer(32768);size=W.DWORD(len(name))
            if not k.QueryFullProcessImageNameW(h,0,name,ct.byref(size)):raise PermissionError()
            code=W.DWORD()
            if not k.GetExitCodeProcess(h,ct.byref(code)) or code.value!=259:raise PermissionError()
            return Path(name.value)
        finally:k.CloseHandle(h)
    script=parent(pid); launcher=parent(script)
    powershell=Path(os.environ['SystemRoot'])/'System32/WindowsPowerShell/v1.0/powershell.exe'
    app=image(launcher)
    if image(pid)!=Path(sys.executable) or image(script)!=powershell or app.name.lower()!='wave.exe':raise PermissionError()
    desk=app.with_name('desktop.py')
    stamps=[(p,verify_image(p,approval[key])) for p,key in ((app,'windows'),(desk,'desktop'))]
    def current():
        return (parent(pid)==script and parent(script)==launcher and image(launcher)==app
                and image(script)==powershell and image(pid)==Path(sys.executable)
                and all(os.path.samestat(p.stat(),st) and p.stat().st_ctime_ns==st.st_ctime_ns for p,st in stamps))
    if not current():raise PermissionError()
    return current

def native_host(pid):
    """Bind the actual running host to its installed, intact Mac application package."""
    from pathlib import Path
    import plistlib
    if sys.platform!='darwin' or pid<=1:raise PermissionError()
    buf=ct.create_string_buffer(4096)
    if ct.CDLL(None).proc_pidpath(pid,buf,len(buf))<=0:raise PermissionError()
    image=Path(os.fsdecode(buf.value))
    if len(image.parents)<3 or not any(image.is_relative_to(root) for root in (Path('/Applications'),Path.home()/'Applications')):
        raise PermissionError('Install the host under Applications')
    bundle=image.parents[2]
    if (bundle.suffix!='.app' or image.parent!=bundle/'Contents/MacOS'
            or image.resolve(strict=True)!=image):raise PermissionError()
    meta=plistlib.loads((bundle/'Contents/Info.plist').read_bytes())
    name=meta.get('CFBundleIdentifier','')
    if (not re.fullmatch('[a-zA-Z0-9.-]+',name) or meta.get('CFBundleExecutable')!=image.name
            or not str(meta.get('NSBluetoothAlwaysUsageDescription','')).strip()):raise PermissionError()
    subprocess.run(['/usr/bin/codesign','--verify','--strict',bundle],check=True,capture_output=True,timeout=8)
    detail=subprocess.check_output(['/usr/bin/codesign','-dv','--verbose=4',bundle],stderr=subprocess.STDOUT,timeout=5)
    digest=re.search(r'^CDHash=([a-f0-9]{40})$',detail.decode(),re.M)
    if not digest:raise PermissionError()
    rule=f'identifier "{name}" and cdhash H"{digest[1]}"'
    if not valid_code(pid,rule):raise PermissionError()
    return rule

def valid_code(pid,required):
    cf=ct.CDLL('/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation')
    sec=ct.CDLL('/System/Library/Frameworks/Security.framework/Security')
    ptr=ct.c_void_p
    refs=[]
    def owned(x):
        if not x:raise PermissionError()
        refs.append(ptr(x))
        return refs[-1]
    try:
        cf.CFStringCreateWithCString.restype=cf.CFNumberCreate.restype=cf.CFDictionaryCreate.restype=ptr
        text=owned(cf.CFStringCreateWithCString(None,required.encode(),0x08000100))
        key=ptr.in_dll(sec,'kSecGuestAttributePid')
        num=owned(cf.CFNumberCreate(None,3,ct.byref(ct.c_int(pid))))
        attrs=owned(cf.CFDictionaryCreate(None,ct.byref(key),ct.byref(num),ct.c_long(1),None,None))
        guest=ptr();req=ptr()
        if sec.SecCodeCopyGuestWithAttributes(None,attrs,0,ct.byref(guest)):return False
        owned(guest.value)
        if sec.SecRequirementCreateWithString(text,0,ct.byref(req)):return False
        owned(req.value)
        return sec.SecCodeCheckValidity(guest,0,req)==0
    finally:
        for ref in reversed(refs):cf.CFRelease(ref)

class PhysicalAccess:
    """One native consent per verified host lifetime, never grant by request payload."""
    def __init__(self):
        self.pid=os.getppid()
        self.consented=False
    def trusted(self):
        # Standalone broker has no verified host transport.
        return False
    def foreground(self):
        if sys.platform=='darwin':
            out=subprocess.check_output(['/usr/bin/osascript','-l','JavaScript','-e',"ObjC.import('AppKit'); $.NSWorkspace.sharedWorkspace.frontmostApplication.processIdentifier"],timeout=4,stderr=subprocess.DEVNULL)
            return int(out.strip())==self.pid
        if sys.platform=='win32':
            user=ct.windll.user32
            user.GetForegroundWindow.restype=ct.c_void_p
            pid=ct.c_ulong()
            user.GetWindowThreadProcessId(ct.c_void_p(user.GetForegroundWindow()),ct.byref(pid))
            return pid.value==self.pid
        return False
    def request(self):
        try:
            if not self.trusted() or not self.foreground():return False
            if self.consented:return True
            # The verified native host handles the user's explicit scan action.
            # Platform Bluetooth permission is enforced by the OS during discovery.
            self.consented=True
            return True
        except Exception:return False

class BLEAdapter:
    @staticmethod
    def display(entry,ident):
        # A CoreBluetooth peripheral UUID is local to this computer, not
        # the hardware address. Never present the random session ID as either.
        match=re.match(r'MAC ((?:[0-9A-F]{2}:){5}[0-9A-F]{2}) · ',entry[1])
        local=entry[0].removeprefix('ble://').removeprefix('PeripheralId(').removesuffix(')')
        if match:
            hint='地址尾号 '+match[1][-5:]
        elif re.fullmatch(r'(?i)(?:[a-f0-9]{32}|[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12})',local):
            hint='本机 ID 尾号 '+local[-6:].upper()
        else:
            hint='地址未核实 · 本次编号 '+ident[-5:]
        return (entry[3] if len(entry)>3 else 'OmniBCI-8CH')+' · '+hint

    def __init__(self):
        self.salt=secrets.token_bytes(32)
        self.records={}
    def discover(self,src):
        self.records.clear()
        rows=[]
        for item in src.scan('ble')['devices']:
            entry=src.candidates[item['id']]
            ep=entry[0]
            if len(entry)!=3 or not re.fullmatch(r'ble://[^\s\x00-\x1f]{1,180}',ep):continue
            ident='ble-'+hashlib.sha256(self.salt+ep.encode()).hexdigest()[:32]
            model=src.ble_models[ep]
            self.records[ident]=(*entry,model)
            rows.append(dict(id=ident,model=model,connected=False,label=self.display(self.records[ident],ident)))
        return rows
    def take(self,ident):
        item=self.records.pop(ident,None)
        if not item or not 0<=time.monotonic()-item[2]<=120:raise PermissionError('请重新扫描并选择设备')
        return item
    @staticmethod
    def connect(src,item):
        if not 0<=time.monotonic()-item[2]<=120:raise PermissionError()
        key=secrets.token_hex(16)
        src.candidates={key:item[:3]}
        src.ble_models={item[0]:item[3]}
        try:src.change(dict(mode='real',id=key,confirm=True))
        finally:src.candidates.clear()
