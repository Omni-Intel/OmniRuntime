# OmniRuntime API 1.0 本地通道候选

本地应用可读取当前系统用户主动共享的设备指标。主程序负责设备操作和界面，SDK 按 API 1.0 协商本机可信服务，应用无需指定发行号。此开发包没有安装向导，不包含解释器或硬件驱动，不会自动采集。

## 使用经过验证的 SDK

- 本离线工程候选仅供 Apple 芯片 Mac 和 CPython 3.12 使用。Windows 不在此候选内。
- 保持整个目录的原始文件名。先用本次冻结清单中的摘要核对本地包，再检查 SHA256SUMS。运行环境应来自经校验的随包解释器或 Python Software Foundation 发行版。不要关闭系统防护。

使用受信任的宿主以 Python 隔离模式加载匹配目录中的 omni.pyc。示例命令供接入开发者验证。请以已确认的解释器绝对路径代替 python。

```text
python -ISB example.pyc verify
python -ISB example.pyc status
python -ISB example.pyc play
```

verify 只校验开发包，status 连接本机引擎且不选设备。play 仅在手动选择虚拟源并明确授权后读取本次模拟控制事件，结束后释放连接。缺少或损坏配套引擎时，请通过可信宿主正常准备组件，保留其他应用状态。不要把包文件手动解压到运行目录。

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

本节仅适用于使用同批连接器的原生采集宿主。公开 preview.4 不含此扩展。作品包的 runtime:2 表示宿主需要支持 v2 作品能力，设备 IPC 仍协商 API 1.0。请用同批引擎与连接器确认通道能力。禁止修改旧连接器摘要以冒充新能力。不同连接器的服务正在采集时先保留原会话，待用户主动结束后再切换整组宿主。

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

从当前授权独立游标读取下一段连续窗口。input.window_ms 可选整数 20–1000 毫秒，省略为 1000；实际采样率乘窗口时长必须恰为整数样本数，否则拒绝。runtime.capabilities.channels 的 window_ms_configurable、window_ms_min、window_ms_max、window_exact_samples 与 stream_policy 描述本连接实际能力，不按引擎版本推断。每点样本数为 hz × window_ms / 1000，不重采样。最多 64 个已映射点位，每帧总样本数不超过 8192。例如 32 导 500 Hz 或 64 导 250 Hz 可用 100 毫秒窗口。最低频率声明 50–1000 Hz。samples 按点位列出微伏序列，source 区分 sdk 与 virtual。epoch、cursor、hz、quality 和窗口末端 Unix 秒时间估计随帧返回。timestamp 基于最新采样到达时刻及已知采样率推算队列中的窗口末端，不是硬件测量时钟。保留已有五秒缓冲；窗口末端超过一秒、游标被覆盖或丢失连续数据返回 STALE 并撤销订阅，不追赶跳帧。不能用于无丢帧记录。未满约定窗口返回 NO_NEW_EVENT，采样率不符返回 INCOMPATIBLE，未确认点位返回 MAPPING_REQUIRED，质量不足返回 QUALITY_INSUFFICIENT。STALE、DISCONNECTED、EXPIRED、REVOKED 后必须停读。当前回放没有可信映射，裸放大器只提供通道质量。新硬件需独立验证协议、固件、单位与接线。

## 接入约定
应用、作品、模型及 Agent 只声明标准 API 版本、需要的方法和数据能力，包括点位、单位、参考、质量、采样率和窗口。禁止按引擎发行号、目录名、包摘要、日期或某款设备推断兼容性，禁止要求应用随兼容引擎升级而重发。宿主先发现本机可信服务，协商 runtime.negotiate，再核对该角色可用能力和所选设备的实际状态。能力缺失说明具体缺项，禁止静默切源或降级。

仅安装、更新、完整性和服务归属校验、审计与冻结证据可使用精确版本和摘要。可信安装层负责验证签发的本机绑定、组件清单、宿主及中继，拒绝篡改和跨实例冒用。发行签发不授予任何应用设备权限。不得新增逐应用读取审批。保留用户选择设备、明确原始数据授权、撤权、默认本地和同一实例复用。已有相容组件不重复安装，不打断活动连接。

本机登记由安装器维护。无登记时仅可使用经过验证的安装引导包。签发材料缺失一半、签名无效或文件不符时停止并提示修复。此候选的验签密钥仅供本地验证，不能用于正式发行。

内部候选的复用和自动安装协议见 [安装通道](../installer/latest/README.md)。
