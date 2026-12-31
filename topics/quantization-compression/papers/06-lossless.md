# 量化与压缩 · Lossless & Delta Compression

[← 专题入口](../../quantization-compression.md) · [工业实现](../industry.md) · [组织与固定平台](../platform.md) · [研究问题与论文](README.md) · [问题速查](README.md#问题速查) · [上一册](05-state.md)

### Lossless & Delta Compression (6)

无损是对特定输入 checkpoint 的承诺；重建已量化权重不等于恢复原始 BF16。这里另保留共享基座的有损差分服务。

#### 同一基座托管多个全量微调版本

##### 同一基座怎样同时服务多个全量微调版本？

**同题辨析** · DeltaZip 的条件是多个完整微调版本共享一个基座。按版本热度和切换频率测每个新增版本的边际显存、重构时间和任务得分。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2025 | [DeltaZip: Efficient Serving of Multiple Full-Model-Tuned LLMs](https://doi.org/10.1145/3689031.3717468) | EuroSys 2025 | **[problem]** 多种 full fine-tuned 模型同时服务时，各自驻留整套权重使换模和显存成为瓶颈。<br>**[gap]** LoRA 不是同一批 full-tuned checkpoint，逐模型装载又浪费相同基座。<br>**[approach]** 共享基座，用低位和稀疏编码压缩各 FMT 差值，同批计算多个版本。<br>**[evidence]** [EuroSys §6.1、Fig. 11](https://anakli.inf.ethz.ch/papers/deltazip.pdf#page=11) 的 4×A800、TP4、Llama 2 13B 系列、4-bit 且 50% 稀疏的 delta，Poisson 到达率 0.5/1.0 配 Azure、uniform 或 Zipf-1.5 时，吞吐为支持换模和同模型组批的 vLLM-SCB 的 2–12×。<br>**[takeaway]** 均匀高负载下冷门版本频繁换入，收益收窄。共享基座上的有损 delta 要另验各微调任务得分。 |

#### 保持权重 bit pattern，解决压缩后怎么喂算子

##### 无损解码吞吐能否跟上推理算子？

**同题辨析** · ZipServ 有批量融合 GEMM，MINE 仅融合 B=1 的 GEMV，两者在预填充都有物化路径。Approaching Shannon Bound 表 II 用 4×A100、SGLang 跑 Mixtral-176B。上下文 2048，各取最大批量，压缩后吞吐从 190 增至 257 tok/s，中位 TPOT 却从 213 增至 318 ms。相同 TPOT 上限下可多服务多少请求？

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [Approaching Shannon Bound with Lossless LLM Weight Compression](https://doi.org/10.1109/ISCA66397.2026.00024) | ISCA 2026 | **[problem]** 浮点权重分布存在可压缩冗余，但 GPU 热路径先完全解压又写读一次 HBM。<br>**[gap]** 通用熵码不适合 GPU 按 tile 并行；独立解码会吃掉传输收益。<br>**[approach]** 按 GEMM tile 做 ANS 熵编码，把并行解码流水融合进 GEMM，避免物化完整权重。<br>**[evidence]** [表 II](https://arxiv.org/pdf/2606.15789v1#page=9) 的 4×A100、SGLang EP、Mixtral-176B、1024 上下文，未压缩→无损压缩后权重 261.9→163.7 GB，最大 batch 20→95，吞吐 241→391 tok/s。<br>**[takeaway]** 同一表的中位 TPOT 从 110 增至 170 ms。更大的可驻留 batch 提高整机吞吐，单请求节奏反而变慢。 |
| 2026 | [ZipServ: Fast and Memory-Efficient LLM Inference with Hardware-Aware Lossless Compression](https://doi.org/10.1145/3779212.3790250) | ASPLOS 2026 | **[problem]** BF16 权重在 GPU decode 中占带宽，但未对齐的压缩流会把省下的流量换成分支与随机访存。<br>**[gap]** 通用压缩块不适配 Tensor Core 操作数和 decode 合并访存。<br>**[approach]** 把常见指数编码为按 tile 排列的 bitmap：decode 把权重直接重建到 Tensor Core 片段并做 GEMM；prefill 则先解压到显存再走高吞吐 GEMM，并非全程融合。<br>**[evidence]** [Fig. 16](https://arxiv.org/pdf/2603.17435v1#page=12) 对照 vLLM，在 RTX 4090 上跑 Llama-3.1-8B，2/4 张 L40S 分别跑 Mistral-24B 和 Llama-3.1-70B。B=8/32、输出 128–2048 token，平均端到端输出吞吐为 1.22×。<br>**[takeaway]** Fig. 18 的 A100/H800 上 ZipGEMM 有时慢于 cuBLAS。先比较目标形状下的解码成本与带宽节省，再考虑用更多空闲显存扩大 batch。 |
| 2026 | [MINE: Entropy-coded Memory-efficient Inference for Large Language Models](https://arxiv.org/abs/2611.09424) | arXiv 2026 (preprint, Nov 6) | **[problem]** 量化权重分布仍可能偏斜，名义位宽低不等于接近熵界，也不保证小批性能。<br>**[gap]** 单一 codec 在不同 GPU 或 checkpoint 上难兼顾解码、压缩率和已有 kernel。<br>**[approach]** 将 dtANS-LLM 集成到 vLLM，按 GPU、checkpoint、显存预算选 codec/kernel，不划算时回退。<br>**[evidence]** [图 3](https://arxiv.org/pdf/2611.09424v2#page=10) 的 Llama 3.1 8B Instruct、EntQuant 2.1-bit、B1，RTX 4060 Ti/5090 的稳态 decode 从同 checkpoint 最快基线 Humming 的 32.4/163.5 提至 81.6/242.5 tok/s，实占 2.24/3.43 bit。<br>**[takeaway]** 无损仅针对给定 checkpoint。融合仅支持 B1，更大形状先解压再 GEMM，另测 BF16 权重、RTX 5090、4096-token prefill 为 12,860 tok/s，低于 vLLM 的 13,650。 |

#### 隐藏权重搬运或解压开销，而非改变数学精度

##### 权重搬运或解压能否退出关键路径？

**同题辨析** · 若权重放不下，逐层搬运会拖慢首字。ENEC 图 10 的 910B2、Falcon-40B，TTFT 最大加速相对部分 CPU 卸载为 6.3×，换成同样压缩的 HANS 则为 1.8×。固定卸载层数，分开计解压与传输未隐藏的时间。LILo 用 CPU 片上加速器，全文待核。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [ENEC: A Lossless AI Model Compression Method Enabling Fast Inference on Ascend NPUs](https://arxiv.org/abs/2604.03298) | ISCA 2026 | **[problem]** CPU offload 推理中逐层搬权重的 CPU→NPU 流量可压过计算，同时不容许有损权重。<br>**[gap]** 通用 codec 吞吐低，串行解压又与实际计算争关键路径。<br>**[approach]** 直接存符号和尾数，仅对指数做可逆整数变换和分层 bit packing；在 Ascend 上逐层解压，把下一层解压与当前层前向重叠。<br>**[evidence]** [Fig. 10](https://arxiv.org/pdf/2604.03298v2#page=11) 在单 Ascend 910B2、Transformers 上预热 10 次、测 50 次，Falcon-40B 相对未压缩 CPU offload 的最大 TTFT、TPOT 加速分别为 6.3×、4.9×，相对 HANS 为 1.8×、1.7×。<br>**[takeaway]** 基线是部分 CPU offload：例如 Falcon、batch 4 的若干层权重搬运占近 80% 执行时间；6.3× 是这种条件下的最大 TTFT 改善，不是全驻留或在线吞吐。 |
| 2026 | [LILo: Harnessing the On-chip Accelerators in Intel CPUs for Compressed LLM Inference Acceleration](https://doi.org/10.1109/HPCA68181.2026.11408577) | HPCA 2026 | **[full-text pending]**<br>**[problem]** 当 Xeon 主存装不下完整模型时，逐步从存储取回权重会拖慢解码。<br>**[gap]** 无损压缩减少容量缺口，但按需解压也占用片上资源，节省的读盘时间未必能抵消解压开销。<br>**[approach]** [HPCA 作者摘要](https://2026.hpca-conf.org/details/hpca-2026-main-conference/54/LILo-Harnessing-the-On-chip-Accelerators-in-Intel-CPUs-for-Compressed-LLM-Inference-)介绍 IAA、AVX 和 AMX 协作，使解压和推理并行，保留原始权重精度。<br>**[evidence]** 作者复现图 11 时[截取 Llama 405B 的 21 层](https://github.com/ece-fast-lab/HPCA-2026-LILo/blob/b74a10c6c6256a632805e68277e4cdbca5bc4902/scripts/step_0_env_setup/crop_llama.py#L21-L54)。[绘图脚本](https://github.com/ece-fast-lab/HPCA-2026-LILo/blob/b74a10c6c6256a632805e68277e4cdbca5bc4902/fig_gen/generate_figures.py#L181-L242)将计算计时乘 6，压缩权重按原大小的 70.86% 估算，再将容量缺口除以存储带宽、乘输出长度，加到计算时间上。<br>**[takeaway]** 该曲线把存储等待与计算相加，未扣除两者重叠。带宽来自日志拟合，[拟合失败时回退到 3.7 GB/s](https://github.com/ece-fast-lab/HPCA-2026-LILo/blob/b74a10c6c6256a632805e68277e4cdbca5bc4902/fig_gen/generate_figures.py#L142-L167)，不能据此认定每个容量点都做了完整模型实测。<br>**待核问题** 定稿中哪些容量点有完整模型墙钟对照？实测存储带宽、读盘与计算的重叠比例分别是多少？ |
