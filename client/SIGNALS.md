# 应用自带代码 · 虚拟信号 API 1.0

此 Mac 内部预览由 Wave 内置无界面的 OmniVirtual 组件。预览组件不与 .7 已安装服务共用设备名空间，不能访问蓝牙、真实 EEG 或旧应用的共享会话。已有 Wave、Skill、reader 和旧应用继续走原路径。每次运行预览生成独立的随机序列。两个会话即使选同名模拟设备，也不代表同一段采集。

## 作者代码

在工程的 manifest.json 中声明权限和输入，模型、预处理、输出范围、累计时窗、页面元素及玩法由作者编写。下例只列输入字段。按点位使用 sites，按测量通道使用 channels，不能自行将未知接线的通道推断为点位。

```json
{
  "permissions": ["channels.local"],
  "input": {
    "kind": "sites",
    "names": ["C4", "C3"],
    "minHz": 200,
    "unit": "uV",
    "reference": "device",
    "quality": "valid",
    "batchMs": 80
  }
}
```

```js
let epoch, end = 0;
function clearWindow() {
  epoch = undefined;
  end = 0;
  // 同时清空模型缓存、页面数值和音频队列。
}
window.addEventListener("omni:stop", clearWindow);
window.addEventListener("omni:frame", ({detail: frame}) => {
  const data = frame.names.map(name => frame.samples[name]);
  if (frame.source !== "virtual" || frame.quality !== "valid") {
    clearWindow();
    return;
  }
  if (epoch !== frame.epoch || frame.cursor - data[0].length !== end) clearWindow();
  epoch = frame.epoch;
  end = frame.cursor;
  // 作者按 frame.hz 累积所需样本，之后调用自己的处理与渲染函数。
});
```

使用 names 作为有序轴，不依赖对象键枚举。cursor 是已发送的每通道样本数，timestamp 为批次末端 Unix 秒估计值。设备原参考以 device 表示。模拟信号不代表佩戴质量、情绪、专注度或科学结论。预览只传用户授权的模拟样本。页面不持有宿主令牌，页面内的事件不能作为授权、积分证明或可信发布证据。

## 宿主接入

用户选择包后，原生宿主校验原包、能力及摘要。宿主通过匿名管道调用内置组件。每个进程只接受一条会话，标准输入输出为 UTF-8 单行 JSON。每条请求仅有 id、method、params，id 从 1 连续递增。每条回复有同一 id 及 result 或 error.code。管道只能由可信宿主写入，不能转发作者请求。应用不得接触子进程接口。

1. signals.list 使用空参数。结果含 id、label、sites、channels、hz、reference。每次展示列表时保持未选状态，由用户决定是否使用虚拟输入。
2. signals.subscribe 参数含 app（不可变包 SHA-256）、device（用户选择的来源）、input（清单原对象）、consent（用户明确同意）及 ttl_seconds（1 至 900）。返回 subscription、batchSamples、hz、names。一次新订阅作废旧授权。过期后需要用户重新确认。
3. signals.next 和 signals.revoke 参数只含 subscription、app。前者按顺序读取一批，后者返回 revoked=true。NO_NEW_EVENT 表示尚无新批次。其他故障须停流、销毁旧状态并向用户给出原因。撤销、暂停、切换、进程终止时丢弃未投递帧并销毁客体。不能靠网页收到事件才撤销权限。
4. 新设备参数来自受控宿主资源 virtual-profiles.json。该清单只允许合成源。安全预算为请求 64 KiB、响应 256 KiB。实际批次按采样率向上取整，再按报文预算缩小。宿主按 batchSamples/hz 消费。超出两秒背压余量返回 STALE，不静默拼接。新增采集驱动应独立核实协议、来源和真实映射，禁止把此模拟器用于硬件。
5. 不支持的来源、权限、输入映射、采样率和参考分别返回 SOURCE_REQUIRED、NOT_AUTHORIZED、MAPPING_REQUIRED、INCOMPATIBLE。过期、已撤销和跨应用复用分别由 EXPIRED、REVOKED 和 IDENTITY_MISMATCH 拒绝。当前 guest 无上传权限。

构建工具在开发机上执行 `swiftc -O client/VirtualSignal.swift -o OmniVirtual`。打包时将组件放在 Wave 的 Contents/MacOS，清单放在 Contents/Resources。用户不需要另装解释器。独立命令行组件检查时可将配置放在可执行文件同一目录。开发验证使用 `python3 -IB tests/virtual_signal.py /绝对路径/OmniVirtual`，不启动 UI 或真实采集。
