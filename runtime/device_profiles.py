"""Release-manifest-bound profiles. Profile data cannot import or select arbitrary drivers."""
from copy import deepcopy
import json
from pathlib import Path
import re

import eeg_input

SIMULATED = 'omni.simulated.8.game-v1'
EEG8 = 'omni.sdk.8.handshake-v1'
MUSMET = 'musmet.relaxed.eeg.v1'
_ROOT = Path(__file__).resolve().parent / 'devices'
# Reserve the built-in identities and preserve their order in the v1 registry.
_REQUIRED = {
    SIMULATED: ('虚拟公司', 'Virtual-8.v1.json', 'Omni', '脑电帽 · 8 导', 'synthetic'),
    EEG8: ('全域智能', 'OmniBCI-8CH.v1.json', 'OmniBCI', 'OmniBCI-8CH', 'ble'),
    MUSMET: ('虚拟公司', 'MUSMET.v1.json', 'g.tec', 'Unicorn Hybrid Black', 'public-replay'),
}
_CHANNELS = ['CH' + str(n) for n in range(1, 9)]
_COMMON = {'schema', 'version', 'company', 'id', 'brand', 'model', 'category', 'channels', 'sites', 'mapping'}


def _check(ok):
    if not ok:
        raise ValueError('设备配置与登记的型号、版本、数据来源或点位不符')


def _unique(pairs):
    values = dict(pairs)
    _check(len(values) == len(pairs))
    return values


def _safe(path):
    _check(not path.is_symlink() and not getattr(path, 'is_junction', lambda: False)())


def _nonempty(value):
    return isinstance(value, str) and bool(value.strip()) and value.isprintable()


def _physical(doc):
    _check(set(doc) == _COMMON | {'protocol', 'kind', 'capability', 'channel_names', 'hz_allowed', 'fixed_layout'})
    _check(doc['protocol'] == 'omnibci.eeg8/1' and doc['channel_names'] == _CHANNELS)
    rates = doc['hz_allowed']
    _check(isinstance(rates, list) and rates and all(type(n) is int and n in (250, 500, 1000) for n in rates)
           and len(set(rates)) == len(rates))
    if doc['id'] == EEG8:
        _check(doc['kind'] == 'amplifier' and rates == [250, 500, 1000])
    if doc['kind'] == 'amplifier':
        _check(doc['capability'] == 'channel-quality-only' and not doc['sites'] and doc['fixed_layout'] is None)
        return
    _check(doc['kind'] == 'fixed' and doc['capability'] == 'fixed-layout')
    fixed = doc['fixed_layout']
    _check(isinstance(fixed, dict) and set(fixed) == {'hardware', 'firmware', 'layout_id', 'revision',
                                                      'reference', 'source'})
    _check(_nonempty(fixed['source']) and all(eeg_input.text(fixed[k]) for k in fixed if k != 'source'))
    _check(all(fixed[k].lower() not in ('*', 'unknown', 'n/a') for k in ('hardware', 'firmware')))
    sites = doc['sites']
    _check(set(sites) == set(_CHANNELS) and all(s in eeg_input.SITES for s in sites.values())
           and len(set(sites.values())) == len(_CHANNELS))


def _virtual(doc):
    _check(type(doc.get('hz')) is int)
    if doc['category'] == 'synthetic':
        _check(set(doc) == _COMMON | {'hz','source','reference','device_id'})
        _check(doc['hz'] in (250,500) and doc['source']=='runtime_sources' and doc['reference']=='device')
        key=doc['device_id']
        _check(isinstance(key,str) and re.fullmatch(r'virtual2?|sim-[a-z0-9][a-z0-9-]{0,23}',key))
        _check((key=='virtual')==(doc['id']==SIMULATED))
        _check((key=='virtual2')==(doc['id']=='omni.simulated.virtual2.v1'))
        n=doc['channels']
        _check(1<=n<=64 and set(doc['sites'])=={'CH'+str(i) for i in range(1,n+1)})
        values=list(doc['sites'].values())
        allowed=set(eeg_input.SITES) | {'FT9','FT10','TP9','TP10','EARL','EARR'} | {
            side+str(i) for side in 'LR' for i in range(1,9)}
        _check(all(isinstance(v,str) and v in allowed for v in values)
               and len({v.upper() for v in values})==n)
    else:
        _check(doc['hz']==250)
        _check(doc['category'] == 'public-replay' and not doc['sites'])
        _check(set(doc) == _COMMON | {'hz', 'doi', 'license', 'credit', 'modifications',
                                      'source_sha256', 'clip_sha256'})
        _check(doc['doi'] == '10.5281/zenodo.18642655'
               and doc['license'] == 'https://creativecommons.org/licenses/by/4.0/')
        _check(all(_nonempty(doc[k]) for k in ('credit', 'modifications')))
        _check(all(isinstance(doc[k], str) and re.fullmatch('[0-9a-f]{64}', doc[k])
                   for k in ('source_sha256', 'clip_sha256')))


