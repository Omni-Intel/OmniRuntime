"""Omni Runtime 1.0 SDK. Wrap private binary streams from the validated launcher.
The application never needs a service path, socket, credential or device driver.
"""
import json
import math
import threading
import time


class RuntimeFault(Exception):
    def __init__(self, code, retryable=False):
        self.code = code
        self.retryable = retryable
        super().__init__(code)


def _check(ok):
    if not ok:
        raise RuntimeFault('INVALID_RESPONSE')


def _object(items):
    obj = dict(items)
    _check(len(obj) == len(items))
    return obj


def _event(data):
    _check(isinstance(data, dict) and not {'rows','raw','samples'}.intersection(data))
    _check(data.get('metric_version')=='1.0' and 'confidence' in data
           and data['confidence'] is None and type(data.get('abstain')) is bool)
    _check(type(data.get('sequence')) is int and 0<=data['sequence']<2**53)
    if data.get('schema')=='omni.control.v1':
        _check(data.get('metric')=='relative-alpha-v1'
               and data.get('source') in ('sdk','virtual')
               and data.get('event_id')==data['sequence'])
        if not data['abstain']:
            _check(data.get('signal_quality')=='usable'
                   and data.get('state') in ('idle','release','trigger')
                   and type(data.get('value')) in (int,float) and 0<=data['value']<=1)
        return 450
    _check(data.get('schema')=='omni.metrics.v1' and data.get('available') is True
           and data.get('signal_quality')=='screen_pass'
           and data.get('source') in ('sdk','virtual','replay'))
    units={'signal.screen':'bool','alpha.share':'ratio','alpha.delta':'pp'}
    seen=set()
    for metric in data['metrics']:
        key=metric['id']
        _check(key not in seen and key in units and metric['version']==1
               and metric['unit']==units[key] and type(metric['available']) is bool)
        seen.add(key)
        v=metric['value']
        if not metric['available']:
            _check(v is None and metric['reason']=='calibrating')
        elif key=='signal.screen':
            _check(v is True)
        else:
            _check(type(v) in (int,float) and
                   (0<=v<=1 if key=='alpha.share' else -100<=v<=100))
    _check('signal.screen' in seen)
    return 3000


