"""Bundled control requirements only. No application paths or dynamic code loading."""
from copy import deepcopy
import json
from pathlib import Path

import eeg_input


def _unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError('模型配置字段重复')
    return obj


def _decode(raw):
    """Check the supported decoder and API contract before starting acquisition."""
    profile = json.loads(raw, object_pairs_hook=_unique)
    fixed = dict(schema='omni.model/1', company='全域智能', id='relative-alpha-v1',
                 version='1.0', kind='decoder', window_ms=1000, baseline_windows=20)
    if (not isinstance(profile, dict) or set(profile) != fixed.keys() | {'input', 'output'}
            or any(profile[k] != v or type(profile[k]) is not type(v) for k, v in fixed.items())):
        raise ValueError('控制解码器或配置版本不匹配')
    spec = eeg_input.validate(profile['input'])
    if (len(spec['regions']) != 1 or len(spec['regions'][0]['sites']) != 2
            or spec['reference'] is not None or not 100 <= spec['min_hz'] <= 2000):
        raise ValueError('控制解码器输入不匹配')
    out = profile['output']
    if (out != dict(schema='omni.control.v1', metric=profile['id'], metric_version='1.0',
                    value_range=[0, 1], ttl_ms=450, confidence=None)
            or type(out['ttl_ms']) is not int or any(type(n) is not int for n in out['value_range'])):
        raise ValueError('控制事件契约不匹配')
    return profile


def _load():
    # Files belong to the verified engine manifest. Never fall back to a guessed layout.
    root = Path(__file__).resolve().parent / 'models'
    path = root / '全域智能' / 'relative-alpha-v1.json'
    if root.is_symlink() or path.parent.is_symlink() or path.is_symlink() or not path.is_file():
        raise ValueError('缺少可信的控制解码器配置')
    return _decode(path.read_text(encoding='utf-8'))


_CONTROL = _load()
CONTROL_ID = _CONTROL['id']
CONTROL_SITES = tuple(_CONTROL['input']['regions'][0]['sites'])
CONTROL_MIN_HZ = _CONTROL['input']['min_hz']


def control_profile():
    """Return an independent copy of the verified built-in decoder declaration."""
    return deepcopy(_CONTROL)
