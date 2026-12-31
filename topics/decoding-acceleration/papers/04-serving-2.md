# 解码加速 · Serving Control & State Management · 2/2

[← 专题入口](../../decoding-acceleration.md) · [工业实现](../industry.md) · [组织与固定平台](../platform.md) · [研究问题与论文](README.md) · [问题速查](README.md#问题速查) · [上一册](04-serving-1.md) · [下一册](05-diffusion.md)

#### Critical-path overlap and system optimization

##### 如何让起草与验证不再全程串行？

**同题辨析** · Mirror 和 HeadStart 从验证中间层分支，MineDraft 跨批流水，Spec-MK 利用空闲 SM。HeadStart 附录 C 的并行路径还用了融合草稿核，串行对照保留原核。要量出重叠本身的收益，应同核同图切换串并行，计入猜错边界或锚点的重算与验证减速，另报双批吞吐。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [Spec-MK: Fusing the Draft and Target Models of Speculative Decoding in One Persistent MegaKernel](https://arxiv.org/abs/2612.30452v1) | arXiv 2026 (preprint) | **[problem]** 同卡运行草稿和目标模型时，下一轮草稿要等待本轮验证，单独加快两个核仍有串行间隙。<br>**[gap]** 让目标核独占所有 SM 会挤掉可用于起草的空档，拒绝路径又要求及时纠正后续输入。<br>**[approach]** Spec-MK 在同一常驻核中收窄部分目标指令的 SM 范围，把草稿切片排进空档，在设备上判定是否执行预排的回退链。<br>**[evidence]** [表 9](https://arxiv.org/pdf/2612.30452v1#page=13) B200、开源 Qwen3-1.7B、EAGLE3、K=3、贪心 batch 1、HumanEval，四轮交错测量，以 SGLang 为 1，串行 MegaKernel 为 1.11×，融合版为 1.28×。<br>**[takeaway]** 同点接受长度从 2.34 降到 2.20。应以串行核隔离重叠收益，并记录回退频次，不能将 1.28× 全归于并行。 |
| 2025 | [Mirror Speculative Decoding: Breaking the Serial Barrier in LLM Inference](https://arxiv.org/abs/2510.13161) | arXiv 2025 (preprint) | **[problem]** 普通投机让下一轮等目标完全验证，SoC 的另一计算单元可能闲着。<br>**[gap]** 同设备将两段串起来，草稿再准确也不会消除跨轮等待。<br>**[approach]** Mirror 在目标中间层把 top-κ 候选送 NPU 起分支，GPU 继续验证，最后命中才复用，否则回退。<br>**[evidence]** 作者的 8 组 M2 Ultra GPU/NPU、batch 1、窗口 7、Qwen3-14B、SpecBench 贪心中，约 3.8× AR，最强对照 2.97× AR（[v2 表 1](https://arxiv.org/html/2510.13161v2#S3)）。<br>**[takeaway]** 附录 D.1 的 batch 扫描并不固定工作量：B=1/8 用 κ=8、两条流，B=32 只用 κ=2、一条流；所以负载变高时仍快于普通 SD，不能解释成同一棵树在大 batch 上自动隐藏了草稿。 |
| 2026 | [HeadStart: Verifier-Guided Parallel Drafting for Speculative Decoding](https://arxiv.org/abs/2612.06227v1) | arXiv 2026 (preprint) | **[problem]** 本轮尚未验完，怎样提前启动依赖下一枚锚点的并行草稿？<br>**[gap]** 猜中拒绝位置仍可能猜错纠正词，整块通过时还需要猜额外采样的锚点。<br>**[approach]** HeadStart 从验证器中间层预测拒绝位置和纠正词，另选全收后的锚点，在第二条 CUDA 流批量起草。边界与锚点同时匹配才复用，失配重起草，下轮仍验证。<br>**[evidence]** [表 4](https://arxiv.org/pdf/2612.06227v1#page=11) 在单 H200、BF16、贪心、batch 1、Qwen3-4B、GSM8K 上，DFlash 块长 8 顺序执行与预起草 12+4 条分支时，相对 AR 的请求加速为 3.967× 与 4.365×，两者直接相比约 1.10×。<br>**[takeaway]** [§3.5](https://arxiv.org/pdf/2612.06227v1#page=8) 在 GSM8K 上测得重叠使验证平均变慢约 4.6%。要把未命中的重算和同卡竞争算回请求时间，贪心逐词一致不能推到随机采样。 |
| 2026 | [MineDraft: A Framework for Batch Parallel Speculative Decoding](https://proceedings.mlr.press/v306/tang26w.html) | ICML 2026 | **[problem]** 同一请求的草稿要等目标提交，但不同请求之间没有这条依赖。<br>**[gap]** 标准投机在同一批交替阶段，会让某个执行资源等待。<br>**[approach]** MineDraft 把请求分为两个相对均衡的批，独立草稿卡预测一批、目标卡同时验证另一批。<br>**[evidence]** [ICML Figs. 6–7](https://raw.githubusercontent.com/mlresearch/v306/main/assets/tang26w/tang26w.pdf) 的 L40S 配置（Qwen3-32B/1.7B）：最大 28.97% 是 Tough 上对最佳基线的平均原始延时降幅；独立草稿卡使总卡数 5 对标准 SD 的 4，归一化后 Spec-Bench、K=2 反而比该项最好基线慢 2.08%。<br>**[takeaway]** 按相同总卡数、内存和请求流比较；轻载下未必有第二批可隐藏等待。 |
| 2026 | [SpecPilot: Autonomous Algorithm Discovery and Systems Optimization for Speculative Decoding](https://arxiv.org/abs/2611.02501) | arXiv 2026 (Nov 2 preprint) | **[problem]** 单流通常更受权重搬运限制，高并发可能转为验证计算受限，不能用同一顺序优化。<br>**[gap]** 单请求上奏效的改动不一定能在验证饱和时复用。<br>**[approach]** SpecPilot 用成本模型定位瓶颈，以多 agent 提案和成对设备实验整合改动，另用冻结基线及 sealed token forcing 检查贪心输出。<br>**[evidence]** H100 SXM5、Qwen3.8-27B+DFlash2，未见请求上的 sealed 加速相对逐配置调过的 SGLang stock，BF16 单请求为 2.13×，FP8 批处理（16/20/24 请求）为 1.85×（[v1 表 3](https://arxiv.org/html/2611.02501v1)）。<br>**[takeaway]** §6.2 的 token-forcing 不是逐位相等：两套正常实现的错配率 0.73%/0.52% 与 stock 0.72%/0.53% 接近；插入长输出故障后升至 2.0%/2.4%，尽管任务准确率区间重叠。应区分数值噪声、分布合同与静默输出错误。 |

#### Heterogeneous and distributed placement

##### 草稿和验证放在不同设备有哪些额外成本？

**同题辨析** · Dovetail 把完整验证放在 CPU，WISP 将提交和组批时机纳入预测。跨设备场景应测往返延迟分位值与丢弃的在途候选。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2025 | [Dovetail: A CPU/GPU Heterogeneous Speculative Decoding for LLM inference](https://aclanthology.org/2025.emnlp-main.879/) | EMNLP 2025 | **[problem]** 消费级小显存 GPU 放不下目标，纯 CPU 解码又浪费 GPU。<br>**[gap]** 权重 offload 频繁搬参数，直接套 EAGLE-2 仍受慢 CPU 验证和异构通信约束。<br>**[approach]** Dovetail 在 GPU 候选生成、CPU 做完整目标验证，细化跨设备数据与树候选。<br>**[evidence]** [EMNLP Tables 5、8](https://aclanthology.org/2025.emnlp-main.879.pdf) 的 GTX 1050 Mobile 4GB＋Core i5-9300H、8-bit Vicuna-13B、HumanEval 贪心：3.36 tok/s 对 CPU-only 1.88 为 1.79×，同拓扑 EAGLE-2 已有 3.19；再加一层草稿使接受长度 3.85→4.09，却降到 2.85 tok/s。<br>**[takeaway]** 关键是改变放置和传输对象，不是简单把两种设备的算力相加。 |
| 2026 | [WISP: Waste- and Interference-Suppressed Distributed Speculative LLM Serving at the Edge via Dynamic Drafting and SLO-Aware Batching](https://doi.org/10.1145/3805653) | PACM/POMACS 2026 (SIGMETRICS) | **[problem]** 端云投机既会浪费端侧被拒草稿，也可能让云端长验证堵住短请求。<br>**[gap]** SLED 把草稿挪到端侧，却不保留跨轮已提交缓存，也不按 token 速率 SLO 控制组批。<br>**[approach]** WISP 用拒绝预测器触发提交、用时延模型按 SLO 组批，并缓存已提交前缀。<br>**[evidence]** 单 A100 80GB 验证加模拟端设备，Qwen3-32B 在按端到端速率判定的 8 tok/s 类可容 86 台，中心化 41、SLED 21（[v2 表 2–3](https://arxiv.org/html/2601.11652v2)）。<br>**[takeaway]** Eq. 22 的容量是排队＋验证后的 token 速率低于门槛的比例仍可接受时，最多接入几个模拟端；Table 3 另报为各端实际提交的 token 总速率（631.86 对中心化 326.12 tok/s），不是 86 台实机的硬件测试。 |