class Client:
    version = '1.0'

    def __init__(self, reader, writer, *, versions=('1.0',)):
        self.reader = reader
        self.writer = writer
        self._lock = threading.RLock()
        self._serial = 0
        self.closed = False
        self.app = None
        try:
            self.info = self.call('runtime.negotiate', versions=list(versions))
            _check(self.info['api_version'] == self.version)
        except BaseException:
            self.close()
            raise

    def call(self, method, **params):
        with self._lock:
            if self.closed:
                raise RuntimeFault('DISCONNECTED')
            serial = self._serial + 1
            request = dict(api=self.version, id=serial, method=method, params=params)
            line = json.dumps(request, separators=(',', ':'), allow_nan=False).encode()+b'\n'
            if len(line) > 2048:
                raise RuntimeFault('INVALID_REQUEST')
            self._serial = serial
            try:
                start = time.monotonic()
                self.writer.write(line)
                self.writer.flush()
                limit = 262144 if method == 'channels.next' else 65536
                raw = self.reader.readline(limit+1)
                if not raw:
                    raise RuntimeFault('DISCONNECTED')
                _check(len(raw)<=limit and raw.endswith(b'\n'))
                obj = json.loads(raw, object_pairs_hook=_object, parse_constant=lambda _: _check(False))
                _check(type(obj) is dict and obj.get('api') == self.version and
                       type(obj.get('id')) is int and obj['id'] == serial)
                if 'error' in obj:
                    _check(set(obj)=={'api','id','error'})
                    e = obj['error']
                    _check(type(e) is dict and type(e.get('code')) is str and
                           type(e.get('retryable')) is bool and type(e.get('message')) is str)
                else:
                    _check(set(obj)=={'api','id','result'})
                    data = obj['result']
                    if method == 'streams.next':
                        # Conservative: deduct even the time spent waiting on the server.
                        ttl = _event(data)
                        value = data['remaining_ms']
                        _check(type(value) in (int,float) and math.isfinite(value) and value<=ttl)
                        data['remaining_ms'] = value - math.ceil(1000*(time.monotonic()-start))
                        if data['remaining_ms']<=0:
                            raise RuntimeFault('STALE')
                    return data
            except (ValueError, KeyError, TypeError, OverflowError, RecursionError) as exc:
                self.close()
                raise RuntimeFault('INVALID_RESPONSE') from exc
            except BaseException:
                self.close()
                raise
            raise RuntimeFault(e['code'],e['retryable'])

    def sources(self):
        """With reader(), only inputs already running in this Runtime."""
        return self.call('devices.list')

    def available_devices(self) -> list[dict]:
        """List devices for the app's own picker. A reader sees only already shared sources.

        Show the list even for one device. Call connect(selected['id']) only after
        the user explicitly chooses a device. Listing never scans or connects.
        """
        devices = self.call('devices.list', key='details')
        _check(isinstance(devices, list))
        seen = set()
        for device in devices:
            _check(isinstance(device, dict) and set(device) == {'id', 'label', 'provenance', 'connected'}
                   and all(isinstance(device[k], str) and device[k].strip() for k in ('id', 'label', 'provenance'))
                   and type(device['connected']) is bool and device['id'] not in seen)
            seen.add(device['id'])
        return devices

    def follow(self, source):
        """Subscribe without registering an app or starting capture."""
        if not self.info.get('release','').startswith('dev.omni.reader/'):
            raise RuntimeFault('NOT_AUTHORIZED')
        self.connect(source)
        self.open()
        return self.subscribe()

    def scan_start(self):
        """Start a user-requested search. A permission result requires user action."""
        return self.call('devices.scan.start')

    def scan_status(self, job):
        return self.call('devices.scan.status', key=job)

    def scan_results(self, job):
        """Return candidates for this job without selecting a device."""
        return self.call('devices.scan.results', key=job)

    def scan_cancel(self, job):
        return self.call('devices.scan.cancel', key=job)

    def connect(self, device):
        self.app = None
        return self.call('devices.connect', key=device)

    def status(self):
        return self.call('devices.status')

    def channel_capabilities(self):
        """Live suggestions only. The owner repeats all checks on subscribe and next."""
        state = self.status()
        source = state.get('provenance')
        connected = state.get('connected') is True
        confirmed = connected and state.get('mapping_confirmed') is True
        sites = [s.upper() for s in state.get('sites', []) if isinstance(s, str)]
        selectable = confirmed and source in ('sdk','virtual') and len(set(sites)) == len(sites)
        capabilities=self.call('runtime.capabilities').get('channels',{})
        return dict(source=source, connected=connected, hz=state.get('hz',0),
                    sites=sites if selectable else [], unit='uV', reference='device',
                    quality=state.get('overall'), mapping_confirmed=confirmed,
                    requires_consent=True, max_sites=capabilities.get('max_sites',0),
                    max_hz=capabilities.get('max_hz',0),
                    max_samples_per_frame=capabilities.get('max_samples_per_frame'),
                    window_ms=capabilities.get('window_ms',1000),
                    window_ms_configurable=capabilities.get('window_ms_configurable') is True,
                    window_ms_min=capabilities.get('window_ms_min',1000),
                    window_ms_max=capabilities.get('window_ms_max',1000),
                    window_exact_samples=capabilities.get('window_exact_samples') is True)

    def subscribe_channels(self, spec, *, consent, seconds):
        """Native host only. Never call from an untrusted renderer or a reader."""
        if consent is not True:
            raise RuntimeFault('NOT_AUTHORIZED')
        result = self.call('channels.subscribe', input=spec, consent=True, ttl_seconds=seconds)
        _check(type(result) is dict and set(result)=={'subscription'} and
               type(result['subscription']) is str and len(result['subscription'])==32)
        return ChannelStream(self, result['subscription'], tuple(spec['sites']), spec['minHz'], spec.get('window_ms',1000))

    def quality(self):
        return self.call('devices.quality')

    def confirm_mapping(self, mapping_token, *, confirmed):
        """Submit the current status token only after the wearer checks the sites."""
        if confirmed is not True:
            raise RuntimeFault('NOT_AUTHORIZED')
        if not isinstance(mapping_token, str) or not mapping_token:
            raise RuntimeFault('MAPPING_REQUIRED')
        return self.call('devices.confirmMapping', key=mapping_token)

    def open(self, release=None):
        if self.app:
            self.call('sessions.close')
        self.app = None
        actual = self.info.get('release', release)
        if not actual or (release and actual!=release):
            raise RuntimeFault('IDENTITY_MISMATCH')
        _check(self.call('sessions.open', key=actual) is True)
        self.app = actual

    def authorize(self, *, consent, seconds, metrics=None, model='A'):
        """Request a limited grant. The trusted host can independently refuse it."""
        if not self.app or consent is not True:
            if self.app:
                self.deny()
            raise RuntimeFault('NOT_AUTHORIZED')
        opts = (dict(scopes=['control.read'],purpose='play') if metrics is None else
                dict(scopes=['metrics.read'],purpose='feedback',metrics=list(metrics),
                     model=model,metric_version='1.0'))
        _check(self.call('permissions.request',key=self.app,consent=True,
                         ttl_seconds=seconds,**opts) is True)

    def subscribe(self):
        result = self.call('streams.subscribe',key=self.app)
        return Subscription(self,self.app,result['subscription'])

    def deny(self):
        """Decline a prompt and end any earlier grant without requesting a new one."""
        return self.revoke()

    def revoke(self):
        """End this connection's grant and subscription without releasing its device."""
        return self.call('permissions.revoke')

    def release(self):
        self.app = None
        return self.call('devices.release')

    def close(self):
        with self._lock:
            if not self.closed:
                self.closed = True
                self.app = None
                self.writer.close()

    def __enter__(self):
        return self

    def __exit__(self,*_):
        self.close()


