# OmniRuntime API 1.0 本地通道候选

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

## 声明通道扩展 · 本地候选

本节仅适用于使用同批连接器的原生采集宿主。公开 preview.4 不含此扩展。作品包的 runtime:2 表示宿主需要支持 v2 作品能力，设备 IPC 仍协商 API 1.0。仅有 .7 引擎不足以运行 v2。禁止修改旧连接器摘要以冒充新能力。不同连接器的服务正在采集时先保留原会话，待用户主动结束后再切换整组宿主。

应用展示搜索结果，用户选中并连接，核对真实佩戴点位。应用校验完整作品包后展示该作品所需的通道、用途、持续时间和退出入口。普通 reader 可读取已共享的技术指标，无需逐应用登记。reader 和 example 不能请求原始通道，模型执行和授权界面都在应用侧。

以下片段在已有设备管理连接 client 上调用。manifest 来自经过校验的原包。应用实现 confirm_local_use 和 consume_local，不向页面、模型服务、日志或网络转发原始数据。

```python
spec = manifest["input"]
live = client.channel_capabilities()
if live["hz"] >= spec["minHz"] and set(spec["sites"]) <= set(live["sites"]):
    if confirm_local_use(manifest, live, seconds=60):
        with client.subscribe_channels(spec, consent=True, seconds=60) as stream:
            while playing():
                try:
                    consume_local(stream.next())
                except omni.RuntimeFault as exc:
                    if exc.code != "NO_NEW_EVENT":
                        raise
                    time.sleep(0.1)
```

通道名使用大写，例如 FP1 对应已确认的 Fp1。reference=device 保持设备原参考，不指定电极或重新参考。channels.subscribe 参数为 input、consent、ttl_seconds（1 至 300 秒），返回本会话 subscription。channels.next 和 channels.revoke 仅接收该 subscription。退出、切换作品、断开、撤销或失效时清空显示和处理缓冲，不自动重新授权。

每次读取最近一秒且不重复的合格窗口，最多 8 个已映射点位，最低频率声明 50–1000 Hz。samples 按点位列出微伏序列，source 区分 sdk 与 virtual。epoch、cursor、hz、quality 和窗口末端 Unix 秒时间估计随帧返回。只提供最新窗口，不能用于无丢帧记录。未满一秒返回 NO_NEW_EVENT，采样率不符返回 INCOMPATIBLE，未确认点位返回 MAPPING_REQUIRED，质量不足返回 QUALITY_INSUFFICIENT。STALE、DISCONNECTED、EXPIRED、REVOKED 后必须停读。当前回放没有可信映射，裸放大器只提供通道质量。新硬件需独立验证协议、固件、单位与接线。
