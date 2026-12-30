"""Trusted local host. Only the result of read() can cross the tool boundary."""
import math
import statistics
import time
from dataclasses import dataclass

QUALITY, BAND, CHANGE = "signal.screen", "alpha.share", "alpha.delta"
REGISTRY = {
    QUALITY: ("首通道通过振幅、平线及频带能量初筛", "bool", [False, True]),
    BAND: ("首通道 8–13 Hz 占 4–30 Hz 功率比例", "ratio", [0, 1]),
    CHANGE: ("当前比例减本轮前三个合格窗比例中位数", "pp", [-100, 100]),
}
TTL = 3


def powers(x):
    n = len(x)
    mean = statistics.mean(x)
    y = [(v-mean)*(.5-.5*math.cos(2*math.pi*i/n)) for i, v in enumerate(x)]
    def bin_power(k):
        coeff = 2*math.cos(2*math.pi*k/n)
        a = b = 0.
        for v in y:
            a, b = v + coeff*a - b, a
        return a*a + b*b - coeff*a*b
    bins = [bin_power(k) for k in range(8, 61)]
    return sum(bins[8:19]), sum(bins)


@dataclass(frozen=True)
class Plugin:
    version: str
    infer: object
    decode: object
    capability: str = BAND
    calibration: str = "fixture-only"


def vector(x):
    a, total = powers(x)
    return {"spectrum": [a, total], "checks": {"complete": True}}


def scalar(x):
    alpha, total = powers(x)
    return {"fraction": alpha/total, "ok": True}


MODELS = {
    "A": Plugin("1.0", scalar,
                lambda d: (d["fraction"], d["ok"])),
    "B": Plugin("2.0", vector, lambda d: (d["spectrum"][0]/d["spectrum"][1],
                                         d["checks"]["complete"])),
}


