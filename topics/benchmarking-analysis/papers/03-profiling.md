# 评测与系统分析 · Profiling & Diagnosis

[← 专题入口](../../benchmarking-analysis.md) · [工业实现](../industry.md) · [组织与固定平台](../platform.md) · [研究问题与论文](README.md) · [问题速查](README.md#问题速查) · [上一册](02-efficiency-2.md) · [下一册](04-modeling.md)

<a name="profiling--diagnosis-7"></a>

### Profiling & Diagnosis (8)

追踪对象先定粒度，再量 instrumentation 的扰动与误差，最后才做瓶颈归因。

#### 剥离启动冷暖、软件栈及硬件变量

##### 怎样隔离冷启动、硬件与软件栈差异？

**同题辨析** · 冷启动研究分解初始化，跨集群对照需对齐版本、功率和精度。PressureCache 的[逐请求记录](https://github.com/srinisvas/pressure-cache-public/blob/13929e673334897198fea611bd1bf610479ab60a/src/pressure_cache/workload.py#L208-L219)把客户端排队和服务时延分开。先固定到达、成功样本与统计窗口做 A/A；不能从包含排队的 p99 减去排队 p99 来还原服务 p99。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [Breaking the Ice: Analyzing Cold Start Latency in vLLM](https://proceedings.mlsys.org/paper_files/paper/2026/hash/29416b66c2149872b9d1415a3fd2c5e0-Abstract-Conference.html) | MLSys 2026 (formal; [profiler, datasets and scripts](https://github.com/upb-cn/vllm-startup-profiler)) | **[problem]** serverless 或自动扩容触发 vLLM 冷启动时，权重、编译和 graph capture 各阶段的冷暖状态不同。<br>**[gap]** 总启动秒数或仅换更强 GPU 不能定位 CPU-bound 初始化、磁盘和缓存项。<br>**[approach]** 把启动拆成六阶段并结合 CPU/GPU、加载介质和编译缓存做单因子对照。<br>**[evidence]** [全文](https://proceedings.mlsys.org/paper_files/paper/2026/file/29416b66c2149872b9d1415a3fd2c5e0-Paper-Conference.pdf) Fig. 14–15 将两个阶段分开：Llama2-7B/13B、Yi-6B 与 Falcon-7B 上，Tensorizer 的权重加载约为 Safetensors 用时的 53–60%；关闭编译缓存后，图文件写入耗时从 3–6 s 增至 11–21 s。<br>**[takeaway]** 图文件大小与写入时间相关（Fig. 15，r=0.95），不是与总启动时间等价；换更快的权重加载器也不减少图捕获或在线 decode 时间。 |
| 2026 | [Matching Workloads to Blackwell: Power-Resolved Benchmarking of NVIDIA B200 and B300 across HPC and AI Workloads](https://arxiv.org/abs/2610.41919) | [PMBS 2026（SC26 workshop）](https://sc26.supercomputing.org/proceedings/workshops/workshop_pages/ws_pmbss103.html) | **[problem]** 更高显存和 TDP 的 GPU 不保证各 workload 更快，软件差异也可冒充硬件差异。<br>**[gap]** 只报吞吐或单集群峰值不能区分空闲、CPU supply、精度 kernel 和 HBM 边界。<br>**[approach]** 跨两个集群把功率、吞吐、版本和精度一起量测，并明确 rank 0 板级功率边界。<br>**[evidence]** [v2](https://arxiv.org/pdf/2610.41919v2) §III-B/IV-C 单轮测 150 个长短不同的提示，贪心解码至多 256 token。Lenovo TP8、Llama3-8B BF16 吞吐为 B200 24.2K、B300 20.9K tok/s；同为 B300，8B 在 Lenovo 上的 TTFT 为 Schmidt 的 2.1×，两者分别运行 vLLM 开发版和 0.11.2。<br>**[takeaway]** 核对每个计数器：CV 的板级功率仅以 20 Hz 采样 rank 0，不能拿节点总吞吐直接除以它；LLM 的 VRAM_Util≈0.87 是 vLLM 预留比例，不是实测占用率。 |
| 2026 | [Understanding the Effectiveness and Limitations of Resource-Aware Routing in LLM Serving](https://arxiv.org/abs/2612.13943) | arXiv 2026 (v1 preprint) | **[problem]** 比较多副本路由策略时，同样的流量重跑也会得到不同尾延迟。<br>**[gap]** 单次 A/B 把调度和缓存演化的波动误计成路由收益。<br>**[approach]** 同一随机种子下运行三种 token 感知路由，[压力门关闭](https://github.com/srinisvas/pressure-cache-public/blob/13929e673334897198fea611bd1bf610479ab60a/src/pressure_cache/token_aware_reference.py#L77-L94)时三者成本函数相同，可用来估计复跑波动。<br>**[evidence]** §5.4 Table 11、Fig. 4：两个各占一张 A100 的 vLLM 实例，同质资源下取与争用实验对应的时段，Qwen2.5-7B 与 Mistral-7B 的请求级 p95 服务时延合并组内标准差为 42 和 212 ms，占均值 3.6% 和 12.5%。<br>**[takeaway]** 按种子匹配后再比较，§4.6 从派发计到完成，而[默认汇总](https://github.com/srinisvas/pressure-cache-public/blob/13929e673334897198fea611bd1bf610479ab60a/src/pressure_cache/workload.py#L372-L410)的 `p95_e2e_ms` 只统计成功请求，从到达算起，包含客户端排队。 |

#### 线上关联请求、host 与设备 trace

##### 如何低扰动关联请求、主机和设备事件？

**同题辨析** · [StriaTrace 图 9](https://www.usenix.org/system/files/osdi26-wu-haonan.pdf#page=10) 在 H20-3e、P/D 各 TP8 上把最大并发从 8 增至 256，设备采集的 TPOT 中位开销从 5.2% 降至 0.6%。XProf 的主机 CPU 增量不能说明低并发尾部。对齐请求与时钟，在同一版本逐项打开主机和设备探针，查慢步骤是否只在采集时出现。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [ProfInfer: An eBPF-based Fine-Grained LLM Inference Profiler](https://proceedings.mlsys.org/paper_files/paper/2026/hash/03dbc11a22e79cd38bea53cf518c2371-Abstract-Conference.html) | MLSys 2026 | **[problem]** llama.cpp 的 token 延迟异常需要同时还原算子图与硬件计数，改模型代码或输出静态图都不够。<br>**[gap]** 普通采样器看到函数却缺 token/张量上下文，侵入式 instrumentation 又会改变测量。<br>**[approach]** 用 eBPF 在不重编译引擎时将 token、算子图和计数器接起来，提供可按层关闭的采集。<br>**[evidence]** [全文](https://proceedings.mlsys.org/paper_files/paper/2026/file/03dbc11a22e79cd38bea53cf518c2371-Paper-Conference.pdf) MLSys 正式版 §5.1 表 6 在 Orange Pi、2/4 个 Cortex-A76 核，用 llama.cpp 跑 Llama 3.2-1B、Qwen2.5-1.5B 和 Gemma2-2B（FP16，生成 50/100/200 token），BCC 配置下 decode 速度下降 1.63–3.67%，libbpf 最低 1.19%，仅收集 token/graph 约 0.1%；[arXiv v2](https://arxiv.org/pdf/2601.20755v2) 同节对应数为 2.8–4.0% 与 1.7%。<br>**[takeaway]** 这里的百分比是 decode 速度损失，不是 CPU 占用；需要硬件计数器时再打开，并记录采集配置及论文版本。 |
| 2026 | [StriaTrace: Efficient Tracing and Diagnosis for Online LLM Inference (Operational Systems)](https://www.usenix.org/conference/osdi26/presentation/wu-haonan) | OSDI 2026 | **[problem]** 线上 vLLM 的偶发尾延迟可能来自排队、host stall 或 device contention，传统高成本 trace 难长期开。<br>**[gap]** 只看 kernel 时长不能解释请求延迟，重 profiler 又会制造同一种异常。<br>**[approach]** 把关键 host 位点、GPU span 和请求归并成统一 trace，并用低开销在线监测发现异常窗口。<br>**[evidence]** [全文](https://www.usenix.org/system/files/osdi26-wu-haonan.pdf) §6.1–6.2 图 9 固定 Qwen3-Coder-30B-Instruct-FP8、PD 各 TP8、每节点 8×H20-3e、定长输入输出和泊松到达 8 req/s。只采 host 时 decode 端 median、p99 TPOT 扰动都低于 1%；打开 GPU 采集后，最大并发 8→256 时 median TPOT 扰动下降（5.2%→0.6%）。<br>**[takeaway]** 高并发摊薄了采集开销，不能据此给低并发请求或 p99 报 0.6%；先用 host 时间线圈定异常，再用同负载 GPU trace 定位。 |
| 2026 | [XProf: An Open, Scalable, and Extensible Profiling System for the Modern ML Stack](https://proceedings.mlsys.org/paper_files/paper/2026/hash/280776fda5970060e6a5efcfd43e5d2d-Abstract-Conference.html) | MLSys 2026 | **[problem]** 异构 JAX/PyTorch/TPU/GPU workload 的事件和时间边界不兼容，直接输出过大 trace 也难分析。<br>**[gap]** 单后端时间轴不便比较 operator 层语义与设备事件，工具本身也可能加剧 host 开销。<br>**[approach]** XProf 用 TraceMe 标注 host 上下文，汇合设备活动并按概览、视图与少量关键指标分层。<br>**[evidence]** [全文](https://proceedings.mlsys.org/paper_files/paper/2026/file/280776fda5970060e6a5efcfd43e5d2d-Paper-Conference.pdf) §6.1/Figs. 4–5：Gemini 2.5 的 trace 采集期，TPU 平台 prefill/decode 的 host CPU overhead 均低于 0.3%，H100 约 2.3%，而 H100 上 Gemma3-27B 低于 0.15%；均不含最后的序列化。<br>**[takeaway]** 相同 profiler 的 host 扰动随 workload 和回调密度改变；比较用户侧 p99 仍需开关采集的同负载对照，不能把 CPU 百分比当请求变慢比例。 |
| 2026 | [LMTracer: Fine-Grained and Real-Time Performance Profiling for Production LLM Systems](https://doi.org/10.1145/3830418.3843871) | SOSP 2026 | **[problem]** 在生产 LLM 中，CPU 提交是异步的，复用同一 GPU graph 的多次请求又共享图结构，单看 CPU 时间戳无法划出每次执行的算子区间。<br>**[gap]** 逐算子同步会改变流水线，而整图级时间戳看不到图内部首先拉长的阶段。<br>**[approach]** [图内探针和双缓冲](https://weiliu.pro/files/sosp26_lmtracer.pdf#page=8)把时间戳采集放进执行图。[计时内核](https://github.com/llm-profiling/llm-profiling.github.io/blob/1482eab001699b913f54b09a4cf48ce7f96d5902/lmtracer/csrc/timer_kernel.cu#L7-L27)写满一批记录后发出 doorbell 并换缓冲区，CPU 收到信号后在另一条流异步拷贝。<br>**[evidence]** [SOSP 作者稿 §7.1–7.3、图 11/14](https://weiliu.pro/files/sosp26_lmtracer.pdf#page=11)的推理实验使用高峰时段请求，所有实验每 1,000 条记录刷新一次。8 张中档 GPU 上 GPT-OSS-120B 的平均 TTFT 从默认的 52.70 增至 56.09 ms。去掉 doorbell 后，Qwen3-32B 推理（8 张低端卡）和 DeepSeek-V3 微调（256 张高端卡）的吞吐损失分别达 16.2% 和 18.2%。<br>**[takeaway]** [§7.5](https://weiliu.pro/files/sosp26_lmtracer.pdf#page=13) 的服务时延下降 21.2%、吞吐增长 24.5% 来自定位并修复问题后的生产观测。测采集成本应固定修复状态，再开关探针。 |

#### Agent 工作流的端到端归因

##### 怎样追踪跨工具调用的完整等待？

**同题辨析** · ProMCP 的定制客户端只测串行工具调用，适合拆初始化、规划、传输与结果注入；黑盒客户端只能从对话日志重建。要诊断并行工具等待，需另采父子 span 与汇合时刻，不能把各阶段耗时直接相加。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [ProMCP: Profiling Token Flows and Latency Costs in Model Context Protocol–Based LLM Agents](https://aclanthology.org/2026.findings-acl.1967/) | ACL Findings 2026 (NOT ACL Main) | **[problem]** MCP Agent 的网络、工具结果、大 schema 和规划都可能成为端到端时延主导，模型 TPS 不能定位这些开销。<br>**[gap]** 只看模型耗时和 prompt 平均值不能解释客户端、拓扑和工具链路的改变。<br>**[approach]** 按六个管线阶段拆 Host/Client/Server token、latency 与质量，在可控任务和部署组合里报告。<br>**[evidence]** [全文](https://aclanthology.org/2026.findings-acl.1967.pdf) 表 2 用 RTX 4090 本机运行 Mistral Small 3.2 24B，同一 L-Cust 客户端在 MCP-Bench 与 MCP-Universe 上的总延迟分别为 1.28±0.52 s 和 73.53±27.81 s；论文的另一组客户端对比显示，直接注入含 headers/metadata 的原始 JSON 会使后续上下文膨胀。<br>**[takeaway]** [附录 Table 3](https://aclanthology.org/2026.findings-acl.1967.pdf#page=11) 的定制客户端采用有界串行执行；要隔离 MCP 开销，固定任务、模型及工具返回，不能用两套任务的时长差或黑盒客户端的重建时延估计 GPU 开销。 |
