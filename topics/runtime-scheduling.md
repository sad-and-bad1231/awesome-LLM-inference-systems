# Runtime & Scheduling

[← Topics](README.md) · [← Home](../README.md)

## Overview & principles

Runtime control spans four timescales: **one iteration** (which tokens enter a batch), **one request** (when to admit, pause or resume it), **one replica group** (where it runs, whether ranks wait for each other), and **the fleet** (how much P/D capacity is available). Graph capture and host/device overlap change how a chosen step executes; neither is a queue policy.

| Start with this symptom | Compare these mechanisms | Read and measure |
|---|---|---|
| Long prefills delay token streaming | Decode-first mixed batching, budgeted/chunked prefill, separate steps or P/D roles | [Sarathi-Serve](https://www.usenix.org/conference/osdi24/presentation/agrawal) and the upstream token budget below. Report TTFT and TPOT/ITL, plus loaded goodput, not only mean tokens/s. |
| Short prompts wait behind long requests | Admission priority or aging, then budget and preemption | [ShortRequestFirst](#upstream-implementation) changes waiting order; it cannot remove interference from work already running. Compare per-length queue time and starvation as well as short-request TTFT. |
| One DP rank limits step throughput | Intra-D rank scheduling, replica placement or state migration | Compare local pausing (DyntraLB), new-request placement ([Preble](https://proceedings.iclr.cc/paper_files/paper/2025/hash/5bc342f48de8264779952fac378f96dc-Abstract-Conference.html)) and actual state movement ([Llumnix](https://www.usenix.org/conference/osdi24/presentation/sun-biao)). Record rank skew, waiting, and any pause/transfer cost. |
| Small decode batches expose host gaps | Async scheduling, graph capture/replay, or stage-specific device optimizations | Check the actual device timeline, executed and padded tokens, capture coverage, sampling/copy cost, and memory. [Execution graphs](#execution-graphs-and-hostdevice-coordination) shows why a replay is not a fused kernel. |
| SLO misses persist even with a fast engine | Front-door routing/admission and slower capacity control | [llm-d Request Scheduler](https://llm-d.ai/docs/dev/architecture/router/scheduling) selects an endpoint; [NVIDIA Dynamo Planner](https://docs.dynamo.nvidia.com/dynamo/knowledge-base/modular-components/planner/overview) changes replica capacity. Record traffic shape, locality, startup/scale lag and the exact SLO. |

## Open-source ecosystem

### Upstream implementation

**Code snapshots (2026-12-08):** [vLLM main](https://github.com/vllm-project/vllm/tree/cc5391ef5811f1f7efe7629a073b7f995bc43739) and [vLLM-Ascend main](https://github.com/vllm-project/vllm-ascend/tree/8c990b602b257a02f7e0c338619d615f44c12601) are separate source reads, not a tested pair. Ascend's [verified-main pin](https://github.com/vllm-project/vllm-ascend/blob/8c990b602b257a02f7e0c338619d615f44c12601/.github/vllm-main-verified.commit) is [vLLM bb3c77d](https://github.com/vllm-project/vllm/commit/bb3c77db33af7fe5117a125bbf138a38099f59bc); pin the actual pair, CANN/driver, model, device and feature combination before reproducing a path.

| Decision | vLLM | vLLM-Ascend scope |
|---|---|---|
| Admit requests and assign tokens | [V1 Scheduler](https://github.com/vllm-project/vllm/blob/cc5391ef5811f1f7efe7629a073b7f995bc43739/vllm/v1/core/sched/scheduler.py#L744-L793) advances computed tokens toward prompt + output + draft demand under scheduled-token and input budgets. [Allocation/preemption](https://github.com/vllm-project/vllm/blob/cc5391ef5811f1f7efe7629a073b7f995bc43739/vllm/v1/core/sched/scheduler.py#L934-L1028) shows why available KV blocks also constrain the batch. [Tuning guide](https://docs.vllm.ai/en/latest/configuration/optimization/) explains the public controls. | [ShortRequestFirst queue](https://github.com/vllm-project/vllm-ascend/blob/8c990b602b257a02f7e0c338619d615f44c12601/vllm_ascend/core/short_request_first_scheduler.py#L148-L183) prioritizes recovery, aged long, short, then long in FCFS. [Platform checks](https://github.com/vllm-project/vllm-ascend/blob/8c990b602b257a02f7e0c338619d615f44c12601/vllm_ascend/platform.py#L1478-L1516) exclude disaggregated D and batch-job-aware scheduling for ShortRequestFirst. |
| Keep work in flight | [AsyncScheduler](https://github.com/vllm-project/vllm/blob/cc5391ef5811f1f7efe7629a073b7f995bc43739/vllm/v1/core/sched/async_scheduler.py#L18-L62) reserves output/draft placeholders; [EngineCore](https://github.com/vllm-project/vllm/blob/cc5391ef5811f1f7efe7629a073b7f995bc43739/vllm/v1/engine/core.py#L777-L846) can enqueue execution before retiring earlier outputs. Structured output can defer sampling when grammar state needs the preceding result. | [Ascend MRv2](https://github.com/vllm-project/vllm-ascend/blob/8c990b602b257a02f7e0c338619d615f44c12601/vllm_ascend/worker/v2/model_runner.py#L832-L937) extends the upstream runner. Scheduling overlap, deferred sampling and device replay are separate mechanisms; inspect the [Ascend feature matrix](https://docs.vllm.ai/projects/ascend/en/main/user_guide/support_matrix/feature_matrix.html) for the configuration in use. |
| Handle DP imbalance | [DP coordinator](https://github.com/vllm-project/vllm/blob/cc5391ef5811f1f7efe7629a073b7f995bc43739/vllm/v1/engine/coordinator.py#L200-L303) publishes per-engine statistics and coordinates waves; that is distinct from external endpoint selection or moving active requests. | [DyntraLB](https://github.com/vllm-project/vllm-ascend/blob/8c990b602b257a02f7e0c338619d615f44c12601/docs/source/user_guide/feature_guide/dyntra_lb.md#L1-L52) uses KV-block counts to plan local admission and pause/resume across DP ranks of a **single-node disaggregated D instance** with DP > 1. Paused requests retain KV on their original rank. It cannot be combined with balance scheduling; the latter applies to mixed deployments. |
| Execute the chosen batch | [MRv2 graph dispatch](https://github.com/vllm-project/vllm/blob/cc5391ef5811f1f7efe7629a073b7f995bc43739/vllm/v1/worker/gpu/cudagraph_utils.py#L554-L631) chooses captured execution or fallback; [CUDA Graph design](https://docs.vllm.ai/en/v0.32.0/design/cuda_graphs/) explains batch descriptors and full/piecewise scope. | [ACLGraph wrapper](https://github.com/vllm-project/vllm-ascend/blob/8c990b602b257a02f7e0c338619d615f44c12601/vllm_ascend/compilation/acl_graph.py#L161-L237) captures with torch.npu.graph; [Ascend graph modes](https://docs.vllm.ai/projects/ascend/en/main/user_guide/feature_guide/graph_mode.html) explain integration and constraints. [CANN ACL Graph 9.1.x](https://www.hiascend.com/document/detail/en/CANNCommunityEdition/910/others/acldevg/runtime_doc_dev_0045.html) describes lower-level stream task capture/replay and marks that raw API overview trial-use. |

**Evidence boundary.** Source and tests tell you which path exists and what it guards. They do not tell you what path a given capture used or what throughput it delivered. The vLLM main [sparse MLA/PCP graph change](https://github.com/vllm-project/vllm/commit/cc5391ef5811f1f7efe7629a073b7f995bc43739) is a concrete example: layer capability and DCP configuration affect an allowed combination; a backend name alone does not establish support.

## Industry practice & engineering developments

**MiniMax M4 (Dec 2026; [technical report §§3.3.4–5, 6.4](https://github.com/MiniMax-AI/MiniMax-M4/blob/d9eb072eccf724f68ad96c53d0a57cd887d4843c/docs/MiniMax_M4_Technical_Report.pdf)).** Fast MegaEngine handles sparse-concurrency latency; Forge forecasts tool returns and remaining trajectories, reserves role-specific virtual mappings, and changes P/D roles only when projected savings exceed switching cost. Weight resharding still matters; across policy weights prior KV is invalid. The closed-loop RL capacity case is disclosed evidence, not an open router or a general online-serving result. [Architecture map](../organizations/MiniMax.md#minimax-m4--modelsystemhardware-co-design-2026-12-04).

**DeepInfer November 28 performance update:** [public offline engine](https://github.com/deepseek-ai/DeepInfer/blob/700814822b63fd04b73146b7deb346380cd90351/README.md#news) captures target sampling/verification in device graphs with fused pinned-host I/O, overlaps prefill post-processing with execution, and optimizes CP/SWA/EPLB/startup. Read [scheduler](https://github.com/deepseek-ai/DeepInfer/blob/700814822b63fd04b73146b7deb346380cd90351/csrc/engine/scheduler.hpp) and [Ascend verification input preparation](https://github.com/deepseek-ai/DeepInfer/blob/700814822b63fd04b73146b7deb346380cd90351/deepinfer/model_executor/layers/tilelang_ops/asc/prepare_verification_input.py); separate step overlap from production admission/routing/SLO scheduling. [Stack overview](../organizations/DeepSeek.md#ascend-full-stack-refresh-2026-11-26--28).

Use [Baidu](../organizations/Baidu.md), [Alibaba](../organizations/Qwen-Alibaba.md) and the [runtime community directory](../communities/README.md) to trace native scheduling, routing and resource control. Agent-program-level contracts are tracked in [Frontiers](../frontiers/README.md).

### Execution graphs and host–device coordination

Execution graphs reuse a launch/dependency graph as request count, query length, KV slots and sampling state change. They are not compiler IR or fused device kernels. Track coverage, padding, metadata movement, memory-pool lifetime, replay correctness, startup and exposed host gaps.

| Mechanism | First-party reading route | Trade-off |
|---|---|---|
| Capture/replay and buckets | [vLLM-Ascend graph mode](https://docs.vllm.ai/projects/ascend/en/main/user_guide/feature_guide/graph_mode.html) · [DeepInfer main runner](https://github.com/deepseek-ai/DeepInfer/blob/700814822b63fd04b73146b7deb346380cd90351/deepinfer/worker/cuda_graph_runner.py) | Actual rows vs bucket padding, graph memory and fallback; replay does not fuse kernels. |
| Sampling/verification coverage | [Target sampling](https://github.com/deepseek-ai/DeepInfer/blob/700814822b63fd04b73146b7deb346380cd90351/deepinfer/worker/target_sampling_cuda_graph_runner.py) · [DFlash graph](https://github.com/deepseek-ai/DeepInfer/blob/700814822b63fd04b73146b7deb346380cd90351/deepinfer/worker/dflash_cuda_graph_runner.py) | Main/target/draft share a pool and replay sequentially; main/target choose by total_q, draft by request count. Persistent inputs/outputs and replay-done event protect pinned mask lifetime. |
| Host/device overlap | [Scheduler](https://github.com/deepseek-ai/DeepInfer/blob/700814822b63fd04b73146b7deb346380cd90351/csrc/engine/scheduler.hpp) · [Sampling metadata](https://github.com/deepseek-ai/DeepInfer/blob/700814822b63fd04b73146b7deb346380cd90351/csrc/engine/prepare_sample.cpp) · [Copy stream](https://github.com/deepseek-ai/DeepInfer/blob/700814822b63fd04b73146b7deb346380cd90351/csrc/copy_streams.hpp) | CPU prepares work while device runs; in-flight state ownership and copy completion are correctness constraints. Copy-stream API operates outside capture. |
| Compilation vs replay | [GraCE (OSDI 2026)](https://www.usenix.org/conference/osdi26/presentation/ghosh) · [CANN graph-autofusion](https://gitcode.com/cann/graph-autofusion/blob/master/autofuse/README_en.md) · [Kernels](kernels-compilers.md) | IR rewrite/fusion changes device work, replay reduces submission overhead. |

**DeepInfer scheduling case.** Public scheduler supports separated prompt/decode steps, DP ALL/ANY prefill votes, tracks in-flight writes before releasing state, and feeds MTP runtime by sequence count/graph size/forward and sampler time. [Production Q&A](https://github.com/deepseek-ai/DeepInfer/blob/700814822b63fd04b73146b7deb346380cd90351/doc/inference_deployment_qa.md#data-parallel-load-balancing) separately describes a fitted quadratic cost(q,c) solving chunk size from time quota, DP MIN budget and decode routing by request count + total KV length. The public code's DP votes govern offline engine steps; the Q&A describes online load balancing, including logic coupled to DeepSeek's infrastructure.

**Decode-step attribution.** [DeepInfer model runner](https://github.com/deepseek-ai/DeepInfer/blob/68f0edbe7f273b2465303b014a5b763b0d3643df/deepinfer/worker/model_runner.py#L318-L395) separates forward, sampling and CPU post-processing; [batch-invariance test](https://github.com/deepseek-ai/DeepInfer/blob/68f0edbe7f273b2465303b014a5b763b0d3643df/tests/models/test_batch_invariant.py) checks IDs/logprobs with golden-token replay. Measure admitted queries, executed graph tiers, per-stage device time, exposed host gaps and graph-pool/KV capacity; golden-token replay does not establish arbitrary stochastic path equivalence. [Forge V2.0](https://www.minimax.io/blog/forge-v2) and M4 §6.4.1 disclose P/D role switching with pre-captured runtime states and on-demand physical mappings, distinct from shape-bucket dispatch.

Cross-topic reading: [Decoding](decoding-acceleration.md) for verification policy; [Kernels](kernels-compilers.md) for compiler transforms; [Distributed](distributed-serving.md) for graph startup/failover (Foundry/EEP). Keep paper ownership unchanged.

**Companion problems:** the public [SAGE Workbench SLO topic](https://workbench.sage.org.ai/#/topics/slo-inference-execution) traces client clocks and device execution through mixed batches, graph padding, I/O and host launch gaps; [P/D disaggregation](https://workbench.sage.org.ai/#/topics/pd-disaggregation) separates pairing, admission, queue policy and recovery. These are reading routes, not version support claims.

## Foundations

| Paper | Venue | Representative affiliations | Why it matters |
|---|---|---|---|
| [Orca: A Distributed Serving System for Transformer-Based Generative Models](https://www.usenix.org/conference/osdi22/presentation/yu) | OSDI 2022 | Seoul National University · FriendliAI | Iteration-level scheduling 与 selective batching，确立自回归 serving 的调度抽象。 |
| [AlpaServe: Statistical Multiplexing with Model Parallelism for Deep Learning Serving](https://www.usenix.org/conference/osdi23/presentation/li-zhouhan) | OSDI 2023 | UC Berkeley · Peking University · collaborators | 利用 Model Parallelism 改善多模型负载下的统计复用与 SLO。 |
| [Taming Throughput-Latency Tradeoff in LLM Inference with Sarathi-Serve](https://www.usenix.org/conference/osdi24/presentation/agrawal) | OSDI 2024 | Georgia Tech · Microsoft Research | Chunked Prefill 与 stall-free scheduling，重新平衡 TTFT、TPOT 和吞吐。 |
| [Llumnix: Dynamic Scheduling for Large Language Model Serving](https://www.usenix.org/conference/osdi24/presentation/sun-biao) | OSDI 2024 | Alibaba Group | 请求与 KV 状态的 live migration，实现跨实例动态重调度。 |
| [SGLang: Efficient Execution of Structured Language Model Programs](https://proceedings.neurips.cc/paper_files/paper/2024/hash/724be4472168f31ba1c9ac630f15dec8-Abstract-Conference.html) | NeurIPS 2024 | Stanford · UC Berkeley · collaborators | 将结构化程序执行、RadixAttention 和高效输出解码纳入统一 Runtime。 |
| [SLoRA: Scalable Serving of Thousands of LoRA Adapters](https://proceedings.mlsys.org/paper_files/paper/2024/hash/906419cd502575b617cc489a1a696a67-Abstract-Conference.html) | MLSys 2024 | UC Berkeley · Stanford · SJTU | Unified Paging 统一管理 Adapter/KV，配合异构 Batching 与 Kernel。 |
| [Prism: Cost-Efficient Multi-LLM Serving via GPU Memory Ballooning](https://www.usenix.org/conference/osdi26/presentation/yu-shan) | OSDI 2026 | UCLA · UC Berkeley · Harvard · collaborators | GPU Memory Ballooning 统一多模型空间/时间共享，有生产部署证据。 |
| [FastServe: Iteration-Level Preemptive Scheduling for Large Language Model Inference](https://www.usenix.org/conference/nsdi26/presentation/wu-bingyang) | NSDI 2026 | Peking University · collaborators | 迭代级可抢占调度与状态卸载，将抢占机制用于 LLM Serving。 |

## Research directions (6)

Engineering directions organize the research literature by primary mechanism; related work may cross topic boundaries.

| Direction | Papers | What to work on |
|---|---:|---|
| [Batching, Queues & SLOs](#batching-queues--slos-47) | 47 | Continuous Batching、Chunked Prefill、请求优先级和 SLO。 |
| [Routing & Load Balancing](#routing--load-balancing-19) | 19 | 副本选择、Cache-aware Dispatch 和负载平衡。 |
| [P/D Allocation & Autoscaling](#pd-allocation--autoscaling-24) | 24 | Prefill/Decode 资源分配、扩缩容与容量规划。 |
| [Preemption & Multi-Tenancy](#preemption--multi-tenancy-32) | 32 | 抢占、Fairness、模型/LoRA 驻留和资源竞争。 |
| [Power & Energy Efficiency](#power--energy-efficiency-11) | 11 | 频率、热设计、功耗和 SLO 下的能效优化。 |
| [Agent & Workflow Serving](#agent--workflow-serving-34) | 34 | 多轮 Session、RAG/Tool DAG、Agent 调度和跨阶段协同。 |
| **Total** | **167** | |

## Papers (167)

### Batching, Queues & SLOs (47)

**Inside one engine.** Start with Orca for iteration boundaries, Sarathi-Serve for prefill/decode interference, and JITServe or TIE for unknown request size. Separate queue waiting, actual batch execution and output streaming; a better average step does not prove better tail latency.

Continuous Batching、Chunked Prefill、请求优先级和 SLO。

[Queue delay, deadline and starvation](#b1-queue-delay-deadline-and-starvation) · [Step interference, execution shape and host gaps](#b2-step-interference-execution-shape-and-host-gaps) · [Batch formation, locality and offline work](#b3-batch-formation-locality-and-offline-work)

#### B1 Queue delay, deadline and starvation

Order waiting or running work under heterogeneous lengths, SLOs and predictions. Diagnose queue delay before tuning the device.

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [VelServe: Taming Decode Jitters in LLM Inference with Tail-Calibrated Scheduling](https://arxiv.org/abs/2611.18392) | arXiv 2026 (preprint) | 根据实测 Decode Iteration 尾部延迟预留 Prefill Budget 余量，并配合短 Prompt 优先与 Disaggregated Admission 节流，目标是消除罕见 TBT 超时而非优化平均 Step；作者在多模型报告相对强 Baseline 的 SLO Goodput 提升。**P99 与平均吞吐须分别评价**。（KEEP_PREPRINT_EVIDENCED; REAL_GPU; AUTHOR_REPORTED） |
| 2026 | [Pacing Branch Parallelism in LLM Serving (PACE/TAPER)](https://arxiv.org/abs/2605.06914) | NeurIPS 2026 (author-verified; proceedings title) | 同一请求多个并行 Branch 与其他请求共 Batch 时，按 **Branch Externality / SLO Slack** 每 Decode Step 动态 Admit，避免 Eager/固定 Cap 拖慢其他请求；作者在 SGLang（Qwen3-32B，8×A100-80GB，TP8）的 10 小时 trace 中报告 **Goodput 为 IRP-Off/Eager 的 1.77×/1.48×**、99% SLO 达标。公开 [SGLang Fork、校准脚本、正确性测试](https://github.com/Swapnil-Gandhi/PACE)。**G0 alias：会议题名为 Pacing；早期稿/代码题名 Regulating（同作者同机制）**，不重复收录；未复现 NPU。（KEEP_STRICT; REAL_GPU; PUBLIC_CODE; AUTHOR_REPORTED） |
| 2024 | [Andes: Defining and Enhancing Quality-of-Experience in LLM-Based Text Streaming Services](https://arxiv.org/abs/2404.16283) | arXiv 2024 (preprint) | 为 Text Streaming 定义面向用户的 QoE，并以 Token-level Preemption 和到达流量感知调度协调首 Token 与平滑输出。 |
| 2024 | [Queue Management for SLO-Oriented Large Language Model Serving](https://arxiv.org/abs/2407.00047) | SoCC 2024 (earlier title: *One Queue Is All You Need*) | QLM 通过 Stochastic Programming 联合控制 Model Swapping、Request Eviction、状态迁移等服务操作，降低多模型 SLO 的队头阻塞。 |
| 2025 | [Optimal Scheduling Algorithms for LLM Inference: Theory and Practice](https://doi.org/10.1145/3771574) | Proc. ACM Meas. Anal. Comput. Syst. 2025; SIGMETRICS 2026 presentation | 构建双阶段推理排队/路由的吞吐优化理论，并以 RAD/SLAI Scheduler 处理 TBT Deadline 与 Prefill/Decode；包含 Mistral GPU 上的 SLO 评测；正式全文发表于 2025，非仅 2026 三页摘要。 |
| 2025 | [Past-Future Scheduler for LLM Serving under SLA Guarantees](https://doi.org/10.1145/3676641.3716011) | ASPLOS 2025 | 结合历史响应长度与未来 Decode/KV 需求估计控制排队优先级，缓解动态请求造成的 SLO 违约。 |
| 2025 | [SCORPIO: Serving the Right Requests at the Right Time for Heterogeneous SLOs in LLM Inference](https://arxiv.org/abs/2505.23022) | arXiv 2025 (preprint) | 利用 TTFT Guard、TPOT Guard 与 Credit-based Batching 对异构 SLO 请求做 Admission/Queue/Batch 联合控制；作者报告 Goodput 和 SLO 达成率。 |
| 2025 | [SOLA: Optimizing SLO Attainment for Large Language Model Serving with State-Aware Scheduling](https://proceedings.mlsys.org/paper_files/paper/2025/hash/bc82dbfbfa43232be85b8d9838f49c3e-Abstract-Conference.html) | MLSys 2025 | 按请求和全局状态动态调节 Iteration 调度以协调 TTFT 与 TPOT。 |
| 2026 | [Beyond Prediction: Tail-Aware Scheduling for LLM Inference](https://proceedings.mlr.press/v306/li26n.html) | ICML 2026 | 无需精确长度预测，联合尾延迟风险与 Cache-aware Preemption 调度。 |
| 2026 | [BYSTANDER: State-Aware End-to-End Latency Prediction for Heterogeneous LLM Inference Scheduling](https://doi.org/10.1109/CLOUD72782.2026.00037) | IEEE CLOUD 2026 | 用轻量预测器根据推理请求的运行时状态估计延迟，给异构 GPU 集群做排序与放置。IEEE 摘要在 3–7 张 RTX 3090/4090/5090 的 ShareGPT/LMSYS-Chat 突发负载上报告 P99 E2E 最高降低 63.4%；[作者实现](https://github.com/byStander9/BYSTANDER-Heterogeneous-LLM-Inference-Scheduling) 公开。该结果是作者报告，不能视作任意集群的改善 |
| 2026 | [Geometry-Aware Online Scheduling for LLM Serving: From Theoretical Bound to System Practice](https://arxiv.org/abs/2606.22327) | arXiv 2026 (preprint) | SVF 与 1-bit SVF 根据 KV 时空占用体积调度请求，提供近似界及可用 vLLM 插件；用 Llama3.1 GPU 实测 Tail Latency 与吞吐。 |
| 2026 | [JITServe: SLO-aware LLM Serving with Imprecise Request Information](https://www.usenix.org/conference/nsdi26/presentation/zhang-wei) | NSDI 2026 | 渐进修正未知请求长度估计，以 Just-in-time 资源分配优化 Goodput。 |
| 2026 | [Scheduling LLM Inference with Uncertainty-Aware Output Length Predictions](https://proceedings.mlr.press/v306/zheng26ae.html) | ICML 2026 (PMLR 306) | TIE Scheduler 将 Output Length 从单一点预测改为重尾 **log-t 分布**，以 Tail-Inflated Expectation 调整 SJF 优先级，避免意外长 Decode 造成 Head-of-line Blocking；作者对三种调度 Baseline 报告在线 Per-token Latency 改善 2.31×、离线吞吐 1.42×。**两个指标/Workload 不可混同为同一 Serving Goodput 倍数**，并不消除预测或调度开销。（AUTHOR_REPORTED；NO_INDEPENDENT_REPRODUCTION） |
| 2026 | [SageSched: Efficient LLM Scheduling Confronting Demand Uncertainty and Hybridity](https://arxiv.org/abs/2603.07917) | NeurIPS 2026 (authors confirm; proceedings pending) | 用 Prompt + 历史输出估计生成长度**分布**而非固定长度，并联合 GPU Compute/Memory Cost 做不确定性感知排队；作者真实 Testbed 报告服务效率提升超过 28.7%。尚未核验代码发布、相同 SLO Goodput 和在现代 vLLM/Ascend 上的复现。(KEEP_STRICT; AUTHOR_REPORTED; ARTIFACT_UNVERIFIED) |
| 2026 | [ALPS: An Application-Aware, Length-Predictive Scheduler for Efficient LLM Inference at Edge](https://doi.org/10.1109/TPDS.2026.3741399) | IEEE TPDS 2026 (online Oct 7; Vol 37 Issue 12) | 按应用 system prompt 分组、预测输出长度桶，并协调 prefill/decode 排序。[作者接受稿 §§IV–VI](https://api.repository.cam.ac.uk/server/api/core/bitstreams/bdf97a33-7b23-4041-9ac1-bf9c37edda8c/content) 使用四个 Jetson AGX Orin 节点（包括控制端）、三个 vLLM worker、每实例限 19.2 GB；不覆盖数据中心集群通信扩展。 |
| 2026 | [Asymptotic Optimality of cμ-Rule for LLM Inference Scheduling under Memory Constraint](https://arxiv.org/abs/2611.04807) | arXiv 2026 (Nov 3 preprint) | 以 Compute、KV Bandwidth、HBM Capacity 构造 Effective Service Rate，导出多类请求的 **cμ Priority** 与 Fluid-limit Optimality；作者另在 **H800 真实引擎及 Trace/Semi-synthetic Workload** 测均值时延和 Throughput。**Fluid Model 理论最优≠任意在线 SLO 最优；REAL_GPU / MODEL_BOUND / NOT_REPRODUCED**。（KEEP_STRICT） |
| 2026 | [Fairway: Load-Aware KV Cache Reuse for LLM Prefill Scheduling](https://arxiv.org/abs/2611.02082) | arXiv 2026 (Nov 1 preprint) | **KV-reuse Fast Lane + Aging Fair Lane + Per-step Stride-like Work Charge**：在空队列优先 Cache Hit，在请求排队和超载时限制未命中长请求被挤占；在 **vLLM0.16.0、单 A6000 48GB、Llama3.1-8B、P/D 分离的 Prefill-only Node、每 Request 仅1 Token** 上测 **SEC/MuSiQue/Mooncake 11 Traffic Scenarios**，与 FCFS/LPM/k-LPM/RAGCache/PEEK/Preble 共用同样的 Cache Eviction；作者最高报 **p99 TTFT 8.6× 更低**，Transient Spike 中维持 FCFS 级 Tail 同时 Median 约0.82s。**仅 Prefill TTFT 不代表完整 Decode E2E；w=4/Patience=3/1s 在 SEC 开发 Trace 上调参后冻结，不能称完全 Zero-tuning；先前 HOLD_G3 通过全文实验查验解除**。**REAL_GPU / SOURCE_HTML_G3 / NOT_REPRODUCED**。（KEEP_STRICT） |

#### B2 Step interference, execution shape and host gaps

Change what shares the execution step, which stages overlap, or how host/device work reaches it. Separate this from admission ordering.

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2021 | [TurboTransformers: An Efficient GPU Serving System for Transformer Models](https://doi.org/10.1145/3437801.3441578) | PPoPP 2021 | 早期 Transformer Serving 系统：可变长输入的 Smart Batching、动态规划批调度、GPU Softmax/LayerNorm 与内存分配器；Tencent 有开源实现及 BERT 在线部署，属于现代自回归 Serving 前驱，非 2026 LLM 评测。 |
| 2024 | [DeepSpeed-FastGen: High-throughput Text Generation for LLMs via MII and DeepSpeed-Inference](https://arxiv.org/abs/2401.08671) | arXiv 2024 (preprint) | Dynamic SplitFuse 以统一 Token Budget 混合 Chunked Prefill 与 Decode，并提供 DeepSpeed-MII/Inference 实现及对 vLLM 的服务吞吐-延迟评估。 |
| 2025 | [HyGen: Efficient LLM Serving via Elastic Online-Offline Request Co-location](https://proceedings.neurips.cc/paper_files/paper/2025/hash/15e92839359df6d22e80042e572538d4-Abstract-Conference.html) | NeurIPS 2025 | 在线交互与离线批处理分机部署虽简化 SLO 管理却浪费资源；HyGen 用延迟预测器估算批次执行时间、用 SLO 感知剖析量化延迟干扰，并以防饿死的 SLO 感知离线调度策略实现在线/离线共置，生产 trace 回放中，作者报告相对所测基线的离线吞吐最高约 3.9–5.8×，同时满足在线时延 SLO；这是混合负载下的离线侧收益。 |
| 2025 | [PrefillOnly: An Inference Engine for Prefill-only Workloads in Large Language Model Applications](https://doi.org/10.1145/3731569.3764834) | SOSP 2025 | 针对只需少量输出的 Prefill-only 应用移除无用 Decode/KV 工作，设计专用 Batch 与请求排序。 |
| 2025 | [SLOs-Serve: Optimized Serving of Multi-SLO LLMs](https://arxiv.org/abs/2504.08784) | arXiv 2025 (preprint) | 以动态规划联合分配 Chunked Prefill 和 Speculative Decoding 的 Token Budget，按多阶段 SLO 动态路由多副本；六类应用场景实测服务容量。 |
| 2025 | [XGrammar: Flexible and Efficient Structured Generation Engine for Large Language Models](https://proceedings.mlsys.org/paper_files/paper/2025/hash/5c20ca4b0b20b0bd2f1d839dc605e70f-Abstract-Conference.html) | MLSys 2025 | 词表静态预检、持久 Grammar Stack 与 CPU/GPU 重叠减少结构化生成开销。 |
| 2026 | [APEX: Asynchronous Parallel CPU-GPU Execution for Online LLM Inference on Constrained GPUs](https://arxiv.org/abs/2506.03296) | IPDPS 2026 (IEEE published) | 以 **Async Overlap** 让 CPU 上的 Decode Attention/KV 与 GPU Linear/FFN 计算并行，依赖离线 Profiling 的 Cost Model 避免 NEO 的两组 Batch Splitting；作者在物理 T4/A10、Llama-2-7B/Llama-3.1-8B、Azure/LiveBench/OSC/Dolphin 负载对比 NEO、vLLM、SwiftLLM，报告 T4 最高 96% 相对 vLLM 吞吐增长，A10 为 11–89%；G3 尚需核对版本、CPU 资源成本及 P95/P99 SLO Goodput。 |
| 2026 | [FastTTS: Accelerating Test-Time Scaling for Edge LLM Reasoning](https://doi.org/10.1145/3779212.3790161) | ASPLOS 2026 | 面向 Verifier-guided TTS 的 Speculative Beam Extension、Prefix-aware Scheduling 与 Generator/Verifier 非对称 KV 资源配置；单卡端侧 vLLM 端到端评测和 Artifact。 |
| 2026 | [From Tokens to Layers: Redefining Stall-Free Scheduling for MoE Serving with Layered Prefill](https://proceedings.mlsys.org/paper_files/paper/2026/hash/c0f460c6d63599ea870ba9db63dc96a9-Abstract-Conference.html) | MLSys 2026 | 改用模型层分组而非 Token Chunk 执行 Prefill，减少 Expert Weight 重载。 |
| 2026 | [Laser: Unlocking Layer-Level Scheduling for Efficient Multi-SLO LLM Serving](https://doi.org/10.1145/3774934.3786413) | PPoPP 2026 | 将连续 Batching 的 Iteration-level 调度细化至 Layer-level，跨请求和执行实例协调不同 TTFT/TPOT SLO，在真实部署报告吞吐与达标率的权衡。 |
| 2026 | [SuperInfer: SLO-Aware Rotary Scheduling and Memory Management for LLM Inference on Superchips](https://proceedings.mlsys.org/paper_files/paper/2026/hash/07fd64f9316f40193c6a4d87d8afa011-Abstract-Conference.html) | MLSys 2026 | SuperInfer 面向 GH200 的 NVLink-C2C 设计请求轮转调度和全双工 KV 搬运，缓解高负载下的 HOL blocking |
| 2026 | [TetriServe: Efficiently Serving Mixed DiT Workloads](https://doi.org/10.1145/3779212.3790233) | ASPLOS 2026 | 相邻 DiT Serving：按 Denoising Step 动态调整 Sequence Parallelism、Round-based Deadline Scheduling 与多请求 Packing；有 8×H100 Benchmark 工程，不是文本 LLM。（KEEP_ADJACENT） |
| 2026 | [Delta Tokenizer: Reference-Identical Tokenization of Session Deltas and Segment-Parallelism for Long Prompts on Multicore CPUs](https://arxiv.org/abs/2610.19801) | arXiv 2026-10-14 (preprint) | LLM Serving CPU Frontend 的增量 Exact BPE：以稳定 Split Boundary 重编码变更尾部，长 Prompt 分段多核编码并让短 Session Delta 优先穿插执行；作者宣称 **Reference-Identical Token IDs**，SGLang Agent 长上下文 100K Median TTFT −59%、P99 TTFT 最大 9.5×。公开 [toktier](https://github.com/asu-idi/toktier) **仅增量路径与 Encoder**，分段并行、CPU 调度器与 SGLang Adapter 在文中仍属待公开组件；无法将完整服务收益视为已可复现。(KEEP_STRICT; REAL_CPU/GPU_AUTHOR_REPORTED; PARTIAL_ARTIFACT) |
| 2026 | [Taking Tokenization off the Host for Agentic LLM Serving (GraphTok)](https://arxiv.org/abs/2610.13325) | arXiv 2026-10-09 (preprint) | **完整 GPU Tokenizer，非 Token Cache**：Pre-tokenization → Parallel Exact BPE → Token-ID Assembly 合并为可 Replay 的 **CUDA Graph**，短输入回退 CPU；对 GPT-2/Llama3/Qwen2.5/DeepSeek-V3/Gemma3 均执行 Reference Bit-identical Token-ID Oracle。作者在 **H100 NVL + vLLM/Dynamo** 和 121K Cached-Agent Prompts 下报告单 Frontend 的 2s P99 下最大处理量 **518 req/s vs CPU gigatoken 296、默认 Tokenizer 18.5**，对命中前缀的请求 Mean TTFT 最多降低 2.4×；此收益受极长 Context 和 Cache-Hit 驱动，不适用于短输入或 GPU 无空余资源的场景。[公开 CUDA、vLLM Plugin、Dynamo Backend](https://github.com/Msiavashi/GraphTok)（v0.3.0）；未独立验证包括所有 Unicode 边界、部署开销或 Ascend 迁移。(KEEP_STRICT; REAL_GPU_AUTHOR_REPORTED; PUBLIC_ARTIFACT; LOSSLESS_TOKEN_IDS_CLAIM) |
| 2026 | [VoxServe: Streaming-Centric Serving System for Speech Language Models](https://arxiv.org/abs/2602.00269) | arXiv 2026 (preprint; public system 2025) | SpeechLM 的 Backbone + Audio Detokenizer 分阶段异步执行、Streaming-aware Batching、CUDA Graph 与 TTFA/Playback Viability SLO；[作者代码](https://github.com/vox-serve/vox-serve)，H100 Orpheus-3B 对官方 vLLM-backbone 实现，作者宣称相近时延条件 10–20× 吞吐；**语音流式模型/音频后处理优化不可泛化到文本 Decode TPOT**。（KEEP_STRICT; REAL_H100; PUBLIC_CODE; STREAMING_AUDIO_SLO; AUTHOR_REPORTED） |
| 2026 | [RadixFlow: Filling Execution Bubbles in Prefix-Cached Hybrid LLM Serving](https://arxiv.org/abs/2610.18143) | arXiv 2026 (preprint) | Hybrid Attention/Recurrent State 复用时 Prefix Match 不代表 Cache State Ready；将全局等待队列扫描 Barrier 改为 State-ready Traversal，使阻塞 Consumer 不妨碍其他可运行任务入 Batch。作者五种 Hybrid 模型报告平均时延下降 3–24%、Worker Rounds 下降 11–44%。**SCHEDULER_REPLAY / HYBRID_MODEL_SCOPED / AUTHOR_REPORTED**，不能推断所有 Dense 模型都有增益。 |
| 2026 | [DWISE: Denoising Workload-Informed Scheduling Engine](https://arxiv.org/abs/2610.39852) | arXiv 2026 (preprint; submitted Oct 29) | **Diffusion LLM** 以剩余 Denoising Block-work 合并 Prefill/Generate 调度，用 Prompt 和首轮 Hidden States 估计执行成本；作者 **GH200、SGLang0.5.20 dLLM、5 模型/4096 请求** 的 Burst/Poisson Serving 实验报告平均 **5.4× Mean E2E Latency** 改善，并单独核对 Accuracy。**代码承诺公开但尚未查到可运行版本；AR vLLM 不可直接复现**。（KEEP_STRICT; DIFFUSION_ONLY; CODE_PENDING; NOT_REPRODUCED） |
| 2026 | [Not All Loops Cost the Same: Phase-Dependent Depth for Serving Looped Transformers](https://arxiv.org/abs/2611.07211) | arXiv 2026 (Nov 4 preprint) | **LoopDuet:** 对 Looped Transformer 分离 Prefill 深度 P 与 Decode 深度 S，并在 Loop 边界 **Gather 活跃 Query 形成紧凑 Batch、共享 KV**；Queue-age Controller 按 TTFT 积压降低 P，保留首次生成 Token 的全深度计算。作者 **A100-SXM4-80GB、vLLM 0.14.1、Huginn/OLMo、HotpotQA 与两条 OLMo Arrival Trace**；Huginn 在相同 Accuracy 条件下相对最快 Uniform-depth **吞吐 +19%**，OLMo 同一 1s TTFT 达标率下准确率 +0.92–1.35 EM points。**训练免除但 Prefill 计算近似、质量须逐任务核对；REAL_GPU / QUALITY_CHANGING_EXECUTION / AUTHOR_REPORTED / NOT_REPRODUCED**。（KEEP_STRICT） |

#### B3 Batch formation, locality and offline work

Regroup work by cache reuse, pipeline compatibility or offline job goals. Compare makespan and throughput separately from interactive tail latency.

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2025 | [Apt-Serve: Adaptive Request Scheduling on Hybrid Cache for Scalable LLM Inference Serving](https://doi.org/10.1145/3725394) | ACM SIGMOD 2025 | 在混合缓存层次内联合考虑请求计算、缓存复用及驻留成本，动态调整 LLM Batch/Serving 调度。 |
| 2025 | [Optimizing LLM Queries in Relational Data Analytics Workloads](https://proceedings.mlsys.org/paper_files/paper/2025/hash/b5dc49f44db2fadc5c4d717c57f4a424-Abstract-Conference.html) | MLSys 2025 | 针对表格批量 LLM 调用按行与字段重排序，借助关系依赖最大化 Prefix KV 命中并缩短分析作业完成时间。 |
| 2026 | [AIRS: Scaling Live Inference in Resource Constrained Environments](https://proceedings.mlsys.org/paper_files/paper/2026/hash/547108084f0c2af39b956f8eadb75d1b-Abstract-Conference.html) | MLSys 2026 | Google AI Rater Service 在共享 TPU 资源下协调高/低优先级 LLM 评分推理流水线，利用任务资源编排提升吞吐与延迟可靠性。 |
| 2026 | [AlignedServe: Orchestrating Prefix-aware Batching to Build a High-throughput and Computing-efficient LLM Serving System](https://doi.org/10.1145/3802009) | PACMMOD 2026 | 按 KV Prefix 长度组织批次避免 Decode Iteration Bubble，并用 GPU-to-GPU 预取与批级调度降低延迟。 |
| 2026 | [BatchGen: An Architecture for Scalable and Efficient Batch Inference](https://www.usenix.org/conference/osdi26/presentation/xu-tairan) | OSDI 2026 | BatchGen 以「序列协程」计算模型把每条序列表示为细粒度事件驱动协程，让运行时动态重组工作（更大专家级 batch、缓解掉队、跨设备重分配），作者在 128-GPU 集群测批作业完成速度最高 2.3×，在内存受限硬件上相对所测最强卸载基线最高 9.6×；离线 makespan 不能换算为在线 TTFT/TPOT。 |
| 2026 | [BatchLLM: Optimizing Large Batched LLM Inference with Global Prefix Sharing and Throughput-oriented Token Batching](https://proceedings.mlsys.org/paper_files/paper/2026/hash/5b7ae1758452854dee4e962207d38304-Abstract-Conference.html) | MLSys 2026 | 对离线大批量任务跨请求共享全局 Prefix，并采用吞吐导向 Token Batching。 |
| 2026 | [BlendServe: Optimizing Offline Inference with Resource-Aware Batching](https://doi.org/10.1145/3779212.3790133) | ASPLOS 2026 | 离线推理批次中协调 Prefill/Decode 的资源差异以提升 GPU 使用效率。 |
| 2026 | [Locality-Aware Beam Scheduling for Efficient Test-Time Compute with a Consumer-grade GPU](https://proceedings.mlsys.org/paper_files/paper/2026/hash/c74b624843218d9b6713fcf299d6d5e4-Abstract-Conference.html) | MLSys 2026 | 按照 Beam 间共享 Prefix 和 Token 局部性分组调度并预取，降低消费级 GPU 的 KV Offload。 |
| 2026 | [PKAS: Predictive KVCache-Aware Scheduling for Faster LLM and Transformer Inferences](https://doi.org/10.1145/3806645.3807819) | HPDC 2026 | 在 admission 前模拟候选请求未来的分页 KV 分配/释放，用长度预测减少抢占与重算。[作者全文 §§4–5](https://grc.iit.edu/papers/2026/ye-2026-pkas-predictive-kvcache-aware-scheduling-for-81cf.pdf) 的实测包括 A100 上 Llama-3.1-8B；codeU 的最好结果对应强 KV 压力，不能泛化。文中实现段 0.8.4 与实测段 0.8.5 有别，不合并为一个版本。 |
| 2026 | [Batched in Back: Characterizing and Optimizing Offline LLM Inference in Production with ACDC](https://doi.org/10.1145/3830418.3843877) | SOSP 2026 | 分析阿里真实离线批处理 Trace，利用 Batch Task 确定性与吞吐导向联合优化资源编排、缓存与执行，并回收 Online Prefill 空隙；作者报告生产部署与输出成本效率提升。**OFFLINE_BATCH_NOT_ONLINE_TTFT**；[生产匿名 Trace](https://github.com/alibaba/ServeGen/blob/main/data/offline/README.md)（ServeGen 仓库亦承载相关 NSDI 工作）。 |
| 2026 | [Requests of a Feather Must Flock Together: Batch Size vs. Prefix Homogeneity in LLM Inference](https://arxiv.org/abs/2605.06046) | ACM SIGOPS ATC 2026 ([proceedings](https://doi.org/10.1145/3828523.3857087)) | Feather 将 Prefix 同质性与 Batch Size 联合调度：Chunked Hash Tree 降低 CPU Prefix 查找开销，RL 决定何时停止扩 Batch；作者在所测 GPU 的高前缀共享负载上报告相对 vLLM/SGLang 调度策略的吞吐收益；工作负载前缀分布而非引擎名称决定可比性。**WORKLOAD_PREFIX_DISTRIBUTION_DEPENDENT / RL_OVERHEAD / AUTHOR_REPORTED / GENERALITY_UNVERIFIED**；不能外推到无共享 Prefix 的通用服务。 |
| 2026 | [Efficient Iterative Retrieval with Heterogeneous Batching (Orthrus)](https://aclanthology.org/2026.emnlp-main.28/) | EMNLP 2026 Main ([code](https://github.com/illinoisdata/Orthrus)) | Embedding/Retrieval 与 Generative LLM Token Decode 在共享 GPU 上分模型执行形成 Bubble；Orthrus 用 **Incremental Computing + Single-GPU-Kernel Heterogeneous Batching** 将 Embedding/Generation Workload 对齐，再进行 Workload-aware Batch Composition。作者 **4×A100** 多 Deployment Baselines（含 vLLM Homogeneous Batching）报告 Throughput +1.28–4.52×、Latency 最多 −52%；**HETEROGENEOUS_EMBEDDING_PLUS_GENERATION / SELECTED_DEPLOYMENT_COMPARISONS / NOT_STANDARD_TEXT_GENERATION_ONLY / NOT_REPRODUCED**。（KEEP_STRICT） |

### Routing & Load Balancing (19)

**Across replicas.** Preble and LMetric compare cache locality with load; BalanceRoute examines sticky KV and DP decode barriers; ELDR tests expert locality in MoE. Distinguish selecting a replica for a new request from rescheduling a running one or choosing a different model.

副本选择、Cache-aware Dispatch 和负载平衡。

[Replica placement and active decode imbalance](#r1-replica-placement-and-active-decode-imbalance) · [Model choice, cascades and cross-region dispatch](#r2-model-choice-cascades-and-cross-region-dispatch)

#### R1 Replica placement and active decode imbalance

Place new requests using load, cache or expert locality, or move active work with state costs accounted for. Replica assignment is different from KV-retaining local pause.

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [Cap-and-Track: Optimizing LLM Inference Request Dispatch Across Shifting Capacity](https://arxiv.org/abs/2611.24891) | arXiv 2026 (preprint) | Meta 工作：让后端以快速拒绝表达真实容量上限，前端带 Durable Priority Queue 的 Dispatcher 只依靠拒绝反馈自适应调整派发速率，规避输出长度不可预测时的固定 Admission 配额；有生产同流量 A/B，严格限定为部署配置收益。（KEEP_PREPRINT_EVIDENCED; PRODUCTION_AB; AUTHOR_REPORTED） |
| 2026 | [Tackling the Data-Parallel Load Balancing Bottleneck in LLM Serving: Practical Online Routing at Scale (BalanceRoute)](https://arxiv.org/abs/2605.06113) | NeurIPS 2026 (author-verified; proceedings pending) | DP Decode 同步屏障与 Sticky KV 限制请求迁移；BR-0 用非对称 Admission F-score，BR-H 增加预测窗口；作者在 144×Ascend 910C 的 DeepSeek-V3 W8A8 配置上回放私有生产与 Azure trace；BR-H 的预测结果包含 **oracle** 条件，不能归给一个已上线的预测器。公开 [代码](https://github.com/b010001y/BalanceRoute) 目前只有 CPU Simulator 与合成基准，真实 NPU Serving 集成/Trace **未开放**；禁止把模拟吞吐写成实测。（KEEP_STRICT; REAL_NPU_AUTHOR_ONLY; PARTIAL_CODE; REPRO_NOT_ATTEMPTED） |
| 2025 | [Preble: Efficient Distributed Prompt Scheduling for LLM Serving](https://proceedings.iclr.cc/paper_files/paper/2025/hash/5bc342f48de8264779952fac378f96dc-Abstract-Conference.html) | ICLR 2025 | 在分布式请求调度中联合 KV 复用收益与负载均衡，复用重复 Prompt。 |
| 2026 | [DualMap: Enabling Both Cache Affinity and Load Balancing for Distributed LLM Serving](https://arxiv.org/abs/2602.06502) | ICLR 2026 | 在两套 Prefix Hash Mapping 间根据 SLO 与负载路由请求，使用双环扩缩容与热点迁移平衡 KV Locality。 |
| 2026 | [Simple Is Better: Multiplication May Be All You Need for LLM Request Scheduling](https://www.usenix.org/conference/osdi26/presentation/zhang-dingyan) | OSDI 2026 | 结合缓存重算量与实例 Batch 规模构造免调参 Routing Metric，并验证生产部署。 |
| 2026 | [STAR: Decode-Phase Rescheduling for LLM Inference](https://doi.org/10.1145/3806645.3807813) | HPDC 2026 | 利用 LLM Hidden State 在线预测 Remaining Output Length，并对 P/D 分离的 Decode Workers 重新分配请求，抑制长 CoT Decode 偏斜与 P99 TPOT；作者报告端到端 Goodput/SLO 对照。 |
| 2026 | [The Price of Anarchy in Disaggregated Inference](https://arxiv.org/abs/2606.17081) | arXiv 2026 (preprint) | 分析 Disaggregated P/D Serving 的 KV Locality–拥塞耦合，以 Dynamo 实现 Saturation-aware Routing 并在三节点 B200 服务器验证；P/D 资源博弈仍属解析模型。 |
| 2026 | [PackServe: SLO-Aware Request Scheduling for Agentic LLM Serving at Scale](https://arxiv.org/abs/2609.33224) | arXiv 2026 (preprint) | 白盒 Prefill/Decode Interference Latency Model + KV Affinity 约束将 Agent Requests 安排到更少实例；在 **64×H20** 与生产 Trace 上相对 llm-d+/LMetric 减少 GPU-hours 并满足指定 **TPOT SLO**，另提供 **1000+ GPU 生产同类策略**的资源分析。**生产期平均 TTFT 较负载均衡增加 66.4%**；生产部署称为共享设计原则的调度策略，不能等同所有实验条件与代码完全相同。作者结果、无独立复制。(KEEP_STRICT; REAL_GPU_PRODUCTION_AUTHOR_REPORTED; TTFT_TRADEOFF) |
| 2026 | [Vesta: Queueing-Aware LLM Scheduling for Real-World Workloads](https://arxiv.org/abs/2610.14686) | arXiv 2026 (preprint) | 为 Agent Session 固定 KV Authoritative Holder、每次请求独立选 Executor；以 Queue Backlog、Prefix Reuse、跨实例 KV Transfer 与新增负载 Queueing Externality 联合决策。作者 Qwen/Hybrid 模型 **Trace Replay** 报告 PD 合置吞吐 +14%、Mean TTFT -57.8%；分离部署 P99 TTFT 最多 -29%（同吞吐）。**TRACE_REPLAY_NOT_LIVE_PRODUCTION / PUBLIC_ARTIFACT_UNVERIFIED**。 |
| 2026 | [ELDR: Expert-Locality-Aware Decode Routing for PD-Disaggregated MoE Serving](https://arxiv.org/abs/2607.00466) | ACM SIGOPS ATC 2026 ([proceedings](https://doi.org/10.1145/3828523.3857077)) | **Prefill MoE Gate Activation Signature → Decode Expert-locality-aware Routing**，利用 **Balanced K-means + Locality-band Least-loaded Worker** 兼顾已激活 Expert 的 HBM Weight Reuse 与负载；按 KV Block 保存 Signature 以在 Prefix Cache Hit 时保持正确预估。作者使用 **vLLM、Qwen3-30B-A3B/GPT-OSS-120B/Gemma4-26B-A4B，最多 40 张 AMD MI300X，12种任务与14K多语种 WildChat**，对 Round-robin 等负载策略报告 Median TPOT：任务流量降低 **8.6–14.5%**、多语种降低 **5.4–9.8%**（跨请求率平均），峰值 **17.8%**；**TTFT 基本不变，不改变原始模型输出、Expert 选择或 Token Route，收益来自请求组合下 Weight Traffic 减少；部分结果使用作者所测 GPU 和 Load Mix，不是通用 Ascend 收益**。[Artifact](https://zenodo.org/records/23310788)。**REAL_MULTIGPU / SOURCE_UPDATED_V3 / NOT_REPRODUCED**。（KEEP_STRICT） |
| 2026 | [DolphinRouting: Cluster-Level Binary Routing for Disaggregated LLM Inference Serving](https://arxiv.org/abs/2610.40292) | arXiv 2026 (preprint; Oct 29) | 在固定 Prefill/Decode 资源分配下，以 Input Length、P/D Cache-adjusted Length 和 Output Length 聚类，离线按 E2E SLO 学习每簇本地 Prefill / 远端 Prefill **Binary Routing**，在线仅需 Feature+Lookup；作者在真实 PD Cluster 的 Mixed Workload 和真实数据对比 **NVIDIA Dynamo** 报告 P90 TTFT −5.7%–7.9%、P90 TPOT −2.6%–10.1%。**REAL_CLUSTER / FIXED_PD_RESOURCES / NO_UNIVERSAL_SLO_GAIN / NOT_REPRODUCED**；无需发明跨集群吞吐结论。（KEEP_STRICT） |

#### R2 Model choice, cascades and cross-region dispatch

When routes change model, compare output quality; when routes cross regions or ownership boundaries, compare transport and availability as well as queue delay.

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [TokenRouter: Efficient Serving System for Token-Level LLM Routing](https://arxiv.org/abs/2610.12242) | NeurIPS 2026 (author-verified; proceedings pending) | 跨不同 LLM 的 Token-level Routing 采用 **Request-centric API + 异步 Model Subserver + Delayed Batching**，避免同步 Step 和频繁 Admission Stall。作者在 Qwen3-0.6B/32B 与 AIME、SWE-smith 等报告 2.01–64.15× Decode Throughput，相对于现有跨模型路由服务，**倍数受比较实现与并发强烈影响**；公开 [可启动 Server/评测脚本](https://github.com/thu-nics/TokenRouter)，CUDA MPS，未独立复现。（KEEP_STRICT; REAL_GPU_AUTHOR_ONLY; PUBLIC_CODE; AUTHOR_REPORTED） |
| 2026 | [Cascadia: An Efficient Cascade Serving System for Large Language Models](https://proceedings.iclr.cc/paper_files/paper/2026/hash/b76105b94a8c1286c860ad885ec588f1-Abstract-Conference.html) | ICLR 2026 | 以模型级联和跨实例路由优化 SLO 条件下的多模型 Serving。 |
| 2026 | [FLARE: Fine-Grained Length-Aware Routing for Resource-Efficient Heterogeneous LLM Serving](https://aclanthology.org/2026.acl-long.1018/) | ACL 2026 | 根据预测的 Output Length/硬件成本，在异构多 LLM Pool 中进行质量、Latency、Cost 多目标 Query Routing；论文报告端到端查询表现，但非 GPU Kernel 或单一模型 P/D 排队器。 |
| 2026 | [HELIOS: Adaptive Model And Early-Exit Selection for Efficient LLM Inference Serving](https://proceedings.mlsys.org/paper_files/paper/2026/hash/096b1019463f34eb241e87cfce8dfe16-Abstract-Conference.html) | MLSys 2026 | 动态预测 Early Exit 并跨模型切换以减少加载层数和延迟。 |
| 2026 | [PlanetServe: A Decentralized, Scalable, and Privacy-Preserving Overlay for Democratizing Large Language Model Serving](https://www.usenix.org/conference/nsdi26/presentation/fang) | NSDI 2026 | PlanetServe 构建去中心化 LLM serving 覆盖网络，结合资源感知转发、隐私机制与质量验证，原型相比基线覆盖网络把延迟降低超过 50%（KEEP_ADJACENT） |
| 2026 | [RouteBalance: Fused Model Routing and Load Balancing for Heterogeneous LLM Serving](https://arxiv.org/abs/2606.17949) | arXiv 2026 (preprint) | 融合 Model Quality/Cost Router 与实例级负载平衡，以低开销预测和实时 Queue State 做统一在线映射；13 实例、28 GPU 异构集群对照 Quality–Cost–Throughput Frontiers，并公开系统源码。 |
| 2026 | [SkyWalker: A Locality-Aware Cross-Region Load Balancer for LLM Inference](https://doi.org/10.1145/3767295.3769353) | EuroSys 2026 | 跨 Region 根据 Prefix Cache Locality 和排队状态动态迁移请求。 |
| 2026 | [Taming Inference Workloads at Global Scale: Foundation Model Serving in Amazon Bedrock](https://doi.org/10.1145/3830418.3843855) | SOSP 2026 | Amazon Bedrock 生产 **Workload Management System (WLM)** 按请求特征执行 Admission、Classification、Routing 与 Scheduling，并结合跨 Region 弹性容量治理突发负载。**PRODUCTION_EXPERIENCE / AWS_SPECIFIC / ARTIFACT_NOT_PUBLIC**；不臆造公开代码、独立复现实验或通用 vLLM 加速。 |

### P/D Allocation & Autoscaling (24)

**Across phases and over time.** Compare fixed co-location (DuetServe/MuxWise), dynamic reallocation (Libra/FluidPD), and fleet capacity planning. A same-GPU SM partition is not a remote KV handoff; simulated sizing results are not deployment measurements.

Prefill/Decode 资源分配、扩缩容与容量规划。

[Prefill/decode co-location, interference and role partition](#p1-prefilldecode-co-location-interference-and-role-partition) · [Fleet capacity, provisioning and scaling](#p2-fleet-capacity-provisioning-and-scaling)

#### P1 Prefill/decode co-location, interference and role partition

Change which phases share hardware or capacity. Separate SM isolation, one-device phase alternation and cross-node state movement.

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2025 | [Tropical: Enhancing SLO Attainment in Disaggregated LLM Serving via SLO-Aware Multiplexing](https://doi.org/10.1109/DAC63849.2025.11132617) | DAC 2025 (NOT 2026 preprint year) | 根据 TTFT/TPOT SLO 动态融合 Colocated 与 P/D-disaggregated 两类执行，权衡 Prefill-Decode Interference 和分离架构排队；在实际数据集和 Serving Baselines 上验证 P90 Latency/SLO 达标。 |
| 2026 | [Bullet: Boosting GPU Utilization for LLM Serving via Dynamic Spatial-Temporal Orchestration](https://doi.org/10.1145/3779212.3790135) | ASPLOS 2026 | 联合时间与空间调度降低在线推理的 GPU 空闲与资源碎片。 |
| 2026 | [dLLM-Serve: Bridging the Memory Gap in Diffusion Language Model Serving](https://doi.org/10.1145/3797905.3800532) | ICS 2026 | 针对 Diffusion LLM 大型 Logit Tensor 与 Refresh/Reuse 资源振荡，结合 Logit-aware Activation Budgeting、Phase-multiplexed Scheduling 与 Head-centric Sparse Attention；公开代码，作者在 RTX 4090/L40S 报告端到端实验。（KEEP_ADJACENT） [作者早期版本](https://arxiv.org/abs/2512.17077v2) · [同作者实现](https://github.com/chosen-ox/dLLM-Serve)，早期数字不替代 ICS 定稿。 |
| 2026 | [DuetServe: Harmonizing Prefill and Decode for LLM Serving via Adaptive GPU Multiplexing](https://proceedings.mlr.press/v306/gao26m.html) | ICML 2026 | 通过 SM 级动态分区隔离 Prefill/Decode，并根据 SLO 预测选择是否共享。 |
| 2026 | [Libra: Flexible Request Partitioning and Scheduling for Serving Unbalanced and Dynamic LLM Workloads](https://www.usenix.org/conference/nsdi26/presentation/ruan-libra) | NSDI 2026 | 以 Micro-request 分解动态 Prefill/Decode 工作量，在不均衡负载下调度并满足 SLO。 |
| 2026 | [PLA-Serve: A Prefill-Length-Aware LLM Serving System](https://proceedings.mlsys.org/paper_files/paper/2026/hash/bbb7506579431a85861a05fff048d3e1-Abstract-Conference.html) | MLSys 2026 | 正式 PDF 使用 LAPS 名称；按 prompt 长度隔离两个 Prefill 池，并用负载感知的等待窗口减少长短请求干扰。作者在 PD-disaggregated SGLang 上评估前置延迟和吞吐；不等于在同池内把短请求提前。 |
| 2026 | [RAPID-Serve: Resource-efficient and Accelerated P/D Intra-GPU Disaggregation](https://arxiv.org/abs/2601.11822) | arXiv 2026 (preprint) | 在同一块（组）GPU 上并发执行 prefill 与 decode，并按运行时负载自适应划分算力（可选 AMD CU masking 做细粒度计算单元切分），以避免跨节点 P/D 解耦带来的 KV 传输与资源闲置；报告 SLO 约束下最高 32× 吞吐提升。 （arXiv preprint；SLO 约束下最高 32×、作者报告平均约 4.9×；需按相同 SLO 与成本约束核对 Baseline。） |
| 2026 | [ShuntServe: Cost-Efficient LLM Serving on Heterogeneous Spot GPU Clusters](https://arxiv.org/abs/2606.18600) | arXiv 2026 (preprint) | 用 roofline 性能估计与动态规划放置优化器联合决定异构 Spot GPU 集群的节点配置、并行策略与层分配，并以保输出请求迁移加共享张量存储并发初始化容错；L4/A10G/L40S 上吞吐高 1.42 倍。 |
| 2026 | [Threshold-Based Exclusive Batching for LLM Inference](https://proceedings.mlr.press/v306/zhang26eo.html) | ICML 2026 (PMLR 306) | THETA/EB+ 解析 Prefill–Decode Interference 随 GPU 带宽和请求构成变化的 Mixed-versus-Exclusive Batching 阈值，再动态切换：作者报告 H200 上 Decode Token 占比约 80% 才出现拐点，RTX PRO 6000 则约 20%；特定带宽受限 GPU Exclusive Batching 最多 +41.9% 吞吐，非平稳负载 EB+ 对比 MB 最多 +36.4%。**高带宽/大模型上 Mixed Batching 仍可能占优**。（AUTHOR_REPORTED；HARDWARE_WORKLOAD_SCOPED；NOT_REPRODUCED） |
| 2026 | [Towards High-Goodput LLM Serving with Prefill-decode Multiplexing](https://doi.org/10.1145/3779212.3790236) | ASPLOS 2026 | MuxWise 在同一 GPU 上对 Prefill/Decode 计算和空间进行细粒度 Multiplexing，为物理 P/D 分离提供强对照。 |
| 2026 | [FluidPD: In-Place Elasticity for SLO-Aware Prefill-Decode Disaggregated LLM Serving](https://arxiv.org/abs/2610.06917) | arXiv 2026-10 (preprint) | **FluidToken** 临时将 Prefill Tokens 卸给 Decode Worker 的闲余算力；**FluidRole** 对持续偏压执行不重载权重的 P/D Worker 原位角色切换。作者 SGLang v0.5.4、8×A100、Azure-derived 负载对照静态/其他配置报告最高 **+94.6 percentage points SLO attainment**（特定压力场景、非普遍提升）。未核验公开源代码和数据，未在 vLLM-Ascend 复现。(KEEP_STRICT; REAL_GPU_AUTHOR_REPORTED; ARTIFACT_UNVERIFIED) |
| 2026 | [OServe: Accelerating LLM Serving via Spatial-Temporal Workload Orchestration](https://proceedings.mlr.press/v306/jiang26k.html) | ICML 2026 | 针对 Request 空间异质性和时间变化，协同决策 Heterogeneous Model Deployment、Workload-aware Scheduling 与在线部署切换；作者真实 Trace 结果平均 1.5× / 最高 2×。**AUTHOR_REPORTED / RECONFIGURATION_COST / PUBLIC_CODE_NOT_VERIFIED**。 |

#### P2 Fleet capacity, provisioning and scaling

Choose the resource envelope, model placement, scale time or fleet policy. Keep live measurement, calibrated estimates and autoscaling simulation separate.

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [Evolving Infra: Agent-Adaptive LLM Serving at Scale](https://arxiv.org/abs/2611.12304) | arXiv 2026 (preprint) | 将动态 P/D 计算角色与 KV Cache 驻留解耦，让节点快速切换 Prefill/Decode，Agent-aware KV 管理器与在线 Planner 同时决策；作者在最多 256 GB300 上对比 Dynamo，报告特定 Agent 工作负载平均延迟最高 4.1×、P95 TTFT 最高 14× 优势；**不是 Agent 自动修改引擎代码**。（KEEP_PREPRINT_EVIDENCED; REAL_CLUSTER; AUTHOR_REPORTED） |
| 2024 | [ExeGPT: Constraint-Aware Resource Scheduling for LLM Inference](https://arxiv.org/abs/2404.07947) | ASPLOS 2024 | 将推理资源配置与约束条件共同纳入调度，比较部署配置的延迟与吞吐。 |
| 2025 | [A House United Within Itself: SLO-Awareness for On-Premises Containerized ML Inference Clusters via Faro](https://doi.org/10.1145/3689031.3696071) | EuroSys 2025 | Faro 面向资源受限的 On-prem 多模型推理集群，以负载变化和 SLO 进行 Autoscaling/资源分配；属于通用 ML Inference 服务调度基础，不宣称专用 LLM Decode 收益。 |
| 2025 | [MaverIQ: Fingerprint-Guided Extrapolation and Fragmentation-Aware Layering for Intent-Based LLM Serving](https://doi.org/10.1145/3712285.3759867) | SC 2025 | 以轻量 Model Fingerprint 和配置性能解析模型外推真实 LLM 延迟，并采用不均匀 Layer Placement 利用碎片 GPU 容量；TensorRT-LLM 代码及真实集群模型和负载测量。 |
| 2025 | [SageServe: Optimizing LLM Serving on Cloud Data Centers with Forecast Aware Auto-Scaling](https://arxiv.org/abs/2502.14617) | Proc. ACM Meas. Anal. Comput. Syst. 2025 ([journal](https://doi.org/10.1145/3771576)) | 用流量预测加整数线性规划协同求解多时间尺度控制：短期把请求路由到数据中心，长期扩缩 GPU 虚拟机并放置模型；以实际运行校准仿真，用三地域、四模型的 Office 365 trace（约千万请求）评估容量决策；最多 25% GPU-hours 节省是该评估的作者结果，不是全量在线 A/B。 |
| 2025 | [TokenScale: Timely and Accurate Autoscaling for Disaggregated LLM Serving with Token Velocity](https://arxiv.org/abs/2512.03416) | arXiv 2025 (preprint) | 用跨 Prefill/Transfer/Decode 的 Token Velocity 作为 Backpressure 前馈，并让 Decoder GPU 在突发负载时暂执行 Prefill；生产 Trace GPU Cluster 对照 DistServe/AIBrix/BlitzScale 的 SLO 与成本。 |
| 2026 | [BOute: Cost-Efficient LLM Serving with Heterogeneous LLMs and GPUs via Multi-Objective Bayesian Optimization](https://proceedings.mlsys.org/paper_files/paper/2026/hash/ed1d3d4c64dc1b95332a8cde3f2a0bdf-Abstract-Conference.html) | MLSys 2026 | 以 MOBO 联合优化异构模型查询路由、GPU 配置和服务成本。 |
| 2026 | [Meeting SLOs, Slashing Hours: Automated Enterprise LLM Optimization with OptiKIT](https://proceedings.mlsys.org/paper_files/paper/2026/hash/4904fad153f6434a7bcf04465d4be2cc-Abstract-Conference.html) | MLSys 2026 | 自动调节企业推理部署和资源配置以满足 SLO。 |
| 2026 | [Optimizing Deployment Configurations for LLM Inference](https://proceedings.mlsys.org/paper_files/paper/2026/hash/97dc07f1253ab33ee514f395a82fa7cc-Abstract-Conference.html) | MLSys 2026 | 研究服务部署方案的资源与性能配置空间，指导高性能推理服务选型。 |
| 2026 | [PhOSv1: Efficient Scaling of Model Sleeping on a Single Server for Autoscaling with GPU-Context Deduplication](https://arxiv.org/abs/2610.39999) | arXiv 2026 (preprint; submitted Oct 29) | 用中心 Daemon/API Remoting 对长期 Sleep 的 vLLM Instances 共享 CUDA Context/Kernel Binary；作者 **10 Qwen、10min 稀疏 Poisson Trace、Vanilla 6GiB Sleep Budget** 上 Mean E2E TTFT 146.82→19.09s。**长尾多模型 Autoscaling 而非稳态 Decode Speed**；HPCC 2026 Accepted List 可查，正式出版/Ascend 实现尚未验证。（KEEP_STRICT; CUDA_SPECIFIC; LONG_TAIL; NOT_REPRODUCED） |
| 2026 | [Analytical Power-Aware Provisioning for Prefill-Decode Disaggregated AI Inference](https://arxiv.org/abs/2609.24639) | arXiv 2026 | 用 **Joint Input/Output Length Distribution、KV Reservation、Queueing/Compute Limits** 定义 P/D 实例组合的 Serving Capacity，再用 Throughput-dependent Power 模型求 **Capacity–Power Pareto Frontier**；是用于选择 Provision 的解析法，而非基于真实部署的自动扩缩容策略。**仅对作者校准 Hardware/Workload 假设有效，不可当作测得的整机省电比例或线上 SLO 保证**。**KEEP_PREPRINT_EXPLORE / ANALYTICAL_MODEL / NOT_REPRODUCED**。 |
| 2026 | [Analytical Provisioning for Attention-FFN Disaggregated LLM Serving under Stochastic Workloads](https://arxiv.org/abs/2601.21351) | arXiv 2026 | 对 **r Attention→1 FFN AFD Bundle** 推导 Renewal-reward Token Load 统计量与 **Gaussian Straggler Barrier** 修正，给出 Attention/Communication/FFN Bottleneck 的分段最优 Provisioning；作者在 用 DeepSeek-V3/Ascend 910C 实测延迟做参数校准的 AFD Simulator 报 Ratio 预测与模拟最优 **误差在10%内**。**未证明真实 AFD 集群里同精度或吞吐提升，分析模型和到达过程的边界需要再校验**。**KEEP_PREPRINT_EXPLORE / MATHEMATICAL_MODEL_PLUS_TRACE_SIM / NOT_REPRODUCED**。 |

### Preemption & Multi-Tenancy (32)

**Under resource pressure.** Separate time fairness (VTC), victim selection and recompute cost (FastServe/TokenFlow), and shared model/adapter residency (S-LoRA/Chameleon). Admission slowdown, pause with state retained, eviction and live migration incur different recovery costs.

抢占、Fairness、模型/LoRA 驻留和资源竞争。

[Yield, evict or resume under contention](#m1-yield-evict-or-resume-under-contention) · [Keep the right weights and adapters resident](#m2-keep-the-right-weights-and-adapters-resident) · [Protect co-tenants and share heterogeneous resources](#m3-protect-co-tenants-and-share-heterogeneous-resources)

#### M1 Yield, evict or resume under contention

Compare fairness and urgency with the cost of interruption. Retaining live state, evicting it and later recomputing incur different costs.

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [BidKV: Utility-Guided Preemption Scheduling for KV-Pressure LLM Serving](https://sc26.conference-program.com/presentation/?id=pap1108&sess=sess210) | SC26 | 活跃请求争用 KV 页时，按可回收容量与预计扰动代价选择抢占对象，复用 vLLM/SGLang 原生回收。作者的 Llama-3.1-8B-Instruct + ShareGPT 压力对照分别基于原生 victim 策略；不是通用池路由或端到端 Ascend 性能。 [作者实现](https://github.com/CGCL-codes/BidKV) · [Ascend 适配档案](https://github.com/vLLM-HUST/vllm-ascend-hust-bidkv)。 |
| 2024 | [Fairness in Serving Large Language Models](https://www.usenix.org/conference/osdi24/presentation/sheng) | OSDI 2024 | Virtual Token Counter 把 Prefill/Decode 的 Token Cost 计入公平服务定义和连续批处理调度。 |
| 2026 | [PEACE: Preemptive and Efficient Cluster Scheduling for LLM Inference with Mixed Prompts](https://doi.org/10.1109/IPDPS65963.2026.00105) | IPDPS 2026 | 对长短 Prompt 混合到达实施长 Prefill 可抢占执行、短请求 P/D 协同放置与 Fast Sequence Parallelism；公开基于真实 Server+Trace 的对照和消融 Artifact。 [作者早期稿](https://arxiv.org/abs/2409.15104v2) · [PEACE artifact](https://github.com/Zeyu-ZEYU/PEACE)，区分真实 trace 重放与单独的大规模离散事件模拟。 |
| 2026 | [TokenFlow: Responsive LLM Text Streaming Serving under Request Burst via Preemptive Scheduling](https://doi.org/10.1145/3767295.3769328) | EuroSys 2026 | 利用客户端播放/阅读缓冲的余量实施抢占与主动 KV offload。端到端 trace replay 主要在 NVIDIA H200/A6000；Ascend 910B 结果是单独的跨硬件微实验（§7.4），不能把 GPU 主实验结论直接归给 NPU。 |
| 2026 | [EdgePace: Deadline- and Freshness-Aware LLM Scheduling on Unified-Memory Platforms](https://arxiv.org/abs/2610.37307) | arXiv 2026 (preprint; Oct 27) | 在统一内存边缘设备上为前台感知任务提供可暂停的 Prefill/Decode 和带宽竞争监测，按 Deadline Slack 与 Output Freshness 调度 LLM。OnePlus 13、3 款 Jetson 的多相机/机器人任务实测，作者报告前台 Deadline Miss 减少 24.1–96.1%、保留 64.9–98.5% LLM 吞吐；边缘实时执行边界，不是数据中心 Goodput。（KEEP_STRICT；NOT_REPRODUCED） |
| 2026 | [RW-TTT: Batched Serving for Request-Owned Test-Time Training State](https://aclanthology.org/2026.emnlp-main.232/) | EMNLP 2026 Main (October) | Request-owned Test-time Training State（Fast Weight / Low-rank Delta）改变共享静态权重的 Batching 安全假设；在每个 Decode Step 显式标记 Owner/Version/READ-WRITE Effect，仅融合兼容阶段并将更新提交回 Owner，避免跨请求 State 污染。作者 **单 GPU、8 路 In-place TTT** 报告 274.61 tok/s、相比顺序执行 9.31×、相比 Memory-matched Independent Replicas 3.44×，RULER 与 Ownership Checks 通过。**TTT_MODEL_ONLY / NOT_GENERAL_STATIC_LLM_BATCH_GAIN / REAL_SINGLE_GPU / NOT_REPRODUCED**。（KEEP_STRICT） |

#### M2 Keep the right weights and adapters resident

Share, migrate, prewarm, merge or deduplicate model and adapter state. Quality-changing weights and context transforms are not equivalent to preserving original execution.

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2024 | [dLoRA: Dynamically Orchestrating Requests and Adapters for LoRA LLM Serving](https://www.usenix.org/conference/osdi24/presentation/wu-bingyang) | OSDI 2024 | Credit-based LoRA Batching 与 Adapter/Request 协同迁移，提高多租户低秩适配器 Serving 效率。 |
| 2024 | [MuxServe: Flexible Spatial-Temporal Multiplexing for Multiple LLM Serving](https://proceedings.mlr.press/v235/duan24a.html) | ICML 2024 | 按模型热度联合空间/时间复用显存与计算，区分 Prefill/Decode 的资源需求。 |
| 2024 | [Punica: Multi-Tenant LoRA Serving](https://proceedings.mlsys.org/paper_files/paper/2024/file/054de805fcceb78a201f5e9d53c85908-Paper-Conference.pdf) | MLSys 2024 | 以 SGMV Kernel 合批不同 LoRA Adapter 的 Decode，并统一调度多租户请求。 |
| 2025 | [Aegaeon: Effective GPU Pooling for Concurrent LLM Serving on the Market](https://doi.org/10.1145/3731569.3764815) | SOSP 2025 | Token 粒度复用 GPU 承载模型长尾，低开销弹性调整并验证生产服务。 |
| 2025 | [Chameleon: Adaptive Caching and Scheduling for Many-Adapter LLM Inference Environments](https://doi.org/10.1145/3725843.3756083) | MICRO 2025 | 利用空闲 GPU 显存缓存热门 LoRA Adapter，联合 Adapter-aware 非抢占多队列调度抑制 HoL Blocking；真实生产 Trace 的 TTFT/吞吐评测。 |
| 2025 | [IC-Cache: Efficient Large Language Model Serving via In-context Caching](https://doi.org/10.1145/3731569.3764829) | SOSP 2025 | 复用历史 In-context Examples/响应并通过缓存辅助模型选择降低重复请求推理成本。 |
| 2025 | [Toppings: CPU-Assisted, Rank-Aware Adapter Serving for LLM Inference](https://www.usenix.org/conference/atc25/presentation/li-suyi-toppings) | USENIX ATC 2025 | LoRA 加载期间先在 CPU 执行适配层、完成 GPU Residency 后切回，并采用 Adapter Rank-aware SLO 调度。 |
| 2026 | [KUNSERVE: Parameter-centric Memory Management for Efficient Memory Overloading Handling in LLM Serving](https://dl.acm.org/doi/10.1145/3767295.3769348) | EuroSys 2026 | 以参数为中心处理 Serving 的显存超额占用，减少模型切换及请求停顿。 |
| 2026 | [MFS: An Efficient Model Family Serving System for LLMs](https://doi.org/10.1145/3767295.3769355) | EuroSys 2026 | 利用同系列模型之间的参数/执行共享特征优化多模型服务。 |
| 2026 | [MorphServe: Efficient and Workload-Aware LLM Serving via Runtime Quantized Layer Swapping and KV Cache Resizing](https://proceedings.mlsys.org/paper_files/paper/2026/hash/8144a9d62e506af0fcdeac0e456b2710-Abstract-Conference.html) | MLSys 2026 | 动态调整量化 Layer Residency 与 KV 容量以适应请求规模变化。 |
| 2026 | [QoServe: Breaking the Silos of LLM Inference Serving](https://doi.org/10.1145/3779212.3790206) | ASPLOS 2026 | 针对独立 Serving 部署的资源孤岛，研究跨服务资源共享与 QoS。 |
| 2026 | [WarmServe: Enabling One-for-Many GPU Prewarming for Multi-LLM Serving](https://proceedings.mlr.press/v306/lou26f.html) | ICML 2026 | 以多模型 GPU 权重预热、KV 空间复用和快速内存切换降低突发流量 TTFT。 |
| 2026 | [SANDHI: Fine-grained Merging for Memory Efficient Multi-Model Serving](https://doi.org/10.1145/3830418.3843911) | SOSP 2026 | 在组件粒度合并共驻 Fine-tuned Models，以准确率约束换取更高显存容纳量和吞吐；作者 12 模型/9 Benchmark 报告最多 49.8% 显存降低。**MODEL_CHANGED / QUALITY_GATED / NOT_BITWISE_EQUIVALENT**；[Zenodo Artifact](https://zenodo.org/records/22108093)。 |
| 2026 | [gKSM: GPU Memory Deduplication at Driver Layer for Serverless LLM Inference](https://arxiv.org/abs/2610.25219) | arXiv 2026 (SIGOPS ATC acceptance claimed) | 跨同 GPU 的 Serverless 模型副本共享只读权重，结合 CPU/GPU Hash、Zero-copy Dedup 及 CUDA VMM Remapping + Page-fault Copy-on-write 保持隔离；作者实机显存 -59.8%、受限多实例吞吐 2.15×。**CUDA_DRIVER_LEVEL / REQUIRES_PRIVILEGED_RUNTIME / CLUSTER_SCALE_SIMULATED**；不是通用 KV 状态去重。 |

#### M3 Protect co-tenants and share heterogeneous resources

Control overlap across kernels, CPU and GPU, tuning and inference, or mobile foreground tasks. Device-specific mechanisms are part of the workload contract.

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [Berth: SLO-Preserving GPU Sharing Without New Preemption](https://arxiv.org/abs/2611.25091) | arXiv 2026 (Nov preprint) | User-space GPU 调度控制保护前台 vLLM SLO 并运行 Best-effort Work，A100 混合租户/MLPerf 对照；依赖 CUDA 驱动语义、具体 SLO 和资源干扰，不是原生 Ascend 证据。（KEEP_PREPRINT_EVIDENCED; PRIMARY_MANUSCRIPT_CHECKED; AUTHOR_REPORTED; NOT_REPRODUCED） |
| 2025 | [Improving GPU Sharing Performance through Adaptive Bubbleless Spatial-Temporal Sharing](https://doi.org/10.1145/3689031.3696070) | EuroSys 2025 | Bless（EuroSys 2025）通过识别共驻应用的 GPU **Idle Bubbles**，组合 Spatial Quota 与细粒度 Kernel Scheduling，在多应用 GPU 共享下限制干扰并守住分配配额；作者报告相对所测 GPU Sharing Baselines 的**平均延迟降低 21.1%–37.3%**。原论文涵盖通用应用及 BERT/CNN 等 Workload，**没有证明现代 vLLM Token Scheduler、KV Residency 或 TPOT/Goodput 的同等收益**。**GENERAL_GPU_MULTI_TENANCY / REAL_GPU / NOT_LLM_SERVING_E2E / AUTHOR_REPORTED**；保留为低层 GPU 共享参考（KEEP_ADJACENT）。 |
| 2025 | [LeMix: Unified Scheduling for LLM Training and Inference on Multi-GPU Systems](https://arxiv.org/abs/2507.21276) | arXiv 2025 (preprint) | 利用 Profile、执行预测和动态多 GPU 调度协调持续训练与在线 Serving 资源，对照共置干扰、请求响应和 SLO。 |
| 2025 | [LithOS: An Operating System for Efficient Machine Learning on GPUs](https://doi.org/10.1145/3731569.3764818) | SOSP 2025 | 以 TPC 级 Spatial Scheduling、Kernel Atomization、动态 Right-sizing 与功耗控制管理并发 GPU Workload；Rust 原型含实际 ML/LLM Inference Stacking 测量，属于与 Serving 密切相关的 GPU OS 基础工作。（KEEP_ADJACENT） |
| 2025 | [Resource Multiplexing in Tuning and Serving Large Language Models](https://www.usenix.org/conference/atc25/presentation/he-yongjun) | USENIX ATC 2025 | LLMStation 将 Fine-tuning 拆为可挂起 Pipeline，与推理 Batch 做迭代级 GPU 时空复用并保证 Serving SLO。 |
| 2026 | [FlexLLM: Token-Level Co-Serving of LLM Inference and Finetuning with SLO Guarantees](https://www.usenix.org/conference/nsdi26/presentation/oliaro) | NSDI 2026 | 共享 GPU 上按 Token 协同 PEFT 与在线推理，优化激活内存和 SLO。 |
| 2026 | [Inference in the Shadows: Taming Memory Bandwidth Contention in Mobile LLM Inference with Sereno](https://www.usenix.org/conference/osdi26/presentation/xin) | OSDI 2026 | SERENO 发现并发 LLM 推理使前台卡顿率升 153% 而自身吞吐仅降约 1%，遂复用 speculative decoding 插入细粒度让步点实现可抢占执行，在检测到带宽争用时把带宽让给前台 |
| 2026 | [LEGO: Supporting LLM-enhanced Games with One Gaming GPU](https://2026.hpca-conf.org/details/hpca-2026-main-conference/6/LEGO-Supporting-LLM-enhanced-Games-with-One-Gaming-GPU) | HPCA 2026 (Main Conference) | 在游戏 GPU 上共址渲染与 LLM 推理，通过可蒸馏 Layer Skipping 降低计算量，并用渲染 Headroom 感知调度减轻资源冲突；作者报告延迟目标和准确率权衡。该方案 **MODEL_CHANGED**，不能视作输出等价的 Drop-in Serving 加速。（MODEL_CHANGED） |
| 2026 | [MemSpec: Memory-Aware Runtime for Adaptive Draft Scheduling in Speculative Decoding on Edge Devices](https://doi.org/10.1145/3814943.3816174) | LCTES 2026 (PLDI co-located, not PLDI main) | 在边缘设备受限显存下将 Draft 选择与 Draft Resident Set 管理解耦，通过轻量预测与预加载减少切换成本；作者在 Jetson Orin Nano 实测，原始来源误写成 PLDI Main。 |
| 2026 | [Serving Hybrid LLM Loads with SLO Guarantees Using CPU-GPU Attention Piggybacking](https://doi.org/10.1145/3802107) | PACMMOD 2026 | OmniServe 将 Best-effort Attention 异步卸载至 CPU，并对 Dense Layers 进行 Layer-wise Batching，保障混布 LS SLO。 |
| 2026 | [DualPace: Decoupled Scheduling and Cooperative GPU–CPU Decoding for LLM Serving](https://arxiv.org/abs/2610.33501) | arXiv 2026 (preprint; Oct 26 announcement) | 将 CPU AMX Decode 变成独立 Scheduler/Engine，并可按需从 GPU Dense Assist 获取稠密计算；作者在 Decode-oriented 负载报告相对 NEO Throughput +6.9–43.2%、同 P99 ITL 下请求率 +7.3–50.5%。需额外 CPU AMX，不等于 GPU-only vLLM 加速。（KEEP_STRICT；REAL_EXECUTION；NOT_REPRODUCED） |
| 2026 | [Ripple: Deadline-Aware CPU-GPU Sharing for Embodied Inference](https://arxiv.org/abs/2611.01067) | arXiv 2026 (Oct 31 submitted; Nov list) | 将 **Robotic CPU Task Remaining Deadline Slack → Per-job Allowable GPU Memory Bytes**，在 **SGLang0.5.12** 中把 LLM/VLM Work 拆成可暂停的 Layer Units，经 Admission/Grant Pipeline 和 **CUDA Green Context SM Narrowing** 控制 Unified-memory Contention。作者在 **DGX Spark GB10 20-core ARM +48SM Blackwell /128GB LPDDR5X、Qwen3-8B/32B、Qwen3-VL-8B/30B、Robotic Costmap/KDNN/SGM/Control/ORB** 实测，4组负载×7类 Deadline 配置的测试中满足 **CPU Deadline-miss-rate≤2% 且 VLM 全部 Deadline 达标**，优于 Sereno/SiGAMMA/SGLang Pause/Cap；**绝对吞吐需连同 SLO 给出，Baseline 不是精确同机制、冷启动/热调参窗口不同，最坏的 Blocking Kernel 很低效；UMA 而非独立 Ascend HBM，也不是实机机器人任务成功率**。**REAL_EDGE_GPU_CPU / DEADLINE_SLO / AUTHOR_REPORTED / NOT_REPRODUCED**。（KEEP_STRICT） |

### Power & Energy Efficiency (11)

**Under power or thermal constraints.** Compare server GPU clock control (throttLL’eM/BEAM), mobile CPU/GPU/DRAM frequency coordination (CORE), and agent-level phase prediction (KAIROS). Report energy and latency jointly; power cap, joules per output token, and hardware capital costs are different outcomes.

频率、热设计、功耗和 SLO 下的能效优化。

[Server accelerator power and energy under SLO](#e1-server-accelerator-power-and-energy-under-slo) · [Mobile clocks, thermal limits and workload quality](#e2-mobile-clocks-thermal-limits-and-workload-quality)

#### E1 Server accelerator power and energy under SLO

Distinguish iteration clocks, shared slice and placement policy, and peak provisioning. Wattage, energy and GPU-hours are different outcomes.

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2025 | [throttLL’eM: Predictive GPU Throttling for Energy Efficient LLM Inference Serving](https://doi.org/10.1109/HPCA61900.2025.00103) | HPCA 2025 | 通过推理迭代与负载预测指导 GPU DVFS/功耗调节，在生成服务中联合考虑能源开销和请求 SLO；作者在 NVIDIA Triton 与 8×A100 40GB 等配置下评估功耗、TTFT 和预测误差；收益受频率切换开销、到达负载和 SLO 约束。 |
| 2026 | [BEAM: Joint Resource–Power Optimization for Energy-Efficient LLM Inference under SLO contraints](https://proceedings.mlsys.org/paper_files/paper/2026/hash/eb3c42ddfa16d8421fdba13528107cc1-Abstract-Conference.html) | MLSys 2026 | 在 vLLM 上联合调节 GPU 频率、Chunk Size 与 Microbatch，利用请求 SLO Slack 降低推理能耗。 |
| 2026 | [Energy-Aware Scheduling for Serverless LLM Serving on Shared GPUs](https://arxiv.org/abs/2606.30391) | arXiv 2026 (preprint; Festina) | Festina 联合全局 Request Placement、GPU SM Partitioning、DVFS 与 SLO-aware Consolidation，面向 TTFT/TBT 的 Serverless Serving 抑制静态和动态耗电；报告实际 SLO/能耗系统对照。 |
| 2026 | [KAIROS: Stateful, Context-Aware Power-Efficient Agentic Inference Serving](https://arxiv.org/abs/2604.16682) | arXiv 2026 (preprint) | 把 agent 上下文作为一等控制信号，联合调节 GPU 频率、单实例并发度与跨实例请求放置，在显存有余量时降频、压力上升时避免抖动；软件与数据工程类 agentic 任务上平均降功耗 27%。 （arXiv preprint；Agent Session 的 DVFS/Placement 主线相关，能效结果需同工作流 Quality/SLO 复核。） |
| 2026 | [Phase-aware Peak Power Reduction for Minimizing the Capital Expense of LLM Inference](https://doi.org/10.1145/3797905.3815788) | ICS 2026 | 用 Prefill/Decode 整机功率规律协调服务器超级电容和机架 UPS；两张 V100 的原型峰值和补充 RTX 3090 测量是硬件证据，机架 CapEx、UPS 寿命是定价及负载假设下的仿真（§§4–6），不能从其中一个推出 GPU DVFS 或整机节能比例。 |
| 2026 | [Quicktopia: Iteration-Level GPU Frequency Control for Energy-Latency Co-Optimization in LLM Inference](https://doi.org/10.1109/CCGrid68966.2026.00014) | CCGrid 2026 | 使用实际处理的 token 数分段，在线探索每个解码迭代的 Pareto 频率。[作者托管的正式论文 §§IV–VI](https://discos.sogang.ac.kr/file/2026/intl_conf/CCGRID_2026_S_Baek.pdf) 在单 RTX 3090、Qwen7B/量化32B 上比较作者的 throttLL’eM 重实现；较低 EDP 不代表比原生 vLLM 延迟更低。这不是多卡或逐 kernel 的实验。 |
| 2026 | [Beyond Utilization: Energy-Conscious GPU Sharing for Inference Serving (EnerTune)](https://doi.org/10.1145/3830418.3843913) | SOSP 2026 | 用解析模型估计 GPU slice、频率、batch 与共置功率，再按 SLO 做 energy-aware bin packing。[作者实验指南](https://github.com/UT-SysML/EnerTune/blob/master/docs/eval-e2e.md) 使用 A100 80GB 和 PyTorch，分别与 MIG/MPS 基线比较；GPU slice 与测量范围是收益的一部分，并非 vLLM 引擎内调度 |

#### E2 Mobile clocks, thermal limits and workload quality

Coordinate shared clock, memory and thermal domains. Compare time and quality on the specific device and workload.

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [Act Before It's Too Late: Power-Efficient LLM Inference on Mobile Device](https://doi.org/10.1145/3745756.3809208) | MobiSys 2026 | TurboInfer 依据移动端 Token Generation 的 GPU Stall，采用 Tube Model Predictive Control 调节频率及并发 App 下的能耗；两类真实移动设备验证。 |
| 2026 | [EnerInfer: Energy-Aware On-Device LLM Inference](https://arxiv.org/abs/2606.23001) | arXiv 2026 (preprint) | 以模型结构感知的吞吐与功耗预测替代逐模型 profiling，在线为未见 LLM 选择满足 QoE 的 NPU/DDR 频率，并用有限时域热预测在能效优先与热约束模式间切换；手机节能最高 65%。 |
| 2026 | [PELM: Power Efficient On-Device LLM Inference with Speculative Decoding and Dynamic Voltage Frequency Scaling](https://doi.org/10.1145/3774906.3802783) | SenSys 2026 (full paper) | 把 CPU/GPU **DVFS**、Self-speculative Drafting 和可变 Verification Depth 联合为热约束控制动作，以 100ms 周期的 Branch-DQN 及 Hidden Queue Cache 调节；在**真实 Jetson AGX Orin/Nano**对比 BLTN、FUSE、zTT、STSD，作者报告最高 52.4% 节能及 23.1% 速度收益。依赖有 Early-exit Heads 的 **LayerSkip**，部分 13B 工况 Task Score 显著下降；**MODEL_CHANGED/APPROXIMATE_QUALITY_CHECKED**，不是严格无损推理加速。（MODEL_CHANGED APPROXIMATE_QUALITY_CHECKED） |
| 2026 | [Rethinking DVFS for Mobile LLMs: Unified Energy-Aware Scheduling with CORE](https://proceedings.mlsys.org/paper_files/paper/2026/hash/136b9a13861308c8948cd308ccd02658-Abstract-Conference.html) | MLSys 2026 | 联合优化移动端 CPU/GPU/内存 DVFS 策略，覆盖 Prefill 和 Decode 的端到端时延与能耗。 |

### Agent & Workflow Serving (34)

**With a workflow above the request.** Parrot and Pie expose dependencies and controls; Agentix schedules across an agent's lifetime; Stream2LLM and FlashAgents move prefill earlier when upstream inputs arrive while work is in flight. Distinguish whole-workflow latency, per-call TTFT, task quality and trace-simulated capacity.

多轮 Session、RAG/Tool DAG、Agent 调度和跨阶段协同。

[Workflow DAG, API contract and execution order](#w1-workflow-dag-api-contract-and-execution-order) · [Tool return, downstream readiness and session pressure](#w2-tool-return-downstream-readiness-and-session-pressure) · [Retrieval, generation and quality-constrained placement](#w3-retrieval-generation-and-quality-constrained-placement) · [Edge workflow and changed application state](#w4-edge-workflow-and-changed-application-state)

#### W1 Workflow DAG, API contract and execution order

Expose dependencies and runnable work to minimize whole-program stalls, not just one request's latency.

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2024 | [Parrot: Efficient Serving of LLM-based Applications with Semantic Variable](https://www.usenix.org/conference/osdi24/presentation/lin-chaofan) | OSDI 2024 | 以 Semantic Variable 暴露请求间数据依赖，支持 Agentic Workflow 级任务排程和 Prefix 复用。 |
| 2025 | [AI Metropolis: Scaling Large Language Model-based Multi-Agent Simulation with Out-of-order Execution](https://proceedings.mlsys.org/paper_files/paper/2025/hash/4f31327e046913c7238d5b671f5d820e-Abstract-Conference.html) | MLSys 2025 | 跟踪多 Agent 的真实依赖并乱序触发 LLM 请求，消除全局同步引起的虚假依赖与低利用率。 |
| 2025 | [DyOrc: Efficient Serving of Dynamic Machine Learning Workflows](https://doi.org/10.1145/3772052.3772218) | SoCC 2025 | 对动态 LLM Agent/多模态执行 DAG 做依赖感知 Speculative Scheduling、跨工作流 Batching 和预加载；在 128 张 A800 的真实集群对照 Ray Serve/Triton。 |
| 2025 | [Pie: A Programmable Serving System for Emerging LLM Applications](https://doi.org/10.1145/3731569.3764814) | SOSP 2025 | 将推理服务控制从固定 Decode Loop 转为可编程执行单元，支持应用自定义请求编排与策略。 |
| 2026 | [Agentix: An Efficient Serving Engine for LLM Agents as General Programs](https://www.usenix.org/conference/nsdi26/presentation/luo) | NSDI 2026 | 把 LLM 调用归到 agent 程序，依累计服务量调整优先级、支持抢占，缓解请求级与程序级队头阻塞。实验含真实应用及 trace replay；早期 Autellix 为同一工作别名 |
| 2026 | [Breaking the Reward Barrier: Accelerating Tree-of-Thought Reasoning via Speculative Exploration](https://www.usenix.org/conference/osdi26/presentation/zhong) | OSDI 2026 | SPEX 以查询内推测性路径选择、查询间预算分配与自适应早停破除 Tree-of-Thought 的奖励同步壁垒，在 SGLang 上使各类 ToT 算法加速 1.2×–3×，与 token 级 speculative decoding 叠加最高累计加速 4.1×（KEEP_ADJACENT） |
| 2026 | [Murakkab: Resource-Efficient Agentic Workflow Orchestration in Cloud Platforms](https://www.usenix.org/conference/osdi26/presentation/chaudhry) | OSDI 2026 | 以 declarative abstraction 解耦 agent workflow 规格与执行配置，结合 profile-guided optimizer 和 adaptive runtime 联合映射模型、硬件与工作流阶段 |
| 2026 | [Justitia: Fair and Efficient Scheduling of Task-parallel LLM Agents with Selective Pampering](https://arxiv.org/abs/2510.17015) | NeurIPS 2026 (author-confirmed final title; proceedings pending) | 为并行 Agent 计算 Memory-centric Service Cost，按 Virtual-time Fair Queue 估计公平完成顺序，并以 **Selective Pampering** 优先完成关键 Agent 以缩短整体 JCT、约束最坏延迟；作者报告 [vLLM 实现](https://chenc10.github.io/publications/)及多 Agent Testbed。arXiv 早期题名为 *Justitia: Fair and Efficient Scheduling for LLM Applications*；公开代码与独立复现未核验。(KEEP_STRICT; AUTHOR_REPORTED; ARTIFACT_UNVERIFIED; TITLE_ALIAS) |
| 2026 | [Can Agent Harnesses and Inference Engines Hear Each Other? The HEAR Protocol for Agentic LLM Serving](https://arxiv.org/abs/2610.06597) | arXiv 2026 (preprint; submitted Oct 5) | 将 Agent Harness 的 Workflow Dependency、Context Lifecycle 与 Engine 的 Queue/KV/Capabilities 组成双向 **Harness–Engine Pairing Protocol**，从具体 Cache/Mode 策略中解耦接口语义。作者在四组 Agent Workloads + Mooncake/SCBench 配置报告 Batch 最高 1.61×、Median TTFT 最高 2.23× 改善，BrowseComp-Plus/DeepResearchBench E2E 分别 1.23×/2.45×；**DIFFERENT_WORKLOAD_AND_METRIC_MAXIMA / MODEL_POLICY_SCOPE / NOT_REPRODUCED**，不构成模型输出严格等价的普遍证明。（KEEP_STRICT） |

#### W2 Tool return, downstream readiness and session pressure

Predict or react to external readiness, active-state growth and stale KV. Account for wrong hints, waiting, quality and overload recovery.

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [Raincheck: Deferred Multimodal Prefill for Efficient Multi-Turn MLLM Inference](https://arxiv.org/abs/2610.39562) | arXiv 2026 (preprint; Oct 29) | 先为选中的视觉输入做 prefill，在 decode 空闲或返回后按原序补算其余输入。作者材料报告可恢复部分 hard-pruning 质量损失，不是精确 KV 命中或 full-prefill 等价证明。 |
| 2026 | [Aggron: Aggressive Compression of Agentic KV Caches during Head-of-Line Stalls in the Request Queue](https://arxiv.org/abs/2611.26435) | arXiv 2026 (preprint) | 队首请求因 KV 压力停滞时，异步总结可压缩的长会话文本并保留工具观测，回收可分配块。H100 上实际检查任务质量和校准 vLLM，主要 P99/吞吐结果来自 trace-driven simulation；上下文改变且低负载时摘要也可能不划算。**LIVE_QUALITY_AND_CALIBRATION + TRACE_SIM / MODEL_CONTEXT_CHANGED** |
| 2026 | [CONCUR: High-Throughput Agentic Batch Inference of LLM via Congestion-Based Concurrency Control](https://proceedings.mlr.press/v306/chen26fs.html) | ICML 2026 | 按 agent 粒度用拥塞反馈调节并发，抑制离线批作业中期 KV thrashing。H100 上 Qwen3-32B/DeepSeek-V3；作者最高 4.09× 来自 256-agent Qwen batch 对 vanilla SGLang 的 makespan 对照，不是在线多租户 SLO |
| 2026 | [FlashAgents: Accelerating Multi-Agent LLM Systems via Streaming Prefill Overlap](https://proceedings.mlsys.org/paper_files/paper/2026/hash/9a6f6e0d6781d1cb8689192408946d73-Abstract-Conference.html) | MLSys 2026 | 上游 agent 解码时流式触发下游增量 Prefill，并用 radix delta 追踪避免重复计算。A100/SGLang 的实际工作流和受控双 agent 微基准分别评价；上线收益依赖可提前执行的下游前缀和上游时长 |
| 2026 | [HEXGEN-FLOW: Optimizing LLM Inference Request Scheduling for Agentic Text-to-SQL](https://doi.org/10.1109/ICDE65706.2026.00134) | ICDE 2026 | 将 Agentic Text-to-SQL 多阶段依赖映射到异构 GPU Cluster，采用全局 Workload-balancing Dispatch 和本地 Adaptive Priority Queue，并借助模拟器调度调参；报告真实 Text-to-SQL 工作负载的 Tail Latency/Throughput 对照。 |
| 2026 | [Pythia: Exploiting Workflow Predictability for Efficient Agent-Native LLM Serving](https://arxiv.org/abs/2604.25899) | arXiv 2026 (preprint) | 在 SGLang 暴露 Agent Workflow DAG，协同做 Speculative Cache Management、Lookahead Request Scheduling 和 Phase-Adaptive Autoscaling；8×A100 实测 SWE-bench Pro/Deep Research JCT、P95 JCT 与吞吐。 |
| 2026 | [SMetric: Rethink LLM Scheduling for Serving Agents with Balanced Session-centric Scheduling](https://arxiv.org/abs/2607.08565) | arXiv 2026 (preprint) | 对首轮均衡放置、后续优先使用合适的本地 KV 复用，并在负载高时结合共享层回退。大集群结果来自 trace 仿真，小集群实机复放用一个 trace 并重写后续前缀/限制长度；两类证据分开 |
| 2026 | [SmoothAgent: Efficient Long-Horizon LLM-Based Agent Serving with Lookahead Context Engineering](https://arxiv.org/abs/2607.00151) | arXiv 2026 (preprint) | 按可分解的前缀段提前计算选定变换并原子提交变换后的上下文。H100 上作者最高 11.9× 对应**变换点的 TTFT**，并非全任务时间；语义比较是“同一变换提前执行”对“正常时点执行” |
| 2026 | [TimelyLLM: Time-sensitive LLM Serving System for Physical-I/O Limited Agents](https://doi.org/10.1145/3745756.3809203) | MobiSys 2026 | 将具物理 I/O 瓶颈的 Agent 的输出生成与动作执行分段对齐，通过时序调度利用执行空隙；有机器人/无人机工作负载和作者代码。 |
| 2026 | [TAO: Tool-Aware Joint Scheduling for LLM-Based Agentic Serving](https://arxiv.org/abs/2610.37230) | arXiv 2026 (preprint; Oct 27) | 联合 Tool-return Readiness、节点 KV Cache Credit、Token Footprint，以动态规划同时决定 Agent Session 的 Admission 与 Placement；作者在 12 组模型/负载/并发配置报告最高 26.8% Latency 减少和 29.5% Decode Throughput 改善。是跨阶段 Agent JCT/SLO 调度，不是单次请求 Token 排序；指标为各配置最高值。（KEEP_STRICT；NOT_REPRODUCED） |
| 2026 | [Serving Agentic Robot Fleets: Workload Characterization, KV-Cache Thrashing, and Admission Control](https://arxiv.org/abs/2611.01404) | arXiv 2026 (Nov 1 preprint) | **Robot Action Chunk Hard Deadline + Long-lived Brain Prefix Working Set** 的双资源约束。作者记录 **80 LIBERO-PRO Episodes / 1,862 Brain Turns / 1,582 VLA Inference Chunks**，在 **H800、π0.5/VLA、Qwen3.6-27B-vLLM TP4** Profile/Trace Replay，0.25s Chunk Deadline 下单 VLA GPU 仅测得1 Robot 满足≤1% Starvation，1.0s 可至少32；持续 Brain Replay 从20→32 Robots 时完成请求约2.4→0.6req/s，静态 Active-episode Cap 可恢复 Episode Throughput。**Deadline Capacity 是零网络 RTT 的虚拟 Robot Replay，部分 Brain Calls 用 TTFT+固定 Decode 间隔估算，非端到端 Physical Robot Success/现场部署；重点是 KV Thrashing Admission**。**REAL_GPU_PLUS_TRACE_REPLAY / ADJACENT_EMBODIED / NOT_REPRODUCED**。（KEEP_STRICT） |
| 2026 | [When Cache Pressure Becomes a Trap: Metastability in Agent Serving](https://arxiv.org/abs/2611.02543) | arXiv 2026 (Nov 2 preprint) | **Basin：**突发流量使活跃会话数量、KV 工作集、miss、重算与会话时长形成自我强化的正反馈。阶段机制包括会话准入、空闲 Decode 显存借用和负载卸除。SGLang/NIXL 上 H200 1P3D 实测的是到达时序优先与当前 Context 准入原型；预测驱动策略及 2P6D/大范围扫描为校准仿真。**REAL_GPU_PROTOTYPE + TRACE_SIM** |
| 2026 | [Reducing Batch Makespan for LLM Agent Workloads through Inference-Environment Coordination](https://arxiv.org/abs/2611.16661) | arXiv 2026 (Nov 12 preprint) | 协同 Hybrid KV/递归状态空间、轨迹路由及环境容量，以加快整批 agent 链完成。作者在 Ling、多个 workload 上混合 live 与受控 replay；总体 10.4–65.0% makespan 改善是组合结果，单独加 CAAS 在 live MCP-Atlas 相对 Opt-FCFS 另改善 3.1%/8.5%，不是按请求的 TTFT/TPOT 保证 |
| 2026 | [Stream2LLM: Overlap Context Streaming and Prefill for Reduced Time-to-First-Token](https://proceedings.mlsys.org/paper_files/paper/2026/hash/3b3889d313ba9476c12c2d77ea66b24f-Abstract-Conference.html) | MLSys 2026 | 检索片段到达即触发流式 Prefill；append 保留已计算前缀，update 按最长公共前缀精确撤销失效 KV，并在内存压力下比较 swap 与重算代价。改造 vLLM 0.8.1，在网页抓取/ANNS trace 和 H100/H200 上评估 TTFT 与 trace 完成时间；主机制是输入到达驱动的调度而非 KV offload。[Artifact](https://github.com/rajveerb/stream2llm/tree/mlsys_artifact) |

#### W3 Retrieval, generation and quality-constrained placement

Coordinate resources across retrieval and generation, or choose workflow variants. Quality targets and reranking costs define what is comparable.

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2025 | [HedraRAG: Co-Optimizing Generation and Retrieval for Heterogeneous RAG Workflows](https://doi.org/10.1145/3731569.3764806) | SOSP 2025 | 对 Retrieval 与 Generation 的异构流水实行协同编排与资源分配，避免 RAG 阶段孤立优化。 |
| 2025 | [METIS: Fast Quality-Aware RAG Systems with Configuration Adaptation](https://doi.org/10.1145/3731569.3764855) | SOSP 2025 | 联合选择检索与生成执行配置，在 RAG 输出质量约束下动态调整资源和关键路径。 |
| 2026 | [HeraSys: Collaborative Serving of Multiple LLM Workflows via Fine-Grained End-to-End Optimization](https://proceedings.mlr.press/v306/li26fz.html) | ICML 2026 | 将不同工作流中可合并的节点融合，并联动跨/内查询优先级、batch 与瓶颈阶段资源配置。作者在 4×RTX 4090 的多个工作流上评估，收益以可融合节点和端到端 SLO 为条件 |
| 2026 | [Omnia: Efficient RAG Serving through Speculative Scheduling](https://doi.org/10.1145/3806645.3807814) | HPDC 2026 | 由粗到细调整 rerank，渐进 Prefill 候选片段并按前缀回滚；BARS 按 Decode load 与 KV 占用决定 rerank 批。A800/H100 上的 ASQA 实验受 reranker、负载与质量边界约束，不能当作完全等价的检索加速 |
| 2026 | [TeleRAG: Efficient Retrieval-Augmented Generation Inference with Lookahead Retrieval](https://proceedings.mlsys.org/paper_files/paper/2026/hash/7fd522b89ac21009b7bbe7560a9a5add-Abstract-Conference.html) | MLSys 2026 | 预测 Retrieval Data 并与 LLM Generation 重叠，配合 Cache-aware Scheduling 降低 RAG 推理关键路径。 |
| 2026 | [VectorLiteRAG: Latency-Aware and Fine-Grained Resource Partitioning for Efficient RAG](https://doi.org/10.1109/HPCA68181.2026.11408552) | HPCA 2026 | 联合分配 GPU HBM 给 LLM Runtime 与 GPU/CPU 向量索引，在 FAISS C++/Python 实现并评估 RAG 端到端 SLO 合规率；公开系统 Artifact。 |
| 2026 | [FlowMaker: From Tasks to Cost-Efficient Generative AI Workflow Deployments](https://arxiv.org/abs/2610.24861) | arXiv 2026 (preprint; submitted Oct 17) | 按 Task 共同优化 Agent Workflow Topology、各 Subtask 模型和在线 Deployment Configuration，使用 Constraint-guided Pruning 与 Cluster-aware 已部署模型复用压缩动态配置空间；对比 Murakkab 等系统作者报告在所测多模型工作流 **Goodput 最高 10.14× / Cost 最多下降 2.77×**（不同实验极值）。**WORKFLOW_AND_MODEL_ASSIGNMENT_CHANGES / ACCURACY_CONSTRAINT / NOT_SINGLE_MODEL_INFERENCE_GAIN / NOT_REPRODUCED**。（KEEP_STRICT） |

#### W4 Edge workflow and changed application state

Bound the work by its physical action, voice context, plan-cache or changed on-device prompt contract.

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [AgenticCache: Cache-Driven Asynchronous Planning for Embodied AI Agents](https://proceedings.mlsys.org/paper_files/paper/2026/hash/c66a9db149261435664284a20b6f1d42-Abstract-Conference.html) | MLSys 2026 | 利用 Embodied Agent 计划转换局部性缓存完整 Plan，并由后台异步 LLM 校验/刷新以减少逐步 LLM 调用；作者主要通过 Agent 模拟任务验证延迟，不是 KV Cache 算法。 |
| 2026 | [VLASH: Real-Time VLAs via Future-State-Aware Asynchronous Inference](https://arxiv.org/abs/2512.01031) | IROS 2026 (MIT Han Lab 公开列示；2025 arXiv preprint) | 异步 Robot Action 与 VLA Inference Overlap 导致 State Staleness：根据上一 Action Chunk 推演未来执行时刻机器人 State，消除预测与执行窗口错位，不依赖模型架构修改。作者在真实机器人交互任务报告相对同步推理最高 2.03× 速度、Reaction Latency 最多低 17.4× 并维持任务精度；[code](https://github.com/mit-han-lab/vlash)。**EMBODIED_VLA_ADJACENT / NOT_DATACENTER_LLM_SERVING / NOT_REPRODUCED**。（KEEP_ADJACENT） |
| 2026 | [Scalable Context Orchestration for Serving LLMs Over Voice (llmovoice)](https://doi.org/10.1145/3830418.3843860) | SOSP 2026 (official; [author preprint](https://arxiv.org/abs/2609.04288)) | 语音多轮调用的文本 History 遗漏 Speaking Rate/Noise/Loss 等 Paralinguistic State；llmovoice 按轮构造 **Bounded Voice Context** 并由 LLM 产出 Runtime Directives，协调响应风格和长会话成本。作者真实 Voice Workload 报告 Speaking-rate Error −52.4%、Packet-loss False Interruption 46.0→0.9%、模型使用成本 −79.2%；长会话 Per-turn Cost 最多下降 24.9×，在测评中保留最高 98.7% Quality。**PROMPT_AND_BEHAVIOR_CHANGING_MULTIMODAL_MIDDLEWARE / NOT_KERNEL_SPEEDUP / MULTI_METRIC_MAXIMA / NOT_REPRODUCED**。（KEEP_ADJACENT） |
| 2026 | [MobiInfer: Accelerating On-Device GUI Agents with Workload-Aware Inference](https://arxiv.org/abs/2611.08496) | arXiv 2026 preprint (**G0_DATE_NOTE: author/source page reports '11 Aug 2026' while 2611.* ID encodes Nov; exact initial month/day unresolved, not counted as proven November first submission**) | 面向结构化 Mobile GUI Agent，将 **Prompt Canonicalization/Prefix KV Reuse + Phase-specific LM Head Vocabulary + Schema-guided n-gram Speculation** 联合到 On-device MNN Runtime；对动作标签/坐标保护 Target-only Decode。作者在 **OnePlus13/OPPO Find X8/Redmi K50、MAI-UI-2B/GELab-Zero-4B、AndroidWorld(116 templates)/111 RealWorld Tasks、INT8 GPTQ** 与相同 MNN Baseline 比较，RealWorld 总体 E2E **118.32→50.83s (2.33×)**；**Vocabulary Pruning 与 Prompt Reordering 改变策略输出，原版 MNN 逐步一致率降至98.1%（组合），必须以 Task Success/Action Quality 检查；非云端 Token Serving Goodput**。**REAL_PHONE / QUALITY_CONTRACT / AUTHOR_REPORTED / NOT_REPRODUCED**。（KEEP_PREPRINT_EVIDENCED; REAL_PHONE, QUALITY_CHECKED, NOT_REPRODUCED） |
