# OmniRuntime 2026.12.29.6 · 本机设备组件

通过 [Wave 测试商店](https://wave-test.aicompare.club/store) 或 [Omni EEG Skill 对话安装](https://github.com/Omni-Intel/OmniSkill/releases/tag/omni-eeg-20261229-runtime6) 使用。首次连接时，配套应用会检查并准备所需文件。日常使用无需手动运行安装助手或寻找解压目录。

- [设备组件包](https://github.com/Omni-Intel/OmniRuntime/releases/download/v2026.12.29.6/OmniRuntime-2026.12.29.6.zip) 供配套宿主自动校验和加载，含设备适配器及固定依赖清单。
- [API 1.0 开发包](https://github.com/Omni-Intel/OmniRuntime/releases/download/v2026.12.29.6/OmniRuntime-API-1.0-preview.3.zip) 供本机应用接入，解压后先读 GUIDE.md。
- Apple 芯片 Mac 使用已有官方 CPython 3.12。Windows x64 支持 CPython 3.12 和 3.13。首次准备需要联网获取已锁定的依赖。同一系统用户下复用一个采集服务，已有采集不会被强行中断。

本版为正式分发包，配套 API 开发包仍为 preview.3。请保留系统保护。Wave 尚未完成发行签名与公证。真实设备连接需要受信宿主、对应驱动和系统授权。本次预览的 Wave 暂不具备直接蓝牙采集的发行者身份。虚拟设备和公开回放由用户主动选择。Windows 原生全流程及真实硬件仍待核验。

连接前请了解共享范围。同一操作系统用户下的本机应用可读取已共享设备的指标。原始脑电留在本机，游戏控制需要单独授权。结束采集即可停止共享。请勿向助手提供真实脑电、个人资料或公司文件。

公开回放署名见包内 musmet/manifest.json。R. Ortner & Guger Technologies (Austria), MUSMET - Multimodal dataset in VR, https://doi.org/10.5281/zenodo.18642655 · CC BY 4.0 https://creativecommons.org/licenses/by/4.0/ （截取 60 秒供回放）

## SHA-256

```text
cae3c2c2cc62fbb172b8a22b336dad93303aeeaf75b225ee3808e1049c079ce7  OmniRuntime-2026.12.29.6.zip
b52dcc8dc1de32304b74f7e84351103e3d96364d36e4801c6da130ca005f6bd2  OmniRuntime-API-1.0-preview.3.zip
```

# OmniRuntime API 1.0 preview.3

本地应用可读取当前系统用户主动共享的设备指标。主程序负责设备操作和界面，SDK 仅连接已经安装的 OmniRuntime 2026.12.29.6。此开发包没有安装向导，不包含解释器或硬件驱动，不会自动采集。

## 选择与已安装组件匹配的目录

- Apple 芯片 Mac 和 Windows x64 的 CPython 3.12 使用本目录。
- Windows x64 的 CPython 3.13 使用子目录 cp313。两种 Windows 解释器并存时，请使用当前已安装引擎对应的版本。
- 保持整个目录的原始文件名。先用官方发布记录中的摘要核对下载包，再检查 SHA256SUMS。运行环境应来自可验证的 Python Software Foundation 发行版。不要关闭系统防护。

使用受信任的宿主以 Python 隔离模式加载匹配目录中的 omni.pyc。示例命令供接入开发者验证。请以已确认的解释器绝对路径代替 python。

```text
python -ISB example.pyc verify
python -ISB example.pyc status
python -ISB example.pyc play
```

verify 只校验开发包，status 连接本机引擎且不选设备。play 仅在手动选择虚拟源并明确授权后读取本次模拟控制事件，结束后释放连接。缺少或损坏配套引擎时，请通过使用相同版本锁的宿主正常准备组件，保留其他应用状态。不要把包文件手动解压到运行目录。

## 在应用内读取

```python
# 经宿主校验并导入 omni 后，在应用会话内执行。
with omni.reader() as api:
    choices = api.available_devices()
    # 应用展示 choices，等待用户明确选择与确认。不可默认选第一项。
    device_id = choose_and_confirm(choices)
    if device_id:
        api.connect(device_id)
        show_quality(api.quality())
```

choose_and_confirm 和 show_quality 由宿主提供。空列表表示没有已共享来源。重新搜索或重开会话时清空选择。读取已有指标无需预登记应用。需要持续指标时可在确认后调用 api.follow(device_id) 并持续轮询返回的订阅 next()。CALIBRATING、NO_NEW_EVENT 时等待新样本，不沿用旧值。断开、过期、拒识、权限变化时清屏并关闭订阅。

控制事件单独按应用和会话授权，不得借用其他应用授权。读取端不启动蓝牙扫描或硬件采集。对真实设备的连接必须由支持该硬件的宿主在用户主动选择后发起，受操作系统权限和点位核验限制。不得把模拟或回放数据标为真人读数。原始信号留在本机。此包未提供独立硬件控制界面或诊断结论。
