# 本机应用 API 1.0 · 候选契约

第三方开发者可以通过 Skill 的声明式工程创建作品。平台校验内容，Wave 或 Skill 负责原生权限和连接。应用只消费获准的控制事件。同一型号、同一台设备的第二个应用加入同一采集源，切换设备或撤销其中一个应用不会替其他应用操作。

## 任意本机应用读取

同一系统用户的任意应用均可使用 SDK `omni.reader()`，无需应用登记、签名或逐一同意。独立标准流角色为 reader。依次调用 runtime.negotiate、devices.list、devices.connect、sessions.open 和 streams.subscribe。使用协商结果的 release 作为 key。SDK 的 follow(source) 封装后三步。读取活动源的状态、质量和三项技术指标。订阅最长 900 秒。采集停止即断流，不能延长设备占用，不能操作硬件或读取原始样本。应用自行停止仅影响自己的订阅。受管游戏操作与主动管理设备的规则另列。

## 信任边界

- 宿主检查安装清单、受信解释器和连接器摘要。连接器在当前系统用户目录中查找已核验的本机服务，持锁完成首次启动。macOS 使用 Unix 域套接字，Windows 使用命名管道。服务校验操作系统对端与单次握手，最多同时保留 32 条连接，最后一个调用方离开约 6 秒后退出。安装目录、进程号与共享服务记录都不属于业务 API。
- 作品身份为 `应用ID/语义版本/原包SHA256`。目录合同、上架状态、原包和许可均由可信宿主核对，重新运行时仍需查验。声明包不获得管道、授权票据、蓝牙地址或原始信号。本地未发布工程只在作者主动打开的沙箱内预览。宿主进程的本地信任及同一系统用户的权限是安全边界，不提供针对已控制系统账号的恶意代码的隔离保证。
- 独立原生客户端使用 `app` 角色，只接受结构化 API。macOS 服务核对内核报告的进程、可执行文件、Developer ID 签名、Team ID、bundle ID、CDHash 和管理员登记的版本摘要。每次调用复核，权限变更立即影响后续读取。管理员登记文件位于 `/Library/Application Support/OmniRuntime/Applications/<可执行文件SHA256>.json`，文件及所有上级目录须为 root 所有、无符号链接、组和其他用户不可写。字段为 `release`（同上，以可执行文件摘要结尾）、`team`、`cdhash` 和 `scopes`（最小子集）。未经登记拒绝接入，用户另须在前台确认来源和用途。当前只验证了拒绝路径及授权逻辑，尚未验证签名应用正向流程。Windows 原生独立登记尚未开放。
- 校验后的启动器以私有二进制标准流启动固定的 `runtime_link.pyc`，参数为已校验组件目录和角色。开发集成必须使用宿主确认过的 CPython 3.12，启动参数含 `-ISB -X pycache_prefix=/dev/null`。应用不可自报宿主身份来获得硬件访问。仅持相同摘要的连接器可加入同一个共享服务，无抢占和协议降级。校验失败时停止并提示用户，禁止自动杀进程或切换设备。
- Runtime 不开 HTTP 或 WebSocket 服务。Skill 的本机预览 HTTP 仅处理单个页面的短时操作，核对来源、票据与时限。Cloud 只负责账号、目录、审核和分发。没有 MCP 直通设备或网页直读通道。其他语言可实现相同的受控标准流协议。

## 一次会话

UTF-8 JSON 对象，每行一个，严格顺序、一问一答，序号从 1 连续递增。请求含换行最多 2048 字节，响应上限 65536 字节。拒绝重复键、非有限数、复用序号、额外请求字段和无效版本。格式损坏或管道关闭须清除界面读数并重新建立连接。请求与事件见 [JSON Schema](../client/api-1.schema.json)，授权和设备前置条件由服务端检查。

```json
{"api":"1.0","id":1,"method":"runtime.negotiate","params":{"versions":["1.0"]}}
```

成功响应有同一 api、id 和 result，协商结果包含 api_version、version、protocol、session 和设备选择数量。以下为拒绝响应示例。

```json
{"api":"1.0","id":2,"error":{"code":"NOT_AUTHORIZED","message":"请先选择设备，并为当前应用授权。","retryable":false}}
```