class Bridge:
    def __init__(self, clock=time.monotonic, *, allow_runtime=False):
        self.inspect = False
        self.inspection = None
        self.sources = ("virtual","sdk","brainflow") if allow_runtime else ("virtual",)
        self.clock = clock
        self.sequence = 0
        self.grants = {}
        self.feed = None
        self.last = None
        self.switch("A")

    def clear(self, reason):
        self.reason = reason
        self.card = self.private = None
        self.base = []
        self.streak = 0
        self.pending = []

    def switch(self, key):
        plugin = MODELS[key]
        if plugin.capability != BAND or plugin.calibration != "fixture-only":
            raise ValueError("unsupported metric")
        self.model, self.plugin = key, plugin
        self.clear("recalibrate")

    def grant(self, identity, metrics, seconds, suggest=False):
        # Each share includes screening metadata and dependencies.
        metrics = frozenset(metrics)
        if (not 0 < seconds <= 900 or not metrics <= REGISTRY.keys()
                or QUALITY not in metrics or CHANGE in metrics and BAND not in metrics):
            raise ValueError("scope")
        if type(suggest) is not bool:
            raise ValueError("suggest")
        self.grants[identity] = metrics, self.clock()+seconds, suggest, self.sequence

    def revoke(self, identity):
        self.grants.pop(identity, None)

    def pause(self):
        self.grants.clear()
        self.clear("paused")

    def ingest(self, f):
        self.inspection = None
        try:
            if f and self.feed and (f["session_id"], f["epoch"]) != self.feed[:2]:
                self.pause()
                self.feed = self.last = None
                return
            if not f or f["stale"] is not False or f["gap"] is not False or not f["rows"]:
                self.clear("no_signal")
                return
            hz, names, rows = f["hz"], tuple(f["names"]), f["rows"]
            if (f["schema"] != "omni.eeg.v1" or f["unit"] != "uV"
                    or f["source"] not in self.sources or f.get("mode","raw") != "raw"
                    or type(hz) is not int or not 100 <= hz <= 4096
                    or type(f["start"]) is not int or f["start"] < 0
                    or type(f["cursor"]) is not int or not f["session_id"] or not f["epoch"]
                    or not names or len(set(names)) != len(names)
                    or f["start"] + len(rows) != f["cursor"]
                    or len(rows) > 5*hz or f.get("segments")
                    or any(len(r) != len(names) or any(type(v) not in (float,int)
                           or not math.isfinite(v) for v in r) for r in rows)):
                raise ValueError()
            feed = f["session_id"], f["epoch"], f["source"], hz, names
            if self.feed is not None and self.feed != feed:
                self.pause()
                self.feed = feed
                self.last = None
                return
            self.feed = feed
            if self.last is not None and (self.last != f["start"] or
                                          self.clock()-self.updated >= TTL):
                self.last = max(self.last, f["cursor"])
                self.updated = self.clock()
                self.clear("discontinuity")
                return
            self.last, self.updated = f["cursor"], self.clock()
            self.pending.extend(r[0] for r in rows)
            while len(self.pending) >= 2*hz:
                x, self.pending = self.pending[:2*hz], self.pending[2*hz:]
                peak = max(map(abs,x))
                flat = statistics.pstdev(x)
                fail = ('peak' if peak>150 else 'flat' if flat<.5 else
                        'energy' if powers(x)[1]<1 else None)
                if self.inspect:
                    end = f['cursor']-len(self.pending)
                    self.inspection = dict(start=end-len(x),end=end,peak=round(peak,2),
                                           std=round(flat,2),failed=fail)
                if fail:
                    self.clear("poor_signal")
                    return
                p = self.plugin
                self.private = p.infer(x)
                value, ok = p.decode(self.private)
                if (ok is not True or type(value) not in (int,float) or not 0 <= value <= 1):
                    self.clear("low_confidence")
                    return
                delta = None
                if len(self.base) < 3:
                    self.base.append(value)
                else:
                    delta = 100*(value-statistics.median(self.base))
                self.streak = self.streak+1 if delta is not None and delta >= 20 else 0
                self.sequence += 1
                self.card = (self.clock(), value, delta, self.streak)
                self.reason = None
        except Exception:
            self.clear("invalid_frame_or_plugin")

    def read(self, identity):
        now = self.clock()
        def reject(reason):
            return dict(schema="neuro/0.1", available=False, reason=reason, action="A0")
        grant = self.grants.get(identity)
        if not grant or now >= grant[1]:
            self.revoke(identity)
            return reject("not_authorized")
        if self.card is None:
            return reject(self.reason)
        at, value, delta, streak = self.card
        remaining = int(1000*(min(at+TTL, grant[1])-now))
        if remaining <= 0:
            if now >= at+TTL:
                self.clear("expired")
            return reject("expired")
        scope, _, suggest, since = grant
        if self.sequence <= since:
            return reject("waiting_for_new_window")
        metrics = []
        for key, v in [(QUALITY,True),(BAND,value),(CHANGE,delta)]:
            if key in scope:
                definition, unit, bounds = REGISTRY[key]
                metrics.append(dict(id=key, version=1, definition=definition, unit=unit,
                                    range=bounds.copy(), value=v, available=v is not None,
                                    reason="calibrating" if v is None else None))
        allowed = self.sequence-since >= 3 and suggest and CHANGE in scope and streak >= 3
        label = "模拟" if self.feed[2]=="virtual" else "实验信号"
        return dict(schema="neuro/0.1", available=True, source=self.feed[2],
                    producer=dict(id=self.model, version=self.plugin.version,
                                  calibration=self.plugin.calibration if self.feed[2]=="virtual" else "unvalidated"),
                    window_s=2, valid_for_ms=remaining, metrics=metrics,
                    baseline=("ready" if delta is not None else "collecting") if CHANGE in scope else None,
                    signal_quality="screen_pass", confidence="technical_pass_only",
                    action="A1" if allowed else "A0",
                    summary=label + (" · 连续三窗高于基线至少 20 个百分点" if allowed else " · 仅供观察"))