class Subscription:
    """One pending sample per subscription. Gaps never queue stale actions."""
    def __init__(self, client, app, token):
        self.client, self.app, self.token = client, app, token
        self.after = -1

    def next(self, wait_ms=100):
        event = self.client.call('streams.next', key=self.app, subscription=self.token,
                                 after=self.after, wait_ms=wait_ms)
        _check(event['subscription']==self.token and type(event['sequence']) is int and
               event['sequence']>self.after and type(event['abstain']) is bool)
        self.after = event['sequence']
        return event

    def close(self):
        self.client.call('streams.unsubscribe',key=self.app,subscription=self.token)


# Filled with hashes of the exact compiled artifacts at assembly time.
_KIT = None


def verify_kit():
    """Offline SDK verification only. Never install, discover or acquire."""
    from pathlib import Path
    import hashlib
    if _KIT is None:
        raise RuntimeFault('KIT_REQUIRED')
    root=Path(__file__).resolve().parent
    for name,digest in _KIT.items():
        path=root/name
        if (path.is_symlink() or not path.is_file() or
                getattr(path.lstat(),'st_file_attributes',0) & 1024 or
                hashlib.sha256(path.read_bytes()).hexdigest()!=digest):
            raise RuntimeFault('KIT_MISMATCH')
    return root


def _verified_environment():
    from importlib.machinery import SourcelessFileLoader
    import sys
    if not (sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode):
        raise RuntimeFault('ISOLATED_HOST_REQUIRED')
    kit=verify_kit()
    path=kit/'trusted_host.pyc'
    ns={'__name__':'trusted_host','__file__':str(path)}
    exec(SourcelessFileLoader('trusted_host',str(path)).get_code('trusted_host'),ns)
    base,pin=ns['target']()
    relay=kit/'runtime_link.pyc'
    digest=_KIT['runtime_link.pyc']
    version=ns['VERSION']
    if 'runtime_binding.pyc' in _KIT:
        binding=kit/'runtime_binding.pyc'
        trust={'__name__':'runtime_binding','__file__':str(binding)}
        exec(SourcelessFileLoader('runtime_binding',str(binding)).get_code('runtime_binding'),trust)
        record=trust['discover'](base)
        if record:
            if record['abi']!='%d%d'%sys.version_info[:2]:raise RuntimeFault('ABI_MISMATCH')
            digest=record['relay']
            version=record['version']
            relay=base/'clients'/digest/'runtime_link.pyc'
            pin=dict(pin,manifest=record['manifest'])
    root=base/version
    if not root.exists():
        raise RuntimeFault('ENGINE_MISSING')
    ns['safe'](base)
    ns['check'](root,pin)
    local=ns.get('standalone') if sys.platform=='darwin' else None
    exe=(local and local(base,sys.executable)) or ns['verify_host']()
    if not exe.samefile(sys.executable):
        raise RuntimeFault('ISOLATED_HOST_REQUIRED')
    return relay,digest,exe,root


