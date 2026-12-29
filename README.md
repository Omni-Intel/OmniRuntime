# OmniRuntime

**让多款应用共享一台脑电设备，任意本机应用都能读取正在共享的指标。** 例如，用户在 Wave 打开一个游戏，同时在 Skill 预览另一个作品。两者可共用一次采集，关掉预览后游戏仍可继续。换一台设备时，两个应用也能各自使用不同的信号源。

Runtime 在本机管理设备发现、连接、点位与质量检查，并把获准的控制事件或指标交给应用。游戏可以只读取一个 0–1 的控制值。原始脑电默认留在本机，应用 API 1.0 不提供原始样本。

## 先选入口

- **使用应用**　从 Wave 的设备页选择真实头环，确认系统权限、佩戴点位和信号质量，再决定是否允许当前作品读取控制事件。没有设备时，可主动选择模拟设备。不会因连接失败自动切换。
- **创作作品**　由 [OmniSkill](https://github.com/Omni-Intel/OmniSkill/releases/tag/omni-eeg-20261229-api1-reader) 创建声明式作品，应用不打包驱动或启动第二个采集服务。请核对宿主明确支持 API 1.0。
- **开发自己的客户端**　下方 SDK 提供可运行的受限示例、Python 接口、连接器和 JSON Schema。用 reader 读取已有数据，无需登记或应用签名。example 仅用于模拟演示。

## 下载与安装

| 文件 | 用途 | 当前状态 |
|---|---|---|
| [下载 Mac 安装助手](https://github.com/Omni-Intel/OmniRuntime/releases/download/v2026.12.29.3/OmniRuntime-Mac-2026.12.29.3.zip) | Apple 芯片 · 设备引擎 2026.12.29.3 | 本地临时签名，未公证 |
| [下载 Windows 安装助手](https://github.com/Omni-Intel/OmniRuntime/releases/download/v2026.12.29.3/OmniRuntime-Windows-2026.12.29.3.zip) | Windows x64 · 同一引擎版本 | 缺少发行签名 |
| [下载 API 1.0 开发包](https://github.com/Omni-Intel/OmniRuntime/releases/download/api-v1.0-preview.2/OmniRuntime-API-1.0-preview.2.zip) | `OmniRuntime-API-1.0-preview.2.zip` · 两平台共用 | 开发者预览 2。解压前核对下方 SHA-256 |

**已公开的两个安装助手只提供引擎安装入口，不含 API 1.0 连接器。** 首次安装会被发行者校验拦截。请保留系统保护，等待签名版本。已经具备完整引擎和受信 CPython 3.12 的电脑可以直接复用。缺少其中一项时停止，无需手工补装 Python。现阶段未完成 Windows 实机、真实头环和独立签名应用正向验证。

1. 在 [引擎预发布页](https://github.com/Omni-Intel/OmniRuntime/releases/tag/v2026.12.29.3) 核对平台和版本。安装由受信宿主在用户确认后执行。不要自行解包引擎到安装目录。
2. 开发者取得独立 SDK 后，用 macOS 的 `shasum -a 256 文件名` 或 Windows PowerShell 的 `Get-FileHash 文件名 -Algorithm SHA256` 核对下方摘要。解压到空目录，进入 `OmniRuntime-API-1.0`。没有该附件时先停止，不要仅用引擎包运行示例。
3. 在已有的受信环境运行以下命令。第一条只检查开发包，第二条连接本机服务并显示版本，第三条才询问是否演示。

**macOS**

```sh
python3.12 -ISB example.pyc verify
python3.12 -ISB example.pyc status
python3.12 -ISB example.pyc play
```

**Windows PowerShell**　将变量设为已有的受信 Python 3.12 解释器完整路径。以下路径仅为示例。

```powershell
$Python = 'C:\Program Files\Python312\python.exe'
& $Python -ISB example.pyc verify
& $Python -ISB example.pyc status
& $Python -ISB example.pyc play
```

`verify` 显示 `SDK OK` 只说明开发包通过检查。`status` 成功时会显示 `Runtime 2026.12.29.3 API 1.0 已选设备 0`。运行 `play` 时，输入 `virtual` 才选择模拟设备 A，输入 `allow` 才授予本示例 30 秒的控制许可。看到一条带 `source: virtual` 的有效事件后，示例会撤销许可并释放连接。任一步都可以取消。

## 读取 Runtime 已有数据

任何同一系统用户下的本机应用都可用 `omni.reader()`，无需申请应用资格或逐个授权。只要采集源正在运行，其他本机程序也能读取其技术指标，请在不希望继续共享时停止采集。读取方不能保持已被采集方释放的设备继续运行。没有源时返回空列表，不会代选虚拟设备。启用蓝牙采集仍由用户和操作系统控制。

把以下代码存为 SDK 目录中的 `read_active.py`，在已有的受信环境运行 `python3.12 -ISB read_active.py`。使用同版连接器的采集端须已启动。多源时交给用户选择。

```python
import sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import omni

with omni.reader() as api:
    sources = api.sources()
    if not sources:
        raise SystemExit("Runtime 暂无正在运行的信号源")
    source = sources[0] if len(sources) == 1 else input(f"选择信号源 {sources} > ")
    stream = api.follow(source)
    print(api.status()["provenance"])
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        try:
            event = stream.next(250)
        except omni.RuntimeFault as err:
            if err.code not in ("CALIBRATING", "NO_NEW_EVENT"):
                raise
            time.sleep(0.1)
            continue
        print({m["id"]: m["value"] for m in event["metrics"] if m["available"]})
        break
    else:
        print("没有收到合格的新窗口")
```

指标包括信号初筛、首通道相对 α 功率及与本次基线的差值。基线未就绪时忽略差值。不推断情绪或专注。真实来源为 sdk，当前 .3 采集组件尚缺发行配置和可信点位握手，真实头环链路未通过验收。

## 调用 API 1.0 · 模拟控制示例

下面的示例与 `play` 使用同一服务。将代码保存为开发包目录下的 `first_event.py`，用上面的受信解释器和 `-ISB first_event.py` 运行。示例身份由连接器绑定，不能扫描硬件，不能读取其他作品的数据。

```python
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from omni import example, RuntimeFault

with example() as api:                         # 发现服务并协商版本
    print(api.info["api_version"])
    if input("输入 virtual 选择模拟设备 A > ").strip() != "virtual":
        raise SystemExit("已取消")
    try:
        device = api.connect("virtual")
        if not device.get("ready") or not device.get("mapping_confirmed"):
            raise SystemExit("请检查信号和点位")
        api.open()                            # 绑定本次应用会话
        allowed = input("允许读取 30 秒控制事件？输入 allow > ").strip() == "allow"
        if not allowed:
            raise SystemExit("未授权")
        api.authorize(consent=allowed, seconds=30)
        stream = api.subscribe()
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            try:
                event = stream.next(wait_ms=100)
            except RuntimeFault as error:
                if error.code == "NO_NEW_EVENT":
                    continue
                raise
            if not event["abstain"] and event["remaining_ms"] > 0:
                print(event["source"], event["state"], event["value"])
                break
        else:
            print("未收到有效事件")
    finally:
        if not api.closed:
            api.revoke()
            api.release()
```

### 需要主动管理设备的宿主如何接入

宿主核验安装目录、发行者和连接器摘要后，通过私有双向标准流启动 `runtime_link.pyc`。参数依次为已核验的引擎目录和 `app`，受信 CPython 3.12 使用 `-ISB -X pycache_prefix=/dev/null`。Python 调用方用 `Client(reader, writer)`，其余语言按开发包内 `api-1.schema.json` 收发 UTF-8 JSON，每行一个对象。标准输入写请求，标准输出读应答。无须寻找 HTTP 端口。

要主动管理蓝牙设备的独立 macOS 宿主须由系统管理员登记实际签名、Team ID、应用 ID 和二进制摘要，由服务核对运行中的身份。Windows 独立原生登记尚未开放。受管作品由宿主校验原包与目录合同，绑定应用 ID、版本和 SHA-256。请勿把应用自报的 ID 或示例身份当作授权。

首个请求如下，后续 id 逐次加一。应答包含相同的 api 和 id，以及 result 或 error。接口版本与引擎发布版本分开管理。

```json
{"api":"1.0","id":1,"method":"runtime.negotiate","params":{"versions":["1.0"]}}
```

| 操作 | 方法与约束 |
|---|---|
| 查能力 | `runtime.health`、`runtime.capabilities`、`metrics.list`。查状态不代表已连接 |
| 找设备 | 可信前台在本人同意后发起 `devices.scan.start`。用返回的 job 作为 key 查询 `devices.scan.results` 或取消扫描。`devices.list` 只列主动备选来源 |
| 连接与检查 | 向 `devices.connect` 提交用户选定的 key。通过 `devices.status`、`devices.quality` 核实点位、采样率和通道质量。需要时由本人核对后 `devices.confirmMapping` |
| 按用途授权 | `sessions.open` 后用 `permissions.request`。游戏申请 `play` 和 `control.read`，反馈申请 `feedback` 和 `metrics.read`。一次仅一种权限，1–900 秒，有明确同意才能传 consent=true |
| 读取事件 | `streams.subscribe` 取得订阅标识。`streams.next` 携带 key、subscription、上一次序号 after 和最多 500 毫秒的 wait_ms。只消费最新、未过期、未拒识的结果 |
| 结束 | `streams.unsubscribe` 结束订阅，`permissions.revoke` 撤权，`sessions.close` 结束作品，`devices.release` 释放本连接的设备引用。最后一个使用方离开才停止该采集源 |

控制事件最长有效 450 毫秒，停读超过 2 秒需重新授权。遇到拒识、过期或断流立即清除旧动作。反馈指标目前只在模拟和公开回放上验证，包括信号初筛、相对 α 功率和基线变化。置信度未知时为 null，不能据此宣称识别了情绪。

| 提示 | 处理 |
|---|---|
| ENGINE_MISSING 或 HOST_UNAVAILABLE | 核实已有引擎和系统环境。签名受阻时停止 |
| KIT_MISMATCH 或 INCOMPATIBLE | 停止，核对开发包的 SHA-256、协议和宿主版本 |
| NOT_AUTHORIZED、REVOKED 或 EXPIRED | 请本人核对应用和用途，重新确认后再读取 |
| DISCONNECTED、STALE 或 QUALITY_INSUFFICIENT | 停止动作，检查设备和佩戴质量，恢复后再授权 |

## SHA-256

```text
b0fb634f09983df64f6f762eae2ffd1f233dc2437b79e9112d54ecf2ed0bf17d  OmniRuntime-Mac-2026.12.29.3.zip
b8617279a94c87e3887a831fa5e8b3d3270293b454f2c28c28025fe25cabc713  OmniRuntime-Windows-2026.12.29.3.zip
4ff6e0fdf799175e00f50810f871030541d9f93ea7e97b374de1ae45636e5083  OmniRuntime-API-1.0-preview.2.zip
```

## 公开回放来源

MUSMET – Multimodal dataset in VR，Rupert Ortner 与 Guger Technologies (Austria)。[原始记录](https://doi.org/10.5281/zenodo.18642655) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。取自 Relaxed V1，跳过前 10 秒，截取 60 秒，8 通道、250 Hz，由 BDF 转换。仅用于回放与质量演示。
