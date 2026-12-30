# OmniRuntime 2026.12.29.7 · 本机设备组件

[下载 Wave](https://wave-test.aicompare.club/store) 或 [复制 Omni EEG Skill 安装指令](https://github.com/Omni-Intel/OmniSkill#readme)。首次使用时，应用会检查并准备匹配的组件。同一系统用户的多个应用共用采集服务，已有采集不会被强行中断。

- [设备组件包](https://github.com/Omni-Intel/OmniRuntime/releases/download/v2026.12.29.7/OmniRuntime-2026.12.29.7.zip) 供应用自动校验和加载，无需手动解压或运行安装助手。
- [API 1.0 开发包 preview.4](https://github.com/Omni-Intel/OmniRuntime/releases/download/v2026.12.29.7/OmniRuntime-API-1.0-preview.4.zip) 供开发者接入，解压后先读 GUIDE.md。
- Apple 芯片 Mac 使用 CPython 3.12，Windows x64 支持 CPython 3.12 和 3.13。首次准备需要联网获取已锁定的依赖。

## 连接设备

在 Wave 前台主动搜索蓝牙设备。首次搜索需要联网核对[本版本的 Wave 文件摘要](https://github.com/Omni-Intel/OmniRuntime/blob/main/hosts/2026.12.29.7.json)。如果网络中断或客户端版本不匹配，搜索将停止。请检查网络、确认打开的是配套 Wave，再重试。

搜索不会自动连接。请核对设备型号与标识，主动选择并确认连接，按系统提示授予蓝牙权限。Wave 的设备搜索不依赖发行证书，仍须校验宿主文件和系统权限。请保留系统安全保护。Windows 实机全流程和真实蓝牙设备连接仍待验证。

虚拟设备和公开回放由用户主动选择。同一系统用户下的本机应用可读取已共享设备的指标。原始脑电留在本机，游戏控制需要单独授权。停止采集即可结束共享。请勿向助手提供真实脑电、个人资料或公司文件。

公开回放署名见包内 dist/musmet/manifest.json。R. Ortner & Guger Technologies (Austria), MUSMET - Multimodal dataset in VR, https://doi.org/10.5281/zenodo.18642655 · CC BY 4.0 https://creativecommons.org/licenses/by/4.0/ （截取 60 秒供回放）

## SHA-256

```text
c50996f7a3c29d342ecd14bc6201e0e7d7963658043341ec6a6b70d6483f8e47  OmniRuntime-2026.12.29.7.zip
c836c1bae69bb28c80d204745a8161d90de70743dad6e7b01638c04f0216452c  OmniRuntime-API-1.0-preview.4.zip
```

# OmniRuntime API 1.0 preview.4

本地应用可读取当前系统用户主动共享的设备指标。主程序负责设备操作和界面，SDK 仅连接已经安装的 OmniRuntime 2026.12.29.7。此开发包没有安装向导，不包含解释器或硬件驱动，不会自动采集。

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

## 开发分支 · 随应用分发模型

应用负责让用户选择设备、确认连接与本地使用范围。Runtime 按真实映射提供所选通道的时间、质量、采样率和微伏样本。计算规则和权重由应用携带，受限宿主在本机解释执行。旧版控制事件继续供 v1 作品使用。公开 preview.4 尚不含此扩展，接入条件、订阅和撤销见[候选 SDK 指南](client/GUIDE.md)。

## 作者自编应用 · Mac 内部候选

[虚拟信号接口](client/SIGNALS.md)让应用声明所需通道或点位、最低频率和收包节奏。开发者在自己的项目中编写页面、交互、推理、处理窗口和素材加载代码。预览宿主只在用户主动选择和授权后投递模拟信号。该能力随候选 Wave 提供，未发布到前述下载链接。
