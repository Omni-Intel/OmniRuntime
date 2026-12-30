"""Read-only checks and an opt-in application API walkthrough."""
import argparse
import hashlib
from importlib.machinery import SourcelessFileLoader
import json
from pathlib import Path
import sys
import time
from types import ModuleType

def main():
    args=argparse.ArgumentParser(description='OmniRuntime API 1.0')
    args.add_argument('command',choices=('verify','status','play'))
    mode=args.parse_args().command
    path=Path(__file__).resolve().with_name('omni.pyc')
    if (not sys.flags.isolated or not sys.flags.no_site or not sys.dont_write_bytecode
            or path.is_symlink() or not path.is_file() or getattr(path.lstat(),'st_file_attributes',0)&1024
            or hashlib.sha256(path.read_bytes()).hexdigest()!='SDK_HASH_TO_BIND'):
        sys.exit('KIT_MISMATCH · 请从已核验的 SDK 目录以 -ISB 启动。')
    omni=ModuleType('omni')
    omni.__file__=str(path)
    SourcelessFileLoader('omni',str(path)).exec_module(omni)
    try:
        omni.verify_kit()
        print('SDK OK · API 1.0 · 未采集')
        if mode=='verify':
            return
        with omni.example() as api:
            print('Runtime',api.info['version'],'API',api.info['api_version'],'已选设备',api.info['devices'])
            if mode=='status':
                return
            print('真实设备请在已获授权的受信宿主中扫描。此示例仅演示模拟控制。')
            if 'virtual' not in api.call('devices.list'):
                sys.exit('UNSUPPORTED')
            if input('输入 virtual 主动选择模拟设备 A，其他输入退出 > ').strip()!='virtual':
                print('已取消，未连接')
                return
            try:
                state=api.connect('virtual')
                if state.get('provenance')!='virtual' or not state.get('mapping_confirmed') or not state.get('ready'):
                    sys.exit('QUALITY_INSUFFICIENT')
                print('模拟设备 A',state['hz'],'Hz',state['overall'])
                api.open()
                if input('同意此示例在 30 秒内读取控制事件？输入 allow 确认 > ').strip()!='allow':
                    print('未授权，不读取事件')
                    return
                api.authorize(consent=True,seconds=30)
                sub=api.subscribe()
                deadline=time.monotonic()+20
                while time.monotonic()<deadline:
                    try:event=sub.next()
                    except omni.RuntimeFault as e:
                        if e.code=='NO_NEW_EVENT':continue
                        raise
                    if not event['abstain']:
                        print(json.dumps({k:event[k] for k in ('schema','source','state','value','abstain')}))
                        break
                else:sys.exit('NO_USABLE_EVENT')
            finally:
                if not api.closed:
                    api.revoke()
                    api.release()
                    if api.call('devices.status')['connected']:
                        sys.exit('RELEASE_FAILED')
                    print('已撤权并释放本次连接')
    except omni.RuntimeFault as e:
        sys.exit(e.code+' · 已停止。请检查安装、签名、版本与本机权限。')
    except (KeyboardInterrupt,EOFError):
        sys.exit('已取消。')
    except (OSError,ValueError,RuntimeError):
        sys.exit('HOST_UNAVAILABLE · 无法核验已安装的设备组件或系统环境，已停止。')


if __name__=='__main__':
    main()
