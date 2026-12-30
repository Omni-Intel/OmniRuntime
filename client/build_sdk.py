"""Private release assembly. Compile a narrow, deterministic developer preview.
No installer, setup override, Python runtime, driver or private source in the kit.
"""
from pathlib import Path
import argparse
import hashlib
import json
import py_compile
import shutil
import sys
import tempfile
import zipfile

HERE = Path(__file__).resolve().parent
NAME = 'OmniRuntime-API-1.0-preview.2.zip'
MODE = py_compile.PycInvalidationMode.CHECKED_HASH


def compile_one(source, output):
    if sys.implementation.name != 'cpython' or sys.version_info[:2] != (3,12):
        raise SystemExit('Requires CPython 3.12 on the build machine.')
    py_compile.compile(str(source), cfile=str(output), dfile='omni/'+source.name,
                       doraise=True, optimize=0, invalidation_mode=MODE)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def package(destination):
    with tempfile.TemporaryDirectory() as folder:
        root=Path(folder)
        for name in ('runtime_link','python_host','trusted_host','runtime_binding'):
            compile_one(HERE/(name+'.py'),root/(name+'.pyc'))
        for name in ('runtime-lock.json','api-1.schema.json'):
            shutil.copyfile(HERE/name,root/name)
        pins={p.name:sha(p) for p in sorted(root.iterdir())}
        with tempfile.TemporaryDirectory() as src:
            wrapper=Path(src)/'omni.py'
            text=(HERE/'omni.py').read_text()
            if text.count('_KIT = None')!=1:
                raise ValueError('SDK pins missing')
            wrapper.write_text(text.replace('_KIT = None','_KIT = '+repr(pins)))
            compile_one(wrapper,root/'omni.pyc')
            example=Path(src)/'example.py'
            example.write_text((HERE/'example.py').read_text().replace('SDK_HASH_TO_BIND',sha(root/'omni.pyc')))
            compile_one(example,root/'example.pyc')
        (root/'GUIDE.md').write_bytes((HERE/'GUIDE.md').read_bytes())
        table={p.name:sha(p) for p in sorted(root.iterdir())}
        (root/'SHA256SUMS').write_text(''.join(h+'  '+n+'\n' for n,h in table.items()))
        with zipfile.ZipFile(destination,'x') as z:
            for p in sorted(root.iterdir()):
                data=p.read_bytes()
                if p.suffix not in {'.pyc','.json','.md'} and p.name!='SHA256SUMS':
                    raise ValueError(p.name)
                if any(s in data for s in (b'/Users/',b'/private/tmp/',b'BEGIN PRIVATE KEY')):
                    raise ValueError('private content in '+p.name)
                spec=zipfile.ZipInfo('OmniRuntime-API-1.0/'+p.name,(2026,12,29,0,0,0))
                spec.create_system=3
                spec.external_attr=0o100644<<16
                z.writestr(spec,data,compress_type=zipfile.ZIP_DEFLATED,compresslevel=9)
        print(json.dumps(dict(name=destination.name,sha256=sha(destination),files=table),indent=2))


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('output',type=Path)
    parser.add_argument('--connector-only', action='store_true')
    args=parser.parse_args()
    if args.output.exists():
        parser.error('use a new output')
    if args.connector_only:
        compile_one(HERE/'runtime_link.py',args.output)
        print(sha(args.output))
    else:
        package(args.output)
