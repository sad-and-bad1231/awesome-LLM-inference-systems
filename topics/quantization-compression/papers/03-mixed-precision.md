# 量化与压缩 · Mixed Precision & Bit Allocation

[← 专题入口](../../quantization-compression.md) · [工业实现](../industry.md) · [组织与固定平台](../platform.md) · [研究问题与论文](README.md) · [问题速查](README.md#问题速查) · [上一册](02-activation.md) · [下一册](04-kv.md)

<a name="mixed-precision--bit-allocation-8"></a>

### Mixed Precision & Bit Allocation (12)

区别位宽映射、运行时选档、跨存储层按需恢复：三者的成本分别落在算术、切换和读路径。

#### 任意位宽如何映射到真的有利的算术路径

##### 任意位宽如何转成硬件能执行的乘法？

**同题辨析** · Kameleo 从串行累加截取候选，ADAngel 按形状派发，MixLLM 重排高精列，DartMoQP 合并同位宽微专家。ULMoE 匿名稿第 2 页每 64 个权重另用 32 位存元数据，2 位主路径已需 2.5 bit/权重，显著通道另计。固定批量对照 GPTQ-Int4，读量与启动次数如何随活跃专家数变化？

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [ULMoE: Algorithm-System Co-design for Efficient Ultra-Low-Bit MoE Compression and Serving](https://openreview.net/forum?id=wcQVK7UR0H) | [ICLR 2027 · Accept](https://openreview.net/forum?id=wcQVK7UR0H&noteId=hc63X2rNzy) | **[problem]** 稀疏路由使每个专家收到的行数较少，权重读取在较大服务批量下仍限制分组矩阵乘。<br>**[gap]** 超低位表示如果需要不规则查表或额外解码，容量下降未必能转成吞吐。<br>**[approach]** ULMoE 为专家分组矩阵乘设计两级整数尺度，每 64 个权重的元数据合并成对齐的 32 位字，连同权重平均 2.5 bit。<br>**[evidence]** [匿名稿 图 9](https://huggingface.co/datasets/ngocquanofficial/iclr2027-submissions/resolve/063d1e8e2404221fee796fbeb90058763265818e/pdfs/w/wcQVK7UR0H.pdf#page=18) 双 RTX PRO 6000、Qwen3-235B TP2、输入 122–130、输出 1024，离线 batch 128 时 GPTQ-Int4 与 ULMoE 分别为 1901 和 2376 tok/s。<br>**[takeaway]** Int4 到 B=209 为 2379 tok/s，ULMoE 到 B=256 为 3156 tok/s；等批的 1.25×、各自容量上限与在线 30 tok/s/user 的包络比 1.93× 口径不同。 |
| 2026 | [Kameleo: In-Situ Activation-Precision Selection for Bit-Serial LLM Accelerators](https://arxiv.org/abs/2611.25971) | arXiv 2026 (Nov preprint) | **[problem]** bit-serial GEMM 的时间随激活尾数位数上升，但各层可接受的截断幅度不同。<br>**[gap]** 固定每层位宽的离线配置不能直接利用当前输入在执行时暴露的误差信号。<br>**[approach]** 同一次 bit-serial 累加沿途采集多个截断候选，用完整累加值作对照选择后续使用的尾数长度。<br>**[evidence]** [图 2b](https://arxiv.org/pdf/2611.25971v1#page=3) 在 WikiText-2 上扫容差 0.15–0.6，Llama2-13B、Llama3.1-8B、Qwen2.5-7B 和 Yi1.5-34B 的 prefill MXU 周期相对 W4A16 缩短 1.91–2.83 倍。<br>**[takeaway]** 四模型的 PPL 增幅均不超过 1% 只验证到容差 0.32，不能将上端倍率当等质量点，周期来自解析计数及 RTL 仿真。 |
| 2026 | [ADAngel: Accelerating Arbitrary-Precision Quantized LLMs with Adaptive Computing Mapping](https://www.usenix.org/conference/osdi26/presentation/liu-yao) | OSDI 2026 | **[problem]** 任意 W/A 位宽无法直接映射到固定形状的 Tensor Core，最优拆法随矩阵 M 改变。<br>**[gap]** 总向上补到 INT8 浪费算术，逐 bitplane 执行又让中间值与 launch 开销放大。<br>**[approach]** 离线在目标设备上测量候选实现，运行时按矩阵形状查派发表，在 bitwise、分解与填充等算术路径中选择。<br>**[evidence]** [§6.4 图 12–13](https://www.usenix.org/system/files/osdi26-liu-yao.pdf#page=13) 的 A100-80GB、Llama-3-8B，对 QServe W4A8KV4 报告 TTFT 加速 2.12×、TPS 提高至 1.72 倍，分别扫 B=1/4 下的提示长度与 64/512 token 提示下的批量。<br>**[takeaway]** 两个指标来自不同扫描，Jetson AGX Orin 未能运行 QServe，不能沿用 A100 的对照。 |
| 2026 | [MixLLM: LLM Quantization with Global Mixed-precision between Output-features and Highly-efficient System Design](https://proceedings.mlsys.org/paper_files/paper/2026/hash/a66caa1703fe34705a4368c3014c1966-Abstract-Conference.html) | MLSys 2026 | **[problem]** 按输出 feature 灵敏度分配比特可比统一 W4 更保质，却容易生成难执行的混精形状。<br>**[gap]** 散落的高精度元素若靠稀疏 kernel 补算，会牺牲 Tensor Core 利用率。<br>**[approach]** 全模型联合选高精输出通道，先重排成连续分区，分区共用 A8 输入，用融合 GPU kernel 处理不同权重位宽。<br>**[evidence]** [MLSys §§4.1、4.3](https://proceedings.mlsys.org/paper_files/paper/2026/file/a66caa1703fe34705a4368c3014c1966-Paper-Conference.pdf#page=8) 报告单 A100、vLLM、B2、1000 入/1000 出下 W4.4A8 输出吞吐为 FP16 的 1.41×，但模型清单写 Mistral 7B v0.3，测速段写 Mixtral-7B。<br>**[takeaway]** [作者基准脚本补丁](https://github.com/microsoft/MixLLM/blob/00263510f9760d3a1d958a388e0e7c25961a7d59/vllm_v0.9.0_patch/0003-add-more-benchmark-results.patch#L20-L71) 测的是 Qwen2.5-7B，且只给 10% INT8 权重组加 `--enforce-eager`；复测要对齐执行模式，不能把 1.41× 归给 MoE。 |
| 2026 | [DartMoQP: A Unified Framework for Mixed-Precision Quantization and Pruning of Mixture-of-Experts Models](https://arxiv.org/abs/2612.18252) | arXiv 2026 (v1 preprint) | **[problem]** MoE 权重只剩一两位预算时，剪掉部分神经元和给保留部分多分一位要共同决策。<br>**[gap]** 先剪后量化会锁死分配，任意混排又会把一次专家计算拆成许多小核。<br>**[approach]** 把剪枝作为 0 bit 候选，按重建损失做动态规划，排序后把同位宽的微专家合并成连续块再执行。<br>**[evidence]** [附录 A.2](https://arxiv.org/pdf/2612.18252v1#page=13) 的单张 32 GB 消费卡、Qwen3-30B-A3B、B=1，1 和 2 bpw 原型最佳生成速度分别为 14.2 与 13.2 tok/s，仍低于统一 FP8 的 16.5 tok/s。<br>**[takeaway]** 对照[作者另测的整模开销](https://github.com/zzningxp/DartMoQ/blob/91d0f499b8014b1b571fb37cbfb44c9f501d9321/roadmaps/inference_bench_1031.md#L27-L36)，名义 1/2 bpw 含元数据和未量化部分后为 1.695/2.626，不宜按权重位宽线性推算速度。 |

#### 用实时预算决定哪些权重值得保留精度

##### 运行时如何把额外位宽分给重要权重？

**同题辨析** · PagedWeight 决定为 KV 释放哪些权重页。另两篇出自同组：[Context-Aware §8](https://arxiv.org/html/2610.15640v3#S8) 与 [Price of Precision A10.5](https://arxiv.org/html/2610.15629v3#A10.SS5) 的流式换权峰值 3.23→2.35 GB 只算一份证据。前者看何时切档、能否升回去，后者看换核后是否还该用低位。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [PagedWeight: Efficient MoE LLM Serving with Dynamic Quality-Aware Weight Quantization](https://arxiv.org/abs/2607.16184) | arXiv 2026 (preprint) | **[problem]** MoE 中请求、token 与被路由 expert 对低位误差的敏感度不同，统一 bit 预算会浪费显存或损伤质量。<br>**[gap]** 静态混精即使选对了敏感专家，也不能随 KV 压力回收或补回权重页。<br>**[approach]** 按请求的 KV 块占比汇总路由与 prompt 信号，结合离线灵敏度，优先移出每释放一字节预计损失最小的专家位平面，恢复时先回迁再提高位宽。<br>**[evidence]** [表 2–4](https://arxiv.org/pdf/2607.16184v1#page=9) 中 Qwen1.5-MoE-A2.7B 在 RTX 6000 Ada 上的 LongBench 三项均分，9.86 GB 时为 17.0% 对 APL-3bit 的 12.2%（9.40 GB），约 15 GB 时为 16.8% 对 APL-6bit 的 17.0%。<br>**[takeaway]** 长度 2048、B4、同占 12.28 GB 时，394.8 对 404.1 tok/s 比的是统一量化；要隔离动态迁页，另看关闭迁页的静态混精消融（C4 困惑度 10.06→10.33）。 |
| 2026 | [Context-Aware Precision Scheduling for Small Language Models](https://arxiv.org/abs/2610.15640) | arXiv 2026 (preprint; Oct 11) | **[problem]** context 拉长后 attention 与 KV 时间侵蚀 decode deadline，短 prompt 上选出的静态权重档可能失效。<br>**[gap]** 按模型字节估时会忽略格式不同所走的 kernel，而永久采用最终低位档会提前损失质量。<br>**[approach]** 按上下文长度预排逐组权重切换，沿用 KV；[流式预取](https://arxiv.org/html/2610.15640v3#A6.T1)能重新载入高精度副本，只在原地降位则无法恢复已丢的信息。<br>**[evidence]** [表 A3.4](https://arxiv.org/pdf/2610.15640v3#page=17) 的 Radeon 780M、Llama-3.2-1B、两段留出文本、16K 上下文、77 ms 目标，动态方案与固定 Q8 的单步 P99 为 72.86/85.18 ms，KL 为 0.00574/0，达标率为 99.7%/83.1%。<br>**[takeaway]** 同一 16K 实验把最终低位组合从第一步用到底，p99 还能降至 70.66 ms，但 KL 升至 0.03785；动态换档买的是质量与 deadline 的折中，不是全局最快。 |
| 2026 | [The Price of Precision: A Calibrated Cost Model for Mixed-Precision LLM Serving](https://arxiv.org/abs/2610.15629) | arXiv 2026 (preprint; submitted Oct 11) | **[problem]** 跨后端用平均位宽直接预测 TTFT 或 TPOT 会漏掉 attention、固定开销和格式对应的 kernel。<br>**[gap]** 相同字节数的配置不保证相同延迟，某些更低位路径在 prefill 甚至更慢。<br>**[approach]** 从少量实测拟合分阶段、分组且随 context 变化的代价，加入预算求解后再运行混精配置。<br>**[evidence]** [表 A7.2](https://arxiv.org/pdf/2610.15629v3#page=29) 的 MI355X、Qwen3-4B、B=8，块缩放 FP8 对 BF16 的 decode 时延比从默认 vLLM Triton 的 2.22 降到调优 AITER Triton split-K 的 0.81，后者 prefill 仍为 1.21。<br>**[takeaway]** 换核要重估时间，均值也不保尾部：[表 A10.1](https://arxiv.org/html/2610.15629v3#A10.T1) 的 Radeon 780M、Llama-3.2-1B 上，校准与按字节估时的方案各测 4,608 步，均值 38.4/39.4 ms、KL 0.0066/0.0101，超过 60 ms 却有 13/7 步。 |

#### 在不同存储层和上下文按需购买精度

##### 怎样按层级带宽和上下文动态取精度？

**同题辨析** · StrataFlux 让细化位留在慢层，Coffee 在 GEMM 与 KV 读取时选精度。Coffee 表 3 的 288 颗加速器建模中，Llama-3.1-8B 短请求（1.4K 入、0.2K 出）、同为 B=4096，吞吐只比 PLENA 高约 0.23%，每焦耳产出反而较低。长请求两者取不同批量上限，需固定可运行批量再找上下文长度的交点。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [StrataFlux: Memory-Hierarchy-Native Low-Bit LLM Inference](https://arxiv.org/abs/2611.08363) | arXiv 2026 (Nov 5 preprint) | **[problem]** 单一低位 resident 权重或 KV 在容量紧张时可装下模型，但最敏感的请求遇到难例会掉质量。<br>**[gap]** 把全部高精度副本也常驻显存会丢掉可服务容量；同步搬运全部修正同样会破坏 decode。<br>**[approach]** 显存保留低位主体，把细化位放在更低存储层，只选择少量权重或 KV 并异步恢复。<br>**[evidence]** [表 A39](https://arxiv.org/pdf/2611.08363v1#page=34) 的 PG-19 128K、KVQuant 2-bit + 1% outliers，按两 token 一组取回 1/128 的细化数据、K/V 各补 4 bit，Llama-3.1-8B-Instruct 的 PPL 从 11.71 降至 10.46，Qwen3-8B 从 14.40 降至 13.07。<br>**[takeaway]** 应同时复测 fetch fraction、链路和 PPL；离线质量对照不是无限并发服务吞吐。 |
| 2026 | [Elastic Precision: Software-Hardware Co-Design of a Mixed-Precision Architecture for Long-Context LLM Inference](https://arxiv.org/abs/2611.00915) | arXiv 2026 | **[problem]** 长上下文 decode 读 KV 的代价占比上升，统一低位又会在重要 token 和乘法中放大误差。<br>**[gap]** 固定精度不会随着上下文和访问分布改变；短上下文额外元数据还可能挤掉可用 batch。<br>**[approach]** Coffee 将逐 GEMM 精度选择与 KV 混精读取及低重要性 V 跳读共同设计到专用数据通路。<br>**[evidence]** [表 3](https://arxiv.org/pdf/2611.00915v1#page=10) 的 PG-19、Llama-3.1-8B、114K 入 5K 出，288 颗加速器的建模吞吐为 Coffee 17960 tok/s（B=119）对 PLENA 7030 tok/s（B=147）。<br>**[takeaway]** 两者取各自最大可用批次，1.4K 入 0.2K 出、同为 B=4096 时能效反为 140.07 对 146.81 tok/J，4 张 B200 的实测是另一组。 |

##### 突发负载下应合并缓存池还是降低精度？

**同题辨析** · 某种格式频繁逐出而其他池空闲时，先用 Allotrope 的合池消融检查静态分区。总容量或步时仍超限时，再看 Downshift 降位与回验，观测抢占率、未提交输出和 SLO 达标率。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [Downshift: Dynamic KV Cache Quantization to Avoid Preemption in LLM Serving](https://arxiv.org/abs/2612.18060v2) | arXiv 2026 (v2 preprint) · [v1 旧题 Downshift: Workload-Adaptive LLM Serving with Dynamic KV Precision](https://arxiv.org/abs/2612.18060v1) | **[problem]** 突发期间请求入场后仍会增长，KV 池可能在解码中途耗尽。<br>**[gap]** 仅在准入时限流预知不了增长，固定低精度又让轻载请求也承担质量损失。<br>**[approach]** 把嵌套 INT8 的低位独立成块，按缺页或步时压力释放到 INT4/K4V2，同一图通过逐页描述符读混合精度。<br>**[evidence]** [表 2b](https://arxiv.org/pdf/2612.18060v2#page=11) 的单 RTX PRO 6000、Qwen3-8B、Azure Code 中档负载、KV 池限至 70%，在内存控制上加时延控制，TTFT≤2 s 且平均 TPOT≤100 ms 的请求占比从 65.2% 升到 89.2%，抢占 483→199。<br>**[takeaway]** 此消融只检验何时降位，若需逐 token 匹配 INT8 还要按 §3.5 缓发并回验，持续过载时可能没有空闲算力。 |
| 2026 | [Unifying Mixed-Precision KV Cache Policies for LLM Serving with Allotrope](https://arxiv.org/abs/2612.14202) | arXiv 2026 (v1 preprint) | **[problem]** 多轮服务把同一模型的历史分成不同格式，各格式的容量需求随会话变化。<br>**[gap]** 按格式均分内存会一池满而另一池空，每步全量还原还会抵消压缩收益。<br>**[approach]** 虚拟页表把异构页映射到共享 slab，按查询量选择融合读取或还原后调用原生 attention，再合并分段结果。<br>**[evidence]** [§7.5 图 13a](https://arxiv.org/pdf/2612.14202v1#page=12) 的 RTX PRO 6000、Qwen3-32B-FP8、18 会话，在组合 attention 上加共享池，TriAxialKV 命中率从 40.4% 升到 93.8%、吞吐 3.17×，DiffKV 从 32.3% 升到 39.5%、吞吐 1.12×。<br>**[takeaway]** TriAxialKV 的 2-bit 页占缓存的 79.2% 却只分到约三分之一容量，DiffKV 合池后工作集仍溢出，先区分分区浪费与总容量不足。 |