def _open_example(role='example'):
    import os
    import subprocess
    from contextlib import contextmanager
    @contextmanager
    def session():
        relay,digest,exe,root=_verified_environment()
        env={k:v for k,v in os.environ.items() if k.upper() in
             ('HOME','USERPROFILE','LOCALAPPDATA','APPDATA','TEMP','TMP','TMPDIR','SYSTEMROOT')}
        env['PATH']=os.path.join(os.environ['SystemRoot'],'System32') if os.name=='nt' else '/usr/bin:/bin'
        cmd=[exe,'-ISB','-X','pycache_prefix=/dev/null',relay,root,role]
        with subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL,env=env,cwd=root,close_fds=True) as p:
            try:
                with Client(p.stdout,p.stdin) as api:
                    _check(api.info['version']==root.name and api.info['devices']==0)
                    _check(api.info['release']=='dev.omni.'+role+'/1.0.0/'+digest)
                    yield api
            finally:
                if not p.stdin.closed:
                    p.stdin.close()
                try:p.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    # Only this SDK session's relay is owned here. Never terminate the shared service.
                    p.terminate()
                    p.wait(timeout=5)
    return session()


def example():
    """Open the built-in example identity. The service denies BLE and other applications."""
    return _open_example()


def reader():
    """Any local application can read active Runtime sources without enrollment."""
    return _open_example('reader')

class ChannelStream:
    """One explicit native host grant. No queues, background tasks or persistence."""
    def __init__(self, client, token, sites, minimum, window_ms=1000):
        _check(type(window_ms) is int and 20<=window_ms<=1000)
        self.window_ms=window_ms
        self.client, self.token = client, token
        self.sites, self.minimum = sites, minimum
        self.binding, self.cursor = None, -1

    def next(self):
        if self.token is None:
            raise RuntimeFault('REVOKED')
        data = self.client.call('channels.next', subscription=self.token)
        _check(type(data) is dict and set(data)=={'samples','source','epoch','cursor','timestamp',
                                                  'hz','quality','unit','reference'})
        hz = data['hz']
        _check(type(hz) is int and self.minimum<=hz<=1000 and data['source'] in ('sdk','virtual')
               and data['quality']=='valid' and data['unit']=='uV' and data['reference']=='device')
        _check(type(data['epoch']) is str and data['epoch'] and type(data['cursor']) is int
               and data['cursor']>self.cursor and type(data['timestamp']) in (int,float)
               and math.isfinite(data['timestamp']))
        binding = data['source'], data['epoch'], hz
        _check(hz*self.window_ms%1000==0)
        count=hz*self.window_ms//1000
        _check(self.binding in (None, binding) and
               (self.binding is None or data['cursor']==self.cursor+count))
        samples = data['samples']
        _check(type(samples) is dict and set(samples)==set(self.sites))
        for values in samples.values():
            _check(type(values) is list and len(values)==count and
                   all(type(v) in (int,float) and math.isfinite(v) for v in values))
        self.binding, self.cursor = binding, data['cursor']
        return data

    def close(self):
        if self.token is not None:
            token, self.token = self.token, None
            result = self.client.call('channels.revoke', subscription=token)
            _check(type(result) is dict and result.get('revoked') is True)

    def __enter__(self):
        return self

    def __exit__(self, typ, value, tb):
        try:
            self.close()
        except RuntimeFault:
            if typ is None:
                raise
