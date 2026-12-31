# 评测与系统分析 · 研究问题与论文

[← 专题入口](../../benchmarking-analysis.md) · [工业实现](../industry.md) · [组织与固定平台](../platform.md)

[同题对照](#同题对照) · [问题速查](#问题速查) · [分册目录](#papers-134)

## Research directions (6)

先写清评测要支持的决定。选部署要看回放与模拟能否在新流量上选对配置，定位瓶颈要把请求和设备事件对齐。准备替换实现时，先查输出和故障恢复，再看加速覆盖了多少实际工作。

| Direction | Papers | What to work on |
|---|---:|---|
| [Serving Benchmarks & Workloads](01-workload-1.md#serving-benchmarks--workloads-33) | 33 | 先确定要复现的到达与会话依赖，再用真实任务检验回放选出的配置。 |
| [Performance & Efficiency Studies](02-efficiency-1.md#performance--efficiency-studies-42) | 42 | 对齐模型、任务质量和负载，分开计量容量、尾延迟、设备能耗与整机成本。 |
| [Profiling & Diagnosis](03-profiling.md#profiling--diagnosis-8) | 8 | 慢请求在等设备、主机还是工具？关闭采集再复测，检查观测本身是否改写了尾延迟。 |
| [Models & Simulators](04-modeling.md#models--simulators-22) | 22 | 区分算子预测、排队仿真与部署选型，检查校准集外的误差、排序和决策损失。 |
| [Correctness & Reliability](05-correctness.md#correctness--reliability-18) | 18 | 换缓存、批次或后端后，首个数值分歧是否改变决策？故障恢复后，后续请求还能否正确完成？ |
| [Kernel Benchmarks](06-kernel.md#kernel-benchmarks-11) | 11 | 校验数值、强基线与实际调用覆盖率，再判定生成 kernel 是否值得替换。 |
| **Total** | **134** | |

## 同题对照

先确认到达是否真的发出、失败是否还在分母、TTFT 是否从计划到达计时。联合达标吞吐按同一窗口内同时满足全部条件的完成请求数除以窗口秒数。分别通过两个边际分位数不能推出同一批请求联合通过。

**从上游到企业实现**

| [上游决策点（独立快照）](../industry.md#上游与跨平台资料) | [企业公开证据与适用边界](../industry.md#industry-practice--engineering-developments) |
|---|---|
| [vLLM 的秒桶](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L685-L724)按覆盖该秒的成功请求数计并发，按首个输出与后续 ITL 事件数计峰值。两个请求分别占 0–250、400–650 ms，`max_concurrent_requests` 为 2，实际从未重叠。若 [completions](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/lib/endpoint_request_func.py#L255-L275) 每个请求只有两次非空 `choices` 事件，另报 4 个输出 token，`max_output_tokens_per_s` 为 4，而[输出总量](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L744-L752)为 8。 | [DeepInfer](https://github.com/deepseek-ai/DeepInfer/blob/f894829c56c72ac9cfc5ecae95fbe3583c9b0e60/examples/benchmark.py#L392-L419)离线计数器按步频和配置槽位折算，[采集说明](https://github.com/deepseek-ai/DeepInfer/blob/f894829c56c72ac9cfc5ecae95fbe3583c9b0e60/examples/README.md#L77-L89)还记录了 trace 扰动。与线上已提交 token 对齐前，先恢复真实接受量和无采集窗口。 |

**重点问题** · 点击论文简称进入对应小组。中栏数字沿用作者实验，右栏的[验证范围](../../README.md#验证范围)针对[固定平台](../platform.md#固定平台实验)，均为实验建议。

| 小问题与论文 | 已经验证到哪一步 | 结论边界与固定平台验证 |
|---|---|---|
| **相同 RPS 能复现缓存压力吗？**<br>[BurstGPT](01-workload-1.md#回放是否保留突发会话和缓存身份) · [TraceLab](01-workload-1.md#回放是否保留突发会话和缓存身份) · [KVCache Cache in the Wild](01-workload-1.md#回放是否保留突发会话和缓存身份) · [From Requests to Sessions](01-workload-1.md#回放是否保留突发会话和缓存身份) | [BurstGPT 图 13–14](https://arxiv.org/html/2401.17644v5#S5.SS1) 把两条流量的前 2000 请求都缩放到 0.326 RPS；更突发的一组平均 token 延迟和吞吐都更高，不是只打乱到达的消融。TraceLab 中非零的人工轮间等待中位 1.4 分钟，LLM span 中位 5.7 秒。《KVCache Cache in the Wild》两条轨迹的 80% 复用时间分别在 10 分钟与 10 秒内。 | [FreeInference 图 14e](https://arxiv.org/pdf/2612.11778v1#page=11) 的 SWE-Bench 与人驱动流量，接近各自最小 prefill 量所需的 TTL 相差数个数量级。再用[依赖回放](01-workload-1.md#回放能否保留调用依赖并选对部署配置)检验候选排序。<br>**本版观测** · 冻结各轮输入 ID、到达时刻与输出预算，直连同一副本，对照会话内固定 cache_salt 和逐轮换盐。两组分别预热，逐请求核对到达、命中、补算量与 TTFT。闭环续写另查输入分叉。 |
| **接受长度相同为何速度和尾延迟不同？**<br>[On Evaluating Performance of LLM Inference Serving Systems](01-workload-1.md#哪项延迟真正预示-slo-或任务失败) · [SPEED-Bench](02-efficiency-1.md#投机接受率何时无法预测速度) · [When Does Better Acceptance Pay? A Controlled Study of Speculative Decoding](02-efficiency-1.md#投机接受率何时无法预测速度) | SPEED-Bench 的单 B200、Llama 3.3 70B、B32、贪心、草稿长 3 下，两法 AL 同为 2.44，速度为 1.60/1.90×。另一项 4×H100、0.25 QPS 的逐请求 TPOT 中位数改善，p99 却升至 AR 的 1.16×，不是逐 token 间隔的 p99。 | 按并发记草稿、验证、回滚与排队。再像预算扫描研究那样固定采样温度，找吞吐开始回落的位置。<br>**本版观测** · 对同一温度和负载的运行，按接受长度分桶，再比较相同桶内轮时、验证行数与尾间隔。保留未投机请求对总吞吐的贡献。 |
| **系统优化 agent 胜过同预算搜索吗，换流量还能赢吗？**<br>[InferenceBench](01-workload-2.md#系统优化-agent-的成绩能否在新流量上复现) · [ServerBench](01-workload-2.md#系统优化-agent-的成绩能否在新流量上复现) | InferenceBench 用 Mistral-7B-Instruct-v0.3，在单 H100 上按场景各给 2 小时；相对朴素 PyTorch 的四场景几何均值，SMAC 调 vLLM 为 11.53×，最佳 agent 为 8.08×。[ServerBench 图 12](https://arxiv.org/html/2611.06841v1#S10.SS5) 中，同一 27B 系统和 16 会话，开发与最终回放的合格价值比例从 76.0% 降至 16.8%；两组初始可推进分支数分处 128 个 seed 的约第 4 和第 50 百分位。 | 等预算搜索检验优化方法的增量，留出流量检验提交结果能否复用；两关分别验，不用一个综合分代替。<br>**代理实验** · 将调参和验收按会话与时间拆开。同一候选配置在两份未见流量上重放，分别记录正确性失败和达标吞吐，不把选优窗口当测试集。 |
| **每 token 能耗应该除以哪个数？**<br>[TokenPowerBench](02-efficiency-2.md#如何界定采样窗口与设备能耗边界) · [Only Accepted Tokens Count](02-efficiency-2.md#如何把能量分摊到有效输出和任务) | TokenPowerBench 在 405B/H100 上测到 FP8 权重较 FP16 每 token 能耗约低 30%。Only Accepted Tokens Count 限均值 25 ms/token、分别取达标的最低能耗配置，10/11 模型投机节省 18–69% 的每输出 token 板卡能耗。 | 统计已提交输出，草稿与拒绝计算仍进能耗。若基线达不到门槛，单列可行性。重叠请求先核对[能量分摊](02-efficiency-2.md#如何界定采样窗口与设备能耗边界)。<br>**额外条件** · 需要边界明确的功率遥测。对同一时间窗积分，分别除以提交量和合格提交量。重试成本保留在分子，另报空闲扣除策略。 |
| **采集器会不会制造被观察的停顿？**<br>[ProfInfer](03-profiling.md#如何低扰动关联请求主机和设备事件) · [StriaTrace](03-profiling.md#如何低扰动关联请求主机和设备事件) | ProfInfer 在 Orange Pi 的 BCC 配置让 decode 慢 1.63–3.67%，只收 token/graph 约 0.1%。StriaTrace 在每节点 8×H20-3e、PD 各 TP8、固定 8 req/s 下仅采 host 时 median 与 p99 TPOT 扰动均低于 1%。 | 同一到达流轮换关闭、host、设备三档。若改进与扰动同量级，需独立无采集复测。<br>**本版观测** · 用相同预热和请求序列，交错运行无采集与 CPU、NPU 联合采集。若采集使图路径变化，该轮只用于定位，另报扰动。 |
| **模拟器的平均误差能否支撑扩容？**<br>[Vidur](04-modeling.md#模拟器能否重现排队缓存和动态吞吐) · [LLMServingSim 2.0](04-modeling.md#模拟器能否重现排队缓存和动态吞吐) · [COPE](04-modeling.md#如何预测拓扑分离或卸载的收益边界) | Vidur 静态 P95 最大误差 3.33% 排除排队，动态测在容量 85%。LLMServingSim 2.0 在 A6000/H100 的时序吞吐平均误差为 5.14/3.29%。 | COPE 表 5 的 Qwen3 Q8 在 RTX 5090 上绝对百分比误差均值低于逐算子模拟，前三名只命中 30/45，对照为 45/45。平均误差小仍可能选错刚好跨过 SLO 的配置。<br>**额外条件** · 需要可输入相同到达轨迹的模拟器。固定一个排队拐点附近的留出负载，比较预测与实测是否选中相同最小资源配置。 |
| **缓存压缩和缓存复用如何分别验真？**<br>[The Pitfalls](05-correctness.md#缓存改变后怎样验证决策保持一致) · [When KV Cache Reuse Fails in Multi-Agent Systems](05-correctness.md#缓存改变后怎样验证决策保持一致) | The Pitfalls 对相同淘汰条件重算压缩评分。When KV Cache Reuse Fails 的渐进细化消融中，不打乱候选时 JCR 100%→28.76%，任务准确率只从 45.09% 到 43.79%。 | 前者查比较是否公平，后者查决策是否稳定。用同一输入全重算作配对参考，保留逐例决策变化。<br>**本版观测** · 先用未压缩的全重算和合法前缀复用核对下一步输出与任务决策。若另有压缩路径，加入只压缩和同时开启两组，检查交互项。 |
| **生成 kernel 的正确率就是可替换率吗？**<br>[KernelBench](06-kernel.md#通过正确性后还有多少内核真正快于强基线) · [KernelBench-Verified](06-kernel.md#通过正确性后还有多少内核真正快于强基线) | KernelBench 中 DeepSeek-R1 在 L40S 单次生成对 Eager，三级 fast₁ 为 12/36/2%。Verified 中 GPT-5.5 在 H200 每题试五次：247 道有效题里 4 题未通过、112 题正确但不快、131 题正确且快于 TF32 基线。 | Fast@1 的 1 指严格超过 1×，不是只试一次。两套实验的设备、模型和预算都变了，不能直接排名。<br>**额外条件** · 固定题单、参考实现和容差，报告剔除项及原因。对过线题继续检查是否实际替换、是否缩短端到端时间。 |

### 问题速查

括号为论文数。每篇只在一个小问题下完整收录，跨问题对照沿用同一条目。

- **Serving Benchmarks & Workloads** · [回放是否保留突发、会话和缓存身份？](01-workload-1.md#回放是否保留突发会话和缓存身份)（9） · [回放能否保留调用依赖并选对部署配置？](01-workload-1.md#回放能否保留调用依赖并选对部署配置)（4） · [哪项延迟真正预示 SLO 或任务失败？](01-workload-1.md#哪项延迟真正预示-slo-或任务失败)（5） · [设备时间、等待占用和任务成本怎样分摊？](01-workload-1.md#设备时间等待占用和任务成本怎样分摊)（8） · [系统优化 agent 的成绩能否在新流量上复现？](01-workload-2.md#系统优化-agent-的成绩能否在新流量上复现)（7）
- **Performance & Efficiency Studies** · [供给、调度和并行通信分别限制多少容量？](02-efficiency-1.md#供给调度和并行通信分别限制多少容量)（9） · [压缩、分片和访存如何改变实际瓶颈？](02-efficiency-1.md#压缩分片和访存如何改变实际瓶颈)（6） · [投机接受率何时无法预测速度？](02-efficiency-1.md#投机接受率何时无法预测速度)（8） · [如何界定采样窗口与设备能耗边界？](02-efficiency-2.md#如何界定采样窗口与设备能耗边界)（8） · [如何把能量分摊到有效输出和任务？](02-efficiency-2.md#如何把能量分摊到有效输出和任务)（5） · [端侧与异构设备的标称算力能兑现多少？](02-efficiency-2.md#端侧与异构设备的标称算力能兑现多少)（6）
- **Profiling & Diagnosis** · [怎样隔离冷启动、硬件与软件栈差异？](03-profiling.md#怎样隔离冷启动硬件与软件栈差异)（3） · [如何低扰动关联请求、主机和设备事件？](03-profiling.md#如何低扰动关联请求主机和设备事件)（4） · [怎样追踪跨工具调用的完整等待？](03-profiling.md#怎样追踪跨工具调用的完整等待)（1）
- **Models & Simulators** · [设备与算子模型怎样预测执行时间？](04-modeling.md#设备与算子模型怎样预测执行时间)（5） · [模拟器能否重现排队、缓存和动态吞吐？](04-modeling.md#模拟器能否重现排队缓存和动态吞吐)（5） · [如何预测拓扑、分离或卸载的收益边界？](04-modeling.md#如何预测拓扑分离或卸载的收益边界)（9） · [怎样给不确定负载下的容量和排队设界？](04-modeling.md#怎样给不确定负载下的容量和排队设界)（3）
- **Correctness & Reliability** · [缓存改变后怎样验证决策保持一致？](05-correctness.md#缓存改变后怎样验证决策保持一致)（6） · [如何定位数值漂移并检验批不变性？](05-correctness.md#如何定位数值漂移并检验批不变性)（6） · [运行时异常与恢复怎样做回归验证？](05-correctness.md#运行时异常与恢复怎样做回归验证)（6）
- **Kernel Benchmarks** · [通过正确性后还有多少内核真正快于强基线？](06-kernel.md#通过正确性后还有多少内核真正快于强基线)（6） · [新 ISA、DSL 和端侧后端如何检验泛化？](06-kernel.md#新-isadsl-和端侧后端如何检验泛化)（4） · [通信怎样在同一拓扑同时验收正确性与性能？](06-kernel.md#通信怎样在同一拓扑同时验收正确性与性能)（1）

<a name="papers-100"></a>

<a name="papers-105"></a>

<a name="papers-106"></a>

<a name="papers-116"></a>

<a name="papers-127"></a>

<a name="papers-133"></a>

## Papers (134)

- [Serving Benchmarks & Workloads · 1/2](01-workload-1.md)（26 篇）
- [Serving Benchmarks & Workloads · 2/2](01-workload-2.md)（7 篇）
- [Performance & Efficiency Studies · 1/2](02-efficiency-1.md)（23 篇）
- [Performance & Efficiency Studies · 2/2](02-efficiency-2.md)（19 篇）
- [Profiling & Diagnosis](03-profiling.md)（8 篇）
- [Models & Simulators](04-modeling.md)（22 篇）
- [Correctness & Reliability](05-correctness.md)（18 篇）
- [Kernel Benchmarks](06-kernel.md)（11 篇）

## Foundations

| Paper | Venue | Representative affiliations | Why it matters |
|---|---|---|---|
| [Efficiently Scaling Transformer Inference](https://proceedings.mlsys.org/paper_files/paper/2023/hash/c4be71ab8d24cdfb45e3d06dbfca2780-Abstract-mlsys2023.html) | MLSys 2023 | Google Research | **[problem]** 大模型在 TPU 多芯片执行时，prefill、decode 对算力、通信和权重/KV 内存的压力不同。<br>**[gap]** 一套静态切分适合高吞吐，未必适合交互低时延；注意力头数也限制可用的分片。<br>**[approach]** 用分析模型对照 1D/2D weight-stationary、gathered 布局和 MQA，再实测效率和延迟的 Pareto 前沿。<br>**[evidence]** [MLSys 全文](https://proceedings.mlsys.org/paper_files/paper/2023/file/c4be71ab8d24cdfb45e3d06dbfca2780-Paper-mlsys2023.pdf) §4.4/Fig. 1：PaLM-540B、context 2,048 时，低延迟前沿 INT8 权重、batch 64 为 28.5 ms/token，BF16 最低 36.9 ms/token；batch ≥512 时比较的是每 token 的 chip-seconds，而非同一个延迟点。<br>**[takeaway]** 这里 INT8 减少权重读取，矩阵乘仍用 BF16；小 batch 在读权重时获益，batch 做大转为算术受限后，INT8/BF16 的单位 token 成本趋近。 |

**Related foundations:** [runtime scheduling](../../runtime-scheduling/papers/README.md#foundations) and [distributed serving](../../distributed-serving/papers/README.md#foundations).
