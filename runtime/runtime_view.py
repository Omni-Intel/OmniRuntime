"""Local loopback controls and live scope. Never attach raw EEG to state grants."""
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import contextlib
import re
import subprocess
import sys
import uuid
import json
import os
from pathlib import Path
import secrets
import threading
import time
import webbrowser
from urllib.parse import urlsplit, parse_qs

import runtime_sources
import device_profiles
from model_profiles import CONTROL_ID, CONTROL_MIN_HZ, CONTROL_SITES
from layout_protocol import LayoutError
from runtime_signal import Pipeline, quality
from runtime_links import publish,Access
from runtime_core import Runtime
from runtime_transport import HOST, serve, ws_serve, ConnectionClosed
from http import HTTPStatus


from acquisition import Sources, Scope, mac_address, ble_label, eeg_options


class Page(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def reply(self,body,status=200):
        html=isinstance(body,bytes)
        if not html:
            body=json.dumps(body,allow_nan=False).encode()
        self.send_response(status)
        self.send_header('Content-Type',('text/html' if html else 'application/json')+'; charset=utf-8')
        self.send_header('Content-Length',str(len(body)))
        self.send_header('Cache-Control','no-store')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('Content-Security-Policy',"default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(body)

    def local_request(self):
        # Loopback native clients omit Origin. Browsers must use this exact origin.
        host=self.server.host
        return (self.headers.get_all('Host')==[host] and
                self.headers.get_all('Origin') in (None,['http://'+host]) and
                self.headers.get('Sec-Fetch-Site') in (None,'none','same-origin'))

    def owner(self):
        return self.server.sources.access.matches(self.headers,'X-Settings',self.server.sources.access.owner)

    def do_GET(self):
        # A link may navigate to the static page. All data and controls stay local.
        if self.headers.get_all('Host')!=[self.server.host]:
            return self.reply({},403)
        if urlsplit(self.path).path=='/':
            return self.reply(Path(__file__).with_name('runtime_view.html').read_bytes())
        if not self.local_request():
            return self.reply({},403)
        url=urlsplit(self.path)
        args=parse_qs(url.query)
        epoch=args.get('epoch',[''])[0]
        try:
            src=self.server.sources
            access=src.access
            if not self.owner():
                scope={'/v1/eeg':'raw','/v1/control':'control'}.get(url.path)
                if url.path=='/v1/info' and access.matches(self.headers,'X-Discovery',access.discovery):pass
                elif not scope or not access.permits(src,self.headers,scope):return self.reply({},403)
            after=int(args.get('after',['0'])[0])
            if url.path=='/v1/info':
                src=self.server.sources
                rt=src.runtime
                live=rt if rt and rt.valid() else None
                return self.reply(dict(protocol='omni.local.v3',playback=bool(src.recording),
                                       selected=src.choice,active=live.stream.source if live else None,
                                       progress=live.monitor.progress() if live else None))
            if url.path=='/v1/capabilities':
                return self.reply(self.server.sources.capabilities())
            if url.path=='/v1/control':
                event=src.control()
                if not self.owner() and not access.permits(src,self.headers,'control'):return self.reply({},403)
                return self.reply(event)
            if url.path=='/v1/eeg':
                samples=src.samples(epoch,after,*eeg_options(parse_qs(url.query,keep_blank_values=True)))
                if not self.owner() and not access.permits(src,self.headers,'raw'):return self.reply({},403)
                return self.reply(samples)
            if url.path!='/scope':
                return self.reply({},404)
            body=self.server.sources.snapshot(epoch,after)
            if self.server.sources.recording:
                body['playback']=self.server.sources.recording.title
            body['grants']=access.listing(src)
            body['audit']=access.events[-4:]
            body['ws']=self.server.ws
            body['impedanceSupported']=not self.server.sources.recording
            self.reply(body)
        except PermissionError:
            self.reply(dict(error="当前未采集"),409)
        except ValueError:
            self.reply({},400)

    def upload_recording(self,size):
        header=int(self.headers.get('X-Manifest-Size','0'))
        if not 0<header<=100000 or not header<size<=512*1024*1024:
            raise ValueError('请选择配套的清单及 CSV，合计不超过 512 MB')
        self.connection.settimeout(30)
        def store(folder):
            (folder/'manifest.json').write_bytes(self.rfile.read(header))
            remaining=size-header
            with (folder/'eeg.csv').open('wb') as out:
                while remaining:
                    part=self.rfile.read(min(remaining,1024*1024))
                    if not part:raise ValueError('文件传输中断')
                    out.write(part)
                    remaining-=len(part)
        return self.server.sources.prepare({},store)

    def do_POST(self):
        if not self.local_request():
            return self.reply({},403)
        try:
            src=self.server.sources
            access=src.access
            if not self.owner() and self.path not in ('/v1/link','/v1/settings','/v1/console'):return self.reply({},403)
            size=int(self.headers.get('Content-Length','0'))
            if self.path=='/import-recording':
                return self.reply(self.upload_recording(size))
            if not 0<size<=(4096 if self.path=='/prepare' else 1024):
                return self.reply({},400)
            data=json.loads(self.rfile.read(size))
            if not isinstance(data,dict):
                return self.reply({},400)
            if self.path=='/v1/console':return self.reply(access.redeem(data.get('ticket')))
            if self.path=='/v1/link':return self.reply(access.request(src,self.headers,data))
            if self.path=='/v1/grant':return self.reply(access.decide(src,data))
            if self.path=='/v1/selection':
                src=self.server.sources
                if src.recording or data.get('source') not in ('real','virtual'):
                    raise ValueError('请选择虚拟设备或真实设备')
                src.choice=data['source']
                return self.reply(dict(selected=src.choice))
            if self.path=='/v1/settings':
                source=data.get('source')
                if source not in (None,'virtual','real'):
                    return self.reply({},400)
                if not (access.matches(self.headers,'X-Discovery',access.discovery) or
                        self.headers.get_all('Origin')==['http://'+self.server.host] and self.headers.get('X-Open')=='console'):
                    return self.reply({},403)
                with access.lock:
                    if not access.matches(self.headers,'X-Discovery',access.discovery) and time.monotonic()-access.opened<1:return self.reply({},429)
                    access.opened=time.monotonic()
                url=self.server.settings_url+('?source='+source if source else '')+'#'+access.ticket()
                if webbrowser.open(url) is False:
                    return self.reply({},503)
                return self.reply({})
            if self.path=='/quit':
                with self.server.sources.lock:
                    if self.server.sources.imp and self.server.sources.imp['state']=='running':
                        raise ValueError('正在检测阻抗，请等设备恢复再退出')
                    self.server.sources.closed=True
                threading.Thread(target=self.server.shutdown,daemon=True).start()
                return self.reply({})
            if self.path=='/prepare':
                result=self.server.sources.prepare(data)
            elif self.path=='/impedance':
                result=self.server.sources.impedance(data)
            elif self.path=='/scan':
                result=self.server.sources.scan(data.get('kind'))
            elif self.path=='/source':
                result=self.server.sources.change(data)
            else:
                return self.reply({},404)
        except PermissionError:return self.reply({},403)
        except ValueError as exc:
            return self.reply(dict(error=str(exc)),400)
        except Exception:
            if self.path in ('/prepare','/import-recording'):
                return self.reply(dict(error='记录准备失败，请核对文件配对、磁盘空间和 Zenodo 网络连接'),400)
            return self.reply(dict(error='设备操作失败，请检查本机 SDK、蓝牙权限和连接状态'),400)
        self.reply(result)


@contextlib.contextmanager
def raw_socket(sources):
    def authorize(ws,request):
        try:
            url=urlsplit(request.path)
            args=parse_qs(url.query,keep_blank_values=True)
            if set(args)-{'mode','mains'}:
                raise ValueError()
            ws.eeg_options=eeg_options(args)
            if (url.path!='/v1/eeg' or request.headers.get_all('Origin') or
                    request.headers.get_all('Host')!=[f'{HOST}:{ws.local_address[1]}']):
                raise PermissionError()
            if not sources.access.permits(sources,request.headers,'raw'):raise PermissionError()
            sources.active()
        except ValueError:
            return ws.respond(HTTPStatus.BAD_REQUEST,'Invalid EEG options')
        except PermissionError:
            return ws.respond(HTTPStatus.FORBIDDEN,'Denied')

    def send(ws):
        current=None
        epoch,after='',0
        try:
            while True:
                if not sources.access.permits(sources,ws.request.headers,'raw'):raise PermissionError()
                frame=sources.samples(epoch,after,*ws.eeg_options)
                if not sources.access.permits(sources,ws.request.headers,'raw'):raise PermissionError()
                if current is not None and current!=frame['session_id']:
                    break
                current=frame['session_id']
                if frame['rows'] or epoch!=frame['epoch'] or frame['stale']:
                    ws.send(json.dumps(frame,allow_nan=False,separators=(',',':')))
                epoch,after=frame['epoch'],frame['cursor']
                if ws.close_code is not None:
                    return
                time.sleep(.25 if frame['stale'] else .05)
        except PermissionError:
            ws.close(1008,'Session ended')
        except ConnectionClosed:
            pass

    with ws_serve(send,HOST,0,compression=None,open_timeout=3,
                  close_timeout=.5,max_size=1024,process_request=authorize) as server:
        thread=threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        try:
            yield f'ws://{HOST}:{server.socket.getsockname()[1]}/v1/eeg'
        finally:
            server.shutdown()
            thread.join(2)


def open_view(initial=None,*,auto_open=True,recording=None):
    if os.environ.get('OMNI_CLIENT_FILE'):
        raise ValueError('只读客户端不能控制设备')
    sources=Sources(initial,recording)
    with ThreadingHTTPServer((HOST,0),Page) as server, raw_socket(sources) as ws, publish(server.server_port,ws,sources.access.discovery) as root:
        sources.runtime_root=root
        server.ws=ws
        server.sources=sources
        server.host=f'{HOST}:{server.server_port}'
        url=f'http://{server.host}/'
        server.settings_url=url
        print('本机设备控制页已就绪。请在设备页逐项授权应用。',flush=True)
        try:
            if auto_open:
                webbrowser.open(url+"#"+sources.access.ticket())
            server.serve_forever(.2)
        finally:
            sources.close()
