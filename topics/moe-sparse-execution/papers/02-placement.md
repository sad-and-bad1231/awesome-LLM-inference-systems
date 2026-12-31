# MoE 与稀疏执行 · Placement, Balance & MoE Serving

[← 专题入口](../../moe-sparse-execution.md) · [工业实现](../industry.md) · [组织与固定平台](../platform.md) · [研究问题与论文](README.md) · [问题速查](README.md#问题速查) · [上一册](01-routing.md) · [下一册](03-offload-1.md)

<a name="placement-balance--moe-serving-16"></a>

<a name="placement-balance--moe-serving-20"></a>

<a name="placement-balance--moe-serving-27"></a>

### Placement, Balance & MoE Serving (26)

从预测到物理放置可对照 Patterns Behind Chaos：观察 prefill 路由，以此改 decode 的重排/复制，与预测 dispatch overlap 不同。这里分三种动作：同一专家放在哪里或有几份、同一映射接收哪些请求、EP 的成员是否改变。分别记录最慢 rank、跨 rank 流量和迁移后发布新映射的停顿。

#### Replica budget and hardware-aware placement

##### 如何给热点分副本并匹配物理拓扑？

**同题辨析** · CRAFT 限副本预算，ViBE 按卡速分配，SP-ECO 允许副本闲置。[SP-ECO 表 5](https://arxiv.org/pdf/2612.16465v4#page=13) 在 DeepSeek-V4.1-Flash、EP32、2K 上下文给 MegaMoE 每卡多配两份副本并启用 EPLB，16 token/卡时 TPOT 变差，64 和 128 时改善。固定副本数改分流，再开前缀缓存查 KV 容量损失。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [CRAFT: Fine-Grained Cost-Aware Expert Replication For Efficient Mixture-of-Experts Serving](https://proceedings.mlsys.org/paper_files/paper/2026/hash/3a7f9e485845dac27423375c934cb4db-Abstract-Conference.html) | MLSys 2026 | **[problem]** 大 EP 中每层的专家倾斜程度不同，统一副本数会挤占 KV 容量而未必缩短最慢 rank 的时间。<br>**[gap]** 仅重排无法拆分单个热点专家，而作者的均匀 EPLB 对照在部分层复制过多。<br>**[approach]** 用路由分布重放估算逐层的边际均衡收益，在总副本预算内分配副本，再做逐设备内存平衡。<br>**[evidence]** 8 节点（各 8×A100 80 GB）、SGLang、泊松到达，CRA8 对照均匀 EPLB，DeepSeek-R1 和 Kimi-K2 饱和前请求吞吐平均为 1.15× 和 1.12×（[MLSys §5.2，图 8](https://proceedings.mlsys.org/paper_files/paper/2026/file/3a7f9e485845dac27423375c934cb4db-Paper-Conference.pdf#page=8)）。<br>**[takeaway]** 同时量最慢 rank 与剩余 KV；作者 goodput 指 TTFT 曲线的饱和拐点，不是按固定 TTFT/ITL 阈值计数。 |
| 2025 | [Stratum: System-Hardware Co-Design with Tiered Monolithic 3D-Stackable DRAM for Efficient MoE Serving](https://doi.org/10.1145/3725843.3756043) | MICRO 2025 | **[problem]** MoE decode 的权重读取受带宽限制，热门和冷门专家放同一层存储会让昂贵带宽不能用在高价值数据上。<br>**[gap]** GPU HBM 或普通二维 DRAM 的层级不同，简单把冷权重搬到远端会把 I/O 放回关键路径。<br>**[approach]** 把 Mono3D DRAM、near-memory compute 和 GPU 协同设计，按垂直层不同访存时延做分层，并用主题分类预测专家热门程度。<br>**[evidence]** 八级存储的建模结果中，OLMoE-1B-7B 对 RTX A6000、Mixtral-8×7B 对 2×H100（均用 vLLM 0.8.1）的平均 decode 吞吐倍率分别为 8.29×、5.39×（[§7 原文](https://arxiv.org/html/2510.05245)）。<br>**[takeaway]** 容量、带宽和计算全部共同变化，主要数字来自跨层建模，不是用现成 GPU 替换专家放置即可得到的提升。 |
| 2026 | [ViBE: Co-Optimizing Workload Skew and Hardware Variability for MoE Serving](https://arxiv.org/abs/2606.00735) | arXiv 2026 | **[problem]** 即使各 rank token 数一致，同型号 GPU 也会因频率、功率和温度不同而产生慢 rank。<br>**[gap]** 只看逻辑专家请求量的 EPLB 会把热专家安排到慢卡，均衡 token 却不均衡执行时间。<br>**[approach]** 独立测各 GPU 的实际处理速率，将负载与硬件能力共同纳入放置目标，漂移时再测并触发迁移。<br>**[evidence]** 单机 8×MI325X、vLLM 0.14.2、FP8 EP8、Sonnet 与 ShareGPT 静态放置对照，在 90% TTFT SLO 前沿，ViBE 对 EPLB 给 Qwen3-235B 和 DeepSeek-V3 增加 15% 和 12% 的可承受请求率（[§5.2，图 8](https://arxiv.org/html/2606.00735#S5.SS2)）。<br>**[takeaway]** 线上主结果先隔离放置收益；动态迁移会有短暂 TTFT 尖峰，大 EP 扩展另用实测分布外推。 |
| 2026 | [SP-ECO: Zero-Overhead Online Tile Planning for Expert-Parallel MoE Decoding](https://arxiv.org/abs/2612.16465v4) | arXiv 2026 (v4，[v1 旧题 GC-ECO: Breaking the Latency Wall in Large-Scale MoE Decoding](https://arxiv.org/abs/2612.16465v1)) | **[problem]** 小批 MoE 解码给热点专家增加副本，单步反而可能更慢。<br>**[gap]** 按 token 数均分会在多卡重复读权重，还可能把一个满 tile 切成几个尾块。<br>**[approach]** SP-ECO 在 SP-MoE 的通信分区交换路由，先拉取并计算单副本专家的工作，同时规划多副本专家的整块分配，允许部分副本闲置。<br>**[evidence]** [v4 §6.1、表 5](https://arxiv.org/pdf/2612.16465v4#page=13) 在 32 个设备上用 SGLang 0.5.23 跑 DeepSeek-V4.1-Flash，DP32+EP32、FP8 KV、关闭前缀缓存、2K 上下文、每设备 16 token。单副本 MegaMoE 的 TPOT 为 6.57 ms，每设备多 2 份后，MegaMoE+EPLB、SP-MoE+EPLB、SP-ECO 分别为 7.09、6.81、6.26 ms。<br>**[takeaway]** 表中降幅 11.7% 以 MegaMoE+EPLB 为基线。固定 SP-MoE 执行器和副本预算看后两项，降幅约 8.1%。这一步同时改变分发、规划和放置。要单看整块分配，需固定放置后再比[图 13](https://arxiv.org/pdf/2612.16465v4#page=14)的峰值 tile 数。[v1 §6.1](https://arxiv.org/pdf/2612.16465v1#page=12) 写明 8 节点 Blackwell，[v4 §6.1](https://arxiv.org/pdf/2612.16465v4#page=12) 仅说明多节点高速互连，未标设备型号。 |

##### 均衡目标该看每步负载还是活跃专家数？

**同题辨析** · Cov-EPLB 拆开同时变热的专家，METRO 让小批少读重复权重。[METRO 图 9](https://arxiv.org/pdf/2512.09277v2#page=8) 的 Phi-3.5-MoE、ShareGPT、46 ms TPOT 门槛下，EPLB 无冗余时卡在首字，增至 1.5 倍槽位后卡在 TPOT。换卡后重测每卡 64 token 以上退回轮转的切换点。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [Beyond Token Balance: Chasing the Drifting Optimum of Expert Placement in MoE Serving](https://arxiv.org/abs/2612.37069v1) | arXiv 2026 (preprint) | **[problem]** MoE 推理中，即使各卡 token 总数相近，最慢卡仍会随流量构成和互连变化而漂移。<br>**[gap]** 静态放置只平衡一次路由计数，看不到目的端通信和真实算子耗时。<br>**[approach]** [作者实现](https://github.com/myonie-git/moeving/tree/c7a23fbe29924736558370dde4788d6aec1002b0) 以预估执行时延给候选放置打分，按不同时间尺度的漂移更新布局，同时安排进入的请求。<br>**[evidence]** [端到端回放](https://arxiv.org/pdf/2612.37069v1#page=12) Qwen3-235B 一天 40115 条请求，EP8、连续批量 16384，抽取八段计时，相对 token 均衡布局，8×A100 和 8×RTX 3090 的延迟分别降 18.0% 和 43.4%。<br>**[takeaway]** 计时覆盖整套机制。固定路由轨迹后分别更换打分器、更新频率和请求排序，另计权重迁移开销。 |
| 2026 | [Cov-EPLB: Covariance-Aware Expert Parallel Load Balancing](https://arxiv.org/abs/2612.28972v2) | arXiv 2026 (preprint) | **[problem]** 多个专家同时变热时，把它们放在一张卡上会造成瞬时拖尾，即使窗口内各卡的平均负载相同。<br>**[gap]** 按窗口均值做 EPLB 看不到共同激活，用 token 数切分副本还可能多开一块 GEMM tile。<br>**[approach]** 先按路由子空间分散专家，再按共激活代价在线换位；有冗余槽时才追加按 tile 的步内分流。<br>**[evidence]** [v2 §§3–4，表 2](https://arxiv.org/pdf/2612.28972v2#page=7) 在单机 8×B200、vLLM、Inkling-2 TP8/EP8 三组长上下文 prefill 上，初始分散加均值 EPLB、零冗余 Cov-EPLB、每卡再加 2 槽的平均时延分别为 38.366、37.593、36.880 s。<br>**[takeaway]** 前两项隔离换位策略；第三项还增加了显存和步内调度，不能全部归功于协方差。 |
| 2026 | [Efficient MoE Serving in the Memory-Bound Regime: Balance Activated Experts, Not Tokens](https://arxiv.org/abs/2512.09277v2) | arXiv 2025 (v2, 2026 preprint) | **[problem]** 小批 decode 把同一专家的 token 拆给多个副本，可能让更多 GPU 读取一次整份权重。<br>**[gap]** EPLB 轮转分流能降低 prefill 的计算偏斜，却可能抬高访存受限时的 TPOT。<br>**[approach]** METRO 在小批中把同一专家的工作聚给一个副本，均衡每卡活跃专家数；实验中每卡超过 64 token 则恢复轮转。<br>**[evidence]** [v2 §VI-C、图 9](https://arxiv.org/pdf/2512.09277v2#page=8) 在 8×A100 40 GB、vLLM、Phi-3.5-MoE、InstructCoder、固定输出 64、TPOT 上限 42 ms 下，至少 90% 请求同时满足双目标时，EPLB 无冗余、1.5× 槽位与同槽位 METRO 分别支持 7.6、6.1、11.4 req/s。<br>**[takeaway]** TTFT 上限取低载无冗余 EPLB 中位数的 5 倍；切换点依赖设备算存比与 GEMM 形状。 |

#### Capacity planning across compute and memory tiers

MoE-Lens 决定 CPU/GPU 间的计算与存储分工，不做热点专家复制。它与下方[异构执行](03-offload-1.md#run-work-where-weights-are-or-overlap-cpu-and-gpu-phases)共用设备、主存和链路预算这一组对照。

##### 容量规划如何联合考虑计算与存储层？

**同题辨析** · MoE-Lens 看一次加载能摊给多少 token，[RouteSizer](../../benchmarking-analysis/papers/04-modeling.md#如何预测拓扑分离或卸载的收益边界) 估最忙卡负载。窗口并集装不下，能靠预取补救吗？[Capacity-Law v2 §8](https://arxiv.org/pdf/2612.15529v2#page=5) 撤回原预取对照，16 槽时 lag-2 只选到已驻留专家。固定路由与容量，同时核算含预取的总加载量和末次缺页等待。

**为什么 94.79% 的层窗能装下，整窗却只有 10.25%？** 复算下方 Capacity-Law 的 Qwen3-235B-A22B 路由。[四域各 2048 个位置](https://github.com/Shriniwas410/capacity-law-serving/blob/d8a3289dcefe667e81092fcb2f679913dea06c5f/measurements/traces/meta.txt#L1)，[采集器每 512 个位置清空状态](https://github.com/Shriniwas410/capacity-law-serving/blob/d8a3289dcefe667e81092fcb2f679913dea06c5f/llama-moe-trace/moe-trace.cpp#L145-L155)。因此按 16 段独立滑窗，步长 1，每个宽度 `k` 有 `16 × (513 − k)` 个窗口。每层对窗内 `8k` 个专家编号去重得 `U`；按[层取平均](https://github.com/Shriniwas410/capacity-law-serving/blob/d8a3289dcefe667e81092fcb2f679913dea06c5f/measurements/uk_umax.py#L129-L165)看 `U ≤ S` 的比例，按[最短可接纳前缀](https://github.com/Shriniwas410/capacity-law-serving/blob/d8a3289dcefe667e81092fcb2f679913dea06c5f/engine/patches/_patch_umax.py#L165-L173)则要求同一窗的 94 层全部满足。

| 窗宽 k（目标位置） | 每层固定槽数 S | 逐层可容纳比例 | 全层可容纳窗口 |
|---:|---:|---:|---:|
| 2 | 12 | 54.38% | 10 / 8176（0.12%） |
| 3 | 16 | 60.37% | 9 / 8160（0.11%） |
| 4 | 16 | 23.14% | 0 / 8144 |
| 4 | 24 | 94.79% | 835 / 8144（10.25%） |

这是**单序列目标路由的容量条件**，不是命中率。装得下仍可能需要换入；判定命中要看进入该层前的驻留集合，判定阻塞还要看最后一次搬运何时完成。分波、跨层共享槽池或草稿走了别的路由，都要重算。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [MoE-Lens: Towards the Hardware Limit of High-Throughput MoE LLM Serving Under Resource Constraints](https://doi.org/10.1145/3806645.3807594) | HPDC 2026 | **[problem]** 显存放不下权重与 KV 时，真正限制 batch 的可能是 CPU 可用内存，而不只是 PCIe 峰值。<br>**[gap]** MoE-Lightning 的比较配置没有充分消费主存；全部 attention 留 GPU 又会反复搬运 KV。<br>**[approach]** 建立 CPU 容量、GPU 计算和 PCIe 的联合模型，把 decode Attention 放 CPU，用 VSLpipe 分阶段重叠 prefill、decode 和连续权重传输。<br>**[evidence]** Mixtral-8×7B / 8×22B 与 DBRX 在单 A40 上预留显存以模拟 16–24 GB，扫 70–210 GB KV 主存预算时，相对 MoE-Lightning 的生成吞吐平均 4.6×、最高 12.4×（[§7，图 11](https://arxiv.org/html/2504.09345#S7)）。<br>**[takeaway]** 这是固定资源约束的大批生成能力，不是在线时延；主存扩大后 CPU Attention 与权重 DMA 会竞争内存带宽。 |
| 2026 | [Capacity-Law Serving of a 235B Mixture-of-Experts Model on 32 GB Host Memory: Routing Traces and Union Demand on a Consumer SSD](https://arxiv.org/abs/2612.15529v2) | arXiv 2026 (v2 preprint) | **[problem]** 多 token 共用专家缓存时，能放下一步所需的专家不代表装得下连续几步的并集。<br>**[gap]** 逐 token 的 Top-8 数量和相邻复用率都不能直接给出验证窗口的驻留需求。<br>**[approach]** 在 Qwen3-235B-A22B 四域教师强制 prefill 轨迹上统计窗口内专家并集，比较逐层容量与 94 层同时准入，另测 CPU 从 NVMe 流式解码。<br>**[evidence]** [v2 表 1–2](https://arxiv.org/pdf/2612.15529v2#page=4) 与上方按作者[四域轨迹](https://github.com/Shriniwas410/capacity-law-serving/tree/d8a3289dcefe667e81092fcb2f679913dea06c5f/measurements/traces)逐域滑窗的复算显示，四步每层平均需 18.98 个专家；排除跨重置的 36 个窗口后为 18.96，最满层的需求中位数为 28。<br>**[takeaway]** 目标路由预知给出容量上界；[v2 §8](https://arxiv.org/pdf/2612.15529v2#page=5) 撤回 v1 第 8 节和表 3 的预取对照。16 槽时 lag-2 未发起预取，oracle 虽减少按需缺失却增加总加载。旧 LRU 可能逐出同一 token 仍需的专家，依赖它的固定驻留和有界 OPT 对照也一并撤回。 |

#### Fast demand changes and live relocation

##### 用预测还是在途路由决定下一次搬迁？

**同题辨析** · Director 和 Libra 提前预测，AFORE 看在途微批，UltraEP 等本层计数。[Libra 表 10](https://proceedings.iclr.cc/paper_files/paper/2026/file/9ff1ac9a659085fed0735362cafe5e53-Paper-Conference.pdf#page=21) 的 GLM-4.5、输入 2048、批量 16 下，生成 1 个 token 快于 SGLang，生成 256 个却略慢。固定路由，按输出长度核算迁移、等待与后续解码成本。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [Patterns Behind Chaos: Forecasting Data Movement for Efficient Large-Scale MoE LLM Inference](https://doi.org/10.1109/ISCA66397.2026.00021) | ISCA 2026 | **[problem]** 生产 MoE 的专家通信高度依赖请求阶段、层与领域，均匀随机路由掩盖真实的流量倾斜。<br>**[gap]** 固定连续放置无法利用 prefill 和后续 decode 的热点相关性，但 decode 未来真实路由也不能预知。<br>**[approach]** 先用四个 200B–1000B 模型的路由轨迹刻画数据移动，再以 prefill 观测指导 decode 专家重排或热点复制。<br>**[evidence]** 8×H100 NVLink、SGLang/DeepEP、Qwen3-235B，图 17 的 MoE 计算相比默认连续放置，重排平均快 15.5%、复制平均快 12.5%（[原文图 17](https://arxiv.org/html/2510.05497)）。<br>**[takeaway]** 实机 MoE 计算和晶圆架构的模拟是两份证据，论文的 oracle 只作上界，不能声称实际部署已经实现其收益。 |
| 2026 | [Director: Accelerating Distributed MoE Serving via Online Proactive Expert Placement](https://arxiv.org/abs/2607.08782) | arXiv 2026 | **[problem]** 请求混合快速漂移时，旧放置造成通信和计算同时偏斜。<br>**[gap]** 固定映射依赖历史分布，看到当前热点才迁移则容易追逐瞬时尖峰。<br>**[approach]** 用待处理请求的级联预测器或低比特副模型估计专家需求，以受容量约束的求解器决定位置，并把真实权重迁移放进计算窗口。<br>**[evidence]** Colossal-AI/NCCL 原型在 H200 上评估 Mixtral、DeepSeekMoE、DeepSeek-V2-Lite 与 Qwen3-30B，提示来自 MATH500、WikiText-103 和 Live Code Bench；扩展实验中，相对离线放置的端到端延迟降幅从 4 卡的 11% 增至 32 卡的 48%（[§VIII-C，图 9](https://arxiv.org/html/2607.08782v1#S8.SS3)）。<br>**[takeaway]** 该结果是原型的规模对照；预测器成本、迁移暴露时间和请求漂移速度要在你的拓扑上重算。 |
| 2026 | [Libra: Effective yet Efficient Load Balancing for Large-scale MoE Inference](https://proceedings.iclr.cc/paper_files/paper/2026/hash/9ff1ac9a659085fed0735362cafe5e53-Abstract-Conference.html) | ICLR 2026 | **[problem]** 大块 prefill 内单步热点不均，按历史分布放置未必能处理这一批的尾部。<br>**[gap]** 只在路由完成后启动搬运会把副本安装放上关键路径，只预装热门副本又未必命中下一层。<br>**[approach]** [Libra](https://github.com/SNU-ARC/Libra/tree/a5a45febf1d3e948180fa186577907437d96d13d) 从前一层隐状态预测下一层专家并提前复制，真实路由完成后只在同一专家的可用副本间做 token 分片。<br>**[evidence]** 8×H200 上，图 8 的四组偏斜负载中 prefill 吞吐均高于 SGLang、EPLB、作者重实现的 Lina；附表 10 的 GLM-4.5、输入 2048、B16 对原生 SGLang，输出 1 token 时整次时延低约 11.3%，输出 256 时反高约 1.2%（[ICLR 图 8、附表 10](https://proceedings.iclr.cc/paper_files/paper/2026/file/9ff1ac9a659085fed0735362cafe5e53-Paper-Conference.pdf#page=8)）。<br>**[takeaway]** 预取保留原 top-k，但副本需要 HBM；同表更大 batch 有 OOM，比较 prefill 时还要报可运行的批量范围。 |
| 2026 | [AFORE: Attention-FFN Disaggregation with Overlapped Reconfiguration of Experts](https://arxiv.org/abs/2610.03203) | arXiv 2026 | **[problem]** A/F 分离中 FFN rank 倾斜会反压整个微批流水线。<br>**[gap]** 周期 EPLB 观察值滞后，等目标微批到 FFN 才搬权重则难藏通信。<br>**[approach]** 从 Attention 侧取目标微批的真实路由直方图，用前序微批的计算重叠 NVLink 副本安装，在微批边界切换映射。<br>**[evidence]** 两节点各 8×A100、GLM-4.5-Air 和 ShareGPT、FineWeb、CodeForces、GSM8K 上，相对同一 AFD 运行时中 Static、EPLB、HarMoEny 和 Lina 的逐负载最优值，输出吞吐高 10.1–17.6%，P95 ITL 降 7.1–9.5%（[§7，图 8](https://arxiv.org/html/2610.03203#S7.SS2)）。<br>**[takeaway]** 收益来自 AFD 特有的已知需求与提前量，不等价于同卡流水或仅靠历史预测。 |
| 2026 | [UltraEP: Unleash MoE Training and Inference on Rack-Scale Nodes with Near-Optimal Load Balancing](https://arxiv.org/abs/2606.04101v3) | arXiv 2026 (preprint) | **[problem]** 推理 prefill 的热点在层和微批间跳变，按历史窗口放好的副本可能赶不上本批。<br>**[gap]** 等待 gate 后再搬权重虽能看到真实需求，但规划和热点扇出会进入本层关键路径。<br>**[approach]** [UltraEP](https://github.com/Dots-Infra/UltraEP/tree/5490b66b70388aa8cea75321117b35af83629f14) 用本批实际计数求副本配额，复用层间缓冲并让副本接力分块传输。<br>**[evidence]** [v3 §8，表 2、图 12](https://arxiv.org/pdf/2606.04101v3#page=10) 在单机架 64 卡环境用 BF16 Qwen3-235B EP64、GLM-4.7-358B EP40 回放 STEM / Mixed 泊松到达，作者报告 prefill 吞吐对 SGLang、EPLB 为 1.56×、1.29×，对同样能看到本批计数的 EPLB+ 高 5%–24%。<br>**[takeaway]** 机架内带宽为跨架 RDMA 的 8–10 倍，曲线按平均 TTFT 比较；未给出普通跨机 decode 的等价结果。 |

##### 负载已经倾斜时从哪里借权重和算力？

**同题辨析** · vExpert 用主存冗余，MegaFlux 在设备上重排，Least-Loaded 连权重一起搬，Alcor 在源端借 CPU 算，Obscura 只在预计通信能被遮住时跨机复制。检查最后一块权重和最后一批 token 谁先就绪，别把二者的重叠时间算两次。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [vExpert: Virtualizing Expert Storage for Adaptive Load Balancing in Distributed MoE Inference](https://arxiv.org/abs/2611.06057) | [NeurIPS 2026 Poster](https://neurips.cc/virtual/2026/loc/sydney/poster/155312) | **[problem]** 没有足够 HBM 常驻副本时，动态路由倾斜难以用固定 GPU 专家槽位吸收。<br>**[gap]** 每步都搬固定数量的专家会在共享 PCIe 上产生争用，也会把小 batch 的空闲时间变为拷贝等待。<br>**[approach]** 将完整冗余权重池放进节点 DRAM，按 H2D 暴露时间和均衡收益分配虚拟槽，由单协调进程给 worker 提供已就绪权重。<br>**[evidence]** DeepSeek-V3.1 构造漂移负载中，[图 6](https://arxiv.org/html/2611.06057v1#S5.SS2) 的 64×H100、B128/256 相对无均衡 SGLang 吞吐高 12.4%/28.4%；[§5.3](https://arxiv.org/html/2611.06057v1#S5.SS3) 固定 B256，对每卡一个常驻冗余专家的 EPLB，EP32/64 分别高 11%/20%。<br>**[takeaway]** 表 1 的 1.8 TB 是每节点可用主存；默认 256 专家配置分配 646 GB，跨 NUMA 再复制升至 1.3 TB，归一化吞吐只从 1.05× 到 1.06×。 |
| 2026 | [MegaFlux: Skew-Resilient MoE Megakernels via Pipelined Expert Replication](https://arxiv.org/abs/2610.00671) | arXiv 2026 (preprint) | **[problem]** 历史均值放置遇到当前 batch 热点时，最慢 rank 的专家工作仍主宰 MoE 层。<br>**[gap]** 先拷贝副本、再做整层计算会把复制也放到关键路径，而且小 batch 不易摊掉规划成本。<br>**[approach]** 以 GPU planner 将当前路由的 token block 映射到原专家或同权重副本，在 persistent megakernel 内重叠权重、激活和局部 GEMM。<br>**[evidence]** 8×B200 EP8、vLLM 0.27.1、DeepSeek-V4-Pro-0813，160 个 LongBench-Pro 提示回放对固定放置，批中所有请求都生成首 token 的中位延迟改善 1.13–1.26×（[§5，表 1](https://arxiv.org/html/2610.00671)）。<br>**[takeaway]** 1.45× 是另一组算子 forward 几何平均；prefill 批完成时间不等于在线 P99 TTFT 或 decode 收益。 |
| 2026 | [Least-Loaded Expert Parallelism: Load Balancing An Imbalanced Mixture-of-Experts](https://proceedings.mlr.press/v306/nguyen26m.html) | ICML 2026 | **[problem]** 某些已训练 MoE 会把大量 token 给少数专家，EP 的所有收发缓冲和计算都集中到一张卡。<br>**[gap]** 固定专家放置无法临时借用其他设备的空闲算力和容量，靠强制改 top-k 又会改变模型计算。<br>**[approach]** [LLEP](https://github.com/SalesforceAIResearch/LeastLoadedEP/tree/b5b4292d3608fcfac34a2a231b1ae6b4bc5ff821) 根据本步真实负载把超额 token 连同原专家权重交给轻载 rank，按容量约束决定搬哪些并在 combine 还原结果。<br>**[evidence]** Megatron-Math 数据上的真实模型前向吞吐，gpt-oss-120b 相比标准 EP 最高 1.88×；5× 来自另外的 8×H200 极端合成倾斜单层测试（[§6，图 1](https://arxiv.org/html/2601.17111)）。<br>**[takeaway]** 相同逻辑专家运行在不同 rank，不是语义替换；整模型 forward 也不是在线 autoregressive 稳态。 |
| 2026 | [ISER-MoE: Dynamic In-Switch Replication of Hot Experts for Load Balancing in Expert-Parallel](https://arxiv.org/abs/2611.09008) | arXiv 2026 (Nov 6 preprint) | **[problem]** 每层给热点专家临时做副本时，owner 的反复发送可能变成新的分布式瓶颈。<br>**[gap]** 逐点复制随着副本数增加而重复消耗源端网口，单端口广播也不总能填满接收方带宽。<br>**[approach]** HALO-Q 分配热专家和 helper 组，SAMI 借机内 NVSwitch 固定组 multicast 分散端口注入，并与 shared expert 重叠。<br>**[evidence]** GB300、TensorRT-LLM、DeepSeek-V4-Pro NVFP4、EP8、context-only GSM8K 对关闭复制的 OFF，非复用 token 吞吐提高 17.4%；GB300 NVL72 P/D 的 Agent 编程轨迹对 OFF，输出吞吐为 +1.4–1.9%（[§6，图 10、12](https://arxiv.org/html/2611.09008#S6)）。<br>**[takeaway]** 动态规划的平衡机制有单独的 trace replay；线上各臂取最好一轮，部分共用 decode，不据此分离 planner 或外推持续收益。 |
| 2026 | [Alcor: CPU-Assisted Hot-Expert Load Balancing for Distributed MoE Inference](https://arxiv.org/abs/2612.16088) | arXiv 2026 (v1 preprint) | **[problem]** 多节点解码中，少数热点专家让整个 EP 组等最慢的 GPU。<br>**[gap]** 增加常驻副本会挤占 KV 空间，拆得太细还会重复读取权重。<br>**[approach]** 在源端 dispatch 前把部分热点任务分给本机 CPU AMX，绕过两次跨卡交换，在 GPU combine 后本地合并结果。<br>**[evidence]** [v1 图 12](https://arxiv.org/pdf/2612.16088v1#page=11) 的 DeepSeek-V4-Flash 配合 EAGLE，4 节点各 1 颗 Xeon 6971P-C 与 4 卡，EPC=1、并发 768、1024 入/1024 出，对比不卸载，随机、ShareGPT、Workbuddy 的每卡吞吐分别提高 4.2%、7.1%、7.6%。<br>**[takeaway]** 先看最慢 rank 缩短了多少，再看 CPU 和回传有没有成为新的等待点；文中未公开具体卡型。 |
| 2026 | [Obscura: Reshaping MoE Computation with Hidden Communication](https://arxiv.org/abs/2612.44469v1) | arXiv 2026 (preprint) | **[problem]** 多机 prefill 中，机内各卡即使均分了工作，整台服务器仍可能拖住其他节点的 combine。<br>**[gap]** MoonEP 只能在机内分摊热点，直接跨机复制又会和 token 争用网卡。<br>**[approach]** 从当前层两条流的计算与通信时间估算下一层各 rank 的收发余量，仅在激活与权重都能装进预算时才跨机增设副本，并分块调度传输。<br>**[evidence]** [§III、§V，图 12](https://arxiv.org/pdf/2612.44469v1#page=8) 在 8 节点共 64×H20、EP64、每 rank 每微批 4096 token 上重放相同路由，DeepSeek-V3-671B / Qwen3-235B 全深度 prefill 的最慢 rank 时延比 MoonEP 低 13.2% / 9.2%。<br>**[takeaway]** 权重形状保真、数值合成，TTFT 不含排队；短 decode 留给权重搬运的计算窗口可能不足。 |

#### Schedule requests and layers before moving weights

##### 能否通过重排请求避免移动专家？

**同题辨析** · EasyBalance 重排已就绪微批，Gimbal 协同前后端队列。Semantic Parallelism 用语义预测需求，Scaling Multi-Node 用 prefill 激活识别同类请求，Efficient Serving of LLM Agents 用工作流阶段预置专家。后面三种方案还改变放置；先冻结映射，再检查分组效果。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [EasyBalance: Cross-Layer Load Balancing in Distributed MoE Inference](https://proceedings.mlr.press/v306/wu26o.html) | ICML 2026 | **[problem]** 只在同一层内同步执行全部微批时，空闲 rank 不能借用其他层已经就绪的计算。<br>**[gap]** 复制与迁移占用额外显存和链路，而同一层真正的热点未必能仅靠重排消解。<br>**[approach]** 交错执行依赖已经满足的跨层微批，按启发式选择一组在各 rank 上互补的工作，不改 expert→device 映射。<br>**[evidence]** 8×A800 NVLink、EP8、四微批的测试覆盖 Qwen3-30B、235B 和 Moonlight-16B，图 2 的失衡相关 GPU 闲置指标相对关闭 EasyBalance 大多从至少 0.35 降到约 0.2（[§5，图 2](https://arxiv.org/html/2608.07964#S5)）。<br>**[takeaway]** 需要同时存在跨层就绪任务，且按作者公式的闲置改善不是 GPU profiler utilization 或生产 P99 的同等改善。 |
| 2026 | [Semantic Parallelism: Redefining Efficient MoE Inference via Model-Data Co-Scheduling](https://proceedings.iclr.cc/paper_files/paper/2026/hash/f0552f14388d95b19740dee809f5cad1-Abstract-Conference.html) | ICLR 2026 | **[problem]** 一条请求的首选专家集中在不同设备时，独立 DP 分配和 EP 放置会生成不必要的远端交通。<br>**[gap]** 只用平均专家 token 数部署权重，没有显式利用请求或 token 对专家的亲和性。<br>**[approach]** 从语义特征预测专家激活，离线联合放置并在线安排请求或 TP token 数据位置，让更多 activation 保持本地。<br>**[evidence]** 8 卡（各 96 GB HBM）的 attention-TP 对照中，DeepSeek-V2-Lite 在 1024 输入的 P99 TTFT 从 SGLang 的 111.19 ms 降至 100.74 ms，整请求时延中位数从 MoETuner 的 606.54 ms 降至 604.45 ms（[ICLR 表 2](https://proceedings.iclr.cc/paper_files/paper/2026/file/f0552f14388d95b19740dee809f5cad1-Paper-Conference.pdf#page=9)）。<br>**[takeaway]** 把本地激活、最慢 rank 和预测开销一起量；DP 的 SLO 定义和 TP 定长延迟不是可互换的口径。 |
| 2026 | [Coordinated Scheduling for MoE LLM Serving (Gimbal)](https://arxiv.org/abs/2606.15177) | arXiv 2026 (ATC 2026 author manuscript; archival proceedings pending) | **[problem]** 请求分到哪台 DP worker 会改变 EP 的源→专家流量，单独看队列长度容易将热点推向同一链路。<br>**[gap]** vLLM 的计数式请求分流和按聚合 token 的 EPLB 不共享源侧压力，静态亲和又跟不上瞬时负载。<br>**[approach]** 用后端队列、prefill 和专家压力影响前端分流，并按源 DP→专家的真实访问联合调整放置。<br>**[evidence]** 单机 4×H100、Qwen3-30B-A3B、BurstGPT 派生负载对 vLLM，平均 TTFT/TPOT 降 42.9%/33.3%，高负载请求吞吐约 +3%（[§6，图 12](https://arxiv.org/html/2606.15177)）。<br>**[takeaway]** 关闭了 prefix-cache matching；排队时延降低比容量增幅大得多，不是等幅的算子提升。 |
| 2026 | [Efficient Serving of LLM Agents on MoE Models](https://arxiv.org/abs/2612.44757v1) | arXiv 2026 (preprint) | **[problem]** 同一 Agent 调用从推理转入回答时，活跃专家集合会变，混批让每张卡读取更多权重。<br>**[gap]** 按程序依赖调度能确定调用顺序，按全局频率放置专家却会漏掉某个阶段局部的热点。<br>**[approach]** 用工作流阶段和 reason / answer 阶段定义 slice，按 slice 分池、预置专家，跨池转交 KV 与循环状态。<br>**[evidence]** [§§5–8，图 8、表 2](https://arxiv.org/pdf/2612.44757v1#page=9) 在 4×H200、Qwen3.5-397B-A17B、相同驻留数与 30 ms 中位 TBT 预算下，相对 SGLang 混批和默认放置，LATS/HumanEval 与 Aider 推算的 decode 吞吐分别为 1.23×、1.16×。<br>**[takeaway]** 估算按池份额加权可容纳的最大 batch，假定各池请求充足；低流量时需另计凑批和状态交接对任务完成时间的影响。 |
| 2026 | [Scaling Multi-Node Mixture-of-Experts Inference Using Expert Activation Patterns](https://arxiv.org/abs/2604.23150v1) | arXiv 2026 (preprint) | **[problem]** 多机 decode 把不同领域的请求混在一起时，同一批会跨节点访问多组专家。<br>**[gap]** EPLB 按过去的热度平衡卡间负载，未利用每条请求在 prefill 已经暴露的专家偏好。<br>**[approach]** 根据 prefill 激活聚类形成 decode 微批，再把该组经常共同访问的专家放到同一节点。<br>**[evidence]** [§§4–5，图 10–11](https://arxiv.org/pdf/2604.23150v1#page=9) 在 DP8TP8→EP64、8×128 请求、100 批的 Qwen3-235B 代表层中，对零冗余 EPLB 的 all-to-all 时间和整层时间分别低 12% 和 6%。<br>**[takeaway]** 8×H100 是采集轨迹的平台，文中未逐项注明 64 卡计时机型；padding 和等待同类请求都可能抵消局部性收益。 |

<a id="changing-ep-membership-or-the-service-quality-budget"></a>

#### Change EP membership without changing the model

##### 如何在线调整专家并行组成员？

**同题辨析** · FastEEP 在预建的最大拓扑内保留进程与通信状态，缩容时可归还物理显存。[§5.4](https://arxiv.org/pdf/2610.18451#page=11) 的双模型交接要等一方释放页，另一方才能扩回。对照独立专家池 [EaaS](../../distributed-serving/papers/02-disaggregation-1.md#attention-与专家分开后如何聚合和流水)，从缩容指令计到另一服务首次用上设备，同时查原服务最长停顿。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [FastEEP: Fast Intra-Instance Elastic Scaling for Expert-Parallel MoE Serving](https://arxiv.org/abs/2610.18451) | arXiv 2026-10-13 (preprint) | **[problem]** 流量变化时 resize EP 会销毁本来还能重用的 worker、通信组和图状态，暂停时间决定是否值得弹性伸缩。<br>**[gap]** vLLM Elastic EP 或重启把活动拓扑和运行时生命周期绑定，重建成本会淹没短波动的收益。<br>**[approach]** 保留最大拓扑的 worker、父 NCCL 逻辑组与虚拟地址，分阶段准备活动子组、NIXL peer 和权重，短 quiescence 点提交后再回收。<br>**[evidence]** 两节点各 8×H20-3e、vLLM 0.27.0/NIXL 1.2.0，六个模型中排除 Elastic EP 无法伸缩的 DeepSeek-V4-Flash 与 Mistral-Small-4，相对可比的 Elastic EP 配置，伸缩加速 4.5–11.7×、几何平均 7.0×（[§5.2，图 9](https://arxiv.org/html/2610.18451#S5.SS2)）。<br>**[takeaway]** 度量是 resize 周期，不是单步 decode 或稳态吞吐；父组逻辑保留不意味着显存缓冲一直常驻。 |
