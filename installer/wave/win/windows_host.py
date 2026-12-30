"""Native x64 Win32 constellation host. No browser, script execution or remote code loading."""
import ctypes as c,ctypes.wintypes as w
import sys,os,time,json,io,hashlib,http.client,ssl,zipfile,re,queue,threading,tempfile
from pathlib import Path
KEY=re.compile(r'[a-z][a-z0-9]*(?:\.[a-z][a-z0-9-]*){2,6}/[0-9]{1,5}\.[0-9]{1,5}\.[0-9]{1,5}/[0-9a-f]{64}')
PINS={}
# RELAX_NATIVE
def key(a):return '/'.join((a['id'],a['version'],a['digest']))
STORE_SESSION='7e11f89fdb7d76a2d2c27ee720572aab'
COHORT='__WAVE_COHORT__'
RELAX_PLAYABLE=frozenset(['cn.omni.relax.catch/1.0.0/277e6b30c88497191ff725ec48a23be5f91c403ff5249b14e7a4271853d20e9a', 'cn.omni.relax.firefly/1.0.0/db550f415f1106bd67b2fd692d7ddf2a6b6c3f98a8d44b65a0d7b679cfc883fd', 'cn.omni.relax.fox/1.0.0/283e69fe2bcd5e3c15114e61b246a1109f2f4313df756913cfe95f19f3d580d6', 'cn.omni.relax.gate/1.0.0/2c86f9a3ee57969b38122e1d39b554c61d0202ddd75fb5ec15fbb3822abfe9e2', 'cn.omni.relax.lotus/1.0.0/a1911908c97891089355f0d4c2316c475356c5bb622d7a07128702aac096d91a'])
class VersionError(Exception):pass

def connection(timeout=12):
    if any(k in os.environ for k in ('SSL_CERT_FILE','SSL_CERT_DIR','SSLKEYLOGFILE','OMNI_QA_CA','CURL_CA_BUNDLE','REQUESTS_CA_BUNDLE')):
        raise VersionError('商店只使用系统信任证书，请移除自定义证书和密钥日志设置。')
    context=ssl.create_default_context()
    if not context.check_hostname or context.verify_mode!=ssl.CERT_REQUIRED:raise VersionError('无法验证商店证书。')
    context.minimum_version=ssl.TLSVersion.TLSv1_2
    return http.client.HTTPSConnection('wave-test.aicompare.club',443,context=context,timeout=timeout)

def response(h):
    r=h.getresponse()
    if 300<=r.status<400:
        raise VersionError('服务地址已改变，已阻止跳转。请重新打开同版本商店。')
    if not re.fullmatch('[0-9a-f]{64}',COHORT) or r.headers.get_all('X-Wave-Cohort')!=[COHORT]:
        raise VersionError('客户端与商店版本不一致，请下载本轮配套的 Wave。')
    if not re.fullmatch('[0-9a-f]{32}',STORE_SESSION) or r.headers.get_all('X-Wave-Session')!=[STORE_SESSION]:
        raise VersionError('商店会话不匹配，请重新打开本轮配套的 Wave。')
    return r

def get(path):
    if path!='/api/store' and not (path.startswith('/package/') and KEY.fullmatch(path[9:])):
        raise ValueError('不支持的地址')
    h=connection()
    try:
        h.request('GET',path)
        r=response(h)
        limit=131072 if path.startswith('/package/') else 4000000
        if r.status==404:raise VersionError('此版本已下架或不可用，请刷新商店。')
        if r.status!=200:raise ValueError()
        expected='application/json' if path=='/api/store' else 'application/octet-stream'
        if r.headers.get_content_type()!=expected or r.getheader('Content-Encoding','identity')!='identity':
            raise VersionError('商店响应格式不匹配，请刷新后重试。')
        body=r.read(limit+1)
        if not 0<len(body)<=limit:raise ValueError()
        return body
    except ssl.SSLError as ex:raise VersionError('无法验证商店安全连接，请检查本机测试站证书。') from ex
    finally:h.close()

def strict_json(raw):
    def unique(pairs):
        obj=dict(pairs)
        if len(obj)!=len(pairs):raise ValueError('重复字段')
        return obj
    def invalid(_):raise ValueError('无效数字')
    return json.loads(raw.decode('utf-8'),object_pairs_hook=unique,parse_constant=invalid)

