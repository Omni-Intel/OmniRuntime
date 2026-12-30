# OmniRuntime 2026.12.30.7 · Mac ARM64 内部测试；Windows 未验；完整新手验收进行中

**Mac ARM64 内部测试。Windows 未验，完整新手验收进行中。** 本次仅提供 Apple 芯片 Mac 安装包。为供安装流程发现本次内测版本，GitHub Latest 指向此版本。

Runtime 在本机后台运行，设备界面由宿主应用提供。设备连接后，当前系统账户下的所有本机程序（包括后台程序）均可直接读取实时指标、控制事件和原始脑电，并可通过本机接口操作设备。无需开启共享或切回前台。系统蓝牙权限保持不变，本机访问不包含数据外传许可。

安装包内置 Python SDK，由 SDK 维护读取会话。设备断开后，再读该来源返回 DISCONNECTED。应用自行决定如何处理。

已在隔离 Mac 环境验证安装、复用和两个虚拟来源的并行读取。尚未完成实体蓝牙脑电设备和完整新手体验验收。安装器使用 ad hoc 签名，未经 Apple Developer ID 签名或公证，请保留系统安全保护。

构建源码提交 `e284dd640193f3d03b928183de317135f66c6037`。此标签保存分发记录，GitHub 自动生成的归档仅包含说明、来源标记和校验值。

- [OmniRuntime-2026.12.30.7-mac-arm64.zip](https://github.com/Omni-Intel/OmniRuntime/releases/download/v2026.12.30.7/OmniRuntime-2026.12.30.7-mac-arm64.zip) · 39,358,544 字节 · SHA-256 `628bd5885afb36e7ffb080312186338ffbee160c4ce4992baca10b78606114ef`
- [omni-runtime-api1-mac-arm64.json](https://github.com/Omni-Intel/OmniRuntime/releases/download/v2026.12.30.7/omni-runtime-api1-mac-arm64.json) · 339 字节 · SHA-256 `a5734611fc6f45e8e867ca69acb667735be4232277488e2e8bfddd7dee41e887`
- [SHA256SUMS](https://github.com/Omni-Intel/OmniRuntime/releases/download/v2026.12.30.7/SHA256SUMS)
