"""Trusted host only. One local reducer per selected consumer, no raw IPC."""
import time
from neuro_bridge import Bridge,QUALITY,BAND,CHANGE
class MetricReader:
    def __init__(self,station,client,fields,ttl,model='A'):
        if not client.device or not fields or not 0<ttl<=900:raise PermissionError()
        self.identity=(client.name,client.session,client.device,'feedback')
        self.station=station
        self.stream=station.src.active()
        self.scope=self.stream.monitor
        self.cursor=self.scope.cursor
        self.epoch=self.scope.epoch
        self.segment=None
        self.source=self.stream.stream.source
        if self.source not in ('virtual','replay'):raise PermissionError()
        self.bridge=Bridge()
        self.bridge.sources=(self.source,)
        self.bridge.switch(model)
        self.bridge.grant(self.identity,fields,ttl)
    def close(self):self.bridge.pause()
    def read(self):
        with self.station.lock:
            if self.stream is not self.station.src.runtime or self.stream.done.is_set():
                self.close()
            else:
                f=self.scope.read(self.epoch,self.cursor)
                if f['epoch']!=self.epoch or f['stale'] or len(f['rows'])!=f['cursor']-self.cursor:
                    self.close()
                elif f['rows']:
                    f.update(schema='omni.eeg.v1',unit='uV',mode='raw',source=self.source,
                        session_id=self.stream.stream.session,start=self.cursor,gap=False)
                    if self.source=='replay':
                        # Only reduce one contiguous, verified segment. Never join loop boundaries.
                        seg=f.pop('segments',[])
                        if len(seg)!=1 or f.get('dataset')!='MUSMET' or seg[0]['start']>self.cursor:
                            self.close()
                            return self.bridge.read(self.identity)
                        key=seg[0]['start'],seg[0]['cycle']
                        if self.segment is not None and self.segment!=key:
                            self.close()
                            return self.bridge.read(self.identity)
                        self.segment=key
                    self.bridge.ingest(f)
                    self.cursor=f['cursor']
            card=self.bridge.read(self.identity)
            if card['available']:
                card.update(input=dict(hz=self.scope.hz,channel=self.scope.names[0],
                    site=next((k for k,v in (self.scope.montage or {}).get('sites',{}).items() if v==self.scope.names[0]),None),
                    reference=(self.scope.montage or {}).get('reference')))
            return card
