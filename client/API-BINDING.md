# API 1.0 本机发现与发布边界

启动器在当前用户的 OmniRuntime 根目录查找 api-1.json 和 api-1.sig。登记来自运行组件安装器。两者都不存在时仅允许校验过的安装引导路径。单件缺失、损坏、签名或路径异常时拒绝执行。应用不能自行指定任意二进制路径。登记适用于当前用户的所有本地应用，不按应用审批。

安装发布方在离线阶段对不超过 4096 字节的 UTF-8 JSON 原文使用 RSA-3072 PKCS#1 v1.5 和 SHA-256 签发独立二进制签名。示例见 installer/api-1.json。version 仅定位受信文件夹并核对进程身份。manifest 为该目录 runtime.json 的 SHA-256。inventory 为清单文件数。relay 对应 clients 下以其中继 SHA-256 命名的子目录内的 runtime_link.pyc。签发前核对 ABI、平台及协议。维护窗口内待活动服务释放，分阶段校验并切换登记，失败恢复前一对登记及组件。不得改写活跃服务或并行启动第二个 owner。加载方必须验证整个引擎树、宿主与中继，登记不能替代运行时 API 或用户授权。

Python 使用同一份 omni.pyc，构建时绑定的是 SDK 完整性。Swift 的 OmniDevices.swift 要和可信安装模块提供的 DeviceComponent、RuntimeBinding 一同编译。内测装配可参考小沫 native/provision/build.sh 和 native/bind.sh。API 启动执行 runtime.negotiate，核对会话归属。设备宿主核对 runtime.capabilities，受限 reader 仅查询自己有权使用的只读方法。用户明确选择来源，质量不足或失联即停。调用方不能要求特定发行日期、从日期推断方法或根据模拟点位替代真实接线。

本地候选使用隔离验签公钥，仅验证内部签发样件。不是正式签发体系，不包含私钥、远程撤销或自动更新服务。正式发布前统一生产锚点并核对各宿主复制的验证器、完整性、离线升级恢复和双端用户流程。不同发行的验收输入可用 tests/api_binding.py 检查，此项不代替真实协商和用户验证。
