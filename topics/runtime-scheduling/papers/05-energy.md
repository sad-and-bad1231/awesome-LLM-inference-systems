# 运行时与调度 · Power & Energy Efficiency

[← 专题入口](../../runtime-scheduling.md) · [工业实现](../industry.md) · [组织与固定平台](../platform.md) · [研究问题与论文](README.md) · [问题速查](README.md#问题速查) · [上一册](04-preemption.md) · [下一册](06-agent-1.md)

<a name="power--energy-efficiency-11"></a>

<a name="power--energy-efficiency-13"></a>

### Power & Energy Efficiency (12)

**Under power or thermal constraints.** Compare server GPU clock control (throttLL’eM/BEAM), mobile CPU/GPU/DRAM frequency coordination (CORE), and agent-level phase prediction (KAIROS). Report energy and latency jointly; power cap, joules per output token, and hardware capital costs are different outcomes.

频率、热设计、功耗和 SLO 下的能效优化。

[Server accelerator power and energy under SLO](#e1-server-accelerator-power-and-energy-under-slo) · [Mobile clocks, thermal limits and workload quality](#e2-mobile-clocks-thermal-limits-and-workload-quality)

#### E1 Server accelerator power and energy under SLO

Distinguish iteration clocks, shared slice and placement policy, and peak provisioning. Wattage, energy and GPU-hours are different outcomes.

##### 怎样分别控制峰值功率和单位有效输出能耗？

**同题辨析** · PPPR 关注供电峰值，Festina 和 EnerTune 改变共置方案。[Hardware Cliffs](../../benchmarking-analysis/papers/02-efficiency-2.md#如何界定采样窗口与设备能耗边界) 量出可行窗口内超限焦耳少了 89%，全程每轮能耗却只少了 8.7%，交互达标率从 100% 降至 90%。固定整批任务，计入排空再除以达标输出量，并单列窗口内漏期数。若仅把工作推到限额结束，峰值改善仍可能伴随总耗能增加。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [Energy-Aware Scheduling for Serverless LLM Serving on Shared GPUs](https://arxiv.org/abs/2606.30391) | [SIGOPS ATC 2026](https://atc.sigops.org/2026/accepted.html) · Festina | **[problem]** 多个可单 GPU 驻留的模型在同一 GPU 上共享频率，但各自 prefill/decode 的最佳频率可能不同。<br>**[gap]** 只做吞吐或装箱优化会把频率需求不匹配的负载放一起。<br>**[approach]** Festina 联合模型放置、SM 分区、phase-aware 频率控制和 scale-in。<br>**[evidence]** §4.1–4.2 在 8×H100 上共置可单卡容纳的 3B–14B 模型，按 Poisson 到达抽取 ShareGPT，排除超过 8192 token 的请求。ServerlessLLM、MuxServe、Aegaeon 的总耗能最高分别为 Festina 的 1.56×、1.37×、1.31×。<br>**[takeaway]** 积分从首个到达到最后一次完成，能耗比的分母是 Festina。Festina+ 的动态 HBM 降频只做了模拟，H100 实机不能这样调。 [全文](https://arxiv.org/pdf/2606.30391v2) |
| 2026 | [Phase-aware Peak Power Reduction for Minimizing the Capital Expense of LLM Inference](https://doi.org/10.1145/3797905.3815788) | ICS 2026 | **全文待重核。**<br>**[problem]** 机房按峰值配电，短暂的高功率 prefill 也可能迫使机架扩容。<br>**[gap]** GPU 限频会拖慢请求，固定储能阈值又难决定何时放电、何时为下一次尖峰充电。<br>**[approach]** PPPR 利用阶段切换安排充放电，用服务器超级电容吸收短尖峰，用机架电池平滑持续更久的聚合波动。<br>**[evidence]** [出版摘要](https://doi.org/10.1145/3797905.3815788)报告硬件平均削峰量为三种对照的 1.29×，既有 §§4–6 定位为双 V100 原型与补充 RTX 3090 测量。最高 3.53× 的 CapEx 节省额和 1.52× 的 UPS 寿命来自轨迹仿真。<br>**[takeaway]** 1.29× 的分母是对照削掉的瓦数，不能解读为总功率降低 29%。电力设施投资取决于所需容量和储能成本，不能按用电量降幅换算。<br>**待核问题** [NSF 存档](https://par.nsf.gov/biblio/10724621-phase-aware-peak-power-reduction-minimizing-capital-expense-llm-inference)标注 2027-07-05 公开。原型的采样窗口和负载是什么？仿真采用何种容量单价、电池寿命及更换成本假设？ |
| 2026 | [Beyond Utilization: Energy-Conscious GPU Sharing for Inference Serving](https://doi.org/10.1145/3830418.3843913) | SOSP 2026 | **[problem]** 多模型共址时，实例数量、GPU 切片和频率一起决定耗电与可满足的延迟。<br>**[gap]** 只看 GPU 利用率不能判断资源分配的能效，也分不清减少卡数与同一卡数变快。<br>**[approach]** EnerTune 用解析模型估计不同切片、时钟与部署下的成本，在延迟约束内分配资源。<br>**[evidence]** [SOSP 正文 §7.1、Fig. 9](https://ut-sysml.ece.utexas.edu/publications/prints/sosp2026_sinha.pdf) 在 16×A100 上回放 MAF1，多模型含 GPT-J-6B。对 Usher、FGD、GPULets、ParvaGPU 和 Additive，报告能耗因子 1.4–2.3×、功率因子 1.3–2.6×；低负载使用 8 卡，对照使用 9–12 卡。<br>**[takeaway]** 这是部署与能耗结果，不是同卡数纯 LLM 推理的加速。 |

##### 怎样在保障输出节奏的同时减少整批能耗？

**同题辨析** · throttLL’eM 和 BEAM 改变时钟或资源数量，KAIROS 再看 agent 的进度，OSR 可在空卡可用时短等。对同一到达流分别切换准入与等待，计量到最后完成，并检查各服务等级的首字和逐 token 达标率。只看平均功率会漏掉延长的执行时间。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2025 | [throttLL’eM: Predictive GPU Throttling for Energy Efficient LLM Inference Serving](https://doi.org/10.1109/HPCA61900.2025.00103) | HPCA 2025 | **[problem]** GPU 在不同 batch 与 KV 长度下有不同能效甜点，而把频率始终锁高会在低压浪费能量。<br>**[gap]** 仅看过去平均利用率或固定频率无法满足迭代级 SLO。<br>**[approach]** 投影未来 KV 压力与 batch size，以 ML 时延预测器决定实例选择和 GPU 频率。<br>**[evidence]** §VI 图 10 在 8×A100 40GB 平台上用 Llama2-13B 回放缩放后的 Azure 到达流（0.75–7.5 req/s）。对固定 TP4 的 Triton，单开扩缩容节能 20.8%，单开调频节能 30.6%，联合启用且零预测误差时节能 43.8%。<br>**[takeaway]** 预测误差到 30% 时仍节能 41.7%，联合配置的端到端延迟却最高。实验守的是 TP4 基准的 P99 门槛和平均 TBT，不能推成逐 token 尾延迟不变。 [全文](https://microlab.ntua.gr/wp-content/uploads/2025/03/throttLLeM_HPCA25.pdf) |
| 2026 | [BEAM: Joint Resource–Power Optimization for Energy-Efficient LLM Inference under SLO contraints](https://proceedings.mlsys.org/paper_files/paper/2026/hash/eb3c42ddfa16d8421fdba13528107cc1-Abstract-Conference.html) | MLSys 2026 | **[problem]** 同一频率下 prefill chunk 与 batch 构成改变能耗和排队，单独调频只覆盖一部分自由度。<br>**[gap]** 定时窗口控制按旧流量反应，突发来时升频过慢，突发结束又降得太晚。<br>**[approach]** BEAM 用解析模型做联合资源/功率配置，由事件触发调整 batch/chunk 与频率。<br>**[evidence]** §5.2 图 6 按 m-small 突发窗口重建 1 小时、平均 1800 token/s 的流量。Llama3.3-70B/8×A100 负载耗能为 vanilla vLLM 的 49%、比窗口 DVFS 低 30%，TTFT/TBT 达标分别 94.9%/94.5%。<br>**[takeaway]** 同一负载换 Qwen2.5-32B、4×A100 时耗能为 vanilla vLLM 的 53%。两项时限分开统计，不能将单项达标率视为请求同时达标率。 [全文](https://proceedings.mlsys.org/paper_files/paper/2026/file/eb3c42ddfa16d8421fdba13528107cc1-Paper-Conference.pdf) |
| 2026 | [KAIROS: Stateful, Context-Aware Power-Efficient Agentic Inference Serving](https://arxiv.org/abs/2604.16682) | arXiv 2026 (preprint) | **[problem]** Agent 在验证、工具回合等阶段之间形成大量间歇，KV 热度和计算压力不能只看请求速率。<br>**[gap]** 忙闲均值不会告诉控制器迁移代价，也会用过高频率追踪短时负载。<br>**[approach]** KAIROS 用 stateful context-aware 负载估计联动选择活跃实例和 GPU 频率，尽量保留请求上下文。<br>**[evidence]** §8 图 8，单 H100、FP8 Qwen3-Coder-30B 上固定顺序回放 mini-swe-bench 与 DABstep，0.03 个任务/s。相对关闭调频，单 agent 吞吐 P5 目标从 20 收紧到 45 token/s 时，平均功率节省从 32.9% 降至 6.3%。<br>**[takeaway]** 45 token/s 已逼近全频上限。该目标衡量 agent 进度，尚需分别看 TTFT、ITL 和完成一次任务的总能量。 [全文](https://arxiv.org/pdf/2604.16682v2) |
| 2026 | [Quicktopia: Iteration-Level GPU Frequency Control for Energy-Latency Co-Optimization in LLM Inference](https://doi.org/10.1109/CCGrid68966.2026.00014) | CCGrid 2026 | **[problem]** 推理的 token deadline 与每轮 GPU 功率需求并不一致。<br>**[gap]** 固定时钟和粒度较粗的调频不能对不同迭代留出不同余量。<br>**[approach]** 逐轮选择时钟，在 token 间隔目标下平衡延迟和能耗。<br>**[evidence]** [CCGrid 正文 Table II](https://discos.sogang.ac.kr/file/2026/intl_conf/CCGRID_2026_S_Baek.pdf) 在单 RTX 3090、vLLM 上用 Qwen2-7B 和 Qwen2.5-32B-AWQ。gpt4-7B 组，两者均满足 TBT SLO，延迟 884→732 s、能量 197→184 kJ；gpt4-32B 延迟均为 559 s，能量 171→153 kJ。<br>**[takeaway]** 基线为作者重实现的 throttLL’eM，不能当成引擎对 vLLM 的全负载提速。 |
| 2026 | [When Does Waiting Save Energy in Interactive LLM Serving?](https://arxiv.org/abs/2612.36686v1) | arXiv 2026 (preprint) | **[problem]** 忙副本接入长输入可能拖慢已开始的输出。还有空卡时，是立即分流还是等下一个 token？<br>**[gap]** 固定并发上限看不到每条流还可承受多久停顿。只比较两套完整路由策略，又分不清准入和等待各自的影响。<br>**[approach]** OSR 用网关收到的 token 时间和离线测得的 prefill 代价检查在途请求。没有合格忙副本时，按服务等级限时等待再检查，必要时回退。<br>**[evidence]** §4 表 5，4×A800、vLLM、Qwen2.5-7B，Azure Conversation 名义负载 0.5 的六个窗口。由 CAP16 改用 OSR，立即使用空卡时平均能耗 675.33→715.77 Wh，允许等待时 625.76→583.63 Wh。<br>**[takeaway]** 按长度合成 token，关闭前缀复用，计量到队列清空。表 1 换到 Code 后虽省电，普通类联合达标率却低 0.85 个百分点。 [全文](https://arxiv.org/pdf/2612.36686v1) |

#### E2 Mobile clocks, thermal limits and workload quality

Coordinate shared clock, memory and thermal domains. Compare time and quality on the specific device and workload.

##### 移动端如何在热限制下维持时延和质量？

**同题辨析** · EnerInfer 调频，PELM 还可缩短验证深度。[PELM 表 4](https://arxiv.org/pdf/2609.09662v1#page=10) 中，Jetson AGX Orin 的 13B 强散热档从 STSD 切到 PELM，每焦耳得分从 40.65 升到 48.82，任务平均分却从 16.49 降至 10.73。固定初温、质量下限和目标出字速度，计入过热中止的请求，再比多轮[整机能耗](../../benchmarking-analysis/papers/02-efficiency-2.md#如何界定采样窗口与设备能耗边界)。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [Act Before It's Too Late: Power-Efficient LLM Inference on Mobile Device](https://doi.org/10.1145/3745756.3809208) | MobiSys 2026 | **全文待重核。**<br>**[problem]** 手机生成一个 token 要启动许多短 kernel，主机准备张量和共享 DRAM 争用使 GPU 在两次执行之间等待。<br>**[gap]** 按平均利用率调频容易错过短暂空档，也可能到下个 kernel 开始时仍未升频。<br>**[approach]** [MobiSys 评述](https://sigmobile.org/mobisys/2026/program/)说明 TurboInfer 用 PMU 跟踪 GPU 指令数，以 Tube MPC 做毫秒级调频。MLC-LLM v0.19.0 来自既有正文定位。<br>**[evidence]** [收录的论文摘要](https://openalex.org/W7162799881)分列静态与动态资源下功率最多降 42.6% 和 48.3%。既有[§4.2 图 15](https://dl.acm.org/doi/pdf/10.1145/3745756.3809208)定位为 OnePlus 8/Galaxy Note10 与短视频共跑，平均功率对默认 DVFS 最多降 40%，对改版 zTT 最多降 48.3%。<br>**[takeaway]** [作者主页](https://xiaolongbupt.github.io/)指向同一会刊，尚未重取正文。三种小模型与固定提示下的平均功率不能代替单请求能耗，更不能直接推断续航。<br>**待核问题** 同手机、模型、生成长度和初温下，独占与共跑各组的完成时间和功率积分是多少？短视频自身的耗电如何扣除？ |
| 2026 | [EnerInfer: Energy-Aware On-Device LLM Inference](https://arxiv.org/abs/2606.23001) | arXiv 2026 (preprint) | **[problem]** 手机、笔记本及开发板的模型与 SoC 有不同的 tokens/J 曲线，热约束和前台负载会迁移甜点。<br>**[gap]** 固定时钟或仅靠通用 governor 忽略模型和 phase 的耗能差异。<br>**[approach]** EnerInfer 根据模型与硬件做能效预测和运行时选择，并顾及 thermals 与 QoE。<br>**[evidence]** 表 2 的高端手机运行 L1.3B Q4，目标 5 或 10 tok/s，相对 NPU 与内存满频，decode 的 tokens/J 高 65%，同时速度由 33.4 降至 11.7 tok/s；笔记本 3B FP16 在 5 tok/s 的 QoE 目标上高 15%，不计 prefill 和非活跃组件。<br>**[takeaway]** 目标是满足设备体验限制下的能效，不宜把平台峰值当统一收益。 [全文](https://arxiv.org/pdf/2606.23001v2) |
| 2026 | [PELM: Power Efficient On-Device LLM Inference with Speculative Decoding and Dynamic Voltage Frequency Scaling](https://doi.org/10.1145/3774906.3802783) | SenSys 2026 (full paper) | **[problem]** 边缘设备受热和电力约束时，只降时钟会直接压低交互速度。<br>**[gap]** 传统 DVFS 只改硬件频率，未开放 token 验证深度这一计算自由度。<br>**[approach]** PELM 联合投机、可变验证深度与频率控制，以质量测试验证变更。<br>**[evidence]** §5 图 6a，AGX Orin 跑 LLaMA-13B，目标 6 tok/s，45°C 起测、四档风扇转速。相对 BLTN、STSD、FUSE 和 zTT，达到 29.0–52.4% 每查询节能；其中三档的平均解码最快，升到 78°C 强制终止计失败。<br>**[takeaway]** 减少验证深度需要单独验证任务质量，不能假定与完整 target 分布严格等价。 [全文](https://arxiv.org/pdf/2609.09662v1) |
| 2026 | [Rethinking DVFS for Mobile LLMs: Unified Energy-Aware Scheduling with CORE](https://proceedings.mlsys.org/paper_files/paper/2026/hash/136b9a13861308c8948cd308ccd02658-Abstract-Conference.html) | MLSys 2026 | **[problem]** 移动推理中 CPU、GPU 和内存频率互相约束，单个 governor 的决策可能跑偏。<br>**[gap]** 以单设备利用率调频忽略 prompt 和 decode 的瓶颈变化。<br>**[approach]** CORE 按 phase 协调三类频率，通过离线剖面和运行时选择平衡延迟与能量。<br>**[evidence]** §6.3 在 Pixel 7/7 Pro 上用 llama.cpp、4 bit 模型回放 200 条 ShareGPT 请求，输入 ≤512、输出 ≤384 token。DS-Qwen 实验相对默认 governor 在相同平均 TTFT 下测得电荷消耗从 1288.3 降至 1084.7 mAh（−15.8%），TPOT 与 E2E latency 同时下降，另以匹配 TPOT 报告平均 per-token 收益。<br>**[takeaway]** 只比较频率或功率会忽略执行时长，移动推理要一起记录 latency、能量和热状态。 [全文](https://proceedings.mlsys.org/paper_files/paper/2026/file/136b9a13861308c8948cd308ccd02658-Paper-Conference.pdf) |
