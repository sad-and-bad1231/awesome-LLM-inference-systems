# 分布式与分离式服务 · 研究问题与论文

[← 专题入口](../../distributed-serving.md) · [工业实现](../industry.md) · [组织与固定平台](../platform.md)

[同题对照](#同题对照) · [问题速查](#问题速查) · [分册目录](#papers-165)

## Research directions (5)

先找决定请求能否继续的资源。一次迭代在等最慢 rank，先查分片与同步；下一阶段迟迟不能运行，先查目标容量、状态有效性与传输；整个副本还不可用，再查冷启动或故障接管。对照 [SAGE 并行优化](https://workbench.sage.org.ai/#/topics/distributed-parallel-optimization)、[P/D 分离](https://workbench.sage.org.ai/#/topics/pd-disaggregation)和[控制面](https://workbench.sage.org.ai/#/topics/distributed-inference-control-plane)时，分别以一次迭代、一次交接和一次副本生命周期为单位。

| Direction | Papers | What to work on |
|---|---:|---|
| [Parallelism & Scale-Up](01-parallelism.md#parallelism--scale-up-27) | 27 | 在相同 TP/PP/EP/CP 卡数预算下，缩短最慢分片的时间能否抵消重分片与同步？ |
| [Disaggregated Compute Stages](02-disaggregation-1.md#disaggregated-compute-stages-42) | 42 | P/D、Attention–FFN 或智能体之间交接时，谁分配目标页，谁保证下一步能消费状态？ |
| [KV Transfer & Communication](03-transfer.md#kv-transfer--communication-33) | 33 | 恢复历史时，哪条路径能让末页更早可读？每步集合通信中，最后一个 rank 的等待又能隐藏多少？ |
| [Fleet Scaling & Reliability](04-fleet-1.md#fleet-scaling--reliability-33) | 33 | 扩容或故障后，副本何时能接流量，已提交的请求何时能续跑？ |
| [Heterogeneous & Edge Serving](05-heterogeneous.md#heterogeneous--edge-serving-30) | 30 | 哪段工作值得跨芯片，计入重排、往返和空闲功耗后还能否满足同一时延预算？ |
| **Total** | **165** | |

## 同题对照

沿一条请求标出生产者、当前持有者、传输完成信号和首个消费者。把减少的干扰和排队与新增的排队、布局转换和未覆盖传输相抵，再按同一预算比较集群达标吞吐。若请求改道后换了模型、位置或前文，先检验[状态能否沿用](02-disaggregation-1.md#跨智能体交接怎样修复不兼容的-kv)，再比较时间。

**前沿问题 · 分离阶段以后，究竟由谁持有最后一份可恢复状态？** [P/D-Serve](02-disaggregation-1.md#跨池路由怎样平衡隔离和-kv-交接)研究传输，[MemStretch](https://arxiv.org/pdf/2612.41918v1#page=11)推迟预留，[DéjàVu 与 SpotServe](04-fleet-1.md#如何保存和迁移已提交的请求状态)分别处理在途备份和有预告的抢占。把故障放在预留后、接收后和首次提交后三处，按客户端已确认的 token 检查重放、漏发和重复。再按提示长度分桶，看晚预留释放的容量是否以长请求尾延迟为代价。

**从上游到企业实现**

| [上游决策点（独立快照）](../industry.md#上游与跨平台资料) | [企业公开证据与适用边界](../industry.md#industry-practice--engineering-developments) |
|---|---|
| [vLLM-Ascend](https://docs.vllm.ai/projects/ascend/en/v0.27.1rc/developer_guide/Design_Documents/disaggregated_prefill.html)区分 D 侧拉取与 P 侧逐层推送，[NIXL](https://docs.vllm.ai/en/stable/features/nixl_connector_compatibility/)矩阵 还限定模型与 KV 布局。先查两端能否解释同一批字节。 | [华为](https://arxiv.org/html/2508.02520)xDeepServe 披露 D 侧检查容量、触发接收、确认后 P 才释放页。[DeepInfer](https://github.com/deepseek-ai/DeepInfer/blob/f894829c56c72ac9cfc5ecae95fbe3583c9b0e60/README.md#performance-benchmarks)离线扫点 分开测阶段，无法还原上述握手、超时和排队。 |

**重点问题** · 点击论文简称进入对应小组。中栏数字沿用作者实验，右栏的[验证范围](../../README.md#验证范围)针对[固定平台](../platform.md#固定平台实验)，均为实验建议。

| 小问题与论文 | 已经验证到哪一步 | 结论边界与固定平台验证 |
|---|---|---|
| **长上下文能放下后，吞吐就会上升吗？**<br>[LoongServe](01-parallelism.md#如何沿序列切分长上下文并动态调节分片) · [Context Parallelism](01-parallelism.md#如何沿序列切分长上下文并动态调节分片) | 推理 CP 在相同总长 128K 下把新增后缀从 3.2K 拉长到 12.8K，TTFT 更低的传输方式从 Pass-Q 变成 Pass-KV。LoongServe 在 8×A800 上跑 LWM-1M-Text，以推理时延的 25 倍为门槛，最高总吞吐为 MII / LightLLM SplitFuse 的 3.85×。 | 总长度、后缀长度和整体服务吞吐不是同一件事。固定总卡数，核算扩缩序列分片对其他请求的挤占。<br>**本版观测** · 在模型支持的并行配置内固定总卡数和请求轨迹。分别测最长可容纳输入、相同输入下每卡交付量与跨卡暴露等待，记录并行轴的连带变化。 |
| **拆开 P/D 后交接是否划算？**<br>[Inference without Interference](02-disaggregation-1.md#跨池路由怎样平衡隔离和-kv-交接) · [P/D-Serve](02-disaggregation-1.md#跨池路由怎样平衡隔离和-kv-交接) · [Who Moved My Decode Memory?](02-disaggregation-1.md#跨池路由怎样平衡隔离和-kv-交接) | TetriInfer 在四张 V100 的测试床上模拟两种链路，拆池配置使用的卡数是共置 vLLM 的两倍。OPT-13B、128 条混合请求的平均 TTFT/JCT 低 85%/50%，累计实例时间低 21%。P/D-Serve 在昇腾上整段传输比逐块 D2D 平均时间低 46%。MemStretch 在 H20 上较 vLLM-Pull 平均吞吐高 26.3%，某些长提示 TTFT 却回升。 | 拆开执行隔离、整段传输和延后分配三个变化。先确认首字由哪端发出，再按长度看 D 端空等与被插队的请求。<br>**本版观测** · 逐请求核对末页可读、D 独立可执行和实际首步。只有调度回放能隔离等页条件时才估计被排队覆盖的部分。与共置对照时计入路由开销和所有预留卡的占用时间。 |
| **应该按阶段还是按组件分设备？**<br>[MegaScale-Infer](02-disaggregation-1.md#attention-与专家分开后如何聚合和流水) · [Efficient Multi-round LLM Inference over Disaggregated Serving](02-disaggregation-1.md#多轮请求该跟随原状态还是搬迁) | MegaScale-Infer 用 H20/L40S 分置 MoE 组件，按购置价归一的 decode 吞吐/成本最高为 H20 TensorRT-LLM 的 1.86×。AMPD 在 Llama-3.1-70B、2 req/s 下让 D 执行 13.9%–31.7% 的预填任务，按任务数统计，未按 token 加权。 | 前者每层都要交换，后者为复用已有会话而改变阶段归属。分别检查微批聚合等待与留在本地节约的传输。<br>**额外条件** · 按层拆 Attention/FFN 需要额外执行与传输路径。按每层往返次数、微批聚合和未覆盖延迟计费，单次 KV 交接不能代表它。 |
| **多模态拆分的增益落在何处？**<br>[Cornserve](02-disaggregation-2.md#编码和生成分别需要多少副本与并发) · [vLLM-Omni](02-disaggregation-2.md#如何表达多模态阶段图并传递中间结果) | Cornserve 在 16×A100、20% 音频输出的 Omni 负载上，吞吐为 HF 整体部署 3.81×。vLLM-Omni 在 BAGEL 1024² 下 T2I JCT 23.12→9.64 秒，I2I 41.39→11.12 秒。 | 同一套框架还需区分首个文本 token 与首个音频包。按相同模态占比统计，单独列出未完成请求。<br>**额外条件** · 需要相同模态编解码器及可分离的执行阶段。固定输入媒体、分辨率与质量，分别记录编码完成、首个可消费片段和最后一帧。 |
| **多副本慢在没命中，还是命中后读不回来？**<br>[MemServe](03-transfer.md#怎样缩短交接迁移与前缀恢复的暴露等待) · [DualPath](03-transfer.md#怎样缩短交接迁移与前缀恢复的暴露等待) · [When the KV Cache Is Slower Than the GPU](03-transfer.md#怎样缩短交接迁移与前缀恢复的暴露等待) | MemServe 的 1P2D 用 3 个 TP2 实例，合计 6 张 H800。只加缓存，平均/P99 TTFT 低 58%/45%。独立 3FS 网络下，DualPath 对内部 Basic 的在线容量按每秒到达的 agent 数计，DS 27B/660B 为 1.67/2.25×，不是单轮请求吞吐。 | 8×B300 的 GLM-5.3、单个预填引擎用单实例远端存储，单次 16K 命中要 0.88 s，重算只要 0.31 s。固定命中字节和到达率，以相同请求重算作为对照，另计借用网卡对在途 KV 的影响。<br>**代理实验** · 固定端点、命中和恢复字节，在同链路注入可计量的背景流量。分开记同端口排队、传输与末页可读时刻。链路竞争只能检验拥塞敏感性，双路径收益还需第二条独立读路径。 |
| **启动快是否足以应付突发？**<br>[ServerlessLLM](04-fleet-1.md#怎样让权重与执行图尽快进入可服务状态) · [BlitzScale](04-fleet-1.md#怎样让权重与执行图尽快进入可服务状态) | ServerlessLLM 的 OPT-6.7B 平均启动 0.8 秒，Ray Serve 加缓存为 8.2 秒，实验限并发一。BlitzScale 在 32×A800、72B、BurstGPT 上对 ServerlessLLM 的 TTFT/TBT 分别降 75.5%/7.4%。 | 记录扩容触发至首批可服务的时间，另测存量请求是否被抢带宽。启动优化对首字和持续出字影响并不对称。<br>**本版观测** · 同一镜像和模型分别测冷、暖文件缓存。区分进程就绪、图捕获完成与第一批达标响应，另外检查扩容期间存量请求的输出间隔。 |
| **有预告的抢占和突然故障能共用恢复结论吗？**<br>[DéjàVu](04-fleet-1.md#如何保存和迁移已提交的请求状态) · [SpotServe](04-fleet-1.md#如何保存和迁移已提交的请求状态) | DéjàVu 在四机 OPT-66B PP4 注入故障，受影响微批相对无故障的累积延迟倍率由 1.91 降至 1.24。SpotServe 在 AWS T4、LLaMA-30B、四条抢占轨迹下对重并行化的 p99 加速为 1.34–2.43×。 | 有预告时测复制是否赶得及；突然故障看故障前状态覆盖到哪一步。EEP 的单 rank 例中，11 s 后能继续，回到原吞吐 95% 则用 52 s。<br>**额外条件** · 需要可控的故障与恢复机制。分别在交接前、交接后和首次提交后中断，按客户端确认的最后一个 token 查遗漏、重复和重算。 |
| **异构卡划算的条件是什么？**<br>[HexGen-2](05-heterogeneous.md#异构芯片怎样匹配阶段与-kv-布局) · [ThunderServe](05-heterogeneous.md#异构芯片怎样匹配阶段与-kv-布局) · [Rethinking Heterogeneous System Disaggregation](05-heterogeneous.md#异构芯片怎样匹配阶段与-kv-布局) | HexGen-2 用近似相同的时租比较混合 20 卡与 8×H100 的 vLLM，Llama2-70B 在线吞吐 350 对 256 tok/s，软硬件同时改变。ThunderServe 的两张 A5000、40 Gb/s 实验把交接占比 16–30% 降至 4–9%。 | SQD 的受限 B200 代理用 tokens/J 评估层内分工，代理侧只计 SM 功耗。时租、通信占比和能效要分别回到同一 SLO 下的每请求成本。<br>**额外条件** · 需要实际可协作的多类设备、各自服务曲线和成本。单种设备只能估计在给定目标成本下最多容许的额外通信时间。 |

### 问题速查

括号为论文数，每篇只在一个小问题下完整收录。跨组比较时，先判断是[状态本身不适用](02-disaggregation-1.md#跨智能体交接怎样修复不兼容的-kv)、[能复用却来不及取回](03-transfer.md#怎样缩短交接迁移与前缀恢复的暴露等待)，还是[取回后每一步仍须远读](03-transfer.md#远端显存能否支撑活跃历史的逐步读取)。三者分别需要重算校验、首个消费者的等待时间和稳态每步的访存数据。

- **Parallelism & Scale-Up** · [如何沿序列切分长上下文并动态调节分片？](01-parallelism.md#如何沿序列切分长上下文并动态调节分片)（6） · [流水线微批如何减少阶段空泡？](01-parallelism.md#流水线微批如何减少阶段空泡)（4） · [怎样在线切换并行布局而不做完整重启？](01-parallelism.md#怎样在线切换并行布局而不做完整重启)（7） · [如何减少张量并行通信或匹配互连？](01-parallelism.md#如何减少张量并行通信或匹配互连)（7） · [视频流水提高帧率时，首帧也会更早吗？](01-parallelism.md#视频流水提高帧率时首帧也会更早吗)（3）
- **Disaggregated Compute Stages** · [跨池路由怎样平衡隔离和 KV 交接？](02-disaggregation-1.md#跨池路由怎样平衡隔离和-kv-交接)（7） · [同设备或可切换实例如何隔离不同阶段？](02-disaggregation-1.md#同设备或可切换实例如何隔离不同阶段)（4） · [attention 与专家分开后如何聚合和流水？](02-disaggregation-1.md#attention-与专家分开后如何聚合和流水)（7） · [attention 能否单独调度以及利用率怎样估算？](02-disaggregation-1.md#attention-能否单独调度以及利用率怎样估算)（3） · [多轮请求该跟随原状态还是搬迁？](02-disaggregation-1.md#多轮请求该跟随原状态还是搬迁)（3） · [跨智能体交接怎样修复不兼容的 KV？](02-disaggregation-1.md#跨智能体交接怎样修复不兼容的-kv)（2） · [多模型和 LoRA 如何共用阶段资源？](02-disaggregation-1.md#多模型和-lora-如何共用阶段资源)（4） · [编码和生成分别需要多少副本与并发？](02-disaggregation-2.md#编码和生成分别需要多少副本与并发)（7） · [如何表达多模态阶段图并传递中间结果？](02-disaggregation-2.md#如何表达多模态阶段图并传递中间结果)（3） · [如何把投机或扩散的工作放到不同阶段？](02-disaggregation-2.md#如何把投机或扩散的工作放到不同阶段)（2）
- **KV Transfer & Communication** · [怎样缩短交接、迁移与前缀恢复的暴露等待？](03-transfer.md#怎样缩短交接迁移与前缀恢复的暴露等待)（8） · [远端显存能否支撑活跃历史的逐步读取？](03-transfer.md#远端显存能否支撑活跃历史的逐步读取)（6） · [传输原语、网卡还是 PCIe 先饱和？](03-transfer.md#传输原语网卡还是-pcie-先饱和)（8） · [集合通信怎样传达就绪并缩短同步？](03-transfer.md#集合通信怎样传达就绪并缩短同步)（6） · [能否通过融合、改序或网络聚合隐藏通信？](03-transfer.md#能否通过融合改序或网络聚合隐藏通信)（5）
- **Fleet Scaling & Reliability** · [怎样让权重与执行图尽快进入可服务状态？](04-fleet-1.md#怎样让权重与执行图尽快进入可服务状态)（7） · [集群怎样按成本、功耗和资源可用性放置请求？](04-fleet-1.md#集群怎样按成本功耗和资源可用性放置请求)（8） · [如何保存和迁移已提交的请求状态？](04-fleet-1.md#如何保存和迁移已提交的请求状态)（6） · [如何缩短进程恢复与备用实例接管时间？](04-fleet-1.md#如何缩短进程恢复与备用实例接管时间)（5） · [部分 rank 故障后怎样修复通信和并行组？](04-fleet-1.md#部分-rank-故障后怎样修复通信和并行组)（4） · [外部环境状态和策略权重怎样在集群中流动？](04-fleet-2.md#外部环境状态和策略权重怎样在集群中流动)（3）
- **Heterogeneous & Edge Serving** · [异构芯片怎样匹配阶段与 KV 布局？](05-heterogeneous.md#异构芯片怎样匹配阶段与-kv-布局)（8） · [CPU 分担哪些计算才能覆盖数据传输？](05-heterogeneous.md#cpu-分担哪些计算才能覆盖数据传输)（5） · [按神经元、层、张量还是页安排驻留？](05-heterogeneous.md#按神经元层张量还是页安排驻留)（4） · [移动 SoC 如何按硬件状态决定执行路径？](05-heterogeneous.md#移动-soc-如何按硬件状态决定执行路径)（4） · [多设备协作如何处理提案、通信和共享历史？](05-heterogeneous.md#多设备协作如何处理提案通信和共享历史)（5） · [非常规硬件如何切分算子与解码工作？](05-heterogeneous.md#非常规硬件如何切分算子与解码工作)（4）

<a name="papers-146"></a>

<a name="papers-144"></a>

<a name="papers-150"></a>

<a name="papers-151"></a>

<a name="papers-152"></a>

<a name="papers-157"></a>

<a name="papers-163"></a>

## Papers (165)

- [Parallelism & Scale-Up](01-parallelism.md)（27 篇）
- [Disaggregated Compute Stages · 1/2](02-disaggregation-1.md)（30 篇）
- [Disaggregated Compute Stages · 2/2](02-disaggregation-2.md)（12 篇）
- [KV Transfer & Communication](03-transfer.md)（33 篇）
- [Fleet Scaling & Reliability · 1/2](04-fleet-1.md)（30 篇）
- [Fleet Scaling & Reliability · 2/2](04-fleet-2.md)（3 篇）
- [Heterogeneous & Edge Serving](05-heterogeneous.md)（30 篇）

## Foundations

| Paper | Venue | Representative affiliations | Why it matters |
|---|---|---|---|
| [DeepSpeed Inference: Enabling Efficient Inference of Transformer Models at Unprecedented Scale](https://sc22.supercomputing.org/proceedings/tech_paper/tech_paper_pages/pap307.html) | SC 2022 | Microsoft | **[problem]** 超大模型既可能被 latency 约束，又可能连聚合 GPU 内存都装不下，计算/通信/搬运瓶颈依部署而变。<br>**[gap]** 训练并行策略和普通推理库不会同时优化低延迟与资源受限的高吞吐。<br>**[approach]** DeepSpeed Inference 将融合 kernel 和 inference-adapted parallelism 用于低延迟，将异构 CPU/NVMe 分层调度用于容量受限离线吞吐。<br>**[evidence]** SC 对时延系统的大 dense 推理最多 1.9×、trillion-scale sparse 最多 7.3×；吞吐模式是另一口径。<br>**[takeaway]** 先选目标，再区分分布式驻留和异构卸载，避免把大模型能运行等同在线 SLO。 [全文](https://arxiv.org/pdf/2207.00032) |
| [FlexGen: High-Throughput Generative Inference of Large Language Models with a Single GPU](https://proceedings.mlr.press/v202/sheng23a.html) | ICML 2023 | Stanford · UC Berkeley · ETH Zürich | **[problem]** 单卡显存不足以加载大模型和所有 KV，反复搬权重会让单请求缓慢。<br>**[gap]** 简单逐 token 卸载不能把慢 I/O 摊给足够多的离线请求。<br>**[approach]** FlexGen 用优化器规划权重、激活和 KV 在 GPU/CPU/磁盘的放置及流水，并用大有效批和可选压缩摊销。<br>**[evidence]** OPT-175B 的一组实验有效 batch 256 约 0.69 token/s，论文的大幅相对吞吐来自极慢的单卡离线对照。<br>**[takeaway]** 这是容量/离线吞吐方案，不是低时延在线服务。 [全文](https://arxiv.org/pdf/2303.06865) |
| [DistServe: Disaggregating Prefill and Decoding for Goodput-optimized Large Language Model Serving](https://www.usenix.org/conference/osdi24/presentation/zhong-yinmin) | OSDI 2024 | Peking University · UC San Diego · StepFun | **[problem]** 混排的长 prefill 推高 decode token 间隔，两个阶段还需要不同并行与配比。<br>**[gap]** 统一 GPU 后端只能用同一资源编排折衷 TTFT/TPOT，很难兼顾双方 SLO。<br>**[approach]** 拆分 P/D 角色和并行策略，依据可达 goodput 与互连选择部署和 KV 传输。<br>**[evidence]** [OSDI §6.2 图 8–9](https://www.usenix.org/system/files/osdi24-zhong-yinmin.pdf#page=11) 以 90% 请求达标为目标：ShareGPT 对 DeepSpeed-MII 的每卡请求率最高 7.4×；LongBench 摘要（OPT-66B）对 vLLM 固定请求率，同步收紧 TTFT/TPOT 门槛可达 12.6×。<br>**[takeaway]** P/D 的收益来自消除干扰与独立配比，不能跳过 KV handoff 成本。 |
| [Splitwise: Efficient Generative LLM Inference Using Phase Splitting](https://www.microsoft.com/en-us/research/publication/splitwise-efficient-generative-llm-inference-using-phase-splitting/) | ISCA 2024 | Microsoft Research · University of Washington | **[problem]** prompt 计算和生成 token 对算力、带宽和功率的需求不同，而同卡部署绑定设备类型。<br>**[gap]** 单纯换新卡或统一功率限制，可能在不受益的 phase 上浪费成本。<br>**[approach]** 用测得的阶段特征按相同或不同 GPU 型号分池，通过 KV 交接匹配各阶段需求。<br>**[evidence]** 配置设计实验分别报告 1.4× 吞吐且成本低 20%，或同成本与功率约束下 2.35× 吞吐，并非同一结果。<br>**[takeaway]** 在目标工作负载、设备报价和互连下重算最优点，不能将低成本代表低 ITL。 [全文](https://arxiv.org/pdf/2311.18677) |

| [RingAttention with Blockwise Transformers for Near-Infinite Context](https://proceedings.iclr.cc/paper_files/paper/2024/hash/1119587863e78451f080da2a768c4935-Abstract-Conference.html) | ICLR 2024 | UC Berkeley | **[problem]** 训练超长序列时，把完整激活放在单设备上会先触及容量上限。<br>**[gap]** 仅块化单机 Attention 不会扩大可用的总内存。<br>**[approach]** 按 token 分片并沿环传 K/V 块，做在线归一化与计算通信重叠，保留全局 Attention 语义。<br>**[evidence]** [§5.1/Table 3](https://arxiv.org/html/2310.01889#S5.SS1) 的 7B FSDP 训练，32×A100 支持过百万 token，长度约为旧基线 32×。<br>**[takeaway]** 推理的计算通信约束见附录 C，但训练长度上限不是服务吞吐；对照 [推理 CP 的 Pass-Q/Pass-KV](01-parallelism.md#如何沿序列切分长上下文并动态调节分片)。 |

## Surveys

| Lens | Survey | Publication | Scope |
|---|---|---|---|
| Distributed collectives | [Collective Communication for Distributed LLM Systems: Planning, Runtime Adaptation, and Computation Coordination](https://doi.org/10.1109/MNET.2026.3724863) | IEEE Network 2026 (Early Access) | 覆盖分布式训练与推理的 Collective Communication，按通信规划、Runtime 自适应及算通协同组织研究；包含训练，不等同于 Serving-only Survey。 |