def _read(path):
    _safe(path)
    _check(path.is_file() and path.stat().st_size <= 16384)
    doc = json.loads(path.read_text(encoding='utf8'), object_pairs_hook=_unique)
    _check(isinstance(doc, dict) and _COMMON <= set(doc))
    _check(doc['schema'] == 'omni.device-profile/1' and type(doc['version']) is int and doc['version'] == 1)
    _check(all(eeg_input.text(doc[k]) for k in ('id', 'brand', 'company', 'model'))
           and re.fullmatch(r'[a-z][a-z0-9-]*(?:\.[a-z0-9-]+)+', doc['id']))
    _check(type(doc['channels']) is int and (doc['category']=='synthetic' or doc['channels']==8) and isinstance(doc['sites'], dict))
    _check(doc['company'] == path.parent.name and _nonempty(doc['mapping']))
    if doc['id'] in _REQUIRED:
        _check((doc['company'], path.name, doc['brand'], doc['model'], doc['category']) == _REQUIRED[doc['id']])
    if doc['category'] == 'ble':
        _check(doc['company'] != '虚拟公司')
        _physical(doc)
    else:
        _check(doc['company'] == '虚拟公司')
        _virtual(doc)
    return doc


def _load(root):
    _safe(root)
    profiles, models = {}, set()
    for company in sorted(root.iterdir()):
        _safe(company)
        if company.name == 'schema.json':
            continue
        _check(company.is_dir())
        for path in sorted(company.iterdir()):
            _check(path.suffix == '.json')
            doc = _read(path)
            model = doc['model'].casefold()
            _check(doc['id'] not in profiles and model not in models)
            profiles[doc['id']] = doc
            models.add(model)
    _check(_REQUIRED.keys() <= profiles.keys())
    ids=[p['device_id'] for p in profiles.values() if p['category']=='synthetic']
    _check(len(set(ids))==len(ids) and {'virtual','virtual2'}<=set(ids))
    return profiles


_PROFILES = _load(_ROOT)


def get(profile_id):
    """Return a detached, flat device-registry/1 entry. Unknown IDs raise KeyError."""
    profile = deepcopy(_PROFILES[profile_id])
    for key in ('schema', 'company', 'version', 'fixed_layout'):
        profile.pop(key, None)
    return profile


def synthetic_devices():
    entries={p['device_id']:get(k) for k,p in _PROFILES.items() if p['category']=='synthetic'}
    return {k:entries[k] for k in sorted(entries,key=lambda k:(not k.startswith('virtual'),k))}


def registry():
    keys = [*_REQUIRED, *sorted(_PROFILES.keys() - _REQUIRED.keys())]
    return dict(schema='omni.device-registry/1', revision='2026-12-30.1',
                profiles=[get(key) for key in keys])


def by_model(name):
    """Only exact hardware model names are eligible for BLE discovery."""
    for key, doc in _PROFILES.items():
        if doc['category'] == 'ble' and doc['model'] == name:
            return get(key)
    return None


def fixed_layout(hz, metadata=None, expected_model=None):
    """Match SDK board.info, scan name and exact revisions. Placement still needs consent."""
    if metadata is None or type(hz) is not int:
        return None
    model = getattr(metadata, 'model', None)
    if expected_model is not None and expected_model != model:
        return None
    profile = by_model(model)
    if not profile or profile['kind'] != 'fixed' or hz not in profile['hz_allowed']:
        return None
    from omnibci import DeviceMetadata, DeviceType
    fixed = _PROFILES[profile['id']]['fixed_layout']
    if (type(metadata) is not DeviceMetadata or metadata.device_type is not DeviceType.EEG8
            or metadata.hardware != fixed['hardware'] or metadata.firmware != fixed['firmware']):
        return None
    sites = {site: channel for channel, site in profile['sites'].items()}
    return dict(hz=hz, layout_id=fixed['layout_id'], revision=fixed['revision'],
                montage=eeg_input.layout(_CHANNELS, sites, fixed['reference'], 'fixed'))
