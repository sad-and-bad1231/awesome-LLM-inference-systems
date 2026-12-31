# 量化与压缩 · Recurrent State Quantization

[← 专题入口](../../quantization-compression.md) · [工业实现](../industry.md) · [组织与固定平台](../platform.md) · [研究问题与论文](README.md) · [问题速查](README.md#问题速查) · [上一册](04-kv.md) · [下一册](06-lossless.md)

### Recurrent State Quantization (4)

这不是逐 token KV：状态会被下一次递推再读取，误差可能跨更新累积。

#### 减少重复舍入，分离高精缓冲与压缩状态

##### 如何减少循环状态反复舍入？

**同题辨析** · LeapQuant 分开消融舍入频率和误差补偿。PACE 图 6 在 H100 PCIe、Qwen3.5-4B 上加入带缓冲的 BF16 对照，大部分 TPOT 降幅来自缓冲，周期 INT4 只再略降。表 6 显示 BF16 加缓冲反而更占空间。固定周期 8，再比较多请求同步刷新与错峰刷新的 P99。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [LeapQuant: Efficient Linear Attention with Accurate Recurrent State Quantization](https://arxiv.org/abs/2609.38166) | [ICLR 2027 · Accept](https://openreview.net/forum?id=9a4dEL5xo8&noteId=Tl2gxmbFMw) | **[problem]** 递推 linear attention 每步更新同一份状态，INT8 每步舍入可让长推理迅速失真。<br>**[gap]** 直接降低持久状态位宽没有隔离累积误差，单一 global scale 也被高能方向垄断。<br>**[approach]** 窗口边界才压缩状态，同时用高精补偿 token 和缓冲的真实更新重建窗口状态。<br>**[evidence]** [全文 Table 2](https://arxiv.org/pdf/2609.38166v3)：Qwen3.5-9B 的 AIME 2026 / LiveCodeBench v6，逐步 FP32 为 87.9 / 64.1，BF16 为 72.1 / 49.6，直接逐步 INT8 仅 7.1 / 9.2；仅改为按窗量化即回到 82.4 / 60.6，加上补偿及平滑后回到 87.9 / 64.1。<br>**[takeaway]** [表 3](https://arxiv.org/pdf/2609.38166v3#page=10) 固定四个补偿 token，窗口从 16 增至 32，AIME 仍为 87.9，LCB 64.1→64.2。每步多读更新缓冲，B=256 时相对逐步 FP32 的 state kernel 加速从 2.52× 降至 2.20×。 |
| 2026 | [PACE: Periodic and Channel-Aligned Encoding of Four-Bit Recurrent States](https://arxiv.org/abs/2610.29545) | arXiv 2026 (preprint; Oct 22 announcement) | **[problem]** delta 更新反复把当前状态当成下步输入，短间隔舍入会让局部误差持续注入。<br>**[gap]** 按每步均匀 INT4 缺少精确更新缓冲，随意混合 value channel 也会扩大组内尺度差。<br>**[approach]** 用 decode buffer 保存若干真实 token 更新，按周期重编码状态，并按 value channel 对齐量化分组。<br>**[evidence]** [Fig. 6](https://arxiv.org/pdf/2610.29545v1#page=11) 的 H100 PCIe、Qwen3.5-4B、512 上下文，周期 8 的 INT4 状态配 INT8 缓冲，相对逐步 BF16 的 TPOT 在 B=1 高 1.4%，从 B=16 起更低，到 B=128 低 18.6%。<br>**[takeaway]** 附录 F 以替换算子前后的 TPOT 差估计状态更新时间。表 6 计入缓冲后，逐步 BF16、带缓冲 BF16、周期 INT4 实占分别为 16.00、17.32、5.32 bits/state value。 |

#### 按时间及通道的残留误差分配精度

##### 哪些通道或时间点应保留更高精度？

**同题辨析** · 约 6 bit 时，挑对高精通道就够了吗？[STEPQuant 附录 G](https://arxiv.org/pdf/2609.38169v2#page=31) 在自建的 DAMP 对照中固定 FP16 通道和 Hadamard 变换，其余通道从 INT8 改成 INT4，Qwen3.8-27B 平均位宽 9.88→6.38，七项均分 80.88→33.93。这里的预处理描述与 DAMP 原文不同，33.93 只属于该低位变体。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [STEPQuant: When and Where Errors Matter in Delta-Rule Recurrent State Quantization](https://arxiv.org/abs/2609.38169) | [ICLR 2027 · Accept](https://openreview.net/forum?id=OoetS6pSkM&noteId=MNhhas7vmu) | **[problem]** delta-rule 状态被连续使用时，舍入误差的后续影响随生成位置及状态结构变化。<br>**[gap]** 统一位宽和只看瞬时误差都无法反映哪些误差在长生成中继续传播。<br>**[approach]** 按误差幅度和记忆寿命分配精度、留少量 FP16 pivots，再用 key 行对输出的影响联合拟合行/列 scale；长期保存状态与每步读出误差分开处理。<br>**[evidence]** [表 1](https://arxiv.org/pdf/2609.38169v2#page=7)：Qwen3.8-27B / Kimi-Linear-48B-A3B 的七项长生成均分，nominal 6-bit 为 80.59 / 61.47（实际平均 6.36 / 6.30 bits），uniform INT6 为 45.04 / 45.70，FP32 为 80.60 / 61.52。<br>**[takeaway]** [附录 F.2、F.5 和表 F14](https://arxiv.org/pdf/2609.38169v2#page=31) 的 4×A800、TP4、BF16 权重、128 入 1024 出，Qwen 的 6-bit 对 FP32 状态，B32 到 B512 的 decode 吞吐增益从 4.32% 增至 20.53%（6040→7280 tok/s）。仅计运行态，包含写回与步间空隙，不含 prefill 和最终交付。 |
| 2026 | [DAMP: Decay-Aware Mixed-Precision Recurrent-State Quantization](https://arxiv.org/abs/2608.27513) | arXiv 2026 (preprint) | **[problem]** 有些 GDN/KDA key channel 的量化误差被快速忘掉，有些会穿过更多次递推。<br>**[gap]** 只按瞬时幅度挑高精通道忽略了不同通道的衰减，等预算下可能保错位置。<br>**[approach]** 结合误差与衰减，每头选 16 个 key 通道存 FP16，其余用 INT8；[原文表 1](https://arxiv.org/pdf/2608.27513v2#page=7) 的 SR 指沿 value 维缩放和重排，含尺度与零点约 9.9 bit/值。<br>**[evidence]** [表 3、附录 E](https://arxiv.org/pdf/2608.27513v2#page=9) 在 SGLang、Kimi-K3、256 个四轮 WildChat 对话、固定 state + KV 显存下，FP32→DAMP 令前缀 token 命中率 47.20%→65.29%，平均 TTFT 38.427→30.464 s，BF16 为 35.646 s。<br>**[takeaway]** 多轮 TTFT 包含复用收益。[图 4](https://arxiv.org/pdf/2608.27513v2#page=8) 单轮 ShareGPT-V3、Kimi-K3、TP8、B256、256 入 64 出，整模 TPOT 较 FP32 降 7.3%。原文未给出 GPU 型号。 |
