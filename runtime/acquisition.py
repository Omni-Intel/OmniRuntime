"""Headless acquisition and quality monitoring. Never attach raw EEG to state grants."""
from collections import deque
import contextlib
import re
import json
import os
from pathlib import Path
import secrets
import threading
import time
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


def mac_address(value):
    value=str(value).strip().replace('-',':').upper()
    if re.fullmatch(r'(?:[0-9A-F]{2}:){5}[0-9A-F]{2}',value) and value not in ('00:00:00:00:00:00','FF:FF:FF:FF:FF:FF'):
        return value


def ble_label(device):
    ident=device.endpoint[6:].removeprefix('PeripheralId(').removesuffix(')')
    mac=mac_address(getattr(device,'address','')) or mac_address(ident)
    # CoreBluetooth commonly returns a peripheral UUID, not a hardware
    # address. Never run an unbundled address resolver in the scan path.
    display='MAC '+mac if mac else 'MAC 未获取 · 设备 ID '+ident
    return display+' · '+device.name


def eeg_options(args):
    modes = args.get('mode',['raw'])
    mains = args.get('mains',['50'])
    if len(modes)!=1 or modes[0] not in ('raw','filtered','cleaned') or mains not in (['50'],['60']):
        raise ValueError('Invalid EEG processing options')
    return modes[0],int(mains[0])


