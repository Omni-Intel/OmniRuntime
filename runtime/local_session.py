"""Opt-in simulation transport for a controller-owned socket. No public listener.

The controller checks the kernel peer credential and signature against its own
launch record before admitting each session. Client messages never grant access.
Not used for real devices or as a public API.
"""
import json
import secrets
import threading
import time
from broker import KEY, PROTOCOL
from runtime_sources import SYNTHETIC


class LocalSession:
    def __init__(self, hub, sock, identity, verify_peer):
        if not KEY.fullmatch(identity) or not verify_peer(sock):
            raise PermissionError("untrusted peer")
        self.sock = sock
        self.verify_peer = verify_peer
        self.client = hub.admit(identity, ('quality','manage','control'))
        self.lock = threading.Lock()
        self.sequence = 0
        self.token = secrets.token_hex(24)
        self.until = 0
        self.allowed = frozenset()
        self.closed = False

    def approve(self, token, identity, device, scopes, seconds):
        """Controller only. Never dispatch this method from the client."""
        with self.lock:
            if (self.closed or not self.verify_peer(self.sock)
                    or token != self.token or identity != self.client.name
                    or self.client.device != device or device not in SYNTHETIC
                    or not 0 < seconds <= 900 or not scopes
                    or set(scopes) - {'control','quality'}):
                raise PermissionError()
            self._revoke()
            if 'control' in scopes and not self.client.command('allow',identity):
                raise PermissionError('source not ready')
            self.allowed = frozenset(scopes)
            self.until = time.monotonic() + seconds

    def _revoke(self):
        self.allowed = frozenset()
        self.until = 0
        self.token = secrets.token_hex(24)
        self.client.command('revoke')

    def revoke(self):
        with self.lock:
            if not self.closed:
                self._revoke()

    def dispatch(self, request):
        with self.lock:
            if self.closed or not self.verify_peer(self.sock):
                raise PermissionError()
            if not isinstance(request,list) or len(request)!=5:
                raise PermissionError()
            proto, seq, actor, op, source = request
            if (proto!=PROTOCOL or type(seq) is not int or seq!=self.sequence+1
                    or actor!=self.client.name):
                raise PermissionError()
            self.sequence = seq
            if op=='select' and isinstance(source,str) and source in SYNTHETIC:
                self._revoke()
                return bool(self.client.command('select',source)['connected'])
            if not source or source!=self.client.device:
                raise PermissionError()
            if op=='disconnect':
                self._revoke()
                return self.client.command('disconnect')
            if op=='revoke':
                self._revoke()
                return True
            if time.monotonic()>=self.until:
                self._revoke()
                raise PermissionError()
            if op=='quality' and 'quality' in self.allowed:
                return self.client.command('quality')
            if op=='event' and 'control' in self.allowed:
                event=self.client.command('event',actor)
                if not event or event.get('source')!='virtual':
                    self._revoke()
                    raise PermissionError()
                return event
            raise PermissionError()

    def serve(self):
        try:
            self.sock.settimeout(30)
            with self.sock.makefile('rb') as stream:
                while True:
                    line=stream.readline(1025)
                    if not line or len(line)>1024 or not line.endswith(b'\n'):
                        break
                    try:
                        value=self.dispatch(json.loads(line))
                        reply=json.dumps({'result':value},allow_nan=False)
                    except (ValueError,PermissionError,TypeError):
                        reply='{"denied":true}'
                    self.sock.sendall(reply.encode()+b'\n')
        except OSError:
            pass
        finally:
            with self.lock:
                self.closed=True
                self.client.close()
                self.sock.close()
