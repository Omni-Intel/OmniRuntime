"""Build a time-limited release envelope. Use only an approved release signing key."""
import base64,hashlib,json,sys,subprocess,time,zipfile
from pathlib import Path as P
if __name__=='__main__':
 installer,binding,key,dest=map(P,sys.argv[1:])
 b=json.loads(binding.read_bytes());v=b['version']
 platform={'Mac':'mac-arm64','Windows':'windows-x64'}[b['platform']]
 assert b['api']=='1.0'
 prefix=f'OmniRuntime-{v}-{platform}'
 if platform=='mac-arm64':
  out=dest/(prefix+'.zip')
  with zipfile.ZipFile(out,'w',compression=zipfile.ZIP_DEFLATED) as z:
   z.write(installer,'runtime-install')
 else:
  out=dest/(prefix+'.exe')
  out.write_bytes(installer.read_bytes())
 issued=int(time.time())
 data=json.dumps(dict(schema='omni.runtime.latest/1',api='1.0',version=v,platform=platform,issued=issued,expires=issued+604800,manifest=b['manifest'],relay=b['relay'],size=out.stat().st_size,sha256=hashlib.sha256(out.read_bytes()).hexdigest()),sort_keys=True,separators=(',',':')).encode()
 sig=subprocess.check_output(['/usr/bin/openssl','dgst','-sha256','-sign',key],input=data)
 def enc(b):return base64.b64encode(b).decode()
 (dest/f'omni-runtime-api1-{platform}.json').write_text(json.dumps(dict(payload=enc(data),signature=enc(sig))))