class Scope:
    """Latest five seconds of samples in acquisition order, in microvolts."""
    def __init__(self,recording=None,*,loop_playback=True,synthetic_id=None):
        if synthetic_id is not None and (recording or synthetic_id not in runtime_sources.SYNTHETIC):
            raise ValueError('模拟设备与回放记录不能混用')
        self.synthetic_id=synthetic_id
        if synthetic_id is not None:
            self.synthetic_names=runtime_sources.virtual_names(synthetic_id)
            self.synthetic_hz=runtime_sources.SYNTHETIC[synthetic_id]['hz']
        self.loop_playback=bool(recording and loop_playback)
        self.recording=recording
        self.lock = threading.RLock()
        self.boundaries = {s['start'] for s in recording.plan['segments']} if recording else set()
        self.cursor = 0
        self.clear()

    def clear(self):
        with self.lock:
            self.montage = (runtime_sources.virtual_layout(self.synthetic_id)
                            if self.synthetic_id is not None else None)
            self.layout_version = None
            self.samples = deque()
            self.pipelines = {}
            self.hz = 0
            self.names = []
            self.epoch = secrets.token_hex(8)
            self.at = None

    def device_layout(self,profile):
        with self.lock:
            if self.synthetic_id is not None:raise LayoutError('不能为模拟设备绑定真实点位')
            self.clear()
            self.montage=profile['montage'] if profile else None
            if profile:
                self.layout_version=(profile['layout_id'],profile['revision'])

    def boundary(self,index):
        return bool(self.recording and index % self.recording.plan['samples'] in self.boundaries)

    def push(self,hz,names,values):
        with self.lock:
            if self.synthetic_id is not None and (hz!=self.synthetic_hz or names!=self.synthetic_names
                                                   or len(values)!=len(self.synthetic_names)):
                self.clear()
                raise LayoutError('模拟设备输出与通道声明不符')
            if self.hz and (hz!=self.hz or names!=self.names or time.monotonic()-self.at>1.5):
                previous,version=self.montage,self.layout_version
                old_hz,old_names=self.hz,self.names
                self.clear()
                if self.synthetic_id is None and previous and previous.get('evidence')=='fixed' and hz==old_hz and names==old_names:
                    self.montage=previous
                    self.layout_version=version
            if not self.hz:
                self.samples = deque(maxlen=5*hz)
                self.hz,self.names = hz,names
            for pipe in self.pipelines.values():
                pipe.push(values,self.boundary(self.cursor))
            self.samples.append(values)
            self.cursor += 1
            self.at = time.monotonic()

    def progress(self):
        """Expose acquisition progress without exporting samples or device identifiers."""
        with self.lock:
            return dict(channels=len(self.names),hz=self.hz,cursor=self.cursor,epoch=self.epoch,
                        stale=self.at is None or time.monotonic()-self.at>1.5)

    def read(self,epoch,after,mode='raw',mains=50):
        with self.lock:
            stale = self.at is None or time.monotonic()-self.at > 1.5
            start = max(self.cursor-len(self.samples),after if epoch==self.epoch else 0)
            if start>self.cursor:
                start=self.cursor-len(self.samples)
            rows = []
            if not stale and start<self.cursor:
                rows=list(self.samples)[start-self.cursor:]
            result=dict(hz=self.hz,names=self.names,epoch=self.epoch,cursor=self.cursor,
                        rows=rows,stale=stale)
            if mode!='raw':
                result.update(mode=mode,processing=None)
                if self.hz:
                    if mains not in self.pipelines:
                        pipe=Pipeline(self.hz,mains,self.names)
                        for index,row in enumerate(self.samples,self.cursor-len(self.samples)):
                            pipe.push(row,self.boundary(index))
                        self.pipelines[mains]=pipe
                    result.update(self.pipelines[mains].read(mode,len(rows)))
                elif mode=='cleaned':
                    result.update(flags=[],flag_names={})
            if self.montage is not None:
                result['montage']=self.montage
            if self.recording:
                p=self.recording.plan
                # Segment offsets must match the stream cursor, even across several short loops.
                size=p['samples']
                last=max(0,self.cursor-1)
                first=min(start,last)
                segments=[]
                for cycle in range(first//size,last//size+1):
                    for seg in p['segments']:
                        offset=cycle*size+seg['start']
                        if offset<self.cursor and offset+seg['seconds']*p['hz']>first:
                            segments.append(dict(seg,start=offset,cycle=cycle+1))
                result.update(level=p['level'],dataset=p['dataset'],meaning=p['meaning'],
                              loopPlayback=self.loop_playback,cycle=last//size+1,segments=segments)
            return result

    def simulate(self,rt):
        if self.recording:
            return self.recording.feed(self,rt)
        if self.synthetic_id is not None and self.synthetic_id!=rt.preset:
            raise LayoutError('模拟设备与采集配置不一致')
        while rt.valid():
            scene,epoch=rt.scene,self.epoch
            if scene=='disconnect':
                rt.done.wait(.1)
                continue
            if getattr(self,'game_demo',False) and scene=='normal':
                scene='alpha' if rt.stream.seq%2==0 else 'beta'
            block=runtime_sources.window(rt.preset,scene,rt.stream.session+":"+str(rt.stream.seq))
            start=time.monotonic()
            for i,values in enumerate(zip(*block['data'])):
                if i%10==0:
                    rt.done.wait(max(0,start+i/block['hz']-time.monotonic()))
                    if not rt.valid() or self.epoch!=epoch:
                        break
                self.push(block['hz'],block['channels'],values)
            else:
                rt.done.wait(max(0,start+2-time.monotonic()))
                with rt.lock:
                    if rt.valid() and self.epoch==epoch:
                        rt.stream.seq+=1


class Sources:
    def __init__(self,initial=None,recording=None):
        self.access=Access()
        self.recording=recording
        self.initial=initial
        self.choice=None
        self.runtime_root=None
        self.preparing=threading.Lock()
        self.prepared=None
        self.lock=threading.Lock()
        self.scanning=threading.Lock()
        self.candidates={}
        self.runtime=self.worker=None
        self.message='请选择数据来源'
        self.label=''
        self.closed=False
        self.imp=self.imp_worker=None
        self.embedded=False
        self.controller=None
        self.control_lock=threading.Lock()

    def capabilities(self):
        with self.lock:
            rt=self.active()
            scope=rt.monitor
            with scope.lock:
                return dict(schema='omni.device.v1',source=rt.stream.source,
                    session=rt.stream.session,epoch=scope.epoch,unit='uV',hz=scope.hz,
                    channels=list(scope.names),montage=scope.montage,stale=scope.progress()['stale'],
                    simulated=rt.stream.source=='virtual',model=None,
                    control_profile=CONTROL_ID,required_sites=list(CONTROL_SITES),min_hz=CONTROL_MIN_HZ)

    def control(self):
        from runtime_control import Stream
        with self.control_lock:
            if self.controller is None:
                self.controller=Stream()
            return self.controller.read(self)

    def prepare(self,data,upload=None):
        import tempfile
        from emotion_studio import generate,Recording
        from emotion_plan import parse
        if self.recording or not self.preparing.acquire(False):
            raise ValueError('请在普通虚拟设备页一次准备一份记录')
        tmp=None
        try:
            tmp=tempfile.TemporaryDirectory()
            folder=Path(tmp.name)/'clip'
            if upload:
                folder.mkdir()
                upload(folder)
            else:
                source=data.get('source')
                text=data.get('text')
                if source not in ('L1','L2','GamER','MUSMET') or not isinstance(text,str) or len(text)>500:
                    raise ValueError('请检查数据源与文字长度')
                level=source if source.startswith('L') else 'L3'
                dataset=source if level=='L3' else None
                plan=parse(text,level,dataset,loop=data.get('loop') is True)
                generate(plan,folder,data.get('download') is True)
            rec=Recording(folder)
            rec.storage=tmp
            key=secrets.token_urlsafe(16)
            with self.lock:
                if self.closed:raise ValueError('服务已退出')
                if self.prepared and (not self.runtime or self.runtime.monitor.recording is not self.prepared[1]):
                    self.prepared[1].storage.cleanup()
                self.prepared=key,rec
                tmp=None
            return dict(key=key,title=rec.title,hz=rec.plan['hz'],channels=rec.plan['channels'],
                        segments=rec.plan['segments'],dataset=rec.plan['dataset'])
        finally:
            self.preparing.release()
            if tmp is not None:
                tmp.cleanup()

    def scan(self,kind):
        if self.recording:raise ValueError('回放页不扫描设备')
        if kind not in ('ble','serial',*runtime_sources.BOARDS) or not self.scanning.acquire(False):
            raise ValueError('已有扫描任务或连接方式错误')
        try:
            with self.lock:
                self.imp=None
                self.candidates={}
            if kind in runtime_sources.BOARDS:
                pairs=runtime_sources.serial_candidates(kind)
                self.candidates={secrets.token_urlsafe(12):(ep,'BrainFlow · '+kind+' · '+label,time.monotonic(),kind)
                                 for ep,label in pairs.items()}
                return dict(devices=[dict(id=k,label=v[1]) for k,v in self.candidates.items()])
            from omni_device import board_api
            try:
                board=board_api()
            except Exception as exc:
                raise ValueError('设备组件不支持当前驱动，请使用配套的正式 Runtime。') from exc
            try:
                devices=board.discover(transport=kind,timeout=10)
            except PermissionError as exc:
                raise PermissionError('没有蓝牙访问权限，请检查系统蓝牙权限后重新扫描。' if kind=='ble'
                                 else '没有串口访问权限，请检查系统权限。') from exc
            except Exception as exc:
                if isinstance(exc,TimeoutError) or type(exc).__name__=='DeviceTimeoutError':
                    raise TimeoutError('设备搜索超时，请重试。') from exc
                if any(hint in str(exc).casefold() for hint in ('permission denied','not authorized','unauthorized','access denied','无访问权限','notauthorized','unauthorised')):
                    raise PermissionError('系统未允许访问设备，请检查系统权限。') from exc
                raise ValueError('已加载全域 SDK，蓝牙扫描失败。请检查蓝牙开关、权限和适配器后重试。' if kind=='ble'
                                 else '已加载全域 SDK，串口扫描失败。请检查 USB 连接、驱动和权限。') from exc
            pairs={}
            self.ble_models={}
            for d in devices:
                ep=d.endpoint
                if kind=='ble' and (not device_profiles.by_model(d.name) or not ep.startswith('ble://')):
                    continue
                if kind=='serial' and not (ep.startswith(('/dev/','serial://')) or ep.upper().startswith('COM')):
                    continue
                if kind=='ble':
                    if ep in self.ble_models and self.ble_models[ep]!=d.name:
                        raise ValueError('相同端点返回不同型号，请重新扫描')
                    self.ble_models[ep]=d.name
                pairs[ep]=ble_label(d) if kind=='ble' else 'USB 串口 · '+ep
            self.candidates={secrets.token_urlsafe(12):(ep,label,time.monotonic()) for ep,label in pairs.items()}
            return dict(devices=[dict(id=k,label=v[1]) for k,v in self.candidates.items()])
        finally:
            self.scanning.release()

    def impedance(self,data):
        """Reserve this device until the SDK has finished restoring the frontend."""
        if self.recording or data.get('confirm') is not True:
            raise ValueError('请确认对全域八导设备进行阻抗检测')
        from omni_device import board_api
        try:
            board=board_api()
            if not callable(getattr(board,'scan_impedance_esp32',None)):
                raise ImportError()
        except Exception as exc:
            raise ValueError('请使用支持 scan_impedance_esp32 的全域 SDK（例如 0.3.6）') from exc
        with self.lock:
            if self.closed or not self.scanning.acquire(False):
                raise ValueError('设备正忙，请稍后再试')
            try:
                rt=self.runtime
                if rt and rt.valid():
                    if (rt.stream.source!='sdk' or not rt.port or
                            data.get('session')!=rt.stream.session):
                        raise ValueError('当前采集源已变更，请重新核对设备')
                    port,label=rt.port,self.label
                else:
                    key=data.get('id')
                    item=self.candidates.get(key) if isinstance(key,str) else None
                    if data.get('session') or not item or len(item)!=3 or time.monotonic()-item[2]>120:
                        raise ValueError('请重新扫描并选择全域八导设备')
                    port,label,_=item
                job=dict(state='running',label=label,progress=0,started=time.time())
                thread=threading.Thread(target=self._measure,args=(board,port,job),daemon=False)
                thread.start()
                self.imp=job
                self.imp_worker=thread
                return dict(job)
            except Exception:
                self.scanning.release()
                raise

    def _measure(self,board,port,job):
        from runtime_transport import exclusive,ROOT
        from omni_device import impedance_report
        def tick(*args):
            with self.lock:
                job['progress']+=1
        try:
            with self.lock:
                self._stop()
                self.message='正在检测阻抗，采集已停止'
            uri='serial://'+port if port.startswith('/dev/') or port.upper().startswith('COM') else port
            with exclusive(self.runtime_root or ROOT):
                with board.connect(uri,timeout=20) as device:
                    report=impedance_report(device.scan_impedance_esp32(on_channel=tick))
            with self.lock:
                key=secrets.token_urlsafe(12)
                self.candidates={key:(port,job['label'],time.monotonic())}
                job.update(state='done',id=key,finished=time.time(),**report)
                self.message='阻抗检测完成。请核对设备后点击「连接并采集」。'
        except Exception as exc:
            if isinstance(exc,BlockingIOError):
                reason='设备被其他 Runtime 占用，请释放后重试。'
            elif type(exc).__name__ in ('ConfigurationError','InvalidStateError'):
                reason='当前设备或前端配置不支持扫描，请核对固件和已启用通道。'
            elif isinstance(exc,TimeoutError) or type(exc).__name__=='DeviceTimeoutError':
                reason='检测超时，请确认设备已退出阻抗模式，再重新扫描。'
            else:
                reason='检测未完成，请检查连接、固件和 SDK，确认设备已退出阻抗模式后重新扫描。'
            with self.lock:
                self.candidates={}
                job.update(state='error',error=reason)
                self.message=reason
        finally:
            self.scanning.release()

    def _serve(self,rt):
        try:
            if self.embedded:
                rt.produce()
                if rt.failure:
                    raise rt.failure
            elif self.runtime_root:
                serve(rt,root=self.runtime_root)
            else:
                serve(rt)
            rec=rt.monitor.recording
            self.message='本次采集已结束'
            if rec:
                self.message='已播放完毕' if not rt.monitor.loop_playback and rt.monitor.cursor==rec.plan['samples'] else '回放中止'
        except LayoutError as exc:
            self.message=str(exc)
        except BlockingIOError:
            self.message='另一个 Runtime 正在运行，请先结束原会话'
        except Exception:
            if rt.monitor.recording:
                self.message='回放失败，请检查文件和本机共享状态'
                return
            self.message=('BrainFlow 连接失败或断流，请核对板型、接收器、驱动和串口占用后重新扫描' if rt.board else '连接失败，请检查设备、电量、权限或 Runtime 共享状态')
        finally:
            rt.done.set()
            rt.monitor.clear()

    def _stop(self):
        replay=self.runtime and self.runtime.monitor.recording
        if self.runtime:
            self.runtime.done.set()
            self.worker.join()
            self.runtime=None
        if replay and replay is not self.recording and (not self.prepared or replay is not self.prepared[1]):
            replay.storage.cleanup()
        self.message='回放已停止' if replay else '已停止，设备已释放'

    def change(self,data):
        if not self.lock.acquire(False):
            raise ValueError('正在释放原设备，请稍候')
        try:
            if self.closed:
                raise ValueError('页面已关闭')
            if self.imp and self.imp['state']=='running':
                raise ValueError('正在检测阻抗，请等设备恢复后再操作')
            mode=data.get('mode')
            if mode=='stop':
                self._stop()
                return {}
            recording=self.recording
            if 'prepared' in data:
                if not self.prepared or data['prepared']!=self.prepared[0]:
                    raise ValueError('记录已更换，请重新准备')
                recording=self.prepared[1]
            if recording and mode!='virtual':
                raise ValueError('回放页不连接真机')
            board=None
            port,label=None,''
            synthetic_id=None
            if 'device_id' in data and (recording or mode!='virtual'):
                raise ValueError('当前来源不能使用模拟设备配置')
            if mode=='real':
                item=self.candidates.get(data.get('id'))
                if not item or time.monotonic()-item[2]>120 or data.get('confirm') is not True:
                    raise ValueError('请重新扫描并确认要采集的设备')
                port,label,_=item[:3]
                if len(item)>3:
                    board=item[3]
                    if port not in runtime_sources.serial_candidates(board):
                        raise ValueError('串口已移除，请重新扫描')
            elif mode=='virtual' and not recording:
                # Legacy callers have already chosen simulation. A specified ID
                # must resolve exactly, even for two devices with the same size.
                synthetic_id=data.get('device_id','virtual')
                if not isinstance(synthetic_id,str) or synthetic_id not in runtime_sources.SYNTHETIC:
                    raise ValueError('请选择已登记的模拟设备')
                label='随机模拟 · '+runtime_sources.SYNTHETIC[synthetic_id]['model']
            elif mode!='virtual':
                raise ValueError('需要选择来源')
            self.imp=None
            self._stop()
            rt=Runtime(port=port,seconds=None,board=board,preset=synthetic_id or 'omni-8ch')
            rt.started=time.monotonic()
            rt.monitor=Scope(recording,loop_playback=data.get('loopPlayback',True) is True,
                             synthetic_id=synthetic_id)
            rt.monitor.expected_model=getattr(self,"ble_models",{}).get(port)
            if mode=='virtual' and not recording and data.get('profile')=='game':
                rt.monitor.game_demo=True
                label+=' · α / β 每两秒交替'
            if recording:
                label=recording.title
                rt.stream.source=recording.source
            self.runtime,self.label=rt,label
            self.message='正在接入'
            self.worker=threading.Thread(target=self._serve,args=(rt,))
            self.worker.start()
            return {}
        finally:
            self.lock.release()

    def snapshot(self,epoch,after):
        if not self.lock.acquire(False):
            return dict(message='正在释放原设备…')
        try:
            if self.imp:
                return dict(message=self.message,initial='real',impedance=dict(self.imp))
            rt=self.runtime
            if not rt or not rt.valid():
                return dict(message=self.message,initial=self.choice or self.initial)
            return dict(label=self.label,session=rt.stream.session,wave=rt.monitor.read(epoch,after),
                        source=rt.stream.source,elapsed=int(time.monotonic()-rt.started),
                        reason=rt.stream.latest['reason'])
        finally:
            self.lock.release()

    def active(self):
        rt=self.runtime
        if not rt or not rt.valid():
            raise PermissionError('当前未采集')
        return rt

    def samples(self,epoch,after,mode='raw',mains=50):
        rt=self.active()
        wave=rt.monitor.read(epoch,after,mode,mains)
        if mode=='cleaned':
            wave['quality']=quality(wave['flags'],wave['names'])
        start=wave['cursor']-len(wave['rows'])
        return dict(schema='omni.eeg.v1',source=rt.stream.source,session_id=rt.stream.session,
                    unit='uV',start=start,gap=bool(epoch and (epoch!=wave['epoch'] or after!=start)),**wave)

    def close(self):
        with self.lock:
            self.closed=True
            worker=self.imp_worker
        if worker and worker.is_alive():
            worker.join()
        with self.lock:
            self._stop()
            if self.prepared:
                self.prepared[1].storage.cleanup()
                self.prepared=None
