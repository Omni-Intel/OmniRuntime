# OmniRuntime · 本机设备 SDK 与标准 API 1.0

## 2026.12.30.1 — Mac ARM64 同事内测候选

这是内部试用技术预览，不是正式生产发行。用户打开普通 Wave 时会先验证并复用本机已有的可信兼容 Runtime；如果尚未安装，Wave 可使用自身随包的已验证安装器。Skill 和其他已适配宿主可在用户确认后自动从同一官方渠道取得安装器。不需要手动下载 Python、手工解压 Runtime 或重复安装。

- [Mac ARM64 内测发行](https://github.com/Omni-Intel/OmniRuntime/releases/tag/v2026.12.30.1)
- [自动安装签发清单](https://github.com/Omni-Intel/OmniRuntime/releases/latest/download/omni-runtime-api1-mac-arm64.json)
- [对应 Mac 安装器归档（供可信宿主自动校验）](https://github.com/Omni-Intel/OmniRuntime/releases/download/v2026.12.30.1/OmniRuntime-2026.12.30.1-mac-arm64.zip)
- [OmniSkill](https://github.com/Omni-Intel/OmniSkill)

上述新发行链接需在 GitHub 内测资产实际发布后才可用。当前签发清单于北京时间 2027-01-06 12:47:32 失效；过期后首次准备将安全拒绝，已安装且验证兼容的本机服务可继续复用。本版使用临时内部签发、公证尚未完成。Windows 未签发安装器，暂不提供 Windows 安装下载；仅支持 Apple 芯片 Mac 内测。真实硬件映射和物理双人公平性尚未实机验收，双人完整稳定性未通过，完整用户旅程未完成。

本机共享 Runtime 按 API 1.0 和实际能力协商，而非强推发行号。设备由用户主动选择，已认证真实数据必须符合实际设备映射与授权；20 种合成设备布局和独立 MUSMET 公开回放不是真实硬件。回放未核实点位，不可作为任意原始 EEG 流使用。离线、无权限、未映射、过期、签名/完整性失败或不兼容均安全拒绝，绝不自动切换数据源、冒充硬件或打断其他应用的活动连接。原始脑电默认留在本机。

- [API 1.0 说明](docs/API.md)
- [本机 API 绑定与发布边界](client/API-BINDING.md)
- [设备映射与模拟布局说明](client/DEVICE-LAYOUTS.md)
- [本机原始通道权限与订阅](client/CHANNELS.md)
- [安装通道契约](installer/latest/README.md)

## 工件校验

| 内测资产 | SHA-256 | 大小（字节） |
|---|---|---:|
| OmniRuntime-2026.12.30.1-mac-arm64.zip | ebc7673c414ef831b1eecce001fa6790b51cdc303336fdb3633262623ef79acd | 39311894 |
| omni-runtime-api1-mac-arm64.json | 51edd26d578c1d98ab033c37eab641a7fe528c06c9a4fa94f47bfed9c32ef6ca | 1052 |

历史 .7 的发版工件与其原校验值保留：[历史发行](https://github.com/Omni-Intel/OmniRuntime/releases/tag/v2026.12.29.7)。不要用旧包替代当前签发内测安装器。

源代码是已审源文件的公开快照；不含内部测试报告、私钥、数据、第三方依赖二进制和生成工件。详见 [SOURCE-PROVENANCE.json](SOURCE-PROVENANCE.json)。本仓公开不等同于授予第三方额外许可，独立许可证说明保持不变；源快照不能直接保证重新构建出精确发布工件。

公开回放署名：R. Ortner & Guger Technologies (Austria), MUSMET - Multimodal dataset in VR, https://doi.org/10.5281/zenodo.18642655 · CC BY 4.0 https://creativecommons.org/licenses/by/4.0/ （截取 60 秒供回放，转换与来源记录在工件中）。
