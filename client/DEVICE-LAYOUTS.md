# 虚拟设备目录 · 2026.12.30.1

按佩戴形态设计的非侵入式模拟布局。每行从左到右为 CH1 至最后一个测量通道，参考为设备参考（device），单独显示。32 导表示 32 个测量通道。实际接线只能由真实设备当前已确认的映射提供。

|虚拟设备|接触区域|导数|Hz|按通道顺序的点位|设备 ID|
|---|---|---:|---:|---|---|
|单侧耳后贴片|单侧耳后，局部编号|1|250|L4|sim-earpatch|
|额贴|前额正中|1|250|Fpz|sim-forehead|
|入耳式耳机|双耳内，自定义位置|2|250|EARL · EARR|sim-buds|
|眼镜|镜腿前颞接触区|2|250|FT9 · FT10|sim-glasses|
|眼罩|眼罩上缘的前额接触区|2|250|Fp1 · Fp2|sim-mask|
|耳机|耳罩上方两侧颞区|2|250|T7 · T8|sim-phones|
|中央区头带|头顶横向覆盖中央区|3|250|C3 · Cz · C4|sim-motor|
|后枕头带|后枕横向覆盖|3|250|O1 · Oz · O2|sim-occipital|
|头环|前额与两耳后|4|250|TP9 · AF7 · AF8 · TP10|sim-band|
|运动发带|前额横向|4|250|AF7 · AF3 · AF4 · AF8|sim-sport|
|头显|头显衬垫前额与两侧|4|250|Fp1 · Fp2 · F7 · F8|sim-visor|
|睡眠头带|睡眠带前额与后枕接触区|6|250|Fp1 · Fp2 · F7 · F8 · O1 · O2|sim-sleep|
|脑电帽 · 8 导|多区头皮覆盖|8|250|Fp1 · Fp2 · C3 · C4 · P3 · P4 · O1 · O2|virtual|
|干电极头架|多臂头架|14|250|AF3 · F7 · F3 · FC5 · T7 · P7 · O1 · O2 · P8 · T8 · FC6 · F4 · F8 · AF4|sim-headset|
|双侧耳周阵列|双侧耳周，每侧八点，局部编号|16|250|L1 · L2 · L3 · L4 · L5 · L6 · L7 · L8 · R1 · R2 · R3 · R4 · R5 · R6 · R7 · R8|sim-eargrid|
|脑电帽 · 16 导|多区头皮覆盖|16|500|Fp1 · Fp2 · C3 · C4 · P3 · P4 · O1 · O2 · F3 · F4 · Fz · Cz · Pz · T7 · T8 · Oz|virtual2|
|脑电帽 · 19 导|多区头皮覆盖|19|250|Fp1 · Fp2 · F7 · F3 · Fz · F4 · F8 · T7 · C3 · Cz · C4 · T8 · P7 · P3 · Pz · P4 · P8 · O1 · O2|sim-cap19|
|脑电帽 · 24 导|多区头皮覆盖|24|250|Fp1 · Fp2 · F7 · F3 · Fz · F4 · F8 · T7 · C3 · Cz · C4 · T8 · P7 · P3 · Pz · P4 · P8 · O1 · O2 · FC1 · FC2 · CP1 · CP2 · Oz|sim-cap24|
|脑电帽 · 32 导|多区头皮覆盖|32|500|Fp1 · Fp2 · F7 · F3 · Fz · F4 · F8 · T7 · C3 · Cz · C4 · T8 · P7 · P3 · Pz · P4 · P8 · O1 · O2 · AF3 · AF4 · FC5 · FC1 · FC2 · FC6 · CP5 · CP1 · CP2 · CP6 · PO3 · PO4 · Oz|sim-cap32|
|高密度脑电帽 · 64 导|多区头皮覆盖|64|250|Fp1 · Fp2 · F7 · F3 · Fz · F4 · F8 · T7 · C3 · Cz · C4 · T8 · P7 · P3 · Pz · P4 · P8 · O1 · O2 · AF3 · AF4 · FC5 · FC1 · FC2 · FC6 · CP5 · CP1 · CP2 · CP6 · PO3 · PO4 · Oz · Fpz · AF7 · AFz · AF8 · F5 · F1 · F2 · F6 · FT7 · FC3 · FCz · FC4 · FT8 · C5 · C1 · C2 · C6 · TP7 · CP3 · CPz · CP4 · TP8 · P5 · P1 · P2 · P6 · PO7 · POz · PO8 · Iz · TP9 · TP10|sim-cap64|

## 适用范围

这些是虚拟布局示例，不能推断特定品牌硬件的接线、参考或驱动兼容性。普通头环、眼镜等也需要相应区域的采集电极。EARL/EARR 和 L/R 编号仅代表本配置定义的局部位置，不能按标准头皮点位匹配。MUSMET 为独立回放，不计入模拟档案。

每帧总样本数上限 8192。可按所需点位订阅并缩短批次，例如 32 导 500 Hz 或 64 导 250 Hz 取 100 ms 均为 1600 个样本。尚未纳入 128/256 导、植入式和厂商专有布局。新增形态需同步更新 JSON、校验注册表和有序样本测试。

布局设计参考 [标准头皮电极系统](https://mne.tools/1.2/auto_tutorials/intro/40_sensor_locations.html)、[头环](https://pmc.ncbi.nlm.nih.gov/articles/PMC11679084/) 和 [耳周阵列](https://pmc.ncbi.nlm.nih.gov/articles/PMC4961688/)。模拟布局不等同这些研究的硬件规格。
