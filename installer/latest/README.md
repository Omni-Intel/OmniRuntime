# 受信任的自动安装通道（内部候选）

应用只声明 API 和所需能力。先验证本机绑定和服务归属，协商成功无需联网。仅明确缺失或接口不兼容才在确认后安装。保留活动服务，失败时不覆盖原始组件，不主动采集。Wave 在有网和无网时均先使用同样验证的随包签发对，仅随包能力不足或主动更新时联网。

客户端从 https://github.com/Omni-Intel/OmniRuntime/releases/latest/download/ 读取 omni-runtime-api1-<platform>.json，平台为 mac-arm64 或 windows-x64。该地址是拟发布契约，本次未上线。客户端见 client/RuntimeLatest.swift 和 client/runtime_latest.py。安装后核对签发绑定、清单、中继以及实际 API。

维护者在受控环境使用 build.sh 构建 Mac 安装器，sign.py 接受安装器、对应平台绑定、受保护的私钥路径及空输出目录，产生同一发行的两项不可分割资产。信封为 base64 payload 与 signature，RSA-3072 PKCS#1 v1.5 SHA-256 签署原始 payload。omni.runtime.latest/1 限 7 天，须在过期前更新。资产上限 256 MiB。不要将私钥打包。测试信任锚只用于隔离审查。生产必须另行准备正式签发、续期、长期离线授权策略和系统签名。Windows 需要独立签发的原生安装器。禁止混用旧版资产。