| 方法 | 参数与约束 |
|---|---|
| runtime.negotiate / health / capabilities | 首次必须协商，versions 必须包含 1.0。健康信息、支持方法、设备能力和原始数据限制可以随后查询。 |
| devices.scan.start / status / results / cancel | 用户主动发起。后续用 key 携带本连接的 job。受信任前台、系统许可和用户同意缺一不可。优先返回已连接设备，也可重新搜索。权限不足返回 state=permission，不自动模拟。 |
| devices.list / connect / status / quality | list 只列可选虚拟与回放来源。connect 的 key 来自用户选择的扫描结果或主动选择的 virtual、virtual2、musmet。连接与质量查询返回 connected、channels、overall 和来源，状态另有 sites、hz、mapping_confirmed、ready 和 reason。未核实点位保持未知。 |
| devices.confirmMapping / release | 在设备管理页按固定点位表核对实际佩戴后才可提交 mapping_token 作为 key。release 释放本会话引用。其他消费者仍持有时保持采集。 |
| devices.history / forget | 限设备管理宿主。历史记录不表示当前已连接。独立第三方无此权限。 |
| sessions.open / close | open 的 key 为已验证的完整身份。每条连接对应一个设备、一个作品、一个有效许可。close 结束作品并保留管理页设备引用。 |
| permissions.request / revoke | 需同一 key、用户明确同意 consent=true、用途、单项权限和 1–900 秒 ttl_seconds。默认 900 秒。授予后提供本连接的当前订阅。请求新许可先废止前一许可。撤权、离开、切源或断流后必须重新确认。 |
| streams.subscribe / next / unsubscribe | subscribe 带 key 签发新 subscription 并替换当前订阅。next 携带 key、订阅标识、上次 sequence 作为 after 及 0–500 的 wait_ms。省略订阅标识时使用当前连接的活动订阅。只取最新事件，勿将重复序号触发两次。unsubscribe 需 key 和 subscription，仅结束订阅。 |
| metrics.list | 返回指标定义、单位、范围、窗口、来源和验证状态。 |

## SDK 调用示例

```python
from omni import Client, RuntimeFault

def play(reader, writer, release, user_choice, confirm, render, clear):
    # reader 和 writer 是受信启动器的私有流。选择和确认均由用户操作。
    with Client(reader, writer) as client:
        try:
            device = user_choice(client)
            if not device:
                return
            status = client.connect(device)
            if not status.get("ready") or not status.get("mapping_confirmed"):
                return
            client.open(release)
            client.authorize(consent=confirm(release, "本局控制", 90), seconds=90)
            stream = client.subscribe()
            while True:
                try:
                    event = stream.next(wait_ms=100)
                except RuntimeFault as error:
                    if error.code == "NO_NEW_EVENT":
                        continue
                    raise
                if event["abstain"]:
                    clear()
                elif not render(event["value"], event["remaining_ms"]):
                    break
        finally:
            clear()
            if not client.closed:
                client.revoke()
                client.release()
```

接收端按本机单调时钟扣除传输和处理时间。到期立即清空，不能延用最后一个动作。SDK 已扣除本次请求耗时。每个应用独立订阅，读取其他会话的订阅或身份会被拒绝。对授权不确定时，关闭连接并重新确认。

## 控制与指标语义

- play 只允许 control.read。要求可用信号和已核实的后脑 O1、O2。事件为 omni.control.v1，metric 为 relative-alpha-v1，metric_version 为 1.0，含来源、会话、代次、序号、质量、状态、0–1 的控制值及 remaining_ms。校准或拒识时 abstain=true。最长 450 ms，停读超过 2 秒失效。
- feedback 只允许 metrics.read。示例参数为 `{"purpose":"feedback","scopes":["metrics.read"],"metrics":["signal.screen","alpha.share","alpha.delta"],"metric_version":"1.0","model":"A","consent":true,"ttl_seconds":60}`，另带 key。模拟与公开回放已做组件验证。真实 sdk 路径要求已连接、固定点位表、点位确认与首通道质量合格。当前 .3 缺少签发配置与设备点位握手，不能声称真机已通。反馈事件为 omni.metrics.v1，单项 version=1。首通道 2 秒窗，通过幅值、平线和频带能量初筛后，计算 8–13 Hz 占 4–30 Hz 功率的比例。相对本次前三个合格窗的中位数计算百分点变化。初筛必选，变化依赖比例，基线准备前变化值为 null。反馈最长 3 秒，单项 available=false 时忽略该项。
- 两个计算适配器 A、B 验证相同输入的指标契约，切换后重新校准。均未验证心理状态准确性，confidence=null，禁止据此推导用户情绪或状态概率。应用版本、安装包、协议版本、算法版本和指标定义分别管理。改变定义、量纲、授权含义或事件时效须更新相应契约并重新验证。
- 只有 CALIBRATING、NO_NEW_EVENT、DEVICE_BUSY 可短暂重试。遇 STALE、QUALITY_INSUFFICIENT、MAPPING_REQUIRED、DISCONNECTED 停止动作并检查来源。NOT_AUTHORIZED、EXPIRED、REVOKED、IDENTITY_MISMATCH 需重新核实身份和许可。INCOMPATIBLE、UNSUPPORTED、INVALID_REQUEST、INTERNAL 或 SDK 的 INVALID_RESPONSE 都应停止并提示，不向用户显示内部异常、密钥或原始数据。
