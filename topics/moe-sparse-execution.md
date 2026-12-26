# MoE & Sparse Execution

[← Topics](README.md) · [← Home](../README.md)

[固定平台实验](#固定平台实验) · [同题对照](#同题对照) · [问题速查](#问题速查) · [上游](#open-source-ecosystem) · [企业实践](#industry-practice--engineering-developments)

## Overview & principles

A routed MoE layer can be read as **router → physical expert assignment → token dispatch → local expert GEMMs → weighted combine**. The shared-expert path, if the model has one, has its own work and may overlap or fuse with the routed path. Keep four questions separate:

| Question | What changes | First signal to measure |
|---|---|---|
| Which expert should a token use? | The router selects logical experts and weights. Substituting a different expert, dropping a route or changing the router is a model/quality decision, even if the expert weights are unchanged. | Logical top-k agreement, routing weights and task quality. |
| Which replica should execute a selected expert? | Expert placement and EPLB change the physical rank/slot map. Copying the same expert preserves logical routing, but changes memory use, traffic and potentially numerics through changed execution order. | Per-layer physical and logical load, peak rank vs median, relocation bytes and version-commit stall. |
| How do the activations reach the expert and return? | EP can use all-gather/reduce-scatter, all-to-all or an integrated fused path. The receiver groups rows for compute; returning expert contributions must restore token order and apply routing weights exactly once, not necessarily inside the combine operator. | Actual operator, padding, rank-local and remote bytes, dispatch-ready and combine-drained timestamps. |
| Can experts be resident when needed? | Whole-expert offload moves weights between host and device; this is not KV offload or token dispatch. Prediction and prefetch change how much of the miss is exposed. | Weight miss bytes, ready-before-use wait, device slots and reserved HBM. |

**Why equal batch size is not an equal MoE benchmark.** With top-2 routing over four experts, 32 real tokens make 64 routed rows. If a hypothetical kernel rounds each active expert to 16 rows, distributions `[16,16,16,16]` and `[31,31,1,1]` produce 64 and 96 scheduled rows. Neither count tells you how many bytes cross ranks: that depends on expert placement and transport packing. Measure logical assignments, real/padded rows, and fabric bytes separately.

Sparse attention has a different contract: it chooses **history positions**, not FFN experts. Index selection, gather/tiling, sparse execution and output-quality changes are distinct. Use the [Kernel map](attention-fusion-map.md) for how the operator runs and [KV Cache](kv-cache-memory.md) for where the selected state resides.

### Diagnose a slow MoE layer

同样是「某个 rank 慢」，可能是它收到的有效行最多，也可能只是它最先到达 collective、等别人最久。先在同一层、同一 decode step 对齐各 rank 的时间线，再选下面的一条做实验。这里的“行”是一条 token→expert 分配，不等于用户 token、链路报文或 GEMM 的对齐行。

| Trace 上的症状 | 可区分的原因；最小对照 | 去哪里找相关工作 |
|---|---|---|
| 有的 rank 最晚完成 FFN；平均路由看似均匀 | 分层还原逻辑 expert → 物理 slot → rank 的有效行数。固定 top-k 与权重，重放原映射和一个静态重排；若尾部转移到别的 rank，再考察复制/迁移。若两层的热点 rank 对调，把两层加总会制造「均衡」。 | [副本预算](#replica-budget-and-hardware-aware-placement) · [动态迁移](#fast-demand-changes-and-live-relocation) |
| 各 rank 的有效行相近，dispatch 或 combine 仍有长尾 | 重建源 rank × 目的 rank 的行数矩阵；再看每条链路的实发字节、最晚发送方、接收完成和可消费时间。固定矩阵换 transport 区分带宽与打包成本；固定传输比较先到 tile 是否真能启动 GEMM。 | [拓扑/拷贝](#transport-topology-copies-and-buffer-layout) · [就绪与重叠](#readiness-overlapping-communication-and-tile-scheduling) |
| 通信不慢，但 decode 的 routed FFN 占时随 batch 大幅波动 | 同样的有效行可集中在少量专家，也可散成许多小 M。逐专家记 M、对齐后的行数、所选 grouped GEMM 和 shared expert 时间；先用已驻留权重与捕获的行分布做本地 replay，再测同一负载的 step。 | [按负载选 grouped GEMM](#grouped-gemm-shape-and-weight-streaming) · [算子专题](kernels-compilers.md) |
| 热专家已均衡，TTFT 却随并发突增 | 区分 expert miss 暴露的等待与副本挤走 KV 后的排队、驱逐、重算；固定 HBM 总额，依次比全驻留、固定 offload、弹性分区，并给出各方案可用 KV 块数。 | [按需取专家](#cache-and-fetch-the-selected-expert-before-use) · [专家与 KV 竞争 HBM](#give-expert-hbm-back-to-kv-and-recurrent-state) |
| 传输和 FFN 都变快，但模型输出、长度或任务分数变了 | 分开查逻辑 top-k、路由权重、选中专家内的通道与 weight format；同权重的物理副本不是用另一专家替代。固定输出长度测系统，另用自然停止测完成时间和质量。 | [改路由](#routing-changes-to-trade-quality-for-less-work) · [改表示或替换专家](#reduce-bytes-with-compression-or-change-the-executed-expert) · [条件计算](#sparse-attention--conditional-compute-28) |

**一个可以手算的反例。** 两个 rank 各产生 4 个 token，top-1，E0 在 rank 0、E1 在 rank 1。按「源 rank × 目的专家」记行数，`[[4,0],[2,2]]` 与 `[[2,2],[4,0]]` 都给 E0/E1 分配了 6/2 行，慢专家、逻辑直方图甚至每个 rank 的 GEMM shape 都一样；但非对角线之和分别是 2 和 6。对按目的地发送的无填充 top-1 实现，第二组在 dispatch 中要跨 rank 发送三倍的有效向量；若实际用 AllGather、固定容量缓冲或带 padding，**线上字节不必三倍**。直方图定位不了链路，反过来高 GB/s 也证明不了请求在等这条链路。

## Open-source ecosystem

### 固定平台实验

[固定实验平台](README.md#固定实验平台) · vLLM `v0.32.0` + vLLM-Ascend `v0.32.0rc1`

**慢在专家分布，还是当前通信路径的开销？** 先核[A2 和 A3 策略映射](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/device/hardware_profile.py#L295-L326)与[入口优先级](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ascend_forward_context.py#L419-L453)，记录实际 EP 组、LoRA、专家数、token 数、容量与选中方法。标准 A2 且启用多 rank EP、无 LoRA 时，[A2 选择器](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ascend_forward_context.py#L312-L330)要求 `ep_world_size >= 16`、`num_experts // ep_world_size <= 24`，并且 token 数未给出或不超容量，才选普通 MC2。这里的 `ep_world_size` 按跨 DP 的 world size 整除 PP 得出。

**判读**　A2 常规 EP2 应先分析 ALLGATHER。保持专家权重、top-k、有效 token 数和拓扑固定，以均匀与热点路由回放比较各 rank 工作量、填充、分组 GEMM 与最晚完成时间。LoRA 与 EP 的优先分支、A3 的融合分支需另列。没有实测跨路径对照时，不能宣称另一种通信更快。

**边界示例**　固定 EP16、384 个专家、容量 256。MRv1 [先按执行模式对齐](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v1/model_runner.py#L3697-L3723)，[正常跨 DP 同步](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v1/model_runner.py#L876-L892)取最大值，不是求和或只看本地有效 token。DP2 的两个 rank 同步前输入从 `[192,256]` 变为 `[192,264]`，即使首个 rank 的输入没变，A2 也从 MC2 切到 ALLGATHER；若仍为 256 但有 400 个专家，每卡 25 个也不走 MC2。满足[跳过同步条件](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/utils.py#L1332-L1389)的 KV 消费端不套用此例。另查[MRv2 专家负载均衡限制](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/user_guide/feature_guide/expert_parallelism_load_balancer.md#L236-L249)，尤其是权重卸载互斥。

### 上游与跨平台资料

以下项目、PR、版本矩阵及 main 源码各有自己的适用范围。实验以本页上方的固定组合为准。

| Implementation | First-party reading path | Gate or pitfall to record |
|---|---|---|
| vLLM EP | [Deployment and backend matrix](https://github.com/vllm-project/vllm/blob/a4050053a9d21a1cc4f53c57da65ed018fb0e600/docs/serving/expert_parallel_deployment.md#backend-selection-guide) · [DeepEP V2 communicator](https://github.com/vllm-project/vllm/blob/a4050053a9d21a1cc4f53c57da65ed018fb0e600/vllm/distributed/device_communicators/all2all.py#L1226-L1293) · [prepare/finalize](https://github.com/vllm-project/vllm/blob/a4050053a9d21a1cc4f53c57da65ed018fb0e600/vllm/model_executor/layers/fused_moe/prepare_finalize/deepep_v2.py#L166-L229) | Record transport and fused MoE backend separately; a megakernel can own dispatch/combine itself. The V2 wrapper buckets receive capacity and retains a handle per microbatch; enabling CPU count synchronization is incompatible with capture. Check the requirements of the installed DeepEP release as well as the integrator. |
| vLLM EPLB | [Load aggregation and rearrangement](https://github.com/vllm-project/vllm/blob/a4050053a9d21a1cc4f53c57da65ed018fb0e600/vllm/distributed/eplb/eplb_state.py#L1046-L1114) · [EPLB deployment notes](https://github.com/vllm-project/vllm/blob/a4050053a9d21a1cc4f53c57da65ed018fb0e600/docs/serving/expert_parallel_deployment.md#expert-parallel-load-balancer-eplb) | This path converts physical counters back to logical-expert load and aggregates across ranks. Move weights and publish a compatible map before executing it; router outputs are not rewritten by the load aggregation. Replica slots consume memory that could otherwise hold KV. |
| vLLM-Ascend / CANN | [SoC policy](https://github.com/vllm-project/vllm-ascend/blob/65278fbc5d0254edca06301638577800bd054eef/vllm_ascend/device/hardware_profile.py#L434-L488) · [communication selection](https://github.com/vllm-project/vllm-ascend/blob/65278fbc5d0254edca06301638577800bd054eef/vllm_ascend/ascend_forward_context.py#L366-L516) · [MC2 dispatch metadata](https://github.com/vllm-project/vllm-ascend/blob/65278fbc5d0254edca06301638577800bd054eef/vllm_ascend/ops/fused_moe/token_dispatcher.py#L254-L288) · [CANN dispatch ABI](https://gitcode.com/cann/ops-transformer/blob/2fb644d4a0417c15995a9c09f71888f2604cfd00/mc2/moe_distribute_dispatch/README.md) | On the pinned upstream snapshot, the router path can select AllGather, AllToAll, MC2 or Fused MC2. Staged MC2 passes dispatch-produced expert counts/scales and combine metadata downstream. Fused support depends on model, SoC, precision, actual operator build and graph shape, not a flag alone. |
| Ascend EPLB and offload | [EPLB policy, static placement and communicator](https://github.com/vllm-project/vllm-ascend/blob/65278fbc5d0254edca06301638577800bd054eef/docs/source/user_guide/feature_guide/expert_parallelism_load_balancer.md) · [offload and DSpark pool gates](https://github.com/vllm-project/vllm-ascend/blob/65278fbc5d0254edca06301638577800bd054eef/docs/source/user_guide/configuration/additional_config.md#expert_offload_config) · [graph eligibility](https://github.com/vllm-project/vllm-ascend/blob/65278fbc5d0254edca06301638577800bd054eef/vllm_ascend/distributed/expert_transfer/expert_offload_manager.py#L550-L602) | A2 has zero redundant experts in this guide. HIXL auto-selection requires compatible bindings on all EPLB ranks; startup may choose Gloo CPU staging, but does not silently fall back after a live HIXL failure. Single-device offload is a separate 950/MR V2 path without EP; normal routing stays native unless the optional **lossy** DSpark expert pool is enabled, with its own graph restrictions. |
| SGLang | [DeepEP mode selection](https://github.com/sgl-project/sglang/blob/17f75650225b8be206dac66ca6f628fb5ba25f7a/python/sglang/srt/layers/moe/token_dispatcher/deepep.py#L1325-L1333) · [low-latency dispatch completion](https://github.com/sgl-project/sglang/blob/17f75650225b8be206dac66ca6f628fb5ba25f7a/python/sglang/srt/layers/moe/token_dispatcher/deepep.py#L951-L1009) | The dispatcher resolves the mode from the actual batch's extend state, not simply from a deployment's name. A dispatched buffer is not ready for GEMM until its receive hook or stream wait has run. |

**后续上游快照只说明融合演进。** 实验平台的 A2 门槛见[固定平台实验](#固定平台实验)。In the [current A2 selector](https://github.com/vllm-project/vllm-ascend/blob/8eb7f08fd0f6fa915fdef75e9eb987a7184473fd/vllm_ascend/ascend_forward_context.py#L366-L391), `FUSED_MC2` can win before the ordinary MC2 gates, but it is **not an operator name**. [User mode 1](https://github.com/vllm-project/vllm-ascend/blob/8eb7f08fd0f6fa915fdef75e9eb987a7184473fd/vllm_ascend/ascend_config.py#L923-L940) requests the plugin’s `dispatch_ffn_combine` (EP ≤ 32 here); modes 2/3 request CANN MegaMoe, with the shared expert separate/fused when supported. [At execution](https://github.com/vllm-project/vllm-ascend/blob/8eb7f08fd0f6fa915fdef75e9eb987a7184473fd/vllm_ascend/ops/fused_moe/moe_comm_method.py#L735-L765), the former needs both weight scale-bias tensors and uses a fixed output capacity of 65,536; the latter uses its own symmetric buffer. These main-branch paths do not establish support in the pinned release candidate. The [950DT V4.1 P/D recipe](https://github.com/vllm-project/vllm-ascend/blob/65278fbc5d0254edca06301638577800bd054eef/docs/source/tutorials/models/DeepSeek-V4.1-Flash.md#L409-L446) uses a different model/precision and moves placement on the P side in its example. Do not copy those settings across SoCs or infer that decoding always runs the same route.

**为什么 `dispatch` 和 `combine` 两段计时不一定覆盖通信？** Ascend 的 [AllGather prepare/finalize](https://github.com/vllm-project/vllm-ascend/blob/65278fbc5d0254edca06301638577800bd054eef/vllm_ascend/ops/fused_moe/prepare_finalize.py#L491-L536) 根据 sequence-parallel 配置走不同路径；[本地 token dispatcher](https://github.com/vllm-project/vllm-ascend/blob/65278fbc5d0254edca06301638577800bd054eef/vllm_ascend/ops/fused_moe/token_dispatcher.py#L431-L483) 用 `expert_map` 掩掉非本地专家，生成打包行和逆排列，随后 unpermute；[finalize](https://github.com/vllm-project/vllm-ascend/blob/65278fbc5d0254edca06301638577800bd054eef/vllm_ascend/ops/fused_moe/prepare_finalize.py#L656-L707) 再按分组与配置归约。只量本地排列，就可能把真正的 collective 漏在区间外。跨后端移植还要查谁乘路由权重：[DeepEP expanded API](https://github.com/deepseek-ai/DeepEP/blob/091d508330867de3e77c00c2c1afda14bb6e1219/README.md#L290) 让 expert 侧先乘、combine 只求和。对标准输出加权的 top-2，令输出 2、6，权重 0.75、0.25，参考答案是 3；漏乘得到 8，乘两次是 1.5。在昇腾 950 的 shared-expert MegaMoe 中，两支输出在算子内相加，不能在相加后给整体乘 routed scale。新[实现](https://github.com/vllm-project/vllm-ascend/blob/3652fc5f682b5fe81124f8c2e347a1be16bf2f07/vllm_ascend/ops/fused_moe/fused_moe.py#L423-L453)由支持该参数的 gate 乘一次，退出融合时恢复原系数；也只在[不消费 runner-padding mask 的 A5 路径](https://github.com/vllm-project/vllm-ascend/blob/3652fc5f682b5fe81124f8c2e347a1be16bf2f07/vllm_ascend/ops/fused_moe/prepare_finalize.py#L270-L286)省掉掩码加工。[8×950DT、W4A4、EP8 的作者 trace](https://github.com/vllm-project/vllm-ascend/pull/24499)每个 102 ms decode 步少了 149 µs device work（0.146%），未分辨出端到端加速。

### 热点能否解释慢层？先做受控路由，再恢复真实分布

**两卡都收到 64 份分配，真实路由也可能是 64∶0。** [SAGE 分布式并行 · P5](https://workbench.sage.org.ai/#/topics/distributed-parallel-optimization?view=analysis&problem=p5&card=pr-sglang-47574) 对应的 [SGLang 双 910C 微测原始计数](https://github.com/AkiYangDev/sglang/blob/b091064f791ab77afd47b9ffb2e8f49b58dd4c67/eplb-micro-20261031/deepep_counts.json)里，每卡预留 8 行、4 行有效，top-8。两种构造下 DeepEP 接收计数都是 64∶64；从发送端剔除 padding、按目的 rank 汇总，均衡组是 32∶32，偏斜组却是 64∶0。把有效行降到零，接收计数仍是 64∶64。[NPU DeepEP 的默认统计路径](https://github.com/sgl-project/sglang/blob/9f4ee2cc165b2072890fac5c90afa2a4550fefce/python/sglang/srt/eplb/expert_distribution.py#L413-L418)改用屏蔽后的 TopK ID，是为了让 EPLB 看清有效分配，不代表实际搬运也变少。此处图回放的是计数器，dispatch/combine 走 eager；诊断慢层还要对照物理接收量和最后完成的 rank。

[Ascend #25777](https://github.com/vllm-project/vllm-ascend/pull/25777) 的 `enable_force_eplb` 在[普通 routed-expert 路径](https://github.com/vllm-project/vllm-ascend/blob/86e5d7adc9ba54365cc85911362d20ca76275571/vllm_ascend/ops/fused_moe/routed_experts.py#L567-L583)替换的是 expert ID，不是重新训练路由，也不执行副本优化。[目标比值](https://github.com/vllm-project/vllm-ascend/blob/86e5d7adc9ba54365cc85911362d20ca76275571/docs/source/user_guide/feature_guide/expert_parallelism_load_balancer.md#L256-L280)是同层同一步接收分配数的峰值除以全 EP 组均值，零负载 rank 也计入。目标大于 1 时要求固定线性放置，关闭 EPLB 和混合放置；每个 token 不能重复选择同一专家，故上界为 `EP × min(top_k, 每卡专家数) / top_k`。

**同样 8 个 token、16 条分配，目标 1.5，实际可能是 2。** 对 EP4、16 个专家、top-2、各源独立构造且无 padding 的例子，[生成器](https://github.com/vllm-project/vllm-ascend/blob/86e5d7adc9ba54365cc85911362d20ca76275571/vllm_ascend/ops/fused_moe/force_eplb.py#L122-L143)在每个源 rank 分别取 `round(本地行数 × 1.5 / 4)` 给 rank 0，再轮转余下的行。按这段整数运算可得到：

| 各源 token 数 | 各源分给热点的行数 | 四个目的 rank 收到的行数 | 实际峰均比 |
|---|---|---|---|
| 2、2、2、2 | 2、2、2、2 | 8、3、3、2 | 8 / 4 = 2 |
| 1、3、1、3 | 1、2、1、2 | 6、4、3、3 | 6 / 4 = 1.5 |

这是构造例，不是设备测速。对照[上游单测](https://github.com/vllm-project/vllm-ascend/blob/86e5d7adc9ba54365cc85911362d20ca76275571/tests/ut/ops/test_force_eplb.py#L75-L104)；[AllGather 共享列表](https://github.com/vllm-project/vllm-ascend/blob/86e5d7adc9ba54365cc85911362d20ca76275571/vllm_ascend/ops/fused_moe/force_eplb.py#L43-L58)在有偏斜时统一合成路由，不能把每个 rank 看到的列表再累加。固定源分布、backend 和图档位，从均匀扫到偏斜，按掩码后的实际行数画出最慢 rank 时间；再回放真实路由。若同一峰均比下差距仍大，追查逐专家 M 和源到目的的链路分布。若有成员根本没进入同一步，先查 [MoE draft 的 DP 同步](runtime-scheduling.md#source-lab-follow-a-batch-not-just-the-token-budget)，此时均衡不能恢复进度。

**各专家行数相同，LoRA 也可能把算力摊薄。** 给每个专家 32 行，若四种适配器各占 8 行，16 行对齐的四个非空桶共需 64 行；集中到一种适配器只需 32 行。vLLM 的 [Punica 非调优分支](https://github.com/vllm-project/vllm/blob/562b8b37a009ec6062cb0de38ff5856af980c5cd/vllm/lora/punica_wrapper/punica_gpu.py#L604-L636)超过 [256 token](https://github.com/vllm-project/vllm/blob/562b8b37a009ec6062cb0de38ff5856af980c5cd/vllm/lora/ops/triton_ops/utils.py#L323-L336) 时，用 [`2 × M × top_k // (专家维度 × max_loras)`](https://github.com/vllm-project/vllm/blob/562b8b37a009ec6062cb0de38ff5856af980c5cd/vllm/lora/layers/utils.py#L118-L142)向上取二次幂并限制在 16–64，估计 `BLOCK_SIZE_M`。这是按配置估算，不是实时统计；把 `max_loras` 和实际活跃适配器分开扫。[#73980](https://github.com/vllm-project/vllm/pull/73980) 的 GB200、BF16、CUDA Graph 下，GLM-5 TP8、rank 64、4 LoRA、M=1024 的每层 LoRA 时间从 3955 降至 1054 µs；包含 align、w13、w2 和其他 kernel 改动，不是整层 MoE 或纯分桶消融。

**若模型在第一次路由前就装不下，先算物理存储。** 在 [SGLang arch22 的 fused MegaMoE](https://github.com/sgl-project/sglang/blob/68aa558e6e57f93a3cc73d1332d3cee48f73d28f/python/sglang/srt/hardware_backend/npu/moe/mega_moe.py#L96-L145) 中，连续的单专家视图仍可能共享整叠权重的底层存储，按基底描述符转 FRACTAL_NZ 会为每个专家放大分配。修复先复制到独立二维张量，转 NZ 后由专家列表持有并释放旧堆叠；arch35 和非融合路径不套用。[W4A8 测例](https://github.com/sgl-project/sglang/blob/68aa558e6e57f93a3cc73d1332d3cee48f73d28f/test/registered/unit/npu/quantization/test_npu_moe_methods_w4.py#L173-L213)同时检查物理字节和转回 ND 的内容；[#57021](https://github.com/sgl-project/sglang/pull/57021) 提交时作者尚未跑 NPU。分别记录装载峰值、稳态持有量与剩余 KV 页，不能由张量逻辑形状推算后两项。

**三个上游变更，分别解决三个不同的问题：**

- **稳态 decode shape 不是最大输入。** [vLLM-Ascend #23903](https://github.com/vllm-project/vllm-ascend/pull/23903) 把 decode 节点的 MegaMoE 对称缓冲区上界改为 scheduler token budget：启动 profile、本地重算/回退 prefill 可能比通常的 decode batch 大。该缓冲区要求 EP ranks 一致且权重布局专用，不是超额就能逐步切回普通 MC2；修复初始化失败不是吞吐提升。
- **“A2 支持融合”有型号、精度和算子版本。** [#24640](https://github.com/vllm-project/vllm-ascend/pull/24640) 在已安装配套算子的 910B3 上验证 routed W4A8 + shared W8A8 的融合，P/D 分机，测试输出长度为 1。这组测试不能推出固定平台在 910B2 上有相同分支或长输出加速。
- **专家权重可迁移，不等于原始 tensor 仍活着。** [#25594](https://github.com/vllm-project/vllm-ascend/pull/25594) 修复 950 W4A4 MXFP4 与动态 EPLB 的交界：融合后原 batched 权重已释放，迁移须登记实际的逐专家权重、E8M0 scales 和重建接收布局的 NZ 参数。这是兼容性证据，不是「开启 EPLB 提速」；移植时应先验证迁移后同一逻辑专家的输出，再看负载均衡。

## 组织资源 · 公开 MOD

[Weight Layout Research](https://github.com/vLLM-HUST/vllm-hust-weight-layout-research/tree/28e7e3e09053b3b1d5c5b8daf5d33a65bfb5f811) 保留了 Qwen3.5 双卡 TP2 与 TP2+EP2 的放置对照。固定路由后，分别查每卡常驻权重、专家分布、通信和最慢 rank。[Activation Sparsity](https://github.com/vLLM-HUST/vllm-hust-activation-sparsity/tree/7354d757dc455f2fa31dd2c030e9b6b74e26a984) 仅作历史方法对照，TEAL / LaRoSA 改变激活通道，不能据此判断专家负载均衡或服务收益。

- [LatchMoE](https://vllm-hust.sage.org.ai/plugins.html#latchmoe)：专家权重卸载及换入换出，功能发行范围为 Ascend TP1 PIECEWISE；历史 TP4 对照出现大幅吞吐回退，不能仅凭占用降低判断可用吞吐。
- [Colonels MoE 910B](https://vllm-hust.sage.org.ai/plugins.html#colonels-moe)：按专家行数、维度与临时缓冲区选择有界流水、分段累加或全量写回；CPU 参考数值对照通过，R11 缺少逐专家钩子，NPU 未验证。

## Industry practice & engineering developments

- **DeepSeek token transport.** [DeepEP V2.6](https://github.com/deepseek-ai/DeepEP/blob/091d508330867de3e77c00c2c1afda14bb6e1219/README.md) is CUDA/NCCL GIN; [DeepEP-Ascend 1.1](https://github.com/deepseek-ai/DeepEP-Ascend/blob/f5ea3045ba7f5c181b10f804f1eabd572db7b431/README.md) exposes a similar buffer API, not the same fabric or binaries. The Ascend release uses HCOMM/UBMEM/URMA and DeepJIT, with report measurements on **950DT, CANN 9.2.0, external Clos**, 16,384 tokens/rank capacity, H7168, top-6, FP8 dispatch/BF16 combine. Timings include issue and drain but exclude final epilogues. Its [GB/s counter](https://github.com/deepseek-ai/DeepEP-Ascend/blob/f5ea3045ba7f5c181b10f804f1eabd572db7b431/tests/ep/test_ep.py#L412-L430) counts logical received bytes **including local tokens**. In contrast, the [DeepGEMM-Ascend MegaMoE harness](https://github.com/deepseek-ai/DeepGEMM-Ascend/blob/fd5d22d85e17d6b47bab5587a53cde4a7c3c7cf7/tests/test_mega_moe.py#L295-L325) counts only remote FP8 pulls + BF16 pushes, excludes scales/metadata, and divides mean bytes per rank by the **slowest rank’s entire fused-kernel time**. Neither number is a link counter or decode latency; they are not interchangeable even at the same EP width.
- **DeepSeek local FFN and migration.** [MegaMoE/Mega Gate operator source](https://github.com/deepseek-ai/DeepGEMM-Ascend/tree/fd5d22d85e17d6b47bab5587a53cde4a7c3c7cf7/deep_gemm/include/deep_gemm) is separate from [DeepInfer expert shuffle](https://github.com/deepseek-ai/DeepInfer/blob/f894829c56c72ac9cfc5ecae95fbe3583c9b0e60/deepinfer/model_executor/eplb/shuffle.py#L115-L164). The latter publishes a layer's mirrored **weights**, synchronizes, overlaps remote reads with local copies and waits before populating extra slots; this does not establish any speed for per-step **token** traffic. The [public deployment Q&A](https://github.com/deepseek-ai/DeepInfer/blob/f894829c56c72ac9cfc5ecae95fbe3583c9b0e60/doc/inference_deployment_qa.md) describes a larger serving design than the public offline execution path. [Ascend stack map](../organizations/DeepSeek.md#ascend-full-stack-refresh-2026-11-26--28).
- **MiniMax M4：为什么不把 EP 一直加宽？** [技术报告 §3.3.3、图 12](https://github.com/MiniMax-AI/MiniMax-M4/blob/d9eb072eccf724f68ad96c53d0a57cd887d4843c/docs/MiniMax_M4_Technical_Report.pdf#page=23) 的 AFD 把多个 attention rank 的小微批送给固定宽度 EP16 FFN 组，以增加每个专家收到的行数，而不迫使 attention 也扩大 batch。模型中 combine 先于 FFN 算力饱和；EP32 降低了交叉点的时间，却没有提高有用的单专家 token 上限。图 12 是归一化分析模型，不是 EP16/32 实机吞吐对照。可检验的预测是：只增加 FFN 侧聚合时，若 combine 等待上升而 step 不再缩短，就不应继续优化单个 GEMM。
- **同一份路由统计，不同生命周期。** [M4 §6.4.2、图 26](https://github.com/MiniMax-AI/MiniMax-M4/blob/d9eb072eccf724f68ad96c53d0a57cd887d4843c/docs/MiniMax_M4_Technical_Report.pdf#page=51) 中，训练用 minibatch 统计做跨节点权重与优化器状态重排，并在单层临时复制热点专家；下一轮 rollout 则在权重同步时部署常驻映射，轮内保持静态。报告的 rollout decode 吞吐 +18% 是联合设计对无 EPLB 基线，不是训练中的临时复制单独加速在线推理。[企业资料总览](../organizations/MiniMax.md#minimax-m4--modelsystemhardware-co-design-2026-12-04)。
- **Sparse attention.** Read the model's indexer and selected-history contract separately from the fused operator: [DeepSeek FlashMLA](https://github.com/deepseek-ai/FlashMLA/blob/98cea9223f942d0dac14e19a7151da860207d169/README.md) is a V4.1 operator/library artifact with its own KV ABI, not proof that an indexer or compressed-KV variant keeps the dense model's output.

<a id="a-measurement-recipe-for-unfamiliar-moe-bottlenecks"></a>

### From a layer trace to a serving claim

1. **先定位步骤。** 同时记录 step/layer、实际 TP/DP/EP/PP groups、prefill/decode/verify、有效 token 和 graph bucket、逻辑 top-k/权重、物理 slot map 的版本。取 rank 时间线上的 dispatch 完成 → 首个可计算分片 → 最后一个本地 FFN 分片 → combine 可消费；融合核无这些可见边界时，标为整体耗时，用分阶段实现做对照，不把异步提交时间当完成时间。
2. **再做一次可证伪的重放。** 以单机 910B2 为例，先检查版本、算子包与实际路由。若固定平台的 EP2 实际选中 ALLGATHER，就研究已选路径的流量、分组小 M 和负载偏斜。固定捕获的 `topk_ids/weights` 与专家权重，分别改变物理映射、通信实现或分块形状；多个因素变动的性能差只能归给组合方案。无副本支持时，用不增加副本的静态映射或离线重放验证 skew 假设，不声称动态复制有效。
3. **判断收益归属。** 比较相同模型、精度、热身、到达轨迹和输入/输出长度下的最慢层、完整 step、TTFT/ITL 分位数及满足固定阈值的 goodput。冻结 expert 或 KV 配额可以隔离机制；再放开总 HBM 预算内的 admission，看容量是否改变结论。[CRAFT §5.2](https://proceedings.mlsys.org/paper_files/paper/2026/file/3a7f9e485845dac27423375c934cb4db-Paper-Conference.pdf#page=8) 研究的是该给哪些层副本；[VAMP §VI-B 的 LMCache 回放](https://arxiv.org/html/2609.13537v1#S6.SS2) 则把专家页让给前缀：128 会话下从 vLLM 换成 VAMP-15，P99 TTFT 从 29.3 s 降至 4.01 s，60 分钟内完成的轮次占比却从约 95% 降至 72%。多轮任务中，逐 token 变慢会推迟下一轮；别只看已返回的首 token。

**从企业机制到实验假设。** [DeepSeek 部署 Q&A](https://github.com/deepseek-ai/DeepInfer/blob/f894829c56c72ac9cfc5ecae95fbe3583c9b0e60/doc/inference_deployment_qa.md#expert-parallel-load-balancing) 的 GPU 示例区分统计窗口与迁移周期：prefill 从 100 / 1,000 步起，decode 从 1,000 / 10,000 步起。可迁移的是问题，不是这两个默认值：热点持续多久，能否在漂移前收回移动权重和占用 KV 的代价？[vLLM #70343](https://github.com/vllm-project/vllm/pull/70343) 给出另一种反例：两个串行层的最忙 rank 相反，整体平衡但每层都在等。该 PR 修改的是 ROCm **同步** EPLB 的重排判定；其 MI355X 实测 balancedness 与 offline replay 估计吞吐不是同一证据。

**Related foundations:** [Kernel execution](kernels-compilers.md) · [Quantized representation](quantization-compression.md#foundations) · [Distributed topology](distributed-serving.md) · [Request-level scheduling](runtime-scheduling.md).

## Research directions (4)

按论文实际改变的对象归主类，按 trace 症状横向检索。改变 dispatch 的打包/到达顺序属于通信；移动相同专家副本属于 placement；让选中专家从主存变得可用属于 offload。若改变了计算本身，注明选中的是历史位置、FFN 通道、token 还是整层，并检查质量。

| Direction | Papers | What to work on |
|---|---:|---|
| [Expert Routing & Communication](#expert-routing--communication-25) | 25 | Token Dispatch、Expert Parallel 和计算通信重叠。 |
| [Placement, Balance & MoE Serving](#placement-balance--moe-serving-20) | 20 | 专家放置/复制/动态负载均衡与 MoE 服务容量。 |
| [Expert Offload & Heterogeneous Execution](#expert-offload--heterogeneous-execution-30) | 30 | 权重驻留、CPU/NPU/GPU Offload、Prefetch 与异构执行。 |
| [Sparse Attention & Conditional Compute](#sparse-attention--conditional-compute-28) | 28 | 稀疏 Attention、FFN/Neuron 剪枝及选择性计算。 |
| **Total** | **101** | |

## 同题对照

先固定路由重放，把最慢 rank 拆成等待 token、专家计算、回传和最终合并。再放开路由测质量。专家副本缓解负载偏斜，稀疏注意力削减历史读量，两者共享带宽预算，不能用同一个稀疏率概括。

**前沿问题 · 热点响应速度能不能快过路由漂移？** CRAFT 针对副本预算，AFORE 利用在途微批，vExpert 借主存。固定流量总量，只改变热点持续轮数和专家重合度。若搬完时热点已经消失，调度现有请求可能更合算。观察最慢 rank 时间和被挤出的 KV 容量。

**从上游到企业实现**

| [上游决策点（独立快照）](#上游与跨平台资料) | [企业公开证据与适用边界](#industry-practice--engineering-developments) |
|---|---|
| [vLLM](https://github.com/vllm-project/vllm/blob/a4050053a9d21a1cc4f53c57da65ed018fb0e600/vllm/model_executor/layers/fused_moe/prepare_finalize/deepep_v2.py#L166-L229)的准备与收尾 决定交换边界，[EPLB](https://github.com/vllm-project/vllm/blob/a4050053a9d21a1cc4f53c57da65ed018fb0e600/vllm/distributed/eplb/eplb_state.py#L1046-L1114)将物理副本计数聚合回逻辑专家。先判负载偏斜，再决定搬副本还是优化传输。 | [DeepEP-Ascend](https://github.com/deepseek-ai/DeepEP-Ascend/blob/f5ea3045ba7f5c181b10f804f1eabd572db7b431/tests/ep/test_ep.py#L412-L430)计数器 含本地 token，[MegaMoE](https://github.com/deepseek-ai/DeepGEMM-Ascend/blob/fd5d22d85e17d6b47bab5587a53cde4a7c3c7cf7/tests/test_mega_moe.py#L295-L325)测试 只算远端拉取和推送且排除尺度等元数据。统一远端有效字节和收尾时刻以后才能比较链路效率。 |

**重点问题** · 点击论文简称进入对应小组。中栏数字沿用作者实验，右栏的[验证范围](README.md#验证范围)针对[固定平台](#固定平台实验)，均为实验建议。

| 小问题与论文 | 已经验证到哪一步 | 结论边界与固定平台验证 |
|---|---|---|
| **交换变快和通信被遮住有什么区别？**<br>[UBEP](#传输拓扑与中间拷贝如何影响-dispatch) · [COMET](#专家何时可以先算回传何时真正完成) · [StreamEP](#专家何时可以先算回传何时真正完成) | UBEP 在 CM384、EP256 对 CANN EP，算子延迟 151→112 μs。COMET 在 8×H800 对 Tutel，单层（EP8、top-2、M=16384）遮蔽率 68.6%→86.5%，另一组 Megatron 整模型实验延迟平均低 31.8%。StreamEP 另测共享 RoCE 下的峰值窗口。 | 同一 token 分布分别量裸交换、可见等待和最终 epilogue。DeepEP-Ascend 的逻辑接收量含本地 token，不能拿来直接除网卡峰值。<br>**本版观测** · 先按真实通信方法分组，再对齐 dispatch、专家计算和 combine 的起止。若裸通信时间不变而最后一个消费者提前，优先检查重叠与等待。 |
| **专家小矩阵的瓶颈是形状还是权重供给？**<br>[Decoding the Skew](#如何应对分组矩阵偏斜和权重流量) · [Expert Streaming](#如何应对分组矩阵偏斜和权重流量) | Decoding the Skew 用 B200 路由回放对固定 bucket，看实际分组 GEMM。Expert Streaming 基于测试芯片的 RTL 周期模拟给出 1.22–2×。 | 一个能检验现有 GPU 上分桶浪费，一个探索硬件容量边界。先固定每专家 token 直方图再评估搬运。<br>**代理实验** · 回放相同的专家 token 直方图，只置换专家对应的 rank。若尾时显著变化，单看矩阵形状不足以解释，还要查局部性与链路。 |
| **热点值得常驻副本还是在线搬迁？**<br>[CRAFT](#如何给热点分副本并匹配物理拓扑) · [Director](#用预测还是在途路由决定下一次搬迁) · [vExpert](#负载已经倾斜时从哪里借权重和算力) | 八节点 R1/K2 上，CRAFT 的 CRA8 相对均匀 EPLB 按 TTFT 饱和拐点计算的稳定请求率平均为 1.15/1.12×，不是逐请求 SLO 计数。Director 对离线放置在 32 卡 H200 延迟低 48%。vExpert 在构造漂移、64×H100、B256 对无均衡 SGLang 吞吐高 28.4%，换成每卡多驻留一个专家的 EPLB 对照则高 20%。 | 看热点寿命内节省的最慢 rank 时间能否偿还复制和切换。分别对常驻冗余与无冗余，避免夸大在线策略。<br>**代理实验** · 从路由轨迹估计每个热点驻留期少等的总时间，与复制权重和切换映射的实测成本对照。没有迁移事件时只给可接受成本上限。 |
| **专家放 CPU 是搬权重还是搬激活？**<br>[Fiddler](#怎样按设备特性选择专家或子算子落点) · [KTransformers](#怎样按设备特性选择专家或子算子落点) | Fiddler 在单卡混合执行 Mixtral-8×7B，15 组单请求对 llama.cpp 平均 1.26×。换到双路 Xeon 8452Y、A100 和 DS-V3/V2.5、Qwen2 MoE 后，KTransformers 关闭 deferral 的 BF16 decode 对 Fiddler 为 2.42–4.09×；两个倍率不能相乘。 | 锁定实际执行专家集合、CPU 线程和 NUMA。延迟执行部分专家会改语义，应把质量和无跳过路径分开。<br>**额外条件** · 需独立 CPU 专家实现及 NUMA 绑定。逐次分开发往主机的激活、取回设备的权重和重叠后等待。仅卸载 KV 不能代替专家卸载。 |
| **超长 prefill 跳过多少块才回本？**<br>[MInference 1.0](#利用头模式或代理信号如何预选区域) · [XAttention](#如何以低代价筛块或筛-token-并真正跳算) | MInference 在 A100、Llama-3-8B 从 100K 的 1.8× 到 1M 的 10× prefill。XAttention 在 256K、stride 16/8 对 dense 的 attention 组件为 13.5/9.8×。 | 把选块开销、遗漏重要块的质量损失、非 attention 层加回。长度和计时边界都不同，组件峰值不决定 TTFT。<br>**代理实验** · 固定模型、序列和分块，先测 dense attention 占 TTFT 的份额。即使把该段完全消去，剩余时间仍超标时，单改选块无法达标。 |
| **逐步选历史会吃掉 decode 收益吗？**<br>[LServe](#解码如何复用选页结果并减少历史读量) · [LycheeDecode](#解码如何复用选页结果并减少历史读量) | LServe 在 A100、两款模型的 decode 吞吐对 vLLM 平均 1.5×。LycheeDecode 在 128K、B1、预算 4096 下对全注意力最高 2.7×，对 TidalDecode 为 1.73×。 | 同样预算下同时给 dense 与已有稀疏基线。增加刷新间隔后再看突发跨段引用能否找回。<br>**额外条件** · 需要同模型的 dense 与稀疏路径及可调的刷新周期。把刷新步、复用步和漏召回后的补读分别计时，检查最坏间隔。 |

### 问题速查

括号为论文数。每篇只在一个小问题下完整收录，跨问题对照沿用同一条目。

- **Expert Routing & Communication** · [传输拓扑与中间拷贝如何影响 dispatch？](#传输拓扑与中间拷贝如何影响-dispatch)（6） · [专家何时可以先算、回传何时真正完成？](#专家何时可以先算回传何时真正完成)（7） · [如何应对分组矩阵偏斜和权重流量？](#如何应对分组矩阵偏斜和权重流量)（3） · [改变激活和连接能省掉哪些通信？](#改变激活和连接能省掉哪些通信)（3） · [能否改变路由来换取容量或时延？](#能否改变路由来换取容量或时延)（6）
- **Placement, Balance & MoE Serving** · [如何给热点分副本并匹配物理拓扑？](#如何给热点分副本并匹配物理拓扑)（5） · [容量规划如何联合考虑计算与存储层？](#容量规划如何联合考虑计算与存储层)（2） · [用预测还是在途路由决定下一次搬迁？](#用预测还是在途路由决定下一次搬迁)（4） · [负载已经倾斜时从哪里借权重和算力？](#负载已经倾斜时从哪里借权重和算力)（5） · [能否通过重排请求避免移动专家？](#能否通过重排请求避免移动专家)（3） · [如何在线调整专家并行组成员？](#如何在线调整专家并行组成员)（1）
- **Expert Offload & Heterogeneous Execution** · [怎样预判下一批所需专家？](#怎样预判下一批所需专家)（5） · [缺失专家怎样分批搬入并避免阻塞？](#缺失专家怎样分批搬入并避免阻塞)（6） · [怎样按设备特性选择专家或子算子落点？](#怎样按设备特性选择专家或子算子落点)（4） · [如何跨批或跨阶段重叠 CPU 与 GPU 工作？](#如何跨批或跨阶段重叠-cpu-与-gpu-工作)（5） · [如何从常驻专家中让出 KV 与循环状态空间？](#如何从常驻专家中让出-kv-与循环状态空间)（3） · [专家压缩与替代执行各自损失什么？](#专家压缩与替代执行各自损失什么)（7）
- **Sparse Attention & Conditional Compute** · [利用头模式或代理信号如何预选区域？](#利用头模式或代理信号如何预选区域)（4） · [如何以低代价筛块或筛 token 并真正跳算？](#如何以低代价筛块或筛-token-并真正跳算)（4） · [解码如何复用选页结果并减少历史读量？](#解码如何复用选页结果并减少历史读量)（7） · [不读全部 value 如何估计输出？](#不读全部-value-如何估计输出)（2） · [主机 KV 如何赶上稀疏 attention？](#主机-kv-如何赶上稀疏-attention)（2） · [FFN 的零值和低贡献通道能否转成批级跳算？](#ffn-的零值和低贡献通道能否转成批级跳算)（5） · [专家权重如何在推理前压缩？](#专家权重如何在推理前压缩)（1） · [跳过层以后如何维护服务状态？](#跳过层以后如何维护服务状态)（1） · [哪些 token 不再需要进入高层？](#哪些-token-不再需要进入高层)（2）

<a name="papers-91"></a>

## Papers (103)

Entries marked **[full-text pending]** identify the remaining evidence gap. Keep kernel benchmarks, hardware simulations and online serving results separate.

<a name="expert-routing--communication-22"></a>

### Expert Routing & Communication (25)

先复放同一批 token 的逻辑 top-k，再比较三件事：到各 rank 的字节量变了吗，最晚一批何时可计算，还是专家收到相同 token 后 grouped GEMM 变快了？前两项分别指向传输路径与等待，第三项指向本地执行。若路由或传输数值已变，就另做质量与同负载服务对照：BrownoutServe 是 SLO 触发替换为蒸馏专家，不是把原专家迁到空闲卡。

Use the [seven-question full-text format](../CURATION.md#seven-question-full-text-review) for reviewed entries.

#### Transport topology, copies and buffer layout

##### 传输拓扑与中间拷贝如何影响 dispatch？

**同题辨析** · DeepSpeed-MoE 与 MoEntwine 改拓扑，SwiftEP 减少缓冲拷贝，UBEP 缩短就绪通知。用同一路由矩阵区分减少跨机量与降低每字节代价。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2022 | [DeepSpeed-MoE: Advancing Mixture-of-Experts Inference and Training to Power Next-Generation AI Scale](https://proceedings.mlr.press/v162/rajbhandari22a.html) | ICML 2022 | **[problem]** 低激活参数没有消除超大 MoE 的权重驻留和跨 rank 通信成本。<br>**[gap]** 直接把 dense 推理的并行方案套到专家，会让小 token batch 付出高昂的跨节点通信和调度成本。<br>**[approach]** 将 expert 与 tensor 并行协同，分层执行 all-to-all，并融合路由相关操作；同文另提出 PR-MoE 和 MoS，不能算作原权重的系统消融。<br>**[evidence]** [ICML 图 7](https://proceedings.mlr.press/v162/rajbhandari22a/rajbhandari22a.pdf#page=8) 固定 256 张 GPU，对同规模、也支持 TP/EP 的 PyTorch-MoE：1T 和 2T 的推理加速分别为 7.2×、7.3×，图中吞吐按每卡计。<br>**[takeaway]** 这是早期 PyTorch 基线而非现代 vLLM；同一 MoE 系统对照和压缩模型对 dense 的对照要分开。 |
| 2026 | [MoEntwine: Unleashing the Potential of Wafer-scale Chips for Large-scale Expert Parallel Inference](https://2026.hpca-conf.org/details/hpca-2026-main-conference/25/MoEntwine-Unleashing-the-Potential-of-Wafer-scale-Chips-for-Large-scale-Expert-Paral) | HPCA 2026 | **[problem]** 晶圆级 mesh 上同时跑 TP all-reduce 与 EP all-to-all 时，平铺映射会让激活在少数链路挤压。<br>**[gap]** 把 B200 节点式分层通信直接映射到 mesh，不能利用链路几何，两种 collective 也可能争同一条路。<br>**[approach]** ER-Mapping 以相互穿插的 ring 放置专家并组织 TP/EP 流量，再以网络感知的负载平衡处理 rank 偏斜。<br>**[evidence]** 以 B200 vLLM 轨迹和 FlashInfer 算子数据校准 ASTRA-sim，均衡路由下对 Qwen3 的不同 TP 设置，图 13c 的 ER-Mapping 通信对照最大改善 46%（[§V，图 13](https://arxiv.org/html/2510.25258#S5)）。<br>**[takeaway]** 这些是基于实测轨迹的拓扑模拟，不是量产晶圆在线吞吐；均衡路由实验与含倾斜实验分开。 |
| 2026 | [SwiftEP: Accelerating MoE Inference with Buffer Fusion and TMA Offloading](https://www.usenix.org/conference/nsdi26/presentation/li-xingyi) | NSDI 2026 | **[problem]** MoE prefill 的跨节点和机内搬运可能消耗大量 SM，压缩留给 FFN 的算力。<br>**[gap]** DeepEP 在作者所测路径跨暂存区反复复制，机内 NVLink 搬运也会长期占着通信 SM。<br>**[approach]** SwiftEP 融合 RDMA/NVLink 缓冲以直达目标位置，用 TMA 做机内 multicast/reduce，再重排 RDMA 队列与元数据。<br>**[evidence]** DeepSeek-R1、EP16/attention DP16、SGLang TBO、FP8 dispatch，在 batch 32、平均输入 1024/输出 1 的 ShareGPT 测试中，比 DeepEP 每 GPU 多处理 21.2% 输入 token/s（[NSDI §8](https://www.usenix.org/system/files/nsdi26-li-xingyi.pdf#page=12)）。<br>**[takeaway]** 输出只有一个 token，因此这是 prefill 容量对照，不是稳态解码或同负载 TTFT 的直接测量。 |
| 2026 | [UBEP: Re-architecting Expert Parallelism Communication Library for Production Superpods](https://doi.org/10.1145/3789240.3829183) | SIGCOMM 2026 | **[problem]** CM384 的 UB 带宽提高后，专家 all-to-all 的阶段屏障和不同 hop 的长尾会比纯字节传输更显眼。<br>**[gap]** CANN EP 的粗粒度全局同步使互相独立的计数与发送不能并行，按 token 数均分 AIV 也忽略远近访存差异。<br>**[approach]** 拆解算子并按 token 依赖启动，使用 Data-as-Flag 与点对点可见性检查代替部分全局屏障，再按 hop 分配 AIV 工作。<br>**[evidence]** CM384 上，表 4 的 EP256 算子时延为 CANN EP 151→UBEP 112 μs；Fig. 11 是不同模型各用 16–160 rank 的 vLLM-Ascend 0.14.0 Decode 对照，P99 TPOT 最多低 11.1%（[v2 §5，表 4、图 11](https://arxiv.org/html/2607.06202v2#S5)）。<br>**[takeaway]** 512 B 原子访问、全局地址空间和 AIV 并行是本实现约束；不能用来承诺 910B2 或任意 HCCL 拓扑收益。 |
| 2026 | [UEP: Portable Expert-Parallel Communication](https://www.usenix.org/conference/osdi26/presentation/mao-ziming-uep) | OSDI 2026 | **[problem]** 依赖 GPU 直接发起 RDMA 的专家交换，在缺少匹配的 GPU/NIC 驱动接口或网络保序时不可直接搬用。<br>**[gap]** DeepEP 式 GPU 直接控制 NIC 的路径要求紧耦合硬件，AWS EFA 不能沿用相同的顺序假设。<br>**[approach]** GPU 发出紧凑的路由命令，由多线程 CPU 代理发 GPUDirect RDMA，使用 immediate data 实现接收方所需的完成语义；激活不经 CPU 拷贝。<br>**[evidence]** [OSDI §5.2–5.3、图 9–11](https://www.usenix.org/system/files/osdi26-mao-ziming-uep.pdf#page=12) 的 EFA EP32 中大批量下，对 PPLX 的 dispatch/combine 分别快 2.3×/1.1–1.5×；另在 H200/EFAv3、Qwen3-235B EP32、输入 4096/输出 5，SGLang 输入吞吐对 NCCL 为 62k/44k tok/s。<br>**[takeaway]** CPU 代理传命令而非拷贝激活；CX7 的小消息低时延模式反而略慢于 DeepEP/PPLX，不能按高吞吐模式选解码后端。 |
| 2026 | [Efficient Expert-Parallel Communication on PCIe-Connected Consumer GPUs (ThunderEP)](https://arxiv.org/abs/2609.40093) | arXiv 2026-09 (preprint) | **[problem]** 无 P2P 的消费 GPU 做专家交换，通常必须经主存，但反复中转和等待无关 rank 会使链路更慢。<br>**[gap]** 该 vLLM 基线使用 NCCL all-gather/reduce-scatter，针对测试拓扑的小消息难摊平中转和同步成本。<br>**[approach]** 用主存共享 staging 区、GPU DMA copy engine 和按 sender 的细粒度完成信号实现单步 collectives，保持原引擎计算核。<br>**[evidence]** 6×RTX 5090、无直接 P2P：prefill 固定 batch 24 扫 prompt 长度，decode 固定 4K prompt 扫 batch 6–96，对 vLLM 峰值分别是 1.66× 的 prefill 加速与 1.26× 的 decode 吞吐（[§5，图 12–14](https://arxiv.org/html/2609.40093#S5)）。<br>**[takeaway]** 收益来自特定 PCIe 和消息尺寸，不是 NVLink/UB 的推论；看 prefill 与 decode 各自的基线和 padding。 |

#### Readiness, overlapping communication and tile scheduling

[流水线重排](https://workbench.sage.org.ai/#/topics/pipeline-reordering?view=analysis&problem=distributed)要问“谁还得等谁”。COMET/GC-MoE 让 GEMM tile 先消费已到数据；[StreamEP §4.3–4.5](https://forceinjection.github.io/09_inference_system/sosp2026/papers/06_streamep-moe-decoding.pdf#page=7) 允许 token A 不等同批的 B，但 A 自己的 K 份专家结果必须到齐，才能进入下一段队列。沿同一 token 分开量首份到末份回传、收齐到被选中两段等待：前者长先查慢专家或链路，后者长再查碎片批次和调度。复现还要区分论文与[作者的吞吐脚本](https://github.com/USC-NSL/StreamEP-SOSP26/blob/63c2cca6c7350c947c2c0c5e6b8094db7f6f8c9c/experiment_utils/throughput-itl/README.md#L1-L13)：脚本是 4 节点 8 卡、18 层、占位权重，不能直接拿来复核下表 8 节点 16 卡的峰值。

##### 专家何时可以先算、回传何时真正完成？

**同题辨析** · Tutel、COMET 和 LigerMoE 都试图让通信与计算交叠，但训练微批中的饱满 tile 不能代替小批解码。转到 StreamEP 的多机环境还要看最后一个专家是否卡在共享出口。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [OverlapAdvisor: Modeling and Adapting Computation-Communication Overlap for Distributed MoE Serving](https://arxiv.org/abs/2611.11857) | arXiv 2026 (Nov preprint) | **[problem]** MoE 的 batch、EP 和 fabric 改变后，合适的 dispatch/combine 粒度与计算重叠策略也会变。<br>**[gap]** 固定选择 MegaMoE、UniEP 或 DeepEP，不能兼顾不同矩阵尺寸、通信块及可重叠依赖。<br>**[approach]** 给 dispatch、GEMM、combine 分别建粒度和实际效率模型，运行前按硬件和 shape 选策略，区分分析模型与拟合项。<br>**[evidence]** SGLang/vLLM 五种部署相对 MegaMoE、UniEP、DeepEP 的平均吞吐增幅分别为 1.78%、4.57%、9.97%，31.72% 是相对 DeepEP 的最大值（[§6，图 8](https://arxiv.org/html/2611.11857#S6)）。<br>**[takeaway]** 应对照同平台最强的固定策略估算调度价值；分别报告赢家切换、平均收益和长尾退化。 |
| 2026 | [Fuse-All MoE Inference Kernel with Load Balancing on TPUs](https://arxiv.org/abs/2611.17857) | arXiv 2026 (Nov preprint) | **[problem]** TPU 两个 TensorCore 间分配不均时，MoE 的中间结果搬运和热专家都会拖慢整步。<br>**[gap]** 统一 EP16 即使已经融合，decode 的局部专家负载仍可能集中在一个 TensorCore。<br>**[approach]** Pallas/Mosaic 路径用 direct-write DMA 和融合的输出交换，prefill 用 EP16 配平，decode 用对称 EP8TP2 让同芯片两个 TensorCore 分担专家计算。<br>**[evidence]** 同一 TPUv7 2×2×2 slice（8 颗芯片、16 个 TensorCore device），32–512 个全局 decode token 时 EP8TP2 对自家融合 EP16 的核时延最多低 21.3%；整栈对 Megablox EP16 的吞吐高 12–34.5%（[§5](https://arxiv.org/html/2611.17857#S5)）。<br>**[takeaway]** 分别做 EP 布局和融合核的消融；整栈数字含其他 serving 优化，不能归给 direct-write 或单个 kernel。 |
| 2023 | [Tutel: Adaptive Mixture-of-Experts at Scale](https://proceedings.mlsys.org/paper_files/paper/2023/hash/5616d34cf8ff73942cfd5aa922842556-Abstract-mlsys2023.html) | MLSys 2023 | **[problem]** 跨卡 MoE 的 token 分布随层和迭代变化，固定并行方式和通信形状难兼顾不同负载。<br>**[gap]** 若切换策略需要重排权重，或者 all-to-all 一律采用相同拓扑与粒度，切换的成本或通信尾部会吞掉收益。<br>**[approach]** 以兼容布局支持切换 parallelism 和流水重叠方式，并通过二维分层 all-to-all 与稀疏 encode/decode 提高利用率。<br>**[evidence]** [MLSys 表 7](https://proceedings.mlsys.org/paper_files/paper/2023/file/5616d34cf8ff73942cfd5aa922842556-Paper-mlsys2023.pdf#page=10) 中 SwinV2-MoE 在 128×A100 上，Fairseq→Tutel 推理为 375→792 图像/s（2.11×），训练为 146→226 图像/s（1.55×）。<br>**[takeaway]** 创新在可切换的布局与通信，而不是现代 LLM autoregressive decode；别把图像整模型吞吐当在线输出 tokens/s。 |
| 2025 | [COMET: Fine-grained Computation-communication Overlapping for Mixture-of-Experts](https://proceedings.mlsys.org/paper_files/paper/2025/hash/e27ea0cd50b798ff8942caf9203f0992-Abstract-Conference.html) | MLSys 2025 | **[problem]** 大块切分能重叠 MoE 通信，却缩小每个专家的矩阵并在首尾留下空等。<br>**[gap]** Tutel 等把部分通信并进计算流程，但粒度和运行时调度开销限制可覆盖的通信。<br>**[approach]** COMET 按共享张量依赖重排 tile，把通信与计算放在同一融合核内，并调整两类 CTA 的份额。<br>**[evidence]** 8×H800 NVLink 的 Megatron-LM 对照中，图 9 的整模型执行延迟平均比 Tutel 低 31.8%，图 11 的单层通信遮蔽率为 86.5% 对 68.6%（[MLSys §§5.1–5.3](https://proceedings.mlsys.org/paper_files/paper/2025/file/e27ea0cd50b798ff8942caf9203f0992-Paper-Conference.pdf#page=8)）。<br>**[takeaway]** 要同时量隐藏的通信和 GEMM 效率，不把 Megatron 模型执行速度当在线 decode goodput。 |
| 2026 | [StreamEP: Straggler-Tolerant MoE Decoding without Communication Barriers](https://doi.org/10.1145/3830418.3843869) | SOSP 2026 ([author artifact](https://zenodo.org/records/22100357)) | **[problem]** 多卡共享节点网卡时，逐层 EP collective 让最迟到达的一批 token 阻塞本可独立执行的其他 token。<br>**[gap]** 权重放置均衡不保证链路同时完成；微批重叠仍受 collective 边界和微批大小限制。<br>**[approach]** StreamInfer 以逐层 token 队列、合并碎片批次的调度器和两阶段点对点通信，让每个 rank 独立接收、计算、转发。<br>**[evidence]** [附录 D](https://forceinjection.github.io/09_inference_system/sosp2026/papers/06_streamep-moe-decoding.pdf#page=19)说明双方都使用占位 KV，并按请求和 token 位置回放真实路由，只测 Decode。BF16 GPT-OSS-120B、8 节点各 2×L40S、每节点共享 200 Gb/s RoCE，ShareGPT 达最大并发后峰值 60 s 的 decode 吞吐从 SGLang EP 的 21k 升至 36k tokens/s（[SOSP §6.1–6.3，图 12–13，会议论文 PDF 镜像](https://forceinjection.github.io/09_inference_system/sosp2026/papers/06_streamep-moe-decoding.pdf#page=11)）。<br>**[takeaway]** 21k 是实测 AllGather/AllReduce EP；同图约 25k 的 EP-TBO 来自半并发实测加理想重叠投影，不是另一条实测基线；轻载异步排队还会抬高 ITL。 |
| 2026 | [GC-MoE: Overlapping Expert-Parallel Token Dispatch with FP8/FP4 Grouped GEMM via CUDA Green Contexts](https://arxiv.org/abs/2611.04222) | arXiv 2026 (preprint, Nov 3) | **[problem]** 小批 MoE decode 的 dispatch、读专家权重和 combine 相互竞争，过大的统一融合域不一定更快。<br>**[gap]** Mega MoE 的共享 SM 分工和同步尾部会影响短 GEMM，但简单拆核也可能重新暴露等待。<br>**[approach]** GC-MoE 用 Green Contexts 固定通信和计算的 SM 配额，图中并发启动，以 ring 交接已就绪 token 并用双缓冲计数消除跨 replay 尾屏障。<br>**[evidence]** 8×H20、CUDA Graph replay、V4.1-Flash 层形状，最慢 rank 的单次算子中位耗时在 16 token/rank 为 442.7→341.7 μs，256 token/rank 为 695.0→675.4 μs（[v1 表 5](https://arxiv.org/html/2611.04222v1#S6.SS2)）。<br>**[takeaway]** H20 对照是作者移植的 Mega MoE，正文未做独立重叠开关消融，也不是完整引擎的服务对照。 |
| 2026 | [LigerMoE: Efficient Expert Parallelism via Warp-Specialized Communication-Compute Fusion](https://arxiv.org/abs/2612.13720) | arXiv 2026 (v1 preprint) | **[problem]** 大批 EP 前向中，小专家 GEMM 与跨卡 dispatch、combine 反复交替。<br>**[gap]** 按整次 all-to-all 同步会延迟就绪行的消费，静态专家容量又难覆盖波动。<br>**[approach]** 常驻 kernel 用专门的 warp 搬运远端数据并重叠计算，预分配对称缓冲避免按专家预设容量。<br>**[evidence]** Table 3：8×H200、Qwen3.5-35B-A3B 形状、每 rank 8192 token，前向每微批 Liger 2.80 ms、Comet 3.15 ms、DeepEP 4.40 ms。<br>**[takeaway]** 这是前向组件比较，不能把大批结果或训练步时当作小批 decode；应用实测路由重扫小 M。 |

#### Grouped GEMM shape and weight streaming

相同真实 token 数下，DA-MoE 问 GPU 怎样随专家直方图选本地 kernel；Expert Streaming 问芯粒能否搬权重分片来填空。两者都不能用 token AllToAll 带宽解释，后者还是 RTL 模拟的架构证据。

##### 如何应对分组矩阵偏斜和权重流量？

**同题辨析** · 路由回放隔离 bucket 浪费，Expert Streaming 改变权重供给，Dual-Column 则用中间激活交换换回完整归约维。固定路由后扫 token 数，找通信成本抵消矩阵核收益的交点。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [Decoding the Skew: Distribution-Aware MoE Inference with Adaptive Kernel Dispatch (DA-MoE)](https://arxiv.org/abs/2607.23099) | arXiv 2026 (preprint Jul 25; October lab-gap closure) | **[problem]** 同样的 token 数，路由越偏斜，Grouped GEMM 的活跃专家及尾 tile 数可能越不同。<br>**[gap]** 只按 token-count bucket 选核忽略了实际分布，把直方图复制到 CPU 选核又会破坏收益。<br>**[approach]** 用 Dirichlet 合成路由直方图离线标定，在 GPU 根据实际分布选核，用条件 CUDA Graph 避免 host 同步。<br>**[evidence]** HumanEval-X 路由回放、B200/NVLink 上，DeepSeek-V3（EP4）与 Kimi K2（EP6）的 fused-MoE 对固定 token bucket 分别快 1.16×/1.29×；把路由和选核开销算回整层后为 1.15×/1.26×（[图 12、14](https://arxiv.org/html/2607.23099)）。<br>**[takeaway]** 量选核开销和尾 tile，不必改变逻辑路由；两组倍率都不是完整请求吞吐。 |
| 2026 | [Expert Streaming: Accelerating Low-Batch MoE Inference via Multi-chiplet Architecture and Dynamic Expert Trajectory Scheduling](https://arxiv.org/abs/2603.27624) | arXiv 2026 | **[problem]** 低批 MoE 的 chiplet 执行受 DDR 取权重延迟限制，活跃专家又不均匀地占满部分 die。<br>**[gap]** EP 整专家放置和侧重 token collective 的 Hydra 都不能在该小批场景充分共享片内带宽与计算。<br>**[approach]** FSE-DP 把专家权重切为微片，沿 D2D 动态轨迹边传边算，并协同配对加载以分散 DDR 和算力竞争。<br>**[evidence]** 基于 2×2、5 nm test chip 的 RTL 周期模拟报告 1.22–2.00× 加速；图 12 的片上存储降到 32 MB 以下，约 EP/Hydra 对照的五分之一（[§VI，图 9、12](https://arxiv.org/html/2603.27624)）。<br>**[takeaway]** 区分单层专家时延与含 Attention 的连续 100 次 forward；只有后者允许 token 跨迭代缓冲，不能把等待预算算成纯芯粒流水收益。 |
| 2026 | [Dual-Column Tensor Parallelism for MoE Inference](https://arxiv.org/abs/2612.16928) | arXiv 2026 (v1 preprint) | **[problem]** 小批量 MoE 解码中，EP 让热点集中在个别 rank，传统 TP 又缩短下投影的归约维。<br>**[gap]** 前者有负载长尾，后者可能让矩阵核效率降低，单看通信量难以选型。<br>**[approach]** 上下投影都切输出列，保留完整归约维；分块广播中间结果与两次 GEMM 重叠，末尾 all-to-all 归还输出。<br>**[evidence]** Fig. 11：HY4、vLLM 1P1D、D 端 8 张 Blackwell、约 110K 上下文和 4-token MTP，173 tokens/GPU 时换掉 DP8/EP8，步时 44.77→40.24 ms。<br>**[takeaway]** Fig. 6 的 8 位激活层测中约 3000 token 后 EP 反超；要重测精度和批量交点，不能拿层加速替代服务加速。 |

#### Communication reduced by changing the model or activations

##### 改变激活和连接能省掉哪些通信？

**同题辨析** · 残差通信传变化量，shortcut 与 FarSkip 改依赖位置。要计入参考刷新和额外状态，改变网络结构的方案还需单独核对训练代价与质量。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [Communicate the Change: Efficient Expert Parallelism via Activation Compression (EchoMoE)](https://arxiv.org/abs/2611.22215) | arXiv 2026 (preprint) | **[problem]** 跨节点 EP 在高 token 数时要频繁传完整激活，带宽会限制 prefill 和部分高并发 decode。<br>**[gap]** 直接压缩整份隐藏状态在相同字节预算下保留的信息有限，仅重叠也不减少实际上网的字节。<br>**[approach]** 缓存周期更新的跨层参考，压缩当前激活与参考的残差用于 dispatch，再压缩 combine 输出，需要适配训练。<br>**[evidence]** 32×H100、vLLM EP32、Qwen3-30B-A3B、输入 4096/输出 256、每卡 128 请求的一个 BF16 通信点相对未压缩模型 RDMA 字节少 58%、吞吐 +22.6%，18 项任务均分低 3.8 个百分点（[§5.4 与附录 G](https://arxiv.org/html/2611.22215#S5.SS4)）。<br>**[takeaway]** 这是一组训练后速度与质量的取舍，不是传输后端无损换件；参考刷新、显存占用和 decode 负载都要计入。 |
| 2025 | [Shortcut-connected Expert Parallelism for Accelerating Mixture of Experts](https://proceedings.mlr.press/v267/cai25c.html) | ICML 2025 | **[problem]** 普通 top-2 MoE 的远端专家依赖当前层输出，两个 collectives 容易进入同一 token 的关键路径。<br>**[gap]** 把同一个顺序模型简单拆成微批不总有足够独立工作覆盖高开销 PCIe 通信。<br>**[approach]** ScMoE 让 top-1 路由专家处理 shortcut 来自前层的表示，同时由 shared expert 处理当前表示，把通信与当前计算重叠。<br>**[evidence]** 8×A30 PCIe 上，ImageNet-1K 的 SwinV2-MoE-S Pos-3 单次推理迭代相对标准 top-2 为 1.82×，Top-1 准确率 79.20% 对 79.33%（[ICML 表 1](https://raw.githubusercontent.com/mlresearch/v267/main/assets/cai25c/cai25c.pdf#page=6)）。<br>**[takeaway]** 标题里的峰值是视觉模型单迭代且网络已改；论文的 GPT/LLaMA 和 NVLink 是另外的测试，不应称为现成 LLM decode 1.82×。 |
| 2026 | [FarSkip-Collective: Unhobbling Blocking Communication in Mixture of Experts Models](https://proceedings.mlsys.org/paper_files/paper/2026/hash/6feb9b30798abcfae937760d183605e1-Abstract-Conference.html) | MLSys 2026 | **[problem]** MoE 当前层需要完整输出才推进下游，阻塞 all-to-all 很难仅靠同层调度盖住。<br>**[gap]** 微批流水能跨独立请求重叠，但不能从原模型里拿掉同一 token 的层间真实依赖。<br>**[approach]** 重构 skip connection 和 collective 在图中的位置，创造跨层独立计算窗口；已有模型用 self-distillation 恢复能力。<br>**[evidence]** 改造后的 SGLang DeepSeek-V3，EP8/TP8 的 TTFT 最多快 1.34×；两节点各 8×MI325X、EP16/TP16、batch 1024 的 decode TBT 最多快 1.25×（[MLSys 图 7–8](https://proceedings.mlsys.org/paper_files/paper/2026/file/6feb9b30798abcfae937760d183605e1-Paper-Conference.pdf#page=11)）。<br>**[takeaway]** 新图结构换来并行窗口，不是只替换 NCCL 或在未改 checkpoint 上得到同等收益。 |

#### Routing changes to trade quality for less work

##### 能否改变路由来换取容量或时延？

**同题辨析** · BrownoutServe 训练替代专家，ReMoE 训练路由，SERE 利用相似性，CASE 按输出贡献减支。先区分丢弃、改派和替换，再用相同质量线比成本。

[Spec-K · SC26](https://sc26.supercomputing.org/proceedings/papers/paper_pages/pap319.html) 用草稿信号逐 token 调整目标模型的专家数。[作者制品](https://github.com/ParCIS/Spec-K/tree/58b775a19f9adbe9665fc6330ef26faa82eef60b/scripts/experiments/1_main_results)给出单机四卡、Qwen3-30B-A3B 与 0.6B 草稿的三种策略功能检查，不设吞吐门槛。与 [SpecFit](decoding-acceleration.md#硬件专家集合和视觉历史如何改变验证预算) 对照时，先区分改变路由和裁剪验证树。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [BrownoutServe: SLO-Aware Inference Serving Under Bursty Workloads for MoE-Based LLMs](https://doi.org/10.1109/TC.2026.3655019) | IEEE Transactions on Computers 2026 | **[problem]** 突发负载下按正常精度访问多个专家会排队到错过 SLO。<br>**[gap]** 只靠静态默认路由不能在短时间突发中减少单请求专家读取，简单限流又会拒绝部分请求。<br>**[approach]** 用知识蒸馏预训练 united experts 近似多个专家，由 SLO 控制器按阶段把部分 token 改送到 united experts，减少访问开销。<br>**[evidence]** 4×A100 PCIe 的 ShareGPT 突发对照中，vLLM 的 decode SLO 违约率 98.85%，BrownoutServe 为 8.57%，相差 90.28 个百分点（[§V-D，图 12](https://arxiv.org/html/2507.17133#S5.SS4)）。<br>**[takeaway]** 环境和 SLO 设定之外还需明确允许的质量损失；不是同权重同输出的 EP 调优。 |
| 2026 | [Capacity-Aware Inference: Mitigating the Straggler Effect in Mixture of Experts](https://proceedings.iclr.cc/paper_files/paper/2026/hash/94e845868a9ace4bc239d0c529d32f4c-Abstract-Conference.html) | ICLR 2026 | **[problem]** 热点专家的可变 token 数拖慢 EP 最后一个 rank，排队最久的专家主宰层时延。<br>**[gap]** 完全保留原始 top-k 无法给热点容量设硬上界，但简单丢掉溢出的贡献会降低任务表现。<br>**[approach]** 对过载专家施加容量限制丢弃部分路由贡献，再用负载更轻的本地候选做受控扩展，避免新增跨卡搬运。<br>**[evidence]** Megatron-LM 高负载 forward（batch 8K、长度 512），Mixtral-8×7B-Instruct、γ=1.5 时直接 Token Drop 为 1.87×，保留更多贡献的 Expanded Drop 为 1.85×；每卡放更多专家时收益变小（[ICLR 图 5](https://proceedings.iclr.cc/paper_files/paper/2026/file/94e845868a9ace4bc239d0c529d32f4c-Paper-Conference.pdf#page=7)）。<br>**[takeaway]** 它改变了送给逻辑专家的贡献，不等同相同权重的物理副本调度；需在相同负载下同时读质量和时延。 |
| 2026 | [Opportunistic Expert Activation: Batch-Aware Expert Routing for Faster Decode Without Retraining](https://proceedings.mlr.press/v306/oncescu26a.html) | ICML 2026 | **[problem]** batch decode 要读所有激活专家的权重，独特专家数量随并发增加，访存开销吞掉 MoE 稀疏的好处。<br>**[gap]** 直接减每 token 的 top-k 会丢低排序但有用的专家贡献。<br>**[approach]** 先选每个 token 的 top-k0 形成全批共享专家池，再让 token 从已经激活的专家中补选，避免新增独特权重读取。<br>**[evidence]** Qwen3-30B、batch 16，原 top-8 对比 k₀=3 再补选，平均 MoE 层 175.7→106.8 μs；同一 k₀ 下 AIME24 单纯裁剪得 51.2、补选 80.0、原模型 80.4（[表 1、3](https://arxiv.org/html/2511.02237#S4.SS2)）。<br>**[takeaway]** 不微调仍会改逻辑路由；节省的是内存受限的 MoE 子层，不是请求延迟必然少相同比例。 |
| 2026 | [ReMoE: Boosting Expert Reuse through Router Fine-Tuning in Memory-Constrained MoE LLM Inference](https://icml.cc/virtual/2026/poster/60585) | ICML 2026 | **[problem]** 显存只够放少量专家时，相邻 decode token 不复用专家会持续付出 CPU 或 SSD 换入开销。<br>**[gap]** 只改 LRU 或 prefetch 不会提高路由本身的时间局部性，从而仍有不可避免的冷读。<br>**[approach]** 冻结专家权重，给 router fine-tuning 加时间局部性目标，使相邻 token 更常选择已经用过的专家，并用 CE-only 排除泛化微调解释。<br>**[evidence]** RTX 3090、vLLM CPU offload、6 个缓存槽、ShareGPT：原模型 / 仅交叉熵微调 / ReMoE 的输出分别为 3.58 / 2.95 / 3.88 tok/s；原模型→ReMoE 的 TPOT 为 254.31→242.99 ms（[表 4–5](https://arxiv.org/html/2605.27081)）。<br>**[takeaway]** 收益依赖 miss 成本，不应移植到全常驻 EP；专家参数冻结不代表同一请求仍选相同的逻辑专家。 |
| 2026 | [SERE: Similarity-based Expert Re-routing for Efficient Batch Decoding in MoE Models](https://proceedings.iclr.cc/paper_files/paper/2026/hash/5d07eb2335d88b1dfcefcc3d2da2a230-Abstract-Conference.html) | ICLR 2026 | **[problem]** batch decode 激活的不同专家变多，省 FLOPs 的稀疏模型仍可能要读掉大量专家权重。<br>**[gap]** 统一缩小 top-k 按 token 丢掉次要专家的输出，不能利用 batch 中已激活、且功能相近的专家。<br>**[approach]** 先保留主专家，再按校准得到的专家相似性用已激活主专家承接次要贡献，并融合重路由到 vLLM 路径。<br>**[evidence]** 单 H20、vLLM、128/32 定长、16 QPS，DeepSeekV2-Lite 的原 top6 / 直接 top2 / SERE top2（ρ=0）TPOT 为 26.35 / 19.51 / 21.60 ms；另测八任务均分为 54.76 / 45.36 / 55.12（[ICLR 表 2](https://proceedings.iclr.cc/paper_files/paper/2026/file/5d07eb2335d88b1dfcefcc3d2da2a230-Paper-Conference.pdf#page=7)）。<br>**[takeaway]** 少读专家权重不等于减少跨节点流量，单卡结果和近似路由质量不能代替 EP 等价性对照。 |
| 2026 | [Beyond the Gate: Contribution-Aware Expert Skipping for MoE LLMs](https://arxiv.org/abs/2612.18209) | arXiv 2026 (v1 preprint) | **[problem]** 把每个 token 激活的专家从八个减到四个，删谁比删多少更影响精度。<br>**[gap]** 门值大不代表删掉后输出变化大，逐个算全专家再筛又省不下计算。<br>**[approach]** 在激活幅度最大的少数通道上投影，用融合核估计并排序输出贡献，保留原门权重而不重新归一化。<br>**[evidence]** 附录 Table B.4：Qwen3-30B-A3B，十任务均分从完整路由的 81.21 降至 CASE 的 80.63 或门值 Top-4 的 73.19；A100、4096 入/256 出，后两者相对完整路由的端到端吞吐分别为 1.46×、1.58×。<br>**[takeaway]** 固定四专家时更快的方案也丢分更多，应在相同质量线下比吞吐，不能据此推断 EP 通信收益。 |

<a name="placement-balance--moe-serving-16"></a>

### Placement, Balance & MoE Serving (20)

从预测到物理放置可对照 Patterns Behind Chaos：观察 prefill 路由，以此改 decode 的重排/复制，与预测 dispatch overlap 不同。这里分三种动作：同一专家放在哪里或有几份、同一映射接收哪些请求、EP 的成员是否改变。分别记录最慢 rank、跨 rank 流量和迁移后发布新映射的停顿。

#### Replica budget and hardware-aware placement

##### 如何给热点分副本并匹配物理拓扑？

**同题辨析** · CRAFT 问复制会挤掉多少 KV；GC-ECO 问有了副本后还要不要用满。Beyond Token Balance 追踪放置随流量的漂移，ViBE 纳入卡间速率差，Stratum 引入近存计算，均衡目标是最慢设备的服务时间而非每卡 token 数。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [Beyond Token Balance: Chasing the Drifting Optimum of Expert Placement in MoE Serving](https://arxiv.org/abs/2612.37069v1) | arXiv 2026 (preprint) | **[problem]** MoE 推理中，即使各卡 token 总数相近，最慢卡仍会随流量构成和互连变化而漂移。<br>**[gap]** 静态放置只平衡一次路由计数，看不到目的端通信和真实算子耗时。<br>**[approach]** [作者实现](https://github.com/myonie-git/moeving/tree/c7a23fbe29924736558370dde4788d6aec1002b0) 以预估执行时延给候选放置打分，按不同时间尺度的漂移更新布局，同时安排进入的请求。<br>**[evidence]** [端到端回放](https://arxiv.org/pdf/2612.37069v1#page=12) Qwen3-235B 一天 40115 条请求，EP8、连续批量 16384，抽取八段计时，相对 token 均衡布局，8×A100 和 8×RTX 3090 的延迟分别降 18.0% 和 43.4%。<br>**[takeaway]** 计时覆盖整套机制。固定路由轨迹后分别更换打分器、更新频率和请求排序，另计权重迁移开销。 |
| 2026 | [CRAFT: Fine-Grained Cost-Aware Expert Replication For Efficient Mixture-of-Experts Serving](https://proceedings.mlsys.org/paper_files/paper/2026/hash/3a7f9e485845dac27423375c934cb4db-Abstract-Conference.html) | MLSys 2026 | **[problem]** 大 EP 中每层的专家倾斜程度不同，统一副本数会挤占 KV 容量而未必缩短最慢 rank 的时间。<br>**[gap]** 仅重排无法拆分单个热点专家，而作者的均匀 EPLB 对照在部分层复制过多。<br>**[approach]** 用路由分布重放估算逐层的边际均衡收益，在总副本预算内分配副本，再做逐设备内存平衡。<br>**[evidence]** 8 节点 SGLang 对照均匀 EPLB，DeepSeek-R1 和 Kimi-K2 饱和前请求吞吐平均为 1.15× 和 1.12×（[MLSys §5.2，图 8](https://proceedings.mlsys.org/paper_files/paper/2026/file/3a7f9e485845dac27423375c934cb4db-Paper-Conference.pdf#page=8)）。<br>**[takeaway]** 同时量最慢 rank 与剩余 KV；作者 goodput 指 TTFT 曲线的饱和拐点，不是按固定 TTFT/ITL 阈值计数。 |
| 2025 | [Stratum: System-Hardware Co-Design with Tiered Monolithic 3D-Stackable DRAM for Efficient MoE Serving](https://doi.org/10.1145/3725843.3756043) | MICRO 2025 | **[problem]** MoE decode 的权重读取受带宽限制，热门和冷门专家放同一层存储会让昂贵带宽不能用在高价值数据上。<br>**[gap]** GPU HBM 或普通二维 DRAM 的层级不同，简单把冷权重搬到远端会把 I/O 放回关键路径。<br>**[approach]** 把 Mono3D DRAM、near-memory compute 和 GPU 协同设计，按垂直层不同访存时延做分层，并用主题分类预测专家热门程度。<br>**[evidence]** 八级存储的系统评估里，OLMoE 和 Mixtral 相对 GPU 对照的平均 decode 吞吐倍率分别为 8.29×、5.39×（[§7 原文](https://arxiv.org/html/2510.05245)）。<br>**[takeaway]** 容量、带宽和计算全部共同变化，主要数字来自跨层建模，不是用现成 GPU 替换专家放置即可得到的提升。 |
| 2026 | [ViBE: Co-Optimizing Workload Skew and Hardware Variability for MoE Serving](https://arxiv.org/abs/2606.00735) | arXiv 2026 | **[problem]** 即使各 rank token 数一致，同型号 GPU 也会因频率、功率和温度不同而产生慢 rank。<br>**[gap]** 只看逻辑专家请求量的 EPLB 会把热专家安排到慢卡，均衡 token 却不均衡执行时间。<br>**[approach]** 独立测各 GPU 的实际处理速率，将负载与硬件能力共同纳入放置目标，漂移时再测并触发迁移。<br>**[evidence]** 作者的 vLLM serving 静态放置对照，在 90% TTFT SLO 前沿，ViBE 对 EPLB 给 Qwen-3 和 DeepSeek-V3 增加 15% 和 12% 的可承受请求率（[§5.2，图 8](https://arxiv.org/html/2606.00735#S5.SS2)）。<br>**[takeaway]** 线上主结果先隔离放置收益；动态迁移会有短暂 TTFT 尖峰，大 EP 扩展另用实测分布外推。 |
| 2026 | [GC-ECO: Breaking the Latency Wall in Large-Scale MoE Decoding](https://arxiv.org/abs/2612.16465) | arXiv 2026 (v1 preprint) | **[problem]** 小批 MoE 解码给热点专家增加副本，单步反而可能更慢。<br>**[gap]** 按 token 数均分会在多卡重复读权重，还可能把一个满 tile 切成几个尾块。<br>**[approach]** GC-MoE 隔离通信所用的 SM，ECO 先交换路由再按需拉激活，以整块分配副本负载，允许部分副本闲置。<br>**[evidence]** Table 5：SGLang、DeepSeek-V4.1-Flash、32 张 Blackwell、DP32+EP32、2K 上下文、T=16，MegaMoE 单副本 6.57 ms/token，每卡多两份后 MegaMoE+EPLB 为 7.09，GC-MoE+EPLB 为 6.81，GC-ECO 为 6.26。<br>**[takeaway]** 只比首尾会混淆执行器与分配策略，判断 ECO 应固定执行器与副本预算再看尾块和最长 rank。 |

#### Capacity planning across compute and memory tiers

MoE-Lens 决定 CPU/GPU 间的计算与存储分工，不做热点专家复制。它与下方[异构执行](#run-work-where-weights-are-or-overlap-cpu-and-gpu-phases)共用设备、主存和链路预算这一组对照。

##### 容量规划如何联合考虑计算与存储层？

**同题辨析** · MoE-Lens 看每次载入能摊给多少 token，Capacity-Law 看同一窗口是否装得下。平均复用高，不代表所有层都能走不分波的路径。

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
| 2026 | [MoE-Lens: Towards the Hardware Limit of High-Throughput MoE LLM Serving Under Resource Constraints](https://doi.org/10.1145/3806645.3807594) | HPDC 2026 | **[problem]** 显存放不下权重与 KV 时，真正限制 batch 的可能是 CPU 可用内存，而不只是 PCIe 峰值。<br>**[gap]** MoE-Lightning 的比较配置没有充分消费主存；全部 attention 留 GPU 又会反复搬运 KV。<br>**[approach]** 建立 CPU 容量、GPU 计算和 PCIe 的联合模型，把 decode Attention 放 CPU，用 VSLpipe 分阶段重叠 prefill、decode 和连续权重传输。<br>**[evidence]** 单 A40 通过预留显存模拟 16–24 GB，扫 70–210 GB KV 主存预算时，相对 MoE-Lightning 的生成吞吐平均 4.6×、最高 12.4×（[§7，图 11](https://arxiv.org/html/2504.09345#S7)）。<br>**[takeaway]** 这是固定资源约束的大批生成能力，不是在线时延；主存扩大后 CPU Attention 与权重 DMA 会竞争内存带宽。 |
| 2026 | [Capacity-Law Serving of a 235B Mixture-of-Experts Model on 32 GB Host Memory: Routing Traces and Union Demand on a Consumer SSD](https://arxiv.org/abs/2612.15529) | arXiv 2026 (v1 preprint) | **[problem]** 多 token 共用专家缓存时，能放下一步所需的专家不代表装得下连续几步的并集。<br>**[gap]** 逐 token 的 Top-8 数量和相邻复用率都不能直接给出验证窗口的驻留需求。<br>**[approach]** 在四类 Qwen3-235B-A22B 轨迹上逐层统计窗口内唯一专家数，固定槽数回放替换策略，另测 CPU 从 NVMe 流式解码。<br>**[evidence]** Table 1：按作者[四域轨迹](https://github.com/Shriniwas410/capacity-law-serving/tree/d8a3289dcefe667e81092fcb2f679913dea06c5f/measurements/traces)逐域滑窗复算，四步每层平均需 18.98 个专家；排除跨重置的 36 个窗口后为 18.96，最满层的需求中位数为 28。<br>**[takeaway]** 逐层均值不能决定整窗准入，表 2 的目标路由预知结果也不能当作投机吞吐。 |

#### Fast demand changes and live relocation

##### 用预测还是在途路由决定下一次搬迁？

**同题辨析** · Director 根据请求预测，Libra 借前层信号，AFORE 使用实际微批直方图。越晚观察越准确，留给复制的时间越少。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [Patterns Behind Chaos: Forecasting Data Movement for Efficient Large-Scale MoE LLM Inference](https://doi.org/10.1109/ISCA66397.2026.00021) | ISCA 2026 | **[problem]** 生产 MoE 的专家通信高度依赖请求阶段、层与领域，均匀随机路由掩盖真实的流量倾斜。<br>**[gap]** 固定连续放置无法利用 prefill 和后续 decode 的热点相关性，但 decode 未来真实路由也不能预知。<br>**[approach]** 先用四个 200B–1000B 模型的路由轨迹刻画数据移动，再以 prefill 观测指导 decode 专家重排或热点复制。<br>**[evidence]** 8×H100 NVLink、SGLang/DeepEP、Qwen3-235B，图 17 的 MoE 计算相比默认连续放置，重排平均快 15.5%、复制平均快 12.5%（[原文图 17](https://arxiv.org/html/2510.05497)）。<br>**[takeaway]** 实机 MoE 计算和晶圆架构的模拟是两份证据，论文的 oracle 只作上界，不能声称实际部署已经实现其收益。 |
| 2026 | [Director: Accelerating Distributed MoE Serving via Online Proactive Expert Placement](https://arxiv.org/abs/2607.08782) | arXiv 2026 | **[problem]** 请求混合快速漂移时，旧放置造成通信和计算同时偏斜。<br>**[gap]** 固定映射依赖历史分布，看到当前热点才迁移则容易追逐瞬时尖峰。<br>**[approach]** 用待处理请求的级联预测器或低比特副模型估计专家需求，以受容量约束的求解器决定位置，并把真实权重迁移放进计算窗口。<br>**[evidence]** Colossal-AI/NCCL 原型在 H200 横向扩展对照中，相对离线放置的端到端延迟降幅从 4 卡的 11% 增至 32 卡的 48%（[§VIII-C，图 9](https://arxiv.org/html/2607.08782v1#S8.SS3)）。<br>**[takeaway]** 该结果是原型的规模对照；预测器成本、迁移暴露时间和请求漂移速度要在你的拓扑上重算。 |
| 2026 | [Libra: Effective yet Efficient Load Balancing for Large-scale MoE Inference](https://proceedings.iclr.cc/paper_files/paper/2026/hash/9ff1ac9a659085fed0735362cafe5e53-Abstract-Conference.html) | ICLR 2026 | **[problem]** 大块 prefill 内单步热点不均，按历史分布放置未必能处理这一批的尾部。<br>**[gap]** 只在路由完成后启动搬运会把副本安装放上关键路径，只预装热门副本又未必命中下一层。<br>**[approach]** 从前一层隐状态预测下一层专家并提前复制，真实路由完成后只在同一专家的可用副本间做 token 分片。<br>**[evidence]** 8×H200 的 SGLang 原型在 Qwen3MoE 与 GLM-4.5 上报告 prefill 吞吐最多提升 19.2%，附录另列 E2E 且有长输入高批次 OOM（[ICLR §5、附录 H](https://proceedings.iclr.cc/paper_files/paper/2026/file/9ff1ac9a659085fed0735362cafe5e53-Paper-Conference.pdf#page=8)）。<br>**[takeaway]** 比较预测是否来得及覆盖复制，以及副本的 HBM 边际成本；预测不是替代真正的 top-k，prefill 收益也不是 decode 收益。 |
| 2026 | [AFORE: Attention-FFN Disaggregation with Overlapped Reconfiguration of Experts](https://arxiv.org/abs/2610.03203) | arXiv 2026 | **[problem]** A/F 分离中 FFN rank 倾斜会反压整个微批流水线。<br>**[gap]** 周期 EPLB 观察值滞后，等目标微批到 FFN 才搬权重则难藏通信。<br>**[approach]** 从 Attention 侧取目标微批的真实路由直方图，用前序微批的计算重叠 NVLink 副本安装，在微批边界切换映射。<br>**[evidence]** 两节点各 8×A100、GLM-4.5-Air 和四类动态负载上，比各负载最强对照输出吞吐高 10.1–17.6%，P95 ITL 降 7.1–9.5%（[§7，图 8](https://arxiv.org/html/2610.03203#S7.SS2)）。<br>**[takeaway]** 收益来自 AFD 特有的已知需求与提前量，不等价于同卡流水或仅靠历史预测。 |

##### 负载已经倾斜时从哪里借权重和算力？

**同题辨析** · vExpert 用主存冗余，MegaFlux 在设备上重排，Least-Loaded 连权重一起搬，Alcor 在源端直接借 CPU 算。比较最慢 rank 缩短量和新增传输或合并等待。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [vExpert: Virtualizing Expert Storage for Adaptive Load Balancing in Distributed MoE Inference](https://arxiv.org/abs/2611.06057) | [NeurIPS 2026 Poster](https://neurips.cc/virtual/2026/loc/sydney/poster/155312) | **[problem]** 没有足够 HBM 常驻副本时，动态路由倾斜难以用固定 GPU 专家槽位吸收。<br>**[gap]** 每步都搬固定数量的专家会在共享 PCIe 上产生争用，也会把小 batch 的空闲时间变为拷贝等待。<br>**[approach]** 将完整冗余权重池放进节点 DRAM，按 H2D 暴露时间和均衡收益分配虚拟槽，由单协调进程给 worker 提供已就绪权重。<br>**[evidence]** DeepSeek-V3.1 构造漂移负载中，[图 6](https://arxiv.org/html/2611.06057v1#S5.SS2) 的 64×H100、B128/256 相对无均衡 SGLang 吞吐高 12.4%/28.4%；[§5.3](https://arxiv.org/html/2611.06057v1#S5.SS3) 固定 B256，对每卡一个常驻冗余专家的 EPLB，EP32/64 分别高 11%/20%。<br>**[takeaway]** 表 1 的 1.8 TB 是每节点可用主存；默认 256 专家配置分配 646 GB，跨 NUMA 再复制升至 1.3 TB，归一化吞吐只从 1.05× 到 1.06×。 |
| 2026 | [MegaFlux: Skew-Resilient MoE Megakernels via Pipelined Expert Replication](https://arxiv.org/abs/2610.00671) | arXiv 2026 (preprint) | **[problem]** 历史均值放置遇到当前 batch 热点时，最慢 rank 的专家工作仍主宰 MoE 层。<br>**[gap]** 先拷贝副本、再做整层计算会把复制也放到关键路径，而且小 batch 不易摊掉规划成本。<br>**[approach]** 以 GPU planner 将当前路由的 token block 映射到原专家或同权重副本，在 persistent megakernel 内重叠权重、激活和局部 GEMM。<br>**[evidence]** 8×B200 EP8、vLLM 0.27.1、DeepSeek-V4-Pro-0813，160 个 LongBench-Pro 提示回放对固定放置，批中所有请求都生成首 token 的中位延迟改善 1.13–1.26×（[§5，表 1](https://arxiv.org/html/2610.00671)）。<br>**[takeaway]** 1.45× 是另一组算子 forward 几何平均；prefill 批完成时间不等于在线 P99 TTFT 或 decode 收益。 |
| 2026 | [Least-Loaded Expert Parallelism: Load Balancing An Imbalanced Mixture-of-Experts](https://proceedings.mlr.press/v306/nguyen26m.html) | ICML 2026 | **[problem]** 某些已训练 MoE 会把大量 token 给少数专家，EP 的所有收发缓冲和计算都集中到一张卡。<br>**[gap]** 固定专家放置无法临时借用其他设备的空闲算力和容量，靠强制改 top-k 又会改变模型计算。<br>**[approach]** 根据本步真实负载把超额 token 连同原专家权重交给轻载 rank，按容量约束决定搬哪些并在 combine 还原结果。<br>**[evidence]** Megatron-Math 数据上的真实模型前向吞吐，gpt-oss-120b 相比标准 EP 最高 1.88×；5× 是另外的极端合成倾斜单层测试（[§6，图 1](https://arxiv.org/html/2601.17111)）。<br>**[takeaway]** 相同逻辑专家运行在不同 rank，不是语义替换；整模型 forward 也不是在线 autoregressive 稳态。 |
| 2026 | [ISER-MoE: Dynamic In-Switch Replication of Hot Experts for Load Balancing in Expert-Parallel](https://arxiv.org/abs/2611.09008) | arXiv 2026 (Nov 6 preprint) | **[problem]** 每层给热点专家临时做副本时，owner 的反复发送可能变成新的分布式瓶颈。<br>**[gap]** 逐点复制随着副本数增加而重复消耗源端网口，单端口广播也不总能填满接收方带宽。<br>**[approach]** HALO-Q 分配热专家和 helper 组，SAMI 借机内 NVSwitch 固定组 multicast 分散端口注入，并与 shared expert 重叠。<br>**[evidence]** GB300、TensorRT-LLM、DeepSeek-V4-Pro NVFP4、EP8、context-only GSM8K 的非复用 token 吞吐提高 17.4%；GB300 NVL72 P/D 实验的输出吞吐为 +1.4–1.9%（[§6，图 10、12](https://arxiv.org/html/2611.09008#S6)）。<br>**[takeaway]** 动态规划的平衡机制有单独的 trace replay；线上各臂取最好一轮，部分共用 decode，不据此分离 planner 或外推持续收益。 |
| 2026 | [Alcor: CPU-Assisted Hot-Expert Load Balancing for Distributed MoE Inference](https://arxiv.org/abs/2612.16088) | arXiv 2026 (v1 preprint) | **[problem]** 多节点解码中，少数热点专家让整个 EP 组等最慢的 GPU。<br>**[gap]** 增加常驻副本会挤占 KV 空间，拆得太细还会重复读取权重。<br>**[approach]** 在源端 dispatch 前把部分热点任务分给本机 CPU AMX，绕过两次跨卡交换，在 GPU combine 后本地合并结果。<br>**[evidence]** Fig. 12：DeepSeek-V4-Flash、16 卡、并发 768、1024 入/1024 出，对比不卸载，随机、ShareGPT、Workbuddy 的每卡吞吐分别提高 4.2%、7.1%、7.6%。<br>**[takeaway]** 先看最慢 rank 缩短了多少，再看 CPU 和回传有没有成为新的等待点；文中未公开具体卡型。 |

#### Schedule requests and layers before moving weights

##### 能否通过重排请求避免移动专家？

**同题辨析** · EasyBalance 重排已就绪微批，Semantic Parallelism 预测需求，Gimbal 协同前后端队列。先冻结权重位置，再检查排队是否转移到少数请求。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [EasyBalance: Cross-Layer Load Balancing in Distributed MoE Inference](https://proceedings.mlr.press/v306/wu26o.html) | ICML 2026 | **[problem]** 只在同一层内同步执行全部微批时，空闲 rank 不能借用其他层已经就绪的计算。<br>**[gap]** 复制与迁移占用额外显存和链路，而同一层真正的热点未必能仅靠重排消解。<br>**[approach]** 交错执行依赖已经满足的跨层微批，按启发式选择一组在各 rank 上互补的工作，不改 expert→device 映射。<br>**[evidence]** 8×A800 NVLink、EP8、四微批的测试覆盖 Qwen3-30B、235B 和 Moonlight-16B，图 2 的失衡相关 GPU 闲置指标大多从至少 0.35 降到约 0.2（[§5，图 2](https://arxiv.org/html/2608.07964#S5)）。<br>**[takeaway]** 需要同时存在跨层就绪任务，且按作者公式的闲置改善不是 GPU profiler utilization 或生产 P99 的同等改善。 |
| 2026 | [Semantic Parallelism: Redefining Efficient MoE Inference via Model-Data Co-Scheduling](https://proceedings.iclr.cc/paper_files/paper/2026/hash/f0552f14388d95b19740dee809f5cad1-Abstract-Conference.html) | ICLR 2026 | **[problem]** 一条请求的首选专家集中在不同设备时，独立 DP 分配和 EP 放置会生成不必要的远端交通。<br>**[gap]** 只用平均专家 token 数部署权重，没有显式利用请求或 token 对专家的亲和性。<br>**[approach]** 从语义特征预测专家激活，离线联合放置并在线安排请求或 TP token 数据位置，让更多 activation 保持本地。<br>**[evidence]** 8-GPU 的 attention-TP 对照中，DeepSeek-V2-Lite 在 1024 输入的 P99 TTFT 从最强表内基线的 111.19 ms 降至 100.74 ms，整请求时延中位数从最强对照的 606.54 ms 降至 604.45 ms（[ICLR 表 2](https://proceedings.iclr.cc/paper_files/paper/2026/file/f0552f14388d95b19740dee809f5cad1-Paper-Conference.pdf#page=9)）。<br>**[takeaway]** 把本地激活、最慢 rank 和预测开销一起量；DP 的 SLO 定义和 TP 定长延迟不是可互换的口径。 |
| 2026 | [Coordinated Scheduling for MoE LLM Serving (Gimbal)](https://arxiv.org/abs/2606.15177) | arXiv 2026 (ATC 2026 author manuscript; archival proceedings pending) | **[problem]** 请求分到哪台 DP worker 会改变 EP 的源→专家流量，单独看队列长度容易将热点推向同一链路。<br>**[gap]** vLLM 的计数式请求分流和按聚合 token 的 EPLB 不共享源侧压力，静态亲和又跟不上瞬时负载。<br>**[approach]** 用后端队列、prefill 和专家压力影响前端分流，并按源 DP→专家的真实访问联合调整放置。<br>**[evidence]** 单机 4×H100、Qwen3-30B-A3B、BurstGPT 派生负载对 vLLM，平均 TTFT/TPOT 降 42.9%/33.3%，高负载请求吞吐约 +3%（[§6，图 12](https://arxiv.org/html/2606.15177)）。<br>**[takeaway]** 关闭了 prefix-cache matching；排队时延降低比容量增幅大得多，不是等幅的算子提升。 |

<a id="changing-ep-membership-or-the-service-quality-budget"></a>

#### Change EP membership without changing the model

##### 如何在线调整专家并行组成员？

**同题辨析** · FastEEP 保留最大拓扑中的资源以减少组变更开销。若能拆出独立专家池，对照 [EaaS](distributed-serving.md#attention-与专家分开后如何聚合和流水) 的按需缩容。核对缩容后真正归还的显存与设备，以及切换时仍未完成的通信。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [FastEEP: Fast Intra-Instance Elastic Scaling for Expert-Parallel MoE Serving](https://arxiv.org/abs/2610.18451) | arXiv 2026-10-13 (preprint) | **[problem]** 流量变化时 resize EP 会销毁本来还能重用的 worker、通信组和图状态，暂停时间决定是否值得弹性伸缩。<br>**[gap]** vLLM Elastic EP 或重启把活动拓扑和运行时生命周期绑定，重建成本会淹没短波动的收益。<br>**[approach]** 保留最大拓扑的 worker、父 NCCL 逻辑组与虚拟地址，分阶段准备活动子组、NIXL peer 和权重，短 quiescence 点提交后再回收。<br>**[evidence]** 两节点各 8×H20-3e、vLLM 0.27.0/NIXL 1.2.0，能比较的模型/伸缩方向相对 Elastic EP 耗时快 4.5–11.7×、几何平均 7.0×（[§5.2](https://arxiv.org/html/2610.18451#S5.SS2)）。<br>**[takeaway]** 度量是 resize 周期，不是单步 decode 或稳态吞吐；父组逻辑保留不意味着显存缓冲一直常驻。 |

<a name="expert-offload--heterogeneous-execution-26"></a>

### Expert Offload & Heterogeneous Execution (30)

For the same miss, some systems ship weights, some ship activations to the CPU, and some change the computation. Report the bytes needed on the critical path, not just cache hit rate. When weights share HBM with serving state, also report admission, prefix reuse and TTFT/TPOT separately.

#### Cache and fetch the selected expert before use

##### 怎样预判下一批所需专家？

**同题辨析** · SiDA、LayerScope 等提前猜路由，SpecMD 研究给出同条件对照。高预测准确率还要乘以能赶在计算前完成的比例。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2024 | [SiDA: Sparsity-Inspired Data-Aware Serving for Efficient and Scalable Large Mixture-of-Experts Models](https://proceedings.mlsys.org/paper_files/paper/2024/hash/698cfaf72a208aef2e78bcac55b74328-Abstract-Conference.html) | MLSys 2024 | **[problem]** 专家直到 router 后才知道，低显存时逐层按需搬权重会把 CPU→GPU 传输留在关键路径。<br>**[gap]** 显存全常驻浪费容量，而普通逐层异步预取缺少可提前得出的 token→专家线索。<br>**[approach]** 训练轻量 LSTM hash 预测专家及权重，通过独立数据线程预取；该 hash 也参与执行过程而非单纯完全无损传输。<br>**[evidence]** 单 A100 80 GB 的 Switch-base-256 在 SST-2 的吞吐是三条论文基线平均的 3.93×，较长的 MultiRC 为 1.57×（[MLSys §4.2，图 9](https://proceedings.mlsys.org/paper_files/paper/2024/file/698cfaf72a208aef2e78bcac55b74328-Paper-Conference.pdf#page=10)）。<br>**[takeaway]** 这是近似路由，不是透明缓存：[表 3](https://proceedings.mlsys.org/paper_files/paper/2024/file/698cfaf72a208aef2e78bcac55b74328-Paper-Conference.pdf) 的预训练 Switch-base-256 困惑度从 4.59 升至 8.11，base-8 从 6.68 升至 18.49；分类任务吞吐与微调后任务分数不能替代这一质量对照。 |
| 2026 | [LayerScope: Predictive Cross-Layer Scheduling for Efficient Multi-Batch MoE Inference on Legacy Servers](https://doi.org/10.1145/3797905.3807834) | ICS 2026 | **[problem]** 小显存、多 batch 时，各层的专家预取、按需搬运和 CPU 计算会争同一带宽，贪心调度容易留下流水气泡。<br>**[gap]** 每层固定预取专家数既可能多搬，也可能让关键专家到达太晚；只升 batch 还会同时激活更多专家。<br>**[approach]** 训练逐层预测器，跨层规划何时预取、何时由 CPU 执行，并异步提交专家 I/O。<br>**[evidence]** A100 限 24 GB、ShareGPT 定长 512/64、batch 64，Qwen3-30B-A3B 输出 17.4 tok/s，对 HybriMoE +37.6%；各基线共用作者的异步搬运和热专家表（[§5.2，图 11](https://arxiv.org/html/2509.23638#S5.SS2)）。<br>**[takeaway]** 测到的是固定批处理生成吞吐，含 prefill；把预测质量、真实有效字节和同一搬运基础设施上的调度变化分别验收。 |
| 2026 | [SpecMD: A Comprehensive Study On Speculative Expert Prefetching](https://proceedings.mlr.press/v306/hoang26d.html) | ICML 2026 | **[problem]** 缓存很小时，推测搬来的专家还没消费就被逐出，命中率会掩盖无用预取和碰撞缺失。<br>**[gap]** LRU 只看最近访问，不能保护马上要用的预取条目，也没有区分配置之间不同的路由和精度策略。<br>**[approach]** 标准化相同模型、缓存和链路下的实验；Least-Stale 用可预测的消费顺序做淘汰，对不同基线只换淘汰策略。<br>**[evidence]** [图 1、表 3](https://raw.githubusercontent.com/mlresearch/v306/main/assets/hoang26d/hoang26d.pdf#page=13) 中，单 A100、OLMoE-1B-7B、约 0.6 GB 专家缓存，换 Least-Stale 后 Zhu 的 TTFT 从 2257.2 降至 1473.1 ms（−34.7%），HOBBIT 从 1590.1 降至 1309.2 ms（−17.7%）。<br>**[takeaway]** 同表换成 Phi-3.5-MoE，Zhu 的 TTFT 反升 4.3%（1905.6→1987.6 ms），HOBBIT 却降 44.1%；淘汰策略要在固定预取与路由的各条基线上分别验证。 |
| 2026 | [Taming Latency-Memory Trade-Off in MoE-Based LLM Serving via Fine-Grained Expert Offloading](https://doi.org/10.1145/3767295.3769319) | EuroSys 2026 | **[problem]** 小显存环境的专家加载粒度和请求语义失配时，可复用的权重还没到，GPU 就会在 decode 中等待。<br>**[gap]** 整请求的粗粒度专家频次不能准确描述每轮变化，固定预取距离又难匹配不同 KV 与权重压力。<br>**[approach]** FineMoE 用迭代级关联的 expert map 驱动语义检索、预取排序与缓存淘汰，并按阶段安排传输。<br>**[evidence]** 六 RTX 3090 的离线对照，在 6 GB 专家缓存下三模型平均 TPOT 比 ProMoE 低 16%、比 MoE-Infinity 低 29%；图 11 是另一个 Azure 轨迹定长在线回放（[§6.3，图 11–12](https://arxiv.org/html/2502.05370v2#S6)）。<br>**[takeaway]** 按需整层搬运可以没有统计上的专家 miss 却更慢，关键是数据是否及时到达，以及为此花了多少 I/O。 |
| 2026 | [PDScope: Breaking the Prefill-Decode Seesaw for Memory-Bound MoE Inference](https://arxiv.org/abs/2610.39216) | [PPoPP 2027 · 初步议程](https://ppopp27.sigplan.org/info/ppopp-2027-preliminary-program) · Oct 29 稿 | **[problem]** 显存不足时 prefill 主要要算力，decode 主要要减少 PCIe 反复取专家；同一卸载策略很难同时匹配两段。<br>**[gap]** 纯按需 GPU 加载使 decode 受 I/O 限制，而过多静态 CPU 放置不易把 prefill 的并行性用好。<br>**[approach]** 按阶段分别预测专家，改变 CPU/GPU 驻留和批内搬运，使用静态图配异步 I/O 隔离执行开销。<br>**[evidence]** 作者在 24 GB 限制下分别跑 prefill 和 decode，相对 MoE-APEX 的阶段峰值为 2.5× 和 2.1×；常见 10.3×/6.1× 是相对 Fate（[§5.1，图 9–10](https://arxiv.org/html/2610.39216#S5.SS1)）。<br>**[takeaway]** 这些是分阶段吞吐和指定对照，不是单一在线 goodput；按阶段重新算必要的激活/权重流量才能迁移。 |

##### 缺失专家怎样分批搬入并避免阻塞？

**同题辨析** · FIRM-MoE 缩小搬运单位，DeepInfer-Mac 改磁盘布局，Bevy 让已就绪请求先行，Ferry 测缓存对预取收益的影响。Diff-MoE 全文待核，比较实际缺页阻塞与批尾。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2025 | [Diff-MoE: Efficient Batched MoE Inference with Priority-Driven Differential Expert Caching](https://doi.org/10.1145/3712285.3759903) | SC 2025 | [full-text pending] [SC25 摘要](https://sc25.conference-program.com/presentation/?id=pap990&sess=sess296)区分常驻、动态和临时专家；[替换代码](https://github.com/ceciliawinter/Diff-MoE/blob/4d78b3d3bbebf5c048aa3057918701c520109524/src/fastertransformer/utils/fetcher.cc#L272-L297)跳过固定槽，只对动态区排序换入。[默认脚本](https://github.com/ceciliawinter/Diff-MoE/blob/4d78b3d3bbebf5c048aa3057918701c520109524/scripts/eval_cache.py#L307-L340)只列 Switch-Base-128/XSum 的 Diff-MoE，(总槽, 固定槽) 同时从 (3,1) 变到 (6,2)、(13,4)；[峰值统计](https://github.com/ceciliawinter/Diff-MoE/blob/4d78b3d3bbebf5c048aa3057918701c520109524/scripts/eval_cache.py#L252-L262)对该分支未赋值就读取 `used_buffer`，即使前序运行成功，也无法正常汇总。<br>**待核问题** 固定总槽位与路由，改变常驻比例后，实际阻塞计算的加载时间减少多少？ |
| 2026 | [Efficient MoE Inference on Single Consumer-grade GPU with Dynamic Expert Caching](https://doi.org/10.1109/IPDPS65963.2026.00101) | IPDPS 2026 | **[problem]** 单张 24GB 消费卡承载超大 MoE 时，每个阶段的 PCIe 搬运和 CPU/GPU 负载失衡不同。<br>**[gap]** 固定热专家常驻只覆盖小部分专家，逐层预取又不一定有足够计算时间隐藏传输。<br>**[approach]** SMOE 在 Prefill 按专家负载做按需搬运及流水执行，在 Decode 利用下一 token 的预测做跨层预取并选择可用的预取层。<br>**[evidence]** [作者稿 §V/Fig. 10](https://zeyiwen.github.io/papers/ipdps26-smoe.pdf) 的 RTX 4090 24GB、1TB DRAM、单并发 DeepSeek-V3，4K Prefill 相对 KTransformers 最高 8.68×、相对 HybriMoE 最高 2.98×。<br>**[takeaway]** 这是异构卸载下分阶段的单并发测量；与另一个用专家替代的 ISCA SMoE 不是同一工作。 |
| 2026 | [FIRM-MoE: Fine-Grained Expert Decomposition for Resource-Adaptive MoE Inference](https://ojs.aaai.org/index.php/AAAI/article/download/39106/43068) | AAAI 2026 (full paper) | **[problem]** 专家整块换入显存让 FFN 子层权重必须等齐才能执行，预测错又会整块白搬。<br>**[gap]** 以整专家为单位做 cache 或预取，难在 24 GB 卡内同时控制缓存压力与到达时刻。<br>**[approach]** 把 gated MLP 分成线性子层，按缓存容量和预测稳定性调整分解及预取，流水重叠 CPU/GPU 传输与运算。<br>**[evidence]** RTX 3090 24 GB/PCIe 4.0 上，图 5 三个模型与多种生成长度的单请求对照，论文报告相对 Fiddler/llama.cpp 平均 1.31× 吞吐（[AAAI 图 5](https://ojs.aaai.org/index.php/AAAI/article/download/39106/43068#page=5)）。<br>**[takeaway]** 预测与预取粒度不是可直接相加的收益：[表 1](https://ojs.aaai.org/index.php/AAAI/article/download/39106/43068#page=6) 中 Qwen 的 cache=512 时，只预取一个线性子层为 1.24×，再加跨层投票反降至 1.19×，完整策略才到 1.29×（同一粗粒度基线）。 |
| 2026 | [DeepInfer-Mac: Running a 750B-Class MoE on a 24 GB Laptop](https://arxiv.org/abs/2610.36564) | arXiv 2026 (preprint; Oct 28 announcement; arXiv ancillary source) | **[problem]** 24 GB 统一内存放不下 750B 级模型，单流 decode 受 SSD 专家权重加载限制。<br>**[gap]** 只把权重放进 SSD 不解决同步读取的等待，而多预取会增大 I/O 和缓冲需求。<br>**[approach]** 量化权重按专家行布局供 SSD 填充可重用 GPU buffer，把真实需求优先并推测预取下一层。<br>**[evidence]** 24 GB M4 Air 九组暖态配对中，**在驻留专家计算与 I/O 重叠之上再加下一层推测**，decode 从 0.92 到 1.11 tok/s（+21.0%），多读 5.4% 专家数据；完整请求另测仅 0.21–0.72 tok/s（[v2 图 3](https://arxiv.org/pdf/2610.36564v2)）。<br>**[takeaway]** 这是独立 SSD 原型而非 DeepSeek 官方引擎；[v2 表 4](https://arxiv.org/pdf/2610.36564v2) 换到 M3，只把 LRU 改成预估下次访问的淘汰策略，专家容量从 4.495 缩到 2.989 GiB 时，收益由 6.1% 扩到 35.8%，不能同 M4 的 21% 相加。 |
| 2026 | [Accelerating Offloading-Based MoE Inference by Interleaving Concurrent Requests](https://arxiv.org/abs/2611.04794) | arXiv 2026 (preprint, Nov 3) | **[problem]** 本地多请求绑在同一专家层时，一次权重缺失会让已就绪请求一同等待。<br>**[gap]** 预测预取容易把本已常驻的命中当收益，而真正的缺失又可能预测错，占用宝贵带宽。<br>**[approach]** Bevy 允许就绪请求跑到后层，用真实路由提早发起缺失专家读取，同时按层合并可运行请求并优先推进落后请求。<br>**[evidence]** 两类本地设备、llama.cpp Metal/CUDA 试验中，八个并发聊天请求扫缓存容量时比最快预取对照高 1.07–1.55× decode 吞吐；并发 2 的部分配置仅 1.01×（[§5.2，图 9](https://arxiv.org/html/2611.04794#S5.SS2)）。<br>**[takeaway]** 适合有独立就绪请求和权重缺失的本地场景；调度把部分共享权重读拆开，并不天然适合锁步 EP。 |
| 2026 | [Ferry: Coordinated Expert Movement in Lossless Batched MoE Offloading](https://arxiv.org/abs/2612.14885) | arXiv 2026 (v1 preprint) | **[problem]** CPU 卸载中，专家缓存越有效，预取的边际收益反而可能越小。<br>**[gap]** 缓存已截走容易预测的访问，剩余缺页更难猜，传输时间还在限制可预取的层数。<br>**[approach]** LADL 按驻留与复用组织缓存，WARP 按命中和传输窗口调预取深度，LCET 无损压缩 BF16 指数。<br>**[evidence]** Figs. 13–14：RTX 4090D、Qwen3-30B-A3B、B=8，在 LRU 上加预取使解码吞吐提高 66%，换成自有缓存后仅提高 5%；B=4 时压缩使最佳固定深度从 2 变成 3。<br>**[takeaway]** 应在缓存过滤后的缺页上重测预取，把无效传输算进去，不能把独立优化的收益相乘。 |

#### Run work where weights are, or overlap CPU and GPU phases

##### 怎样按设备特性选择专家或子算子落点？

**同题辨析** · PowerInfer-2 细到神经元簇，Fiddler 按专家负载选设备，KTransformers 加强 CPU 算术。低并发看单次搬运，高并发看整批 CPU 排队。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2024 | [PowerInfer-2: Fast Large Language Model Inference on a Smartphone](https://arxiv.org/abs/2406.06282) | arXiv 2024 (preprint) | **[problem]** 手机主存远小于模型权重，闪存随机访问和频繁唤起协处理器会拖慢逐 token 生成。<br>**[gap]** 整层复制工作量大，按单 neuron 读又不适合闪存带宽和 NPU 启动成本。<br>**[approach]** 以 neuron cluster 为搬运和执行单位，在 CPU/NPU 间保存热权重，并将分段缓存、预测及闪存 I/O 流水化。<br>**[evidence]** OnePlus 12 上 TurboSparse-Mixtral-47B 使用 19 GB 内存时 decode 达 11.68 tok/s，限制为 7 GB 时仅 2.13 tok/s（[图 10](https://arxiv.org/html/2406.06282)）。<br>**[takeaway]** 这是使用激活稀疏模型的端侧内存对照，不是原版 Mixtral-47B 或 Ascend NPU 的性能结论。 |
| 2025 | [Fiddler: CPU-GPU Orchestration for Fast Inference of Mixture-of-Experts Models](https://proceedings.iclr.cc/paper_files/paper/2025/hash/8cd1ce03ea58b3d7dfd809e4d42f08ea-Abstract-Conference.html) | ICLR 2025 | **[problem]** 低显存单请求解码每个专家的 token 少，PCIe 上搬整个权重可能比算 FFN 更慢。<br>**[gap]** 全量权重搬上 GPU 浪费低批次的带宽，但全把冷专家留给 CPU 又损失长 prefill 的并行算力。<br>**[approach]** 常驻热专家，并依每专家的 token 数在 CPU 上搬激活执行或搬权重到 GPU 执行之间选择，另用 BF16 向量核优化 CPU。<br>**[evidence]** 16 位 Mixtral-8×7B 在 RTX 6000 与 RTX 6000 Ada 单卡环境，15 组单请求输入输出组合的端到端平均速度为最佳对照 llama.cpp 的 1.26×（[ICLR §4，图 4](https://proceedings.iclr.cc/paper_files/paper/2025/file/8cd1ce03ea58b3d7dfd809e4d42f08ea-Paper-Conference.pdf#page=8)）。<br>**[takeaway]** 先量 CPU 算力和 PCIe 两条路径的交叉点；单请求结果不代替在线批处理或尾延迟。 |
| 2025 | [KTransformers: Unleashing the Full Potential of CPU/GPU Hybrid Inference for MoE Models](https://doi.org/10.1145/3731569.3764843) | SOSP 2025 | **[problem]** 低并发大 MoE 能把专家留在主存，但 CPU FFN 效率和 CPU/GPU 每层同步让实际 decode 远低于内存带宽上限。<br>**[gap]** 常规混合实现沿原顺序发起 CPU 和 GPU 操作，在等待专家或提交 CUDA 核时两端常空闲。<br>**[approach]** 用 AMX 优化 CPU expert GEMM/GEMV，将 attention 留 GPU 并异步提交；另提供可选 Expert Deferral，把少数专家贡献推迟一个层边界提高重叠。<br>**[evidence]** A100、关闭 Expert Deferral 时，BF16 decode 对同为 BF16 的 Fiddler 为 2.42–4.09×，对使用 FP16 的 llama.cpp 为 1.25–1.76×；另比较打开 deferral 后的模型质量（[SOSP §6.2–6.3，图 12](https://madsys.cs.tsinghua.edu.cn/publication/ktransformers-unleashing-the-full-potential-of-cpu/gpu-hybrid-inference-for-moe-models/SOSP25-chen.pdf#page=11)）。<br>**[takeaway]** CPU/GPU 协作本身不等于近似，延迟部分专家贡献到下一层才改动计算：[表 2](https://madsys.cs.tsinghua.edu.cn/publication/ktransformers-unleashing-the-full-potential-of-cpu/gpu-hybrid-inference-for-moe-models/SOSP25-chen.pdf#page=11) 中 DS-3 把 8 个即时专家改为 2 即时＋6 延迟，HumanEval 仍为 83.0，MBPP 却由 71.2 降为 70.2。 |
| 2026 | [Efficient Mixture-of-Experts LLM Inference with Apple Silicon NPUs](https://arxiv.org/abs/2604.18788) | arXiv 2026 | **[problem]** Apple ANE 适合固定形状，而长 prefill 中每个专家实际 token 数随路由变化。<br>**[gap]** 简单为每个专家临时建图，或把稀疏路由整体交给 ANE，会受形状和 dispatch overhead 限制。<br>**[approach]** 用静态容量档和分组 FFN 把规则计算放 ANE，动态 top-k/scatter 留 CPU/GPU，并对低重要路由做有损裁剪。<br>**[evidence]** M2 Ultra、PhiMoE、1024 prompt、256 prefill chunk，TTFT 相对朴素 CoreML 快 5.55×，相对 ANEMLL 快 1.95×；另有任务精度对照（[§5.3–5.6，图 14、表 3](https://arxiv.org/html/2604.18788#S5)）。<br>**[takeaway]** [表 3](https://arxiv.org/pdf/2604.18788v1) 的 PhiMoE 在 HellaSwag 平均丢掉 10.63% 专家路由、填充 34.77%，精度 88.57%→87.62%；即使其它任务不掉分，也不同于等价搬运，更不是 Ascend 同样受限的证据。 |

##### 如何跨批或跨阶段重叠 CPU 与 GPU 工作？

**同题辨析** · MoE-Lightning 让 KV 和部分计算留在主机，Apto 双端取任务，CoX-MoE 跨微批合并。核对同一份 CPU 带宽是否被注意力和专家同时占用。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2025 | [MoE-Lightning: High-Throughput MoE Inference on Memory-constrained GPUs](https://doi.org/10.1145/3669940.3707267) | ASPLOS 2025 | **[problem]** 显存紧张的大批量 MoE 在换入权重之外还可能反复交换大块 KV，GPU 计算无法充分摊销搬运。<br>**[gap]** FlexGen 即使用作者的批处理配置，只要仍换入 KV，就会在大 batch 上被传输限制。<br>**[approach]** 在主要配置把 decode Attention 和 KV 留在 CPU，GPU 计算专家 FFN；CGOPipe 跨微批重叠计算和权重传输，内存约束模型选择批划分。<br>**[evidence]** 单 16 GB T4、Mixtral-8×7B、MTBench 输出 128，等微批和总批配置下，FlexGen 采用同一策略达 16.82 tok/s，带填充的 MoE-Lightning 达 30.12 tok/s（[§6.1，表 5](https://arxiv.org/html/2411.11217#S6.SS1)）。<br>**[takeaway]** 这是离线吞吐；上下文和微批增大后 CPU Attention 也会变成瓶颈。 |
| 2026 | [Achieving Cloud-Grade SLOs for Local Mixture-of-Experts Inference through CPU-GPU Hybrid Design](https://www.usenix.org/conference/osdi26/presentation/wang-wenxin) | OSDI 2026 | **[problem]** 把大模型放进主存可以运行，但 CPU-only prefill 的算力不足，GPU-only 又放不下原精度权重。<br>**[gap]** 固定把专家都放 CPU 或都搬 GPU，无法同时满足长 prefill 和低延迟 decode。<br>**[approach]** GPU prefill 按子层 stream-load 权重，双卡 SmallEP 分担负载；节点内跨阶段共用权重，CPU decode 用 AVX-512 FP8 GEMV 和双微批重叠。<br>**[evidence]** 双 EPYC 9355、1.15 TB 主存、RTX 5090 平台，原权重 FP8 DeepSeek-R1 单序列 decode 达 21.5 tok/s、32K 附近约 20 tok/s；双请求在 32K 合计 31.1 tok/s（[§4.3，图 15](https://arxiv.org/html/2606.10493#S4.SS3)）。<br>**[takeaway]** 必须分清每流与总吞吐，INT4 对照和长 prompt 的估算点不能当成同精度实测。 |
| 2026 | [FreeToken: Efficient Edge-Native MoE Serving with Bandwidth-Adaptive Execution](https://arxiv.org/abs/2608.16157) | arXiv 2026 (preprint) | **[problem]** 设备内存不足时模型阶段、专家热度和多轮 cache 状态都变，静态整层 CPU/GPU 放置容易被慢链路或重算拖住。<br>**[gap]** 只选最快单交流式吞吐可能漏掉 agent 多轮里长 TTFT、专家 miss 及前缀复用差异。<br>**[approach]** prefill 双缓冲以流式载入专家，decode 依带宽和专家驻留选择 CPU/GPU 执行，并动态让专家与 KV/递归状态分享内存。<br>**[evidence]** RTX 5090 的四种负载中，Qwen3.6-35B BF16 decode 77–83 tok/s、DeepSeek-V4-Flash MXFP4 为 22–25 tok/s，作者图 3 分别为各负载最强可运行基线的 1.8–2.3× 和 1.5–1.9×（[§5，图 3](https://arxiv.org/html/2608.16157#S5)）。<br>**[takeaway]** 有些基线不支持特定模型或没有多轮 server；分别看支持矩阵、单轮和多轮对照，不把缺项当负性能。 |
| 2026 | [Apto: Self-Adaptive CPU-GPU Hybrid MoE Inference on Shared PCs](https://arxiv.org/abs/2611.01859) | arXiv 2026 (Nov 1 preprint) | **[problem]** 共享 PC 上 CPU 编译和 GPU 负载动态干扰 MoE，固定的异构专家分工会把尾部留给繁忙设备。<br>**[gap]** 按离线计算速率或静态驻留设 CPU/GPU 份额无法反映当前可用执行能力。<br>**[approach]** CPU/GPU 从双端队列按完成进度取专家，用驻留亲和性排优先级，并可取消地竞速最后几个专家。<br>**[evidence]** RTX 5080/Ultra 9 285K、三个配置与四个基线：六种 CPU 编译共存设置平均 prefill/decode 为 5.97×/3.45×，编译吞吐平均为基线的 1.08×；独占时前两项降为 2.96×/1.52×（[§6.1](https://arxiv.org/pdf/2611.01859v1)）。<br>**[takeaway]** 峰值主要说明资源争用下的调度适应性，不适用于独占服务器；应同时计并行工作吞吐和重复执行成本。 |
| 2026 | [CoX-MoE: Coalesced Expert Execution for High-Throughput MoE Inference with AMX-Enabled CPU-GPU Co-Execution](https://arxiv.org/abs/2605.17889) | arXiv 2026 | **[problem]** 大批量 MoE 需要 microbatch 来节约显存，但把专家 GEMM 一起切碎会退化成反复读权重的低算术强度路径。<br>**[gap]** 传统 offload pipeline 把注意力与 FFN 绑定在相同切分，CPU 空闲且 GPU 重复搬专家。<br>**[approach]** 合并不同 microbatch 的同专家工作，并用 GPU 常驻、迁移及 CPU AMX 执行三类专家配合可卸载 attention。<br>**[evidence]** batch 1024 的定长离线生成对照中，Mixtral 在所测配置相对 MoE-Lightning 最高 2.4×，相对 FlexGen 最高 7.1×（[图 7](https://arxiv.org/html/2605.17889)）。<br>**[takeaway]** 有效的是跨微批提高专家复用，需计入合并等待和内存配额；不代表在线低延迟或并发需求的同倍收益。 |

#### Give expert HBM back to KV and recurrent state

同一块 HBM 有两种相反的花法：[CRAFT §5.4](https://proceedings.mlsys.org/paper_files/paper/2026/file/3a7f9e485845dac27423375c934cb4db-Paper-Conference.pdf) 用少量**额外**专家副本均衡 EP，六节点时 CRA8 比不复制少 6% KV 容量、平均 goodput 却是 1.14×；VAMP 则把原本驻留的专家让给前缀，拿持续的 host→GPU 权重流量换更少重算。判断该加还是减，要同时看最慢 rank 的专家耗时、未被遮蔽的搬运、被驱逐前缀的重算量与双 SLO 达标请求，而不能按两篇论文的倍率选赢家。

##### 如何从常驻专家中让出 KV 与循环状态空间？

**同题辨析** · 动态重分区将专家页交给 KV，Rimuru 处理异质状态视图，HBFetch 模拟从高带宽闪存回填。多装一个请求带来的收益应扣掉专家失驻后的重复加载。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [Dynamic HBM Repartitioning for Multi-Turn MoE Serving (VAMP)](https://arxiv.org/abs/2609.13537) | arXiv 2026-09 (preprint) | **[problem]** 多轮长上下文挤满固定 KV 池时，系统驱逐可复用前缀并排队、抢占，尾部 TTFT 会突然恶化。<br>**[gap]** 固定权重/KV 分区无法用低活跃的专家权重容量留住前缀；单纯增大静态卸载又会拖慢稳态 decode。<br>**[approach]** 用 CUDA VMM 重映射把有限专家权重页交给 KV，控制器比较再次搬专家、驱逐前缀以及抢占的成本。<br>**[evidence]** 2×H100 PCIe、Qwen3-Next-80B、重放 2,103 轮 SWE-agent 轨迹五次，vLLM→VAMP-15 的测量窗内 P90 TTFT 为 26.1→1.10 s、请求吞吐 +20.7%，但全程服务端平均 TPOT 为 170.9→224.0 ms（[§VI-A/B，表 IV](https://arxiv.org/html/2609.13537v1#S6.SS1)）。<br>**[takeaway]** [图 10](https://arxiv.org/html/2609.13537v1#S6.SS5) 改用逐请求客户端 TPOT，未完成也算未达标；固定并发下同时满足两项时限的吞吐，TPOT 上限 150 ms 时各组均低于 0.13 req/s，200 ms 时原版或 VAMP-10 领先，≥250 ms 时 VAMP-15 最高。 |
| 2026 | [Rimuru: Unified Memory Management for Modern LLM Serving via Elastic Expert Offloading](https://arxiv.org/abs/2610.40305) | arXiv 2026 (preprint; submitted Oct 29) | **[problem]** 专家权重、KV 及递归状态的页粒度与布局不同，固定分区在重负载下压住并发。<br>**[gap]** 仅共用内存池不足以消除分页后的权重整理，固定大小的专家缓存也无法随请求压力让位。<br>**[approach]** 共享物理页池用不同 tensor view 和分裂合并分配支持异构页，FusedMoE 直接读取离散专家页，并在运行时调整驻留。<br>**[evidence]** ShareGPT 压力下，5090 平台较 KTransformers 的输出吞吐最高 2.30×；19.03× 来自不支持 AMX、用 AVX2 的 4090D 主机对照，支持的系统关闭了 CUDA Graph（[§8.1–8.2，图 9](https://arxiv.org/html/2610.40305v1#S8.SS2)）。<br>**[takeaway]** [图 11](https://arxiv.org/pdf/2610.40305v1) 的双 5090 分步消融从 Fate 起步：只统一页池接近基线，按压力调专家驻留后吞吐约 3.85×，再让 FusedMoE 直接访问离散页才到 4.19×；不要把调度换来的并发都算给 kernel。 |
| 2026 | [Latency Tolerant Integration of High-Bandwidth Flash for Capacity-Intensive LLM Inference on a Single GPU](https://arxiv.org/abs/2612.17137) | arXiv 2026 (v1 preprint) | **[problem]** 高带宽闪存能放下更多专家，但直接从算力核读取会暴露长延迟，扩大 HBM 专家缓存又挤压 KV。<br>**[gap]** 只在闪存侧预取仍受其读带宽限制，主机发起的按需拷贝来不及衔接下一层。<br>**[approach]** HBFetch 提前运行下一层路由器，专用迁移引擎把预测专家搬入 HBM，按通道空闲与等待时间合并写入。<br>**[evidence]** §5.3 Fig. 12：三个 MoE 的模拟中，把专家缓存从 8 GiB 增至仍支持 64K 上下文的上限，每层迁移量下降 9%–61%，解码吞吐仅为原来的 1.03–1.21×。<br>**[takeaway]** 这是存储架构模拟；固定上下文容量后，还要测迁移写与当前层读取争用的代价。 |

#### Reduce bytes with compression or change the executed expert

##### 专家压缩与替代执行各自损失什么？

**同题辨析** · ZipMoE 无损压缩，MatMoE 改位平面，APRO-MoE 补精度，MoEWeaver 补低秩残差；CommitMoE 提前确定路由，SMoE 可能更换专家。按权重逐位一致、路由一致和任务质量三层验收。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [ZipMoE: Efficient On-Device MoE Serving via Lossless Compression and Cache-Affinity Scheduling](https://proceedings.mlr.press/v306/yang26ds.html) | ICML 2026 | **[problem]** 端侧 SSD 装得下完整 MoE，却容易在每步专家换入时被读盘及解压阻塞。<br>**[gap]** 有损量化改变模型，不做解压调度又会把节省的 I/O 转成额外 CPU 等待。<br>**[approach]** 无损压缩专家块，后台预取和并行解压，将 UMA 缓冲分池并按缓存亲和性决定供给顺序，不改专家数学语义。<br>**[evidence]** Jetson AGX Orin 32/64 GB、三模型、batch 1/4/16、为非 DeepSpeed 各系统固定 10/20 GB 内存，图 8 由作者报告 decoder-only 吞吐对不同 SSD offload 基线为 1.79–42.49×（[§5.1](https://arxiv.org/html/2601.21198#S5.SS1)）。<br>**[takeaway]** 高倍率是小内存和 SSD 基线下的跨配置范围；还要看缓冲预算、CPU 解压争用、page cache 与 TTFT。 |
| 2026 | [MoE-APEX: An Efficient MoE Inference System with Adaptive Precision Expert Offloading](https://doi.org/10.1145/3779212.3790187) | ASPLOS 2026 | [ASPLOS 作者摘要](https://research.cuhk.edu.hk/en/publications/moe-apex-an-efficient-moe-inference-system-with-adaptive-precisio/)按 token 决定 miss 时加载哪个精度，按层预取、按序列缓存；低重要性专家降精度是改变计算，而非无损少搬字节。同一组八位作者的 [HOBBIT v2 §5.4、图 15](https://arxiv.org/pdf/2411.01433v2#page=11)给出有用的反例：RTX 4090 + CPU 与 Fiddler 比，Mixtral-8×7B 的 decode 为 0.99×，Phi-MoE 为 1.46×。这是早期稿结果，不移作 ASPLOS 定稿数据；比较时要同时对齐 CPU 分工和质量。 **[full-text pending]**<br>**待核问题** 在同模型、同链路、同任务精度下，按 token 选位和预取分别减少多少等待？需核 ASPLOS 版本自身实验。 |
| 2026 | [MatMoE: Matryoshka Mixture-of-Experts with Dynamic Mixed-Precision Quantization for Efficient Inference](https://arxiv.org/abs/2611.01704) | arXiv 2026 | **[problem]** 端侧精度通常在加载模型前固定，但专家分数和实际 CPU/GPU 执行时间随请求变化。<br>**[gap]** 静态混合精度不随每步路由动态调整，存多份精度又挤占端侧内存。<br>**[approach]** 用 Matryoshka bitplane 表示同一专家权重，由路由分数和时延模型给每专家分配 bitwidth，在 llama.cpp 适配 CPU/GPU 内核。<br>**[evidence]** 在 Raspberry Pi 5 的多线程设置，DeepSeek-V2-Lite 平均快 3.7×；RTX 4090 与 Jetson Orin 多模型和精度对照为 1.2–1.3×（[图 7–8](https://arxiv.org/html/2611.01704)）。<br>**[takeaway]** 比较必须对齐权重预算和任务质量；静态混合精度质量对照和 llama.cpp 的时延对照不是同一实验。 |
| 2026 | [CommitMoE: Efficient Fallback-Free MoE Inference with Offloading Under GPU Memory Constraints](https://doi.org/10.1609/aaai.v40i27.39454) | AAAI 2026 (full paper) | **[problem]** 专家预取预测错误时，先等错误加载又等正确专家 fallback，会把两次传输都压进延迟。<br>**[gap]** 标准预测式 offload 只有先保证执行原 router 选择，才能维持同一模型输出，这使 miss 的额外加载难免。<br>**[approach]** Commit Router 依置信度提交可提前加载的专家选择以避免 fallback，并用 CUDA streams 重叠传输和计算。<br>**[evidence]** 更受限的 Environment 2（RTX 2080 Ti）中，Qwen 对 vLLM 的完整推理最高 9.4×，Mixtral 为 4.3×，DeepSeek 为 7.5×（[AAAI 图 5](https://ojs.aaai.org/index.php/AAAI/article/download/39454/43415#page=7)）。<br>**[takeaway]** 它以提前提交替代原 router 的部分选择，不是等价缓存：[表 3](https://ojs.aaai.org/index.php/AAAI/article/download/39454/43415#page=7) 的 Mixtral 四任务汇总为原模型 50.85、无权重修正 51.02、加入修正 50.73，均值接近也不代表逐 token 不变。 |
| 2026 | [SMoE: An Algorithm-System Co-Design for Pushing MoE to the Edge via Expert Substitution](https://arxiv.org/abs/2508.18983) | ISCA 2026 | **[problem]** 显存受限多请求中，部分低分专家不在缓存，换入它们的 PCIe 时间可能超过 FFN 本身。<br>**[gap]** 简单丢掉低分专家改变有效 top-k，静态权重缓存也很难追上跨请求热点。<br>**[approach]** 按重要性用相近的已驻留专家替代低分选择，再把多 token 的热点共用和缓存保留纳入 CPU/GPU 调度。<br>**[evidence]** A6000 PCIe 4.0 的 S3 条件，batch 3 对最快基线的平均 TPOT 降 48%，batch 1 降 34%；全设置平均为 35% 与 24%（[图 12](https://arxiv.org/html/2508.18983)）。<br>**[takeaway]** 区别于无损副本分配；必须对照替换率、显存命中和 GSM8K/代码等任务质量。 |
| 2026 | [APRO-MoE: Adaptive Precision Offloading for Efficient SSD-backed MoE Serving](https://arxiv.org/abs/2612.16084) | arXiv 2026 (v1 preprint) | **[problem]** CPU 与 GPU 合计仍装不下全部专家时，一个 prefill 批就可能触发大量 SSD 缺页。<br>**[gap]** 整专家按需读取会阻塞，统一降位又损伤重要专家。<br>**[approach]** 常驻可直接计算的低位基底，以历史门控权重选择升精专家、按访问频率安排 GPU 驻留，只从 SSD 读缺失的细化数据。<br>**[evidence]** Fig. 3：RTX 6000D、Qwen3.5-122B、GPU/主存限 32/70 GiB、单请求 512 入/512 出，Q4/Q8 嵌套方案的 prefill 从 Strata 的 42.446 提至 537.465 tok/s。<br>**[takeaway]** Table 1 质量对照用的是 Q2/Q4，不是上述吞吐配置；要在同一精度组合下补质量与冷启动读量。 |
| 2026 | [MoEWeaver: Efficient and Accurate MoE Inference on Resource-Constrained Devices](https://arxiv.org/abs/2612.13719) | arXiv 2026 (v1 preprint) | **[problem]** 显存装不下全量专家时，整专家卸载拖慢执行，强压缩又会丢掉专家间的差异。<br>**[gap]** 把共享和专有部分一起放在 GPU，会迫使残差在同一个显存预算内继续降秩。<br>**[approach]** 共享基底留在 GPU，把低秩残差分给 CPU 或 GPU，分阶段流水并依负载调整残差落点。<br>**[evidence]** Tables I–III：RTX 4090 加 i9-10980XE，Mixtral 8×7B 在 HellaSwag 上较 llama.cpp 加速 2.23×，得分 0.56，完整精度为 0.65。<br>**[takeaway]** 不能按无损卸载计；Qwen3-30B 的表 I 为 0.64/0.78，与表 III 同环境标出的 88.7% 保留率不吻合。 |

### Sparse Attention & Conditional Compute (28)

**先看实际省了什么。** 选历史页、剪 FFN 通道、跳层和删 token 的“稀疏率”分母不同；Attribution-based Sparse Activation 还可屏蔽整头。扣除打分、取页与重排成本后，等长回放看执行效率，自然停止看任务质量与完成时间。选中集合上的计算正确，不代表等价于 dense attention。

| 读者的问题 | 判断标准 | 去哪里 |
|---|---|---|
| 长 prompt 的 Q×K 算得太多，还是长历史读得太多？ | 前者扣掉索引构建成本比较实际 QK/AV tiles；后者固定 KV 预算和精度，比较每步读页、gather 及端到端延迟。多 query/MTP 可改变算术强度。 | [Prefill 选块](#long-prefill-reduce-pairwise-attention-without-paying-it-back-in-selection) · [Decode 选页与摊销](#decode-and-mixed-phases-read-fewer-kv-pages-or-amortize-their-selection) |
| 输入同样多页，差在遗漏内容还是页尚未到达？ | 估计未选部分的 attention 贡献时，比较同预算下误差与任务质量；若在主机取页，固定选出的 page IDs，再开关预取，量 ready-before-use 的等待。 | [估计未选部分](#estimate-the-attention-output-without-reading-all-values) · [预取主机 KV](#make-selected-host-kv-ready-before-use) · [KV 专题](kv-cache-memory.md) |
| 门控选专家、剪专家内通道、合并专家权重，有什么区别？ | 依次检查逻辑 expert IDs、专家内部实际执行的行列、checkpoint 表示。router 完全相同也可执行不同 FFN；相同 bit width 也不表示权重没有被合并。 | [router](#routing-changes-to-trade-quality-for-less-work) · [FFN 通道](#select-or-prune-work-inside-the-ffn) · [专家权重合并](#compress-expert-weights-before-inference) |
| 在上层省掉的是计算路径，还是 token 本身？ | 同样是较少 FLOPs，projection-only 路径仍可能留下 KV；文本中间层或视觉 encoder 之后删 token 则改变后续层看到的序列。报告实际每层长度、生成任务质量和完成时间。 | [跳层](#skip-layers-while-maintaining-serving-state) · [删 token](#prune-tokens-before-the-upper-layers) |

**三次对照，分开系统正确性、模型质量与取页开销。** 在同一层固定 Q/K/V 和 page IDs：① 用这些 IDs 做参考 masked attention，对照稀疏 kernel 的输出，只验 gather、mask、归一化与回写；② 保持精度和 checkpoint 不变，将完整历史与选择后的历史分别送入模型，测任务质量和自然输出长度；③ 固定选页回放，改变驻留或预取时机，计入 indexer、传输及暴露的等待。三个实验不能用一个「加速」替代：[CISA 表 7](https://arxiv.org/html/2611.03200) 的 Ultra/Base/G=4 在固定 4,096 输出的 MRCR200 测试中总 token 吞吐 2.285×，1.939× 是用另测的长度变化折算的指标，不是实测完成时间；[SparDA 附录 D](https://arxiv.org/html/2606.04511) 的 1.55× 是 A100、MiniCPM4.1-8B、128K、B8 对作者 Sparse-offload 的 decode 对照，也不是纯预取消融。

#### Long prefill: reduce pairwise attention without paying it back in selection

固定 prompt 长度和质量，区分 indexer 时间、保留块比例和整段 prefill；高稀疏率不代表更低 TTFT。

##### 利用头模式或代理信号如何预选区域？

**同题辨析** · MInference 固定头模式，SampleAttention 采样查询，ProxyAttn 合并信号，学习边界还需训练。短上下文先检查选区固定成本。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2024 | [MInference 1.0: Accelerating Pre-filling for Long-Context LLMs via Dynamic Sparse Attention](https://proceedings.neurips.cc/paper_files/paper/2024/hash/5dfbe6f5671e82c76841ba687a8a9ecb-Abstract-Conference.html) | NeurIPS 2024 | **[problem]** 长上下文 prefill 的全注意力随长度平方增长，而不同头的高权重区域形态不同。<br>**[gap]** 固定窗口或统一的 top-k 模式无法同时覆盖局部、斜线和聚块结构。<br>**[approach]** 离线为每个头选择 A-shape、Vertical-Slash 或 Block-Sparse，运行时按输入构建稀疏索引并调用对应 GPU 核。<br>**[evidence]** 单 A100 上 Llama-3-8B 的 prefill 在 100K、300K、500K 和 1M 分别为 1.8×、4.1×、6.8× 和 10×，1M 从约 30 分钟变为 3 分钟（[§4，图 1b](https://arxiv.org/html/2407.02490#S4)）。<br>**[takeaway]** 把选索引的成本与序列长度一起报；长上下文任务得分相近不等于全注意力数值一致，也不是 decode 收益。 |
| 2025 | [SampleAttention: Near-Lossless Acceleration of Long Context LLM Inference with Adaptive Structured Sparse Attention](https://proceedings.mlsys.org/paper_files/paper/2025/hash/2d04d97593c8c33d415337f408ed0e1b-Abstract-Conference.html) | MLSys 2025 | **[problem]** 长 prefill 的高权重位置因头和输入而异，逐 token 找全量重要性又会损失节省的算力。<br>**[gap]** 静态局部或全局 mask 缺乏输入适应性，过于灵活的不规则 mask 则不利于 GPU。<br>**[approach]** 每头用少量 query 采样决定关键的 KV 列并叠加局部带，按被保留注意力的预算构造可执行的结构化 mask。<br>**[evidence]** 单 A100、GLM4-9B 合成输入，[§5 Fig. 11](https://proceedings.mlsys.org/paper_files/paper/2025/file/2d04d97593c8c33d415337f408ed0e1b-Paper-Conference.pdf) 的 32K/128K/1M TTFT 相对 FA2 分别快 1.15×/1.95×/5.29×；前两种长度，动态采样分别占本方法所测采样＋稀疏计算时间的 39.1%/21.6%。<br>**[takeaway]** 8K 的耗时已与 FA2 接近，超过 256K 才分块并按头切分；RULER 的质量结果并不是这个 1M 合成时延点的输出等价证明。 |
| 2026 | [ProxyAttn: Guided Sparse Attention via Representative Heads](https://proceedings.iclr.cc/paper_files/paper/2026/hash/1fa81061d6d4d7fea88f803d89ae9d6e-Abstract-Conference.html) | ICLR 2026 | **[problem]** 长 prefill 逐头做稀疏打分会让 indexer 渐成瓶颈，哪怕实际执行的注意力已很少。<br>**[gap]** 用所有 query 头找同一批重要位置计算昂贵，固定预算也难匹配层与头的输入差异。<br>**[approach]** 把信息互补的头聚合为少量代理头，估计块重要性及动态头预算后再执行细粒度稀疏注意力。<br>**[evidence]** RULER 128K 的质量与效率扫描中，图 1 对 dense 的端到端 prefill 最高约 2.4×；10.3× 是图 4 的 attention 组件峰值（[ICLR §4，图 1、4](https://proceedings.iclr.cc/paper_files/paper/2026/file/1fa81061d6d4d7fea88f803d89ae9d6e-Paper-Conference.pdf#page=8)）。<br>**[takeaway]** 代理头数量要按模型选；减少索引 FLOPs 不等于整模型同倍提速，模型输出是近似的。 |
| 2026 | [Long-Context Modeling with Dynamic Hierarchical Sparse Attention for Memory-Constrained LLM Inference](https://proceedings.mlr.press/v306/xiong26q.html) | ICML 2026 | **[problem]** 有限显存下的超长输入 Prefill 同时受注意力算力和临时工作区限制。<br>**[gap]** 固定窗口丢长距离依赖，固定分块则不适应输入相关的语义边界。<br>**[approach]** 冻结 LLM、训练轻量边界预测器，以变长 chunk 粗选再路由到 token，交由 tiled GPU 或 SDPA CPU 后端。<br>**[evidence]** [§3.4/§4](https://arxiv.org/html/2510.24606) 的单张 24GB RTX 3090 上，4-bit Llama-3.1-8B 可跑到 100K，而稠密路径失败；Fig. 6 另比较 Prefill Attention kernel。<br>**[takeaway]** [正式稿 §§3.4、4.1](https://raw.githubusercontent.com/mlresearch/v306/main/assets/xiong26q/xiong26q.pdf) 的效率路径对长 prompt 做稀疏 prefill，质量评估后续生成仍走 dense decode；100K 是该配置的可运行长度，不是实测同一请求的 100K 加速比。 |

##### 如何以低代价筛块或筛 token 并真正跳算？

**同题辨析** · SpargeAttention 分阶段筛选，XAttention 采样反对角线，SALE 低位估分。相同保留比例下，非连续块可能让实际执行量大于逻辑选中量。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2025 | [SpargeAttention: Accurate and Training-free Sparse Attention Accelerating Any Model Inference](https://proceedings.mlr.press/v267/zhang25ch.html) | ICML 2025 | **[problem]** 长序列的稠密 Attention 即使在 Flash 风格实现里仍遍历大量低贡献 QK 块。<br>**[gap]** 仅按固定结构裁块依赖输入模态，完全计算分数后再稀疏又付出了 QK 成本。<br>**[approach]** 先用块内相似性和池化分数生成保守块掩码，再在在线 softmax 中用局部最大值跳过低贡献 warp 的 PV 更新。<br>**[evidence]** [§4.1 Table 1](https://raw.githubusercontent.com/mlresearch/v267/main/assets/zhang25ch/zhang25ch.pdf) 将稠密 attention 的理论工作量除以从 Q/K/V 到输出的实测耗时（含选块）：Llama-3.1、NIAH 128K 为 708.1 对 156.9 有效 TOPS，NIAH 得分为 0.909 对 0.907。<br>**[takeaway]** SpargeAttn 同时基于低位 SageAttention；4.51× 是 attention 接口的逆时延比，不是实际执行了 708.1 万亿次乘加，也不能仅归因于稀疏或当作服务吞吐。 |
| 2025 | [XAttention: Block Sparse Attention with Antidiagonal Scoring](https://proceedings.mlr.press/v267/xu25ag.html) | ICML 2025 | **[problem]** 长文本 prefill 减少注意力块之后，逐块找重要区域本身可能成新瓶颈。<br>**[gap]** 均值池化可能抹掉窄的高分部分，仅从最后一段 query 搜索又可能漏掉前部模式。<br>**[approach]** 从每块反对角线稀疏采样 QK 来估分，按累计注意力阈值选块，并交给块稀疏核。<br>**[evidence]** 256K 时 stride 16 和 8 相对 FlashInfer 的 dense FlashAttention 分别达到 13.5×、9.8× 的 prefill 注意力组件加速（[图 4–5、表 5](https://arxiv.org/html/2503.16428)）。<br>**[takeaway]** 该倍率包含选块和稀疏注意力计时而不是完整请求；保留比例和任务质量需要分别看。 |
| 2026 | [SALE: Low-bit Estimation for Efficient Sparse Attention in Long-context LLM Prefilling](https://proceedings.mlr.press/v306/ji26m.html) | ICML 2026 | **[problem]** 长文 Prefill 既要减少 QK/PV 工作，也要保留块内少量关键 token。<br>**[gap]** 仅靠块代表向量可能掩盖关键 token，而用高精度全量打分会抵消部分收益。<br>**[approach]** 用 4-bit QK 估计和逐头校准阈值选块，再用量化稀疏 Attention 计算保留块。<br>**[evidence]** [ICML §§4.3–4.4 Fig. 3、Table 4](https://raw.githubusercontent.com/mlresearch/v306/main/assets/ji26m/ji26m.pdf) 的 RTX 4090 平台（无 TP/CP）、Llama-3.1-8B、128K：32 层累计量化 208 ms、选块 2,562 ms、块计算 3,599 ms，合计 6,369 ms，对 FA2 的 24,731 ms 为 3.88×。<br>**[takeaway]** 只比保留块计算可得 6.87×，但整个过程达不到；论文指出约 8K 以下估分会吃掉节省时间，缺少高速 INT4 矩阵乘的硬件也未必受益。 |
| 2026 | [Token Sparse Attention: Efficient Long-Context Inference with Interleaved Token Selection](https://proceedings.mlr.press/v306/jo26a.html) | ICML 2026 | **[problem]** 长文 Prefill 的各层和各头需要不同 token，永久删除会阻断后层重新使用。<br>**[gap]** 固定稀疏率或不可逆 eviction 把后续需求约束在先前层的决定里。<br>**[approach]** 在选定层按头做动态 token 覆盖选择，将紧凑 QKV 送入现成 kernel，未选 token 仍沿残差路径保留供后层重选。<br>**[evidence]** [正式稿附录 A.4 Tables 10–11](https://raw.githubusercontent.com/mlresearch/v306/main/assets/jo26a/jo26a.pdf) 的单 A100、Llama-3.1-8B：128K 的完整 prefill 由 31.04 降至 24.35 s，8K 却由 0.68 升至 0.70 s；A6000 上的两点分别为 1.24× 和 0.86×。<br>**[takeaway]** 掩码只在 prefill 对当前层生效，未选 token 在残差流中保留；论文所有方法的 decode 都读完整 KV，在 128K、生成 128 token 的测例中 TPOT 同为 89 ms。 |

#### Decode and mixed phases: read fewer KV pages or amortize their selection

同样的候选页预算下，索引跨 head、跨步、跨 query 的摊销不同；TileSparse 还减少 Q-head × 页的实际 tile 计算。

##### 解码如何复用选页结果并减少历史读量？

**同题辨析** · LServe 区分头类型，Kascade 跨层复用，LycheeDecode 学习头选择。用突然切换引用位置的查询检验旧选择还能有效多久。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2025 | [LServe: Efficient Long-sequence LLM Serving with Unified Sparse Attention](https://proceedings.mlsys.org/paper_files/paper/2025/hash/cc8c6b9d89f7a898a29f58869b238e46-Abstract-Conference.html) | MLSys 2025 | **[problem]** 长序列 prefill 要少做 QK，而长序列 decode 往往要少从 HBM 读历史 KV。<br>**[gap]** 只优化 prefill 的动态稀疏不会降低 decode 的 dense 扫描，固定局部窗口又可能丢远距离信息。<br>**[approach]** 把 streaming head 的静态局部结构与 retrieval head 的动态分层选页统一到块稀疏执行路径。<br>**[evidence]** A100 上 Llama-3-8B、Minitron-4B 的 decode 吞吐平均较 vLLM 高 1.5×，论文另报部分模型和长度上的 prefill 对照（[MLSys §4.3，图 10–11](https://proceedings.mlsys.org/paper_files/paper/2025/file/cc8c6b9d89f7a898a29f58869b238e46-Paper-Conference.pdf#page=9)）。<br>**[takeaway]** [§5.3 Fig. 14、Table 6](https://proceedings.mlsys.org/paper_files/paper/2025/file/cc8c6b9d89f7a898a29f58869b238e46-Paper-Conference.pdf) 给出为何要摊销：128K 历史、4K 预算的选页本身 0.24 ms，已是稀疏 attention 0.12 ms 的两倍；另在 RULER 64K，选页每 1/4/16 步更新一次时得分为 86.2/85.6/83.2。 |
| 2025 | [Kascade: A Practical Sparse Attention Method for Long-Context LLM Inference](https://arxiv.org/abs/2512.16391) | arXiv 2025 (preprint; NOT MLSys 2026 main proceedings) | **[problem]** 每层都为长历史重新求 top-k 时，筛选 KV 的扫描会稀释稀疏注意力收益。<br>**[gap]** 只用全局统一集合忽略头间差异，而所有层独立求精确分数又重复大量工作。<br>**[approach]** 只在少量 anchor 层按头找精确 top-k，按离线选择的层/头映射让其他层重用位置，用 TileLang 实现索引和稀疏执行。<br>**[evidence]** H100 算子基准，历史 131,072、batch 64、10% top-k，表 3 用各层权重折算的 decode attention 相对 FA3 为 4.12×（[v2 §4，表 3](https://arxiv.org/html/2512.16391v2#S4)）。<br>**[takeaway]** 是在发起逐层执行时减少选取与读取，非释放同等比例 KV 容量；加权 kernel 结果不能当服务吞吐。 |
| 2026 | [LycheeDecode: Accelerating Long-Context LLM Inference via Hybrid-Head Sparse Decoding](https://arxiv.org/abs/2602.04541) | [ICLR 2026 Poster](https://openreview.net/forum?id=YWCHLdNGVU) | **[problem]** 让每层每头在 decode 重新找 top-k 会重复读长历史，而只看窗口会丢长距离信息。<br>**[gap]** 按固定层复用一个列表不能利用头之间的差异，粗划头角色也会产生训练和实际运行的落差。<br>**[approach]** 用 HardKuma 学 retrieval 与 sparse 头；前者刷新重要位置，后者复用其选择，由 TileLang 核执行。<br>**[evidence]** 固定 4,096 token 选择预算、128K 上下文、batch 1，端到端 decode 较全注意力快至 2.7×、较 TidalDecode 快 1.73×；单 A800 上 7× 是另一个全稀疏核实验（[§4，图 4–5](https://arxiv.org/html/2602.04541#S4)）。<br>**[takeaway]** 需要学习头角色，选出的历史改变注意力语义；不要把全稀疏核的数据用作混合头整模型倍率。 |
| 2026 | [Scout Before You Attend: Sketch-and-Walk Sparse Attention for Efficient LLM Inference](https://proceedings.mlr.press/v306/le26c.html) | ICML 2026 | **[problem]** 长上下文 Prefill/Decode 的动态掩码估计可能与实际 Attention 一样昂贵。<br>**[gap]** 单层独立确定重要块会重复分析，静态掩码又难覆盖输入变化。<br>**[approach]** 以 Hadamard sketch 低成本估分，借助跨层 deterministic walk 保留和更新候选块，用动态稀疏 kernel 执行。<br>**[evidence]** [ICML 正式稿 §4.3 Figs. 3–4](https://raw.githubusercontent.com/mlresearch/v306/main/assets/le26c/le26c.pdf) 在单 H200 BF16、Llama-3.1-8B、保留 10% key blocks 时，96K 的单层 prefill 与单层 decode 单步相对 FA2 分别为 3.84× 和 4.91×；≤32K 的 decode 仍慢于 Quest，64K 起反超。<br>**[takeaway]** Fig. 5 将 prefill 与随后 50 个 decode 步合在一起，不能用 Fig. 4 的逐层速度替代它； LongBench Table 7 用 80% 稀疏测质量，不能拼成同质量、整服务的吞吐结论。 |
| 2026 | [Tactic: Adaptive Sparse Attention with Clustering and Distribution Fitting for Long-Context LLMs](https://proceedings.iclr.cc/paper_files/paper/2026/hash/33f94d79acf71051d6a27f4d8889e20e-Abstract-Conference.html) | ICLR 2026 | **[problem]** 长文 Decode 的 Attention mass 随 query、head、layer 变化，固定选词数会同时浪费带宽和漏掉贡献。<br>**[gap]** 固定 Top-k 无法把 token 预算随注意力分布调节，逐 token 全量排序又贵。<br>**[approach]** 按 query 对 key cluster 排序，采样拟合分数分布以动态满足累计 mass 阈值，并对同组 query head 的候选取并集。<br>**[evidence]** [§5.3/Fig. 10–12](https://arxiv.org/html/2502.12216) 对全量 Attention 报告 Decode Attention 最高 7.29×，计入 Prefill 和聚类等开销后整次推理最高 1.58×。<br>**[takeaway]** 质量目标与动态预算应成对报告；更小的 Attention 时间不会等比例降低请求时间。 |
| 2026 | [TileSparse: Arithmetic-Intensity-Aware Sparse Attention for Compute-Bound LLM Decoding](https://icml.cc/virtual/2026/poster/61955) | ICML 2026 | **[problem]** MLA 和多 token 验证复用 K/V 时，Decode Attention 可能从 HBM 瓶颈转为 Tile 计算瓶颈。<br>**[gap]** 只选 K 页仍让所有 Q head 参与，按访存 token 数匹配预算不能代表算力成本。<br>**[approach]** 按算术强度约束联合选择 Q head 和 KV 页，将低贡献交互的预算转给更多关键页。<br>**[evidence]** [§5.4–5.5](https://raw.githubusercontent.com/mlresearch/v306/main/assets/wang26lx/wang26lx.pdf) 的 DeepSeek-V3-0324、LongBench、99% 全量分数点相对 ArkVale 节省 40.8% 理论计算预算；A100/vLLM 0.13 实测核心 Attention 时延降 34.7%，质量另在 H200 节点评估。<br>**[takeaway]** [Fig. 9](https://raw.githubusercontent.com/mlresearch/v306/main/assets/wang26lx/wang26lx.pdf) 中计入 estimate/select 后，LongBench 的 attention 算子相对 dense 是 3.99×，ArkVale 是 3.33×，两者的墙钟比约 1.20×；34.7% 只指核心计算段，并非去掉了同等比例的 KV 显存或请求延迟。 |
| 2026 | [CISA: Retrofitting Dense Attention Models with Chunk-Indexed Sparse Attention](https://arxiv.org/abs/2611.03200) | [ICLR 2027 · Accept](https://openreview.net/forum?id=UpR5uTu7JV&noteId=EpNGTysT1H) · Nov 2 稿 | **[problem]** 已有 dense checkpoint 的长上下文访问贵，但直接为每个 query 做 token 级精细打分同样耗时。<br>**[gap]** 重新训练 indexer 代价高，按位置独立查找还会浪费相邻 query 的检索与读页机会。<br>**[approach]** 按 KV 组从 dense keys 提取每 16 token 的 chunk 代表，用校准集选择代表构造；QShare 让相邻 prefill query 共用候选，选出的 page IDs 直接驱动原始 Q/K/V 上的 attention，不另建 gather 缓冲。<br>**[evidence]** Ultra NVFP4 的 Base/G=4 对照固定 4,096 输出的 MRCR200 总 token 吞吐 2.285×；单独四项质量评测均值 48.04→47.68，生成长度相对增 17.9%（[附录 B，表 7](https://arxiv.org/html/2611.03200)）。<br>**[takeaway]** 无需梯度更新不等于无需校准；质量、定长吞吐和自然结束时间是不同实验，长度校正不是实测延迟。 |

<a id="recover-omitted-attention-mass-or-make-host-resident-history-timely"></a>

#### Estimate the attention output without reading all values

目标是近似全量 attention 的输出，可显式修补遗漏质量，也可通过采样估计 PV；这不等同于让同一批 KV 更早到卡。

##### 不读全部 value 如何估计输出？

**同题辨析** · RESA 用预填充先验补偿未选部分，随机采样方法仍做完整 QK。前者关注先验漂移，后者关注估计方差与只节省 V 读取的上界。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [RESA: Bringing Back What Sparse Attention Ignores with Residual Estimation](https://proceedings.iclr.cc/paper_files/paper/2026/hash/89bd6217280d1417370c89ee493ba3c7-Abstract-Conference.html) | ICLR 2026 | **[problem]** decode 只让被选 KV 参与 softmax，会丢掉未选位置的总质量，在摘要或多跳任务尤甚。<br>**[gap]** 只增加 top-k 预算能召回一些信息，却抵消稀疏 KV 的访存节省。<br>**[approach]** 在 prefill 为未选部分提取低秩先验，decode 用轻量聚合器估计遗漏的权重及 value 贡献并并入输出。<br>**[evidence]** 限定准确率降幅在 2% 内，图 7b 的第一组相对 PSA 最高少用 33.2% KV 预算、attention 吞吐最高 1.23×，相对 Ada-KV 是另一组 28.7% 与 1.16×（[ICLR 图 7](https://proceedings.iclr.cc/paper_files/paper/2026/file/89bd6217280d1417370c89ee493ba3c7-Paper-Conference.pdf#page=10)）。<br>**[takeaway]** 补偿不是恢复逐 token 的完整 dense 结果；需要同时看质量容忍阈值、预处理成本与组件吞吐。 |
| 2026 | [Stochastic Sparse Attention for Memory-Bound Inference](https://proceedings.mlr.press/v306/lee26j.html) | ICML 2026 | **[problem]** 长文 Decode 的 Value-cache 读取受 HBM 限制，即便保留密集 QK 打分也是如此。<br>**[gap]** 固定 Top-k 丢弃分散的概率质量；全量 PV 则仍读取所有 Value 行。<br>**[approach]** 保留完整 QK 打分，对 softmax 概率做分层或系统采样，只 gather 被采中 V 行；给定这次 Q/K/V，估计的是完整加权和的无偏期望，而非每次都得到同一向量。<br>**[evidence]** [ICML §3 Table 3](https://raw.githubusercontent.com/mlresearch/v306/main/assets/lee26j/lee26j.pdf) 的单 RTX 6000 Ada、BF16 Llama-3.1-8B、30K 输入、batch 6、2048 输出，S²ANTA-flash（S=2048）的九批平均 decode 时间为 80.97 s，对 FA2 的 101.22 s；dense prefill 为 56.61 对 56.69 s。<br>**[takeaway]** 离线反复抽样可对照同一层的 dense PV 均值，但这不能证明同一次生成的 token 或整条输出分布相同；附带的 Bernoulli QK 分数估计也不是 Table 3 倍率的来源。 |

#### Make selected host KV ready before use

SparDA 的分界在跨层预测和预取时机。完整选页策略要评估质量；隔离传输收益时应回放同一组 block。

##### 主机 KV 如何赶上稀疏 attention？

**同题辨析** · SparDA 在前层预测主机侧需求，DisSparse 用低位键副本决定本轮从主机取哪些块。错取会占链路，漏取会让消费者等待，应同时给出浪费的字节和暴露等待。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [DisSparse: Pipelined Top-p Sparse Attention for Long-Context LLM Serving](https://arxiv.org/abs/2611.28522v1) | [NeurIPS 2026 · Poster](https://neurips.cc/virtual/2026/poster/148193) | **[problem]** 逐头按注意力质量阈值选页能适应分布变化，但页数不定会阻塞调度和主机读回。<br>**[gap]** 固定 top-k 便于预分配，却对尖锐分布读得过多，对平坦分布又漏掉上下文。<br>**[approach]** DisSparse 在解码端保留 INT4 键副本，以直方图选 top-p 块，双流重叠选块和层计算，从主机按需读回 FP16 历史。<br>**[evidence]** [§5](https://arxiv.org/pdf/2611.28522v1#page=9)与[图 10](https://arxiv.org/pdf/2611.28522v1#page=10) 两张 A100 40GB 分离预填充和解码，LongBenchV2 最长 32K，Llama-3.1-8B 与 Phi-3-mini 的峰值吞吐分别为稠密 vLLM 的 2×、2.5×。<br>**[takeaway]** 峰值包含可容纳批量的变化。双流实现关闭 CUDA Graph 后，小批量下稠密路径按 TPOT 约快 1.5×，需对齐图模式再比较选页代价。 |
| 2026 | [SparDA: Sparse Decoupled Attention for Efficient Long-Context LLM Inference](https://arxiv.org/abs/2606.04511) | [NeurIPS 2026 Poster](https://openreview.net/forum?id=ebgCEX65Tc) | **[problem]** 主存存放长上下文 KV 时，同层选页之后才发拷贝，会把链路等待暴露在注意力关键路径。<br>**[gap]** 不卸载不能缓解容量，普通 sparse-offload 即使减少读页仍有 select→fetch 的串行依赖。<br>**[approach]** 冻结 backbone，只训练跨层 Forecast 投影，前一层预测下一层 KV block，用持久化预取核与注意力计算重叠。<br>**[evidence]** 单 A100、MiniCPM4.1-8B、128K、batch 8 对作者的 Sparse-offload 路径 decode 最高 1.55×，NOSA-8B 在 96K、batch 16 为最高 1.34×（[附录 D，表 11](https://arxiv.org/html/2606.04511)）。<br>**[takeaway]** [§4、附录 D](https://arxiv.org/pdf/2606.04511) 的持久化 UVA 预取核会占 SM：CTA 太少则 KV 未就绪，太多则争抢 attention/FFN；要分开归因，就固定选页与 batch，扫 CTA 数、比较暴露的拷贝等待及层时延。 |

<a id="skip-ffn-channels-or-compress-experts-rather-than-select-history"></a>

#### Select or prune work inside the FFN

被删的是神经元、通道或权重块，并非路由目标或 KV 页。区分掩码预测、稀疏 GEMM、模型质量与真实权重读取。

##### FFN 的零值和低贡献通道能否转成批级跳算？

**同题辨析** · DIP 依赖输入，归因方法离线学习，统一布局处理静态与动态跳列。统计整个 batch 的非零并集，避免把单 token 零率当成跳算率。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2025 | [Efficient LLM Inference using Dynamic Input Pruning and Cache-Aware Masking](https://proceedings.mlsys.org/paper_files/paper/2025/hash/afd6374c7f2839cba22f537f15f4f760-Abstract-Conference.html) | MLSys 2025 | **[problem]** 移动端 SwiGLU 解码反复搬入大量 FFN 权重，闪存与 DRAM 的流量可能支配生成。<br>**[gap]** 预测器引入自己的内存和延迟，纯缓存淘汰则不利用近阈值激活的可替换性。<br>**[approach]** DIP 按当前输入裁剪，DIP-CA 给未缓存的权重对应激活施加小惩罚并与 LFU 配合。<br>**[evidence]** [MLSys §6.2 Table 2](https://proceedings.mlsys.org/paper_files/paper/2025/file/afd6374c7f2839cba22f537f15f4f760-Paper-Conference.pdf) 的 Apple A18 式 I/O 模拟（DRAM 60 GB/s、闪存 1 GB/s），Phi-3-Medium 的 DIP-CA 对从闪存流入 dense 权重少用 46% DRAM、估计吞吐高 40%，对应 PPL 损失约 0.1；不是手机真机 TPOT。<br>**[takeaway]** 质量实验与硬件模拟是两类证据，不能据此推断 NPU 计算时间或线上 TPOT。 |
| 2026 | [Attribution-based Sparse Activation in Large Language Models](https://proceedings.mlsys.org/paper_files/paper/2026/hash/29591f355702c3f4436991335784b503-Abstract-Conference.html) | MLSys 2026 | **[problem]** 现代致密激活 LLM 动态跳过神经元时，低幅值不一定意味着低输出贡献。<br>**[gap]** 逐神经元 Gradient×Output 忽略跨层依赖，逐步反传也不适合在线做。<br>**[approach]** 校正跨层 Gradient×Output，离线按层标注并学习预测 mask，分别以 FFN 神经元和 attention *整头* 为单位停用；不是按某个 query 选择历史页。<br>**[evidence]** [MLSys Tables 1、5](https://proceedings.mlsys.org/paper_files/paper/2026/file/29591f355702c3f4436991335784b503-Paper-Conference.pdf) 的 Phi-2/TruthfulQA 冷启动对照：激活率 30% 的延迟/显存是 1.06 s/7.91 GB，dense 为 1.59 s/13.76 GB，BLEU 从 33.9 到 26.8；保留 100% 却使用稀疏路径时为 2.86 s/24.39 GB。<br>**[takeaway]** 预测本身并不自动获利：低激活率才有机会省下权重加载；对照 sparse-100% 与 dense 已能看到索引和稀疏格式代价，这组不是常驻服务的每 token 时延。 |
| 2026 | [oFFN: Outlier and Neuron-aware Structured FFN for Fast yet Accurate LLM Inference](https://doi.org/10.1145/3779212.3790194) | ASPLOS 2026 | 在 ReLU 化模型中，一个 token 的零神经元未必在整个 batch 都为零。[作者团队说明](https://computing.sogang.ac.kr/en/community/news/detail/243)用两种统计量静态重排 FFN 权重：把经常出现 outlier 的输入维度聚在一起用于预测，把激活频率相近的输出神经元聚在一起选择计算路径；这是神经元稀疏，不是 MoE 专家路由。[机构摘要](https://scholarworks.sogang.ac.kr/item/a1927bac-bcfa-480b-a782-0f4211f38aea)分报 FFN 层与端到端加速，未核定稿前不录倍率；要看 batch 增大后还能跳过哪些整块，以及误判对任务质量的影响。 **[full-text pending]**<br>**待核问题** 随 batch 增大，仍可整组跳过的神经元比例如何变化？预测成本和权重重排是否包含在 FFN 计时中？ |
| 2026 | [Unified Static–Dynamic Pruning for Efficient LLM Inference](https://doi.org/10.14778/3836663.3836665) | PVLDB 2026 | **[problem]** 带宽受限 Decode 要同时利用权重永久稀疏和输入相关的激活稀疏。<br>**[gap]** 只有静态剪枝容易出现质量急降；只报告联合稀疏率不能证明能够在 GPU 跳过载入。<br>**[approach]** 以 Tiled-CBC 统一布局支持静态位图和动态跳列，为 Prefill/Decode 分别提供 SpMM/SpMspV。<br>**[evidence]** [§5.3、§5.5](https://arxiv.org/html/2607.21985) 在 A10G/L4 的 Decode kernel 对 SpInfer 平均 1.24×/1.37×；Llama-2-7B 中等稀疏率的整模型 TPOT 比较另报平均 1.34×。<br>**[takeaway]** 算子节省不会等比传给整模型，计算密集 Prefill 甚至不一定赢 dense cuBLAS。 |
| 2026 | [Channel Selection for Mixture-of-Experts Decoding Needs No Calibration Data](https://arxiv.org/abs/2610.37386) | arXiv 2026 (preprint; Oct 28 announcement; author code) | **[problem]** MoE 已经选了逻辑专家，但低批 decode 仍会从 HBM 读入该专家大量 FFN 通道。<br>**[gap]** 激活阈值经校准后，换模型或输入的实际读量仍会漂移；固定 top-k 也不能弥补粗糙的排序。<br>**[approach]** 保持原 MoE 路由，用从权重构造的 ternary sketch 和低秩校正为专家内通道排序，再按 token 执行定预算 top-k。<br>**[evidence]** RTX PRO 6000 Blackwell 上，对调优的 vLLM、同一逻辑 router，三个模型 batch 1 的 MoE block 快 1.60–1.90×；17.8% routed-expert 读量时，论文表 1 的平均相对准确率为 98.1%（[§6，图 7](https://arxiv.org/pdf/2610.37386#page=9)）。<br>**[takeaway]** [附录 Table 22 与 Same outputs](https://arxiv.org/pdf/2610.37386) 中快速核与作者 reader 的 25,606 个通道选择均吻合，这验证实现而不是对 dense 无损；128 入/64 出、Qwen3-Thinking 的整模型 decode 在 batch 1 为 1.36×，到 batch 128 只剩 1.00×。 |

#### Compress expert weights before inference

PuzzleMoE 合并权重并让内核直接读取打包后的表示；它不是同一 checkpoint 上逐 token 少选若干通道。对照[量化与压缩](quantization-compression.md)核对权重误差和解包成本。

##### 专家权重如何在推理前压缩？

**同题辨析** · PuzzleMoE 区分共享冗余权重与特化元素，[ULMoE](quantization-compression.md#任意位宽如何转成硬件能执行的乘法) 把专家尺度编码对齐到分组矩阵乘的读取单元。把掩码、指数编码和专用解码计入有效压缩率，同时检查冷门专家质量。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [PuzzleMoE: Efficient Compression of Large Mixture-of-Experts Models via Fine-Grained Expert Merging and Bit-packed Inference](https://proceedings.mlr.press/v306/zhao26ay.html) | ICML 2026 | **[problem]** MoE 权重占用和读带宽过大，而按整专家合并可能损失过多专长。<br>**[gap]** 细粒度合并比整专家合并更灵活，但若合并掩码和解包代价大就无法转化为 Decode 吞吐。<br>**[approach]** 双掩码共享冗余权重、保留特化元素，用指数字段重编码及专门 decode GEMM 直接消费 bit-packed 权重。<br>**[evidence]** [Fig. 6/附录 A.2](https://arxiv.org/html/2511.04805) 的 8×RTX5090、Mixtral-8×7B、50% 压缩，固定输入/输出长度扫掠相对未压缩模型最高 1.80×，表 3 的 Qwen3 另有 AIME 分数损失。<br>**[takeaway]** [Table 3、Fig. 6、附录 A.2](https://raw.githubusercontent.com/mlresearch/v306/main/assets/zhao26ay/zhao26ay.pdf) 中 Mixtral 50% 压缩的 1.80× 峰值来自短 prompt（16 入/128 出）；Qwen3-MoE 的另一组 25% 压缩的 AIME25 分数为 61.5，对照 dense 为 72.9，不能给前一配置充作质量证据。 |

<a id="skip-whole-layers-or-prune-input-tokens-before-upper-layers"></a>

#### Skip layers while maintaining serving state

##### 跳过层以后如何维护服务状态？

**同题辨析** · [vSkipper 算法 1](https://arxiv.org/html/2609.37062#S3.SS1) 的 Project-Only 行不读本层历史，仍写自己的 K/V 供后续 token 使用，并用轻量投影替代 MLP。与下节 TokenGate 不同，省掉一次读并不释放一个缓存位置。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [vSkipper: Translating Dynamic Layer Skipping into LLM Serving Gains](https://arxiv.org/abs/2609.37062) | arXiv 2026-09 (preprint) | **[problem]** token 按层跳过减少 FLOPs，却会把连续批打散，令小 GEMM 和动态 CUDA Graph 开销抵消收益。<br>**[gap]** 原始 FlexiDepth 没给 serving runtime 稳定的形状，轻载时即使跳层也可能仍要流过同样的权重。<br>**[approach]** 用 token 分组、固定形状图和保留 KV 的 projection-only 路径接入 SGLang，按可节约的工作量决定是否启用。<br>**[evidence]** [表 2、4](https://arxiv.org/html/2609.37062#S4.T2) 在单 A100、GSM8K、0.95×Q* 下用 `ignore_eos` 逐请求固定输出长度而非内容，六组配对的平均 E2E 低 36.8%，整批完工时间仅短 1.4%；CoQA 的饱和吞吐无明确改善。<br>**[takeaway]** [附录 G 表 11](https://arxiv.org/html/2609.37062#A7.T11) 同负载改为自然停止，基座 + SGLang 换成 FlexiDepth + vSkipper 后，平均输出 116→330 token，平均 E2E 22.4→38.2 s；这是单次整栈对照，不能归因于运行时退化。 |

#### Prune tokens before the upper layers

##### 哪些 token 不再需要进入高层？

**同题辨析** · [TokenGate 实验](https://arxiv.org/html/2610.26754#A3) 关闭了事后裁剪低层 KV 的选项，只有门控之后的层缩短序列；SieveServe 在 ViT 之后、LLM prefill 之前裁剪，各 LLM 层共享同一长度。比较缓存占用要逐层数 KV 项，不能直接比删减率。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [TokenGate: Adapting LLMs for Fast and Memory-Efficient Prefill with Learned Token Pruning](https://arxiv.org/abs/2610.26754) | arXiv 2026 (preprint) | **[problem]** 长上下文中部分输入 token 在高层继续消耗 Attention、FFN 和 KV，即使对任务贡献有限。<br>**[gap]** 推理时用固定阈值或训练无关的重要性筛选，可能在不同任务和模型中误删关键输入。<br>**[approach]** 训练带 LoRA 的中间层门控，并用 token-gated attention 让重要性得到梯度；推理在上层停止被删 token 的计算和 KV 建立。<br>**[evidence]** [附录 D.3 表 3](https://arxiv.org/html/2610.26754#A4.SS3) 中，单 A100、B=1、Qwen3-1.7B 在 16K NIAH 上较任务微调的全上下文对照 TTFT 加速 11.3×，另测 32K–128K 外推。<br>**[takeaway]** 这是训练过的剪枝，不是给已有 checkpoint 换内核；单请求 NIAH 不能证明在线批处理或复杂长文同样受益。 |
| 2026 | [SieveServe: Adaptive Visual Token Pruning for Reliable and Efficient Multimodal LLM Inference](https://aclanthology.org/2026.emnlp-main.648/) | EMNLP 2026 Main (ACL Anthology, October) | **[problem]** 高分辨率视觉请求抬高 ViT/Prefill 成本并堵塞在线队列。<br>**[gap]** LLM 中途删 token 会让层间 block table 不一致，只在 Decode 删 KV 又不减 Prefill。<br>**[approach]** 综合 query 难度与图像信息密度控制裁剪；[图 8](https://aclanthology.org/2026.emnlp-main.648.pdf#page=8) 中，消除固定 HoloV 在 WildVision 2 QPS 下 62 次 OOM 回退的是 4K 上限，DIG 另管误删风险。<br>**[evidence]** [§4.3 图 6](https://aclanthology.org/2026.emnlp-main.648.pdf#page=6) 以基线 TTFT 的 1.0× 为 SLO，4×A100、DP4 下 WildVision / ShareGPT-4o 的最大可持续吞吐为原 vLLM 的 2.7× / 2.2×；[表 2](https://aclanthology.org/2026.emnlp-main.648.pdf#page=5) 另验两种模型、八项任务的准确率保留 ≥95%。<br>**[takeaway]** [图 7](https://aclanthology.org/2026.emnlp-main.648.pdf#page=8) 中 WildVision 从 6 升至 16 QPS，E2E 加速从 1.3× 增至 4.6×，含排队缓解，不是单请求 kernel 收益。 |

*Full-text pending entries are not used to support comparative speed claims.*