def canonical(obj):
    return json.dumps(obj,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode()

def star_card(a):
    # The anonymous scope projection only includes approved, listed releases.
    # A beta here is open by consent. Invited and legacy releases are excluded.
    if set(a)!={'id','version','digest','name','author','subtitle','board','kind','channel','meta',
                'status','sites','minHz','contract'}:raise ValueError()
    if (a['id'].startswith('cn.omni.') or len(a['id'])>75 or not KEY.fullmatch(key(a))
        or not re.fullmatch(r'(?:0|[1-9][0-9]{0,4})(?:\.(?:0|[1-9][0-9]{0,4})){2}',a['version'])
        or a['kind']!='trigger' or a['channel'] not in ('public','beta') or a['status']!='安装'
        or not all(isinstance(a[k],str) and a[k].strip() and re.fullmatch(r'[a-zA-Z0-9一-鿿 ·_-]{1,30}',a[k])
                   for k in ('name','author'))):raise ValueError()
    board=a['board']
    if (not isinstance(board,dict) or set(board)!={'schema','points','style','protocol'}
        or board['schema']!='omni.constellation.v1' or board['style'] not in ('aurora','sunset','ocean')
        or board['protocol']!=['omni.ready.v1','omni.frame.v1','omni.finish.v1']):raise ValueError()
    points=board['points']
    if (not isinstance(points,list) or not 3<=len(points)<=18 or not all(type(n)==int and 0<=n<25 for n in points)
        or len(set(points))!=len(points) or a['subtitle']!=f'循迹点亮 {len(points)} 颗星'):raise ValueError()
    meta=dict(intro=a['subtitle'],rights='内置原创模板与平台许可素材',purpose='仅用本地 events 触发点亮，不采集或传输脑电',
              device='O1/O2 ≥250Hz',scope='脑电设备',audience=a['channel'])
    contract=dict(schema='omni.app.v1',releaseId=key(a),publisher=a['author'],availability='run',runtime=1,
                  signature='unsigned',capability='omni.control.v1',permissions=['events'],sites=['O1','O2'],
                  platforms=['Mac','Windows'],minHz=250)
    if (a['meta']!=meta or a['sites']!=contract['sites'] or type(a['minHz'])!=int or a['minHz']!=250
        or canonical(a['contract'])!=canonical(contract)):raise ValueError()
    return dict(a,players=1,guide=f'跟随标记，依次用信号点亮 {len(points)} 颗星，全部点亮即可完成一局。')

def scene_card(a):
    # Like star_card, accept only the bound anonymous single-user projection.
    # Without exact public consent, beta is excluded or shown as legacy.
    if set(a)!={'id','version','digest','name','author','subtitle','format','kind','guide','players',
                'channel','meta','status','sites','minHz','contract'}:raise ValueError()
    if (a['id'].startswith('cn.omni.') or len(a['id'])>75 or not KEY.fullmatch(key(a))
        or not re.fullmatch(r'(?:0|[1-9][0-9]{0,4})(?:\.(?:0|[1-9][0-9]{0,4})){2}',a['version'])
        or a['format']!='omni.scene.v1' or a['kind'] not in ('trigger','continuous')
        or a['channel'] not in ('public','beta') or a['status']!='安装' or type(a['players']) is not int or a['players']!=1):
        raise ValueError()
    for field,size in [('name',32),('author',48),('subtitle',46),('guide',240)]:
        if not scene_text(a[field],size):raise ValueError()
    meta=dict(intro=a['subtitle'],rights='投稿人确认拥有作品与素材发布权',
              purpose='仅本机使用授权控制事件，无原始脑电、网络或存储权限',
              device='O1/O2 ≥250Hz',scope='脑电设备',audience=a['channel'])
    contract=dict(schema='omni.app.v1',releaseId=key(a),publisher=a['author'],availability='run',runtime=1,
                  signature='unsigned',capability='omni.control.v1',permissions=['events'],sites=['O1','O2'],
                  platforms=['Mac','Windows'],minHz=250)
    if (a['meta']!=meta or a['sites']!=contract['sites'] or type(a['minHz'])!=int or a['minHz']!=250
        or canonical(a['contract'])!=canonical(contract)):raise ValueError()
    return dict(a)

def scene_text(value,limit):
    return (type(value) is str and value.strip() and len(value)<=limit
            and not re.search(r'[<>@"&\x00-\x1f]',value))

def catalog_cards(rows):
    if not isinstance(rows,list):raise ValueError()
    out=[]
    seen=set()
    for item in rows:
        k=key(item)
        if not KEY.fullmatch(k) or item['id'] in seen:raise ValueError('目录版本冲突')
        seen.add(item['id'])
        if 'board' in item or item.get('format')=='omni.scene.v1':
            try:out.append(star_card(item) if 'board' in item else scene_card(item))
            except (KeyError,TypeError,ValueError):pass
            continue
        a=dict(item)
        pin=PINS.get(a.get('feature'))
        if not pin or a['digest']!=pin['digest']:continue
        if any(a.get(f)!=pin['manifest'][f] for f in ('id','name','author','version')):raise ValueError()
        if a.get('players')!=pin['plan']['players'] or a.get('format')!='omni.relax.v1':raise ValueError()
        if a.get('sites')!=['O1','O2'] or a.get('minHz')!=250:raise ValueError()
        contract=a.get('contract') or {}
        if contract.get('releaseId')!=k or contract.get('publisher')!=a['author']:raise ValueError()
        if contract.get('availability')!='run' or a['players']==2:a['displayOnly']=True
        if not isinstance(a.get('subtitle'),str) or not isinstance(a.get('guide'),str):raise ValueError()
        out.append(a)
    return out

def public_catalog():
    return catalog_cards(strict_json(get('/api/store')))

def validate_scene(p):
    # Keep aligned with the Skill scene validator and CustomScene. Only the
    # immutable host interpreter sees the checked data; no package code runs.
    def check(x):
        if not x:raise ValueError('场景格式、表达式或资源预算不合规')
    FIELDS={'schema','protocol','players','background','state','layers','score','finish'}
    SCHEMA='omni.scene.v1'
    PROTO=['omni.ready.v1','omni.frame.v1','omni.finish.v1']
    UNARY=('sin','cos','abs','floor')
    BINARY=('+','-','*','/','%','>','<','>=','<=','==','min','max')
    check(type(p)==dict and set(p)==FIELDS and p['schema']==SCHEMA and p['protocol']==PROTO and type(p['players'])==int and p['players']==1)
    def color(x):check(isinstance(x,str) and re.fullmatch('#[0-9a-fA-F]{6}',x))
    color(p['background'])
    check(type(p['state'])==list and len(p['state'])<=32 and type(p['layers'])==list and 1<=len(p['layers'])<=96)
    refs=['dt','time','value','edge']+['s'+str(i) for i in range(len(p['state']))]
    budget=2048
    def expr(x,d=0):
        nonlocal budget
        budget-=1
        check(budget>=0 and d<=16)
        if type(x) in (int,float):check(abs(x)<=1000000)
        elif type(x)==str:check(x in refs)
        else:
            check(type(x)==list and 2<=len(x)<=4 and type(x[0])==str and x[0] in {2:UNARY,3:BINARY,4:('select',)}[len(x)])
            for child in x[1:]:expr(child,d+1)
    for x in p['state']+[p['score'],p['finish']]:expr(x)
    for layer in p['layers']:
        check(type(layer)==list and len(layer)==7 and layer[0] in ('rect','circle','text'))
        color(layer[1])
        check(isinstance(layer[2],str) and len(layer[2].encode('utf-16-le'))<=120 and not re.search(r'[<>\x00-\x1f]|://',layer[2]))
        for x in layer[3:]:expr(x)
    return p

def check_stars(raw,a):
    # Match OmniCloud scene/1.0's five-file envelope. Nothing is extracted or executed.
    if len(raw)>96*1024:raise ValueError()
    names=['manifest.json','eeg-input.json','control.json','index.html','cover.jpg']
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        if z.namelist()!=names or z.comment:raise ValueError()
        for i,limit in zip(z.infolist(),(4096,4096,4096,32768,81920)):
            if (i.flag_bits or i.compress_type or i.file_size!=i.compress_size or i.file_size>limit
                or i.filename!=i.orig_filename):raise ValueError()
        files=[z.read(n) for n in names]
    out=io.BytesIO()
    with zipfile.ZipFile(out,'w') as z:
        for name,body in zip(names,files):
            info=zipfile.ZipInfo(name)
            info.create_system=3  # Cloud canonical container, including on a Windows host.
            z.writestr(info,body)
    if out.getvalue()!=raw:raise ValueError()
    expected=dict(schema='omni.app.v1',runtime=1,permissions=['events'],entry='index.html',
                  id=a['id'],version=a['version'],name=a['name'],author=a['author'],subtitle=a['subtitle'],
                  guide='只使用触发事件，收集全部星点完成一轮',manual='点击星点或按空格依次点亮')
    # Match the exact trusted O1/O2, decoder, calibration, TTL and permissions.
    digest=lambda b:hashlib.sha256(b).hexdigest()
    if a.get('format')=='omni.scene.v1':
        scene_card(a)
        manifest=strict_json(files[0])
        if not scene_text(manifest['manual'],120):raise ValueError()
        expected.update(guide=a['guide'],manual=manifest['manual'])
        control=strict_json(files[2])
        if (control['kind']!=a['kind'] or control['output']!=('value' if a['kind']=='continuous' else 'rising-edge')
            or canonical(manifest)!=canonical(expected) or not files[4].startswith(b'\xff\xd8\xff')
            or not files[4].endswith(b'\xff\xd9')):raise ValueError()
        # The two supported declarations differ only in kind/output.
        control.update(kind='trigger',output='rising-edge')
        if (digest(canonical(strict_json(files[1])))!='6447be25158ef6699c67193b99909c19c3f2decb29b45d65e0a20ad5566ebadb'
            or digest(canonical(control))!='a466e276c0da5998ae1edb3c60a1f7c48a72f0310d6ae4dad7ec79a906f75332'):raise ValueError()
        return validate_scene(strict_json(files[3]))
    if (canonical(strict_json(files[0]))!=canonical(expected)
        or digest(canonical(strict_json(files[1])))!='6447be25158ef6699c67193b99909c19c3f2decb29b45d65e0a20ad5566ebadb'
        or digest(canonical(strict_json(files[2])))!='a466e276c0da5998ae1edb3c60a1f7c48a72f0310d6ae4dad7ec79a906f75332'
        or files[3]!=canonical(a['board'])
        or digest(files[4])!='76656ffaca4872b97829f7234861511aac397c880a7bf169d9ba43bcb548ab3c'):raise ValueError()
    return list(a['board']['points'])

def install(a,root,fetch=get):
    k=key(a)
    if not KEY.fullmatch(k):raise ValueError()
    if a.get('displayOnly') or a.get('players')!=1:raise ValueError('暂不支持试玩')
    # Recheck publication for every launch, before fetching or touching cached data.
    # Never accept a deep link, stale card, injected package reader or ZIP as permission.
    current=next((row for row in public_catalog() if key(row)==k),None)
    if current is None or canonical(a)!=canonical(current):
        raise VersionError('作品已更新、下架或不可见，请刷新商店。')
    a=current
    standard='board' in a or a.get('format')=='omni.scene.v1'
    if not standard and k not in RELAX_PLAYABLE:raise ValueError('暂不支持试玩')
    contract=a['contract']
    expected=dict(schema='omni.app.v1',releaseId=k,publisher=a['author'],availability='run',runtime=1,signature='unsigned',capability='omni.control.v1',permissions=['events'],sites=['O1','O2'],minHz=250)
    if any(contract.get(k)!=v for k,v in expected.items()) or 'Windows' not in contract['platforms']:raise ValueError('应用声明不兼容')
    dest=root/a['digest']
    digest=lambda b:hashlib.sha256(b).hexdigest()
    raw=get('/package/'+k) if standard else fetch('/package/'+k)
    if len(raw)>131072 or digest(raw)!=a['digest']:raise VersionError('下载与作品版本不一致，已停止安装。')
    if standard:result=check_stars(raw,a)
    else:
        pin=PINS[a['feature']]
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            if sorted(z.namelist())!=sorted(['manifest.json','eeg-input.json','control.json','index.html','cover.jpg']) or any(i.compress_type or i.file_size>131072 for i in z.infolist()):raise ValueError()
            m=strict_json(z.read('manifest.json'))
            if (pin['digest']!=a['digest'] or m!=pin['manifest'] or strict_json(z.read('index.html'))!=pin['plan']
                or m['runtime']!=1 or m['permissions']!=['events']):raise ValueError()
        result=pin['plan']
    cached=dest.read_bytes() if dest.is_file() and dest.stat().st_size<=131072 else b''
    if digest(cached)!=a['digest']:
        with tempfile.NamedTemporaryFile(dir=root,delete=False) as tmp:tmp.write(raw)
        os.replace(tmp.name,dest)
        if digest(dest.read_bytes())!=a['digest']:raise ValueError()
    return result

def tick(v,start,session,prev,armed):
    if v.get('source') not in ('sdk','brainflow','virtual') or v.get('schema')!='omni.control.v1':raise ValueError()
    identity=v['source'],v['session'],v['generation'],v['epoch']
    if session and session!=identity:raise ValueError()
    if v['positions']!=['O1','O2'] or v['hz']<250:raise ValueError()
    if v['state']=='calibrating':return identity,v['event_id'],False,False,'正在校准'
    if v['signal_quality']!='usable' or v['state'] not in ('idle','release','trigger') or not 0<=v['value']<=1 or not (time.monotonic()-start)*1000<v['remaining_ms']<=450:raise ValueError()
    i=v['event_id']
    if i<prev:raise ValueError()
    if i==prev:return identity,i,armed,False,'设备已连接'
    edge=armed and v['state']=='trigger' and v['value']>=.72
    return identity,i,(armed or v['value']<.58) and not edge,edge,'设备已连接'
class CloudAccount:
    """Session lives in this process only. Enter the code on the signed-in website."""
    def __init__(self):
        self.connection=connection
        self.clear()
    def clear(self):
        self.sid=self.csrf=self.email=''
    def call(self,op,**fields):
        raise PermissionError("仅限匿名试用")
        h=self.connection()
        headers={'X-Omni-Client':'desktop-v1','X-Omni-API':'1','Content-Type':'application/json',
                 'X-CSRF':self.csrf,'X-Request-ID':os.urandom(16).hex()}
        if self.sid:headers['Authorization']='Bearer '+self.sid
        try:
            h.request('POST','/api',json.dumps(dict(op=op,**fields)),headers)
            r=response(h)
            if r.status!=200 or r.getheader('X-Omni-API')!='1':raise ValueError('OmniCloud')
            return json.loads(r.read(4000000))
        finally:h.close()
    def pair(self):
        self.verifier=os.urandom(32).hex()
        return self.call('pair',challenge=hashlib.sha256(self.verifier.encode()).hexdigest())['pin']
    def exchange(self):
        result=self.call('exchange',verifier=self.verifier)
        if result.get('waiting'):return False
        self.sid=result['_session']
        self.verifier=''
        return self.refresh()
    def refresh(self):
        user=self.call('identity')['user']
        if not user:self.clear();return False
        self.email,self.csrf=user['email'],user['csrf']
        return True
    def logout(self):
        if self.refresh():self.call('logout')
        self.clear()
    def catalog(self):
        if self.sid and self.refresh():return self.call('view')['store']
        return public_catalog()
    def fetch(self,path):
        if not self.sid:return get(path)
        import base64
        app,version,digest=path.removeprefix('/package/').split('/')
        return base64.b64decode(self.call('play',app=app,version=version,digest=digest)['package'],validate=True)

def heading_width(name):
    return max(72,min(300,len(name)*27+8))

def details(app,root):
    if app.get('format')=='omni.scene.v1':scene_card(app)
    elif 'board' not in app:
        pin=PINS[app['feature']]
        if pin['digest']!=app['digest'] or pin['plan']['players']!=app['players']:raise ValueError()
    else:
        card=star_card({k:v for k,v in app.items() if k not in ('players','guide')})
        if canonical(card)!=canonical(app):raise ValueError()
    if app['sites']!=['O1','O2'] or app['minHz']!=250:raise ValueError()
    visible_only=app.get('displayOnly') or app['players']==2 or app['contract']['availability']!='run'
    cache=root/app['digest']
    try:installed=not visible_only and cache.is_file() and cache.stat().st_size<=131072 and hashlib.sha256(cache.read_bytes()).hexdigest()==app['digest']
    except OSError:installed=False
    return (app['name'],'v'+app['version'],app['guide'].replace('脑电信号','信号'),
            '所需脑电点位 · 后脑左右两侧    O1（左） / O2（右）    最低采样率 250 Hz',
            '仅展示 · 暂不支持双人试玩' if visible_only else '已安装' if installed else '',
            None if visible_only else '运行' if installed else '安装并运行')

def scene_cover(app):
    # Draw only the static illustration from the host's pinned engine. No
    # downloaded scene, session, authorization or input for display-only cards.
    if app.get('format')=='omni.scene.v1':
        # No untrusted preview script or JPEG decoder on this path.
        scene_card(app)
        image=object.__new__(NativeGame)
        image.batch=[['rect','#0a1030',[[0,0],[1020,400]]],
                     ['oval','#314679',[[420,60],[600,240]]],
                     ['oval','#b0fff4',[[468,108],[552,192]]],
                     ['text','#ffffff',[[510,316]],app['name']]]
        return image
    if 'board' in app:
        image=object.__new__(NativeGame)
        image.batch=[['rect','#0a1030',[[0,0],[1020,400]]]]
        for i in range(25):
            x,y=230+140*(i%5),48+76*(i//5)
            size=17 if i in app['board']['points'] else 6
            image.batch.append(['oval','#ffbc60' if size==17 else '#7388ad',[[x-size,y-size],[x+size,y+size]]])
        return image
    class Cover(NativeGame):
        def invoke(self,name,data):
            if name!='startScene':raise ValueError()
            self.script('function renderArt(input){RelaxGame(JSON.parse(input)).cover(ctx);return JSON.stringify(queue)}')
            self.result=super().invoke('renderArt',data)
    image=Cover(PINS[app['feature']]['plan']['scene'])
    try:
        raw=c.c_wchar_p()
        size=c.c_size_t()
        image.call('JsStringToPointer',image.result,c.byref(raw),c.byref(size))
        image.batch=json.loads(raw.value)
        return image
    finally:image.close()

DEVICE_ID=re.compile(r'ble-[0-9a-f]{32}')
SCAN_NOTES={'scanning':'正在搜索附近的头环，可停止搜索或自行选择其他来源。','found':'请选择找到的设备',
    'busy':'扫描正在结束，请稍后重试','empty':'未找到设备，请靠近后重试',
    'timeout':'扫描超时，请检查蓝牙并重试','permission':'未获扫描权限。需要受信任的前台 Wave 和蓝牙授权。',
    'cancelled':'已停止搜索','error':'搜索未完成，请检查蓝牙后重试。'}

def device_rows(info,found,scanning):
    rows=[('scan','真实设备   ·   '+('停止搜索' if scanning else '搜索附近的蓝牙设备')+'   ·   待实测')]
    for candidate in found:
        if not isinstance(candidate,dict):continue
        ident=candidate.get('id')
        if isinstance(ident,str) and DEVICE_ID.fullmatch(ident) and isinstance(candidate.get('label'),str):
            rows.append((ident,'真实设备   ·   '+' '.join(candidate['label'].split())[:48]))
    if current_mapping(info):
        rows.append(('map','核对设备与电极位置   ·   确认后才能使用'))
    rows.extend([('virtual','其他来源   ·   随机模拟 A   ·   O1、O2'),('virtual2','其他来源   ·   随机模拟 B   ·   O1、O2')])
    if info.get('replay_available') is True:
        rows.append(('musmet','公开回放   ·   MUSMET   ·   CC BY 4.0   ·   仅查看质量'))
    else:rows.append(('', '公开回放   ·   未找到通过校验的数据'))
    return rows

def current_mapping(info):
    if not (info.get('connected') and DEVICE_ID.fullmatch(info.get('device_id','')) and
            info.get('mapping_confirmed') is False and info.get('mapping_token')):return ''
    rows=info.get('channels') or []
    if not rows or not all(r.get('name') and r.get('site') for r in rows):return ''
    return '，'.join(r['name']+' → '+r['site'] for r in rows)

def can_play(info):
    return (isinstance(info,dict) and isinstance(info.get('device_id'),str) and isinstance(info.get('sites'),list) and all(isinstance(x,str) for x in info['sites'])
            and type(info.get('hz')) in (float,int) and info.get('connected') is True and info.get('ready') is True and
            info.get('mapping_confirmed') is True and (info.get('device_id') in ('virtual','virtual2') or bool(DEVICE_ID.fullmatch(info.get('device_id',''))))
            and info.get('provenance')!='replay' and {'O1','O2'}<=set(info.get('sites',[]))
            and info.get('hz',0)>=250)

def source_name(info):
    ident=info.get('device_id','')
    if isinstance(ident,str) and DEVICE_ID.fullmatch(ident) and info.get('provenance')=='sdk' and info.get('virtual') is False:
        return '真实头环 · OmniBCI-8CH · '+ident[-5:]
    return {'virtual':'随机模拟 A','virtual2':'随机模拟 B','musmet':'MUSMET 公开回放'}.get(ident,'来源未确认')

def consent_binding(info):
    # A status change must never turn an earlier user click into a different grant.
    if not isinstance(info,dict) or not can_play(info) or info.get('overall') not in ('良好','一般'):return None
    ident=info['device_id']
    random=ident in ('virtual','virtual2')
    if info.get('provenance')!=('virtual' if random else 'sdk') or info.get('virtual') is not random:return None
    channels=info.get('channels')
    if not isinstance(channels,list):return None
    mapping=[]
    for site in ('O1','O2'):
        matched=[row for row in channels if isinstance(row,dict) and row.get('site')==site]
        if len(matched)!=1 or matched[0].get('valid') is not True or matched[0].get('quality') not in ('良好','一般'):return None
        name=matched[0].get('name')
        if not isinstance(name,str) or not name.strip():return None
        mapping.append(name)
    if mapping[0]==mapping[1]:return None
    return ident,info['provenance'],info['hz'],tuple(mapping)

def allow_selection(station,app,shown):
    if not shown or not shown[1] or shown[0]!=app or not KEY.fullmatch(app) or not station.reuse() or consent_binding(station.status())!=shown[1]:return False
    if station.command('allow',app) is not True:return False
    if consent_binding(station.status())!=shown[1]:
        station.command('stop')
        return False
    return True

def choice_label(item,scanning):
    if item=='scan':return '停止搜索' if scanning else '搜索头环'
    if item=='map':return '核对点位'
    if item=='musmet':return '查看回放质量'
    if item in ('virtual','virtual2'):return '使用随机模拟'
    if item=='disconnect':return '断开连接'
    if item=='forget':return '清除历史'
    if item=='use':return '继续使用'
    return '连接头环' if item and DEVICE_ID.fullmatch(item) else '请选择设备'

def selected_ready(info,wanted):
    return bool(wanted and info.get('device_id')==wanted and consent_binding(info))

def setup_offer():
    return 'confirm','首次连接会下载设备组件及约 14 MB 的依赖，复用本机 Python 3.12 或 3.13。安装后可选择设备，游戏单独授权。'

def main(station):
    root=Path(os.environ['LOCALAPPDATA'])/'WaveTrial19768'/'Packages'
    root.mkdir(parents=True,exist_ok=True)
    launch=Path(__file__).with_name('launch.txt')
    target=sys.argv[1] if len(sys.argv)==2 else launch.read_text('ascii') if launch.exists() else ''
    if target and not KEY.fullmatch(target):return
    u=c.WinDLL('user32',use_last_error=True)
    u.CreateWindowExW.argtypes=[w.DWORD,w.LPCWSTR,w.LPCWSTR,w.DWORD,c.c_int,c.c_int,c.c_int,c.c_int,w.HWND,w.HMENU,w.HINSTANCE,c.c_void_p]
    u.CreateWindowExW.restype=w.HWND
    u.SendMessageW.argtypes=[w.HWND,w.UINT,w.WPARAM,w.LPARAM]
    u.SendMessageW.restype=w.LPARAM
    u.SetWindowTextW.argtypes=[w.HWND,w.LPCWSTR]
    u.IsWindow.argtypes=[w.HWND]
    u.ShowWindow.argtypes=[w.HWND,c.c_int]
    u.MessageBoxW.argtypes=[w.HWND,w.LPCWSTR,w.LPCWSTR,w.UINT]
    u.IsDialogMessageW.argtypes=[w.HWND,c.POINTER(w.MSG)]
    def make(cls,title,style,x,y,width,height,parent=None):
        h=u.CreateWindowExW(0,cls,title,style,x,y,width,height,parent,None,None,None)
        if not h:raise c.WinError(c.get_last_error())
        return h
    wnd=make('STATIC','Wave',0x10ca0000,120,90,720,590)
    def child(cls,title,x,y,width,height,extra=0):
        return make(cls,title,0x50010000|extra,x,y,width,height,wnd)
    home=child('BUTTON','应用',35,12,90,36)
    hardware=child('BUTTON','硬件',135,12,90,36)
    title=child('STATIC','Wave',241,22,425,28)
    sources=[];resume=False;wanted='';shown=None
    status=child('STATIC','正在读取应用商店…',35,60,620,60)
    items=child('LISTBOX','',35,126,620,240,0x208001)
    grid=child('STATIC','',35,130,600,210,1)
    action=child('BUTTON','运行',35,400,144,44)
    back=child('BUTTON','返回商店',204,400,144,44)
    heading=child('STATIC','',35,52,300,32,0x4000)
    version=child('STATIC','',340,61,94,23)
    badge=child('STATIC','',435,63,220,24,2)
    intro=child('STATIC','',35,85,630,40)
    requirements=child('STATIC','',35,397,635,42)
    gd=c.windll.gdi32
    gd.CreateFontW.restype=c.c_void_p
    def set_font(obj,size,weight):
        font=gd.CreateFontW(-size,0,0,0,weight,0,0,0,1,0,0,5,0,c.c_wchar_p('Microsoft YaHei UI'))
        if font:u.SendMessageW(obj,0x30,font,1)
    for obj,size,weight in [(heading,25,650),(version,14,400),(badge,15,400),(intro,15,400),(requirements,16,500)]:
        set_font(obj,size,weight);u.ShowWindow(obj,0)
    account=CloudAccount()
    login=child('BUTTON','登录',364,400,135,44)
    u.ShowWindow(login,0)
    close=child('BUTTON','退出',516,400,144,44)
    u.ShowWindow(back,0);u.ShowWindow(grid,0)
    if not u.IsWindow(wnd):return
    u.GetForegroundWindow.restype=w.HWND
    q=queue.Queue()
    game=None;relax=False;paint_at=0
    apps=[];mode='loading';selected=None;points=None;count=0;epoch=0;reading=False
    def job(kind,func):
        idx=epoch
        def work():
            try:q.put((idx,kind,func()))
            except VersionError as ex:q.put((idx,'version-error',str(ex)))
            except Exception:q.put((idx,'error',kind))
        threading.Thread(target=work,daemon=True).start()
    text=u.SetWindowTextW
    artwork=None
    u.MoveWindow.argtypes=[w.HWND,c.c_int,c.c_int,c.c_int,c.c_int,w.BOOL]
    def detail_layout(show):
        nonlocal artwork
        if not show:artwork=None
        for obj in (heading,version,badge,intro,requirements):u.ShowWindow(obj,5 if show else 0)
        u.ShowWindow(status,0 if show else 5)
        for obj,x in ((action,35),(back,204),(close,516)):
            u.MoveWindow(obj,x,455 if show else 400,144,44,True)
        u.InvalidateRect(c.c_void_p(wnd),None,True)
    def show_details(app):
        nonlocal selected,mode,artwork
        selected=app;mode='details'
        name,ver,guide,sites,state,label=details(app,root)
        width=heading_width(name)
        u.MoveWindow(heading,35,52,width,32,True)
        u.MoveWindow(version,40+width,61,94,23,True)
        text(title,'Wave     /     应用详情')
        for obj,value in ((heading,name),(version,ver),(badge,state),(intro,guide),(requirements,sites)):
            text(obj,value)
        u.ShowWindow(items,0);u.ShowWindow(back,5)
        text(action,label or '');u.ShowWindow(action,5 if label else 0)
        detail_layout(True)
        try:artwork=scene_cover(app)
        except Exception:
            text(badge,'图片暂不可用  '+state)
    cancel=threading.Event()
    progress=child('STATIC','',35,150,620,100)
    u.ShowWindow(progress,0)
    def setup_screen(stage,note):
        nonlocal mode
        mode=stage
        text(title,'Wave   /   准备连接设备    ·    Python %s.%s' % sys.version_info[:2])
        text(status,note)
        for obj in (grid,items,login):u.ShowWindow(obj,0)
        u.ShowWindow(progress,5 if stage=='installing' else 0)
        text(progress,'')
        text(back,'稍后' if stage=='confirm' else '返回商店')
        text(action,dict(confirm='下载并继续',installing='取消',failed='重试')[stage])
        u.ShowWindow(action,5)
        u.ShowWindow(back,0 if stage=='installing' else 5)
        if stage=='failed' and note==LEGACY_BUSY:
            text(login,'查看原设备页');u.ShowWindow(login,5)
    def setup(approved=False):
        nonlocal cancel,epoch
        station.approved=approved
        epoch+=1
        idx=epoch
        stop=cancel=threading.Event()
        setup_screen('installing','正在检查设备组件…')
        def run():
            try:
                return station.ensure(approved,stop,lambda msg:q.put((idx,'progress',msg)))
            except (SetupProblem,VersionError) as ex:return str(ex)
            except OSError:return '无法写入设备组件，请检查可用空间和文件权限。'
            except Exception:return '设备组件未能启动，请关闭其他 Wave 窗口后重试。'
        job('setup',run)
    def catalog():
        cancel.set()
        stop_scan()
        detail_layout(False)
        text(back,'返回商店');u.ShowWindow(progress,0)
        nonlocal epoch,mode,reading
        nonlocal game,relax,resume,wanted,shown
        resume=False;wanted='';shown=None;station.command('stop');station.command('library')
        if game:game.close();game=None
        relax=False
        u.InvalidateRect(c.c_void_p(wnd),None,True)
        epoch+=1;reading=False;mode='loading'
        text(title,'Wave     /     全部应用');text(status,'正在检查最新版本…')
        u.ShowWindow(items,5);u.ShowWindow(grid,0);u.ShowWindow(back,0);u.ShowWindow(action,0)
        u.ShowWindow(login,0);job('list',account.catalog)
    def describe(info):
        return source_name(info)+'    '+(' / '.join(info['sites']) or '位置待确认')+'    '+str(info['hz'])+' Hz'
    scan_job='';found=[];poll_at=0.;scan_end=0.;refresh_at=0.
    def stop_scan():
        nonlocal scan_job,found
        if scan_job:station.command('scan.cancel',scan_job)
        scan_job='';found=[]
    def update_scan(data):
        nonlocal scan_job,found,poll_at,scan_end
        data=data if isinstance(data,dict) else {}
        state=data.get('state','permission')
        token=data.get('job','')
        if scan_job and token!=scan_job:
            stop_scan();state='error'
        if state=='scanning' and token:
            if not scan_job:scan_end=time.monotonic()+15
            scan_job=token;poll_at=time.monotonic()+.35
            if time.monotonic()>=scan_end:
                stop_scan();state='timeout'
            elif mode=='hardware' and sources and sources[0][1].find('停止搜索')>=0:return
        else:
            found=data.get('results',[]) if state=='found' else []
            scan_job=''
        hardware_page(SCAN_NOTES.get(state,SCAN_NOTES['error']),True)
    def hardware_page(note='',refresh=False):
        nonlocal mode,epoch,sources,refresh_at
        if not station.reuse():
            setup();return
        if not refresh:
            stop_scan()
            station.command('stop')
            station.command('library')
        previous=u.SendMessageW(items,0x188,0,0) if refresh else -1
        previous_key=sources[previous][0] if 0<=previous<len(sources) else None
        epoch+=1;mode='hardware'
        text(title,'硬件  /  设备管理')
        info=station.status()
        refresh_at=time.monotonic()+1.5 if info.get('device_id') and not scan_job else 0.
        hint='请先搜索并选择头环。本版 Windows 真机身份尚未核验，扫描受限。' if not info['connected'] else '切换设备后，游戏需重新授权。'
        state=describe(info)+'  ·  '+info.get('overall','未知') if info['connected'] else '未连接设备'
        reason=info.get('reason','')
        text(status,(note or hint)+'\r\n'+state+('  ·  '+reason if reason and reason!=state else ''))
        for obj in (login,grid):u.ShowWindow(obj,0)
        for obj in (items,back,action):u.ShowWindow(obj,5)
        u.SendMessageW(items,0x184,0,0)
        sources=device_rows(info,found,bool(scan_job))
        if resume and consent_binding(info):sources.insert(1,('use','继续使用当前设备   ·   '+source_name(info)))
        if info.get('device_id'):sources.append(('disconnect','断开当前应用'))
        if info.get('history'):sources.append(('forget','清除本机历史'))
        rows=info.get('channels',[])
        for j in range(0,len(rows),4):
            sources.append(('', '    '.join(r['name']+' '+(r['site'] or '—')+' '+r['quality'] for r in rows[j:j+4])))
        for _,name in sources+[('','历史 · '+describe(r)) for r in info.get('history',[])]:
            label=c.create_unicode_buffer(name)
            u.SendMessageW(items,0x180,0,c.addressof(label))
        index=next((i for i,(k,_) in enumerate(sources) if k and k==previous_key),0)
        u.SendMessageW(items,0x186,index,0)
        text(action,choice_label(sources[index][0],bool(scan_job)))
    def prepare(note=''):
        nonlocal mode,resume,wanted,shown
        shown=None
        admitted=station.reuse() and station.status().get('connected') and station.command('app',key(selected)) is True
        info=station.status()
        binding=consent_binding(info) if admitted else None
        if not binding or (wanted and info['device_id']!=wanted):
            resume=True;hardware_page(note);return
        shown=(key(selected),binding);wanted='';resume=False;mode='ready'
        text(title,selected['name'])
        text(status,(note or source_name(info)+'  ·  O1 / O2  ·  '+str(info['hz'])+' Hz  ·  信号'+info['overall'])+
             '\r\n仅本局读取控制事件，退出即停止。原始信号留在本机。可点「硬件」更换来源。')
        text(action,'授权并继续');u.ShowWindow(action,5);u.ShowWindow(items,0)
        if not relax:u.ShowWindow(grid,5)
    def open_app(a):
        nonlocal epoch,selected,mode,count
        if a.get('displayOnly') or a.get('players')==2:
            text(status,'需要两套独立设备，暂不支持试玩。');return
        if a.get('feature') and not a.get('format'):
            text(status,'此作品仅限 Mac。');return
        detail_layout(False)
        epoch+=1;count=0;mode='loading';selected=a
        u.ShowWindow(items,0);u.ShowWindow(action,0);u.ShowWindow(back,5)
        text(title,a['name']);text(status,'正在准备应用…')
        u.ShowWindow(login,0);job('installed',lambda:install(a,root,account.fetch))
    def show_board():
        cells=['●' if i in points[:count] else '◎' if count<len(points) and points[count]==i else '·' for i in range(25)]
        text(grid,'\r\n\r\n'.join('　　　　'.join(cells[i:i+5]) for i in range(0,25,5)))
    def connect():
        nonlocal epoch,mode,session,prev,armed,reading,game
        nonlocal shown,resume,wanted
        if not allow_selection(station,key(selected),shown):
            shown=None;resume=True;wanted=''
            hardware_page('未获授权或设备已变化。请重新选择设备。');return
        if relax and not game:
            try:game=NativeGame(plan)
            except Exception:
                station.command('stop');text(status,'系统引擎不可用，请返回应用列表。');return
        mode='live';session=None;prev=-1;armed=False;reading=False;epoch+=1
        text(status,'正在校准');text(action,'暂停')
    port=None;session=None;prev=-1;armed=False;next_read=0
    def pause(reason):
        nonlocal epoch,mode,armed,reading
        epoch+=1;armed=False;reading=False;mode='ready'
        station.command('stop')
        if game:game.feed()
        text(status,reason);text(action,'重新检查');mode='check'
    station.inspect_async()
    catalog()
    msg=w.MSG();last_label=''
    while u.IsWindow(wnd):
        while u.PeekMessageW(c.byref(msg),None,0,0,1):
            if msg.message==0x202:
                if msg.hWnd==close:cancel.set();return
                if msg.hWnd==hardware and mode in ('list','details','ready','check'):
                    resume=mode in ('ready','check');wanted='';shown=None
                    target='';detail_layout(False);hardware_page()
                if msg.hWnd==home and mode in ('list','details','hardware','ready','live','done','retry','confirm','failed','installing'):
                    target='';catalog()
                if msg.hWnd==back:target='';catalog()
                if msg.hWnd==login and mode=='failed':
                    u.ShowWindow(login,0)
                    job('legacy',lambda:legacy_console(Path.home(),True))
                if msg.hWnd==login and mode=='list':
                    epoch+=1;mode='loading'
                    for button in (login,action,items):u.ShowWindow(button,0)
                    text(status,'正在连接 OmniCloud…')
                    if account.sid:job('logout',account.logout)
                    else:job('pair',account.pair)
                if msg.hWnd==action:
                    if mode=='list':
                        i=u.SendMessageW(items,0x188,0,0)
                        if 0<=i<len(apps):show_details(apps[i])
                    elif mode=='details' and not selected.get('displayOnly') and selected['players']==1:open_app(selected)
                    elif mode=='confirm':setup(True)
                    elif mode=='failed':setup(station.approved)
                    elif mode=='installing':
                        cancel.set()
                        text(status,'已取消连接。可以继续浏览商店。')
                        target='';catalog()
                    elif mode=='scan_permission':
                        epoch+=1
                        station.abort_prompt()
                        setup()
                    elif mode=='hardware':
                        choice=u.SendMessageW(items,0x188,0,0)
                        if 0<=choice<len(sources):
                            item=sources[choice][0]
                            if not item:continue
                            if item=='use':
                                if scan_job:stop_scan()
                                wanted=station.status().get('device_id','')
                                if wanted:prepare()
                                else:hardware_page('连接已断开，请重新选择。',True)
                                continue
                            if item=='scan':
                                if scan_job:
                                    stop_scan();hardware_page('已停止搜索',True)
                                else:
                                    mode='scan_permission'
                                    text(status,'正在检查扫描权限。如系统询问，请确认是否允许搜索。')
                                    text(action,'取消搜索');u.ShowWindow(back,0)
                                    job('scan',lambda:station.command('scan.start'))
                                continue
                            if scan_job:stop_scan()
                            if item=='map':
                                state=station.status();mapping=current_mapping(state)
                                if not mapping:
                                    hardware_page('设备状态已改变，请重新确认。',True);continue
                                question=state['label']+'\r\n'+mapping+'\r\n请按实际佩戴核对。通道与电极位置是否一致？'
                                if u.MessageBoxW(wnd,question,'核对通道与电极位置',0x124)!=6:continue
                                wanted=state['device_id'];request=('confirm.mapping',state['mapping_token'])
                            elif item in ('forget','disconnect'):wanted='';request=(item,'')
                            else:
                                wanted=item;request=('connect',item)
                            mode='waiting'
                            text(status,'正在处理设备…')
                            u.ShowWindow(action,0);u.ShowWindow(back,0)
                            job('hardware',lambda request=request:station.command(*request))
                    elif mode=='check':prepare()
                    elif mode=='ready':connect()
                    elif mode=='live':pause('已暂停')
                    elif mode=='paired':
                        mode='loading';u.ShowWindow(action,0);job('exchange',account.exchange)
                    elif mode=='retry':catalog()
            u.TranslateMessage(c.byref(msg));u.DispatchMessageW(c.byref(msg))
        if mode=='hardware':
            index=u.SendMessageW(items,0x188,0,0)
            choice=sources[index][0] if 0<=index<len(sources) else ''
            label=choice_label(choice,bool(scan_job))
            if label!=last_label:text(action,label);last_label=label
        else:last_label=''
        if artwork and mode=='details' and time.monotonic()>paint_at:
            artwork.paint(wnd);paint_at=time.monotonic()+.25
        if game and mode=='live' and u.GetForegroundWindow()!=wnd:pause('切到后台，已暂停')
        if mode in ('live','check') and game and game.batch and time.monotonic()>paint_at:
            game.paint(wnd);paint_at=time.monotonic()+.1
        if mode=='live' and not reading and time.monotonic()>=next_read:
            reading=True;start=time.monotonic()
            job('event',lambda app=key(selected):station.command('event',app))
        if mode=='hardware' and scan_job and time.monotonic()>=poll_at:
            update_scan(station.command('scan.status',scan_job))
        if mode=='hardware' and not scan_job and refresh_at and time.monotonic()>=refresh_at:
            if resume and selected_ready(station.status(),wanted):prepare()
            else:hardware_page(refresh=True)
        try:idx,kind,value=q.get(timeout=.02)
        except queue.Empty:continue
        if idx!=epoch:continue
        if kind=='version-error':
            mode='retry';text(status,value);text(action,'刷新商店');u.ShowWindow(action,5)
        elif kind=='progress':
            text(status,'正在准备设备组件，完成后会自动继续。')
            text(progress,value)
            if value.startswith('已打开安装助手'):text(action,'返回商店')
        elif kind=='setup' and value is True:
            u.ShowWindow(progress,0);text(back,'返回商店')
            hardware_page(note='设备组件已就绪。请选择头环或其他信号来源。')
        elif kind=='setup' and value is None:
            setup_screen(*setup_offer())
        elif kind=='setup' or (kind=='error' and value=='setup'):
            setup_screen('failed',value if kind=='setup' else '未能准备设备组件，请重试。')
        elif kind=='legacy' or (kind=='error' and value=='legacy'):
            text(status,'已请求打开原设备页。停止原采集后，请回到 Wave 重试。' if kind=='legacy' and value is True else '原设备页未响应或已关闭。请检查原应用的采集状态，然后重试。')
        elif kind=='scan':update_scan(value)
        elif kind=='error' and value=='scan':hardware_page(SCAN_NOTES['error'],True)
        elif kind=='hardware':
            if not value:wanted='';hardware_page('操作未完成。请检查设备、权限或重新搜索。',True)
            elif resume and selected_ready(station.status(),wanted):prepare()
            elif current_mapping(station.status()):hardware_page('请核对通道与电极位置。',True)
            else:hardware_page(refresh=True)
        elif kind=='error' and value=='hardware':wanted='';hardware_page(note='连接失败，请重试或切换信号来源。')
        elif kind=='pair':
            text(status,'请在官网登录，进入商店 → 账号 → 设备授权 → 桌面客户端。输入 '+value+'（3 分钟有效，请勿分享）。')
            text(action,'已授权，继续');u.ShowWindow(action,5);u.ShowWindow(back,5);mode='paired'
        elif kind=='exchange' and not value:
            text(status,'尚未确认，请在官网授权后继续，或返回商店重试。')
            u.ShowWindow(action,5);mode='paired'
        elif kind in ('exchange','logout'):catalog()
        elif kind=='list':
            text(login,'退出账号' if account.sid else '登录');u.ShowWindow(login,0)
            if account.sid:text(title,'Wave     /     '+account.email)
            apps=value;u.SendMessageW(items,0x184,0,0)
            for a in apps:
                label=c.create_unicode_buffer(a['name']+'    '+a['subtitle']+(' · 暂不支持试玩' if a.get('displayOnly') or a.get('players')==2 else ''))
                u.SendMessageW(items,0x180,0,c.addressof(label))
            if target:
                chosen=next((a for a in apps if key(a)==target),None)
                if chosen:show_details(chosen);continue
                text(status,'指定版本已更新、下架或不可见，请重新选择。');target=''
            else:text(status,'选择作品查看玩法和设备要求。可在「硬件」中管理设备。   '+station.discovery)
            if not apps:
                mode='retry';text(status,'暂时没有可用的作品。');text(action,'刷新商店');u.ShowWindow(action,5);continue
            u.SendMessageW(items,0x186,0,0)
            text(action,'查看详情');u.ShowWindow(action,5);mode='list'
        elif kind=='installed':
            if target and len(sys.argv)==1 and launch.exists():
                try:launch.unlink()
                except OSError:pass
            target=''
            if value is None:
                text(status,'已校验此版本。Windows 暂不支持此作品的渲染，请使用 Mac 客户端。');continue
            if isinstance(value,dict):
                if value['players']==2:
                    text(status,'当前仅支持一路设备，双人需要独立授权与校准。');continue
                plan=value;relax=True;prepare();continue
            points=value;show_board();prepare()
        elif kind=='event':
            reading=False;next_read=time.monotonic()+.095
            if not isinstance(value,dict):
                pause(station.discovery or '信号已中断，请重新检查设备。');continue
            if not shown or shown[0]!=key(selected) or value.get('source')!=shown[1][1]:
                pause('信号来源已变化，请重新选择设备。');continue
            if game:
                try:label,done=game.feed(value,start)
                except Exception:label,done='输入异常，已停止',True
                text(status,label)
                if done:
                    station.command('stop');game.close();game=None;mode='check';text(action,'再玩一次')
                continue
            try:session,prev,armed,edge,label=tick(value,start,session,prev,armed)
            except Exception:pause('信号不可用或设备不兼容。请检查 O1 / O2 和采样率。');continue
            if edge:count+=1;show_board()
            text(status,label+'     已点亮 '+str(count)+' / '+str(len(points)))
            if count==len(points):
                station.command('stop');text(status,'星图完成    '+str(100*count)+' 分');mode='done';u.ShowWindow(action,0)
        elif value in ('pair','exchange','logout'):
            mode='retry';text(status,'账号操作未确认，请刷新后重试。可在官网撤销全部会话。')
            text(action,'刷新');u.ShowWindow(action,5)
        elif value=='event':pause('连接中断，已停止计分。请检查本机设备。')
        else:mode='retry';text(status,'下载或校验未完成。请检查网络后重试。');text(action,'重试');u.ShowWindow(action,5)

from contextlib import contextmanager

VERSION='2026.12.29.3'
PROTOCOL='omni.device-hub/2'
SIZE=1786970
PUBLISHER=''
PACKAGE_PIN='096c93abdeabc0940cef1adc769eaa67780d1a47ec3fb212907eb11a10fa08dc'
MANIFEST_PIN='18f282b5b01c2a52fa0655a694e30eeb8c3d59763829535155abe69486530845'
class SetupProblem(Exception):pass

def checkpoint(cancel):
    if cancel.is_set():raise SetupProblem('已取消连接。')

def transfer_text(size,elapsed):
    eta=''
    if elapsed>=1 and 0<size<SIZE:
        eta='，预计还需约 %d 秒'%max(1,round((SIZE-size)*elapsed/size))
    return '正在下载安装助手   %d%%   %.2f / %.2f MB%s'%(size*100//SIZE,size/1048576,SIZE/1048576,eta)

def download(cancel,notify):
    # Only this coordinator can return bytes to the installer. An interrupted
    # socket worker has no access to the filesystem, service or UI.
    deadline=time.monotonic()+TRANSFER_LIMIT
    abort=threading.Event()
    messages=queue.Queue()
    transport={}
    def transfer():
        try:messages.put(('done',receive(abort,lambda text:messages.put(('progress',text)),transport)))
        except Exception as error:messages.put(('error',error))
    threading.Thread(target=transfer,daemon=True).start()
    try:
        while True:
            checkpoint(cancel)
            remaining=deadline-time.monotonic()
            if remaining<=0:raise SetupProblem('下载超时，请检查网络后重试。')
            try:kind,result=messages.get(timeout=min(.05,remaining))
            except queue.Empty:continue
            checkpoint(cancel)
            if kind=='progress':notify(result)
            elif kind=='error':raise result
            else:return result
    finally:
        abort.set()
        # A server can return Connection: close, detaching the response
        # socket from HTTPConnection. Keep the original socket as well.
        link=transport.get('connection')
        sock=transport.get('socket') or getattr(link,'sock',None)
        if sock:
            try:sock.shutdown(2)
            except OSError:pass
            try:sock.close()
            except OSError:pass

TRANSFER_LIMIT=600
def receive(cancel,notify,transport):
    for attempt in range(2):
        checkpoint(cancel)
        h=None
        try:
            from urllib.parse import urlsplit
            host='github.com'
            path='/Omni-Intel/OmniRuntime/releases/download/v2026.12.29.3-setup4/OmniRuntime-Windows-'+VERSION+'.zip'
            notify('正在连接 GitHub…' if not attempt else '网络中断，正在重新下载…')
            for hop in range(2):
                checkpoint(cancel)
                h=http.client.HTTPSConnection(host,timeout=15,context=ssl.create_default_context())
                transport['connection']=h
                h.request('GET',path,headers={'Accept-Encoding':'identity'})
                transport['socket']=h.sock
                r=h.getresponse()
                if r.status==200:break
                if hop or r.status not in (301,302,303,307,308):raise SetupProblem('GitHub 组件版本尚不可用。')
                u=urlsplit(r.getheader('Location',''))
                if (u.scheme!='https' or u.netloc!='release-assets.githubusercontent.com' or u.fragment or
                        not u.query or not u.path.startswith('/github-production-release-asset/')):
                    raise SetupProblem('组件发行来源不符。')
                h.close()
                host=u.netloc
                path=u.path+'?'+u.query
            if r.getheader('Content-Encoding','identity')!='identity':raise SetupProblem('组件传输格式不符。')
            if r.getheader('Content-Length') not in (None,str(SIZE)):
                raise SetupProblem('设备组件大小与此版本不符，已停止安装。')
            data=bytearray()
            start=last=time.monotonic()
            notify(transfer_text(0,0))
            while len(data)<SIZE:
                checkpoint(cancel)
                block=r.read1(min(65536,SIZE-len(data)))
                if not block:raise ConnectionError()
                data.extend(block)
                now=time.monotonic()
                if now-start>600:raise TimeoutError()
                if now-last>=.15 or len(data)==SIZE:
                    notify(transfer_text(len(data),now-start))
                    last=now
            if r.read(1):raise SetupProblem('组件大小不符，已停止安装。')
            checkpoint(cancel)
            notify('正在校验下载文件…')
            if hashlib.sha256(data).hexdigest()!=PACKAGE_PIN:
                raise SetupProblem('下载文件校验失败，已停止安装，请重新下载。')
            return data
        except ssl.SSLError as ex:raise VersionError('无法验证设备组件下载服务的证书。') from ex
        except (OSError,http.client.HTTPException):
            checkpoint(cancel)
            if attempt:raise SetupProblem('下载中断，请检查 GitHub 网络连接，然后重试。')
            cancel.wait(.5)
        finally:
            if h is not None:h.close()
            transport.clear()

import subprocess as sp
import stat
from contextlib import ExitStack

def safe(path):
    st=path.lstat()
    if (stat.S_ISLNK(st.st_mode) or getattr(st,'st_file_attributes',0)&0x400 or
            not (stat.S_ISDIR(st.st_mode) or stat.S_ISREG(st.st_mode))):
        raise SetupProblem('设备组件路径无效，原文件已保留。')

def system32():
    if os.name!='nt':raise SetupProblem('仅支持 Windows x64。')
    name=c.create_unicode_buffer(32768)
    if not 0<c.windll.kernel32.GetSystemDirectoryW(name,len(name))<len(name):
        raise SetupProblem('无法验证系统路径。')
    return Path(name.value)

def signed(files,publisher=None):
    if publisher and not re.fullmatch('[A-Fa-f0-9]{40}',publisher):
        raise SetupProblem('安装助手的发行者配置无效。')
    system=system32()
    ps=system/'WindowsPowerShell/v1.0/powershell.exe'
    # No interpolated script text or execution policy changes.
    script="""$ErrorActionPreference='Stop'
    foreach ($name in ($env:OMNI_SIGNATURE_TARGETS -split '[|]')) {
        $sig=Get-AuthenticodeSignature -LiteralPath $name
        if (!$env:OMNI_SIGNER -and $sig.Status -eq 'NotSigned') {continue}
        if ($sig.Status -ne 'Valid' -or !$sig.SignerCertificate) {exit 1}
        if ($env:OMNI_SIGNER -and $sig.SignerCertificate.Thumbprint -ne $env:OMNI_SIGNER) {exit 2}
    }
    exit 0"""
    try:
        p=sp.run([ps,'-NoProfile','-NonInteractive','-Command',script],
            env=dict(SystemRoot=str(system.parent),PATH=str(system),OMNI_SIGNER=publisher or '',
                     OMNI_SIGNATURE_TARGETS='|'.join(map(str,files))),cwd=system,
            timeout=60,capture_output=True,creationflags=sp.CREATE_NO_WINDOW)
    except (OSError,sp.TimeoutExpired) as e:raise SetupProblem('系统签名检查未完成。') from e
    if p.returncode:raise SetupProblem('Windows 未确认发行者或数字签名，已停止。')

def pin_file(path,stack):
    safe(path)
    if os.name=='nt':
        # Hold deny-write/deny-delete handles for verified files through launch.
        api=c.windll.kernel32
        open_file=api.CreateFileW
        open_file.argtypes=[w.LPCWSTR,w.DWORD,w.DWORD,w.LPVOID,w.DWORD,w.DWORD,w.HANDLE]
        open_file.restype=w.HANDLE
        h=open_file(str(path),0x80000000,1,None,3,0x200000,None)
        if h in (None,c.c_void_p(-1).value):raise SetupProblem('组件文件正在使用或无访问权限。')
        stack.callback(api.CloseHandle,w.HANDLE(h))
    return path.read_bytes()

def check(folder,cancel,stack):
    try:
        safe(folder)
        raw=pin_file(folder/'runtime.json',stack)
        if hashlib.sha256(raw).hexdigest()!=MANIFEST_PIN:raise ValueError()
        meta=json.loads(raw)
        if (meta['version'],meta['protocol'],meta['scope'])!=(VERSION,PROTOCOL,'device-adapters'):raise ValueError()
        files=dict(meta['files'])
        if 'broker.pyc' not in files or any(k.startswith('engine/') for k in files):raise ValueError()
        expected_dirs={folder}
        for name in files:
            for parent in (folder/name).parents:
                if parent==folder:break
                expected_dirs.add(parent)
        def fail(exc):raise exc
        for d,dirs,names in os.walk(folder,onerror=fail):
            for sub in dirs:
                path=Path(d)/sub
                safe(path)
                if path not in expected_dirs:raise ValueError()
            for name in names:
                checkpoint(cancel)
                path=Path(d)/name
                if path==folder/'runtime.json':continue
                data=pin_file(path,stack)
                if files.pop(path.relative_to(folder).as_posix(),None)!=hashlib.sha256(data).hexdigest():raise ValueError()
        if files:raise ValueError()
        checkpoint(cancel)
    except (KeyError,ValueError,OSError) as ex:
        raise SetupProblem('设备组件校验失败，已保留原文件。请确认组件版本和完整性。') from ex

def launch(data,tmp,cancel,notify):
    if len(data)!=SIZE or hashlib.sha256(data).hexdigest()!=PACKAGE_PIN:
        raise SetupProblem('安装助手大小或摘要不匹配。')
    exe=tmp/'OmniRuntime-Setup.exe'
    with zipfile.ZipFile(io.BytesIO(data)) as z,ExitStack() as locks:
        if sorted(z.namelist())!=[exe.name,'payload.zip']:raise SetupProblem('安装内容不匹配。')
        for item in z.infolist():
            checkpoint(cancel)
            if item.file_size>16000000 or stat.S_ISLNK(item.external_attr>>16):raise SetupProblem('安装内容异常。')
            target=tmp/item.filename
            body=z.read(item)
            with target.open('xb') as f:f.write(body)
            if target==exe and os.name=='nt':
                Path(str(exe)+':Zone.Identifier').write_bytes(b'[ZoneTransfer]\r\nZoneId=3\r\n')
            if pin_file(target,locks)!=body:raise SetupProblem('安装文件已改变。')
        notify('正在确认安装助手的发行者…')
        signed([exe],PUBLISHER)
        checkpoint(cancel)
        # The helper owns install.lock. Never hold it in Wave or kill an installer
        # mid-commit. Returning to the store cancels reconnection only.
        system=system32()
        ps=system/'WindowsPowerShell/v1.0/powershell.exe'
        process=sp.Popen([ps,'-NoProfile','-NonInteractive','-Command',
            "$ErrorActionPreference='Stop'; $p=Start-Process -FilePath $env:OMNI_SETUP -Wait -PassThru; exit $p.ExitCode"],
            cwd=system,env=installer_environment(system,exe),
            close_fds=True,creationflags=sp.CREATE_NO_WINDOW)
        notify('已打开安装助手。若看不到窗口，请在任务栏选择设备组件。完成后会继续连接。')
        if process.wait()!=0:raise SetupProblem('未完成安装。可稍后重试。')
        checkpoint(cancel)

@contextmanager
def assistant_lock(user,cancel):
    lock=user/'wave-assistant.lock'
    if os.path.lexists(lock):safe(lock)
    with lock.open('a+b') as f:
        checkpoint(cancel)
        try:
            if os.name=='nt':
                import msvcrt
                f.seek(0);msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError as e:raise SetupProblem('请先完成或取消已打开的安装助手。') from e
        yield

def provision(user,approved,cancel,notify,stack):
    checkpoint(cancel)
    dest=user/VERSION
    if os.path.lexists(user):
        safe(user)
        if any(q!=dest and (q.name[:1].isdigit() or (q/'runtime.json').exists()) for q in user.iterdir()):
            raise SetupProblem('发现其他版本的设备组件，已保留。请先确认兼容升级。')
    if not os.path.lexists(dest):
        if not approved:return None
        if not (SIZE>0 and re.fullmatch('[a-f0-9]{64}',PACKAGE_PIN) and re.fullmatch('[a-f0-9]{64}',MANIFEST_PIN)):
            raise SetupProblem('此版本未冻结，无法下载。')
        user.mkdir(parents=True,exist_ok=True)
        safe(user)
        with assistant_lock(user,cancel):
            if not os.path.lexists(dest):
                data=download(cancel,notify)
                checkpoint(cancel)
                with tempfile.TemporaryDirectory(dir=user,prefix='.assistant-') as tmp:
                    launch(data,Path(tmp),cancel,notify)
                if not os.path.lexists(dest):raise SetupProblem('安装未完成，请重试。')
    notify('正在检查已安装的设备组件…')
    check(dest,cancel,stack)
    return dest

RUNTIME_API='1.0'
METHODS={
    'health':'runtime.health','capabilities':'runtime.capabilities',
    'list':'devices.list','connect':'devices.connect','status':'devices.status',
    'quality':'devices.quality','disconnect':'devices.release','app':'sessions.open',
    'library':'sessions.close','allow':'permissions.request','event':'streams.next',
    'stop':'permissions.revoke','revoke':'permissions.revoke','scan.start':'devices.scan.start',
    'scan.status':'devices.scan.status','scan.results':'devices.scan.results',
    'scan.cancel':'devices.scan.cancel','confirm.mapping':'devices.confirmMapping',
    'forget':'devices.forget','history':'devices.history'
}

class RuntimeAPIError(SetupProblem):
    def __init__(self,code,retryable):
        self.code,self.retryable=code,retryable
        if code in ('NOT_AUTHORIZED','REVOKED','EXPIRED'):hint='本局未授权或授权已结束。请重新确认后开始。'
        elif code=='IDENTITY_MISMATCH':hint='作品版本或会话已改变。请刷新商店后重新选择并授权。'
        elif code in ('STALE','QUALITY_INSUFFICIENT'):hint='信号过期或质量不足。请检查佩戴，等到信号恢复后重新确认。'
        elif code=='MAPPING_REQUIRED':hint='请先核对设备通道和实际佩戴点位。'
        elif code=='DEVICE_BUSY':hint='设备忙，请稍后重试。其他应用的连接将保留。'
        elif code=='DISCONNECTED':hint='设备已断开，请重新选择设备并授权。'
        elif code in ('INCOMPATIBLE','UNSUPPORTED'):hint='接口不兼容，请核对 Wave 与设备组件的版本。'
        else:hint='无法完成设备请求，请重新连接并授权。'
        super().__init__(hint)

def api_request(op,key,seq):
    if type(key) is not str or len(key)>200 or seq<1 or (seq==1 and (op!='health' or key)):
        raise SetupProblem('请先确认设备组件版本。')
    method=METHODS[op]
    params=dict(key=key)
    if seq==1:
        method='runtime.negotiate'
        params=dict(versions=[RUNTIME_API])
    if op=='allow':
        if not KEY.fullmatch(key):raise SetupProblem('未确认授权对象。')
        params.update(consent=True,purpose='play',scopes=['control.read'])
    wire=canonical(dict(api=RUNTIME_API,id=seq,method=method,params=params))+b'\n'
    if len(wire)>1024:raise SetupProblem('设备请求长度异常。')
    return wire

def api_response(packet,op,seq):
    bad=SetupProblem('设备服务响应格式、顺序或接口版本不符，请重新连接。')
    if (type(packet) is not dict or len(packet)!=3 or packet.get('api')!=RUNTIME_API
        or type(packet.get('id')) is not int or packet['id']!=seq):raise bad
    if 'error' in packet:
        error=packet['error']
        if (type(error) is not dict or type(error.get('code')) is not str or not 0<len(error['code'])<=80
            or type(error.get('message')) is not str or type(error.get('retryable')) is not bool):raise bad
        raise RuntimeAPIError(error['code'],error['retryable'])
    result=packet.get('result')
    if op in ('app','library','allow','stop','revoke','disconnect','forget'):
        if result is not True:raise bad
    elif op in ('list','history'):
        if type(result) is not list:raise bad
    elif type(result) is not dict or (op=='health' and result.get('api_version')!=RUNTIME_API):raise bad
    if op=='event':
        if (result.get('schema')!='omni.control.v1' or result.get('metric')!='relative-alpha-v1'
            or result.get('metric_version')!='1.0' or type(result.get('abstain')) is not bool):raise bad
        if result.get('state') not in ('calibrating','idle','release','trigger') or result['abstain']!=(result['state']=='calibrating'):
            raise RuntimeAPIError('QUALITY_INSUFFICIENT',True)
    return result

class PipeService:
    """The only owned process is our private client, never the shared service."""
    def __init__(self,process):
        self.process=process
        self.pid=process.pid
        self.server_identity=None
        self.link_lock=None
        self.lock=threading.RLock()
        self.sequence=0
        self.stream_error=None
        self.responses=queue.Queue(maxsize=2)
        self.closed=False
        self.pending=threading.Event()
        self.discovered=set()
        def read():
            try:
                while True:
                    line=process.stdout.readline(131073)
                    if not line.endswith(b'\n') or len(line)>131072:break
                    self.responses.put_nowait(strict_json(line))
            except (ValueError,OSError,TypeError,KeyError,queue.Full):pass
            finally:
                try:self.responses.put_nowait(EOFError)
                except queue.Full:pass
        self.thread=threading.Thread(target=read,daemon=True)
        self.thread.start()
    def command(self,op,key='',timeout=2):
        if op not in METHODS:
            raise PermissionError()
        with self.lock:
            if op=='connect' and key not in ('virtual','virtual2','musmet') and key not in self.discovered:raise PermissionError()
            if self.closed:raise SetupProblem('连接已关闭。')
            try:
                if op in ('scan.start','connect','confirm.mapping'):self.pending.set()
                self.sequence+=1
                self.stream_error=None
                self.process.stdin.write(api_request(op,key,self.sequence))
                self.process.stdin.flush()
                value=self.responses.get(timeout=60 if op=='scan.start' else 30 if op in ('connect','confirm.mapping') else timeout)
                if value is EOFError or self.process.poll() is not None:raise EOFError()
                value=api_response(value,op,self.sequence)
                if op in ('app','library','scan.start','scan.cancel'):self.discovered.clear()
                if op in ('scan.start','scan.status','scan.results') and isinstance(value,dict) and value.get('state')=='found':
                    self.discovered={r['id'] for r in value['results'] if DEVICE_ID.fullmatch(r.get('id',''))}
                return value
            except RuntimeAPIError as ex:
                if op=='event':
                    self.stream_error=ex
                    return None
                self.close()
                raise
            except SetupProblem:
                self.close()
                raise
            except (EOFError,OSError,ValueError,TypeError,KeyError,AttributeError,queue.Empty) as ex:
                self.close()
                raise SetupProblem('设备连接中断。请重新连接并单独授权。') from ex
            finally:self.pending.clear()
    def status(self):return self.command('status')
    def close(self):
        with self.lock:
            if self.closed:return
            self.closed=True
            # EOF ends this client session, not another application’s connection.
            try:self.process.stdin.close()
            except OSError:pass
            try:self.process.wait(timeout=2)
            except sp.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=2)
            self.thread.join(timeout=.3)
            self.process.stdout.close()
            if self.link_lock:self.link_lock.close()

"""Embedded for Wave.exe; Windows chooses one trusted interpreter at launch."""
import ctypes
import os
from pathlib import Path
import subprocess
import sys

_PROBE=r"""$ErrorActionPreference='Stop'
[Console]::OutputEncoding=New-Object Text.UTF8Encoding($false)
$env:PSModulePath=[IO.Path]::Combine($PSHOME,'Modules')
$env:PATH=[Environment]::SystemDirectory
$env:SystemRoot=[IO.Directory]::GetParent([Environment]::SystemDirectory).FullName
function Confirm-Protected($item) {
    if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) {throw 'link'}
    $acl=$item.GetAccessControl()
    $owners=@('S-1-5-18','S-1-5-32-544','S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464')
    if ($permitUser) {$owners+=$userSid}
    if ($owners -notcontains $acl.GetOwner([Security.Principal.SecurityIdentifier]).Value) {throw 'owner'}
    foreach ($rule in $acl.GetAccessRules($true,$true,[Security.Principal.SecurityIdentifier])) {
        if ($rule.AccessControlType -eq 'Allow' -and ($rule.FileSystemRights -band 0xD0156) -and
            !($rule.PropagationFlags -band [Security.AccessControl.PropagationFlags]::InheritOnly) -and
            $owners -notcontains $rule.IdentityReference.Value) {throw 'writable'}
    }
}
function Confirm-Library($dir) {
    Confirm-Protected $dir
    foreach ($item in $dir.EnumerateFileSystemInfos()) {
        if ($item.Name -in @('site-packages','__pycache__')) {continue}
        if ($item -is [IO.DirectoryInfo]) {Confirm-Library $item}
        else {Confirm-Protected $item}
    }
}
function Test-OmniRoot([string]$p) {
    return ($p -match '^[a-zA-Z]:\\' -and
        [string]::Equals([IO.Path]::GetFullPath($p),$p,[StringComparison]::OrdinalIgnoreCase))
}
function Find-OmniPython {
    if (![Environment]::Is64BitProcess) {exit 21}
    $hint=$env:OMNI_WAVE_INTERPRETER
    $wanted=$env:OMNI_WAVE_ABI
    if ($hint -or $wanted) {
        if (!$hint -or $wanted -notin @('312','313')) {exit 30}
        try {
            if (!(Test-OmniRoot $hint) -or [IO.Path]::GetFileName($hint) -ine 'python.exe') {exit 30}
        } catch {exit 30}
    }
    $found=20
    $best=0
    $env:windir=$env:SystemRoot
    $env:SystemDrive=[IO.Path]::GetPathRoot($env:SystemRoot).TrimEnd('\')
    try {
        $local=[Environment]::GetFolderPath('LocalApplicationData','DoNotVerify')
        if (!(Test-OmniRoot $local) -or ![IO.Directory]::Exists($local)) {exit 36}
        $env:LOCALAPPDATA=$local
    } catch {exit 36}
    $programs=$null
    try {
        $cv=[Microsoft.Win32.Registry]::LocalMachine.OpenSubKey('SOFTWARE\Microsoft\Windows\CurrentVersion')
        try {$machine=[string]$cv.GetValue('ProgramFilesDir')} finally {if ($cv) {$cv.Close()}}
        $known=[Environment]::GetFolderPath('ProgramFiles','DoNotVerify')
        if ((Test-OmniRoot $machine) -and (!$known -or [string]::Equals($known,$machine,[StringComparison]::OrdinalIgnoreCase))) {
            $programs=$machine
            $env:ProgramFiles=$programs
            $env:ProgramW6432=$programs
        }
    } catch {$programs=$null}
    $me=[Security.Principal.WindowsIdentity]::GetCurrent()
    $userSid=$me.User.Value
    $principal=New-Object Security.Principal.WindowsPrincipal($me)
    $elevated=$principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
    $order=@('312','313')
    $installed=Join-Path $local 'OmniRuntime\2026.12.29.3\runtime.json'
    if ([IO.File]::Exists($installed)) {
        if ((Get-Item -LiteralPath $installed).Attributes -band [IO.FileAttributes]::ReparsePoint) {exit 28}
        switch ((Get-FileHash -LiteralPath $installed -Algorithm SHA256).Hash) {
            '18f282b5b01c2a52fa0655a694e30eeb8c3d59763829535155abe69486530845' {$order=@('312')}
            '203fade36186ba0a9c42e3d3e5f0b954a874bf9c7b2a660138149f1a735a2f81' {$order=@('313')}
            default {exit 28}
        }
    }
    if ($hint) {
        if ($wanted -notin $order) {exit 28}
        $order=@($wanted)
    }
    foreach ($abi in $order) {
        $minor=$abi.Substring(1)
        foreach ($hive in @('LocalMachine','CurrentUser')) {
            $registry=$null
            $core=$null
            try {
                $registry=[Microsoft.Win32.RegistryKey]::OpenBaseKey($hive,'Registry64')
                $core=$registry.OpenSubKey('SOFTWARE\Python\PythonCore')
                if (!$core) {continue}
                $keys=$core.GetSubKeyNames()
                foreach ($tag in $keys) {
                    if ($tag -notin @(('3.'+$minor),('3.'+$minor+'-64'))) {
                        if ($found -eq 20 -and $tag -match '^3[.]([0-9]+)') {
                            if ([int]$Matches[1] -lt 12) {$found=22} else {$found=21}
                        }
                        continue
                    }
                    $k=$null
                    $stage=1
                    $failCode=32
                    try {
                        $k=$core.OpenSubKey(($tag+'\InstallPath'))
                        if (!$k) {throw 'key'}
                        $value=$k.GetValue('')
                        if ($value -isnot [string] -or !$value) {throw 'directory'}
                        $dir=$value.TrimEnd('\')
                        $exe=$dir+'\python.exe'
                        $stage=2
                        $failCode=39
                        if ($hint -and ![string]::Equals($hint,$exe,[StringComparison]::OrdinalIgnoreCase)) {throw 'hint'}
                        $stage=3
                        $failCode=33
                        $declared=$k.GetValue('ExecutablePath',$exe)
                        if ($declared -isnot [string] -or ![string]::Equals($declared,$exe,[StringComparison]::OrdinalIgnoreCase)) {throw 'exe'}
                        $permitUser=($hive -eq 'CurrentUser')
                        if ($permitUser) {
                            $failCode=35
                            if (!$local -or $elevated) {throw 'privilege'}
                            $parent=$local+'\Programs\Python'
                        } else {
                            $failCode=37
                            if (!$programs) {throw 'system'}
                            $parent=$programs
                        }
                        $failCode=38
                        $expected=$parent+'\Python'+$abi
                        if (![string]::Equals($dir,$expected,[StringComparison]::OrdinalIgnoreCase) -and
                            ![string]::Equals($dir,($expected+'-64'),[StringComparison]::OrdinalIgnoreCase)) {throw 'path'}
                        $stage=4
                        $failCode=34
                        if (![IO.File]::Exists($exe)) {throw 'missing'}
                        $stage=5
                        $failCode=26
                        if ($permitUser) {
                            foreach ($ancestor in @($local,($local+'\Programs'),$parent)) {Confirm-Protected ([IO.DirectoryInfo]$ancestor)}
                        }
                        Confirm-Protected ([IO.DirectoryInfo]$dir)
                        foreach ($item in ([IO.DirectoryInfo]$dir).EnumerateFiles()) {
                            if ($item.Name -match '[.]_pth$|^pyvenv[.]cfg$|[.]zip$|[.]pyc?$|[.]pyd$') {throw 'override'}
                            Confirm-Protected $item
                        }
                        if ([IO.File]::Exists($parent+'\pyvenv.cfg')) {throw 'venv'}
                        $stage=6
                        $failCode=27
                        foreach ($part in @('python.exe',('python'+$abi+'.dll'),'python3.dll')) {
                            $path=$dir+'\'+$part
                            $sig=Get-AuthenticodeSignature -LiteralPath $path
                            if ($sig.Status -ne 'Valid' -or $sig.SignerCertificate.GetNameInfo('SimpleName',$false) -cne 'Python Software Foundation') {throw 'signer'}
                            $reader=New-Object IO.BinaryReader([IO.File]::OpenRead($path))
                            try {
                                $reader.BaseStream.Position=60
                                $reader.BaseStream.Position=$reader.ReadUInt32()
                                if ($reader.ReadUInt32() -ne 17744 -or $reader.ReadUInt16() -ne 34404) {$failCode=21;throw 'architecture'}
                            } finally {$reader.Dispose()}
                        }
                        $failCode=26
                        Confirm-Library ([IO.DirectoryInfo]($dir+'\DLLs'))
                        Confirm-Library ([IO.DirectoryInfo]($dir+'\Lib'))
                        $stage=7
                        $failCode=29
                        $cache=New-Item -ItemType Directory -Path ([IO.Path]::Combine([IO.Path]::GetTempPath(),[guid]::NewGuid().ToString()))
                        try {
                            $probe='import sys,ssl,struct,json,ctypes,hashlib,zipfile,sysconfig;sys.exit(0 if sys.implementation.name==''cpython'' and sys.version_info[:2]==(3,'+$minor+') and sys.maxsize>2**32 and not sysconfig.get_config_var(''Py_GIL_DISABLED'') and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.pycache_prefix and sys.prefix==sys.base_prefix else 1)'
                            & $exe -ISB -X ('pycache_prefix='+$cache.FullName) -c $probe
                            if ($LASTEXITCODE -ne 0) {throw 'probe'}
                            $script:SelectedAbi=$abi
                            return $exe
                        } finally {[IO.Directory]::Delete($cache.FullName)}
                    } catch {
                        if ($stage -gt $best) {$found=$failCode; $best=$stage}
                    }
                    finally {if ($k) {$k.Close()}}
                }
            } catch {if ($found -le 22) {$found=23}}
            finally {if ($core) {$core.Close()}; if ($registry) {$registry.Close()}}
        }
    }
    if ($hint -and !$best -and $found -in @(20,21,22)) {$found=31}
    exit $found
}

[Console]::WriteLine((Find-OmniPython))
"""
def device_environment(system):
    # Keep Windows known-folder expansion consistent with Explorer. Never
    # forward PATH search entries, Python variables, proxy credentials or PS modules.
    names=('LOCALAPPDATA','APPDATA','USERPROFILE','TEMP','TMP','PROGRAMDATA',
           'PROGRAMFILES','PROGRAMFILES(X86)','PROGRAMW6432','PUBLIC',
           'HOMEDRIVE','HOMEPATH','ALLUSERSPROFILE','COMMONPROGRAMFILES',
           'COMMONPROGRAMFILES(X86)','COMMONPROGRAMW6432','USERNAME','USERDOMAIN',
           'COMPUTERNAME','USERDOMAIN_ROAMINGPROFILE','OS','PROCESSOR_ARCHITECTURE',
           'PROCESSOR_IDENTIFIER','NUMBER_OF_PROCESSORS','LOGONSERVER')
    env={key:os.environ[key] for key in names if key in os.environ}
    env.update(SystemRoot=str(system.parent),WINDIR=str(system.parent),
               SystemDrive=system.drive,PATH=str(system),PATHEXT='.COM;.EXE;.BAT;.CMD',
               ComSpec=str(system/'cmd.exe'),PSModulePath=str(system/'WindowsPowerShell/v1.0/Modules'))
    return env

def installer_environment(system,tool):
    return dict(device_environment(system),OMNI_SETUP=str(tool),
                OMNI_WAVE_INTERPRETER=sys.executable,OMNI_WAVE_ABI=''.join(map(str,sys.version_info[:2])))

def active_interpreter(image,expected,version,launch_abi,flags):
    exe=Path(image)
    abi=''.join(map(str,version))
    if (not flags or version not in ((3,12),(3,13)) or launch_abi!=abi or
        not exe.is_absolute() or exe!=Path(expected) or exe.name.lower()!='python.exe'
        or exe.parent.name.lower() not in {'python'+abi,'python'+abi+'-64'}):
        raise SetupProblem('Wave 的运行环境不匹配，请从解压目录重新打开 Wave.exe。')
    return exe

def checked_python(stack):
    # The trusted launcher verifies the canonical registration, user privileges,
    # signer, ACLs, ABI and standard library before starting this process.
    # Use the loaded process image, never perform a second interpreter selection.
    try:
        if sys.platform!='win32':raise ValueError()
        buf=ctypes.create_unicode_buffer(32768)
        n=ctypes.windll.kernel32.GetModuleFileNameW(None,buf,len(buf))
        if n<=0 or n>=len(buf):raise ValueError()
        good=(sys.implementation.name=='cpython' and sys.maxsize>2**32 and
              sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
              and sys.pycache_prefix and sys.prefix==sys.base_prefix and
              Path(sys.executable)==Path(buf.value))
        exe=active_interpreter(buf.value,os.environ['OMNI_WAVE_INTERPRETER'],
                               sys.version_info[:2],os.environ['OMNI_WAVE_ABI'],good)
        safe(exe.parent)
        # Hold the actual launcher file across provisioning and relay startup.
        fingerprint=hashlib.sha256(pin_file(exe,stack)).hexdigest()
        if fingerprint!=os.environ['OMNI_WAVE_PY_SHA'].lower():raise ValueError()
        return exe
    except (KeyError,OSError,ValueError) as exc:
        raise SetupProblem('无法核对正在使用的 Python，请从解压目录重新打开 Wave.exe。') from exc

LINK_BASE64='yw0NCgMAAAC4aCaXMBK3JeMAAAAAAAAAAAAAAAAQAAAAAAAAAPOOBAAAlwBkAFoAZAFkAmwBWgFkAWQCbAJaA2QBZAJsBFoEZAFkAmwFWgVkAWQDbAZtB1oHbQhaCAEAZAFkAmwJWglkAWQEbAptC1oLAQBkAWQCbAxaDGQBZAJsDVoNZAFkAmwOWg5kAWQCbA9aD2QBZAJsEFoQZAFkAmwRWhFkAWQCbBJaEmQBZAJsE1oTZAFkAmwUWhRlEWoqAAAAAAAAAAAAAAAAAAAAAAAAZAVrKAAAWhZkBloXAgBlBGowAAAAAAAAAAAAAAAAAAAAAAAAAgBlC2UZqwEAAAAAAABqNQAAAAAAAAAAAAAAAAAAAAAAAKsAAAAAAAAAqwEAAAAAAABqNwAAAAAAAAAAAAAAAAAAAAAAAKsAAAAAAAAAWhxlFnICZAduAWQIWh1lFnIVAgBlC2UJajwAAAAAAAAAAAAAAAAAAAAAAABkCRkAAACrAQAAAAAAAG4TAgBlC2o+AAAAAAAAAAAAAAAAAAAAAAAAqwAAAAAAAABkCnoLAABkC3oLAABaIGUgZRd6CwAAWiFlIGQMegsAAFoiZSJkDXoLAABaI2UWcgJkDm4BZA9aJGQQWiVkEVomZBJlHHoAAABaJ2QTZRx6AAAAWihkFFopZBWEAFoqZBaEAForZHRkF4QBWixkGIQAWi1kGYQAWi5lFnICZS5uAWUtWi9kGoQAWjBkG4QAWjFkdWQchAFaMmQdhABaM2QehABaNGQfhABaNWQghABaNmQhhABaN2QiWjhkI2QkZCVkJmQnZChkKWQqZCtkLGQtZC5kL2QwZDFkMpwPWjloAGQzowFaOmkAZDRkNZMBZDZkNZMBZDdkOJMBZDlkOpMBZDtkPJMBZD1kPpMBZD9kQJMBZEFkQpMBZENkRJMBZEVkRpMBZEdkSJMBZElkSpMBZEtkTJMBZE1kTpMBZE9kUJMBZFFkUpMBZFNkVJMBZFVkVmRXZFhkWWRaZFucBqUBWjsCAEcAZFyEAGRdZTyrAwAAAAAAAFo9ZF6EAFo+ZHZkX4QBWj9kYIQAWkACAEcAZGGEAGRiqwIAAAAAAABaQWRjhABaQgIARwBkZIQAZGWrAgAAAAAAAFpDAgBHAGRmhABkZ6sCAAAAAAAAWkQCAEcAZGiEAGRpqwIAAAAAAABaRWRqhABaRmRrhABaR2UBapAAAAAAAAAAAAAAAAAAAAAAAABkbIQAqwAAAAAAAABaSWRthABaSmRuhABaS2VMZG9rKAAAcndlFnMSAgBlCWqaAAAAAAAAAAAAAAAAAAAAAAAAZHCrAQAAAAAAAAEAAgBlKgIAZU5lEWqeAAAAAAAAAAAAAAAAAAAAAAAAqwEAAAAAAABkcWsoAAB4AXIWAQBlEWqeAAAAAAAAAAAAAAAAAAAAAAAAZHIZAAAAZwBlJqIBZHORAa0GdgCrAQAAAAAAAAEAZRFqngAAAAAAAAAAAAAAAAAAAAAAAGRyGQAAAGRzaygAAHIIAgBlR6sAAAAAAAAAAQB5AgIAZUtlEWqeAAAAAAAAAAAAAAAAAAAAAAAAZHIZAAAAqwEAAAAAAAABAHkCeQIpd2EvAQAAT25lIGluc3RhbGxlZCBPbW5pUnVudGltZSwgaW5kZXBlbmRlbnQgaG9zdCBzZXNzaW9ucy4gTG9jYWwgSVBDIG9ubHkuCgpUaGUgc3RyZWFtIGNhcnJpZXMgSlNPTiwgbmV2ZXIgcGlja2xlIG9yIGFyYml0cmFyeSBwYXRocy4gVGhlIGtlcm5lbCBwZWVyIGFuZAp0aGUgcGlubmVkIGNsaWVudCBhcmUgdmVyaWZpZWQgc2VwYXJhdGVseSBmcm9tIHBlci1wbGF5IGNvbnNlbnQuIFRoZSBsYXR0ZXIKZG9lcyBOT1QgY29uZmVyIHBlcm1pc3Npb24gdG8gdXNlIEJMRSwgYSBtaWNyb3Bob25lLCByYXcgRUVHIG9yIGFub3RoZXIgaG9zdC4K6QAAAABOKQLaBkNsaWVudNoITGlzdGVuZXIpAdoEUGF0aNoFd2luMzJ6DDIwMjYuMTIuMjkuM9pAMThmMjgyYjViMDFjMmE1MmZhMDY1NWE2OTRlMzBlZWI4YzNkNTk3NjM4Mjk1MzUxNTVhYmU2OTQ4NjUzMDg0NdpANzBkZDlhYTU2ZTg5MjUyZGQwNTYwZjgxM2IzZjU1YTBmYzlkZDgzYjMxN2M4ZDA0M2I0ZWE5MWUzMTRlZmEwZNoMTE9DQUxBUFBEQVRBehtMaWJyYXJ5L0FwcGxpY2F0aW9uIFN1cHBvcnTaC09tbmlSdW50aW1l2gdzZXJ2aWNleg5zaGFyZWQtdjEuanNvbtoHQUZfUElQRdoHQUZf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nOOAgnUhAAAA5bCa5pyq5Lqn55Sf5paw55qE5pyJ5pWI5LqL5Lu244CCdS0AAADor7fkv53mjIHnqLPlrprvvIznrYnlvoXmlrDnmoTmoKHlh4bnqpflj6PjgIJ1MwAAAOacrOacuuacjeWKoeaXoOazleWujOaIkOivt+axgu+8jOW3suWBnOatouivu+WPluOAgikP2g5OT1RfQVVUSE9SSVpFRNoHUkVWT0tFRNoHRVhQSVJFRNoRSURFTlRJVFlfTUlTTUFUQ0jaBVNUQUxF2gxESVNDT05ORUNURUTaFFFVQUxJVFlfSU5TVUZGSUNJRU5U2hBNQVBQSU5HX1JFUVVJUkVE2gxJTkNPTVBBVElCTEXaD0lOVkFMSURfUkVRVUVTVNoLREVWSUNFX0JVU1naC1VOU1VQUE9SVEVE2gxOT19ORVdfRVZFTlTaC0NBTElCUkFUSU5H2ghJTlRFUk5BTD4DAAAAcoYBAABygwEAAHKFAQAA+hFydW50aW1lLm5lZ290aWF0ZdoGaGVhbHRo+g5ydW50aW1lLmhlYWx0aHoUcnVudGltZS5jYXBhYmlsaXRpZXPaDGNhcGFiaWxpdGllc3oMZGV2aWNlcy5saXN02gRsaXN0ehJkZXZpY2VzLnNjYW4uc3RhcnRyPgEAAHoTZGV2aWNlcy5zY2FuLnN0YXR1c3JqAQAAehRkZXZpY2VzLnNjYW4ucmVzdWx0c3JpAQAAehNkZXZpY2VzLnNjYW4uY2FuY2VsckUBAAB6D2RldmljZXMuY29ubmVjdHJnAQAAeg5kZXZpY2VzLnN0YXR1c9oGc3RhdHVzeg9kZXZpY2VzLnF1YWxpdHlyGgEAAHoWZGV2aWNlcy5jb25maXJtTWFwcGluZ/oPY29uZmlybS5tYXBwaW5neg9kZXZpY2VzLnJlbGVhc2VyaAEAAHoPZGV2aWNlcy5oaXN0b3J52gdoaXN0b3J5eg5kZXZpY2VzLmZvcmdldHJsAQAAeg1zZXNzaW9ucy5vcGVuchAAAAB6DnNlc3Npb25zLmNsb3Nlch4BAABybQEAANoGcmV2b2tlcm4BAADaBWJlZ2lu2gNlbmTaB2NhdGFsb2cpBnoTcGVybWlzc2lvbnMucmVxdWVzdHoScGVybWlzc2lvbnMucmV2b2tlegxzdHJlYW1zLm5leHR6EXN0cmVhbXMuc3Vic2NyaWJlehNzdHJlYW1zLnVuc3Vic2NyaWJlegxtZXRyaWNzLmxpc3RjAAAAAAAAAAAAAAAAAgAAAAAAAADzHgAAAIcAlwBlAFoBZABaAogAZgFkAYQIWgOIAHgBWgRTACkC2gVGYXVsdGMCAAAAAAAAAAAAAAADAAAAAwAAAPMyAAAAlQGXAHwBfABfAAAAAAAAAAAAdAIAAAAAAAAAAIkCfACNCQAAfAGrAQAAAAAAAAEAeQByygAAACkD2gRjb2RlcvkAAABy8wAAACkDcvIAAABylwEAAHL+AAAAcwMAAAAgIIByFwAAAHLzAAAAeg5GYXVsdC5fX2luaXRfX6UBAABzFwAAAPiAANgUGIgEjAncCA2JB9EIGJgU1QgechkAAAApBXILAQAAcgwBAAByDQEAAHLzAAAAcg4BAAByDwEAAHMBAAAAQHIXAAAAcpUBAABylQEAAKQBAABzDQAAAPiEAPcCAgUf8AACBR9yGQAAAHKVAQAAYwEAAAAAAAAAAAAAAAYAAAADAAAA8zgAAACXAHQBAAAAAAAAAAB8AHQCAAAAAAAAAAB8ABkAAAB8AHQEAAAAAAAAAAB2AKwBqwMAAAAAAABTACkCTikDcpcBAADaB21lc3NhZ2XaCXJldHJ5YWJsZSkDckwBAADaBkVSUk9SU9oFUkVUUlkpAXKXAQAAcwEAAAAgchcAAADaB2ZhaWx1cmVynQEAAKoBAABzGQAAAIAA3AsPkFSkJqgUoSy4FMQVuB3UC0fQBEdyGQAAAGMCAAAAAAAAAAAAAAADAAAAAwAAAPMeAAAAlwB8AHMLdAEAAAAAAAAAAHwBqwEAAAAAAACCAXkAcsoAAAApAXKVAQAAKQLaBHRlc3RylwEAAHMCAAAAICByFwAAANoFY2hlY2tyoAEAAK4BAABzFAAAAIAA2QsP3A4TkESLa9AIGfADAAwQchkAAABjAQAAAAAAAAAAAAAABQAAAAMAAADzPgAAAJcAZAGEAH0BZAKEAH0CdAEAAAAAAAAAAGoCAAAAAAAAAAAAAAAAAAAAAAAAfAB8AXwCrAOrAwAAAAAAAFMAKQROYwEAAAAAAAAAAAAAAAQAAAATAAAA82AAAACXAHQBAAAAAAAAAAB8AKsBAAAAAAAAfQF0AwAAAAAAAAAAfACrAQAAAAAAAHQDAAAAAAAAAAB8AasBAAAAAAAAazcAAHILdAUAAAAAAAAAAGQBqwEAAAAAAACCAXwBUwApAk56D2R1cGxpY2F0ZSBmaWVsZCkDckwBAAByWwAAANoKVmFsdWVFcnJvcikCciwBAAByVAEAAHMCAAAAICByFwAAANoFcGFpcnN6GnN0cmljdF9qc29uLjxsb2NhbHM+LnBhaXJztAEAAHMsAAAAgADcERWQZZMbiAbcCw6IdYs6lHOYNpN70gsi3BIc0B0u0xIv0Awv2A8ViA1yGQAAAGMBAAAAAAAAAAAAAAADAAAAEwAAAPMYAAAAlwB0AQAAAAAAAAAAZAGrAQAAAAAAAIIBKQJOegpub24tZmluaXRlKQFyowEAACkB2gFfcwEAAAAgchcAAADaB2ludmFsaWR6HHN0cmljdF9qc29uLjxsb2NhbHM+LmludmFsaWS5AQAAcw0AAACAANwOGJgc0w4m0AgmchkAAAApAtoRb2JqZWN0X3BhaXJzX2hvb2vaDnBhcnNlX2NvbnN0YW50KQJyPgAAAHI/AAAAKQPaBGxpbmVypAEAAHKnAQAAcwMAAAAgICByFwAAANoLc3RyaWN0X2pzb25yqwEAALMBAABzHwAAAIAA8gIEBRbyCgEFJ+QLD486iTqQZKhVwCfUC0rQBEpyGQAAAGMAAAAAAAAAAAAAAAADAAAAAAAAAPM+AAAAlwBlAFoBZABaAmQBWgMCAGUEZAKrAQAAAAAAAFoFZAOEAFoGZASEAFoHZAWEAFoIZAaEAFoJZAeEAFoKeQgpCdoLRW5yb2xsZWRNYWN650luZGVwZW5kZW50IHNpZ25lZCBuYXRpdmUgYXBwbGljYXRpb25zLiBPbmx5IGEgc3lzdGVtIGFkbWluaXN0cmF0b3IgY2FuCiAgICBlbnJvbGwgYSByZWxlYXNlLiBObyBjYWxsZXItc2VsZWN0ZWQgZmlsZXMsIHNlbGYtaXNzdWVkIGlkZW50aXR5IG9yIHNlY3JldHMuCiAgICBXaW5kb3dzIGNvbnRpbnVlcyB0byBjb25zdW1lIHZhbGlkYXRlZCB0aGlyZC1wYXJ0eSBwYWNrYWdlcyB2aWEgV2F2ZS4KICAgIHo1L0xpYnJhcnkvQXBwbGljYXRpb24gU3VwcG9ydC9PbW5pUnVudGltZS9BcHBsaWNhdGlvbnNjBAAAAAAAAAAAAAAABgAAAAMAAADzCAUAAJcAdAEAAAAAAAAAAHQCAAAAAAAAAAAMAHgBchMBAHQEAAAAAAAAAABqBgAAAAAAAAAAAAAAAAAAAAAAAGQBaygAAKsBAAAAAAAAAQB8AXwCYwJ8AF8EAAAAAAAAAAB8AF8FAAAAAAAAAAB0DQAAAAAAAAAAfAKrAQAAAAAAAHwAXwcAAAAAAAAAAHQBAAAAAAAAAAB8AGoOAAAAAAAAAAAAAAAAAAAAAAAAZAJrRAAAqwEAAAAAAAABAHwAahEAAAAAAAAAAAAAAAAAAAAAAACrAAAAAAAAAHwAXwkAAAAAAAAAAHwAahIAAAAAAAAAAAAAAAAAAAAAAABqFQAAAAAAAAAAAAAAAAAAAAAAAKsAAAAAAAAAfABfCwAAAAAAAAAAfABqEgAAAAAAAAAAAAAAAAAAAAAAAGoZAAAAAAAAAAAAAAAAAAAAAAAAZAOrAQAAAAAAADUAfQR0GwAAAAAAAAAAahwAAAAAAAAAAAAAAAAAAAAAAAB8BGQEqwIAAAAAAABqHwAAAAAAAAAAAAAAAAAAAAAAAKsAAAAAAAAAfQVkAGQAZACrAgAAAAAAAAEAfABqIAAAAAAAAAAAAAAAAAAAAAAAAH8FZAV6AAAAegsAAHwAXxEAAAAAAAAAAHwAaiUAAAAAAAAAAAAAAAAAAAAAAACrAAAAAAAAAHwAXxMAAAAAAAAAAHwAaiYAAAAAAAAAAAAAAAAAAAAAAABkBhkAAAB8AF8UAAAAAAAAAAB0AQAAAAAAAAAAfANqKgAAAAAAAAAAAAAAAAAAAAAAAGotAAAAAAAAAAAAAAAAAAAAAAAAfABqKAAAAAAAAAAAAAAAAAAAAAAAAKsBAAAAAAAAeAFyHgEAfABqKAAAAAAAAAAAAAAAAAAAAAAAAGovAAAAAAAAAAAAAAAAAAAAAAAAZAd8BXoAAACrAQAAAAAAAKsBAAAAAAAAAQB8AGooAAAAAAAAAAAAAAAAAAAAAAAAajEAAAAAAAAAAAAAAAAAAAAAAABkB6sBAAAAAAAAZAgZAAAAfABfGQAAAAAAAAAAfABqJgAAAAAAAAAAAAAAAAAAAAAAAGQJGQAAAHwAXxoAAAAAAAAAAHQBAAAAAAAAAAB0NwAAAAAAAAAAaiwAAAAAAAAAAAAAAAAAAAAAAABkCnwAajQAAAAAAAAAAAAAAAAAAAAAAACrAgAAAAAAAKsBAAAAAAAAAQB8AGomAAAAAAAAAAAAAAAAAAAAAAAAZAsZAAAAfABfHAAAAAAAAAAAdAEAAAAAAAAAAHQ3AAAAAAAAAABqLAAAAAAAAAAAAAAAAAAAAAAAAGQMfABqOAAAAAAAAAAAAAAAAAAAAAAAAKsCAAAAAAAAqwEAAAAAAAABAHwAaiYAAAAAAAAAAAAAAAAAAAAAAABkDRkAAAB8AF8dAAAAAAAAAAB0AQAAAAAAAAAAdD0AAAAAAAAAAHwAajoAAAAAAAAAAAAAAAAAAAAAAACrAQAAAAAAAHQ+AAAAAAAAAAB1AHgBcigBAHwAajoAAAAAAAAAAAAAAAAAAAAAAAB4AXIaAQB0QQAAAAAAAAAAfABqOgAAAAAAAAAAAAAAAAAAAAAAAKsBAAAAAAAAaABkDqMBaxoAAKsBAAAAAAAAAQB8AGpDAAAAAAAAAAAAAAAAAAAAAAAAqwAAAAAAAAABAHkAIwAxAHMBdwIBAFkAAQABAJABjKh4A1kAdwEpD05yIwAAAHInAAAA2gJyYnI6AAAAegUuanNvbnI5AQAA2gEvcgIAAADaBHRlYW16DFtBLVowLTldezEwfdoGY2RoYXNoegxbYS1mMC05XXs0MH1yBQEAAD4DAAAAcgABAAD6DGNvbnRyb2wucmVhZPoMbWV0cmljcy5yZWFkKSJyGAAAAHJIAAAAci8AAAByNAAAAHLwAAAA2gVyZWxheXLqAAAAcoIAAADaCmV4ZWN1dGFibGVyYAAAAHJJAAAA2gVzdGFtcNoEb3BlbnI5AAAA2gtmaWxlX2RpZ2VzdHI8AAAAcroAAAByhgAAANoLcmVhZF9wb2xpY3naDHJlZ2lzdHJhdGlvbnI6AQAAcnEBAABytgAAANoIZW5kc3dpdGhydQAAANoGYnVuZGxlcrEBAABytQAAAHKyAQAAcgUBAABy3gAAAHKMAQAA2gNzZXRyBgEAACkGcvIAAABy8AAAAHK1AQAAchMBAABy2QAAANoGZGlnZXN0cwYAAAAgICAgICByFwAAAHLzAAAAehRFbnJvbGxlZE1hYy5fX2luaXRfX8UBAABzzQEAAIAA3AgPlEOQB9IQMpxDn0yZTKgo0Rwy1Agz2CMqqDXQCCCIBIwMkGSUatwTG5hFkz+IBIwI3AgPkASXCJEImBGRCtQIG9gVGZdfkV/TFSaIBIwK2BUZl1qRWpdfkV/TFSaIBIwK2A0Rj1qJWo9fiV+YVNQNIqBh3BUc1xUo0RUoqBGoONMVNNcVPtEVPtMVQIhG9wMADiPgFBiXTpFOoEaoN6FO0RQziASMCdgcINccLNEcLNMcLogE1AgZ2BMX1xMk0RMkoFnREy+IBIwI3AgPkASXCJEI1xAi0RAioDSnOKE40xAs0hBOsBS3GLEY1zFC0TFCwDPAdsE60zFO1AhP2BYal2iRaJdukW6gU9MWKagh0RYsiASMC9gUGNcUJdEUJaBm0RQtiASMCdwID5QClwyRDJheqESvSalJ0xA21Ag32BYa1xYn0RYnqAjRFjGIBIwL3AgPlAKXDJEMmF6oRK9LqUvTEDjUCDnYFhrXFifRFieoCNEWMYgEjAvcCA+UBJBUl1uRW9MQIaRU0BAp8gABEVABqGSva6lr8gABEVAB3BATkESXS5FL0xAg0iJP0RBP9AMBCVEB4AgMjwqJCo0M9x0ADiPRDSL6cwwAAADCLCVJNwPJNwVKAQdjAQAAAAAAAAAAAAAACQAAAAMAAADzhAEAAJcAdAEAAAAAAAAAAGoCAAAAAAAAAAAAAAAAAAAAAAAAZAGrAQAAAAAAAH0BdAUAAAAAAAAAAHQBAAAAAAAAAABqBgAAAAAAAAAAAAAAAAAAAAAAAGQAqwEAAAAAAABqCQAAAAAAAAAAAAAAAAAAAAAAAHwAagoAAAAAAAAAAAAAAAAAAAAAAAB8AXQNAAAAAAAAAAB8AasBAAAAAAAAqwMAAAAAAABkAmtEAACrAQAAAAAAAAEAdA8AAAAAAAAAAHQRAAAAAAAAAABqEgAAAAAAAAAAAAAAAAAAAAAAAHwBahQAAAAAAAAAAAAAAAAAAAAAAACrAQAAAAAAAKsBAAAAAAAAfQJ0BQAAAAAAAAAAfAJqFwAAAAAAAAAAAAAAAAAAAAAAAKsAAAAAAAAAeAFyIgEAfAJqGQAAAAAAAAAAAAAAAAAAAAAAAGQDrASrAQAAAAAAAHwCaygAAHgBcgsBAHQbAAAAAAAAAAB8AqsBAAAAAAAAqwEAAAAAAAABAHwCUwApBU5yVwAAAHICAAAAVCkB2gZzdHJpY3QpDnJYAAAAclkAAAByGAAAAHJtAAAAcloAAAByggAAAHJbAAAAcgUAAABySwAAAHJ5AAAAclwAAAByegAAANoHcmVzb2x2ZXIhAAAAKQNy8gAAAHKDAAAAciAAAABzAwAAACAgIHIXAAAAcrYBAAB6FkVucm9sbGVkTWFjLmV4ZWN1dGFibGXcAQAAc4oAAACAANwOD9cOJNEOJKBU0w4qiAPcCA+UAZcGkQaQdJMM1xAp0RApqCSvKKkosDO0c7gzs3jTEEDAEdEQQtQIQ9wPE5RCl0uRS6ADpwmhCdMUKtMPK4gE3AgPkATXECDRECDTECLSEFmgdKd8oXy4NKB80ydAwCTRJ0bSEFnMONBUWMs+1Aha2A8TiAtyGQAAAGMBAAAAAAAAAAAAAAAGAAAAAwAAAPPAAQAAlwB8AGoAAAAAAAAAAAAAAAAAAAAAAAAAZwF8AGoAAAAAAAAAAAAAAAAAAAAAAAAAagIAAAAAAAAAAAAAAAAAAAAAAACiAa0GRABdSQAAfQF8AWoFAAAAAAAAAAAAAAAAAAAAAAAAqwAAAAAAAAB9AnQHAAAAAAAAAAB0CQAAAAAAAAAAfAGrAQAAAAAAAHgBciEBAHwCagoAAAAAAAAAAAAAAAAAAAAAAABkAWsoAAB4AXIQAQB8AmoMAAAAAAAAAAAAAAAAAAAAAAAAZAJ6AQAADACrAQAAAAAAAAEAjEsEAHQHAAAAAAAAAAB8AGoAAAAAAAAAAAAAAAAAAAAAAAAAag8AAAAAAAAAAAAAAAAAAAAAAACrAAAAAAAAAHgBcicBAHwAagAAAAAAAAAAAAAAAAAAAAAAAABqEQAAAAAAAAAAAAAAAAAAAAAAAKsAAAAAAAAAahIAAAAAAAAAAAAAAAAAAAAAAABkA2saAACrAQAAAAAAAAEAdBUAAAAAAAAAAHwAagAAAAAAAAAAAAAAAAAAAAAAAABqFwAAAAAAAAAAAAAAAAAAAAAAAKsAAAAAAAAAqwEAAAAAAABTACkETnICAAAA6RIAAAByHAAAACkMcoYAAADaB3BhcmVudHNyHwAAAHIYAAAAciEAAABySgAAAHJNAAAAckIAAABySQAAAHLdAAAAcqsBAAByOwAAACkDcvIAAAByIAAAAHK7AAAAcwMAAAAgICByFwAAAHK6AQAAehdFbnJvbGxlZE1hYy5yZWFkX3BvbGljeeMBAABzoQAAAIAA2BUZl1mRWdAUMqAEpwmhCdcgMdEgMdQUMohE2A8Tj3qJeot8iELcDBOUSJhUk07SFE6gcqd5oXmwIaF80hROuEK/SrlKyBXRPE7QOE7VDE/wBQAVM/QGAAkQkASXCZEJ1xAh0RAh0xAj0hBGqASvCakJrw6pDtMoONcoQNEoQMAk0ShG1AhH3A8amDSfOZk51xsv0Rsv0xsx0w8y0AgychkAAABjAQAAAAAAAAAAAAAACwAAAAMAAADz/gYAAIcNhw6XAHQBAAAAAAAAAAB0AwAAAAAAAAAAfABqBAAAAAAAAAAAAAAAAAAAAAAAAGQBqwIAAAAAAAB8AGoGAAAAAAAAAAAAAAAAAAAAAAAAaygAAHgBciIBAHQJAAAAAAAAAAB8AGoGAAAAAAAAAAAAAAAAAAAAAAAAqwEAAAAAAAB8AGoKAAAAAAAAAAAAAAAAAAAAAAAAaygAAKsBAAAAAAAAAQB0AQAAAAAAAAAAfABqDAAAAAAAAAAAAAAAAAAAAAAAAHwAag8AAAAAAAAAAAAAAAAAAAAAAACrAAAAAAAAAGsoAAB4AXIdAQB8AGoRAAAAAAAAAAAAAAAAAAAAAAAAqwAAAAAAAAB8AGoSAAAAAAAAAAAAAAAAAAAAAAAAaygAAKsBAAAAAAAAAQB8AGoMAAAAAAAAAAAAAAAAAAAAAAAAahUAAAAAAAAAAAAAAAAAAAAAAACrAAAAAAAAAH0BdAEAAAAAAAAAAHQWAAAAAAAAAABqGAAAAAAAAAAAAAAAAAAAAAAAAGobAAAAAAAAAAAAAAAAAAAAAAAAfABqHAAAAAAAAAAAAAAAAAAAAAAAAHwBqwIAAAAAAAB4AXIjAQB8AWoeAAAAAAAAAAAAAAAAAAAAAAAAfABqHAAAAAAAAAAAAAAAAAAAAAAAAGoeAAAAAAAAAAAAAAAAAAAAAAAAaygAAKsBAAAAAAAAAQB0IQAAAAAAAAAAaiIAAAAAAAAAAAAAAAAAAAAAAABkAqsBAAAAAAAAfQJ0IQAAAAAAAAAAaiIAAAAAAAAAAAAAAAAAAAAAAABkA6sBAAAAAAAAfQN0IAAAAAAAAAAAaiQAAAAAAAAAAAAAAAAAAAAAAACKDWcAig6IDYgOZgJkBIQIfQQJAIkNeAF8AmomAAAAAAAAAAAAAAAAAAAAAAAAXxQAAAAAAAAAAHgBfAJqKgAAAAAAAAAAAAAAAAAAAAAAAF8UAAAAAAAAAAB8AmosAAAAAAAAAAAAAAAAAAAAAAAAXxQAAAAAAAAAAGQFfABqLgAAAAAAAAAAAAAAAAAAAAAAAJsAZAZ8AGowAAAAAAAAAAAAAAAAAAAAAAAAmwBkB3wAajIAAAAAAAAAAAAAAAAAAAAAAACbAGQInQd9BQIAfAR8AmonAAAAAAAAAAAAAAAAAAAAAAAAZAB8BWo1AAAAAAAAAAAAAAAAAAAAAAAAqwAAAAAAAABkCasDAAAAAAAAqwEAAAAAAAB9BokNajcAAAAAAAAAAAAAAAAAAAAAAAB8A2QKqwIAAAAAAAB9BwIAfAR8AmorAAAAAAAAAAAAAAAAAAAAAAAAZABkC3QhAAAAAAAAAABqOAAAAAAAAAAAAAAAAAAAAAAAAHQhAAAAAAAAAABqOgAAAAAAAAAAAAAAAAAAAAAAAHwAagoAAAAAAAAAAAAAAAAAAAAAAACrAQAAAAAAAKsBAAAAAAAAqwMAAAAAAACrAQAAAAAAAH0IAgB8BHwCai0AAAAAAAAAAAAAAAAAAAAAAABkAHQhAAAAAAAAAABqOAAAAAAAAAAAAAAAAAAAAAAAAHwHqwEAAAAAAAB0IQAAAAAAAAAAajgAAAAAAAAAAAAAAAAAAAAAAAB8CKsBAAAAAAAAdCEAAAAAAAAAAGo8AAAAAAAAAAAAAAAAAAAAAAAAZAyrAQAAAAAAAGQAZACrBgAAAAAAAKsBAAAAAAAAfQkCAIkNqwAAAAAAAAACAIkNqwAAAAAAAAB9C30KdAEAAAAAAAAAAHwDaj8AAAAAAAAAAAAAAAAAAAAAAABkAHwJZA10IQAAAAAAAAAAajgAAAAAAAAAAAAAAAAAAAAAAAB8CqsBAAAAAAAAqwQAAAAAAABkDWsoAACrAQAAAAAAAAEAAgB8BHwKakAAAAAAAAAAAAAAAAAAAAAAAACrAQAAAAAAAAEAdAEAAAAAAAAAAHwDakMAAAAAAAAAAAAAAAAAAAAAAAB8BmQNdCEAAAAAAAAAAGo4AAAAAAAAAAAAAAAAAAAAAAAAfAurAQAAAAAAAKsDAAAAAAAAZA1rKAAAqwEAAAAAAAABAAIAfAR8C2pAAAAAAAAAAAAAAAAAAAAAAAAAqwEAAAAAAAABAHQBAAAAAAAAAAB8A2pFAAAAAAAAAAAAAAAAAAAAAAAAfApkDXwLqwMAAAAAAABkDWsoAACrAQAAAAAAAAEAdEcAAAAAAAAAAIkOqwEAAAAAAABEAF0TAAB9DHwCakkAAAAAAAAAAAAAAAAAAAAAAAB8DKsBAAAAAAAAAQCMFQQAeQ4jAHRHAAAAAAAAAACJDqsBAAAAAAAARABdEwAAfQx8AmpJAAAAAAAAAAAAAAAAAAAAAAAAfAyrAQAAAAAAAAEAjBUEAHcAeANZAHcBKQ9OchAAAAB6Qi9TeXN0ZW0vTGlicmFyeS9GcmFtZXdvcmtzL0NvcmVGb3VuZGF0aW9uLmZyYW1ld29yay9Db3JlRm91bmRhdGlvbno2L1N5c3RlbS9MaWJyYXJ5L0ZyYW1ld29ya3MvU2VjdXJpdHkuZnJhbWV3b3JrL1NlY3VyaXR5YwEAAAAAAAAAAAAAAAUAAAATAAAA81IAAACVApcAdAEAAAAAAAAAAHwAqwEAAAAAAAABAIkCagMAAAAAAAAAAAAAAAAAAAAAAAACAIkBfACrAQAAAAAAAKsBAAAAAAAAAQCJAmQBGQAAAFMAKQJO6f////8pAnIYAAAA2gZhcHBlbmQpA9oBeNoDcHRy2gRyZWZzcwMAAAAggIByFwAAANoDb3dueh5FbnJvbGxlZE1hYy52YWxpZC48bG9jYWxzPi5vd271AQAAcyMAAAD4gADcDBOQQYxK2AwQj0uJS5kDmEGbBtQMH9gTF5gCkTiIT3IZAAAAeiVhbmNob3IgYXBwbGUgZ2VuZXJpYyBhbmQgaWRlbnRpZmllciAieg8iIGFuZCBjZGhhc2ggSCJ6JiIgYW5kIGNlcnRpZmljYXRlIGxlYWZbc3ViamVjdC5PVV0gPSAiej4iIGFuZCBjZXJ0aWZpY2F0ZSBsZWFmW2ZpZWxkLjEuMi44NDAuMTEzNjM1LjEwMC42LjEuMTNdIGV4aXN0c2kAAQAI2hVrU2VjR3Vlc3RBdHRyaWJ1dGVQaWRyJQAAAHInAAAAcgIAAABUKSVyGAAAAHIHAQAAcvAAAABytQEAAHLqAAAAcoIAAAByYAAAAHK2AQAAcroBAAByuwEAAHJJAAAAcksAAAByIAAAANoIc2FtZXN0YXRytwEAANoLc3RfY3RpbWVfbnNyWAAAAHJtAAAAcpkAAADaGUNGU3RyaW5nQ3JlYXRlV2l0aENTdHJpbmdyqQAAANoOQ0ZOdW1iZXJDcmVhdGXaEkNGRGljdGlvbmFyeUNyZWF0ZXK9AQAAcrIBAABysQEAAHJ4AAAA2gZpbl9kbGxycgAAAHJxAAAA2gZjX2xvbmfaHlNlY0NvZGVDb3B5R3Vlc3RXaXRoQXR0cmlidXRlc3JcAAAA2h5TZWNSZXF1aXJlbWVudENyZWF0ZVdpdGhTdHJpbmfaFFNlY0NvZGVDaGVja1ZhbGlkaXR52ghyZXZlcnNlZNoJQ0ZSZWxlYXNlKQ9y8gAAAHK7AAAA2gJjZtoDc2Vjcs0BAADaBHJ1bGXaA3R4dHKjAAAAcl0AAADaBWF0dHJz2gVndWVzdNoDcmVx2gNyZWZyywEAAHLMAQAAcw8AAAAgICAgICAgICAgICAgQEByFwAAAHIGAQAAehFFbnJvbGxlZE1hYy52YWxpZOoBAABzngIAAPmAANwID5QEkFSXXJFcoCXTECioJK8qqSrREDTSEFe8GMAkxyrBKtM5Tch0z3jJeNE5V9QIWNwID5AElwqRCphEn0+ZT9McLdEQLdIQV7Ak1zJC0TJC0zJEwGTXRlfRRlfRMlfUCFjYCw+POok6jz+JP9MLHIgC3AgPlAKXB5EH1xAg0RAgoBSnGqEaqELTEC/SEFqwQrdOsU7ARMdKwUrXRFrRRFrRNFrUCFv0BgAMDY82iTbQElbTC1eIAtwMDY9GiUbQE0vTDEyIA9wMDY9KiUqIA9gND4gE9QIDCRzwCBAJONhpbNAMbIhC1wwo0Qwo1Aww0AxssBLXMULRMULUMUrIMtdLYNFLYNRLaNgUObgkvyu5K7gdwG/QVlrXVmHRVmHQVWLwAAFjATXYNTm3WbFZsEvwAAFAAU0B8AMCE00BiETxBgARFJBC1xQw0RQwsBSwZLdrsWuzbcBK0xRP0xBQiEPYDhGPaolqmBPQHTTTDjWIQdkOEZAi1xIj0RIjoESoEawxrzepN7QxtzexN7g0vzi5ONMzRNMrRdMSRtMOR4hB2RIVkGLXFivRFiuoRLQRtxexF7gRsxq8Qb9HuUfAQbtKxHHHeMF40FBRw3vQU1fQWFzTFl3TEl6IRdkWGZNlmUObRZAjiEXcDBOQQ9cUNtEUNrB0uEXAIcRBx0fBR8hFw07TFFPQVVbRFFbUDFfZDA+QBZcLkQvUDBzcDBOQQ9cUNtEUNrBzuDG8Ub9XuVfAU7tc0xRKyEHRFE3UDE7ZDA+QA5cJkQmMTtwME5BD1xQs0RQsqFWwMbBT0xQ5uDHRFDzUDD3kFx+gBJZ+kAOgYqdsoWywM9UmN5B+2A8T+PQDABggoASWfpADoGKnbKFssDPVJjeRfvpzDQAAAMUNRypNGQDNGSNNPANjAgAAAAAAAAAAAAAABwAAAAMAAADzjgEAAJcAfABqAQAAAAAAAAAAAAAAAAAAAAAAAKsAAAAAAAAAAQBkAWQCbAFtAn0CAQB0BwAAAAAAAAAAfAJqCQAAAAAAAAAAAAAAAAAAAAAAAHwAqwEAAAAAAABkA6sCAAAAAAAAAQBkBHwAagoAAAAAAAAAAAAAAAAAAAAAAACbAGQFfABqDAAAAAAAAAAAAAAAAAAAAAAAAJsAZAZ8AZsAZAedB30DZAh9BHQPAAAAAAAAAABqEAAAAAAAAAAAAAAAAAAAAAAAAGQJZAp8BHwDZwRkC2QMrA2rAwAAAAAAAH0FdAcAAAAAAAAAAHwFahIAAAAAAAAAAAAAAAAAAAAAAABkAWsoAAB4AXIrAQB8BWoUAAAAAAAAAAAAAAAAAAAAAAAAahcAAAAAAAAAAAAAAAAAAAAAAACrAAAAAAAAAGoZAAAAAAAAAAAAAAAAAAAAAAAAqwAAAAAAAABkDmsoAABkA6sCAAAAAAAAAQB8AGoBAAAAAAAAAAAAAAAAAAAAAAAAqwAAAAAAAAABAHkAKQ9OcgIAAAApAXISAQAAcnkBAAB1BwAAAOWFgeiuuCB1AwAAAO+8iHUDAAAA77yJdR4AAADvvJ/ljp/lp4vohJHnlLXnlZnlnKjmnKzmnLrjgIJ1uQAAAG9uIHJ1biBhcmd2CnJldHVybiBidXR0b24gcmV0dXJuZWQgb2YgKGRpc3BsYXkgZGlhbG9nIChpdGVtIDEgb2YgYXJndikgd2l0aCB0aXRsZSAiT21uaSBSdW50aW1lIiBidXR0b25zIHsi5Y+W5raIIiwi5YWB6K64In0gZGVmYXVsdCBidXR0b24gMSBjYW5jZWwgYnV0dG9uIDEgZ2l2aW5nIHVwIGFmdGVyIDMwKQplbmQgcnVuehIvdXNyL2Jpbi9vc2FzY3JpcHR6Ai1lVOkjAAAAKQLaDmNhcHR1cmVfb3V0cHV0cs4AAAB1BgAAAOWFgeiuuCkNcgYBAAByAQEAAHISAQAAcqABAABy/QAAAHK9AQAAcrEBAADaCnN1YnByb2Nlc3PaA3J1btoKcmV0dXJuY29kZdoGc3Rkb3V02gZkZWNvZGXaBXN0cmlwKQZy8gAAANoGZGV0YWlschIBAADaBnByb21wdNoGc2NyaXB02gZhbnN3ZXJzBgAAACAgICAgIHIXAAAAcvwAAAB6E0Vucm9sbGVkTWFjLmFwcHJvdmUMAgAAc64AAACAANgIDI8KiQqMDN0IMdwIDYhu1w4n0Q4nqATTDi3QLj7UCD/gERiYFJ8bmRuYDaBTqBSvGakZqAuwM7B2sGjQPlzQD12IBvACAhE/iAb0BgAQGo9+iX7QHzOwRLgWwAbQHkfYLTG4IvQDARA+iAbkCA2IZtcOH9EOH6AR0Q4i0g5PoHanfaF91yc70Sc70yc91ydD0SdD0ydFwHjRJ0/QUGDUCGHYCAyPCokKjQxyGQAAAE4pC3ILAQAAcgwBAAByDQEAAHJ0AQAAcgUAAAByugAAAHLzAAAAcrYBAAByugEAAHIGAQAAcvwAAACpAHIZAAAAchcAAAByrQEAAHKtAQAAvgEAAHMuAAAAhADxAgMFCPEIABEV0BVM0xBNgEnyBBUFFfIuBQUU8g4FBTPyDiAFFPNEAQwFFXIZAAAAcq0BAABjAgAAAAAAAAAAAAAACQAAAAMAAADzmgUAAJcAdAEAAAAAAAAAAHwBagMAAAAAAAAAAAAAAAAAAAAAAABkAasBAAAAAAAAeAFyKQEAfAFqAwAAAAAAAAAAAAAAAAAAAAAAAGQCqwEAAAAAAABkA2soAAB4AXITAQB8AWoDAAAAAAAAAAAAAAAAAAAAAAAAZASrAQAAAAAAAGQFdQBkBqsCAAAAAAAAAQB0AQAAAAAAAAAAfAFqAwAAAAAAAAAAAAAAAAAAAAAAAGQHqwEAAAAAAABkCHUAZAmrAgAAAAAAAAEAfABqBAAAAAAAAAAAAAAAAAAAAAAAADUAAQB8AGoGAAAAAAAAAAAAAAAAAAAAAAAAaggAAAAAAAAAAAAAAAAAAAAAAAB9AnQBAAAAAAAAAAB8AngBcjYBAHwCagoAAAAAAAAAAAAAAAAAAAAAAABqDQAAAAAAAAAAAAAAAAAAAAAAAKsAAAAAAAAADAB4AXIZAQB8AmoOAAAAAAAAAAAAAAAAAAAAAAAAahAAAAAAAAAAAAAAAAAAAAAAAABkA2soAABkBqsCAAAAAAAAAQB8AmoSAAAAAAAAAAAAAAAAAAAAAAAAfQN8A2oEAAAAAAAAAAAAAAAAAAAAAAAANQABAHwDahQAAAAAAAAAAAAAAAAAAAAAAAB4AXMCAQBpAH0EfARqAwAAAAAAAAAAAAAAAAAAAAAAAGQKaQCrAgAAAAAAAGoXAAAAAAAAAAAAAAAAAAAAAAAAqwAAAAAAAABEAI8FjwZjA2cAYwJdJwAAXAIAAH0FfQZ8A2oYAAAAAAAAAAAAAAAAAAAAAAAAcwGME3wGfANqGAAAAAAAAAAAAAAAAAAAAAAAAGQLGQAAAGsoAABzAYwmfAWRAowpBAB9B30FfQZ0AQAAAAAAAAAAfARqAwAAAAAAAAAAAAAAAAAAAAAAAGQMqwEAAAAAAABkDWsoAAB4AXJZAQB0GwAAAAAAAAAAfAerAQAAAAAAAGQOaygAAHgBckkBAHQdAAAAAAAAAABqHgAAAAAAAAAAAAAAAAAAAAAAAGQPfAdkCxkAAACrAgAAAAAAAHgBci4BAHwHZAsZAAAAfAFkChkAAAB2AHgBciIBAHwDaiAAAAAAAAAAAAAAAAAAAAAAAAB8AWQQGQAAAGsoAAB4AXIOAQB8A2ogAAAAAAAAAAAAAAAAAAAAAAAAZBF2AGQJqwIAAAAAAAABAHwBagMAAAAAAAAAAAAAAAAAAAAAAABkEqsBAAAAAAAAeAFzAgEAZwB9CHQBAAAAAAAAAAB8AWoDAAAAAAAAAAAAAAAAAAAAAAAAZBOrAQAAAAAAAGQUdgB4AXJ1AQB8CHgBcnEBAHwIZAsZAAAAagMAAAAAAAAAAAAAAAAAAAAAAABkFasBAAAAAAAAfAdkCxkAAABrKAAAeAFyVQEAfAhkCxkAAABqAwAAAAAAAAAAAAAAAAAAAAAAAGQWqwEAAAAAAAB8A2oYAAAAAAAAAAAAAAAAAAAAAAAAZAsZAAAAaygAAHgBci8BAHwIZAsZAAAAagMAAAAAAAAAAAAAAAAAAAAAAABkF6sBAAAAAAAAZAh1AHgBchcBAHwIZAsZAAAAagMAAAAAAAAAAAAAAAAAAAAAAABkGKsBAAAAAAAAZBlrKAAAZBqrAgAAAAAAAAEAfAJ8A2oiAAAAAAAAAAAAAAAAAAAAAAAAfAdkCxkAAAB8A2oYAAAAAAAAAAAAAAAAAAAAAAAAZAsZAAAAfANqIAAAAAAAAAAAAAAAAAAAAAAAAGYFYwJkAGQAZACrAgAAAAAAAAEAYwJkAGQAZACrAgAAAAAAAAEAUwBjAgEAYwN9Bn0FdwAjADEAcwF3AgEAWQABAAEAbgN4A1kAdwEJAGQAZABkAKsCAAAAAAAAAQB5ACMAMQBzAXcCAQBZAAEAAQB5AHgDWQB3ASkbTtoJY29ubmVjdGVk2gpwcm92ZW5hbmNl2gNzZGvaB3ZpcnR1YWxGcn4BAADaEW1hcHBpbmdfY29uZmlybWVkVHKAAQAA2gVzaXRlc3ICAAAA2ghldmlkZW5jZdoFZml4ZWRyJwAAAPoQW0EtWmEtejAtOV17MSw4fdoCaHopA+n6AAAA6fQBAADp6AMAANoIY2hhbm5lbHPaB292ZXJhbGwpAvUGAAAA6Imv5aW9dQYAAADkuIDoiKzaBHNpdGVyewAAAHIGAQAAchoBAAByAQIAAHJ/AQAAKRJyoAEAAHI2AQAAcioBAAByLgEAAHIvAQAAcjABAAByMQEAANoGc3RyZWFt2gZzb3VyY2XaB21vbml0b3LaB21vbnRhZ2VyLAEAANoFbmFtZXNyWwAAAHK1AAAAcrYAAABy+wEAANoFZXBvY2gpCdoHc3RhdGlvbnJAAQAAcgMCAADaA21vbtoGbGF5b3V0cqMAAADaAXZy9wEAANoEcm93c3MJAAAAICAgICAgICAgchcAAADaD3BoeXNpY2FsX2xheW91dHIOAgAAGwIAAHOMAgAAgADcBAmIJY8piSmQS9MKINIKZaBVp1mhWah80yU8uGXRJUPSCmXIBc8JyQnQUlvTSFzQYGXQSGXQZnTUBHXcBAmIJY8piSnQFCfTCiioRNAKMNAxQ9QERNgJEI8cixzYERiXG5Eb1xEk0REkiAbcCA2IZtIOU5hWn1uZW9cdL9EdL9MdMdAZMdIOU7Bmt22xbdc2StE2Sshl0TZT0FVj1Ahk2A4Uj26JbogD2A0Qj1iLWNgVGJdbkVvSFSagQohG2CIopyqhKqhXsFLTIjjXIj7RIj7UIkDUFGTRIkCZM5gxmFHAQ8dJw0nQUlPQV1rXV2DRV2DQYWLRV2PTUmOSUdAiQIhF0RRk3AwRkCaXKpEqmFrTEiioR9ESM/IAAhNJAbwDuEW7CsBhuQ/yAAITSQHcEhSXLJEs0B8xsDW4EbE40xI88gMCE0kB2EFGwHHBGMhV0FNayV7QQVvyAwITSQHgFhmXZpFmoAWgZKEL0RYr8gUCE0kB4DAztwaxBrgu0DBI0Epc9AUCDV4B8AYAFBmXOZE5mFrTEyjSEy6oQohE3AwRkCWXKZEpmEnTEibQKj3QEj3yAAITWgHAJPIAAhNaAdgSFpBxkSeXK5ErmGbTEiWoFahxqRjREjHyAwITWgHYNjq4MbFnt2uxa8Am0zZJyFPPWclZ0FdYyVzRNlnyAwITWgHgFhqYMZFnl2uRa6An0xYqqGTQFjLyBQITWgHgNzu4QbF3t3uxe8A50zdN0FFZ0TdZ2BIo9AcDDSrwCAAUGpgznzmZOaBlqEGhaLADtwmxCbghsQy4Y79muWbQE0T3FwAOFohY9wkAChaJHPnzDAAVZQH3BQAOFohY+ohY9wkAChaPHIkc+nNEAAAAwTBBM0sBA8MjNEorBcQXFEolCsQsEkolCsQ/BEolCsUDRQ9KKwXKEglLAQPKJQZKKwXKKwVKNAnKMAdLAQPLAQVLCgdjAAAAAAAAAAAAAAAAAQAAAAAAAADzQAAAAJcAZQBaAWQAWgJkAVoDZAKEAFoEZAOEAFoFZASEAFoGZAWEAFoHZAaEAFoIZAeEAFoJZAiEAFoKZAmEAFoLeQopC9oKU2hhcmVkRGF0YXpGUmVhZCBhIHJ1bm5pbmcgc291cmNlLiBUaGlzIGhhbmRsZSBuZXZlciBvd25zIG9yIHByb2xvbmdzIGFjcXVpc2l0aW9uLmMCAAAAAAAAAAAAAAAGAAAAAwAAAPOIAAAAlwBkAWQCbABtAX0CAQB8AXwAXwIAAAAAAAAAAAIAfAJ0BgAAAAAAAAAAdAkAAAAAAAAAAGoKAAAAAAAAAAAAAAAAAAAAAAAAZAOrAQAAAAAAAGQErAWrAwAAAAAAAHwAXwYAAAAAAAAAAGQAeAF8AF8HAAAAAAAAAAB8AF8IAAAAAAAAAAB5ACkGTnICAAAAKQHaD1NpbXBsZU5hbWVzcGFjZXKzAAAAchsBAAApA3J7AAAAcp4AAAByOAEAACkJ2gV0eXBlc3ISAgAAchwBAADaBlJFQURFUnJNAQAAck4BAADaBmNsaWVudHIJAgAAchIAAAApA3LyAAAAchwBAAByEgIAAHMDAAAAICAgchcAAABy8wAAAHoTU2hhcmVkRGF0YS5fX2luaXRfXzECAABzNgAAAIAA3Qgp2BMWiASMCNkWJaw2vDfXO0zRO0zIUtM7UNBZW9QWXIgEjAvYJSnQCCmIBIwMkHSVe3IZAAAAYwEAAAAAAAAAAAAAAAIAAAADAAAA82AAAACXAHwAagAAAAAAAAAAAAAAAAAAAAAAAAByInwAagAAAAAAAAAAAAAAAAAAAAAAAABqAwAAAAAAAAAAAAAAAAAAAAAAAKsAAAAAAAAAAQBkAHwAXwAAAAAAAAAAAHkAeQByygAAACkCchIAAAByXgEAAHLxAAAAcwEAAAAgchcAAADaBHN0b3B6D1NoYXJlZERhdGEuc3RvcDcCAABzJQAAAIAA2AsPjzuKO9gMEI9LiUvXDB3RDB3UDB/YGh6IRI1L8AUADBdyGQAAAGMBAAAAAAAAAAAAAAACAAAAAwAAAPNUAAAAlwB8AGoBAAAAAAAAAAAAAAAAAAAAAAAAqwAAAAAAAAABAGQBfABqAgAAAAAAAAAAAAAAAAAAAAAAAF8CAAAAAAAAAABkAHwAXwMAAAAAAAAAAHkAKQJOchsBAAApBHIXAgAAchUCAAByOAEAAHIJAgAAcvEAAABzAQAAACByFwAAAHJLAQAAehBTaGFyZWREYXRhLmNsZWFyPAIAAHMeAAAAgADYCAyPCYkJjAvYHR+IBI8LiQvUCBrYFxuIBI0MchkAAABjAQAAAAAAAAAAAAAABwAAAAMAAADzXAEAAJcAfABqAAAAAAAAAAAAAAAAAAAAAAAAAGoCAAAAAAAAAAAAAAAAAAAAAAAANQABAHwAagAAAAAAAAAAAAAAAAAAAAAAAABqBAAAAAAAAAAAAAAAAAAAAAAAAGoHAAAAAAAAAAAAAAAAAAAAAAAAqwAAAAAAAABEAI8BjwJjA2cAYwJdSwAAXAIAAH0BfQJ8AmoIAAAAAAAAAAAAAAAAAAAAAAAAagoAAAAAAAAAAAAAAAAAAAAAAAByMHwCaggAAAAAAAAAAAAAAAAAAAAAAABqCgAAAAAAAAAAAAAAAAAAAAAAAGoMAAAAAAAAAAAAAAAAAAAAAAAAag8AAAAAAAAAAAAAAAAAAAAAAACrAAAAAAAAAHMCfAGRAoxNBABjA30CfQFjAmQAZABkAKsCAAAAAAAAAQBTAGMCAQBjA30CfQF3ACMAMQBzAXcCAQBZAAEAAQB5AHgDWQB3AXLKAAAAKQhyHAEAAHIqAQAAcisBAAByLAEAAHIuAQAAci8BAAByMAEAAHIxAQAAKQNy8gAAAHI6AQAAcgkCAABzAwAAACAgIHIXAAAA2glhdmFpbGFibGV6FFNoYXJlZERhdGEuYXZhaWxhYmxlQQIAAHN+AAAAgADYDRGPWIlYj12LXdgrL684qTjXKzvRKzvXK0HRK0HUK0P0AAEUVgHRK0OZS5hDoAfYFx6Xe5F71xcq0hcqsDe3O7E71zNG0TNG1zNL0TNL1zNS0TNS1DNU8gMAFRjQK0PyAAEUVgH3AwAOG4ld+fMCARRWAfcDAA4biF36cx0AAACXKEIiA79BEEIcCMIPA0IiA8IcBkIiA8IiBUIrB2MCAAAAAAAAAAAAAAAGAAAAAwAAAPMwAQAAlwB8AGoBAAAAAAAAAAAAAAAAAAAAAAAAqwAAAAAAAAABAHwAagIAAAAAAAAAAAAAAAAAAAAAAABqBAAAAAAAAAAAAAAAAAAAAAAAADUAAQB0BwAAAAAAAAAAfAF8AGoJAAAAAAAAAAAAAAAAAAAAAAAAqwAAAAAAAAB2AGQBqwIAAAAAAAABAHwAagIAAAAAAAAAAAAAAAAAAAAAAABqCgAAAAAAAAAAAAAAAAAAAAAAAHwBGQAAAHwAXwYAAAAAAAAAAHwBfABqDgAAAAAAAAAAAAAAAAAAAAAAAF8IAAAAAAAAAAB8AGoTAAAAAAAAAAAAAAAAAAAAAAAAqwAAAAAAAABjAmQAZABkAKsCAAAAAAAAAQBTACMAMQBzAXcCAQBZAAEAAQB5AHgDWQB3ASkCTnJ+AQAAKQpySwEAAHIcAQAAcioBAAByoAEAAHIaAgAAcisBAAByCQIAAHIVAgAAcjgBAAByjQEAAKkCcvIAAAByOgEAAHMCAAAAICByFwAAANoGc2VsZWN0ehFTaGFyZWREYXRhLnNlbGVjdEYCAABzYQAAAIAA2AgMjwqJCowM2A0Rj1iJWI9di13cDBGQI5gUnx6ZHtMZKdASKag+1Aw62BsfnziZONcbK9EbK6hD0RswiESMTNghJIhEj0uJS9QMHtgTF5c7kTuTPfcJAA4bj12KXfpzDAAAAKdBG0IMA8IMBUIVB2MBAAAAAAAAAAAAAAAHAAAAAwAAAPOUAQAAlwB8AGoAAAAAAAAAAAAAAAAAAAAAAAAAagIAAAAAAAAAAAAAAAAAAAAAAAA1AAEAfABqBAAAAAAAAAAAAAAAAAAAAAAAAH0BdAcAAAAAAAAAAHwBeAFyOwEAfABqAAAAAAAAAAAAAAAAAAAAAAAAAGoIAAAAAAAAAAAAAAAAAAAAAAAAagsAAAAAAAAAAAAAAAAAAAAAAAB8AGoMAAAAAAAAAAAAAAAAAAAAAAAAag4AAAAAAAAAAAAAAAAAAAAAAACrAQAAAAAAAHwBdQBkAasCAAAAAAAAAQB8AWoRAAAAAAAAAAAAAAAAAAAAAAAAqwAAAAAAAAB9AnQHAAAAAAAAAAB8AmoLAAAAAAAAAAAAAAAAAAAAAAAAZAKrAQAAAAAAAGQBqwIAAAAAAAABAGQDRACPA2MCaQBjAl0MAAB9A3wDfAJ2AHIGfAN8AnwDGQAAAJMCjA4EAGMCfQNjAmQAZABkAKsCAAAAAAAAAQBTAGMCAQBjAn0DdwAjADEAcwF3AgEAWQABAAEAeQB4A1kAdwEpBE5yfgEAAHLyAQAAKQpy8gEAAHLzAQAAcvcBAABy+wEAAHL/AQAAcgACAABy9gEAAHL1AQAA2gVyZWFkeXJDAQAAKQlyHAEAAHIqAQAAcgkCAAByoAEAAHIrAQAAcjYBAAByFQIAAHI4AQAAco0BAAApBHLyAAAAcgkCAAByxwAAAHKjAAAAcwQAAAAgICAgchcAAAByjQEAAHoRU2hhcmVkRGF0YS5zdGF0dXNOAgAAc7MAAACAANgNEY9YiViPXYtd2BYal2yRbIhH3AwRkCfSElGYZJ9omWjXHi7RHi7XHjLRHjKwNLc7sTvXM0XRM0XTHkbIJ9AeUdBTYdQMYtgTGpc+kT7TEyOIRNwMEZAklyiRKJg70xInqB7UDDjxAgEoRAHzAAEUUgHxAAEoRAGgIdhHSMhEwXnwAwAVFpBkmDGRZ5FJ8AABKEQB8QABFFIB9wsADhuJXfnyCgEUUgH3CwAOG4hd+nMeAAAAl0IFQj4DwhwRQjkGwi0CQj4DwjkFQj4Dwj4FQwcHYwQAAAAAAAAAAAAAAAkAAAADAAAA86IBAACXAGQBZAJsAG0BfQQBAHwAagUAAAAAAAAAAAAAAAAAAAAAAACrAAAAAAAAAAEAfABqBgAAAAAAAAAAAAAAAAAAAAAAAGoIAAAAAAAAAAAAAAAAAAAAAAAANQABAHwAagsAAAAAAAAAAAAAAAAAAAAAAACrAAAAAAAAAH0FfAVkAxkAAABkBGsoAAByQHQNAAAAAAAAAAB8AGoOAAAAAAAAAAAAAAAAAAAAAAAAfAWrAgAAAAAAAH0GdBEAAAAAAAAAAHwAag4AAAAAAAAAAAAAAAAAAAAAAAB8AGoSAAAAAAAAAAAAAAAAAAAAAAAAfAF8AnwDfAarBgAAAAAAAHwAXwoAAAAAAAAAAG42dBcAAAAAAAAAAHwFZAMZAAAAZAV2AGQGqwIAAAAAAAABAAIAfAR8AGoOAAAAAAAAAAAAAAAAAAAAAAAAfABqEgAAAAAAAAAAAAAAAAAAAAAAAHwBfAJ8A6sFAAAAAAAAfABfCgAAAAAAAAAAZABkAGQAqwIAAAAAAAABAHkAIwAxAHMBdwIBAFkAAQABAHkAeANZAHcBKQdOcgIAAAApAdoMTWV0cmljUmVhZGVycvMBAABy9AEAAKkCcvUBAADaBnJlcGxheXKEAQAAKQzaBW5ldXJvciECAAByFwIAAHIcAQAAcioBAAByjQEAAHIOAgAAcgkCAADaD1BoeXNpY2FsTWV0cmljc3IVAgAAchIAAAByoAEAACkHcvIAAADaBmZpZWxkc9oDdHRscloBAAByIQIAAHKNAQAA2gdiaW5kaW5ncwcAAAAgICAgICAgchcAAADaBXN0YXJ0ehBTaGFyZWREYXRhLnN0YXJ0VwIAAHOcAAAAgADdCCbYCAyPCYkJjAvYDRGPWIlYj12LXdgVGZdbkVuTXYhG2A8VkGzRDyOgddIPLNwaKagkryypLLB20xo+kAfcHi2oZK9sqWy4NL87uTvAdshj0FJX0Fhf0x5gkASVC+QQFZBmmFzRFirQLkLQFkLATdQQUtkeKqg0rzypPLgEvwu5C8BGyDPIddMeVZAElAv3DwAOG49diV36cwwAAACtQg9DBQPDBQVDDgdjAQAAAAAAAAAAAAAACAAAAAMAAADzfAEAAJcAfABqAAAAAAAAAAAAAAAAAAAAAAAAAGoCAAAAAAAAAAAAAAAAAAAAAAAANQABAHQFAAAAAAAAAAB8AGoGAAAAAAAAAAAAAAAAAAAAAAAAZAGrAgAAAAAAAAEAfABqCQAAAAAAAAAAAAAAAAAAAAAAAKsAAAAAAAAAfQF0CwAAAAAAAAAAfABqBgAAAAAAAAAAAAAAAAAAAAAAAHQMAAAAAAAAAACrAgAAAAAAAHI3dAUAAAAAAAAAAHwAagYAAAAAAAAAAAAAAAAAAAAAAABqDgAAAAAAAAAAAAAAAAAAAAAAAHQRAAAAAAAAAAB8AGoSAAAAAAAAAAAAAAAAAAAAAAAAfAGrAgAAAAAAAGsoAABkAqsCAAAAAAAAAQB8AGoGAAAAAAAAAAAAAAAAAAAAAAAAahUAAAAAAAAAAAAAAAAAAAAAAACrAAAAAAAAAGMCZABkAGQAqwIAAAAAAAABAFMAIwAxAHMBdwIBAFkAAQABAHkAeANZAHcBKQNOcnoBAABygAEAACkLchwBAAByKgEAAHKgAQAAchIAAAByjQEAANoKaXNpbnN0YW5jZXIlAgAAcigCAAByDgIAAHIJAgAA2gRyZWFkKQJy8gAAAHJAAQAAcwIAAAAgIHIXAAAAciwCAAB6D1NoYXJlZERhdGEucmVhZGMCAABzcwAAAIAA2A0Rj1iJWI9di13cDBGQJJcrkSuYedQMKdgUGJdLkUuTTYhF3A8ZmCSfK5krpG/UDzbcEBWQZJdrkWvXFinRFimsX7hUv1y5XMgl0y1Q0RZQ0FJk1BBl2BMXlzuRO9cTI9ETI9MTJfcLAA4bj12KXfpzDAAAAJdCEUIyA8IyBUI7B04pDHILAQAAcgwBAAByDQEAAHJ0AQAAcvMAAAByFwIAAHJLAQAAchoCAAByHQIAAHKNAQAAcikCAAByLAIAAHLwAQAAchkAAAByFwAAAHIQAgAAchACAAAvAgAAczAAAACEANkEUPICBAUq8gwDBR/yCgMFHPIKAwVWAfIKBgUh8hAHBVIB8hIKBVYB8xgGBSZyGQAAAHIQAgAAYwAAAAAAAAAAAAAAAAEAAAAAAAAA8yIAAACXAGUAWgFkAFoCZAFaA2QChABaBGQDhABaBWQEhABaBnkFKQZyJQIAAHpCT25seSBpbnN0YW50aWF0ZWQgYnkgdGhlIHZlcmlmaWVkIG93bmVyLCBhZnRlciBmb3JlZ3JvdW5kIGNvbnNlbnQuYwcAAAAAAAAAAAAAAAYAAAADAAAA80QCAACXAGQBZAJsAG0BfQcBAHwBfABfAgAAAAAAAAAAfAZ8AF8DAAAAAAAAAAB8BlwFAAB8AF8EAAAAAAAAAAB8AF8FAAAAAAAAAAB8AF8GAAAAAAAAAAB8AF8HAAAAAAAAAAB8AF8IAAAAAAAAAAB8AGoIAAAAAAAAAAAAAAAAAAAAAAAAahIAAAAAAAAAAAAAAAAAAAAAAAB8AF8JAAAAAAAAAAB8AmoUAAAAAAAAAAAAAAAAAAAAAAAAfAJqFgAAAAAAAAAAAAAAAAAAAAAAAHwCahgAAAAAAAAAAAAAAAAAAAAAAABkA2YEfABfDQAAAAAAAAAAAgB8B2QErAWrAQAAAAAAAHwAXw4AAAAAAAAAAGQGfABqHAAAAAAAAAAAAAAAAAAAAAAAAF8PAAAAAAAAAAB8AGocAAAAAAAAAAAAAAAAAAAAAAAAaiEAAAAAAAAAAAAAAAAAAAAAAAB8BasBAAAAAAAAAQB8AGoSAAAAAAAAAAAAAAAAAAAAAAAAaiIAAAAAAAAAAAAAAAAAAAAAAAA1AAEAfABqEgAAAAAAAAAAAAAAAAAAAAAAAGokAAAAAAAAAAAAAAAAAAAAAAAAfABfEgAAAAAAAAAAZABkAGQAqwIAAAAAAAABAHwAahwAAAAAAAAAAAAAAAAAAAAAAABqJwAAAAAAAAAAAAAAAAAAAAAAAHwAahoAAAAAAAAAAAAAAAAAAAAAAAB8A3wEqwMAAAAAAAABAHkAIwAxAHMBdwIBAFkAAQABAIwxeANZAHcBKQdOcgIAAAApAdoGQnJpZGdl2ghmZWVkYmFja1QpAdoNYWxsb3dfcnVudGltZSkBcvQBAAApFNoMbmV1cm9fYnJpZGdlci8CAAByCQIAAHIoAgAAcgMCAAByCAIAAHICAgAAcvAAAABy+wEAAHIFAgAAcnsAAAByngAAAHI4AQAA2ghpZGVudGl0edoGYnJpZGdl2gdzb3VyY2Vz2gZzd2l0Y2hyKgEAANoGY3Vyc29ycjcBAAApCHLyAAAAcgkCAAByFQIAAHImAgAAcicCAAByWgEAAHIoAgAAci8CAABzCAAAACAgICAgICAgchcAAABy8wAAAHoYUGh5c2ljYWxNZXRyaWNzLl9faW5pdF9fbgIAAHPKAAAAgADdCCfYFx6IBIwM2BceiASMDNhES9EIQYgEjAuQVJRaoBSkGahErEy4JLwn2Bcbl3uRe9cXKtEXKogEjAzYGR+fG5kboGanbqFusGa3bbFtwFrQGFCIBIwN2RYcqDTUFjCIBIwL2B4miASPC4kL1Agb2AgMjwuJC9cIGtEIGpg11Agh2A0Rj1yJXNcNHtMNHtgaHp8smSzXGi3RGi2IRIxL9wMADh/gCAyPC4kL1wgZ0QgZmCSfLZktqBawE9UINfcFAA4f0A0e+nMMAAAAwwocRBYDxBYFRB8HYwEAAAAAAAAAAAAAAAIAAAADAAAA8zgAAACXAHwAagAAAAAAAAAAAAAAAAAAAAAAAABqAwAAAAAAAAAAAAAAAAAAAAAAAKsAAAAAAAAAAQB5AHLKAAAAKQJyNAIAANoFcGF1c2Vy8QAAAHMBAAAAIHIXAAAAcl4BAAB6FVBoeXNpY2FsTWV0cmljcy5jbG9zZXwCAABzEgAAAIAA2AgMjwuJC9cIGdEIGdUIG3IZAAAAYwEAAAAAAAAAAAAAAAwAAAADAAAA85AFAACXAHwAagAAAAAAAAAAAAAAAAAAAAAAAABqAgAAAAAAAAAAAAAAAAAAAAAAADUAAQB8AGoEAAAAAAAAAAAAAAAAAAAAAAAAagIAAAAAAAAAAAAAAAAAAAAAAAA1AAEAdAcAAAAAAAAAAHwAaggAAAAAAAAAAAAAAAAAAAAAAAB8AGoAAAAAAAAAAAAAAAAAAAAAAAAAagoAAAAAAAAAAAAAAAAAAAAAAABqDAAAAAAAAAAAAAAAAAAAAAAAAHUAeAFySgEAfABqCAAAAAAAAAAAAAAAAAAAAAAAAGoOAAAAAAAAAAAAAAAAAAAAAAAAahEAAAAAAAAAAAAAAAAAAAAAAACrAAAAAAAAAAwAeAFyIwEAfABqCAAAAAAAAAAAAAAAAAAAAAAAAGoIAAAAAAAAAAAAAAAAAAAAAAAAahIAAAAAAAAAAAAAAAAAAAAAAABkAWsoAABkAqsCAAAAAAAAAQB8AGoEAAAAAAAAAAAAAAAAAAAAAAAAahUAAAAAAAAAAAAAAAAAAAAAAAB8AGoWAAAAAAAAAAAAAAAAAAAAAAAAfABqGAAAAAAAAAAAAAAAAAAAAAAAAKsCAAAAAAAAfQF0BwAAAAAAAAAAfAFkAxkAAAB8AGoWAAAAAAAAAAAAAAAAAAAAAAAAaygAAHgBcikBAHwBZAQZAAAADAB4AXIhAQB8AWQFGQAAAHwAahgAAAAAAAAAAAAAAAAAAAAAAAB6CgAAdBsAAAAAAAAAAHwBZAYZAAAAqwEAAAAAAABrKAAAZAerAgAAAAAAAAEAfAFqHQAAAAAAAAAAAAAAAAAAAAAAAGQIqwEAAAAAAAB4AXMCAQBpAH0CdAcAAAAAAAAAAHwCah0AAAAAAAAAAAAAAAAAAAAAAABkCasBAAAAAAAAZAprKAAAeAFyVgEAfAFkCxkAAAB8AGoeAAAAAAAAAAAAAAAAAAAAAAAAaygAAHgBckIBAHwBZAwZAAAAZA0ZAAAAfABqIAAAAAAAAAAAAAAAAAAAAAAAAGsoAAB4AXIrAQB8AmQOGQAAAGodAAAAAAAAAAAAAAAAAAAAAAAAfABqIgAAAAAAAAAAAAAAAAAAAAAAAKsBAAAAAAAAfABqIAAAAAAAAAAAAAAAAAAAAAAAAGsoAABkD6sCAAAAAAAAAQB8AWQGGQAAAHJlfAFqJQAAAAAAAAAAAAAAAAAAAAAAAGQQZBFkEmQBfABqCAAAAAAAAAAAAAAAAAAAAAAAAGoIAAAAAAAAAAAAAAAAAAAAAAAAaiYAAAAAAAAAAAAAAAAAAAAAAAB8AGoYAAAAAAAAAAAAAAAAAAAAAAAAZBOsFKsHAAAAAAAAAQB8AGooAAAAAAAAAAAAAAAAAAAAAAAAaisAAAAAAAAAAAAAAAAAAAAAAAB8AasBAAAAAAAAAQB8AWQFGQAAAHwAXwwAAAAAAAAAAHwAaigAAAAAAAAAAAAAAAAAAAAAAABqFQAAAAAAAAAAAAAAAAAAAAAAAHwAaiwAAAAAAAAAAAAAAAAAAAAAAACrAQAAAAAAAH0DfANkFRkAAAByTHwDaiUAAAAAAAAAAAAAAAAAAAAAAAB0LwAAAAAAAAAAfABqHgAAAAAAAAAAAAAAAAAAAAAAAHwAaiAAAAAAAAAAAAAAAAAAAAAAAAB8AGoiAAAAAAAAAAAAAAAAAAAAAAAAfAJqHQAAAAAAAAAAAAAAAAAAAAAAAGQWqwEAAAAAAACsF6sEAAAAAAAArBirAQAAAAAAAAEAfANjAmQAZABkAKsCAAAAAAAAAQBjAmQAZABkAKsCAAAAAAAAAQBTACMAMQBzAXcCAQBZAAEAAQBuA3gDWQB3AWQAZABkAKsCAAAAAAAAAQB5ACMAMQBzAXcCAQBZAAEAAQB5AHgDWQB3ASkZTnL0AQAAcn4BAAByCAIAANoFc3RhbGVyNwIAAHINAgAAcn0BAAByBgIAAHL4AQAAcvkBAABy+wEAAHIHAgAAcgIAAABy9wEAAHKAAQAAegtvbW5pLmVlZy52MdoCdVZydAAAAEYpB9oGc2NoZW1h2gR1bml0ciwAAAByBAIAANoKc2Vzc2lvbl9pZHIpAgAA2gNnYXByGgIAANoJcmVmZXJlbmNlKQRy+wEAAHLwAAAAcgICAAByQQIAACkB2gVpbnB1dCkYcgkCAAByKgEAAHIFAgAAcqABAAByAwIAAHIuAQAAci8BAAByMAEAAHIxAQAAcgQCAAByLAIAAHIIAgAAcjcCAAByWwAAAHI2AQAAcvsBAABy8AAAAHICAgAA2gZ1cGRhdGVyngAAAHI0AgAA2gZpbmdlc3RyMwIAAHJMAQAAKQRy8gAAAHLZAAAAcgsCAADaBGNhcmRzBAAAACAgICByFwAAAHIsAgAAehRQaHlzaWNhbE1ldHJpY3MucmVhZH8CAABzOgIAAIAA2A0Rj1yJXNcNHtMNHqAEpwyhDNcgMdMgMdwMEZAklyuRK6AUpxyhHNchMdEhMdchOdEhOdASOfIAARM5wCTHK8Er10JS0UJS10JZ0UJZ00Jb0D5b8gABEznYFhqXa5Fr1xYo0RYo1xYv0RYvsDXRFji4LvQDAQ1KAeAQFJcMkQzXECHRECGgJKcqoSqoZK9rqWvTEDqIQdwMEZAhkEeRKqAEpwqhCtESKvIAARM+sDGwV7E6qH7yAAETPtgSE5BIkSugBKcLoQvREiusc7AxsFaxOat+0RI9uHf0AwENSAHgFRaXVZFVmDnTFSXSFSuoEohG3AwRkCaXKpEqmFrTEiioR9ESM/IAARNjAbgBuCS5B8A0xzfBN9E4SvIAARNjAdgSE5BHkSqYUZEtoDSnPKE80RIv8gMBE2MB2DQ6uDexT9c0R9E0R8gEzwnJCdM0UtBWWtdWYtFWYtE0YtgSJPQFAg0m8AYAEBGQFop52BARlwiRCKANsES4dchV2CQop0uhS9ckNtEkNtckPtEkPsBkx2vBa9BXXPADABEZ9AABEV4B4BAUlwuRC9cQItEQIqAx1BAl2B4foAiZa5AElAvYExeXO5E71xMj0RMjoESnTaFN0xMyiETYDxOQS9IPINgQFJcLkQukJKgkryepJ7g0vzy5PMhkz2nJadgxN7casRq4S9MxSPQDASNKAZAL9AABEUsB4BMX9ycAITLQIDHXDR7RDR7XIDHQIDH61w0e1w0e0Q0e+nMjAAAAlxdKPAOuSSZKJwXKFAlKPAPKJwVKMAnKLAdKPAPKPAVLBQdOKQdyCwEAAHIMAQAAcg0BAABydAEAAHLzAAAAcl4BAAByLAIAAHLwAQAAchkAAAByFwAAAHIlAgAAciUCAABsAgAAcxQAAACEANkETPICDAU28hwBBRzzBhQFGHIZAAAAciUCAABjAAAAAAAAAAAAAAAABAAAAAAAAADzZAAAAJcAZQBaAWQAWgJkAVoDZBFkA2QDZAScAmQFhANaBGQGhABaBWQSZAeEAVoGZAiEAFoHZAmEAFoIZAqEAFoJZAuEAFoKZAyEAFoLZA2EAFoMZA6EAFoNZA+EAFoOZBCEAFoPeQIpE9oOQXBwbGljYXRpb25BUEl6l09uZSBzdHJpY3RseSBzZXF1ZW5jZWQgY29ubmVjdGlvbiwgb25lIHNlbGVjdGVkIHNvdXJjZSBhbmQgb25lIGdyYW50LgogICAgRGV2aWNlIHJlZmVyZW5jZXMsIHN0cmVhbXMgYW5kIHBlcm1pc3Npb24gc3RhdGUgbmV2ZXIgY3Jvc3MgY29ubmVjdGlvbnMuCiAgICBORqkCchEAAAByEgAAAGMFAAAAAAAAAAIAAAAEAAAAAwAAAPO+AAAAlwB0AQAAAAAAAAAAfAF8AqsCAAAAAAAAfABfAQAAAAAAAAAAfAN8AF8CAAAAAAAAAAB8BHwAXwMAAAAAAAAAAHwGcgt0CQAAAAAAAAAAfAKrAQAAAAAAAG4BZAB8AF8FAAAAAAAAAAB8BXwAXwYAAAAAAAAAAGQBfABfBwAAAAAAAAAAZAJ8AF8IAAAAAAAAAABkAHwAXwkAAAAAAAAAAGQDfABfCgAAAAAAAAAAZAB8AF8LAAAAAAAAAAB5ACkETkZyGwEAAHJ5AQAAKQxydwEAANoEaG9zdHKJAQAAcvUAAAByEAIAANoGc2hhcmVkchEAAADaCm5lZ290aWF0ZWRyOgEAAHI3AQAAckMBAADaDHN1YnNjcmlwdGlvbikHcvIAAAByEwEAAHIcAQAAcokBAABy9QAAAHIRAAAAchIAAABzBwAAACAgICAgICByFwAAAHLzAAAAehdBcHBsaWNhdGlvbkFQSS5fX2luaXRfX5oCAABzWAAAAIAA3BIdmGSgM9MSJ4gEjAnYFBqIBIwL2BUciASMDNknLZRKmHOUT7A0iASMC9gVHIgEjAzYGB2IBIwP2BETiASMCNgTF4gEjArYFCSIBIwL2BoeiATVCBlyGQAAAGMBAAAAAAAAAAAAAAACAAAAAwAAAPOEAAAAlwB8AGoAAAAAAAAAAAAAAAAAAAAAAAAAchp8AGoAAAAAAAAAAAAAAAAAAAAAAAAAagMAAAAAAAAAAAAAAAAAAAAAAACrAAAAAAAAAAEAfABqBAAAAAAAAAAAAAAAAAAAAAAAAGoHAAAAAAAAAAAAAAAAAAAAAAAAqwAAAAAAAAABAHkAcsoAAAApBHJLAgAAcksBAABySgIAAHJeAQAAcvEAAABzAQAAACByFwAAAHJeAQAAehRBcHBsaWNhdGlvbkFQSS5jbG9zZaYCAABzJgAAAIAA2AsPjzuKO5B0l3uRe9cXKNEXKNQXKtgIDI8JiQmPD4kP1QgZchkAAABjAgAAAAAAAAAAAAAAAwAAAAMAAADzsAAAAJcAfABqAAAAAAAAAAAAAAAAAAAAAAAAAHIafABqAAAAAAAAAAAAAAAAAAAAAAAAAGoDAAAAAAAAAAAAAAAAAAAAAAAAqwAAAAAAAAABAGQAeAF8AF8CAAAAAAAAAAB8AF8DAAAAAAAAAAB8AXwAXwQAAAAAAAAAAHwAagoAAAAAAAAAAAAAAAAAAAAAAABqDQAAAAAAAAAAAAAAAAAAAAAAAGQBqwEAAAAAAAABAHkCKQNOcpABAABUKQdySwIAAHIXAgAAcjcBAAByTQIAAHJDAQAAckoCAAByUAEAACkCcvIAAAByQwEAAHMCAAAAICByFwAAAHKQAQAAehVBcHBsaWNhdGlvbkFQSS5yZXZva2WqAgAAc0MAAACAANgLD487ijuQdJd7kXvXFyfRFyfUFynYJSnQCCmIBIwKkDTUEyTYFBqIBIwL2AgMjwmJCdcIGdEIGZgo1Agj2A8TchkAAABjAgAAAAAAAAAAAAAABAAAAAMAAADzhAAAAJcAdAEAAAAAAAAAAHwAagIAAAAAAAAAAAAAAAAAAAAAAABkAasCAAAAAAAAAQB8AXwAagIAAAAAAAAAAAAAAAAAAAAAAABrNwAAcht8AGoFAAAAAAAAAAAAAAAAAAAAAAAAqwAAAAAAAAABAHQHAAAAAAAAAABkAqsBAAAAAAAAggF5ACkDTnJ5AQAAcnwBAAApBHKgAQAAcjoBAABykAEAAHKVAQAAchwCAABzAgAAACAgchcAAAByMwIAAHoXQXBwbGljYXRpb25BUEkuaWRlbnRpdHmxAgAAczYAAACAANwIDYhkj2iJaNAXJ9QIKNgLDpAElwiRCIo92AwQj0uJS4xN3BIX0Bgr0xIs0Aws8AUADBlyGQAAAGMBAAAAAAAAAAAAAAAEAAAAAwAAAPPkAAAAlwB0AQAAAAAAAAAAfABqAgAAAAAAAAAAAAAAAAAAAAAAAGQAdQF8AGoEAAAAAAAAAAAAAAAAAAAAAAAAqwIAAAAAAAABAHQHAAAAAAAAAABqCAAAAAAAAAAAAAAAAAAAAAAAAKsAAAAAAAAAfABqAgAAAAAAAAAAAAAAAAAAAAAAAGQBGQAAAGtcAAByHHwAagsAAAAAAAAAAAAAAAAAAAAAAABkAqsBAAAAAAAAAQB0DQAAAAAAAAAAZAKrAQAAAAAAAIIBfABqAgAAAAAAAAAAAAAAAAAAAAAAAGQDGQAAAFMAKQRO2gV1bnRpbHJ7AQAA2gVzY29wZSkHcqABAAByNwEAAHJDAQAAcjQBAAByNQEAAHKQAQAAcpUBAABy8QAAAHMBAAAAIHIXAAAAclMCAAB6FEFwcGxpY2F0aW9uQVBJLnNjb3BltwIAAHNXAAAAgADcCA2IZI9qiWqgBNAOJKBUp1uhW9QIMdwLD48+iT7TCxuYVJ9amVqoB9EdMNILMNgMEI9LiUuYCdQMItwSF5gJ0xIi0Awi2A8Tj3qJepgn0Q8i0AgichkAAABjAQAAAAAAAAAAAAAABQAAAAMAAADzhgAAAJcAfABqAQAAAAAAAAAAAAAAAAAAAAAAAKsAAAAAAAAAfQF0AwAAAAAAAAAAagQAAAAAAAAAAAAAAAAAAAAAAABkAasBAAAAAAAAfABfAwAAAAAAAAAAdAkAAAAAAAAAAHwAagYAAAAAAAAAAAAAAAAAAAAAAAB8AWQCrAOrAwAAAAAAAFMAKQROcrMAAADaBmxhdGVzdCkDck0CAAByUwIAANoGcG9saWN5KQVyUwIAAHJNAQAAck4BAAByTQIAAHJMAQAAKQJy8gAAAHJTAgAAcwIAAAAgIHIXAAAAcpEBAAB6FEFwcGxpY2F0aW9uQVBJLmJlZ2luvgIAAHM1AAAAgADYDhKPaolqi2yIBdwaIdcaK9EaK6hC0xoviATUCBncDxOgFNchMtEhMrgVwGjUD0/QCE9yGQAAAGMCAAAAAAAAAAAAAAAGAAAAAwAAAPNCBAAAlwB8AGoAAAAAAAAAAAAAAAAAAAAAAAAAagIAAAAAAAAAAAAAAAAAAAAAAAB8AGoAAAAAAAAAAAAAAAAAAAAAAAAAagQAAAAAAAAAAAAAAAAAAAAAAAB9A30CfAJqBgAAAAAAAAAAAAAAAAAAAAAAAH0EdAkAAAAAAAAAAHwAagoAAAAAAAAAAAAAAAAAAAAAAAB4AXJzAQB8AGoMAAAAAAAAAAAAAAAAAAAAAAAADAB4AXJkAQBkAXwAagoAAAAAAAAAAAAAAAAAAAAAAABqDgAAAAAAAAAAAAAAAAAAAAAAAHYAeAFySgEAZAJ8AGoKAAAAAAAAAAAAAAAAAAAAAAAAag4AAAAAAAAAAAAAAAAAAAAAAAB2AHgBcjABAHwEahAAAAAAAAAAAAAAAAAAAAAAAAB4AXIiAQB8BGoTAAAAAAAAAAAAAAAAAAAAAAAAqwAAAAAAAAB4AXIQAQB8BGoVAAAAAAAAAAAAAAAAAAAAAAAAqwAAAAAAAABkA6sCAAAAAAAAAQB0CQAAAAAAAAAAfAFqFwAAAAAAAAAAAAAAAAAAAAAAAGQEqwEAAAAAAAB4AXIpAQB8AWoXAAAAAAAAAAAAAAAAAAAAAAAAZAWrAQAAAAAAAGQGaygAAHgBchMBAHwBahcAAAAAAAAAAAAAAAAAAAAAAABkB6sBAAAAAAAAZAh1AGQJqwIAAAAAAAABAHQJAAAAAAAAAAB8AWoXAAAAAAAAAAAAAAAAAAAAAAAAZAqrAQAAAAAAAGQLdQBkDKsCAAAAAAAAAQB8AmoYAAAAAAAAAAAAAAAAAAAAAAAANQABAHQJAAAAAAAAAAB8A3wCahoAAAAAAAAAAAAAAAAAAAAAAAB2AHgBcn8BAHwDahwAAAAAAAAAAAAAAAAAAAAAAAB8AGoKAAAAAAAAAAAAAAAAAAAAAAAAah4AAAAAAAAAAAAAAAAAAAAAAABrKAAAeAFyWgEAZA18A2oOAAAAAAAAAAAAAAAAAAAAAAAAdgB4AXJKAQB8A2ogAAAAAAAAAAAAAAAAAAAAAAAAaiMAAAAAAAAAAAAAAAAAAAAAAABkDqsBAAAAAAAAeAFyLQEAfANqIAAAAAAAAAAAAAAAAAAAAAAAAHwAagAAAAAAAAAAAAAAAAAAAAAAAABqJAAAAAAAAAAAAAAAAAAAAAAAAGogAAAAAAAAAAAAAAAAAAAAAAAAaygAAGQPqwIAAAAAAAABAHwCaiYAAAAAAAAAAAAAAAAAAAAAAABqFwAAAAAAAAAAAAAAAAAAAAAAAHwDaiAAAAAAAAAAAAAAAAAAAAAAAACrAQAAAAAAAH0FdAkAAAAAAAAAAHwFZAB1AWQJqwIAAAAAAAABAHQpAAAAAAAAAAB8BXwBqwIAAAAAAABjAmQAZABkAKsCAAAAAAAAAQBTACMAMQBzAXcCAQBZAAEAAQB5AHgDWQB3ASkQTnIAAQAAcrQBAAByeQEAAHLyAQAAcvMBAABy9AEAAHL1AQAARnJ+AQAAcvYBAABUcoABAABycAEAAHIoAQAAcnwBAAApFXJKAgAAchwBAAByHwEAAHIpAQAAcqABAABy9QAAAHIRAAAAcgUBAABy7wAAAHL7AAAAcv0AAAByNgEAAHIqAQAA2ghzZXNzaW9uc3J7AAAAcjoBAAByOAEAAHItAQAAch4BAAByKwEAAHIOAgAAKQZy8gAAAHJAAQAAchwBAAByFQIAAHIpAQAAcgkCAABzBgAAACAgICAgIHIXAAAA2hBwaHlzaWNhbF9iaW5kaW5neh9BcHBsaWNhdGlvbkFQSS5waHlzaWNhbF9iaW5kaW5nwwIAAHO6AQAAgADYFhqXaZFpl22RbaBUp1mhWdclNtElNohWiAPYERSXGpEaiAbcCA2IZI9siWzyAAIPO6A0pzyhPNAfL/IAAg87sE3AVMdcwVzXRVjRRVjQNFjyAAIPO9gSIKBEp0yhTNckN9EkN9ASN/IDAg872DxC1zxM0TxM8gMCDzvgEhiXLpEu0xIi8gUCDzvgJy3XJzjRJzjTJzrQPEz0BQIJTgH0BgAJDohlj2mJaZgL0w4k8gABDzCoFa8ZqRmwPNMpQMBF0SlJ8gABDzDYEheXKZEpmEnTEiaoJdASL7Ae9AMBCUEB5AgNiGWPaYlp0Bgr0w4ssATQDjTQNkjUCEnYDRCPWItY3AwRkCaYQ59MmUzQEijyAAITPKhWr1upW7hEv0y5TNc8TNE8TNEtTPIAAhM82BIbmHaffZl90BIs8gMCEzzYMTe3HbEd1zFJ0TFJyCbTMVHyAwITPOASGJctkS2gNKc5oTnXIzTRIzTXIzvRIzvREjvQPVD0BQINUgHwBgAXGpdrkWuXb5FvoGanbaFt0xY0iEfcDBGQJ6AU0BIloH7UDDbcEyKgN6g10xMx9w0ADhaPWIpY+nMNAAAAxDNDGEgVA8gVBUgeB2MCAAAAAAAAAAAAAAAJAAAAAwAAAPPuCgAAhxOXAHwAagEAAAAAAAAAAAAAAAAAAAAAAABkAasBAAAAAAAAAQB0AwAAAAAAAAAAfAFqBQAAAAAAAAAAAAAAAAAAAAAAAGQCqwEAAAAAAABkA3UAZAGrAgAAAAAAAAEAfAFqBQAAAAAAAAAAAAAAAAAAAAAAAGQEZAWrAgAAAAAAAH0CdAMAAAAAAAAAAHQHAAAAAAAAAAB8AqsBAAAAAAAAdAgAAAAAAAAAAHUAeAFyEAEAZAZ8AmMCeAJrGgAAeAFyBQEAZAVrGgAAbgJjAgEAqwEAAAAAAAABAHwBagUAAAAAAAAAAAAAAAAAAAAAAABkB6sBAAAAAAAAZAhnAWsoAAB4AXIUAQB8AWoFAAAAAAAAAAAAAAAAAAAAAAAAZAmrAQAAAAAAAGQKaygAAH0DfAFqBQAAAAAAAAAAAAAAAAAAAAAAAGQHqwEAAAAAAABkC2cBaygAAHgBchQBAHwBagUAAAAAAAAAAAAAAAAAAAAAAABkCasBAAAAAAAAZAxrKAAAfQR0AwAAAAAAAAAAfAN4AXMCAQB8BGQBqwIAAAAAAAABAHwBZAcZAAAAZA0ZAAAAfQV8AGoKAAAAAAAAAAAAAAAAAAAAAAAAciJ0AwAAAAAAAAAAfAV8AGoKAAAAAAAAAAAAAAAAAAAAAAAAagwAAAAAAAAAAAAAAAAAAAAAAAB2AGQBqwIAAAAAAAABAHwAag4AAAAAAAAAAAAAAAAAAAAAAAByGnwAag4AAAAAAAAAAAAAAAAAAAAAAABqEQAAAAAAAAAAAAAAAAAAAAAAAKsAAAAAAAAAbhp8AGoSAAAAAAAAAAAAAAAAAAAAAAAAahUAAAAAAAAAAAAAAAAAAAAAAABkDqsBAAAAAAAAfQZ0AwAAAAAAAAAAfAZqBQAAAAAAAAAAAAAAAAAAAAAAAGQPqwEAAAAAAABkEKsCAAAAAAAAAQBkAH0HfANyVXQDAAAAAAAAAABoAGQRowFqFwAAAAAAAAAAAAAAAAAAAAAAAHwBqwEAAAAAAAAMAKsBAAAAAAAAAQB0AwAAAAAAAAAAfAZqBQAAAAAAAAAAAAAAAAAAAAAAAGQSqwEAAAAAAABkE6sCAAAAAAAAAQB0AwAAAAAAAAAAfAZqBQAAAAAAAAAAAAAAAAAAAAAAAGQUqwEAAAAAAABkFasCAAAAAAAAAQCQAW5OZA1kFmwMbQ19CG0OfQltD30KbRB9CwEAfABqDgAAAAAAAAAAAAAAAAAAAAAAAHIBbkN8BmoFAAAAAAAAAAAAAAAAAAAAAAAAZBerAQAAAAAAAGQYaygAAHISfABqIwAAAAAAAAAAAAAAAAAAAAAAAHwGqwEAAAAAAAB9B24ddAMAAAAAAAAAAHwGagUAAAAAAAAAAAAAAAAAAAAAAABkF6sBAAAAAAAAZBl2AGQaqwIAAAAAAAABAHQDAAAAAAAAAAB8AWoFAAAAAAAAAAAAAAAAAAAAAAAAZBurAQAAAAAAAGQcaygAAGQdqwIAAAAAAAABAHwBagUAAAAAAAAAAAAAAAAAAAAAAABkHqsBAAAAAAAAfQx0AwAAAAAAAAAAdAcAAAAAAAAAAHwMqwEAAAAAAAB0JAAAAAAAAAAAdQB4AXItAQBkBnQnAAAAAAAAAAB8DKsBAAAAAAAAYwJ4AmsaAAB4AXIFAQBkH2saAABuAmMCAQB4AXISAQB0KQAAAAAAAAAAZCCEAHwMRACrAAAAAAAAAKsBAAAAAAAAqwEAAAAAAAABAHQDAAAAAAAAAAB8CXwMdgB4AXJKAQB0JwAAAAAAAAAAdCsAAAAAAAAAAHwMqwEAAAAAAACrAQAAAAAAAHQnAAAAAAAAAAB8DKsBAAAAAAAAaygAAHgBcigBAHQrAAAAAAAAAAB8DKsBAAAAAAAAfAhqLQAAAAAAAAAAAAAAAAAAAAAAAKsAAAAAAAAAaxoAAHgBcgoBAHwLfAx2AXgBcwQBAHwKfAx2AGQaqwIAAAAAAAABAHwBagUAAAAAAAAAAAAAAAAAAAAAAABkIWQiqwIAAAAAAAB9DXQDAAAAAAAAAAB8DWQjdgBkHasCAAAAAAAAAQB8AGoKAAAAAAAAAAAAAAAAAAAAAAAAcot8A3ICZCRuE2QlZCZqLwAAAAAAAAAAAAAAAAAAAAAAAH8MqwEAAAAAAAB6AAAAfQ58B3JQfwlkJ38KZCh/C2QpaQOKE2QqfABqEgAAAAAAAAAAAAAAAAAAAAAAAGowAAAAAAAAAAAAAAAAAAAAAAAAajIAAAAAAAAAAAAAAAAAAAAAAABkK2QAGgCbAGQsfAdkLRkAAACbAGQunQVkL2ovAAAAAAAAAAAAAAAAAAAAAAAAiBNmAWQwhAh/DEQAqwAAAAAAAACrAQAAAAAAAHoAAAB9DnwAagoAAAAAAAAAAAAAAAAAAAAAAABqNQAAAAAAAAAAAAAAAAAAAAAAAGQxfAKbAGQyfA6bAJ0EqwEAAAAAAAABAHQ3AAAAAAAAAABqOAAAAAAAAAAAAAAAAAAAAAAAAKsAAAAAAAAAfQ98A3I0dAMAAAAAAAAAAHwAahIAAAAAAAAAAAAAAAAAAAAAAABqFQAAAAAAAAAAAAAAAAAAAAAAAGQzfABqOgAAAAAAAAAAAAAAAAAAAAAAAKsCAAAAAAAAZAN1AGQVqwIAAAAAAAABAJABblZ8AGoOAAAAAAAAAAAAAAAAAAAAAAAAch98AGoOAAAAAAAAAAAAAAAAAAAAAAAAaj0AAAAAAAAAAAAAAAAAAAAAAAB/DHwCfw2rAwAAAAAAAAEAkAFuK3wHcu18AGoSAAAAAAAAAAAAAAAAAAAAAAAAaj4AAAAAAAAAAAAAAAAAAAAAAAB8AGoSAAAAAAAAAAAAAAAAAAAAAAAAajAAAAAAAAAAAAAAAAAAAAAAAAB9EX0QdAMAAAAAAAAAAHwHfABqIwAAAAAAAAAAAAAAAAAAAAAAAHwAahIAAAAAAAAAAAAAAAAAAAAAAABqFQAAAAAAAAAAAAAAAAAAAAAAAGQOqwEAAAAAAACrAQAAAAAAAGsoAABkE6sCAAAAAAAAAQB8EGpAAAAAAAAAAAAAAAAAAAAAAAAANQABAHwQakIAAAAAAAAAAAAAAAAAAAAAAABqBQAAAAAAAAAAAAAAAAAAAAAAAHwRajIAAAAAAAAAAAAAAAAAAAAAAACrAQAAAAAAAH0SdAMAAAAAAAAAAHwSeAFyGwEAfBJqRAAAAAAAAAAAAAAAAAAAAAAAAGpGAAAAAAAAAAAAAAAAAAAAAAAAfAdkDRkAAAB1AGQQqwIAAAAAAAABAHwQakkAAAAAAAAAAAAAAAAAAAAAAAB8EasBAAAAAAAAAQB0SwAAAAAAAAAAfBJ8EX8MfAJ/DXwHqwYAAAAAAAB8EV8mAAAAAAAAAABkAGQAZACrAgAAAAAAAAEAbjx8AGoSAAAAAAAAAAAAAAAAAAAAAAAAaj4AAAAAAAAAAAAAAAAAAAAAAABqTwAAAAAAAAAAAAAAAAAAAAAAAHwAahIAAAAAAAAAAAAAAAAAAAAAAABqMAAAAAAAAAAAAAAAAAAAAAAAAH8MfAJ/DasEAAAAAAAAAQB0UQAAAAAAAAAAfAV8D3wCegAAAHwHrDSrAwAAAAAAAHwAXykAAAAAAAAAAHwAalUAAAAAAAAAAAAAAAAAAAAAAACrAAAAAAAAAAEAeQMjADEAcwF3AgEAWQABAAEAjDB4A1kAdwEpNU5yeQEAANoHY29uc2VudFTaC3R0bF9zZWNvbmRz6YQDAAByJwAAAHIFAQAAcrMBAADaB3B1cnBvc2XaBHBsYXlytAEAAHIwAgAAcgIAAAByjQEAAHLyAQAAcn4BAAA+AwAAAHJaAQAAcnABAADaDm1ldHJpY192ZXJzaW9ucvYBAABygAEAAHIfAgAAcn8BAAApBNoIUkVHSVNUUlnaB1FVQUxJVFnaBEJBTkTaBkNIQU5HRXLzAQAAcvQBAAByIgIAAHKEAQAAcmACAAByeAEAAHKBAQAAcnABAAByJQAAAGMBAAAAAAAAAAAAAAAEAAAAMwAAAPM+AAAASwABAJcAfABdFQAAfQF0AQAAAAAAAAAAfAGrAQAAAAAAAHQCAAAAAAAAAAB1AJYBlwEBAIwXBAB5AK0DdwFyygAAAKkCct4AAABytwAAAKkC2gIuMHLKAQAAcwIAAAAgIHIXAAAA2gk8Z2VuZXhwcj56K0FwcGxpY2F0aW9uQVBJLmF1dGhvcml6ZS48bG9jYWxzPi48Z2VuZXhwcj7wAgAAcx0AAADoAPiAANBEZNFdY9BYWcRUyCHDV9RQU8Re0V1j+fMEAAAAghsdAXJaAQAA2gFBKQJyawIAANoBQnUSAAAA5pys5bGA5o6n5Yi25LqL5Lu2dQ0AAADlj43ppojmjIfmoIcgegIsIHUMAAAA5L+h5Y+35Yid562bdRAAAADnm7jlr7kgzrEg5Yqf546HdRIAAADmnKzmrKHln7rnur/lgY/lt651DQAAAOecn+WunuWktOeOryByWQEAAHUcAAAA77yM6K+35qC45a+56aaW6YCa6YGT54K55L2NIHIkAAAAdQwAAADvvIzku4Xmj5Dkvpv1AwAAAOOAgWMBAAAAAAAAAAAAAAADAAAAMwAAAPMoAAAAlQFLAAEAlwB8AF0JAAB9AYkCfAEZAAAAlgGXAQEAjAsEAHkArQN3AXLKAAAAcvABAAApA3JoAgAAcqMAAAByBwIAAHMDAAAAICCAchcAAAByaQIAAHorQXBwbGljYXRpb25BUEkuYXV0aG9yaXplLjxsb2NhbHM+LjxnZW5leHByPvkCAABzOAAAAPjoAPiAAPAAAEYCYALxAABZAl8C8AAAVAJVAvAAAEcCTALwAABNAk4C9QAARwJPAvEAAFkCXwL5cwQAAACDDxIBdQQAAADlnKggdRwAAAAg56eS5YaF6K+75Y+W5omA6YCJ6K6+5aSH55qEcm0BAAApA3JTAgAAclICAAByKAIAACkrcpABAAByoAEAAHI2AQAAct4AAABy3wAAAHL1AAAAcgUBAABySwIAAHKNAQAAckoCAAByUAEAANoMaW50ZXJzZWN0aW9ucjICAAByYQIAAHJiAgAAcmMCAAByZAIAAHJZAgAAcowBAAByWwAAANoDYWxscr4BAADaBGtleXPaBGpvaW5yHwEAAHI4AQAAcvwAAAByNAEAAHI1AQAAcjoBAAByKQIAAHIcAQAAcioBAAByKwEAAHIuAQAAci8BAADaC2Ryb3BfcmVhZGVyciUCAAByEgAAANoRYXV0aG9yaXplX21ldHJpY3NyTAEAAHI3AQAAcpEBAAApFHLyAAAAclEAAAByJwIAAHJvAQAAcnABAAByUwIAAHJAAQAAcigCAAByYQIAAHJiAgAAcmMCAAByZAIAAHImAgAAcloBAAByWwEAAHIpAgAAchwBAAByFQIAAHIJAgAAcgcCAABzFAAAACAgICAgICAgICAgICAgICAgICBAchcAAADaCWF1dGhvcml6ZXoYQXBwbGljYXRpb25BUEkuYXV0aG9yaXpl1AIAAHOeBAAA+IAA2AgMjwuJC9AUJNQIJdwIDYhhj2WJZZBJ0w4eoCTQDibQJzfUCDjYDA2PRYlFkC2gA9MMJIgD3AgNjGSQM4tpnDPQDh7SDi6gMaBjpjuoM6Q71Agv2BARlwWRBZBokw+gLtAhMdEQMdIQTrBht2WxZbhJ0zZGyAbRNk6IB9gQEZcFkQWQaJMPoC7QITHREDHSEFKwYbdlsWW4SdM2RsgK0TZSiAfcCA2IZ9IOIJgX0CEx1Agy2A4PkAiJa5ghiW6IBdgLD488ijzcDBGQJZg0nzyZPNcbLtEbLtASLtAvP9QMQNgmKqdromuIZI9riWvXDiDRDiDUDiKwdLd5sXnXN0jRN0jIGNM3UogF3AgNiGWPaYlpmAvTDiSgXtQINNgQFIgH2QsS3AwR0hY61xZH0RZHyAHTFkrQEkrUDEvcDBGQJZcpkSnQHC/TEjDQMUPUDETcDBGQJZcpkSmYR9MSJNAlO9YMPOcMRNMMRNgPE497invYEBTYERaXGZEZmDzTESioRdIRMdgYHNcYLdEYLahl0xg0kQfkEBWQZZdpkWmgDNMWLdAxRdAWRcBt1BBU3AwRkCGXJZEl0Bgo0xIpqDXREjCwHtQMQNgTFJc1kTWYGdMTI4hG3AwRlCSQdpMspCTQEibSEmSoMaxjsCara9YrPLgx1Cs80hJkxBPRRGTRXWPTRGTTQWTUDGXcDBGQJ5hW0BIj8gABEz+sA6xDsAarS9MoOLwjuGa7K9EoRfIAARM/zCPIZssr0Fdf11dk0Vdk01dm0Upm8gABEz/YFx2gVtAXK9IXPah0sHaofrh99AMBDU4B4BITlyWRJZgHoAPTEiSIRdwMEZAlmDnQEiSgXtQMNNgLD488ijzZKjHREiawf8B0x3nBedBRV9NHWNE3WIhF2Q8W2BcemH6odNA0RsgG0E9j0BZkkAXYGCWgZKdpoWnXJjfRJjfXJj7RJj64crhz0CZD0CVE0ERg0GFo0Glq0WFr0GBs0Gx40BZ58AAAfAFBAvcAAHwBRgLxAAB8AUYC8wAARgJgAvEAAFkCXwLzAABGAmAC8wAAfAFgAvEAABdgApAF2AwQj0yJTNcMINEMIKA0qAOgddAsSMgVyAfQIVDUDFHcDhKPbolu0w4eiAXZCxLcDBGQJJcpkSnXEiPREiOgR6hEr0ipSNMSNbgU0BI90D5U1gxV2A0Rj1uKW9gMEI9LiUvXDB3RDB2YZqBTqBXWDC/ZDRTYFxuXeZF5l32RfaBUp1mhWdclNtElNpAGiEPcDBGQJ5hU1x0y0R0ysDS3ObE51zNE0TNEwFjTM07THU/REk/QUWPUDGTYERSXGJMY2BgbnwuZC58PmQ+oBq8NqQ3TGDaQB9wQFZBn0hZDoCenK6Er1yI10SI1uBfAEbka0CJDwF7UEFTYEBOXD5EPoAbUECfcHi2oZ7BmuFbAQ8gFyGfTHlaQBpQN9wkAEhqQGPAMAA0Rj0mJSY9NiU3XDCvRDCuoRK9JqUnXLD3RLD24ZsBTyBXUDE/cExeYZaglsAOpKbhH1BNEiASMCtgIDI8KiQqMDNgPE/cTABIakBj6cw0AAADSCkE1VSsD1SsFVTQHYwEAAAAAAAAAAAAAAAkAAAADAAAA88YGAACXAHwAagEAAAAAAAAAAAAAAAAAAAAAAACrAAAAAAAAAGQBaygAAJABchZ8AGoCAAAAAAAAAAAAAAAAAAAAAAAAagQAAAAAAAAAAAAAAAAAAAAAAABqBgAAAAAAAAAAAAAAAAAAAAAAAH0BfAFyOXQJAAAAAAAAAABqCgAAAAAAAAAAAAAAAAAAAAAAAKsAAAAAAAAAfAFkAhkAAAB6CgAAZAJrRAAAchx8AGoNAAAAAAAAAAAAAAAAAAAAAAAAZAOrAQAAAAAAAAEAdA8AAAAAAAAAAGQDqwEAAAAAAACCAXwAagIAAAAAAAAAAAAAAAAAAAAAAABqEQAAAAAAAAAAAAAAAAAAAAAAAGQEfABqEgAAAAAAAAAAAAAAAAAAAAAAAKsCAAAAAAAAfQJ8AnNyfABqAgAAAAAAAAAAAAAAAAAAAAAAAGoRAAAAAAAAAAAAAAAAAAAAAAAAZAWrAQAAAAAAAH0DfANqFQAAAAAAAAAAAAAAAAAAAAAAAGQGqwEAAAAAAABzAmQHbid8A2oVAAAAAAAAAAAAAAAAAAAAAAAAZAirAQAAAAAAAHMCZAluFHwDahUAAAAAAAAAAAAAAAAAAAAAAABkCqsBAAAAAAAAcwJkC24BZAx9BHwAag0AAAAAAAAAAAAAAAAAAAAAAAB8BKsBAAAAAAAAAQB0DwAAAAAAAAAAfASrAQAAAAAAAIIBfAJqFwAAAAAAAAAAAAAAAAAAAAAAAGQAfAJkDRkAAABkDnYBZA9kEKwRqwQAAAAAAAABAHwCZBIZAAAAfQWQAW63fABqBgAAAAAAAAAAAAAAAAAAAAAAAGoVAAAAAAAAAAAAAAAAAAAAAAAAZBOrAQAAAAAAAH0GfAZyN3QZAAAAAAAAAAB8BnwAahsAAAAAAAAAAAAAAAAAAAAAAAB8AGoCAAAAAAAAAAAAAAAAAAAAAAAAahEAAAAAAAAAAAAAAAAAAAAAAABkBasBAAAAAAAAqwEAAAAAAABrKAAAZAmrAgAAAAAAAAEAfABqHAAAAAAAAAAAAAAAAAAAAAAAAHIafABqHAAAAAAAAAAAAAAAAAAAAAAAAGofAAAAAAAAAAAAAAAAAAAAAAAAqwAAAAAAAABuGnwAagIAAAAAAAAAAAAAAAAAAAAAAABqEQAAAAAAAAAAAAAAAAAAAAAAAGQUqwEAAAAAAAB9AnQZAAAAAAAAAAB8AGocAAAAAAAAAAAAAAAAAAAAAAAAeAFzKAEAfAJqFQAAAAAAAAAAAAAAAAAAAAAAAGQVqwEAAAAAAABkFmsoAAB0IQAAAAAAAAAAfAarAQAAAAAAAGsoAAB4AXMGAQB8AmQXGQAAAAwAZBirAgAAAAAAAAEAfAJkFxkAAABzPnwCZBkZAAAAfQR8BGQadgByC3QPAAAAAAAAAABkG6sBAAAAAAAAggF8BGQcdgByAmQMbgd8BGQddgByAmQHbgFkC30HfABqDQAAAAAAAAAAAAAAAAAAAAAAAHwHqwEAAAAAAAABAHQPAAAAAAAAAAB8B6sBAAAAAAAAggF8AGocAAAAAAAAAAAAAAAAAAAAAAAAchZ8AGocAAAAAAAAAAAAAAAAAAAAAAAAaiIAAAAAAAAAAAAAAAAAAAAAAABuH3wAagIAAAAAAAAAAAAAAAAAAAAAAABqBAAAAAAAAAAAAAAAAAAAAAAAAGoiAAAAAAAAAAAAAAAAAAAAAAAAaiQAAAAAAAAAAAAAAAAAAAAAAABqJgAAAAAAAAAAAAAAAAAAAAAAAH0FfAJqFwAAAAAAAAAAAAAAAAAAAAAAAGQeZBBkAGQffAJqKQAAAAAAAAAAAAAAAAAAAAAAAGQgqwEAAAAAAACsIasFAAAAAAAAAQB8AmopAAAAAAAAAAAAAAAAAAAAAAAAZCJkAKsCAAAAAAAAAQB8AmopAAAAAAAAAAAAAAAAAAAAAAAAZCNkAKsCAAAAAAAAAQB8AGoBAAAAAAAAAAAAAAAAAAAAAAAAqwAAAAAAAAABAHQrAAAAAAAAAAB8AmQkGQAAAHQtAAAAAAAAAAB8AGoGAAAAAAAAAAAAAAAAAAAAAAAAZCUZAAAAdAkAAAAAAAAAAGoKAAAAAAAAAAAAAAAAAAAAAAAAqwAAAAAAAAB6CgAAZCZ6BQAAqwEAAAAAAACrAgAAAAAAAHwCZCQ8AAAAdBkAAAAAAAAAAHwCZCQZAAAAZCdrRAAAZAyrAgAAAAAAAAEAfAJqFwAAAAAAAAAAAAAAAAAAAAAAAHwAai4AAAAAAAAAAAAAAAAAAAAAAAB8BawoqwIAAAAAAAABAHwCUwApKU5yswEAAHIkAAAAcnsBAABybgEAAHKNAQAAcvIBAAByfgEAAHL2AQAAcoABAAByHwIAAHJ/AQAAcn0BAAByQAEAACkD2gRpZGxlcjkBAADaB3RyaWdnZXJ6EXJlbGF0aXZlLWFscGhhLXYxcngBAAApBNoKY29uZmlkZW5jZdoHYWJzdGFpbtoGbWV0cmljcmACAADaCGV2ZW50X2lkcigCAAB6CW5ldXJvLzAuMXIEAgAAcvQBAAByGgIAAHJ8AQAAckMBAAApBdoLcmVjYWxpYnJhdGXaFndhaXRpbmdfZm9yX25ld193aW5kb3faCW5ld19ncmFudNoJbm9fd2luZG932ghzdGFydGluZ3KGAQAAKQPaB2V4cGlyZWTaDWRpc2NvbnRpbnVpdHnaCW5vX3NpZ25hbCkC2gZwYXVzZWTaDm5vdF9hdXRob3JpemVkeg9vbW5pLm1ldHJpY3MudjFG2gx2YWxpZF9mb3JfbXMpBXI9AgAAcmACAAByeQIAAHJ6AgAA2gxyZW1haW5pbmdfbXPaB3N1bW1hcnnaBmFjdGlvbnKIAgAAclICAABy/gEAAHICAAAAKQJyTQIAANoIc2VxdWVuY2UpGHJTAgAAckoCAAByHwEAAHI3AQAAcjQBAAByNQEAAHKQAQAAcpUBAAByUAEAAHI6AQAAcjYBAAByQwIAAHKgAQAAclkCAABySwIAAHIsAgAAcgIBAAByEgAAAHI0AgAAcosCAAByQwAAANoDbWluct8AAAByTQIAACkIcvIAAAByNwEAANoDb3V0co0BAAByQwEAANoDc2VxcigCAABylwEAAHMIAAAAICAgICAgICByFwAAANoGc2FtcGxlehVBcHBsaWNhdGlvbkFQSS5zYW1wbGUOAwAAc+ACAACAANgLD486iTqLPJge0wsn2BIWlymRKdcSI9ESI9cSKdESKYhF2Q8UnBSfHpke0xkpqCWwAako0RkysDHSGTTYEBSXC5ELmEnUECbcFhuYSdMWJtAQJtgQFJcJkQnXECHRECGgJ6gkryipKNMQM4hD2RMW2Bcbl3mRedcXKNEXKKgY0xcykAbYLjSvaqlquBvULkWZDtgyOLcqsSrQPVDUMlHRGCrYNjy3arFqwBfUNknRGC7Id/AFABEX8AYAERWXC5ELmEbUECPcFhuYRpNt0BAj2AwPj0qJSqAkqHOwN6l80ENf0C9f2B4xwBXwAwANF/QAAQ1IAeAQE5BKkQ+KQ+AUGJdKkUqXTpFOoDnTFC2IR9kPFtwQFZBnoBTXITbRITawdLd5sXnXN0jRN0jIGNM3UtMhU9EWU9BVZ9QQaNgmKqdromuQBJcLkQvXECDRECDUECKwdLd5sXnXN0jRN0jIG9M3VYhD3AwRkCSXK5Er0hJkoCOnJ6EnqCjTIjOwVdEiOrx0wEe7fdEhTNISZNBUV9BYY9FUZNBQZNBmedQMetgTFpB70hMj2BcamDiRfZAG2BMZ0B1o0RNo3BofoA3TGi7QFC7YISfQK1LRIVKRZ9goLtAyTdEoTZFu0FNp8AMAERXgEBSXC5ELmETUECHcFhuYRJNr0BAh2Ccrp3uie5AUlxuRG9cRI9IRI7gEvwm5Cdc4SdE4Sdc4UNE4UNcQWNEQWNcQYdEQYYhD2AwPj0qJStAeL7h12CImqHXAI8cnwSfILtNCWfADAA0X9AABDVsB4AwPj0eJR5BJmGTUDCPYDA+PR4lHkEiYVNQMItgIDI8KiQqMDNwcH6ADoE7RIDO0Q7gUvxq5GsBH0TlMzFTPXsle001d0Tld0F9j0Thj0zRk0xxliAOITtEIG9wIDYhjkC7RDiGgIdEOI6BH1Ags2AgLjwqJCqAE1yAx0SAxuDOICtQIP9gPEogKchkAAABjAgAAAAAAAAAAAAAABgAAAAMAAADzZgIAAJcAfABqAQAAAAAAAAAAAAAAAAAAAAAAAKsAAAAAAAAAAQB0AwAAAAAAAAAAfABqBAAAAAAAAAAAAAAAAAAAAAAAAHgBcikBAHwBagcAAAAAAAAAAAAAAAAAAAAAAABkAXwAagQAAAAAAAAAAAAAAAAAAAAAAACrAgAAAAAAAHwAagQAAAAAAAAAAAAAAAAAAAAAAABrKAAAZAKrAgAAAAAAAAEAfAFqBwAAAAAAAAAAAAAAAAAAAAAAAGQDZASrAgAAAAAAAH0CfAFqBwAAAAAAAAAAAAAAAAAAAAAAAGQFZAarAgAAAAAAAH0DdAMAAAAAAAAAAHQJAAAAAAAAAAB8AqsBAAAAAAAAdAoAAAAAAAAAAHUAeAFyNQEAZAR8AmMCeAJrGgAAeAFyBQEAZAdrAgAAbgJjAgEAeAFyIwEAdAkAAAAAAAAAAHwDqwEAAAAAAAB0CgAAAAAAAAAAdQB4AXIQAQBkBnwDYwJ4AmsaAAB4AXIFAQBkCGsaAABuAmMCAQCrAQAAAAAAAAEAdA0AAAAAAAAAAGoOAAAAAAAAAAAAAAAAAAAAAAAAqwAAAAAAAAB8A2QJegsAAHoAAAB9BAkAfABqEQAAAAAAAAAAAAAAAAAAAAAAAKsAAAAAAAAAfQV8BWQKGQAAAHwCa0QAAHICfAVTAHQDAAAAAAAAAAB0DQAAAAAAAAAAag4AAAAAAAAAAAAAAAAAAAAAAACrAAAAAAAAAHwEawIAAGQLqwIAAAAAAAABAHQNAAAAAAAAAABqEgAAAAAAAAAAAAAAAAAAAAAAAGQMqwEAAAAAAAABAIxRKQ1Ock0CAAByfAEAANoFYWZ0ZXJyyAEAANoHd2FpdF9tc3ICAAAAbAQAAAAAAAAAAAAAAXL9AQAAcv4BAAByiwIAAHKFAQAAZ3sUrkfhepQ/KQpyUwIAAHKgAQAAck0CAAByNgEAAHLeAAAAct8AAAByNAEAAHI1AQAAco8CAADaBXNsZWVwKQZy8gAAAHJRAAAAcpECAADaBHdhaXTaCGRlYWRsaW5lco0CAABzBgAAACAgICAgIHIXAAAAciwCAAB6E0FwcGxpY2F0aW9uQVBJLnJlYWQ4AwAAc/QAAACAANgIDI8KiQqMDNwIDYhk1w4f0Q4f0g5eoEGnRaFFqC64FNc5StE5StMkS8hU101e0U1e0SRe2A4h9AMBCSPgDg+PZYllkEeYQtMOH4gF2A0Oj1WJVZA5mFHTDR+IBNwIDYxkkDWLa5xT0A4g0g5boFKoFaZfqHWkX9IOW7wUuGS7GsRz0DlK0g5byHHQUlbOfNBYW8x81Ahc3BEVlx6RHtMRIaAkoHShKdERK4gI2A4S2BAUlwuRC5MNiEPYDxKQOol/mHXSDyTYFxqQCtwMEZQkly6RLtMSIqA40RIrqE7UDDvcDBCPSolKkHOMT/ALAA8TchkAAABjAwAAAAAAAAAAAAAADgAAAAMAAADzXhIAAJcAdAEAAAAAAAAAAHQDAAAAAAAAAAB8AXQEAAAAAAAAAACrAgAAAAAAAHgBcggBAHwBdAYAAAAAAAAAAHYAZAGrAgAAAAAAAAEAdAEAAAAAAAAAAHQJAAAAAAAAAAB8AqsBAAAAAAAAdAoAAAAAAAAAAHUAqwEAAAAAAAABAHQGAAAAAAAAAAB8ARkAAAB9A3wAagwAAAAAAAAAAAAAAAAAAAAAAAByKHwAagwAAAAAAAAAAAAAAAAAAAAAAABqDwAAAAAAAAAAAAAAAAAAAAAAAKsAAAAAAAAAAQB0AQAAAAAAAAAAfANkAnYBZAOrAgAAAAAAAAEAfAFkBGsoAABybXQBAAAAAAAAAAB8AGoQAAAAAAAAAAAAAAAAAAAAAAAADAB4AXIPAQB0EwAAAAAAAAAAfAKrAQAAAAAAAGQFaAFrKAAAqwEAAAAAAAABAHwCZAUZAAAAfQR0AQAAAAAAAAAAdAkAAAAAAAAAAHwEqwEAAAAAAAB0FAAAAAAAAAAAdQB4AXIcAQB0FwAAAAAAAAAAZAaEAHwERACrAAAAAAAAAKsBAAAAAAAAeAFyCAEAdBgAAAAAAAAAAHwEdgBkB6sCAAAAAAAAAQBkCHwAXwgAAAAAAAAAAG53dAEAAAAAAAAAAHwAahAAAAAAAAAAAAAAAAAAAAAAAABkB6sCAAAAAAAAAQBkCWgBfQV8A2QKaygAAHIRfAVqGwAAAAAAAAAAAAAAAAAAAAAAAGQLqwEAAAAAAAABAHwDZAxrKAAAchF8BWobAAAAAAAAAAAAAAAAAAAAAAAAZA2rAQAAAAAAAAEAfANkDmsoAAByEXwFah0AAAAAAAAAAAAAAAAAAAAAAABkD6sBAAAAAAAAAQB0AQAAAAAAAAAAfAJqHwAAAAAAAAAAAAAAAAAAAAAAAKsAAAAAAAAAfAVrGgAAqwEAAAAAAAABAHwCaiEAAAAAAAAAAAAAAAAAAAAAAABkCWQQqwIAAAAAAAB9BnQBAAAAAAAAAAB0AwAAAAAAAAAAfAZ0BAAAAAAAAAAAqwIAAAAAAAB4AXIOAQB0IwAAAAAAAAAAfAarAQAAAAAAAGQRaxoAAKsBAAAAAAAAAQB8AGokAAAAAAAAAAAAAAAAAAAAAAAAkAFyd3QBAAAAAAAAAAB8A2QSdgBkA6sCAAAAAAAAAQB8A2QTaygAAHIafABqJAAAAAAAAAAAAAAAAAAAAAAAAGonAAAAAAAAAAAAAAAAAAAAAAAAqwAAAAAAAABTAHwDZBR2AHIafABqJAAAAAAAAAAAAAAAAAAAAAAAAGopAAAAAAAAAAAAAAAAAAAAAAAAqwAAAAAAAABTAHwDZBV2AHKRfABqKwAAAAAAAAAAAAAAAAAAAAAAAGQDqwEAAAAAAAABAGQQfABfFgAAAAAAAAAAfANkFmsoAAByG3wAaiQAAAAAAAAAAAAAAAAAAAAAAABqLwAAAAAAAAAAAAAAAAAAAAAAAHwGqwEAAAAAAABTAHwDZBdrKAAAchp8AGokAAAAAAAAAAAAAAAAAAAAAAAAajEAAAAAAAAAAAAAAAAAAAAAAACrAAAAAAAAAAEAfANkGGsoAAByNHQBAAAAAAAAAAB8BnQyAAAAAAAAAABrKAAAZBmrAgAAAAAAAAEAfABqJAAAAAAAAAAAAAAAAAAAAAAAAGopAAAAAAAAAAAAAAAAAAAAAAAAqwAAAAAAAAABAHwGfABfFgAAAAAAAAAAeQh8A2QaaygAAHJufABqNAAAAAAAAAAAAAAAAAAAAAAAAHNifABqNwAAAAAAAAAAAAAAAAAAAAAAAHwGqwEAAAAAAAABAGQbZBxsHG0dfQdtHn0IbR99CQEAfABqJAAAAAAAAAAAAAAAAAAAAAAAAGpBAAAAAAAAAAAAAAAAAAAAAAAAfAd8CHwJZwNkHWQeqwMAAAAAAAABAHQLAAAAAAAAAABkH3RDAAAAAAAAAABqRAAAAAAAAAAAAAAAAAAAAAAAAKsAAAAAAAAAZB16AAAArCCrAgAAAAAAAHwAXxoAAAAAAAAAAHwDZAprKAAAch90AQAAAAAAAAAAfAJqIQAAAAAAAAAAAAAAAAAAAAAAAGQhqwEAAAAAAABkH2cBaygAAGQDqwIAAAAAAAABAHwAakYAAAAAAAAAAAAAAAAAAAAAAAByOXQBAAAAAAAAAAB8A2QidgFkA6sCAAAAAAAAAQB8A2QWaygAAHIOdAEAAAAAAAAAAHwGZCN2AGQDqwIAAAAAAAABAHwDZBhrKAAAchN0AQAAAAAAAAAAfAZ0SAAAAAAAAAAAaygAAGQZqwIAAAAAAAABAHwDZCRrKAAAcqB8AGpLAAAAAAAAAAAAAAAAAAAAAAAAfABqTAAAAAAAAAAAAAAAAAAAAAAAAKsBAAAAAAAAfQp8AGoMAAAAAAAAAAAAAAAAAAAAAAAAcxh8AGpGAAAAAAAAAAAAAAAAAAAAAAAAcwx8AGokAAAAAAAAAAAAAAAAAAAAAAAAclBkJUQAjwtjAmkAYwJdCAAAfQt8C3wKfAsZAAAAkwKMCgQAfQp9C3wAaiQAAAAAAAAAAAAAAAAAAAAAAAByBnQyAAAAAAAAAABuJ3wAakYAAAAAAAAAAAAAAAAAAAAAAAByBnRIAAAAAAAAAABuFXwAagwAAAAAAAAAAAAAAAAAAAAAAABqLAAAAAAAAAAAAAAAAAAAAAAAAHwKZCY8AAAAdAsAAAAAAAAAAHwKdBgAAAAAAAAAAKwnqwIAAAAAAABTAHwDZChrKAAAcj58AGpMAAAAAAAAAAAAAAAAAAAAAAAAak8AAAAAAAAAAAAAAAAAAAAAAABkKKsBAAAAAAAAfQx0CwAAAAAAAAAAfAx0GAAAAAAAAAAAdFEAAAAAAAAAAHQGAAAAAAAAAACrAQAAAAAAAGQpZCpkK2QIrCyrBwAAAAAAAFMAfANkLWsoAABywmQbZC5sHG0pfQ0BAGQvZDBnAn0OfABqJAAAAAAAAAAAAAAAAAAAAAAAAHNefABqDAAAAAAAAAAAAAAAAAAAAAAAAHJjZB9kMWgCdBMAAAAAAAAAAHwAagwAAAAAAAAAAAAAAAAAAAAAAABqVAAAAAAAAAAAAAAAAAAAAAAAAKsBAAAAAAAAaxoAAHI/fABqTAAAAAAAAAAAAAAAAAAAAAAAAGpWAAAAAAAAAAAAAAAAAAAAAAAAalgAAAAAAAAAAAAAAAAAAAAAAABqWwAAAAAAAAAAAAAAAAAAAAAAAKsAAAAAAAAAchF8DmpdAAAAAAAAAAAAAAAAAAAAAAAAZDKrAQAAAAAAAAEAfA1qXwAAAAAAAAAAAAAAAAAAAAAAAKsAAAAAAAAARACPC48PYwNnAGMCXSEAAFwCAAB9C30PdAsAAAAAAAAAAHwLZDN8D2QbGQAAAHwPZDQZAAAAfA9kNRkAAAB8DmQ2ZCusN6sIAAAAAAAAkQKMIwQAYwN9D30LUwB8A2Q4dgCQAXLnfABqKwAAAAAAAAAAAAAAAAAAAAAAAGQDqwEAAAAAAAABAGQQfABfFgAAAAAAAAAAfANkGGsoAABygXQBAAAAAAAAAAB8AGoMAAAAAAAAAAAAAAAAAAAAAAAADAB4AXMZAQB8BnwAagwAAAAAAAAAAAAAAAAAAAAAAABqLAAAAAAAAAAAAAAAAAAAAAAAAGsoAABkGasCAAAAAAAAAQB0AQAAAAAAAAAAfABqTAAAAAAAAAAAAAAAAAAAAAAAAGpgAAAAAAAAAAAAAAAAAAAAAAAAamIAAAAAAAAAAAAAAAAAAAAAAABkOasCAAAAAAAAAQB8AGpMAAAAAAAAAAAAAAAAAAAAAAAAak8AAAAAAAAAAAAAAAAAAAAAAABkGHwGqwIAAAAAAAB9EHwGfABfFgAAAAAAAAAAfBBTAHwAakwAAAAAAAAAAAAAAAAAAAAAAABqZQAAAAAAAAAAAAAAAAAAAAAAAKsAAAAAAAAAAQB8A2QWaygAAJABcil0AQAAAAAAAAAAfAZ8AGpMAAAAAAAAAAAAAAAAAAAAAAAAamAAAAAAAAAAAAAAAAAAAAAAAABqTwAAAAAAAAAAAAAAAAAAAAAAAGQTqwEAAAAAAAB2AHgBcxYBAHRnAAAAAAAAAABqaAAAAAAAAAAAAAAAAAAAAAAAAGQ6fAarAgAAAAAAAGQBqwIAAAAAAAABAHwAagwAAAAAAAAAAAAAAAAAAAAAAAByj3wGamsAAAAAAAAAAAAAAAAAAAAAAABkO6sBAAAAAAAAcn58AGpMAAAAAAAAAAAAAAAAAAAAAAAAalYAAAAAAAAAAAAAAAAAAAAAAABqWAAAAAAAAAAAAAAAAAAAAAAAAH0RdAEAAAAAAAAAAHwRamwAAAAAAAAAAAAAAAAAAAAAAAB4AXIiAQB8EWpbAAAAAAAAAAAAAAAAAAAAAAAAqwAAAAAAAAB4AXIQAQB8EWpvAAAAAAAAAAAAAAAAAAAAAAAAqwAAAAAAAABkA6sCAAAAAAAAAQB8AGoMAAAAAAAAAAAAAAAAAAAAAAAAanEAAAAAAAAAAAAAAAAAAAAAAABkPHwGZD1kABoAegAAAGQ+egAAAKsBAAAAAAAAAQB8AGoMAAAAAAAAAAAAAAAAAAAAAAAAcjl8BmprAAAAAAAAAAAAAAAAAAAAAAAAZDurAQAAAAAAAHMofABqDAAAAAAAAAAAAAAAAAAAAAAAAGpxAAAAAAAAAAAAAAAAAAAAAAAAZD9kQGRBZEJkI5wDfAYZAAAAegAAAGRDegAAAKsBAAAAAAAAAQB8A2REdgBykHwAajcAAAAAAAAAAAAAAAAAAAAAAAB8BqsBAAAAAAAAAQB8A2QKaygAAHIRfABqcwAAAAAAAAAAAAAAAAAAAAAAAHwCqwEAAAAAAABTAHwDZBprKAAAchB8AGp1AAAAAAAAAAAAAAAAAAAAAAAAqwAAAAAAAABTAHwDZA5rKAAAcj50AQAAAAAAAAAAfABqdgAAAAAAAAAAAAAAAAAAAAAAAHgBch4BAHwCaiEAAAAAAAAAAAAAAAAAAAAAAABkD6sBAAAAAAAAfABqdgAAAAAAAAAAAAAAAAAAAAAAAGsoAABkGasCAAAAAAAAAQBkAHwAXzsAAAAAAAAAAHkIfABqeQAAAAAAAAAAAAAAAAAAAAAAAHwCqwEAAAAAAABTAHwDZEVrKAAAciN8BnIRfABqNwAAAAAAAAAAAAAAAAAAAAAAAHwGqwEAAAAAAAABAHwAaisAAAAAAAAAAAAAAAAAAAAAAACrAAAAAAAAAFMAfANkRnYAciZ8AGpMAAAAAAAAAAAAAAAAAAAAAAAAamAAAAAAAAAAAAAAAAAAAAAAAABqTwAAAAAAAAAAAAAAAAAAAAAAAHwDfAarAgAAAAAAAFMAfABqDAAAAAAAAAAAAAAAAAAAAAAAAHKhfANkR2soAABynHwAakwAAAAAAAAAAAAAAAAAAAAAAABqTwAAAAAAAAAAAAAAAAAAAAAAAGRIqwEAAAAAAAB9EnQBAAAAAAAAAAB8BngBchQBAHwGfBJqIQAAAAAAAAAAAAAAAAAAAAAAAGRJqwEAAAAAAABrKAAAZEqrAgAAAAAAAAEAfBJqIQAAAAAAAAAAAAAAAAAAAAAAAGRLZwCrAgAAAAAAAH0TdAEAAAAAAAAAAHwTeAFyEgEAdBcAAAAAAAAAAGRMhAB8E0QAqwAAAAAAAACrAQAAAAAAAGRKqwIAAAAAAAABAHwAagwAAAAAAAAAAAAAAAAAAAAAAABqcQAAAAAAAAAAAAAAAAAAAAAAAGRNZE5qewAAAAAAAAAAAAAAAAAAAAAAAHwTqwEAAAAAAAB6AAAAqwEAAAAAAAABAHwAakwAAAAAAAAAAAAAAAAAAAAAAABqTwAAAAAAAAAAAAAAAAAAAAAAAHwDfAarAgAAAAAAAH0QfABqDAAAAAAAAAAAAAAAAAAAAAAAAHIpfANkT3YAciVkK3wAakwAAAAAAAAAAAAAAAAAAAAAAABqVgAAAAAAAAAAAAAAAAAAAAAAAGpYAAAAAAAAAAAAAAAAAAAAAAAAXzYAAAAAAAAAAHwAagwAAAAAAAAAAAAAAAAAAAAAAABzDHwAakYAAAAAAAAAAAAAAAAAAAAAAAByInQDAAAAAAAAAAB8EHQKAAAAAAAAAACrAgAAAAAAAHISfBBqfQAAAAAAAAAAAAAAAAAAAAAAAGRQZACrAgAAAAAAAAEAfBBTAGMCAQBjAn0LdwBjAgEAYwN9D30LdwApUU5yhAEAACkCcmwBAAByjwEAAHJ5AQAAcogBAADaCHZlcnNpb25zYwEAAAAAAAAAAAAAAAQAAAAzAAAA8z4AAABLAAEAlwB8AF0VAAB9AXQBAAAAAAAAAAB8AasBAAAAAAAAdAIAAAAAAAAAAHUAlgGXAQEAjBcEAHkArQN3AXLKAAAAcmYCAAByZwIAAHMCAAAAICByFwAAAHJpAgAAeipBcHBsaWNhdGlvbkFQSS5kaXNwYXRjaC48bG9jYWxzPi48Z2VuZXhwcj5RAwAAcxkAAADoAPiAANAwUskYwEG0FLBhsxe8Q7QeyRj5cmoCAABygQEAAFRyOgEAAHJtAQAAKQdyWwIAAHJeAgAAcgUBAAByXAIAAHJaAQAAcnABAAByYAIAAHJuAQAAKQNyTQIAAHKRAgAAcpICAABykgEAAHJNAgAAchsBAADpyAAAACkOcokBAAByjAEAAHKTAQAAco0BAAByGgEAAHJnAQAAcmgBAAByEAAAAHIeAQAAcm0BAABykAEAAHKRAQAAcpIBAABybgEAAHKMAQAAKQJyjQEAAHIaAQAAKQRyZwEAAHJoAQAAch4BAAByEAAAAHJnAQAAcmgBAAByEAAAAHJ8AQAAcpEBAAByAgAAACkDcmICAAByYwIAAHJkAgAAcl0CAAByawIAAHK0AQAAKQJyUwIAAHJSAgAAcgUBAAApA3JsAQAAco8BAAByjgEAACkDcvUBAADaCHZpcnR1YWwy2gZtdXNtZXRyiQEAACkE2gd2ZXJzaW9u2ghwcm90b2NvbHKeAAAAcisBAAByOQEAACkB2gthcGlfdmVyc2lvbnKLAQAA6QAIAAByVQIAAEYpBnKeAgAA2gdtZXRob2Rz2hNyZXF1ZXN0X2xpbWl0X2J5dGVz2g1zdHJlYW1fcG9saWN52gdyYXdfZWVn2hlyZXF1aXJlc19waHlzaWNhbF9jb25zZW50cpMBAAApAXJhAgAAcvUBAAByIwIAAHIAAQAAcvQBAAByeAEAAHInAAAAciQAAABp0AcAACkIckoBAABynAIAANoKZGVmaW5pdGlvbnI+AgAA2gVyYW5nZXI1AgAA2gl3aW5kb3dfbXPaD3ZhbGlkYXRlZF9zdGF0ZSkEchAAAAByHgEAAHJoAQAAcmcBAAByfgEAAHoQYmxlLVswLTlhLWZdezMyfXIoAQAAdSIAAADov57mjqXmnKzmrKHpgInmi6nnmoTnnJ/lrp7lpLTnjq8gclkBAAB1FgAAACDlubbmn6XnnIvpgJrpgZPotKjph491DAAAAOacrOasoeS9v+eUqHUOAAAA6ZqP5py65qih5oufIEF1DgAAAOmaj+acuuaooeaLnyBCdQwAAADlhazlvIDlm57mlL51FQAAAOW5tuafpeeci+mAmumBk+i0qOmHjykEcm4BAABybQEAAHKRAQAAcpIBAABykAEAACkCcowBAAByjwEAAHKOAQAAco0BAADaDW1hcHBpbmdfdG9rZW5ygAEAAHL3AQAAYwEAAAAAAAAAAAAAAAUAAAAzAAAA80gAAABLAAEAlwB8AF0aAAB9AXQBAAAAAAAAAABqAgAAAAAAAAAAAAAAAAAAAAAAAGQAfAGrAgAAAAAAAJYBlwEBAIwcBAB5Aa0DdwEpAnL6AQAATikCcrUAAABytgAAACkCcmgCAABygAAAAHMCAAAAICByFwAAAHJpAgAAeipBcHBsaWNhdGlvbkFQSS5kaXNwYXRjaC48bG9jYWxzPi48Z2VuZXhwcj69AwAAcx0AAADoAPiAANAfUslFwHGkAqcMoQzQLT/AAdcgQslF+XMEAAAAgiAiAXUiAAAA56Gu6K6k5b2T5YmN5aS0546v5L2p5oi054K55L2N5Li6IHJtAgAAKQJyaAEAAHJFAQAAco8BAAApP3KgAQAAcisCAABytwAAANoHTUVUSE9EU3LeAAAAckwBAABy9QAAAHIGAQAAckwCAAByvgEAAHKMAQAAcnACAADaA0FQSXJDAgAA2gNhZGRycQIAAHI2AQAAclsAAABySwIAAHIaAgAAco0BAABykAEAAHI6AQAAch0CAABySwEAAHIUAgAAcjcBAAByMwIAAHIyAgAAcmICAAByYwIAAHJkAgAAcikCAAByNAEAAHI1AQAAchEAAADaB0VYQU1QTEVyiQEAAHJKAgAAclABAADaBnNvcnRlZHJhAgAAcgUBAAByHAEAAHIpAQAAcvsAAAByyQEAAHIsAQAAch4BAAByOAEAAHJfAQAAcrUAAABytgAAAHItAQAAcu8AAABy/QAAAHL8AAAAcnUCAABykQEAAHJNAgAAciwCAABycgIAAHJDAAAAKRRy8gAAANoGbWV0aG9kclEAAAByUgEAAHKXAgAAcgYBAAByOgEAAHJiAgAAcmMCAAByZAIAAHKgAAAAcqMAAADaCHByb2ZpbGVzcmECAAByNQIAAHIMAgAAclQBAAByKQEAAHJAAQAAcvcBAABzFAAAACAgICAgICAgICAgICAgICAgICAgchcAAADaCGRpc3BhdGNoehdBcHBsaWNhdGlvbkFQSS5kaXNwYXRjaEcDAABz4QcAAIAA3AgNjGqYFqQD0w4k0g46qBa0N9ApOrg91AhJ3AgNjGSQMYtnnBSIb9QIHtwLEpA2iT+IAtgLD488ijzYDBCPTIlM1wwe0Qwe1Awg3AwRkCLQHDDQEjDQMUHUDELYCxHQEybSCybcDBGQZJdvkW/QEiXSEj6sI6hhqyawOrAs0So+1Aw/2BUWkHqRXYhI3AwRlCSQeJMupETQEijSEmasU9EwUskY0zBS0y1S0hJm1Fda0F5m0Fdm2BIg9AMBDSLgHCCIRI1P5AwRkCSXL5EvoC7UDDHYExiQJ4hF2A8RkDeKe9gQFZcMkQzQHWzUEG3YDxGQN4p72BAVlwyRDNAdP9QQQNgPEZA1innYEBWXCZEJmC7UECncDBGQIZcmkSaTKJhFkS/UDCLYDA2PRYlFkCWYAotPiAPcCA2MapgTnFPTDiHSDjOkY6gjo2iwA6Ft1Ag02AsPjzuLO9wMEZAi8AABGUsB8AABE0sB2Etb9AMBDV0B4A8RkDaKetgXG5d7kXvXFyzRFyzTFy7QEC7YDxHQFSnRDynYFxuXe5F71xcp0Rcp0xcr0BAr2A8R0BU90Q892BAUlwuRC9AcLNQQLdgZG5AElAjYExWQeZI92BsfnzuZO9cbLdEbLahj0xsy0BQy2BMVkHzSEyPYFBiXS5FL1xQl0RQl1BQn2BMVkHWSOdwUGZgjnHaZK9AmOdQUOtgUGJdLkUvXFCbRFCbUFCjYHSCQRJRI2Bcb2A8RkDeKe6A0pzqiOtgQFJcNkQ2YY9QQIt8QPtEQPtgQFJcLkQvXECHRECGgN6g0sAbQIje4A7hD1BBA3BsfoG68NL8+uT7TO0vIQ9E7T9QbUJAElArYDxGQN4p73BAVkGGXZZFlmEiTb6gO0Cc30RY30DhI1BBJ2AsPjzyKPOQMEZAi0BxC0BJC0ENT1AxU2A8RkDmKfdwQFZBj0B080BY80D1N1BBO2A8RkDWKedwQFZBjnDeRbNAjNtQQN9gLDYh4ijzYERWXG5EbmFSfWZlZ0xEniETYDxOPfIp8mHSffJp8qHSve6p72SlT0xVU0SlToEGQYZgEmFGZB5Fp0ClTkATQFVTYKi6vK6orpQbAZMdswmy9N9BYXNdYZNFYZNdYaNFYaJAEkFmRD9wTF5gErBPUEy3QDC3YCw2IftILHdgVGZdZkVnXFSbRFSagftMVNohI3BMXmAisU7wWxAe7H9gsMLh42CAlwAT0BQIURgHwAAINRgHwBgAMDoh5ij3dDC3YFR6YeNAUKIhH2A8Tj3uKe5hkn2yabLAOuH3QL03UUVTQVVnXVWHRVWHXVWjRVWjTUWnSL2nQbnLXbnfRbnfXbnvRbnv3AABvAUMC8QAAbwFDAvcAAG8BSwLxAABvAUsC9AAAbwFNAtgQF5cOkQ6YddQQJfAGACAon36ZftQfL/QFAhQx4R8vmQOYAZgh9AUAFRmYQaBlsHG4EbF0wBHAMcEUyEHIYclE2CEosDTIBfYDARVPAeAfL/IFAhQx8AACDTHwBgAMDtAROdILOdgMEI9LiUvQGCjUDCnYFReIRIxI2A8RkDWKedwQFZgknyyZLNAWJtIWP6gjqHSvfKl81y8/0S8/0So/0EBT1BBU3BAVkGSXaZFp1xYn0RYn1xYu0RYuqH7UED7YFxuXeZF51xco0RcoqBWoc9MXM5AG2BkckASUCNgXHZAN2AwQj0mJSdcMHdEMHdQMH9gPEZA5i33cEBWQY5hUn1mZWdcdLtEdLtcdNtEdNrB20x0+0BY+0hZmxCLHLMEs0E9h0GJl00Jm2BYj9AMBESXgExeXPJI8oEOnTqFOsDbUJDrYGx+fOZk5nz2ZPdcbL9EbL5BG3BQZmCbXGirRGirSGleodq9+qX7TLz/SGlfARtdEVdFEVdNEV9BYaNQUadgUGJdMkUzXFCjRFCjQKU3IY9BSVNBSVcho0SlW0Fdv0Slv1BRw2BMXlzySPKgDrw6pDrB21Cg+2BQYl0yRTNcUKNEUKKge0ENT0F9v2DhG8QMBOUgB2EhL8QMBOU0B8QABKk0B2E1k8QMBKmUB9AABFWYB4AsN0BEw0Qsw2AwQj02JTZgj1Awe2A8RkDeKe9gXG5d+kX6gYdMXKNAQKNgPEZA3invYFxuXepF6k3zQECPYDxGQNYp53BAVkGTXFifRFifSFlSoQa9FqUWwLtMsQcA010NU0UNU0SxU0FVo1BBp2CImkATUECHYFxvYExeXOZE5mFGTPNAMH9gLDYh4ijzZDxLYEBSXDZENmGPUECLYExeXO5E7kz3QDCDYCw3QESPRCyPYExeXOZE51xMk0RMk1xMs0RMsqFKwA9MTNNAMNNgLD488ijyYQtAgMdIcMdgSFpcpkSnXEiPREiOgSNMSLYhF3AwRkCPSEjmYI5h1n3mZeagf0x850Ro50DpM1AxN2BIXlymRKZhHoELTEieIRdwMEZAl0hJSnEPRH1LJRdMfUtMcUtBTZdQMZtgMEI9MiUzXDCDRDCDQIUXAdcd6wXrQUlfTR1jRIVjUDFnYDxOPeYl51w8g0Q8goBKgQ9MPKIgG2AsPjzyKPJhC0CI+0Rw+2CswiESPSYlJj02JTdcMINEMINQMKtgMEI9MikyYRJ9MmkysargWxATULkXYDBKPSolKkHmgFNQMJtgPFYgN+fJBAgAWVQH58xoCFDFzDAAAAM4xDWQkBNMuJmQpBmMDAAAAAAAAAAAAAAAHAAAAAwAAAPNAAgAAlwAJAHQBAAAAAAAAAAB0AwAAAAAAAAAAfAGrAQAAAAAAAHQEAAAAAAAAAAB1AHgBchABAHQHAAAAAAAAAAB8AasBAAAAAAAAaABkAaMBaygAAKsBAAAAAAAAAQB0AQAAAAAAAAAAdAMAAAAAAAAAAHwBZAIZAAAAqwEAAAAAAAB0CAAAAAAAAAAAdQB4AXIIAQB8AWQCGQAAAHwCaygAAKsBAAAAAAAAAQB0AQAAAAAAAAAAfAFkAxkAAAB0CgAAAAAAAAAAaygAAGQEqwIAAAAAAAABAHwAag0AAAAAAAAAAAAAAAAAAAAAAAB8AWQFGQAAAHwBZAYZAAAAqwIAAAAAAAB9A3QFAAAAAAAAAAB0CgAAAAAAAAAAfAJ8A6wHqwMAAAAAAABTACMAdA4AAAAAAAAAACQAchZ9BHwEahAAAAAAAAAAAAAAAAAAAAAAAAB9BVkAZAB9BH4EbjJkAH0EfgR3AXQSAAAAAAAAAAAkAHIFAQBkCH0FWQBuInQUAAAAAAAAAAB0FgAAAAAAAAAAZgIkAHIFAQBkCX0FWQBuEHQYAAAAAAAAAAAkAHIFAQBkCn0FWQBuBHcAeANZAHcBfAV0GgAAAAAAAAAAdgFyHHwAahwAAAAAAAAAAAAAAAAAAAAAAAByEHwAah8AAAAAAAAAAAAAAAAAAAAAAACrAAAAAAAAAAEAdAUAAAAAAAAAAHQKAAAAAAAAAAB8AnQhAAAAAAAAAAB8BasBAAAAAAAArAurAwAAAAAAAFMAKQxOPgQAAABySgEAANoDYXBpcrACAADaBnBhcmFtc3JKAQAAcrQCAABygQEAAHKwAgAAcrUCAAApA3K0AgAAckoBAAByVAEAAHJ5AQAAcoMBAAByhwEAACkDcrQCAABySgEAAHJrAQAAKRFyoAEAAHLeAAAAckwBAAByvgEAAHLfAAAAcqwCAABysgIAAHKVAQAAcpcBAAByFQAAAHLMAAAA2g9CbG9ja2luZ0lPRXJyb3JyCgEAAHKcAQAAcjcBAABykAEAAHKdAQAAKQZy8gAAANoGcGFja2V0co4CAAByVAEAANoBZXKXAQAAcwYAAAAgICAgICByFwAAAHL6AAAAehZBcHBsaWNhdGlvbkFQSS5yZXF1ZXN0xgMAAHP2AAAAgADwAg0JHNwMEZQkkHaTLKQk0BIm0hJWrDOodqs70jhW0StW1AxX3AwRlCSQdphkkXzTEiSsA9ASK9ISQbAGsHSxDLhj0TBB1AxC3AwRkCaYFZEtpBPREiSgXtQMNNgTF5c9kT2gFqgI0SExsCa4GNEyQtMTQ4hG3BMXnEOgM6hm1BM10Aw1+NwPFPIAAQkY2BESlxaRFo1E+9wPHvIAAQki2BEhikTcEBycX9APLfIAAQkf2BEeikTcDxjyAAEJHNgRG4pE8AMBCRz64AsPlHXRCxygFKcaohrYDBCPS4lLjE3cDxOcA5hzrBewFKsd1A830Ag3cyoAAACCQhJCFQDCFQlDHgPCHgxCLwPCLw5DHgPCPxBDHgPDEQpDHgPDHQFDHgNyygAAACkBcnoBAAApEHILAQAAcgwBAAByDQEAAHJ0AQAAcvMAAAByXgEAAHKQAQAAcjMCAAByUwIAAHKRAQAAclkCAABydQIAAHKPAgAAciwCAABysgIAAHL6AAAAcvABAAByGQAAAHIXAAAAckcCAAByRwIAAJYCAABzUQAAAIQA8QICBQjwBgoFH7hVyCX0AAoFH/IYAgUa8wgFBRTyDgQFLfIMBQUj8g4DBVAB8goPBTLyIjgFFPJ0ASgFE/JUAQ0FHPIefQEFFvN+AxEFOHIZAAAAckcCAABjBAAAAAAAAAAAAAAACQAAAAMAAADzrgMAAIcAhwKHE4cUlwB0AQAAAAAAAAAAagIAAAAAAAAAAAAAAAAAAAAAAABkAasBAAAAAAAAfQR0BQAAAAAAAAAAfAN0BgAAAAAAAAAAfARnAqsCAAAAAAAAAQB0CQAAAAAAAAAAfANkAmQDqwMAAAAAAABcBQAAfQV9Bn0HfQh9CXQLAAAAAAAAAAB8BXQGAAAAAAAAAABrKAAAeAFyNQEAfAl8BGsoAAB4AXIuAQB8B3QMAAAAAAAAAAB2AHgBciQBAHwIdA4AAAAAAAAAAGsoAAB4AXIZAQB0AQAAAAAAAAAAahAAAAAAAAAAAAAAAAAAAAAAAAB8BokAZAQZAAAAqwIAAAAAAACrAQAAAAAAAAEAdBMAAAAAAAAAAHwDfAerAgAAAAAAAIoUfAdkBWsoAAByDXQVAAAAAAAAAAB8A4kUfAGrAwAAAAAAAG4BZAB9CnQFAAAAAAAAAAB8A3wEiQBkBhkAAACJFGcDqwIAAAAAAAABAIkCahYAAAAAAAAAAAAAAAAAAAAAAABqGQAAAAAAAAAAAAAAAAAAAAAAAHwDfAeJFHwKqwQAAAAAAAABAHQBAAAAAAAAAABqAgAAAAAAAAAAAAAAAAAAAAAAAGQBqwEAAAAAAACKE4gTiAKIFIgAZgRkB4QIfQt0GwAAAAAAAAAAfAGJAnwLfAp8B2QIaygAAHwHZAlrKAAArAqrBgAAAAAAAH0MCQBkC30NCQB0HQAAAAAAAAAAfANqHwAAAAAAAAAAAAAAAAAAAAAAAGQMqwEAAAAAAACrAQAAAAAAAH0OdAsAAAAAAAAAAHQhAAAAAAAAAAB8DnQiAAAAAAAAAACrAgAAAAAAAHgBcg4BAHQlAAAAAAAAAAB8DqsBAAAAAAAAZANrKAAAqwEAAAAAAAABAHwOXAMAAH0PfRB9EXQLAAAAAAAAAAB8D3wEaygAAHgBchsBAHQnAAAAAAAAAAB8EKsBAAAAAAAAdCgAAAAAAAAAAHUAeAFyCAEAfBB8DWQNegAAAGsoAACrAQAAAAAAAAEAfBB9DXQLAAAAAAAAAAB0JwAAAAAAAAAAfBGrAQAAAAAAAHQqAAAAAAAAAAB1AKsBAAAAAAAAAQB8DGotAAAAAAAAAAAAAAAAAAAAAAAAfBF8DasCAAAAAAAAfRJ0BQAAAAAAAAAAfAN8BHwNfBJnA6sCAAAAAAAAAQCMsiMAfAxqLwAAAAAAAAAAAAAAAAAAAAAAAKsAAAAAAAAAAQB3AHgDWQB3ASkOTnKzAAAAchwAAAByJQAAANoFcHJvb2ZyEAAAAHK4AAAAYwEAAAAAAAAAAAAAAAwAAAATAAAA8zoBAACVBJcAiQRqAAAAAAAAAAAAAAAAAAAAAAAAADUAAQB8AGoDAAAAAAAAAAAAAAAAAAAAAAAAZAGrAQAAAAAAAH0BdAUAAAAAAAAAAIgEZgFkAoQIiQRqBgAAAAAAAAAAAAAAAAAAAAAAAEQAqwAAAAAAAACrAQAAAAAAAH0CfAFqCQAAAAAAAAAAAAAAAAAAAAAAAIkFiQZkAxkAAAB0CgAAAAAAAAAAfAFkBBkAAAB0DQAAAAAAAAAAdA8AAAAAAAAAAHwAahAAAAAAAAAAAAAAAAAAAAAAAABqEgAAAAAAAAAAAAAAAAAAAAAAAKsBAAAAAAAAqwEAAAAAAAB8AokDrAWrBwAAAAAAAAEAfAFjAmQAZABkAKsCAAAAAAAAAQBTACMAMQBzAXcCAQBZAAEAAQB5AHgDWQB3ASkGTnKJAQAAYwEAAAAAAAAAAAAAAAQAAAAzAAAA824AAACVAUsAAQCXAHwAXSwAAH0BdAEAAAAAAAAAAHwBagIAAAAAAAAAAAAAAAAAAAAAAACrAQAAAAAAAHgBchEBAIkCagUAAAAAAAAAAAAAAAAAAAAAAAB8AasBAAAAAAAAlgGXAQEAjC4EAHkArQN3AXLKAAAAKQNyAgEAAHI4AQAA2gpjYW5fbWFuYWdlKQNyaAIAAHJRAAAAchwBAABzAwAAACAggHIXAAAAcmkCAAB6KHNlcnZlLjxsb2NhbHM+LmhlYWx0aC48bG9jYWxzPi48Z2VuZXhwcj7oAwAAcysAAAD46AD4gADQFVHBTLhxlGSYMZ84mTiTbtIWOqgTrx6pHrgB0yk60xY6wUz5cwQAAACDMjUBcrgAAAByKwEAACkH2gpjbGllbnRfcGlkcrgAAADaC2xpbmtfc2hhMjU22g5hY3RpdmVfc291cmNlc3IrAQAA2gljb25zdW1lcnNyngAAACkKcioBAAByUAEAANoDc3VtclgCAAByQwIAAHJ9AAAAct8AAAByAgEAAHIeAQAAcjgBAAApB3JKAgAAclQBAADaBXVzZXJz2gpjaGFubmVsX2lkchwBAAByggAAAHLYAAAAcwcAAAAgICCAgICAchcAAAByiQEAAHoVc2VydmUuPGxvY2Fscz4uaGVhbHRo5QMAAHN7AAAA+IAA2A0Qj1iLWNgTF5c8kTygCNMTKYhG3BIV0xVRwEPHTMJM0xVR0xJRiEXYDBKPTYlNoFOwJrga0TJE1FFV2CkvsAnRKTrEM8R0yETPTMlM10xf0Uxf00dg00Nh2CQpsCrwBQANGvQAAg0+8AYAFBr3DQAOFo9Yilj6cwwAAACOQTlCEQPCEQVCGgdyEQAAAHISAAAAckgCAAByAgAAAHJXAAAAcicAAAApGHJNAQAAck4BAAByyAAAANoDVEFHcs8AAAByGAAAANoFUk9MRVNyfQAAANoOY29tcGFyZV9kaWdlc3RyBwEAAHKtAQAAcikBAABy9wAAAHJHAgAAcqsBAAByzQAAAHIrAgAAcowBAAByWwAAAHLeAAAAct8AAAByTAEAAHL6AAAAcl4BAAApFXLYAAAAchMBAAByHAEAAHLGAAAA2gVub25jZdoDdGFncroCAAByfwAAAHK/AQAA2gRlY2hvcvUAAAByiQEAAHK0AgAAco4CAADaA21zZ3KBAAAA2ghuZXh0X3NlcdoDY21kcu8BAAByxAIAAHKCAAAAcxUAAABgIGAgICAgICAgICAgICAgICAgQEByFwAAANoFc2VydmVyzgIAANoDAABzuwEAAPuAANwME9cMHdEMHZhi0wwhgEXcBAiIEYxTkBWIS9QEGNwlLKhRqHSwQdMlNtEEIoBDiBWQBJBmmGTcBAuIQ5QziUryAAENPpg0oDWZPfIAAQ0+qFS0Vahd8gABDT64dswUuX7yAAENPtwQF9cQJtEQJqB1qFawR6lf0xA99AMBBT/kCg6IcZAUiyyAQ9gnK6hVonuMS5gBmCOYZNQMI7gEgEfcBAiIEYhFkCaYGtESJKBT0Asp1AQq2AQHh0qBSodPgU+QQZBkmDOYd9QEJ9wRGNcRItERIqAy0xEmgEr3AgcFGvQQAAkXkHSYQ6AGoHewdLhZsX/IZNBUXMlu1AhdgEPwAgwFFNgMDYgD2A4S3BAbmEGfTJlMqBTTHC7TEC+IQ9wME5RKmHOkNNMUKNIUOKxTsBOrWLBxqVvUDDnYHyLRDB6IRZAomDPcDBOQRZg1kUzSFE6kVKgoo160c9AlOtIUTrh4yBPIUckVuX/UDE/YEBiIQ9wME5REmBOTSaQU0BQl1Awm2BMWlzuRO5hzoDPTEyeIRtwMEJARkEWYI5hm0BMl1Awm8BEADxP48BQACQyPCYkJjQv6cw0AAADEDUI1RwIAxwISRxQDYwAAAAAAAAAAAAAAAAcAAAADAAAA86IEAACHAocDhwSHBYcGhweHCIcJlwB0AQAAAAAAAAAAZAGrAQAAAAAAAAEAdAIAAAAAAAAAAGoEAAAAAAAAAAAAAAAAAAAAAAAAagcAAAAAAAAAAAAAAAAAAAAAAABkAnQJAAAAAAAAAAB0CgAAAAAAAAAAqwEAAAAAAACrAgAAAAAAAAEAZAJkAGwGigJ0DwAAAAAAAAAAiQJqEAAAAAAAAAAAAAAAAAAAAAAAAHQSAAAAAAAAAABrKAAAeAFyDwEAiQJqFAAAAAAAAAAAAAAAAAAAAAAAAGQDaygAAKsBAAAAAAAAAQCJAmoXAAAAAAAAAAAAAAAAAAAAAAAAdBgAAAAAAAAAAKsBAAAAAAAAigd0GwAAAAAAAAAAiQKrAQAAAAAAAIkHahwAAAAAAAAAAAAAAAAAAAAAAABfDwAAAAAAAAAAdCEAAAAAAAAAAHQjAAAAAAAAAABqJAAAAAAAAAAAAAAAAAAAAAAAAGQEqwEAAAAAAAB0IwAAAAAAAAAAaiQAAAAAAAAAAAAAAAAAAAAAAABkBasBAAAAAAAAdCcAAAAAAAAAAGooAAAAAAAAAAAAAAAAAAAAAAAAqwAAAAAAAAB0KgAAAAAAAAAAdBIAAAAAAAAAAKwGqwUAAAAAAACKCHQtAAAAAAAAAABqLgAAAAAAAAAAAAAAAAAAAAAAAKsAAAAAAAAAigZ0MQAAAAAAAAAAqwAAAAAAAACKA3QzAAAAAAAAAABqNAAAAAAAAAAAAAAAAAAAAAAAAKsAAAAAAAAAigVkB4oEiAKIA4gFiAaIB4gIZgZkCIQIigmIA4gEiAaICWYEZAmECH0ACQB0NwAAAAAAAAAAdDkAAAAAAAAAAIkIZAoZAAAAqwEAAAAAAAB0OgAAAAAAAAAAZAWsC6sDAAAAAAAANQB9AXQtAAAAAAAAAABqPAAAAAAAAAAAAAAAAAAAAAAAAHwAfAFmAWQBrAyrAwAAAAAAAGo/AAAAAAAAAAAAAAAAAAAAAAAAqwAAAAAAAAABAHRBAAAAAAAAAACJCKsBAAAAAAAAAQCJBjUAAQCJA3MedDMAAAAAAAAAAGo0AAAAAAAAAAAAAAAAAAAAAAAAqwAAAAAAAACJBXoKAAB0QgAAAAAAAAAAawIAAHI0iQZqRQAAAAAAAAAAAAAAAAAAAAAAAGQNrA6rAQAAAAAAAAEAiQNyAYwVdDMAAAAAAAAAAGo0AAAAAAAAAAAAAAAAAAAAAAAAqwAAAAAAAACJBXoKAAB0QgAAAAAAAAAAawIAAHIBjDRkAYoEdEcAAAAAAAAAAKsAAAAAAAAAiQhrKAAAchR0SAAAAAAAAAAAaksAAAAAAAAAAAAAAAAAAAAAAACrAAAAAAAAAAEAZABkAGQAqwIAAAAAAAABAGQAZABkAKsCAAAAAAAAAQCJB2pNAAAAAAAAAAAAAAAAAAAAAAAAqwAAAAAAAAABAHkAIwAxAHMBdwIBAFkAAQABAIwieANZAHcBIwAxAHMBdwIBAFkAAQABAIwmeANZAHcBIwCJB2pNAAAAAAAAAAAAAAAAAAAAAAAAqwAAAAAAAAABAHcAeANZAHcBKQ9OVHICAAAAehFvbW5pLmRldmljZS1odWIvMnKzAAAAclQAAAApBXK4AAAAcroCAAByggAAAHK/AQAAcpwCAABGYwEAAAAAAAAAAAAAAAgAAAATAAAA8/IBAACVBpcACQB8ADUAAQB0AQAAAAAAAAAAiQaJAYkFagIAAAAAAAAAAAAAAAAAAAAAAAB8AKsEAAAAAAAAAQBkAGQAZACrAgAAAAAAAAEAiQQ1AAEAiQJqEQAAAAAAAAAAAAAAAAAAAAAAAHwAqwEAAAAAAAABAHQTAAAAAAAAAABqFAAAAAAAAAAAAAAAAAAAAAAAAKsAAAAAAAAAigOJBGoXAAAAAAAAAAAAAAAAAAAAAAAAqwAAAAAAAAABAGQAZABkAKsCAAAAAAAAAQB5ACMAMQBzAXcCAQBZAAEAAQCMSngDWQB3ASMAdAQAAAAAAAAAAHQGAAAAAAAAAAB0CAAAAAAAAAAAdAoAAAAAAAAAAHQMAAAAAAAAAAB0DgAAAAAAAAAAZgYkAHIDAQBZAIxydwB4A1kAdwEjADEAcwF3AgEAWQABAAEAeQB4A1kAdwEjAIkENQABAIkCahEAAAAAAAAAAAAAAAAAAAAAAAB8AKsBAAAAAAAAAQB0EwAAAAAAAAAAahQAAAAAAAAAAAAAAAAAAAAAAACrAAAAAAAAAIoDiQRqFwAAAAAAAAAAAAAAAAAAAAAAAKsAAAAAAAAAAQBkAGQAZACrAgAAAAAAAAEAdwAjADEAcwF3AgEAWQABAAEAdwB4A1kAdwF4A1kAdwFyygAAACkMcs4CAAByHAEAANoHT1NFcnJvctoIRU9GRXJyb3JyowEAANoJVHlwZUVycm9y2g5SZWN1cnNpb25FcnJvctoIS2V5RXJyb3LaB2Rpc2NhcmRyNAEAAHI1AQAA2gpub3RpZnlfYWxsKQdyxgAAANoGYnJva2Vy2gtjb25uZWN0aW9uc9oEbGFzdHIqAQAAco4AAABy2AAAAHMHAAAAIICAgICAgHIXAAAA2gZ3b3JrZXJ6G3J1bl9zZXJ2aWNlLjxsb2NhbHM+LndvcmtlcgwEAABzsAAAAPiAAPAECQki2hES3BAVkGaYVqBFp0mhSahh1BAw9wMAEhPyCgASFtgQG9cQI9EQI6BB1BAm3Bcbl36RftMXJ5AE2BAUlw+RD9QQIfcHABIWkBT3CwASE5AR++QQF5wIpBqsSbRuxFjQD07yAAEJEdkMEPADAQkR+vcGABIWkBT7khTYEBvXECPRECOgQdQQJtwXG5d+kX7TFyeQBNgQFJcPkQ/UECH3BwASFpcUkRT9c1wAAACDAkEzAIUZQScDnghBMwCoNkIcA8EnBUEwB8EsB0EzAMEzI0IZA8IWAkIoAMIYAUIZA8IZA0IoAMIcBUIlB8IoA0M2A8IrNkMqB8MhCUM2A8MqBUMzC8MvB0M2A2MBAAAAAAAAAAAAAAAGAAAAEwAAAPNGAQAAlQSXAAkACQB8AGoBAAAAAAAAAAAAAAAAAAAAAAAAqwAAAAAAAAB9AYkENQABAIkDcw50BwAAAAAAAAAAiQKrAQAAAAAAAGQCa1wAAHIafAFqCQAAAAAAAAAAAAAAAAAAAAAAAKsAAAAAAAAAAQAJAGQAZABkAKsCAAAAAAAAAQCMP4kCagsAAAAAAAAAAAAAAAAAAAAAAAB8AasBAAAAAAAAAQB0DQAAAAAAAAAAag4AAAAAAAAAAAAAAAAAAAAAAACJBXwBZgFkAawDqwMAAAAAAABqEQAAAAAAAAAAAAAAAAAAAAAAAKsAAAAAAAAAAQBkAGQAZACrAgAAAAAAAAEAjH8jAHQCAAAAAAAAAAB0BAAAAAAAAAAAZgIkAHIDAQBZAHkAdwB4A1kAdwEjADEAcwF3AgEAWQABAAEAjB94A1kAdwEpBE5UclQAAACpA3I7AQAAcoUAAADaBmRhZW1vbikJ2gZhY2NlcHRy0QIAAHLSAgAAclsAAAByXgEAAHKtAgAAchEBAADaBlRocmVhZHIpAgAAKQbaCGxpc3RlbmVycn4AAABy2QIAANoHZXhpdGluZ3IqAQAActsCAABzBgAAACAggICAgHIXAAAA2gZsaXN0ZW56G3J1bl9zZXJ2aWNlLjxsb2NhbHM+Lmxpc3RlbhkEAABzkgAAAPiAANgOEvACAw0X2Bcfl3+Rf9MXKJAE8gYAEhbZExqcY6Ar0x4usCLSHjTYFBiXSpFKlEzYFBz3BwASFpAU8AgAERyXD5EPoATUECXcEBnXECDRECCoBrBUsEfANNQQSNcQTtEQTtQQUPcLABIW8AsADxP49AYAFRycSNATJfIAAQ0X2RAW8AMBDRf65xEVkBT6cyIAAACEEEICAJYiQhcDwQE4QhcDwgIPQhQDwhMBQhQDwhcFQiAHcrgAAAApAtoGZmFtaWx52gdiYWNrbG9nct0CAABnAAAAAAAA0D8pAXLOAAAAKSdyUgAAAHIvAAAAciAAAADaBmluc2VydHK3AAAAcjYAAABy2AIAAHIYAAAA2gdWRVJTSU9O2gFW2ghQUk9UT0NPTHJ2AQAAckYAAAByFAEAAHIcAQAAcikBAAByTAEAAHJNAQAAck4BAABySwAAAHJuAAAAcn0AAAByEQEAANoJQ29uZGl0aW9ucr4BAAByNAEAAHI1AQAAcgQAAAByvAAAANoGRkFNSUxZcuACAAByKQIAAHLaAAAA2gRJRExFcpQCAABy4AAAAHLXAAAA2gZ1bmxpbmtyXgEAACkKcuMCAABy4QIAAHLYAgAActkCAABy4gIAAHLaAgAAcioBAAByjgAAAHLYAAAActsCAABzCgAAACAgQEBAQEBAQEByFwAAANoLcnVuX3NlcnZpY2Vy7gIAAP0DAABzlwEAAP+AANwEEZAk1AQX3AQHh0iBSIdPgU+QQZRjnCSTadQEINsEEdwEC4hGj06JTpxh0Qwf0gxKoEanT6FP0DdK0SRK1ARL4AwSj0+JT5xF0wwigEXcFySgVtMXLIBFh0mBSdQEFNwNEZw31xss0RssqFLTGzC8B9c4SdE4Scgi0zhN3BYYl2mRaZNrrCS8AfQDAQ47gEbkCxTXCx7RCx7TCyCARNwSFZMlgEvcCw+PPok+0wsbgETYDhOAR/cECwUi8QALBSL3GgsFUQHwGgsFFtwNFZRnmGagWtEeMNMWMbwWyALVDUvIeNwMFdcMHNEMHKBGsBiwC8A01AxI1wxO0QxO1AxQ3AwYmBbUDCDaERXZFiGkVKdeoV7TJTWwZNElOrxU0iVB2BQYl0mRSaBkkEnUFCvyAwAXIqRUp16hXtMlNbBk0SU6vFTTJUHgGh6QB9wTHpM9oEbSEyrcFBqXTZFNlE/3CwASFvcHAA5MAfAUAAkOjwuJC40N9w8AEhaQFPr3BwAOTAHQDUv78BQACQ6PC4kLjQ36c0gAAADEOB5IPADFFjVIMAPGCzVIJAXHAR5IJAXHICNIJAXIAwhIMAPICwhIPADIJAVILQnIKQdIMAPIMAVIOQfINQdIPADIPBJJDgNjAAAAAAAAAAAAAAAABgAAACMAAADzZgEAAEsAAQCXAHQAAAAAAAAAAABkAXoLAAB9AHwAagMAAAAAAAAAAAAAAAAAAAAAAACrAAAAAAAAAHIUdAUAAAAAAAAAAHQHAAAAAAAAAAB8AKsBAAAAAAAAqwEAAAAAAAABAHwAagkAAAAAAAAAAAAAAAAAAAAAAABkAqsBAAAAAAAANQB9AXQKAAAAAAAAAAByMGQDZABsBn0CfAJqDwAAAAAAAAAAAAAAAAAAAAAAAHwBahEAAAAAAAAAAAAAAAAAAAAAAACrAAAAAAAAAHwCahIAAAAAAAAAAAAAAAAAAAAAAABkBKsDAAAAAAAAAQBuIGQDZABsCn0DfANqFwAAAAAAAAAAAAAAAAAAAAAAAHwBfANqGAAAAAAAAAAAAAAAAAAAAAAAAKsCAAAAAAAAAQBkAJYClwEBAGQAZABkAKsCAAAAAAAAAQB5ACMAMQBzAXcCAQBZAAEAAQB5AHgDWQB3Aa0DdwEpBU56CWpvaW4ubG9ja3oDYSticgIAAAByJwAAACkNckYAAABy3AAAAHIYAAAAciEAAAByuAEAAHJIAAAA2gZtc3ZjcnTaB2xvY2tpbmdyaAAAANoHTEtfTE9DS9oFZmNudGzaBWZsb2Nr2gdMT0NLX0VYKQRyIAAAAHLZAAAAcvACAABy8wIAAHMEAAAAICAgIHIXAAAAcoECAABygQIAADQEAABzeAAAAOgA+IAA9AYADBGQG9ELHIBE2AcLh3uBe4R93AgPlAiYFJMO1Agf2AkNjxmJGZA11AkZmFHdCw7bDBnYDBKPTolOmDGfOJk4mzqgZqduoW6wUdUMN+MMGNgMEY9LiUuYAZglny2ZLdQMKNsIDfcPAAoa1wkZ0QkZ/HMeAAAAgj9CMQHBAUEbQiUDwhwJQjEBwiUFQi4HwioHQjEBYwEAAAAAAAAAAAAAAAwAAAADAAAA8zwFAACXAHQBAAAAAAAAAACrAAAAAAAAADUAAQB0AwAAAAAAAAAAagQAAAAAAAAAAAAAAAAAAAAAAACrAAAAAAAAAGQBegAAAH0BZAB9AnQDAAAAAAAAAABqBAAAAAAAAAAAAAAAAAAAAAAAAKsAAAAAAAAAfAFrAgAAkAJyBgkAdAcAAAAAAAAAAKsAAAAAAAAAfQN8A3LyCQB0CwAAAAAAAAAAdA0AAAAAAAAAAHwDZAIZAAAAqwEAAAAAAAB0DgAAAAAAAAAArAOrAgAAAAAAAH0ECQB0EQAAAAAAAAAAfANkBBkAAAB0EgAAAAAAAAAAaygAAHgBcgwBAHwDZAUZAAAAdBQAAAAAAAAAAGsoAACrAQAAAAAAAAEAdBEAAAAAAAAAAHQXAAAAAAAAAAB8BGQGqwIAAAAAAAB8A2QHGQAAAGsoAACrAQAAAAAAAAEAdBkAAAAAAAAAAHwEZAhkCasDAAAAAAAAXAIAAH0FfQZ0EQAAAAAAAAAAfAV0GgAAAAAAAAAAaygAAHgBchYBAHQdAAAAAAAAAABqHgAAAAAAAAAAAAAAAAAAAAAAAGQKfAarAgAAAAAAAKsBAAAAAAAAAQB0IQAAAAAAAAAAfAR0GgAAAAAAAAAAfANkCxkAAAB8AHQSAAAAAAAAAAB8BmcFqwIAAAAAAAABAHQRAAAAAAAAAAB0GQAAAAAAAAAAfARkCGQJqwMAAAAAAAB8BnwDZAIZAAAAdCMAAAAAAAAAAGokAAAAAAAAAAAAAAAAAAAAAAAAqwAAAAAAAABnA2soAACrAQAAAAAAAAEAfAR8BnwDZgNjAmQAZABkAKsCAAAAAAAAAQBTAHwCgLx0LAAAAAAAAAAAchp0LwAAAAAAAAAAdDAAAAAAAAAAAGoyAAAAAAAAAAAAAAAAAAAAAAAArAyrAQAAAAAAAG4LdC8AAAAAAAAAAGQNrA6rAQAAAAAAAH0HdDEAAAAAAAAAAGo0AAAAAAAAAAAAAAAAAAAAAAAAdDYAAAAAAAAAAGo4AAAAAAAAAAAAAAAAAAAAAAAAZA9kEGQRdDsAAAAAAAAAAHQ9AAAAAAAAAAB0PgAAAAAAAAAAqwEAAAAAAABqQQAAAAAAAAAAAAAAAAAAAAAAAKsAAAAAAAAAqwEAAAAAAAB0OwAAAAAAAAAAdEIAAAAAAAAAAKsBAAAAAAAAZAZnB2YBdDAAAAAAAAAAAGpEAAAAAAAAAAAAAAAAAAAAAAAAdDAAAAAAAAAAAGpEAAAAAAAAAAAAAAAAAAAAAAAAdDAAAAAAAAAAAGpEAAAAAAAAAAAAAAAAAAAAAAAAdEIAAAAAAAAAAGQNZBKcBXwHpAGOAX0CfAJqRwAAAAAAAAAAAAAAAAAAAAAAAKsAAAAAAAAAgQt0SQAAAAAAAAAAZBOrAQAAAAAAAIIBdAMAAAAAAAAAAGpKAAAAAAAAAAAAAAAAAAAAAAAAZBSrAQAAAAAAAAEAdAMAAAAAAAAAAGoEAAAAAAAAAAAAAAAAAAAAAAAAqwAAAAAAAAB8AWsCAAByApACjAZ0TQAAAAAAAAAAZBWrAQAAAAAAAIIBIwB0CAAAAAAAAAAAJAByBAEAWQCQAow1dwB4A1kAdwEjAHQmAAAAAAAAAAAkAHISAQB8BGopAAAAAAAAAAAAAAAAAAAAAAAAqwAAAAAAAAABAIIAdwB4A1kAdwEjAHQIAAAAAAAAAAB0KgAAAAAAAAAAZgIkAHIEAQBZAJABjFJ3AHgDWQB3ASMAMQBzAXcCAQBZAAEAAQB5AHgDWQB3ASkWTukJAAAAcrgAAAApAXLkAgAAcr8BAABynAIAAHKOAAAAcoIAAAByHAAAAHIlAAAAcrIAAAByugIAACkB2g1jcmVhdGlvbmZsYWdzVCkB2hFzdGFydF9uZXdfc2Vzc2lvbnoELUlTQnoCLVh6GHB5Y2FjaGVfcHJlZml4PS9kZXYvbnVsbCkF2gVzdGRpbnLpAQAA2gZzdGRlcnLaA2N3ZNoJY2xvc2VfZmRzeiVFeGlzdGluZyBzZXJ2aWNlIGJ1c3kgb3IgaW5jb21wYXRpYmxlZ3sUrkfheqQ/ehdSdW50aW1lIHN0YXJ0dXAgdGltZW91dCkncoECAAByNAEAAHI1AQAAcuAAAADaEUZpbGVOb3RGb3VuZEVycm9ycgMAAAByvAAAAHLrAgAAchgAAAByfQAAAHLoAgAAcgcBAAByzwAAAHLFAgAAcrUAAABytgAAAHLIAAAAcksAAABybgAAANoNQmFzZUV4Y2VwdGlvbnJeAQAA2hZDb25uZWN0aW9uUmVmdXNlZEVycm9yckgAAAByTAEAAHLmAQAA2hBDUkVBVEVfTk9fV0lORE9X2gVQb3BlbnIvAAAAcrYBAABytwAAAHIFAAAAcnwAAADaCGFic29sdXRlcjYAAADaB0RFVk5VTExyywAAAHK2AgAAcpMCAAByzAAAACkIcn8AAABylQIAANoFY2hpbGRy2AAAAHLGAAAAcskCAAByyAIAANoEb3B0c3MIAAAAICAgICAgICByFwAAAHJyAgAAcnICAABEBAAAc0ECAACAANwJEY0a3BMXlz6RPtMTI6BB0RMliAjYEBSIBdwOEo9uiW7TDh6gGNMOKfACAw0Z3Bkkmx2QBvEGABAW8AIPER7cGB6cd6B2qGrRJznTHzrEJtQYSZBB8AgKFR7cGB+gBqB40SAwtCTRIDbSIE+4NsAp0TtMzGHRO0/UGFDcGB+kBKBRoHejD7A2uCWxPdEgQNQYQdwlLKhRqHSwQdMlNpkKmAOYVdwYH6ADpHOhCtIgUaxyr3ypfLhOyDXTL1HUGFLcGByYUaQDoEaoN6FPsES8FLhl0B9E1BhF3BgfpAeoAagkqHHTIDGwZbhGwDrRPE7Mcs95yXnLe9A1W9EgW9QYXNgfIKAlqBbQHy/3KwAKFIka8DIAEBWIfd1KTZR0rCrXKkXRKkXVF0bUU1fQam7UU2+QBNwYItcYKNEYKKwjry6pLrgWwATQRV/cKi2sZLQ4q27XLkXRLkXTLkfTKkjME8xUyxnQU1rwAwEqXAHwAAMZYwHkLznXL0HRL0HMGtdJW9FJW9wwOtcwQtEwQsR00FZa8QcDGWMB8AYAXgFiAfEHAxljAZAF8AgAEBWPeol6i3zQDyfcFiXQJk3TFk7QEE7cDBCPSolKkHTUDBz0PQAPE49uiW7TDh6gGNQOKfQ+AA8b0Bs00w410Ag1+PQ5ABQl8gABDRnaEBjwAwENGfv0IAAcKfIAAhUe2BgZnweZB5wJ2Bgd8AUCFR779BcAGSrUK0HQF0LyAAERGdoUGPADAREZ+vcXAAoUiBr6c2wAAACLMkoSA74KSQ4CwQgCShIDwQsdSTwCwSlDCUkeAsQ8RAVKEgPJAwtKEgPJDglJGwXJFwNKEgPJGgFJGwXJGwNKEgPJHhtJOQXJOQNKEgPJPA9KDwXKCwNKEgPKDgFKDwXKDwNKEgPKEgVKGwdjAQAAAAAAAAAAAAAACQAAAAMAAADzDgMAAJcAdAEAAAAAAAAAAKsAAAAAAAAAAQB0AwAAAAAAAAAAfACrAQAAAAAAAFwDAAB9AX0CfQN8ATUAAQB0BQAAAAAAAAAAdAcAAAAAAAAAAGQBhABkAqsCAAAAAAAAZAOrAgAAAAAAAEQAkAFdOQAAXAIAAH0EfQV0CQAAAAAAAAAAdAsAAAAAAAAAAHwFqwEAAAAAAABkBGsaAAB4AXIRAQB8BWoNAAAAAAAAAAAAAAAAAAAAAAAAZAWrAQAAAAAAAKsBAAAAAAAAAQB0DwAAAAAAAAAAfAWrAQAAAAAAAH0GdAkAAAAAAAAAAHQRAAAAAAAAAAB8BqsBAAAAAAAAdBIAAAAAAAAAAHUAqwEAAAAAAAABAHQVAAAAAAAAAAB8AXwCfAR8BmcDqwIAAAAAAAABAHQXAAAAAAAAAAB8AWQGZAerAwAAAAAAAFwDAAB9B30IfQl0CQAAAAAAAAAAfAd8AmsoAAB4AXIFAQB8CHwEaygAAKsBAAAAAAAAAQB0CQAAAAAAAAAAfAlkCBkAAAB0GAAAAAAAAAAAaygAAHgBcggBAHwJZAkZAAAAfARrKAAAqwEAAAAAAAABAHwGahsAAAAAAAAAAAAAAAAAAAAAAABkCqsBAAAAAAAAZAt2AH0KfApyWGQMfAl2AHJUfABkDXYAclB8CWQMGQAAAH0LdAkAAAAAAAAAAHwLZA4ZAAAAfANkDhkAAABrKAAAeAFyNQEAfAtkDxkAAAB0HQAAAAAAAAAAah4AAAAAAAAAAAAAAAAAAAAAAACrAAAAAAAAAGsoAAB4AXIZAQB8C2QQGQAAAHwDZBAZAAAAaygAAHgBcgwBAHwLZBEZAAAAdCAAAAAAAAAAAGsoAACrAQAAAAAAAAEAdCMAAAAAAAAAAHQlAAAAAAAAAABqJgAAAAAAAAAAAAAAAAAAAAAAAHwJZBJkE6wUqwMAAAAAAABkFawWqwIAAAAAAAABAJABjDwEAAkAZABkAGQAqwIAAAAAAAABAHkAIwAxAHMBdwIBAFkAAQABAHkAeANZAHcBKRdOYwAAAAAAAAAAAAAAAAMAAAATAAAA81QAAACXAHQAAAAAAAAAAABqAgAAAAAAAAAAAAAAAAAAAAAAAGoEAAAAAAAAAAAAAAAAAAAAAAAAagcAAAAAAAAAAAAAAAAAAAAAAABkAasBAAAAAAAAUwApAk5pAQgAACkEci8AAABy+gIAANoGYnVmZmVy2ghyZWFkbGluZXLwAQAAchkAAAByFwAAANoIPGxhbWJkYT56F3JlbGF5Ljxsb2NhbHM+LjxsYW1iZGE+bgQAAHMZAAAAgACsY69pqWnXLj7RLj7XLkfRLkfIBNQuTXIZAAAAchkAAAByJwAAAHKfAgAA8wEAAAAKaQAAAQDpQQAAAHK0AgAAckoBAABysAIAACkCcogBAAByigEAAHJUAQAAKQJyDgAAAHIPAAAAcoIAAAByvgIAAHK4AAAAcr8CAABGcr4AAABywQAAAFQpAdoFZmx1c2gpFHJSAAAAcnICAADaCWVudW1lcmF0ZdoEaXRlcnIYAAAAclsAAAByvAEAAHKrAQAAct4AAAByTAEAAHLIAAAAcs8AAAByrAIAAHI2AQAAcksAAABybgAAAHJ9AAAA2gVwcmludHI+AAAAcsUAAAApDHJ/AAAAcsYAAAByyAIAAHLYAAAAco4CAAByqgEAAHLNAgAAcu8BAADaA251bXK3AgAAcokBAAByVAEAAHMMAAAAICAgICAgICAgICAgchcAAABytQEAAHK1AQAAagQAAHN4AQAAgADcBBGET9wVGZgkk1qBToBBgGWIRtoJCtwYIaQk0SdNyHPTIlPQVFXXGFaJSIhDkATcDBOUQ5gEk0mYdJFP0hQ8qASvDakNsGXTKDzUDD3cEBuYRNMQIYhD3AwTlESYE5NJpBTQFCXUDCbcDBCQEZBFmCOYY5A/1Awj3B4loGGoBahi0x4x0QwdiEaQM5B23AwTkEaYRZFN0hQuoGOoM6Fo1Awv3AwTkEaYNZFNpDPRFCbSFDyoNrAkqTy4E9ErPNQMPdgTFpc3kTeYONMTJNAoTtATTohG2Q8VmCigZtEaLLAU0DlJ0TFJ2BcdmGjRFyeQBtwQF5gGmHWZDaB2qGWhfdEYNPIAARljAbgWwAzROU3Mcs95yXnLe9E5WvIAARljAdgcIqA60RwusAawetEwQtEcQvIDARljAdhHTcht0Udc1F5i0Udi9AMBEWQB5AwRlCSXKpEqmFaoZbh51BJJ0FBU1wxV8RsAGVcB9wMACguPEYkR+nMMAAAAnEUVRTsDxTsFRgQH2ghfX21haW5fX3IuAAAAciUAAAByJAAAAHKOAAAAKQFGKQJyVwAAAHImAAAAKQFyggEAAClQcnQBAAByqgAAAHKlAAAAclgAAAByOQAAAHI+AAAA2hptdWx0aXByb2Nlc3NpbmcuY29ubmVjdGlvbnIDAAAAcgQAAABySwAAANoHcGF0aGxpYnIFAAAAcrUAAAByTQEAAHJmAAAAcmoAAABy5gEAAHIvAAAActMAAAByEQEAAHI0AQAAcjQAAABySAAAAHLoAgAAcjoAAAByfAAAAHI7AAAAcjwAAAByfQAAAHI9AAAA2gdlbnZpcm9u2gRob21lcjgAAAByNgAAAHJGAAAActcAAABy6wIAAHLFAgAAcsYCAAByFAIAAHKuAgAAcuwCAAByGAAAAHIhAAAAclIAAAByhwAAAHKwAAAAcgcBAAByvAAAAHLIAAAAcs8AAABy2gAAAHLgAAAAcuoAAAByFAEAAHJ3AQAAcqwCAABymwEAAHKcAQAAcqsCAAByCgEAAHKVAQAAcp0BAAByoAEAAHKrAQAAcq0BAAByDgIAAHIQAgAAciUCAAByRwIAAHLOAgAAcu4CAAByqwAAAHKBAgAAcnICAABytQEAAHILAQAA2gV1bWFza3JbAAAAcjcAAABy8AEAAHIZAAAAchcAAADaCDxtb2R1bGU+chkDAAABAAAAc28DAADwAwEBAfECBQEE8wwAARLbABLbAA7bAAvfADfbAAndABjbAAnbAA7bAA3bAA3bABHbAArbAA/bABDbAAvgBgmHbIFskGfRBh2AA9gEEoAB2AcVgHeHfoF+kWSYOJNu1xYv0RYv0xYx0wcy1wc80Qc80wc+gATZUlXRDE7YEVPwAwABCeEsL4kEiFKPWolamA7RDSfUCCiwWbBUt1mxWbNb0EFe0TVe0GBt0QdtgATYBwuIQYF2gATYCAyIWYkOgAXYCQ7QDx/RCR+ABtkWGYkZmHmABtgGGYAD2Ag1gAXYCSGgRNEJKIAG2AojoGTRCiqAB9gHCIAE8gYCAUoB8goBAWEB8wgQAU0B8iYbAQ/yPB8BFfFEAQAUF4F4mEiABPIGDgEt8iIBAVEB8wgDASryDAMBH/IMCQEQ8hgQAR7yJiwBFPJeAUcCARXwWAQABwyAA+AWSNgPNdgPO9gZTtgNP9gUQ9gcTtgYVtgUTNgXOtgTPNgTQtgUN9gTQtgQRfEfEAoCgAbyIgAJNYAF8AILCwLYBBeYCPADCwsC2CIysDjwAwsLAuAEGpg+8AULCwLgKzm4JvAFCwsC8AYABRmYHPAHCwsC8AYAJzy4TfAHCwsC8AgABRuYPvAJCwsC8AgAK0ABwA3wCQsLAvAKAAUWkGnwCwsLAvAKACExsBjwCwsLAvAKADtMAchJ8AsLCwLwDAAFHdAdLvANCwsC8AwAMEEBwBzwDQsLAvAOAAUWkGnwDwsLAvAOACExsBjwDwsLAvAOADtKAcgl8A8LCwLwEAAFFZBZ8BELCwLwEAA2PdBSWtgTGqh3yFXYExzyFQsLAoAH9BwDAR+ISfQAAwEf8gwBAUgB8wgCARryCggBSwH3FloBARXxAFoBARXyegISAUUB9yg6ASbxADoBJvd6AScBGPEAJwEY91QBQQUBOPEAQQUBOPJICiABFPJGATQBFvBuAQACDNcBGtEBGvECDAEO8wMAAhvwAgwBDvIeIwE28kwBEQFWAfAoAAQMiFrSAxfZCw7YCBCIAo8IiQiQFYwP2QQLiUOQA5cIkQiLTZgx0Qwc0gxAoBOnGKEYqCGhG9AwQLAl0DBAuAfRMEDQIUDUBEHYBwqHeIF4kAGBe5BH0gcb2QgTjQ3hCA2IY49oiWiQcYlr1Qga8A8ABBhyGQAAAA=='
LINK_SHA256='2e38f12c701bb32ba089dc968b4fbaf51e36fe8f1d7cd9966312d8ef7ccf5f03'

if sys.platform=='win32' and sys.version_info[:2]==(3,13):
    MANIFEST_PIN='203fade36186ba0a9c42e3d3e5f0b954a874bf9c7b2a660138149f1a735a2f81'
    LINK_BASE64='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'
    LINK_SHA256='16eccb55cca65fe5bc1f88125a3f1040c1640fd25eef133f020b0866f0dba1ec'

def prepare_link(dest,locks):
    import base64,binascii
    if not re.fullmatch('[0-9a-f]{64}',LINK_SHA256):
        raise SetupProblem('设备连接组件尚未完成版本核验。')
    try:content=base64.b64decode(LINK_BASE64,validate=True)
    except (binascii.Error,ValueError) as exc:raise SetupProblem('设备连接组件格式异常。') from exc
    if not content or hashlib.sha256(content).hexdigest()!=LINK_SHA256:
        raise SetupProblem('设备连接组件摘要不匹配。')
    if not dest.is_absolute() or dest.name!=VERSION:raise SetupProblem('组件路径或版本异常。')
    safe(dest.parent);safe(dest)
    clients=dest.parent/'clients'
    folder=clients/LINK_SHA256
    for directory in (clients,folder):
        if not os.path.lexists(directory):directory.mkdir(mode=0o700,exist_ok=True)
        safe(directory)
        if not directory.is_dir():raise SetupProblem('设备连接目录无效。')
    link=folder/'runtime_link.pyc'
    if not os.path.lexists(link):
        # File is visible only after a complete write. Concurrent creators
        # recheck the winner; never replace a pre-existing client.
        with tempfile.TemporaryDirectory(dir=folder,prefix='.prepare-') as work:
            staged=Path(work)/link.name
            with staged.open('xb') as f:
                f.write(content);f.flush();os.fsync(f.fileno())
            try:
                if os.name=='nt':os.rename(staged,link)
                else:os.link(staged,link)
            except FileExistsError:pass
    safe(link)
    if not link.is_file() or link.stat().st_size!=len(content) or pin_file(link,locks)!=content:
        raise SetupProblem('已有连接组件不匹配。已保留原文件，未启动。')
    return link

def link_arguments(exe,link,dest):
    return [str(exe),'-ISB','-X','pycache_prefix=/dev/null',str(link),str(dest),'wave']

def open_service(dest,exe):
    system=system32()
    env=device_environment(system)
    with ExitStack() as locks:
        link=prepare_link(dest,locks)
        # On Windows /dev/null resolves under the working drive. Refuse an
        # existing cache directory there instead of trusting stale bytecode.
        if os.name=='nt' and os.path.lexists(Path(dest.anchor)/'dev'/'null'):
            raise SetupProblem('系统缓存位置冲突，已停止连接。')
        process=sp.Popen(link_arguments(exe,link,dest),cwd=dest,stdin=sp.PIPE,
            stdout=sp.PIPE,stderr=sp.DEVNULL,env=env,close_fds=True,creationflags=sp.CREATE_NO_WINDOW)
        try:child=PipeService(process)
        except Exception:
            process.kill();process.wait(timeout=2);raise
        child.link_lock=locks.pop_all()
        return child

def validate_service(service,initial=False):
    # A second consumer may see active sources, but never an existing grant
    # or a connected device in this new session.
    with service.lock:
        health=service.command('health',timeout=20 if initial else 2)
        if (not isinstance(health,dict) or health.get('version')!=VERSION or health.get('protocol')!=PROTOCOL
                or type(health.get('pid')) is not int or health['pid']<=0 or health['pid']==service.pid
                or type(health.get('client_pid')) is not int or health['client_pid']!=service.pid
                or service.pid!=service.process.pid or service.process.poll() is not None
                or not isinstance(health.get('instance'),str) or not re.fullmatch('[a-f0-9]{32}',health['instance'])
                or not re.fullmatch('[a-f0-9]{64}',LINK_SHA256) or health.get('link_sha256')!=LINK_SHA256
                or any(type(health.get(k)) is not int or health[k]<0 for k in ('devices','active_sources'))
                or (initial and health['devices']!=0)):
            raise SetupProblem('设备组件版本、来源或进程不匹配，请重新连接。')
        identity=health['pid'],health['instance']
        if service.server_identity is not None and service.server_identity!=identity:
            raise SetupProblem('共享设备服务已重启，请重新连接并授权。')
        if service.command('list') not in (['virtual','virtual2'],['virtual','virtual2','musmet']):
            raise SetupProblem('设备来源清单不匹配。')
        state=service.status()
        if (not isinstance(state,dict) or type(state.get('ready')) is not bool or type(state.get('replay_available')) is not bool
                or (initial and (state['ready'] or state.get('connected') is not False or state.get('device_id')))):
            raise SetupProblem('设备组件启动状态异常，请重试。')
        service.server_identity=identity

@contextmanager
def cancellable_lock(lock,cancel):
    deadline=time.monotonic()+10
    while not lock.acquire(timeout=.05):
        checkpoint(cancel)
        if time.monotonic()>deadline:raise SetupProblem('上次连接尚未结束，请稍后重试。')
    try:
        checkpoint(cancel)
        yield
    finally:lock.release()

# The old console and device broker intentionally share a physical acquisition lock.
# Do not interfere with a healthy v2 service or stop an unrelated old session.
LEGACY_BUSY='原设备页正在使用采集服务。请先确认没有其他应用需要它，再停止原采集并在这里重试。'
LEGACY_UNKNOWN='采集服务正在使用中。请等原应用结束采集后重试，无需重新安装。'

def acquisition_busy(home):
    import errno,msvcrt
    base=home/'.quanyu-eeg'
    folder=base/'runtime'
    path=folder/'owner.lock'
    try:
        for p in (base,folder,path):safe(p)
        # A stale pathname is normal. Only contention on the live byte counts.
        with path.open('r+b',buffering=0) as fd:
            fd.seek(0)
            try:msvcrt.locking(fd.fileno(),msvcrt.LK_NBLCK,1)
            except OSError as exc:return exc.errno in (errno.EACCES,errno.EDEADLK,errno.EAGAIN)
            fd.seek(0)
            msvcrt.locking(fd.fileno(),msvcrt.LK_UNLCK,1)
    except (SetupProblem,OSError):pass
    return False

def legacy_console(home,open_page=False):
    # Use only the existing desktop's UI protocol. No grants, raw signal or cancellation.
    # Never follow redirects, accept a command/host, or copy secrets into the browser.
    root=home/'.quanyu-eeg'
    folder=root/'links'
    record=folder/'service.json'
    if not acquisition_busy(home):return False
    try:
        for p in (root,folder,record):safe(p)
        if not record.is_file() or record.stat().st_size>2048:return False
        with record.open('rb') as f:info=strict_json(f.read(2049))
        if type(info)!=dict or info.get('protocol')!='omni.local.v3':return False
        port=info.get('port')
        discovery=info.get('discovery')
        if type(port)!=int or not 1024<=port<=65535:return False
        if type(discovery)!=str or not re.fullmatch('[A-Za-z0-9_-]{43,64}',discovery):return False
        def request(method,path,body=None):
            conn=http.client.HTTPConnection('127.0.0.1',port,timeout=1.6)
            try:
                conn.request(method,path,body,{'X-Discovery':discovery})
                res=conn.getresponse()
                if res.status!=200:return None
                data=res.read(4097)
                return strict_json(data) if len(data)<=4096 else None
            finally:conn.close()
        state=request('GET','/v1/info')
        if (type(state)!=dict or state.get('protocol')!='omni.local.v3' or state.get('playback') is not False
                or not state.get('active')):return False
        if not open_page:return True
        if not acquisition_busy(home):return False
        return request('POST','/v1/settings',b'{"source":null}')=={}
    except (OSError,http.client.HTTPException,ValueError,TypeError,SetupProblem,RecursionError):return False

class SharedDevice:
    def __init__(self):
        self.user=Path(os.environ['LOCALAPPDATA'])/'OmniRuntime'
        self.service=None
        self.discovery=''
        self.approved=False
        self.closed=False
        self.start_lock=threading.Lock()
        self.attempt_lock=threading.Lock()
        self.attempt=None
    def inspect_async(self):
        # Passive discovery only. Never take the device lease while browsing.
        def run():
            try:
                def waiting(msg):self.discovery='设备组件正在准备中。'
                with ExitStack() as stack:path=provision(self.user,False,threading.Event(),waiting,stack)
                self.discovery='设备组件已安装。' if path else '首次需下载约 14 MB 的依赖。'
            except SetupProblem as ex:self.discovery=str(ex)
            except Exception:self.discovery='请在硬件页检查设备组件。'
        threading.Thread(target=run,daemon=True).start()
    def reuse(self):
        if not self.service:return False
        try:validate_service(self.service)
        except Exception:
            stale,self.service=self.service,None
            self.discovery='设备组件未响应，请重新连接。'
            try:stale.close()
            except Exception:pass
            return False
        return True
    def ensure(self,approved,cancel,notify):
        with self.attempt_lock:
            checkpoint(cancel)
            if self.closed:raise SetupProblem('已取消连接。')
            if self.attempt is not None and self.attempt is not cancel:self.attempt.set()
            self.attempt=cancel
        with cancellable_lock(self.start_lock,cancel):
            if self.service:
                if not self.reuse():raise SetupProblem(self.discovery)
                checkpoint(cancel)
                return True
            with ExitStack() as stack:
                notify('正在复用本机 Python %s.%s…' % sys.version_info[:2])
                exe=checked_python(stack)
                checkpoint(cancel)
                dest=provision(self.user,approved,cancel,notify,stack)
                if dest is None:return None
                checkpoint(cancel)
                notify('正在启动设备组件…')
                checkpoint(cancel)
                service=open_service(dest,exe)
                try:
                    notify('正在确认设备组件可用…')
                    validate_service(service,initial=True)
                    with self.attempt_lock:
                        checkpoint(cancel)
                        if self.closed or self.attempt is not cancel:raise SetupProblem('已取消连接。')
                        self.service=service
                        self.discovery='设备组件已就绪。'
                except Exception:
                    service.close()
                    if not cancel.is_set() and os.name=='nt' and acquisition_busy(Path.home()):
                        raise SetupProblem(LEGACY_BUSY if legacy_console(Path.home()) else LEGACY_UNKNOWN) from None
                    raise
                return True
    def status(self):
        return self.command('status') or dict(connected=False,ready=False,label='',history=[],reason='请重新连接设备',overall='未连接')
    def command(self,op,key=''):
        service=self.service
        if not service:return None
        try:
            result=service.command(op,key)
            if op=='event' and service.stream_error:self.discovery=str(service.stream_error)
            return result
        except PermissionError:return None
        except SetupProblem as ex:
            if self.service is service:self.service=None
            service.close()
            self.discovery=str(ex)
            return None
    def abort_prompt(self):
        # No active game while the user is approving device discovery. The
        # only process we may terminate is our own client.
        with self.attempt_lock:
            child,self.service=self.service,None
        if child:
            if child.process.poll() is None:child.process.terminate()
            child.close()
    def close(self):
        with self.attempt_lock:
            self.closed=True
            if self.attempt is not None:self.attempt.set()
            service,self.service=self.service,None
        if service:
            # The service is a private child. Do not block host shutdown on a
            # pending native prompt. No grants are active in management mode.
            if service.pending.is_set() and service.process.poll() is None:service.process.terminate()
            try:service.command('revoke')
            except SetupProblem:pass
            finally:service.close()

if __name__=='__main__':
    device=SharedDevice()
    try:main(device)
    except Exception:c.windll.user32.MessageBoxW(None,'启动失败，请确认安装完整和设备服务版本兼容。','Wave',16)
    finally:device.close()
