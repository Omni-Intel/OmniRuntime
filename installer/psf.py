from pathlib import Path
import hashlib,os
def framework_hash(root):
    def walk(base):
        for f in base.iterdir():
            n=f.relative_to(root).as_posix()
            if f.is_symlink():
                if n=='share/doc/python3.12/html' and os.readlink(f)=='../../../Resources/English.lproj/Documentation':continue
                yield n,'link:'+os.readlink(f)
            elif f.is_dir():
                if n=='Resources/English.lproj/Documentation' or n=='lib/python3.12/site-packages' or f.name=='__pycache__':continue
                yield from walk(f)
            elif f.is_file():
                if n in ('bin/pip3','bin/pip3.12'):continue
                yield n,hashlib.sha256(f.read_bytes()).hexdigest()
            else:raise ValueError('不支持的 Python 文件类型')
    return hashlib.sha256(b''.join((n+'\0'+h+'\0').encode() for n,h in sorted(walk(root)))).hexdigest()
