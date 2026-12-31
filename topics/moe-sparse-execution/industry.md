# MoE 与稀疏执行 · 工业实现

[← 专题入口](../moe-sparse-execution.md) · [组织与固定平台](platform.md) · [研究问题与论文](papers/README.md)

[固定平台实验](platform.md#固定平台实验) · [组织资源](platform.md#组织资源--公开-mod) · [同题对照](papers/README.md#同题对照) · [问题速查](papers/README.md#问题速查)

**一次路由后，最慢的 rank 在等数据、算专家，还是处理填充行？**

双卡 910B2 开启专家并行（EP），日志仍是 `ALLGATHER`。这一层可能连一次 all-gather 都没发。先跟[一个 token](#双卡上一个-token-怎样回到原位)，再用 [CPU 重放](platform.md#cpu-复现一次分发和归并)或[真实请求记录](platform.md#双卡-ep-筛选与请求配对)检查猜想。

[执行链](#open-source-ecosystem) · [vLLM](#vllm-从门控到回传) · [vLLM-Ascend](#vllm-ascend-从通信选择到专家计算) · [稀疏注意力](#稀疏注意力要跟到哪一页) · [路由重放](#热点能否解释慢层先做受控路由再恢复真实分布) · [企业与社区](#industry-practice--engineering-developments) · [服务验收](#from-a-layer-trace-to-a-serving-claim)

## Overview & principles

### 双卡上一个 token 怎样回到原位

沿固定版 vLLM `v0.32.0` 与 vLLM-Ascend `v0.32.0rc1` 读 Qwen3.5 的文本 MoE 层。取 TP2、DP1、PCP1、PP1、EP2、线性放置、256 个路由专家。关闭序列并行、LoRA 和负载重排，取 BF16，共享专家按 TP 切分，路由专家在输出端乘权。下面把 k 缩到 2、输出缩成一个分量方便手算。实际 k 读模型配置。

1. **门控**　[模型选中稀疏 MLP](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/model_executor/models/qwen3_5.py#L167-L179)，[工厂拿到 gate](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/model_executor/models/qwen3_next.py#L191-L244)。[入口](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/model_executor/models/qwen3_next.py#L246-L275)把输入 X 直接传给 `router_logits`。到 [Ascend runner](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/fused_moe/fused_moe.py#L445-L491) 做投影，才得到每行 256 个分数。设 softmax 后最大的两项是逻辑专家 3 和 130，概率为 0.6、0.2。只保留这两项再除以 0.8，路由权重为 0.75、0.25。
2. **放置**　[逻辑 ID 与物理映射](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/fused_moe/routed_experts.py#L627-L680)决定用哪份权重，再查[本地表](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/model_executor/layers/fused_moe/expert_map_manager.py#L61-L86)。此例物理号与逻辑号相同，两卡查询结果分别为 `[3,−1]`、`[−1,2]`。−1 表示本卡不持有，第二张卡从本地槽 2 读专家 130。
3. **分发**　两卡已有同一批 X。[准备阶段](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/fused_moe/prepare_finalize.py#L436-L489)跳过 DP、PCP 收集。[本地分发](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/fused_moe/token_dispatcher.py#L419-L454)按专家范围排出各自要算的行，保留逆排列，把非本地系数置零。两条有效分配只来自一个 token。
4. **专家计算**　[每个专家的行数 M](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/fused_moe/moe_comm_method.py#L156-L184) 决定各组矩阵形状。设 H 为隐藏宽度，I 为专家中间宽度。对 SwiGLU，[第一组矩阵乘](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/fused_moe/routed_experts.py#L227-L243)生成门和上投影，宽度从 H 到 2I。[激活相乘](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/fused_moe/moe_mlp.py#L69-L119)后剩 I，[第二组矩阵乘](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/fused_moe/routed_experts.py#L290-L307)投回 H。设两个专家返回 2 和 6。
5. **归并与同步**　[逆排列按原权重相加](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/fused_moe/token_dispatcher.py#L456-L464)，两卡各贡献 1.5。假设共享专家经过独立门控，两卡的部分和分别为 0.2 和 0.3，[支路汇合](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/fused_moe/fused_moe.py#L211-L242)后是 1.7 和 1.8。[最后一次 TP all-reduce](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/register_custom_ops.py#L153-L181) 才得到 3.5。计时到下一层能读这个结果。

**换成分片输入，还能这样算吗？** 开启 MoE 序列并行后要重查 [EP 收集](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/fused_moe/prepare_finalize.py#L396-L434)与 [reduce-scatter](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/fused_moe/prepare_finalize.py#L524-L554)。走 MC2 或变长 all-to-all 时，路由分支已经归约，TP 共享分支可能要单独归约。若仍对总和再做一次 all-reduce，结果就会重复。

**换表能让最慢的卡提前结束吗？** 另做一个 CPU 试验，模拟按分配逐行发送的变长 all-to-all。源 0 送来刚才的 token，源 1 另有一个 token 选 8、9。源为行、目的为列，发送矩阵 `[[1,1],[2,0]]`。把专家 3 和 131 的槽及权重互换，发送矩阵变为 `[[0,2],[2,0]]`。最忙目的端从 3 行降到 2 行，跨卡却从 3 条增到 4 条。若每行是 4,096 个 BF16 数，单程远端激活从 24 增至 32 KiB。换成按 token 和目的 rank 去重，两种表却都只需发送 2 份，即 16 KiB。这里都没计回传、元数据或填充。用 [CPU 算例](platform.md#cpu-复现一次分发和归并)核对，再看哪段真正挡住下一层。

<details>
<summary>从分配数到传输量 · 相同的收发矩阵，远端向量可以相差一倍</summary>

先跟一个 token。门控给出逻辑专家和系数，放置表把每条分配落到物理副本，dispatch 把激活送过去。接收端按本地专家分组，完成两次矩阵乘法和中间激活。combine 把贡献送回源端，按原 token 归并。普通输出加权模型中，某条路由的系数只生效一次。共享专家有独立的输入和完成时刻，换出到主存的权重还要赶在第一次读之前就绪。

**知道收发矩阵，能算出传了几份激活吗？** 两个 rank 各有两个 token，专家 0、1 在左，2、3 在右。两个源都按下表路由。每个专家都算两行，两组的「源 × 目的」分配矩阵也同为 `[[2,2],[2,2]]`。

| 每个源的两个 token 分别选谁 | 每源发往对端的分配 | 每源涉及的远端 token | 允许按 token 和目的 rank 去重时，全组远端激活向量 |
|---|---:|---:|---:|
| `(0,1)`、`(2,3)` | 2 | 1 | 2 |
| `(0,2)`、`(1,3)` | 2 | 2 | 4 |

这个差值只在相应的打包规则下成立。若逐条分配发送，两组都传 4 份。实际再看节点内转发、scale、ID、填充和链路计数。**只存专家直方图，甚至存了收发矩阵，也无法重放同一 token 的路由组合。** 最小记录应包含源 rank、步、层、有效行掩码、token 行号、按槽配对的 `topk_ids/weights`、当步生效的放置版本和传输布局。不要用内容相同的词表 ID 代替行号。

</details>

<details>
<summary>路由、放置、搬运与驻留的边界，另一个对齐行数反例</summary>

A routed MoE layer can be read as **router → physical expert assignment → token dispatch → local expert GEMMs → weighted combine**. The shared-expert path, if the model has one, has its own work and may overlap or fuse with the routed path. Keep four questions separate:

| Question | What changes | First signal to measure |
|---|---|---|
| Which expert should a token use? | The router selects logical experts and weights. Substituting a different expert, dropping a route or changing the router is a model/quality decision, even if the expert weights are unchanged. | Logical top-k agreement, routing weights and task quality. |
| Which replica should execute a selected expert? | Expert placement and EPLB change the physical rank/slot map. Copying the same expert preserves logical routing, but changes memory use, traffic and potentially numerics through changed execution order. | Per-layer physical and logical load, peak rank vs median, relocation bytes and version-commit stall. |
| How do the activations reach the expert and return? | EP can use all-gather/reduce-scatter, all-to-all or an integrated fused path. The receiver groups rows for compute; returning expert contributions must restore token order and apply routing weights exactly once, not necessarily inside the combine operator. | Actual operator, padding, rank-local and remote bytes, dispatch-ready and combine-drained timestamps. |
| Can experts be resident when needed? | Whole-expert offload moves weights between host and device; this is not KV offload or token dispatch. Prediction and prefetch change how much of the miss is exposed. | Weight miss bytes, ready-before-use wait, device slots and reserved HBM. |

**Why equal batch size is not an equal MoE benchmark.** With top-2 routing over four experts, 32 real tokens make 64 routed rows. If a hypothetical kernel rounds each active expert to 16 rows, distributions `[16,16,16,16]` and `[31,31,1,1]` produce 64 and 96 scheduled rows. Neither count tells you how many bytes cross ranks: that depends on expert placement and transport packing. Measure logical assignments, real/padded rows, and fabric bytes separately.

Sparse attention has a different contract: it chooses **history positions**, not FFN experts. Index selection, gather/tiling, sparse execution and output-quality changes are distinct. Use the [Kernel map](../attention-fusion-map.md) for how the operator runs and [KV Cache](../kv-cache-memory.md) for where the selected state resides.

</details>

### Diagnose a slow MoE layer

同一步、同一层，先把各 rank 的最后一次写和下一层的第一次读对齐。最先进入集合通信的卡可能等得最久。

| 手里有什么 | 下一次只换什么 | 预期能分辨什么 |
|---|---|---|
| 逻辑 top-k、系数和物理表 | 只换同预算静态表 | 最忙 rank 的有效行和完成时刻是否一起转移。若热点只在校准窗消失，做[第二窗检验](platform.md#用两个窗口检验放置)。 |
| 每个源 token 的目的集合 | 固定逻辑组和后端，换 rank 到设备的绑定 | 按后端的去重规则算载荷，再看经过哪些链路。核对双向字节、最后发送方与首块就绪时间。 |
| 每专家有效行和对齐行 | 固定总 M、N、K、精度和权重驻留，只改变 M 在各组的分布 | 很多小组会增加补齐量。单测 GMM 后，看最晚归并和整个 step 是否也变快。 |
| 路由、共享、迁移三条时间线 | 固定图档位，关闭一项重叠 | 副流是否在主流等待前完成。若重叠更多而整步更慢，检查带宽争用和额外同步。 |

<details>
<summary>按 trace 症状选对照 · 路由、链路、小矩阵、专家换入与质量分叉</summary>

同样是「某个 rank 慢」，可能是它收到的有效行最多，也可能只是它最先到达 collective、等别人最久。先在同一层、同一 decode step 对齐各 rank 的时间线，再选下面的一条做实验。这里的“行”是一条 token→expert 分配，不等于用户 token、链路报文或 GEMM 的对齐行。

| Trace 上的症状 | 可区分的原因；最小对照 | 去哪里找相关工作 |
|---|---|---|
| 有的 rank 最晚完成 FFN；平均路由看似均匀 | 分层还原逻辑 expert → 物理 slot → rank 的有效行数。固定 top-k 与权重，重放原映射和一个静态重排；若尾部转移到别的 rank，再考察复制/迁移。若两层的热点 rank 对调，把两层加总会制造「均衡」。 | [副本预算](papers/02-placement.md#replica-budget-and-hardware-aware-placement) · [动态迁移](papers/02-placement.md#fast-demand-changes-and-live-relocation) |
| 各 rank 的有效行相近，dispatch 或 combine 仍有长尾 | 重建源 rank × 目的 rank 的行数矩阵；再看每条链路的实发字节、最晚发送方、接收完成和可消费时间。固定矩阵换 transport 区分带宽与打包成本；固定传输比较先到 tile 是否真能启动 GEMM。 | [拓扑/拷贝](papers/01-routing.md#transport-topology-copies-and-buffer-layout) · [就绪与重叠](papers/01-routing.md#readiness-overlapping-communication-and-tile-scheduling) |
| 通信不慢，但 decode 的 routed FFN 占时随 batch 大幅波动 | 同样的有效行可集中在少量专家，也可散成许多小 M。逐专家记 M、对齐后的行数、所选 grouped GEMM 和 shared expert 时间；先用已驻留权重与捕获的行分布做本地 replay，再测同一负载的 step。 | [按负载选 grouped GEMM](papers/01-routing.md#grouped-gemm-shape-and-weight-streaming) · [算子专题](../kernels-compilers.md) |
| 热专家已均衡，TTFT 却随并发突增 | 区分 expert miss 暴露的等待与副本挤走 KV 后的排队、驱逐、重算；固定 HBM 总额，依次比全驻留、固定 offload、弹性分区，并给出各方案可用 KV 块数。 | [按需取专家](papers/03-offload-1.md#cache-and-fetch-the-selected-expert-before-use) · [专家与 KV 竞争 HBM](papers/03-offload-1.md#give-expert-hbm-back-to-kv-and-recurrent-state) |
| 传输和 FFN 都变快，但模型输出、长度或任务分数变了 | 分开查逻辑 top-k、路由权重、选中专家内的通道与 weight format；同权重的物理副本不是用另一专家替代。固定输出长度测系统，另用自然停止测完成时间和质量。 | [改路由](papers/01-routing.md#routing-changes-to-trade-quality-for-less-work) · [改表示或替换专家](papers/03-offload-2.md#reduce-bytes-with-compression-or-change-the-executed-expert) · [条件计算](papers/04-sparse-1.md#sparse-attention--conditional-compute-28) |

**一个可以手算的反例。** 两个 rank 各产生 4 个 token，top-1，E0 在 rank 0、E1 在 rank 1。按「源 rank × 目的专家」记行数，`[[4,0],[2,2]]` 与 `[[2,2],[4,0]]` 都给 E0/E1 分配了 6/2 行，慢专家、逻辑直方图甚至每个 rank 的 GEMM shape 都一样；但非对角线之和分别是 2 和 6。对按目的地发送的无填充 top-1 实现，第二组在 dispatch 中要跨 rank 发送三倍的有效向量；若实际用 AllGather、固定容量缓冲或带 padding，**线上字节不必三倍**。直方图定位不了链路，反过来高 GB/s 也证明不了请求在等这条链路。

</details>

## Open-source ecosystem

### 上游与跨平台资料

读同一层时先标版本。北京时间 2027-01-01，首轮主线取自 [vLLM `051b29b`](https://github.com/vllm-project/vllm/commit/051b29b9ed79ed25ddad64805c4afecc90df9502) 和 [vLLM-Ascend `51133d9`](https://github.com/vllm-project/vllm-ascend/commit/51133d998eea2dbfb16d14cadbcc75c7df652dd5)。精修时另核 [vLLM `362c923`](https://github.com/vllm-project/vllm/blob/362c923f3a48dcd3f3b6312e13326ef18b737149/vllm/model_executor/layers/fused_moe/runner/moe_runner.py#L994-L1027)。两次 Core 快照中所查的门控、分派、DeepEP V2、DBO、EPLB 和索引器文件一致。Ascend 的 [CI 配套提交](platform.md#先分清版本和分支)另列，两个 main 未做配套安装。

<details>
<summary>运行前核对 · 固定版、发布版和设备实际加载的组件</summary>

| 要复查的环境 | 先确认的边界 |
|---|---|
| [固定平台](../README.md#固定实验平台) | [vLLM v0.32.0](https://github.com/vllm-project/vllm/releases/tag/v0.32.0) `5df63a7` 与 [vLLM-Ascend v0.32.0rc1](https://github.com/vllm-project/vllm-ascend/releases/tag/v0.32.0rc1) `24487f4`。下文称「固定版」。双 910B2 的验证入口见[固定平台实验](platform.md#固定平台实验)。 |
| 已发布的上游版本 | [vLLM v0.36.0](https://github.com/vllm-project/vllm/releases/tag/v0.36.0) 可核对 DeepEP V2 的两个独立开关。昇腾预发布版 [v0.35.0rc2](https://github.com/vllm-project/vllm-ascend/releases/tag/v0.35.0rc2) 配 vLLM v0.35.0，CANN 基础镜像为 `9.3.0_20261222201300`，ops-transformer 为 9.3.0 的 20261217 构建。须分别记版本、SoC 和算子包。 |
| 设备上真正跑的版本 | 启动日志核对包路径、提交、runner、量化格式、图模式、EP 成员和拓扑。逐层核对 router、通信类、专家实现、共享分支和实际算子。下文数字来自所引作者的特定对照或标明条件的算例，无本页设备实测。 |

</details>

<details>
<summary>历史版本索引 · 各后端的官方指南、源码与适用范围</summary>

以下资料按各自的标签、提交或 PR 判读。除单独标注时间的条目外，主线和 PR 状态核至北京时间 2026-12-30 05:24。固定平台实验仍按上方版本复核。

| Implementation | First-party reading path | Gate or pitfall to record |
|---|---|---|
| vLLM EP · DeepEP V2 | [Deployment and backend matrix](https://github.com/vllm-project/vllm/blob/a4050053a9d21a1cc4f53c57da65ed018fb0e600/docs/serving/expert_parallel_deployment.md#backend-selection-guide) · [DeepEP V2 communicator](https://github.com/vllm-project/vllm/blob/a4050053a9d21a1cc4f53c57da65ed018fb0e600/vllm/distributed/device_communicators/all2all.py#L1226-L1293) · [prepare/finalize](https://github.com/vllm-project/vllm/blob/a4050053a9d21a1cc4f53c57da65ed018fb0e600/vllm/model_executor/layers/fused_moe/prepare_finalize/deepep_v2.py#L166-L229) | Record transport and fused MoE backend separately; a megakernel can own dispatch/combine itself. The V2 wrapper buckets receive capacity and retains a handle per microbatch; enabling CPU count synchronization is incompatible with capture. Check the requirements of the installed DeepEP release as well as the integrator. |
| vLLM EPLB | [Load aggregation and rearrangement](https://github.com/vllm-project/vllm/blob/a4050053a9d21a1cc4f53c57da65ed018fb0e600/vllm/distributed/eplb/eplb_state.py#L1046-L1114) · [EPLB deployment notes](https://github.com/vllm-project/vllm/blob/a4050053a9d21a1cc4f53c57da65ed018fb0e600/docs/serving/expert_parallel_deployment.md#expert-parallel-load-balancer-eplb) | This path converts physical counters back to logical-expert load and aggregates across ranks. Move weights and publish a compatible map before executing it; router outputs are not rewritten by the load aggregation. Replica slots consume memory that could otherwise hold KV. |
| vLLM-Ascend / CANN | [SoC policy](https://github.com/vllm-project/vllm-ascend/blob/65278fbc5d0254edca06301638577800bd054eef/vllm_ascend/device/hardware_profile.py#L434-L488) · [communication selection](https://github.com/vllm-project/vllm-ascend/blob/65278fbc5d0254edca06301638577800bd054eef/vllm_ascend/ascend_forward_context.py#L366-L516) · [MC2 dispatch metadata](https://github.com/vllm-project/vllm-ascend/blob/65278fbc5d0254edca06301638577800bd054eef/vllm_ascend/ops/fused_moe/token_dispatcher.py#L254-L288) · [CANN dispatch ABI](https://gitcode.com/cann/ops-transformer/blob/2fb644d4a0417c15995a9c09f71888f2604cfd00/mc2/moe_distribute_dispatch/README.md) | On the pinned upstream snapshot, the router path can select AllGather, AllToAll, MC2 or Fused MC2. Staged MC2 passes dispatch-produced expert counts/scales and combine metadata downstream. Fused support depends on model, SoC, precision, actual operator build and graph shape, not a flag alone. |
| Ascend EPLB and offload | [EPLB policy, static placement and communicator](https://github.com/vllm-project/vllm-ascend/blob/65278fbc5d0254edca06301638577800bd054eef/docs/source/user_guide/feature_guide/expert_parallelism_load_balancer.md) · [offload and DSpark pool gates](https://github.com/vllm-project/vllm-ascend/blob/65278fbc5d0254edca06301638577800bd054eef/docs/source/user_guide/configuration/additional_config.md#expert_offload_config) · [graph eligibility](https://github.com/vllm-project/vllm-ascend/blob/65278fbc5d0254edca06301638577800bd054eef/vllm_ascend/distributed/expert_transfer/expert_offload_manager.py#L550-L602) | A2 has zero redundant experts in this guide. HIXL auto-selection requires compatible bindings on all EPLB ranks; startup may choose Gloo CPU staging, but does not silently fall back after a live HIXL failure. Single-device offload is a separate 950/MR V2 path without EP; normal routing stays native unless the optional **lossy** DSpark expert pool is enabled, with its own graph restrictions. |
| SGLang | [DeepEP mode selection](https://github.com/sgl-project/sglang/blob/17f75650225b8be206dac66ca6f628fb5ba25f7a/python/sglang/srt/layers/moe/token_dispatcher/deepep.py#L1325-L1333) · [low-latency dispatch completion](https://github.com/sgl-project/sglang/blob/17f75650225b8be206dac66ca6f628fb5ba25f7a/python/sglang/srt/layers/moe/token_dispatcher/deepep.py#L951-L1009) | The dispatcher resolves the mode from the actual batch's extend state, not simply from a deployment's name. A dispatched buffer is not ready for GEMM until its receive hook or stream wait has run. |
| vLLM `v0.36.0` · auto | [Backend matrix](https://github.com/vllm-project/vllm/blob/v0.36.0/docs/serving/expert_parallel_deployment.md#L34-L45) · [Topology and availability](https://github.com/vllm-project/vllm/blob/v0.36.0/vllm/config/parallel.py#L111-L174) · [Model and draft checks](https://github.com/vllm-project/vllm/blob/v0.36.0/vllm/config/vllm.py#L1198-L1252) | Non-elastic EP can select one-sided FlashInfer on GB200/GB300/VR200 or a single eligible HGX B200/B300 node. Missing support, LoRA, an explicit MoE backend or mismatched target/draft expert counts or top-k can send `auto` back to `allgather_reducescatter`. Check for a self-dispatching backend before timing that collective. |
| TensorRT-LLM `v1.4.0rc8` · Wide EP | [Per-layer planning and limits](https://github.com/NVIDIA/TensorRT-LLM/blob/v1.4.0rc8/examples/wide_ep/ep_load_balancer/README.md#L275-L311) · [Mode selection](https://github.com/NVIDIA/TensorRT-LLM/blob/v1.4.0rc8/tensorrt_llm/_torch/moe/fused_moe/moe_load_balancer.py#L1341-L1385) · [Physical routes and ready flags](https://github.com/NVIDIA/TensorRT-LLM/blob/v1.4.0rc8/tensorrt_llm/_torch/moe/fused_moe/per_layer_dynamic_eplb/layer.py#L344-L378) | Standard online EPLB refreshes a few layers from historical counts. `per_layer_dynamic` uses this pass’s routes and copies hot experts to helper slots over NVLink. The RC guide specifies NVFP4, `MEGAMOE_CUTEDSL`, SM100/103/107 in one NVLink multicast domain, attention DP and even EP 2–32. This mode disables decode graphs and excludes MoE TP > 1, PP and smart routing. The [adaptive prototype](https://github.com/NVIDIA/TensorRT-LLM/blob/v1.4.0rc8/examples/wide_ep/ep_load_balancer/README.md#L347-L353) compares copy cost with expected savings over the remaining decode steps. |
| ROCm MoRI `v1.2.6` · two nodes | [MegaMoeInternodeOp and rail bytes](https://github.com/ROCm/mori/blob/v1.2.6/python/mori/ops/mega_moe/README.md#L128-L194) · [Per-call bucket](https://github.com/ROCm/mori/blob/v1.2.6/python/mori/ops/mega_moe/internode/op.py#L369-L420) | On 2 × 8 MI355X with Pollara, each rank exchanges rows with its matching peer on the other node. Each node computes a partial sum. For V4.1-Flash, `max_tokens` ≤ 1,536 rows/rank selects the small-input path (D). Larger calls through 16,384 use segments (P). Omitting it runs the configured maximum. P skips rows with no remote expert and may pack the return losslessly. Count wire bytes separately from BF16 results. |

</details>

### vLLM 从门控到回传

先确认[这一层的 gate 在哪算](https://github.com/vllm-project/vllm/blob/362c923f3a48dcd3f3b6312e13326ef18b737149/vllm/model_executor/models/qwen3_next.py#L200-L260)。[runner](https://github.com/vllm-project/vllm/blob/362c923f3a48dcd3f3b6312e13326ef18b737149/vllm/model_executor/layers/fused_moe/runner/moe_runner.py#L994-L1027) 可能先做外层收发。[模块化路径](https://github.com/vllm-project/vllm/blob/362c923f3a48dcd3f3b6312e13326ef18b737149/vllm/model_executor/layers/fused_moe/runner/moe_runner.py#L649-L699)先选 top-k，再把 ID 和权重交给专家实现。一体化内核可以自己选，或在支持预计算时用外部路由屏蔽 DP 填充。没有看到 Python 的 `select_experts`，先查内核接收的是 logits 还是 ID。

**EP 组到底是哪几张卡？** 全局 rank 按 [DP、PP、PCP、TP 排列](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/distributed/parallel_state.py#L2133-L2141)。[固定版](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/distributed/parallel_state.py#L2291-L2317)和[主线](https://github.com/vllm-project/vllm/blob/362c923f3a48dcd3f3b6312e13326ef18b737149/vllm/distributed/parallel_state.py#L2502-L2531)都先把流水段移到 DP 前，再把 DP × PCP × TP 展平。8 个进程，DP2、PP2、PCP1、TP2，两个 EP 组是 `[0,1,4,5]` 和 `[2,3,6,7]`。先将组内序号换成全局 rank，再查主机、物理设备及链路。相同的 EP4 可能跨机。用[四卡拓扑算例](platform.md#怎样判断改动值得保留)核对跨机载荷。

<details>
<summary>从 Qwen3 MoE 到模块化内核 · 组内筛选、校正偏置、映射与后端回退</summary>

**先确认这层有专家。** 以 Qwen3 MoE 为例，[固定版](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/model_executor/models/qwen3_moe.py#L385-L405)与[主线](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/models/qwen3_moe.py#L374-L394)都检查 `mlp_only_layers`、专家数及层号是否满足 `decoder_sparse_step`。命中后进 `Qwen3MoeSparseMoeBlock`。沿[固定版入口](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/model_executor/models/qwen3_moe.py#L203-L238)或[主线入口](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/models/qwen3_moe.py#L206-L242)读时会看到 `router_logits=hidden_states`。门控层也传给了工厂，真正的分数要在 [`MoERunner._forward_impl`](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/layers/fused_moe/runner/moe_runner.py#L984-L1027) 内看。序列并行还会先切 token，再收集并裁掉填充。

| 沿调用顺序看 | 要拿到的张量或判断 |
|---|---|
| 1. [`FusedMoEParallelConfig.make` 固定版](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/model_executor/layers/fused_moe/config.py#L1189-L1235) · [主线](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/layers/fused_moe/config.py#L1278-L1323) | 这一实现把 DP × PCP × TP 展平。乘积大于 1 且开启 `--enable-expert-parallel` 时，routed FFN 的 TP 变为 1，EP 接管展平后的组。否则由 TP 切专家权重。PP 各段拥有不同层，不能把 PP 也乘进去。 |
| 2. [工厂创建映射和 router](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/layers/fused_moe/layer.py#L310-L345) · [组装 `RoutedExperts` 与 runner](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/layers/fused_moe/layer.py#L452-L511) | [`determine_expert_map`](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/layers/fused_moe/expert_map_manager.py#L62-L91) 给本地物理专家编连续序号，非本地为 −1。`linear` 连续切块，余数分给靠前的 rank。`round_robin` 要求多个专家组、零冗余且关闭 EPLB。走 all-to-all kernels 时，还要支持[轮转表](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/layers/fused_moe/config.py#L1124-L1129)，不满足就[回到 linear](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/layers/fused_moe/expert_map_manager.py#L123-L149)。启动后保存实际映射。 |
| 3. [选择 router](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/layers/fused_moe/router/router_factory.py#L172-L251) · [普通 top-k](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/layers/fused_moe/router/fused_topk_router.py#L160-L207) | 对 `[T,E]` 门控分数，普通路径产生 `[T,k]` 的权重和 ID。Qwen 的 `norm_topk_prob` 决定是否再归一化。另读[分组路由的非融合分支](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/layers/fused_moe/router/grouped_topk_router.py#L126-L178)，有校正偏置时按加偏置的每组前两项之和筛组，再在入选组中选专家，权重从**原分数**取。无偏置时组分数取组内最大值。重放时别把校正后的分数直接当乘数。 |
| 4. [固定版 runner](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/model_executor/layers/fused_moe/runner/moe_runner.py#L620-L646) · [主线 `_apply_quant_method`](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/layers/fused_moe/runner/moe_runner.py#L648-L698) | 模块化路径先 `select_experts` 再 `forward_modular`。一体化路径通常把 logits 交给内核。主线在 DP > 1、支持预计算路由、非模拟 router 且[有效的填充掩码可用](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/layers/fused_moe/router/base_router.py#L132-L144)时，改走 `forward_monolithic_routed`，必要时把填充 ID 置 −1。只在 `select_experts` 上采样会漏掉内核自选路由。 |
| 5. [固定版](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/model_executor/layers/fused_moe/router/base_router.py#L287-L305) · [主线 `BaseRouter._select_experts`](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/layers/fused_moe/router/base_router.py#L275-L293) | 常规路径 `_compute_routing → capture_fn(ids) → _apply_eplb_mapping → dtype 转换`。前一处只回调逻辑 ID，另存权重和掩码。后一处抓物理 ID 与[副本表、计数开关](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/layers/fused_moe/router/base_router.py#L191-L209)。若同一逻辑专家在两卡各有副本，比较物理 ID 前先用当步反向表还原。 |
| 6. [外层收发判断](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/layers/fused_moe/runner/moe_runner.py#L859-L863) · [模块化内核](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/layers/fused_moe/modular_kernel.py#L1730-L1797) | 当 DP > 1 或启用了 MoE 序列并行，且量化方法不支持内部模块化内核时，外层可做朴素收发。内部路径跟 `_prepare → _fused_experts → _finalize`。遇到 `UnfinalizedMoEOutput` 时消费者接管归约，计时要追到它真正消费输出。 |

**通信后端与专家后端要成对记。** `--all2all-backend auto` 先看[拓扑与 FlashInfer 可用性](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/config/parallel.py#L143-L206)。即使选中单边 NVLink，也可能被[模型、LoRA、批次不变性、显式 `--moe-backend` 或 draft 不匹配](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/config/vllm.py#L1217-L1270)改回 `allgather_reducescatter`。还要查[后端表](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/docs/serving/expert_parallel_deployment.md#L32-L45)，内部 `passthrough` 表示专家内核接管收发。此时 trace 里缺少独立的 all-to-all 并不能说明只有本地流量。

</details>

**DeepEP V2 → DeepGEMM。** DeepEP 决定[接收行如何排布](https://github.com/vllm-project/vllm/blob/362c923f3a48dcd3f3b6312e13326ef18b737149/vllm/model_executor/layers/fused_moe/prepare_finalize/deepep_v2.py#L182-L223)，DeepGEMM 决定能否直接用这个布局计算。展开可省重排，却要为对齐空隙付费。非展开可保留同一个 token 的多条路由。[回传](https://github.com/vllm-project/vllm/blob/362c923f3a48dcd3f3b6312e13326ef18b737149/vllm/model_executor/layers/fused_moe/prepare_finalize/deepep_v2.py#L438-L482)按微批取句柄，完成加权后给 combine 传空权重。非 DBO 的异步回程要在接收端等设备事件。开启 DBO 后此处走同步 combine，微批调度另看。

<details>
<summary>展开与同步是两个开关 · 接收端点、GMM 选核、回传与工作区反例</summary>

**DeepEP V2 把什么交给 grouped GEMM？** 先确认 `--all2all-backend deepep_v2` 生效，并记录实际链接的 NCCL。[vLLM 集成指南](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/docs/serving/expert_parallel_deployment.md#L11-L29)写明最低 2.30.4 及其固定的 DeepEP 2.1 补丁，另装 [DeepEP V2.6](https://github.com/deepseek-ai/DeepEP/blob/009ee50ae7f076c2e73a15318a4429a442971c5f/README.md#L54-L61) 的安装要求已是 NCCL ≥ 2.32.3、CUDA Toolkit ≥ 13.1。集成指南的下限不能覆盖所有库版本。

1. **定容量。** 固定版由[是否强制 eager](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/model_executor/layers/fused_moe/all2all_utils.py#L291-L305)决定 `use_cudagraph`，在[包装层](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/model_executor/layers/fused_moe/prepare_finalize/deepep_v2.py#L180-L208)将 `do_expand` 和 `do_cpu_sync` 都设为它的反值。这个判断没有读取该步的 prefill/decode 标签。[v0.36.0](https://github.com/vllm-project/vllm/blob/v0.36.0/vllm/config/kernel.py#L432-L439) 和[主线](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/config/kernel.py#L486-L493)已拆成[两个默认关闭的开关](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/layers/fused_moe/prepare_finalize/DEEPEP_V2_LAYOUT.md#L7-L21) `deepep_v2_do_expand` 和 `deepep_v2_do_cpu_sync`。[构造入口](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/layers/fused_moe/all2all_utils.py#L309-L342)读取 `kernel_config`，跨 EP rank 要一致。展开按 token–expert 对排布，CPU 同步等待接收计数，后者[要求 eager](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/config/kernel.py#L269-L286)。主线[按 DP 最大行数除以 SP 向上取整，再向上取二次幂并受缓冲上限约束](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/layers/fused_moe/prepare_finalize/deepep_v2.py#L182-L223)。因此某个 rank 单独增加一行，可能改变整个组的容量档位。
2. **解读行号。** [非展开](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/layers/fused_moe/prepare_finalize/deepep_v2.py#L282-L303)先界定有效接收区，再处理 ID。[展开](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/layers/fused_moe/prepare_finalize/deepep_v2.py#L255-L281)从 GPU 端点重建逐专家有效行和 `ExpertTokensMetadata`。对齐间隙 ID 为 −1。若在接收后量化，要先处理无效行。[DeepGEMM 的连续布局](https://github.com/deepseek-ai/DeepGEMM/blob/09e7d8e7edfb12b84042526bff814844b2c1dbbf/README.md#L80-L90)固定 N、K，沿 M 分组。masked 布局则让设备按每专家的有效 M 执行，适合主机不知道实际行数的图回放。
3. **看两次矩阵乘法。** [FP8 后端映射](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/layers/fused_moe/oracle/fp8.py#L182-L188)所选 `TritonOrDeepGemmExperts` 仍会逐次判断。进入 `DeepGemmExperts` 后，[直接消费已分组输入](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/layers/fused_moe/experts/deep_gemm_moe.py#L265-L273)要求对齐兼容、非 MXFP8 且无 GEMM2 后置钩子。[不满足时重排](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/layers/fused_moe/experts/deep_gemm_moe.py#L450-L501)，再跟[门控和上投影 → 激活与量化 → 下投影](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/layers/fused_moe/experts/deep_gemm_moe.py#L519-L553)，最后查 [`ep_gather` 或逆排列归并](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/layers/fused_moe/experts/deep_gemm_moe.py#L567-L589)。这里的 `hidden_states.size(0)` 是调用处行数，与分组后每个专家的有效 M 分开记。
4. **看回传何时完成。** [`_finalize`](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/layers/fused_moe/prepare_finalize/deepep_v2.py#L437-L481)取出当前微批的 handle，先执行后端约定的加权归约，已完成时可为空操作。传给 `buffer.combine` 的是 BF16 和 `topk_weights=None`。只有 `do_async and not dbo_enabled()` 才在这里异步回传。沿[模块化内核](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/layers/fused_moe/modular_kernel.py#L1648-L1677)核对 `finalize_async → 共享专家 → receiver`，以及 receiver 对事件的等待。双批次重叠（DBO）另有调度，[回归用例](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/tests/kernels/moe/test_deepep_v2_async_finalize.py#L363-L388)分别验证 receiver 延后等待和模拟 DBO 下同步 combine。仅凭单测无法确认某个后端可启用 DBO。

**两个反例说明为什么需要核对最终内核。**

- [工作区修复 #74241](https://github.com/vllm-project/vllm/pull/74241)。关闭 DeepGEMM E8M0 快速路径时，门控投影宽 1024 经激活变成 512。[固定版预留](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/model_executor/layers/fused_moe/experts/triton_deep_gemm_moe.py#L40-L57)可能按对齐的 1024 选 DeepGEMM 工作区，[实际派发](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/model_executor/layers/fused_moe/experts/deep_gemm_moe.py#L84-L108)却按 `w2` 看到的 512 退到 Triton，BF16 中间张量可能放不下。主线[先折算激活后宽度](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/layers/fused_moe/experts/triton_deep_gemm_moe.py#L63-L99)，与[形状门槛](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/layers/fused_moe/experts/deep_gemm_moe.py#L76-L149)对齐。令对齐量为 A，要求 M ≥ A、N 和 K 是 A 的倍数且 N > 512。另查库、权重 dtype 和连续性。E8M0 快速路径单独判断。
- [填充优化 #65972 §4.2](https://github.com/vllm-project/vllm/pull/65972)。作者在 GB200、FlashInfer 0.7.3、Qwen3.8-Flash-Next-FP8、DP4 + EP、ShareGPT、温度 0、并发 64 下比较原内核内选路与预计算路由。按 DP rank 0 本地计时补丁，纯解码全图每 rank 33–128 行的平均 step 时间反而增加 6.4%，两次均变慢。跳过的无效计算要能抵消增加的 top-k 启动成本。整场吞吐的变化仍在噪声内。复核时记录 [`VLLM_MOE_SKIP_PADDING`](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/envs.py#L1838-L1844)，设为 0 还会影响模块化路径。

</details>

<details>
<summary>CPU 复核 · 同一收发矩阵的去重差异，以及两种不能混用的前缀</summary>

把下面的 Python 片段直接运行即可，只有标准库依赖。[`_expanded_recv_metadata`](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/layers/fused_moe/prepare_finalize/deepep_v2.py#L78-L91)里，后一组的起点取**上一组真实结束位置向上对齐**。本例有效行 6，按组对齐占 12 行，分配容量还可能更大。直接差分得到的 10 混进了前两组的填充。对照下文 CANN 的普通计数前缀。

```python
from itertools import accumulate

# 两个源使用相同路由，目的 rank = 专家号 // 2
def count(routes):
    rows = sends = 0
    for src in range(2):
        for pair in routes:
            remote = [e // 2 for e in pair if e // 2 != src]
            rows += len(remote)
            sends += len(set(remote))
    return rows, sends

assert count([(0, 1), (2, 3)]) == (4, 2)
assert count([(0, 2), (1, 3)]) == (4, 4)

# 演示用对齐量 4。end 是每组最后一个真实行的下一位置
end, align = [3, 5, 10], 4
start = [0] + [(x + align - 1) // align * align for x in end[:-1]]
valid = [x - s for x, s in zip(end, start)]
assert valid == [3, 1, 2]
assert list(accumulate(valid)) == [3, 4, 6]  # 普通前缀和
assert [x - s for x, s in zip(end, [0] + end)] == [3, 2, 5]  # 误读
```

另看[上游的空专家用例](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/tests/kernels/moe/test_deepep_v2_async_finalize.py#L95-L110)，端点 `[3,4,7]`、对齐量为 4，第二组实际为零行。设备验证入口是[上游两卡参数化测试](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/tests/kernels/moe/test_deepep_v2_moe.py#L567-L599)。先确认依赖和跳过条件，再分别比较展开、CPU 同步两维，检查更换路由后[捕获图回放的参考输出](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/tests/kernels/moe/test_deepep_v2_moe.py#L488-L527)。CPU 算例只核对计数。

</details>

<details>
<summary>8×B200 的反例 · 展开直读后输出吞吐从 764.6 降至 650.5 tok/s</summary>

**省掉重排后，整步还可能更慢。** [#66653](https://github.com/vllm-project/vllm/pull/66653) 曾统一关闭展开与 CPU 同步，[#68224](https://github.com/vllm-project/vllm/pull/68224) 后又提供可独立开启的直接消费路径。[作者重测](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/layers/fused_moe/prepare_finalize/DEEPEP_V2_LAYOUT.md#L35-L43)用 8×B200、DeepSeek-V4.1-Flash、TP1/DP8/EP8、DeepEP V2、DeepGEMM FP4，每卡 8 GiB KV，关闭前缀缓存。随机输入 8192、输出 1024、并发 8，每轮 32 请求、8 次预热。以下是三轮中位数，基于 PR 变基前的 `fe59004790`，在固定镜像上覆盖改动模块。

| 接收布局 | 执行模式 | TTFT | TPOT | 输出吞吐 |
|---|---|---:|---:|---:|
| 不展开，不同步 | 仅解码全图 | 464 ms | 9.85 ms | 764.6 tok/s |
| 展开直读，不同步 | 仅解码全图 | 534 ms | 11.71 ms | 650.5 tok/s |
| 展开直读，同步 | eager | 406 ms | 159.4 ms | 50.2 tok/s |

前两组可以比较布局方案。第三组同时失去图回放，TTFT 最低而 TPOT 最高。要分离 CPU 等待，还缺同样 eager 的展开不同步组。另测 GSM8K 1319 题分别答对 1265、1268、1272 题，不能据此声称逐 token 等价。

</details>

**双批次重叠（DBO）怎样才算成功？** 多 DP 下先看[最小批量与组内投票](https://github.com/vllm-project/vllm/blob/362c923f3a48dcd3f3b6312e13326ef18b737149/vllm/v1/worker/gpu/dp_utils.py#L125-L184)，再看另一批计算是否填进本批通信等待。模拟两卡纯解码、两微批、图长 96，输入 32/65 行时够切批却只能 eager，48/65 行时能回放图。单看开关无法分开切批、通信和丢图的影响。

<details>
<summary>DBO 的四组 CPU 边界与低时延接收回调</summary>

**开了 `--enable-dbo`，为什么没重叠？** 先查 [`--dbo-schedule`](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/docs/design/dbo.md#L88-L97)。单 DP rank 的 TP all-reduce 交接与多 DP rank 的专家 all-to-all 交接在不同位置。以 [DeepEP low latency 的多 DP 路径](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/docs/design/dbo.md#L30-L46)为例，按下列次序看。

1. [`sync_cudagraph_and_dp_padding`](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/worker/gpu/dp_utils.py#L125-L184)要求各 rank 都允许切批。统一解码长度时按最小 token 数与[默认 32](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/config/parallel.py#L484-L505)比，其他批次默认 512。[实际比较符](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/worker/ubatch_utils.py#L139-L147)是 `>=`。过线后按组内最大值找图。若两倍最小值仍小于图的行数，放弃这张图，保留两个微批走 eager。
2. **CPU 分支复核。** 抽取上述函数，用 NumPy 模拟两 rank 汇总及图匹配。假设均匀单步解码、全员允许、图可用。输入 31/63 行、图 64，得到单批 FULL。32/63 行、图 64，得到双批 FULL。32/65 行、图 96，得到双批 eager。48/65 行、图 96，又是双批 FULL。记录 `num_ubatches` 和 `cg_mode` 两列，以免把失去图回放的代价算成通信回退。
3. 沿 [runner](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/worker/gpu/model_runner.py#L2191-L2205)进入 [`UBatchRunner.prepare`](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/worker/gpu/ubatch_utils.py#L400-L446)，分别建注意力元数据。找[通信流与计算流的事件交接](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/worker/ubatching.py#L113-L154)和[挂在下一微批的接收回调](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/worker/ubatching.py#L210-L215)。[低时延回程](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/layers/fused_moe/prepare_finalize/deepep_ll.py#L395-L425)按微批取 handle，提交前先处理已有接收回调。若输入已经加权，传给 combine 的系数变成全 1。对齐同一层两微批的 ID，检查一批发出到可消费之间，另一批究竟完成了哪些计算。

</details>

### vLLM-Ascend 从通信选择到专家计算

用[双卡例子](#双卡上一个-token-怎样回到原位)查完一次模型调用，再看[上下文如何选择通信](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ascend_forward_context.py#L530-L563)和[每层绑定了哪种实现](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ops/fused_moe/moe_comm_method.py#L62-L98)。同名模式可以走不同算子。分段路径要接住两类数据，`group_list` 决定每个专家算几行，`combine_metadata` 保存怎样回到原 token。

<details>
<summary>固定版和主线的断点 · 工厂绑定、准备、两次矩阵乘和归约</summary>

**先看实际绑定的类。** 固定版 [`_ascend_FusedMoE`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/patch/platform/patch_fused_moe.py#L138-L209) 在分配参数前核对冗余槽，适配 router 并替换工厂绑定。主线改看 [`register_ascend_customop` 的注册项](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/utils.py#L1202-L1219)和[注册调用](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/utils.py#L1288-L1299)。跟 `AscendMoERunner`、`AscendRoutedExperts` 的实际类型，尤其是模型指定了子类的情况。[固定版 runner](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/fused_moe/fused_moe.py#L493-L541)与[主线 runner](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ops/fused_moe/fused_moe.py#L890-L940)都区分共享分支，主线还可能提前进入 Mega Gate 或微批流水。下面先沿分段实现读一遍。

| 断点 | 先读固定版，再查主线差异 |
|---|---|
| `select_moe_comm_method` | 在[固定版上下文](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ascend_forward_context.py#L159-L183)和[主线上下文](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ascend_forward_context.py#L221-L248)，有 `num_tokens_across_dp` 就传其最大值。保留实际传入值、图档位、目标或草稿身份。[固定版](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ascend_forward_context.py#L423-L445)与[主线](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ascend_forward_context.py#L524-L574)都先排除非 EP 或单 rank。多 rank 配 LoRA 的图模式分支见下表。 |
| `AscendRoutedExperts` | [固定版 `forward_impl`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/fused_moe/routed_experts.py#L726-L760) 先 `prepare`，取激活、logits、掩码、填充形状和逐行 scale，再 `_select_experts → quant_method.apply`。[主线](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ops/fused_moe/routed_experts.py#L793-L860)常规路径也先准备，源端选路、延后 top-k 与 Mega Gate 会改顺序。实际收发可能发生在选路前。 |
| `MoECommMethod.fused_experts` | [固定版](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/fused_moe/moe_comm_method.py#L156-L194)与[主线](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ops/fused_moe/moe_comm_method.py#L182-L217)沿 `token_dispatch → build_mlp_compute_input → apply_moe_mlp → token_combine` 传递。`group_list` 和类型给计算用，`combine_metadata` 给回程用。[固定版 MLP](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/fused_moe/moe_mlp.py#L49-L79)与[主线 MLP](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ops/fused_moe/moe_mlp.py#L72-L98)根据量化方法决定能否融合 GMM1、激活和再量化。未量化可直接对照 [GMM1](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ops/fused_moe/routed_experts.py#L279-L294) 与 [GMM2](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ops/fused_moe/routed_experts.py#L339-L364) 的 `npu_grouped_matmul`。 |
| `FusedExpertsResult → finalize` | [固定版](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/fused_moe/routed_experts.py#L761-L805)区分 MRv2 的 `record_load` 与 MRv1 热度窗口。[主线](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ops/fused_moe/routed_experts.py#L862-L902)把物理 ID、源 token 数和可选掩码交给 `record_load`，再完成归约和裁剪。`routed_combine_start` 记录开始，不能用作消费者可用时刻。 |

</details>

#### 采样为什么会改变路由

正常的[门控回调](https://github.com/vllm-project/vllm/blob/362c923f3a48dcd3f3b6312e13326ef18b737149/vllm/model_executor/layers/fused_moe/router/base_router.py#L278-L293)位于显式映射之前。Ascend 主线有两种情况需要分别冷启动调试组和计时组。

- **源端选路。** 在允许源端选路的 W4A8 层，先选 k 个专家，再收集量化激活和打包的 ID、权重、尺度。挂上回调会让[这条路径失去资格](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ops/fused_moe/routed_experts.py#L794-L825)，可能改成先收集再选。移除回调后该条件会重新判断。
- **融合映射。** 打开专家并行负载均衡（EPLB）后，首次原生选路会[缓存能否在 gate 内映射](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ops/fused_moe/router/fused_topk_router.py#L236-L254)。热身后才挂回调，可能读到物理号。首次带回调、计时前再移除，可能仍走独立映射。源码要求[首次调用前定好配置](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ops/fused_moe/router/fused_topk_router.py#L132-L140)。

<details>
<summary>按首次调用顺序复核 · 回调拿到逻辑号还是物理号</summary>

**给路由加观测点可能改变执行路径。** 固定版区分 [MRv1 的 `log2phy`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/fused_moe/routed_experts.py#L636-L678) 和 [MRv2 的副本表](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/patch/platform/patch_fused_moe.py#L75-L88)。主线有两处特别容易误判。

- **采集时关掉了源端选路。** 主线 [`_can_route_on_owner`](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ops/fused_moe/routed_experts.py#L645-L666)要求 `capture_fn is None`。例如符合[并行布局](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ops/fused_moe/prepare_finalize.py#L478-L487)的 W4A8、`sqrtsoftplus` 目标层，还需不启用 EPLB、强制均衡、混合放置等。[源端打包](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ops/fused_moe/prepare_finalize.py#L489-L554)把每行 k 个权重、k 个转成 FP32 的 ID 和 1 个 scale 拼成 `2k+1` 列，与量化激活分别收集。k=6 时若拼接结果为 FP32，元数据每行 52 字节，尚未计算实际网络流量。挂钩后若退回「先收集再选路」，这两次计时已不是同一实现。
- **映射可能已经做完。** 开启 EPLB 的另一组配置中，[`_can_fuse_gating_map`](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ops/fused_moe/router/fused_topk_router.py#L190-L204)也检查回调与自定义算子。[第一次走原生选路时](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ops/fused_moe/router/fused_topk_router.py#L245-L256)会缓存 `_use_gating_top_k_with_map`。命中时[门控核直接读副本表](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ops/fused_moe/router/fused_topk_router.py#L322-L340)，[后续映射返回原 ID](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ops/fused_moe/router/eplb_router.py#L29-L42)。不要在热身后临时挂钩，就把读出的 ID 当成逻辑专家。[路由回归](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/tests/ut/ops/test_moe_gating_map_router.py#L46-L94)分别测试直接返回物理 ID 及事先配置回调时先捕获、再映射。分别冷启动有、无回调两组，先验证所选算子。要减少观测带来的干扰，优先读取已有计数和有效掩码。

**CPU 分支复核。** 从两个独立快照抽取上述 Ascend 方法和 Core `_select_experts`，模拟原生路由器、设备能力与两个门控算子。第一组用 DP=EP=8、TP=PCP=1、W4A8、`sqrtsoftplus`、无 EPLB、256 行，回调按关、开、关切换，源端准入依次是真、假、真。第二组独立测试 softmax + EPLB。桩函数给出逻辑号 `[0,1]`，逻辑到物理表 `[2,0,3,1]`，故实际消费的应是 `[2,0]`。

| 同一个 router 连续两次调用 | 有回调那一步读到的 ID | 两步的独立映射调用次数 |
|---|---|---|
| 首次无钩，第二次挂钩 | `[2,0]` | 0、0 |
| 首次挂钩，第二次摘钩 | `[0,1]` | 1、1 |

在匹配的 Ascend 测试环境运行 `python3 -m pytest -q tests/ut/ops/test_moe_gating_map_router.py`。如需复查顺序，在[已有捕获用例](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/tests/ut/ops/test_moe_gating_map_router.py#L66-L91)的同一个 mock 上下文中连续两次调用 `_select_experts`。一组在第二次前才 `set_capture_fn`，另一组从有回调切到 `None`。核对回调张量、独立映射次数与最终 ID。用例中的映射桩是加 10，和表中四槽置换的具体数值不同。另有[投影与 top-k 重叠](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ops/fused_moe/routed_experts.py#L610-L643)的分支，挂钩也会使它退到当前流。这里验证的是控制流，没有执行真实的门控核或计时。

</details>

#### 从批量门槛查到实际收发

固定版 A2 选择普通 MC2 时检查三项条件。EP 至少 16，`num_experts // ep_world_size ≤ 24`，且行数未知或未超容量。因此无 LoRA 的双卡例子只能观察 ALLGATHER。主线还会先检查融合。**调度器允许的 token 数、选择器看到的行数、对端能接收的分配数是三个量。**

- **变长 all-to-all**　每个源先算各目的行数。主线把排列与可选量化放到[等 split 拷回主机](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ops/fused_moe/token_dispatcher.py#L693-L737)之前，再[发尺度和激活](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ops/fused_moe/token_dispatcher.py#L584-L635)。提前下发后仍要等两者都可用。回传[交换收发长度、逆排](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ops/fused_moe/token_dispatcher.py#L672-L691)。
- **MC2**　华为 CANN 的逐专家计数决定 M，另一份接收辅助信息交还 combine。若把普通前缀和 `[3,4,6]` 直接当行数，会把 6 行算成 13 行。DeepEP 展开端点还带对齐间隙，不能照搬差分。
- **MegaMoE**　先查逐层权重打包与实际算子，再查源端上限和最忙目的 rank 的接收容量。没有中间事件时报告融合核整体和下一层开始时间。

<details>
<summary>选择器实查 · A2、A3、A5、图捕获和 LoRA 的优先级</summary>

**通信选择有两层。** 先查[硬件策略](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/device/hardware_profile.py#L500-L620)和[融合开关归一化](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ascend_config.py#L1043-L1058)，再查本步选择器及按层注册的类。`additional_config.enable_fused_mc2` 填入的模式 2、3 在内部也可显示为 1。设备和模型还会触发[配置拒绝或降级](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ascend_config.py#L1213-L1245)。下表只列进入相应分支后的判断。

| 主线条件 | 预期路径与反例 |
|---|---|
| 多 rank EP + LoRA | [#26253](https://github.com/vllm-project/vllm-ascend/pull/26253) 合入后，[`FULL` 或 `NONE` 且当前流捕获](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ascend_forward_context.py#L540-L551)走 ALLGATHER，其余走 ALLTOALL。要求逐路 GEMM2 后归一化时直接报错。[rc2](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/vllm_ascend/ascend_forward_context.py#L486-L496)仍选 ALLTOALL。 |
| A2，已排除优先分支 | [普通 MC2](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ascend_forward_context.py#L412-L437)需 EP ≥ 16、`num_experts // ep_world_size ≤ 24`，且 token 数未知或不超容量。否则 ALLGATHER。若 CANN MegaMoE 已通过外层条件，因[批次超限](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ascend_forward_context.py#L160-L176)退出时会跳过同级 `elif` 的另一融合实现。 |
| A3，普通分段路径 | [容量判断](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ascend_forward_context.py#L440-L455)在优先融合检查之后，未知或不超容量走 MC2，超界走 ALLTOALL。不可套 A2 的专家密度门槛。 |
| A5，普通分段路径 | [目标和草稿要分开](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ascend_forward_context.py#L458-L492)。不满足融合量化格式的草稿层还能继续判断。组大小大于 1，容量内或行数未知时走 MC2。越界后 EP ≤ 每 token 专家数走 ALLGATHER，更宽则走 ALLTOALL。[混合权重布局](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ascend_forward_context.py#L589-L603)可覆盖特定目标层的路由。 |

**A2 的版本边界可以在 CPU 上核对。** 从[固定版](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ascend_forward_context.py#L312-L330)、[rc2](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/vllm_ascend/ascend_forward_context.py#L362-L387)、[主线](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ascend_forward_context.py#L412-L437)取 `_select_capacity_and_expert_density_moe_comm_method`，新版连同 [`use_cann_megamoe` 与批次判断](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ascend_forward_context.py#L136-L176)一起看。以下为抽取源码函数、模拟硬件能力和配置的分支检查。固定 PP1、384 专家、无 LoRA、无 KV connector、目标层、未融合共享专家。令新版 CANN MegaMoE 可用且内部开关为 1，序列槽 64、草稿数 3。容量直接传入，未验证某设备能否分配对应缓冲。

| EP | 输入行 | 模拟普通 MC2 容量 | 固定版 | v0.35.0rc2 | 主线 |
|---:|---:|---:|---|---|---|
| 8 | 256 | 256 | ALLGATHER | FUSED_MC2 | FUSED_MC2 |
| 8 | 257 | 256 | ALLGATHER | FUSED_MC2 | ALLGATHER |
| 16 | 257 | 512 | MC2 | FUSED_MC2 | MC2 |
| 16 | 257 | 256 | ALLGATHER | FUSED_MC2 | ALLGATHER |

复核时先在第二行打开共享专家融合，主线的按批上限不再生效。再固定 EP16、容量 256，关闭融合，把输入从 256 提到 264，三个选择器都从 MC2 退到 ALLGATHER。恢复 256 行但用 400 个专家，每卡 25 个，同样退回。实际部署还要查 [rc2 的 A2/A3 修复 #28061](https://github.com/vllm-project/vllm-ascend/pull/28061)，满足 [MegaMoE 同步条件](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/vllm_ascend/utils.py#L1720-L1729)时不允许提前跳过 DP 同步，原问题包括输出为空。

**为什么同一次运行会遇到三个门槛？** 主线用[调度或图预算](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ascend_forward_context.py#L318-L381)初始化，按模型 TP 向上切分并限制每卡上限。普通 MC2 另取[配置容量与 512 × TP 的较小值](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ascend_forward_context.py#L388-L393)。同一个 dispatcher 的 [global_bs 与 mask](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ops/fused_moe/token_dispatcher.py#L133-L154)还要看是否跳过跨 DP 同步以及 LMHead 是否要求同步。`global_bs=0` 表示统一长度的接口约定，仍可带有效掩码。

再做一组独立的 CPU 边界检查。模拟 A2、TP1、PCP1、PP1、EP16、384 专家、64 序列槽、3 个草稿、无 KV 传输、共享分支未融合，假设 CANN MegaMoE 外层通过，调度预算为 4,096。调用初始化得到 4,096，普通 MC2 上限是 512，[本步融合上限](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ascend_forward_context.py#L160-L178)却是 256。[选择器](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ascend_forward_context.py#L412-L437)收 256、257、512、513 行依次返回 FUSED_MC2、MC2、MC2、ALLGATHER。这里传的是选择器实参。输入提示长度加一未必能跨过该边界。

</details>

<details>
<summary>AllToAllV 和 MC2 · 主机等 split、GMM 计数、回程辅助张量与实测差异</summary>

**ALLTOALL 为什么在第一个通信核之前就可能等待？** [`TokenDispatcherWithAll2AllV._preprocess`](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ops/fused_moe/token_dispatcher.py#L759-L799)先按专家计数，得到本源发往各 rank 的 `input_splits`。收集全组直方图后，取本 rank 持有的专家列。按行求和得到各源发来的 `output_splits`，按列求和得到各本地专家的 M。两份 split 异步拷回主机。[主线先提交排列与可选量化，再等事件读列表](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ops/fused_moe/token_dispatcher.py#L693-L734)。[scale 与激活](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ops/fused_moe/token_dispatcher.py#L616-L635)可以都提交后再等，回程[反转 split 并恢复顺序](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ops/fused_moe/token_dispatcher.py#L672-L691)。对比[固定版单本地专家的设备同步](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/fused_moe/token_dispatcher.py#L643-L679)和[先等 scale 再发激活](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/fused_moe/token_dispatcher.py#L535-L550)。记录主机等 split、设备排列、首个接收就绪和全部回程四个时间点，检查任意两端 `input_splits[src][dst] = output_splits[dst][src]`。

[上游测试](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/tests/ut/ops/test_token_dispatcher.py#L943-L1037)覆盖连续调用元数据与等待顺序。[#21907](https://github.com/vllm-project/vllm-ascend/pull/21907) 的 A3 双卡、CANN 9.1.0、Qwen3.8-Flash-Next W4A8、TP2 + EP、eager 对照中，8192 行、top-10、512 专家、H2560，预热 5 次测 50 次，主机 dispatch 均值 0.4015 → 0.3697 ms。另用 16 请求、并发 1、8192 输入、输出 1 token，平均 TTFT 1088.13 → 1081.25 ms。原作者 trace 仍有 11 次事件同步。不能把主机降幅 7.9% 当成服务收益。

**MC2 的两套计数。** [固定版 dispatch](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/fused_moe/token_dispatcher.py#L242-L275)与[主线 dispatch](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ops/fused_moe/token_dispatcher.py#L259-L288)都返回逐专家计数和回程元数据。对照[固定版 DispatchV2 参数表](https://gitcode.com/cann/ops-transformer/blob/0e0a926eaf6ed9d44e41684922dec43cd65f36bb/mc2/moe_distribute_dispatch_v2/docs/aclnnMoeDistributeDispatchV2.md#L355-L358)和 [CANN DispatchV2 契约](https://gitcode.com/cann/ops-transformer/blob/master/mc2/moe_distribute_dispatch_v2/docs/aclnnMoeDistributeDispatchV2.md)，`expertTokenNumsType=0` 才用普通前缀差分，1 直接读计数。主线[按下游融合算子选类型](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ops/fused_moe/token_dispatcher.py#L64-L69)。前面 CPU 例中，同样的有效行若按普通前缀给出就是 `[3,4,6]`。`epRecvCountsOut` 等辅助张量按版本和通信算法可能变化，[直接交给 combine 的 `ep_send_counts`](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ops/fused_moe/token_dispatcher.py#L332-L368)。不要从这里推断独立的专家负载、实发字节或跨版本一致的布局。

</details>

<details>
<summary>FUSED_MC2 的不同实现 · MegaMoE 组内准入、源端超限和目的端截断风险</summary>

**FUSED_MC2 背后也有不同实现。** [`setup_moe_comm_method`](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ops/fused_moe/moe_comm_method.py#L77-L98)对 EP > 1、W4A8MXFP 或 W8A8MXFP、已声明打包权重、用户指定且设备支持等条件逐层判定。优化后端另限 `fp8xfp4`。[`DeepGemmFusedMC2CommImpl`](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ops/fused_moe/moe_comm_method.py#L308-L320)直接交给[本层的融合实现](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ops/fused_moe/deepgemm_mega_moe.py#L513-L536)。其[构造检查](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ops/fused_moe/deepgemm_mega_moe.py#L116-L142)还会拒绝 TP 不为 1、非线性放置、重叠微批、MoE LoRA 等组合。未选中该类要继续查普通 `FusedMC2CommImpl`。[#29530](https://github.com/vllm-project/vllm-ascend/pull/29530) 和[配套包更新](https://github.com/vllm-project/vllm-ascend/pull/29545)已进主线，950DT 新增 28 核支持。[核心数分组](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ops/fused_moe/deepgemm_mega_moe.py#L26-L31)和[跨 rank 核验](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ops/fused_moe/deepgemm_mega_moe.py#L65-L98)把已知的 32、36 核列为同一家族，28 核不得与它们混用这条实现。不能凭同为 950 或 rc2 标签断言已支持。

**源端输入上限和目的端接收上限要分开。** 以主线 CANN MegaMoE 为例，[源端超出预留行数会报错](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ops/fused_moe/moe_comm_method.py#L566-L582)。[对称缓冲的接收容量](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ops/fused_moe/moe_comm_method.py#L476-L541)由所有 rank 一致的配置决定。令每 rank 源上限为 256，EP8、384 专家、top-6，安全上界为 `256 × 8 × min(6,48) = 12288` 行。抽取缓冲参数函数在 CPU 上模拟，`mega_moe_max_tokens` 设为 0、8192、16384 时，传给算子的值为 0（由算子自动计算）、8192、12288。低于实际接收量有截断和精度风险。注意[配置注释](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ascend_config.py#L936-L946)和[实际调用](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ops/fused_moe/moe_comm_method.py#L743-L772)有差异，同一文件里的普通 `dispatch_ffn_combine` 仍写死 `max_output_size=65536`。排查时查 `CANN MegaMoe sym buffer` 日志和真实算子入参。

</details>

#### 负载和完成时刻怎样对齐

[主线记录负载](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ops/fused_moe/routed_experts.py#L862-L889)用到算子计数、物理 ID 和原始行数。按层、步、微批保留有效行，按当步槽表还原逻辑专家。路由相同但物理热点不同，先核对映射何时生效。规划完成后还要等权重、尺度和映射在各 rank 一起可用。

多流时，共享分支可在[门控投影完成](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/fused_moe/fused_moe.py#L478-L491)后，与选路和分发并行。[combine 前的事件](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/fused_moe/moe_comm_method.py#L175-L189)仅标记开始。[`wait_stream`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/fused_moe/shared_experts.py#L727-L780) 在主流上插入对共享流的依赖，之后可能还要加和、归约。函数返回时主机未必等到设备完成。若重排前后峰均比降低而这条依赖链没有缩短，先查最后到达者和共享支路。

<details>
<summary>EPLB 与共享流 · 样本资格、提交、两种均衡指标和收回迁移成本所需的步数</summary>

**升级后，共享激活还会同 GMM1 并行吗？** 分开看共享分支的门与上投影、激活、下投影。抽取两个版本的 `MoECommMethod.fused_experts` 和共享分支的 `_finish_linear_wrapped_mlp`，用 CPU 桩标记事件与等待。设启用多流并走分段路径，得到下面六组依赖。

| 允许共享支路开始做激活的最早事件 | ALLGATHER | 普通 MC2 | 普通 AllToAll |
|---|---|---|---|
| [固定版](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/fused_moe/moe_comm_method.py#L154-L193) | GMM2 前 | [dispatch 后](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/fused_moe/moe_comm_method.py#L241-L256) | [dispatch 后](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/fused_moe/moe_comm_method.py#L263-L278) |
| [主线](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ops/fused_moe/moe_comm_method.py#L182-L217) | GMM2 前 | GMM2 前 | GMM2 前 |

固定版后两种能把共享激活放进路由专家的第一次矩阵乘期间。主线要等 GMM1 及相关向量计算完成。沿[固定版](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/fused_moe/shared_experts.py#L664-L687)和[主线](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ops/fused_moe/shared_experts.py#L1446-L1476)再看下投影，两者都等 `routed_combine_start`，此时回程可能仍在传输。这里核对的是允许发起的先后。真实设备还要看共享输入就绪、各流排队、资源争用及最后的汇合。

**怎么看共享专家是否被隐藏？** 在[分段实现](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ops/fused_moe/moe_comm_method.py#L201-L217)，`shared_activation_overlap_start` 对应 GMM2 之前的事件。沿[共享流](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ops/fused_moe/shared_experts.py#L1640-L1662)看 SP 或细粒度 TP 的 reduce-scatter 是否先等 `routed_finalize_done`，输出是否延后等待。对齐同一微批的两条流，量「消费者开始 − 两支中较晚完成的时刻」以及完整 step。只给两条流的时间相加会重复计算并行区间。

**EPLB 要追到哪一层才算迁移完成？** 先在 vLLM 中保持槽数与请求不变，按[官方放置示例](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/docs/serving/expert_parallel_deployment.md#L345-L363)用 `initial_placement` 和 `rebalance=false` 冻结一份计划，再与同预算的动态方案比较。专家并行解决权重分工，EPLB 决定何时重排或增加同一专家的副本。零冗余能分离同卡的两个热点，单个专家自己过热时仍只有一个落点。

| 时间线 | 核对方法 |
|---|---|
| 采样窗口 | [vLLM `rearrange`](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/distributed/eplb/eplb_state.py#L1134-L1168)把物理计数按 `physical_to_logical_map` 做 `scatter_add_`，排除无效槽并跨 rank 聚合。按层检查有效分配守恒。Ascend [`record_load`](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/distributed/eplb/eplb_state.py#L125-L205)可能复用当前 forward、当前微批的源掩码，用物理 ID 重计，循环模型第一遍也会跳过。图填充、共享行、模拟路由和关闭采样的步单列。 |
| 提交计划 | 昇腾[默认 STAIR、异步迁移](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/docs/source/user_guide/feature_guide/expert_parallelism_load_balancer.md#L192-L208)，但 [A2 冗余数必须为 0](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/docs/source/user_guide/feature_guide/expert_parallelism_load_balancer.md#L108-L114)。在[常规非弹性重排](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/distributed/eplb/eplb_state.py#L889-L928)，静态模式、暂停或全组无新样本都可能直接返回。分别数窗口到期、规划器调用、计划改变与实际提交层数。 |
| 权重就绪 | 主线[自动选择通信器](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/patch/platform/patch_eplb.py#L200-L231)要求所有 rank 都有官方 HIXL 包，否则回到 `torch_gloo`。显式设置会跳过这轮自动协商。[后台同步后发布结果](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/patch/platform/patch_eplb.py#L646-L666)、[跨 rank 确认](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/distributed/eplb/eplb_state.py#L958-L995)、[复制权重并提交映射](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/patch/platform/patch_eplb.py#L769-L792)、[刷新路由表](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/patch/platform/patch_eplb.py#L876-L902)分别打点。`foreground_wait_ms` 仅累计前台等待上轮就绪归约的部分。[rc2 的 HIXL READ](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/vllm_ascend/distributed/eplb/eplb_communicator.py#L879-L895)已经包含下述回移后的事件等待。 |

**日志的方向也要对齐。** 主线 vLLM 对每层先求各 rank 的均值和最大值，[跨层分别求和](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/distributed/eplb/eplb_state.py#L68-L85)后，[日志](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/distributed/eplb/eplb_state.py#L999-L1018)取「均值之和 / 最大值之和」。例如两层各有两卡，收到 `[90,10]` 和 `[10,90]`，日志应约为 0.556。先按卡跨层加总会得到 1。同步重排的 [ROCm 特定分支](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/distributed/eplb/eplb_state.py#L1219-L1249)比较预测峰均比的相对下降，条件满足时低于 5% 就跳过。不能拿日志的绝对差值来代入。

**两种放置的总负载都完全均匀，解码却能相差四倍吗？** [vLLM 的 AMD 离线规划器](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/models/deepseek_v41/amd/expert_placement_plan.py#L3-L35)把纯解码和含预填的步分开统计。构造 EP8、384 专家，每卡 48 槽，无副本。解码时编号为 8 的倍数的专家各有 7 行，其他各 1 行。含预填的步交换 7 和 1。每个专家合计都是 8 行。用 `all` 合计后排布，同分时按编号打破平局，结果让所有解码热点落在同一卡。`2d` 各自归一化两个目标后再排，热点被均分。此例变的是最忙 rank 的解码行数，不能据此推算四倍加速。

设一轮重排实际阻塞前台 12 ms，重排后同负载每步净省 0.3 ms，40 步才抵消阻塞。如果下一个热点 20 步就出现，这次即使把峰均比降到 1，也收不回代价。这个假设计算还没计入额外显存压缩 KV 容量、回迁与并行传输争用。应用时用逐步差值求和，直到映射失效或负载转移。

</details>

<details>
<summary>CPU 复核 · 用主线的放置函数算出两种方案的峰均比</summary>

只需 NumPy。先运行 `import numpy as np` 和 `RANKS = 8`，再取[固定提交中从 `_normalise` 到 `rank_imbalance` 的函数段](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/models/deepseek_v41/amd/expert_placement_plan.py#L92-L156)，接着运行下段。这里直接抽取这组函数做 CPU 复核，未启动引擎。

```python
import numpy as np

d = np.where(np.arange(384) % 8 == 0, 7, 1)
p = 8 - d
for mode in ("all", "2d"):
    row = plan_layers(d[None, :], p[None, :], 48, mode)[0]
    assert np.array_equal(np.sort(row), np.arange(384))
    print(mode, [rank_imbalance(x, row) for x in (d, p, d + p)])
```

输出依次是纯解码、含预填、合计的峰均比。`all` 为 `[4.0, 1.12, 1.0]`，`2d` 为 `[1.0, 1.0, 1.0]`。对[真实的 AITER MegaMoE 采集](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/docs/serving/expert_parallel_deployment.md#L353-L374)，`VLLM_DSV41_EXPERT_COUNTS` 指定的目录里要收齐各 DP rank 的文件。用一段负载拟合，另取后续窗口检验。随附 `S49` 方案每卡多一槽，会多出 8 个副本。比较放置算法时先固定相同的槽数，存在副本时还要核对真实分流偏差。

</details>

<details>
<summary>昇腾历史快照 · 模式 1/2/3、按批回退、源端选路与输出缩放</summary>

**先分清融合选项和实际算子。** 实验平台的 A2 门槛见[固定平台实验](platform.md#固定平台实验)。In the [earlier upstream A2 selector](https://github.com/vllm-project/vllm-ascend/blob/8eb7f08fd0f6fa915fdef75e9eb987a7184473fd/vllm_ascend/ascend_forward_context.py#L366-L391), `FUSED_MC2` can win before the ordinary MC2 gates, but it is **not an operator name**. [User mode 1](https://github.com/vllm-project/vllm-ascend/blob/8eb7f08fd0f6fa915fdef75e9eb987a7184473fd/vllm_ascend/ascend_config.py#L923-L940) requests the plugin’s `dispatch_ffn_combine` (EP ≤ 32 here); modes 2/3 request CANN MegaMoe, with the shared expert separate/fused when supported. [At execution](https://github.com/vllm-project/vllm-ascend/blob/8eb7f08fd0f6fa915fdef75e9eb987a7184473fd/vllm_ascend/ops/fused_moe/moe_comm_method.py#L735-L765), the former needs both weight scale-bias tensors and uses a fixed output capacity of 65,536; the latter uses its own symmetric buffer. These main-branch paths do not establish support in v0.32.0rc1. The [950DT V4.1 P/D recipe](https://github.com/vllm-project/vllm-ascend/blob/65278fbc5d0254edca06301638577800bd054eef/docs/source/tutorials/models/DeepSeek-V4.1-Flash.md#L409-L446) uses a different model/precision and moves placement on the P side in its example. Do not copy those settings across SoCs or infer that decoding always runs the same route.

**A2 大批次会退到哪条路径？** [v0.35.0rc1 的选择器](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc1/vllm_ascend/ascend_forward_context.py#L362-L387)优先检查 CANN MegaMoE。主线 [#24290](https://github.com/vllm-project/vllm-ascend/pull/24290) 给 A2 增加了按批判断。满足 MegaMoE 条件、无 KV connector 且未融合共享专家时，[批次上限](https://github.com/vllm-project/vllm-ascend/blob/3f890258a62f558a234ab4d8b8c9bd4c1223eb41/vllm_ascend/ascend_forward_context.py#L160-L176)是 `max_num_seqs × (1 + num_speculative_tokens)`。以[八卡 A2](../distributed-serving/industry.md#three-source-checks-group-membership-reservation-and-usable-state)为例，EP8、无 LoRA、模式 2、64 个序列槽、3 个草稿 token，选择器收到 256 行时可融合，257 行时回到 ALLGATHER。[同版配置表](https://github.com/vllm-project/vllm-ascend/blob/3f890258a62f558a234ab4d8b8c9bd4c1223eb41/docs/source/user_guide/configuration/additional_config.md#L70)写的是 EP ≤ 32 时退到 `dispatch_ffn_combine`，但[源码中的 `elif`](https://github.com/vllm-project/vllm-ascend/blob/3f890258a62f558a234ab4d8b8c9bd4c1223eb41/vllm_ascend/ascend_forward_context.py#L419-L437)只在外层 MegaMoE 条件不成立时进入。超界会继续判断普通 MC2，EP8 不满足其 EP16 下限。复查时记录传入选择器的行数及实际算子。

**都选了 ALLGATHER，传的内容也可能不同。** 12 月 28 日合入的 [Ascend #25737](https://github.com/vllm-project/vllm-ascend/pull/25737) 把 W4A8 源端路由扩到 `DP=EP>1、TP=PCP=1` 且无 LoRA 的配置。[路由入口](https://github.com/vllm-project/vllm-ascend/blob/3f890258a62f558a234ab4d8b8c9bd4c1223eb41/vllm_ascend/ops/fused_moe/routed_experts.py#L609-L629)还要求目标模型使用 `sqrtsoftplus` 的原生融合路由，关闭序列并行、EPLB 和强制均衡等。命中时[源端先选专家](https://github.com/vllm-project/vllm-ascend/blob/3f890258a62f558a234ab4d8b8c9bd4c1223eb41/vllm_ascend/ops/fused_moe/routed_experts.py#L757-L782)，沿 EP 组分别[收集 INT8 激活和打包的路由权重、ID、逐行 scale](https://github.com/vllm-project/vllm-ascend/blob/3f890258a62f558a234ab4d8b8c9bd4c1223eb41/vllm_ascend/ops/fused_moe/prepare_finalize.py#L458-L534)。未命中则走常规 prepare。作者在 8×910B3、CANN 9.2.1、DeepSeek-V4.1-Flash W4A8、DP8/EP8、eager、开启前缀缓存、关闭融合 MC2、并发 8、16K 输入且只生成 1 token 时，三轮中位 TTFT 从 2.9879 s 降至 2.7334 s。这里没测长输出解码。

**为什么 `dispatch` 和 `combine` 两段计时不一定覆盖通信？** Ascend 的 [AllGather prepare/finalize](https://github.com/vllm-project/vllm-ascend/blob/65278fbc5d0254edca06301638577800bd054eef/vllm_ascend/ops/fused_moe/prepare_finalize.py#L491-L536) 根据 sequence-parallel 配置走不同路径；[本地 token dispatcher](https://github.com/vllm-project/vllm-ascend/blob/65278fbc5d0254edca06301638577800bd054eef/vllm_ascend/ops/fused_moe/token_dispatcher.py#L431-L483) 用 `expert_map` 掩掉非本地专家，生成打包行和逆排列，随后 unpermute；[finalize](https://github.com/vllm-project/vllm-ascend/blob/65278fbc5d0254edca06301638577800bd054eef/vllm_ascend/ops/fused_moe/prepare_finalize.py#L656-L707) 再按分组与配置归约。只量本地排列，就可能把真正的 collective 漏在区间外。跨后端移植还要查谁乘路由权重：[DeepEP expanded API](https://github.com/deepseek-ai/DeepEP/blob/091d508330867de3e77c00c2c1afda14bb6e1219/README.md#L290) 让 expert 侧先乘、combine 只求和。对标准输出加权的 top-2，令输出 2、6，权重 0.75、0.25，参考答案是 3；漏乘得到 8，乘两次是 1.5。在昇腾 950 的 shared-expert MegaMoe 中，两支输出在算子内相加，不能在相加后给整体乘 routed scale。新[实现](https://github.com/vllm-project/vllm-ascend/blob/3652fc5f682b5fe81124f8c2e347a1be16bf2f07/vllm_ascend/ops/fused_moe/fused_moe.py#L423-L453)由支持该参数的 gate 乘一次，退出融合时恢复原系数；也只在[不消费 runner-padding mask 的 A5 路径](https://github.com/vllm-project/vllm-ascend/blob/3652fc5f682b5fe81124f8c2e347a1be16bf2f07/vllm_ascend/ops/fused_moe/prepare_finalize.py#L270-L286)省掉掩码加工。[8×950DT、W4A4、EP8 的作者 trace](https://github.com/vllm-project/vllm-ascend/pull/24499)每个 102 ms decode 步少了 149 µs device work（0.146%），未分辨出端到端加速。

**多 rank EP 配 LoRA。** Ascend [`v0.35.0rc1`](https://github.com/vllm-project/vllm-ascend/blob/4ec488863837a0b4562a6217c302c3fa96652d9f/vllm_ascend/ascend_forward_context.py#L485-L496)选 `ALLTOALL`，[main](https://github.com/vllm-project/vllm-ascend/blob/3f890258a62f558a234ab4d8b8c9bd4c1223eb41/vllm_ascend/ascend_forward_context.py#L537-L554)在 `FULL` 或「`NONE` 且当前流正在捕获」时改用 `ALLGATHER`，若要求每条路由在 GEMM2 后单独归一化，则在选路前报错。

**三个已合入的昇腾改动各自验证了什么？**

- **稳态 decode shape 不是最大输入。** [vLLM-Ascend #23903](https://github.com/vllm-project/vllm-ascend/pull/23903) 把 decode 节点的 MegaMoE 对称缓冲区上界改为 scheduler token budget：启动 profile、本地重算/回退 prefill 可能比通常的 decode batch 大。该缓冲区要求 EP ranks 一致且权重布局专用，不是超额就能逐步切回普通 MC2；修复初始化失败不是吞吐提升。
- **“A2 支持融合”有型号、精度和算子版本。** [#24640](https://github.com/vllm-project/vllm-ascend/pull/24640) 在已安装配套算子的 910B3 上验证 routed W4A8 + shared W8A8 的融合，P/D 分机，测试输出长度为 1。这组测试不能推出固定平台在 910B2 上有相同分支或长输出加速。
- **专家权重可迁移，不等于原始 tensor 仍活着。** [#25594](https://github.com/vllm-project/vllm-ascend/pull/25594) 修复 950 W4A4 MXFP4 与动态 EPLB 的交界：融合后原 batched 权重已释放，迁移须登记实际的逐专家权重、E8M0 scales 和重建接收布局的 NZ 参数。这是兼容性证据，不是「开启 EPLB 提速」；移植时应先验证迁移后同一逻辑专家的输出，再看负载均衡。

</details>

<details>
<summary>放置与迁移的实证 · 固定计划、Cov-EPLB、HIXL 和 SGLang FlashRebalance</summary>

**换版本后，日志还能按打印时刻对齐吗？** vLLM `v0.36.0` 仍按[层内 rank 负载](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/vllm/distributed/eplb/eplb_state.py#L820-L836)计算均衡度。[同步后的统计量](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/vllm/distributed/eplb/eplb_state.py#L850-L863)异步拷到 CPU，[事件完成后才打印](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/vllm/distributed/eplb/eplb_state.py#L958-L977)，[main 快照](https://github.com/vllm-project/vllm/blob/a072c124bf6ad490609466d358139f2653c2b32b/vllm/distributed/eplb/eplb_state.py#L999-L1017)也保留了这一队列。按模型、重排周期及日志中的 step 关联路由和提交。

**怎样区分放置决策与迁移成本？**

- **冻结映射。** vLLM [v0.36.0](https://github.com/vllm-project/vllm/blob/v0.36.0/docs/serving/expert_parallel_deployment.md#L329-L338) 在非弹性 EP 下用 `initial_placement` 载入方案，`rebalance=false` 保持不变。每层每 rank 有 S 个槽时，额外槽数为 `EP × S − 逻辑专家数`。[该版注册检查](https://github.com/vllm-project/vllm/blob/v0.36.0/vllm/distributed/eplb/eplb_state.py#L526-L547)会拒绝没有加载指定映射的模型。12 月 29 日合入的 [草稿模型例外](https://github.com/vllm-project/vllm/blob/921a86a02bbd555d9cb08439bd23fbcf57205d40/vllm/distributed/eplb/eplb_state.py#L564-L587)允许草稿沿用默认放置，目标模型仍须匹配。重载后还要检查逻辑 ID 是否写回[当前副本槽位](https://github.com/vllm-project/vllm/blob/5eeeb05cf30b3909fd5e66d4575a14ec86f59ce7/vllm/models/deepseek_v4/amd/mega_moe.py#L296-L318)。
- **保持槽数，只换放置。** [vLLM 的 Cov-EPLB 实验](https://vllm.ai/blog/2026-12-12-cov-eplb-expert-load-balancing)在 8×B200、DeepSeek-V4.1-Flash、DP8、零冗余、关闭编译的三组 prefill 上，相对 Static EP，装载时分散共激活专家使吞吐提高 1.36%，再加在线交换时合计提高 3.29%。[装载](https://github.com/vllm-project/vllm/pull/73053)和[在线交换](https://github.com/vllm-project/vllm/pull/73582)仍在评审。[在线方案](https://github.com/vllm-project/vllm/blob/4c4c02613482381fd185bbbcc2ef148a9f795985/vllm/distributed/eplb/policy/covariance.py#L96-L118)要求每专家一份、分片等大，还会排除需保留节点内专家组的布局。
- **看权重何时可用。** 昇腾 [主线 #28433](https://github.com/vllm-project/vllm-ascend/pull/28433) 用事件限定等待范围，避免前台持续提交工作时等待整个 TorchNPU 共享队列排空。[HIXL READ 前](https://github.com/vllm-project/vllm-ascend/blob/cbb5616e8ccedac69c4113b21f8585102a9301fc/vllm_ascend/distributed/eplb/eplb_communicator.py#L879-L895)先等上一层消费结束，[后台线程](https://github.com/vllm-project/vllm-ascend/blob/cbb5616e8ccedac69c4113b21f8585102a9301fc/vllm_ascend/patch/platform/patch_eplb.py#L650-L672)在本层接收和格式转换完成后才发布 `pending_result`。[回移到 v0.35.0rc 分支](https://github.com/vllm-project/vllm-ascend/pull/28490)晚于 [rc1 发布](https://github.com/vllm-project/vllm-ascend/releases/tag/v0.35.0rc1)。
- **保持规划器，只换迁移方式。** SGLang [FlashRebalance](https://github.com/sgl-project/sglang/pull/59322) 于 v1.0.1 发布后的 12 月 23 日合入，按对端分组流水传输权重和 scale。[入口](https://github.com/sgl-project/sglang/blob/b3c5eba122795312cb3d3f2f1ca4807d316f9e16/python/sglang/srt/eplb/expert_location_updater.py#L159-L188)先分流 NPU，非弹性 EP 才尝试融合。[CUDA/NCCL + Triton 路径](https://github.com/sgl-project/sglang/blob/b3c5eba122795312cb3d3f2f1ca4807d316f9e16/python/sglang/srt/eplb/flash_rebalance.py#L221-L323)要求 EP 覆盖 WORLD，搬迁前全组核对映射和格式。映射不一致时报错，格式不兼容或任一 rank 设置 `--disable-flash-rebalance` 则共同走标准更新器。首笔传输之后不能再切换。
- **迁移快了多少，服务又快了多少？** 同一 PR 用 4 节点 × 4 GPU、单 NVLink 域、Kimi-K3.1-Pro、DP16/EP16、每卡 57 槽、间隔 1,000 步回放 AgentX（并发 256）。两组各重排 13 次。开启 FlashRebalance 后，第 2–13 次重排耗时中位数从 1.382 降至 0.377 s，每 rank 重排期峰值已分配显存的中位数增加 2.84 GiB。600 s 活跃窗口输出吞吐从 871 升至 902 tok/s（+3.6%），另有 180 s 排空。

</details>

### 稀疏注意力要跟到哪一页

MoE 选择要执行的专家，稀疏注意力选择要读取的历史位置。**这一步没算 top-k，下一步还读得到刚写的 key 吗？** 短 prefill 可能走 dense 而留下旧索引。有运行时 indexer 的 Ascend MTP 层可以[写完 K 再跳过选择](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/attention/indexer.py#L1170-L1195)，[静态共享层](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/attention/sfa_v1.py#L2472-L2503)直接复用上游索引。追查索引的生产层、有效长度和下一次读取。

<details>
<summary>三种跳过 top-k 的情况 · 页表转换、FlashMLA 空行与下一步 decode</summary>

MoE 的 k 选 FFN 专家，稀疏注意力的 k 选历史位置。跟一次查询，分别保留 indexer 的 K 写入、候选位置及有效长度、主 KV 页表版本、实际注意力后端。**同样没看到 top-k 核，可能有三种含义。**

| 现象 | 核对消费方和后续状态 |
|---|---|
| vLLM 短 prefill 直接走 dense MHA | [固定版](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/model_executor/layers/sparse_attn_indexer.py#L535-L565)看主 MLA 的 `prefill.use_dense_mha`，[主线](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/layers/sparse_attn_indexer.py#L599-L615)看 `prefill.route == DENSE_MHA`。还要求纯 prefill、非 FULL 且当前流不捕获。在[写入或已处理 indexer K 后](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/layers/sparse_attn_indexer.py#L823-L856)可直接返回未清空的 `topk_indices_buffer`。该步不读，不能拿缓冲旧值统计命中。读[阈值不一致与捕获回归](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/tests/model_executor/layers/test_mla_short_prefill_indexer.py#L131-L152)，比较下一步 decode 是否仍能选中新写的位置。 |
| 昇腾有运行时 indexer，`skip_topk` 为真 | [固定版](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/sfa_v1.py#L2025-L2069)和[主线](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/attention/sfa_v1.py#L2472-L2518)在这条路径仍执行 K 分支。[`compute_topk=False` 的返回点](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/attention/indexer.py#L1171-L1195)在缓存写入之后，随后读取共享索引。检查 indexer 自己的 slot 与序列长度，勿用主注意力的元数据代填，见[独立元数据测试](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/tests/ut/attention/test_sfa_v1.py#L317-L376)。 |
| 昇腾静态共享索引层 | 没有运行时 indexer，直接复用上游 top-k。主 KV 仍要写。如果既无 indexer 又未要求复用，[实现报错](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/attention/sfa_v1.py#L2494-L2508)。检查共享索引由哪一层、哪一步生成，尤其是切换图档位或跨流水段时。 |

**再核对地址空间。** 设页大小 16、逻辑位置 19，页内偏移为 3。两个请求的第 1 号逻辑页分别落到物理页 7 和 2，则连续 KV 页布局下应读槽 115 与 35。只有逻辑 ID 19 无法给出地址。若有物理跨距、分片或中间工作区，按实际布局还原。

- [vLLM 固定版 `forward_mqa`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/attention/backends/mla/flashmla_sparse.py#L1429-L1456)和[主线](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/attention/backends/mla/flashmla_sparse.py#L1867-L1897)按 KV 类型与混批决策分流。看 BF16 分支的[请求号、页表](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/attention/backends/mla/flashmla_sparse.py#L1027-L1049)和[本地槽转换](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/attention/backends/mla/flashmla_sparse.py#L1076-L1107)，DCP 还需筛本分片并返回有效长度。FP8 的[混批判断](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/attention/backends/mla/flashmla_sparse.py#L913-L941)影响是否需要 BF16 预填工作区。测显存时把索引缓存和临时区都算进去。
- 昇腾 [`_execute_sparse_flash_attention_process`](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/attention/sfa_v1.py#L1924-L1954)还按 TurboQuant、NoPE 与 C8 分流。以 [`npu_sparse_flash_attention`](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/attention/sfa_v1.py#L295-L324) 为例，传入 `sparse_indices`、块表和真实长度，并处理未写入的图填充行。与 [FlashMLA decode](https://github.com/deepseek-ai/FlashMLA/blob/98cea9223f942d0dac14e19a7151da860207d169/README.md#L153-L159) 的接口对照，后者的索引已编码物理页及偏移，不能再套一次页表。[FlashMLA prefill](https://github.com/deepseek-ai/FlashMLA/blob/98cea9223f942d0dac14e19a7151da860207d169/README.md#L169-L182) 展平多请求时还要调整偏移，按 `topk_length` 限制有效项。单独测[全无效索引](https://github.com/deepseek-ai/FlashMLA/blob/98cea9223f942d0dac14e19a7151da860207d169/README.md#L206-L210)，该 prefill 核预期零输出、`lse=+inf`，普通全屏蔽 softmax 参考可能给出 NaN。

做两轮对照。第一轮固定有效索引，在同一组位置上与掩码参考核比较输出、越界、空行和误差。第二轮恢复真实 indexer，与完整注意力分别比较质量、每次查询触及的不同 KV 页数、实际搬运量和整步时间。若选中位置数下降而触及页数不变，继续查看页内分散程度与预取粒度。

</details>

### 热点能否解释慢层？先做受控路由，再恢复真实分布

先对齐实际业务行。双 910C 的[公开微测](platform.md#sglang-的分派和有效计数)里，两卡物理接收始终是 64∶64，但去掉填充后，均匀和偏斜组分别是 32∶32 与 64∶0。先验证路由重放的峰均比，最后必须恢复真实门控再测质量。

<details>
<summary>合成偏斜为什么偏离目标 · 每源取整、共享路由表和空 rank</summary>

**两卡都收到 64 份分配，真实路由也可能是 64∶0。** [SAGE 分布式并行 · P5](https://workbench.sage.org.ai/#/topics/distributed-parallel-optimization?view=analysis&problem=p5&card=pr-sglang-47574) 对应的 [SGLang 双 910C 微测原始计数](https://github.com/AkiYangDev/sglang/blob/b091064f791ab77afd47b9ffb2e8f49b58dd4c67/eplb-micro-20261031/deepep_counts.json)里，每卡预留 8 行、4 行有效，top-8。两种构造下 DeepEP 接收计数都是 64∶64；从发送端剔除 padding、按目的 rank 汇总，均衡组是 32∶32，偏斜组却是 64∶0。把有效行降到零，接收计数仍是 64∶64。[NPU DeepEP 的默认统计路径](https://github.com/sgl-project/sglang/blob/9f4ee2cc165b2072890fac5c90afa2a4550fefce/python/sglang/srt/eplb/expert_distribution.py#L413-L418)改用屏蔽后的 TopK ID，是为了让 EPLB 看清有效分配，不代表实际搬运也变少。此处图回放的是计数器，dispatch/combine 走 eager；诊断慢层还要对照物理接收量和最后完成的 rank。

[Ascend #25777](https://github.com/vllm-project/vllm-ascend/pull/25777) 的 `enable_force_eplb` 在[普通 routed-expert 路径](https://github.com/vllm-project/vllm-ascend/blob/86e5d7adc9ba54365cc85911362d20ca76275571/vllm_ascend/ops/fused_moe/routed_experts.py#L567-L583)替换的是 expert ID，不是重新训练路由，也不执行副本优化。[目标比值](https://github.com/vllm-project/vllm-ascend/blob/86e5d7adc9ba54365cc85911362d20ca76275571/docs/source/user_guide/feature_guide/expert_parallelism_load_balancer.md#L256-L280)是同层同一步接收分配数的峰值除以全 EP 组均值，零负载 rank 也计入。目标大于 1 时要求固定线性放置，关闭 EPLB 和混合放置；每个 token 不能重复选择同一专家，故上界为 `EP × min(top_k, 每卡专家数) / top_k`。

**同样 8 个 token、16 条分配，目标 1.5，实际可能是 2。** 对 EP4、16 个专家、top-2、各源独立构造且无 padding 的例子，[生成器](https://github.com/vllm-project/vllm-ascend/blob/86e5d7adc9ba54365cc85911362d20ca76275571/vllm_ascend/ops/fused_moe/force_eplb.py#L122-L143)在每个源 rank 分别取 `round(本地行数 × 1.5 / 4)` 给 rank 0，再轮转余下的行。按这段整数运算可得到：

| 各源 token 数 | 各源分给热点的行数 | 四个目的 rank 收到的行数 | 实际峰均比 |
|---|---|---|---|
| 2、2、2、2 | 2、2、2、2 | 8、3、3、2 | 8 / 4 = 2 |
| 1、3、1、3 | 1、2、1、2 | 6、4、3、3 | 6 / 4 = 1.5 |

这是构造例，不是设备测速。对照[上游单测](https://github.com/vllm-project/vllm-ascend/blob/86e5d7adc9ba54365cc85911362d20ca76275571/tests/ut/ops/test_force_eplb.py#L75-L104)；[AllGather 共享列表](https://github.com/vllm-project/vllm-ascend/blob/86e5d7adc9ba54365cc85911362d20ca76275571/vllm_ascend/ops/fused_moe/force_eplb.py#L43-L58)在有偏斜时统一合成路由，不能把每个 rank 看到的列表再累加。固定源分布、backend 和图档位，从均匀扫到偏斜，按掩码后的实际行数画出最慢 rank 时间；再回放真实路由。若同一峰均比下差距仍大，追查逐专家 M 和源到目的的链路分布。若有成员根本没进入同一步，先查 [MoE draft 的 DP 同步](../runtime-scheduling/industry.md#source-lab-follow-a-batch-not-just-the-token-budget)，此时均衡不能恢复进度。

</details>

<details>
<summary>有效行已对齐，为什么切片、LoRA 和物理布局仍会改变结果？</summary>

**路由结果相同，为什么切片后专家输出变了？** 北京时间 12 月 30 日 06:08 合入的 [ROCm AITER #10176](https://github.com/ROCm/aiter/pull/10176) 在[排序入口](https://github.com/ROCm/aiter/blob/1922c7b71ccba770a9aa1031ae7bd94acf94b35c/aiter/moev2/segments/sort.py#L935-L965)将 Top-k ID、权重和专家掩码转为连续布局，避免底层按紧密排列读取[带步长的视图](https://github.com/ROCm/aiter/blob/1922c7b71ccba770a9aa1031ae7bd94acf94b35c/op_tests/test_moe_sorting.py#L1054-L1094)。作者在 MI300X 上与连续副本对照，`fused_moe` 通过的 Top-k 视图从 0/12 增至 12/12。另测 1,024 token、256 专家、Top-8，修复后连续输入的 Opus 单次排序中位数为 43.4 µs，ID 和权重均隔列取值时为 56.4 µs，包含复制开销。

**各专家行数相同，LoRA 也可能把算力摊薄。** 给每个专家 32 行，若四种适配器各占 8 行，16 行对齐的四个非空桶共需 64 行；集中到一种适配器只需 32 行。vLLM 的 [Punica 非调优分支](https://github.com/vllm-project/vllm/blob/562b8b37a009ec6062cb0de38ff5856af980c5cd/vllm/lora/punica_wrapper/punica_gpu.py#L604-L636)超过 [256 token](https://github.com/vllm-project/vllm/blob/562b8b37a009ec6062cb0de38ff5856af980c5cd/vllm/lora/ops/triton_ops/utils.py#L323-L336) 时，用 [`2 × M × top_k // (专家维度 × max_loras)`](https://github.com/vllm-project/vllm/blob/562b8b37a009ec6062cb0de38ff5856af980c5cd/vllm/lora/layers/utils.py#L118-L142)向上取二次幂并限制在 16–64，估计 `BLOCK_SIZE_M`。这是按配置估算，不是实时统计；把 `max_loras` 和实际活跃适配器分开扫。[#73980](https://github.com/vllm-project/vllm/pull/73980) 的 GB200、BF16、CUDA Graph 下，GLM-5 TP8、rank 64、4 LoRA、M=1024 的每层 LoRA 时间从 3955 降至 1054 µs；包含 align、w13、w2 和其他 kernel 改动，不是整层 MoE 或纯分桶消融。vLLM [v0.36.0](https://github.com/vllm-project/vllm/blob/v0.36.0/docs/features/lora.md#L605-L607) 中 LoRA 权重不随专家迁移，[启动检查](https://github.com/vllm-project/vllm/blob/v0.36.0/vllm/config/lora.py#L186-L195)会拒绝 LoRA 与 EPLB 同时开启。

**若模型在第一次路由前就装不下，先算物理存储。** 在 [SGLang arch22 的 fused MegaMoE](https://github.com/sgl-project/sglang/blob/68aa558e6e57f93a3cc73d1332d3cee48f73d28f/python/sglang/srt/hardware_backend/npu/moe/mega_moe.py#L96-L145) 中，连续的单专家视图仍可能共享整叠权重的底层存储，按基底描述符转 FRACTAL_NZ 会为每个专家放大分配。修复先复制到独立二维张量，转 NZ 后由专家列表持有并释放旧堆叠；arch35 和非融合路径不套用。[W4A8 测例](https://github.com/sgl-project/sglang/blob/68aa558e6e57f93a3cc73d1332d3cee48f73d28f/test/registered/unit/npu/quantization/test_npu_moe_methods_w4.py#L173-L213)同时检查物理字节和转回 ND 的内容；[#57021](https://github.com/sgl-project/sglang/pull/57021) 提交时作者尚未跑 NPU。分别记录装载峰值、稳态持有量与剩余 KV 页，不能由张量逻辑形状推算后两项。

</details>

<details>
<summary>主存中的专家 · 换入槽、图捕获、KV 预算与 CPU 执行</summary>

**高命中率能排除换入瓶颈吗？** 以 Ascend [`v0.35.0rc1` 的单卡 MRv2 卸载](https://github.com/vllm-project/vllm-ascend/blob/4ec488863837a0b4562a6217c302c3fa96652d9f/docs/source/user_guide/configuration/additional_config.md#L85-L101)为例，[硬件与并行检查](https://github.com/vllm-project/vllm-ascend/blob/4ec488863837a0b4562a6217c302c3fa96652d9f/vllm_ascend/distributed/expert_transfer/expert_offload_config.py#L39-L74)要求 950，拒绝 EP 和 EPLB，不能在 910B2 上直接复用。走 [eager 分支](https://github.com/vllm-project/vllm-ascend/blob/4ec488863837a0b4562a6217c302c3fa96652d9f/vllm_ascend/distributed/expert_transfer/expert_offload_manager.py#L265-L303)时，prefill 用整层缓冲。decode 若整批 `topk_ids` 去重后超过该层驻留槽数，也转用整层缓冲。开启[缓存统计](https://github.com/vllm-project/vllm-ascend/blob/4ec488863837a0b4562a6217c302c3fa96652d9f/vllm_ascend/distributed/expert_transfer/expert_offload_manager.py#L321-L346)且 `num_observed_tokens > 0` 时，常规 decode 只按观测行中的去重专家累计 hits/misses。超槽回退另记 `fallback_calls` 和加载量，不计入 hits/misses。prefill 不进这组计数。对照每层回退次数、`h2d_bytes` 和首用等待，另量 prefill 搬运。下文[图捕获的槽数条件](#热点能否解释慢层先做受控路由再恢复真实分布)还要计入填充行。

**专家放在主存，算在哪里？** 先区分 CPU 执行和设备按需取权重，再分别核对预填、解码和图回放。

- **vLLM-Ascend。** 950DT 或 950PR 单卡的[卸载指南](https://github.com/vllm-project/vllm-ascend/blob/3f890258a62f558a234ab4d8b8c9bd4c1223eb41/docs/source/user_guide/feature_guide/moe_expert_offload.md#L10-L38)限定 W4A8/W8A8 MXFP、无 EP 和 EPLB。[v0.35.0rc1 预填](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc1/vllm_ascend/distributed/expert_transfer/expert_offload_manager.py#L474-L517)交替复用两份整层缓冲，只从主存补缺。常规解码按需装入所选专家。上文 eager 路径按实际去重后的专家数判断是否回退，[图捕获与候选筛选](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc1/vllm_ascend/distributed/expert_transfer/expert_offload_manager.py#L633-L658)按每层 `填充后 token 数 × top_k ≤ 槽数` 把关。即使真实路由只碰了 6 个专家，16 行图、top-6 也要 96 个槽，84 槽不够。另核[有损 DSpark 专家池](https://github.com/vllm-project/vllm-ascend/blob/3f890258a62f558a234ab4d8b8c9bd4c1223eb41/docs/source/user_guide/feature_guide/moe_expert_offload.md#L107-L141)，同时设置保护位置与 `suffix_experts=0` 仍启用限制。[A2 BF16 支持](https://github.com/vllm-project/vllm-ascend/pull/28457)仍是提案。
- **SGLang Paged Experts。** [v1.0.1 的分页路径](https://github.com/sgl-project/sglang/blob/v1.0.1/docs/docs/advanced_features/paged_experts.mdx#L12-L32)仍在 GPU 执行专家。设每层有 K 个常驻槽，[eager](https://github.com/sgl-project/sglang/blob/v1.0.1/python/sglang/srt/layers/moe/paged_experts/executor.py#L70-L90)按实际不同专家分波，[自动定容](https://github.com/sgl-project/sglang/blob/v1.0.1/python/sglang/srt/layers/moe/paged_experts/sizing.py#L272-L284)则用各层 `K // top_k` 的最小值限制普通解码图。
- **同一开关换到 NPU 或 XPU。** v1.0.1 之后合入的 [ModelSlim 单 NPU 路径](https://github.com/sgl-project/sglang/blob/f7c1fbf3b90ee91adbf940533686b6a0ef77ee15/docs/docs/hardware-platforms/ascend-npus/optimization/paged_experts.mdx#L21-L76)要求 ND 权重，允许兼容布局在图内换入。转置 MX 权重需显式 K 并关闭两类图，[NZ 适配](https://github.com/sgl-project/sglang/pull/56942)仍待合入。[Intel XPU](https://github.com/sgl-project/sglang/blob/f7c1fbf3b90ee91adbf940533686b6a0ef77ee15/docs/docs/advanced_features/paged_experts.mdx#L108-L123) 默认关闭解码图。Arc Pro B60 24 GB 上，Qwen3-30B-A3B BF16、静态显存比例 0.8、8,192 token 预算时，自动定容保留每层 128 个专家中的 24 个。[sgl-kernel-xpu 多波路径](https://github.com/sgl-project/sglang/blob/f7c1fbf3b90ee91adbf940533686b6a0ef77ee15/python/sglang/srt/layers/moe/paged_experts/runners.py#L252-L262)先以 top-1、权重 1 还原逐项输出，最后用原权重归并。
- **多留 KV 与提前搬权重的代价各是多少？** [SGLang 的分页实测](https://www.lmsys.org/blog/2026-12-02-paged-experts/)在 RTX 5070 Ti 16 GB、Qwen3-30B-A3B GPTQ-Int4、预热后单请求下，把 KV 预算从 10,240 增到 40,960 token，K 从 91 降到 62，解码从 241.5 降到 218.3 tok/s。固定 K 后还要核对预取开销。[12 月 29 日的反例](https://github.com/sgl-project/sglang/pull/55514)中，L4、Qwen4-35B-A3B NVFP4、Marlin、页锁定主存、解码图、K=32，三轮各 3 个提示、每次生成 256 token，预拷贝中只有 44.01% 随后用到，解码吞吐下降 9.2%。[主线 `install`](https://github.com/sgl-project/sglang/blob/f7c1fbf3b90ee91adbf940533686b6a0ef77ee15/python/sglang/srt/layers/moe/paged_experts/precopy.py#L234-L246)跳过 `hc_count > 1` 的目标层，也不在 XPU 上安排这类跨层预拷贝。
- **KTransformers。** [官方安装说明](https://github.com/kvcache-ai/ktransformers/blob/ae67a6b0d5b55a13d557dcd6ee5a8af20e8b7876/kt-kernel/README.md#L285-L307)指定 `sglang-kt`。其[混合执行分支](https://github.com/kvcache-ai/sglang/blob/0480d1aff5552706dbc9402f3b347f562c100b31/python/sglang/srt/layers/moe/kt_ep_wrapper.py#L5907-L6008)先提交 CPU 工作，GPU 屏蔽 CPU 专家并重映射本地 ID，TP rank 0 等 CPU 结果再相加。先核对接口。[KT 0.7.3 的推理构造器](https://github.com/kvcache-ai/ktransformers/blob/ae67a6b0d5b55a13d557dcd6ee5a8af20e8b7876/kt-kernel/python/experts.py#L125-L146)要求传入 `gpu_experts_mask`，可以为 `None`。[上游 SGLang v1.0.1](https://github.com/sgl-project/sglang/blob/v1.0.1/python/sglang/srt/layers/moe/kt_ep_wrapper.py#L213-L229)只传专家数，[适配 PR](https://github.com/sgl-project/sglang/pull/45183) 已关闭未合入。

</details>

## Industry practice & engineering developments

沿 [AI Infra Atlas](https://infra.tokendancehub.com/) 的推理框架、互联和算子线索，回到各项目的源码、发布页和实测条件。可以带着同一份路由问三个问题。加权发生在哪一步？通信什么时候真的结束？移动专家的代价能否在热点消失前收回？

### DeepSeek 的两条执行路径

DeepInfer 的[分段路径](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/deepinfer/model_executor/models/v4_modules/mlp.py#L579-L617)等 DeepEP 收完后用端点组织 grouped GEMM，在两次矩阵乘之间消费路由权重。启动共享专家前记录事件，回程带上共享结果并由当前流等待。[融合路径](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/deepinfer/model_executor/models/v4_modules/mlp.py#L528-L563)把共享专家权重也交给内核。比较两条路径要等到两支都能交给下一层。

<details>
<summary>DeepInfer 离线引擎 · 设备准入、门控、副本表与加权位置</summary>

[DeepInfer 公开引擎](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/README.md#L33-L44)支持 SM100 和配 aarch64 主机的 Ascend 950，[昇腾依赖](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/README.md#L54-L62)列出 CANN 9.3。这里只追离线引擎。完整 KV 缓存系统、视觉编码与预填和解码的分离部署、DP 副本间的负载均衡不在这份发布里。

从 [`DeepseekMoE` 的选择条件](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/deepinfer/model_executor/models/v4_modules/mlp.py#L183-L201)到 [`forward`](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/deepinfer/model_executor/models/v4_modules/mlp.py#L571-L622)。两路都把有效掩码、偏置和 EPLB 的 `logical_to_physical_map`、`logical_count` 传入 [`bf16_mega_gate`](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/deepinfer/model_executor/models/v4_modules/mlp.py#L384-L403)。比较路由前要核对所用映射。

- **合在一个专家核中。** 支持的乘法组合还要通过 EP 域检查，NPU 仅在 `fp8xfp4` 下走这条路。[`is_within_nvl_domain`](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/deepinfer/model_executor/parallel_utils/parallel_state.py#L191-L196)对 NPU 或单 rank 直接返回真，不能由函数名推断昇腾的互联。[`mega_moe_forward`](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/deepinfer/model_executor/models/v4_modules/mlp.py#L528-L563)直接把 ID 和权重写进对称缓冲，传入共享专家权重和接收计数器，NPU 非预填还显式传 `low_latency=True`。
- **用 DeepEP 分段。** [dispatch](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/deepinfer/model_executor/models/v4_modules/mlp.py#L471-L491)总是展开，仅在预填且为 NPU 或 GPU 非 `compact` 预填时同步 CPU。等事件返回，从 `handle.psum_num_recv_tokens_per_expert` 取分组端点。[两次 grouped GEMM 之间](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/deepinfer/model_executor/models/v4_modules/mlp.py#L424-L458)的 `swiglu_forward_and_per_token_cast` 已消费路由权重。再加权会出错。读[回程调用顺序](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/deepinfer/model_executor/models/v4_modules/mlp.py#L600-L616)和 [combine 参数](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/deepinfer/model_executor/models/v4_modules/mlp.py#L492-L511)，先记事件，再提交共享专家计算，把共享结果作为 `bias`、先前事件作为 `previous_event`，最后由当前流等待。查 trace 要分别找回传启动、共享结果就绪与最终相加，才能判断隐藏了多少时间。

</details>

<details>
<summary>对照 DeepEP 的三个实现、容量分支、字节口径与 DeepInfer 部署资料</summary>

- **DeepSeek token transport.** [DeepEP V2.6](https://github.com/deepseek-ai/DeepEP/blob/091d508330867de3e77c00c2c1afda14bb6e1219/README.md) is CUDA/NCCL GIN; [DeepEP-Ascend 1.1](https://github.com/deepseek-ai/DeepEP-Ascend/blob/f5ea3045ba7f5c181b10f804f1eabd572db7b431/README.md) exposes a similar buffer API, not the same fabric or binaries. The Ascend release uses HCOMM/UBMEM/URMA and DeepJIT, with report measurements on **950DT, CANN 9.2.0, external Clos**, 16,384 tokens/rank capacity, H7168, top-6, FP8 dispatch/BF16 combine. Timings include issue and drain but exclude final epilogues. Its [GB/s counter](https://github.com/deepseek-ai/DeepEP-Ascend/blob/f5ea3045ba7f5c181b10f804f1eabd572db7b431/tests/ep/test_ep.py#L412-L430) counts logical received bytes **including local tokens**. In contrast, the [DeepGEMM-Ascend MegaMoE harness](https://github.com/deepseek-ai/DeepGEMM-Ascend/blob/fd5d22d85e17d6b47bab5587a53cde4a7c3c7cf7/tests/test_mega_moe.py#L295-L325) counts only remote FP8 pulls + BF16 pushes, excludes scales/metadata, and divides mean bytes per rank by the **slowest rank’s entire fused-kernel time**. Neither number is a link counter or decode latency; they are not interchangeable even at the same EP width.
- **DeepSeek 的冗余映射和权重就绪分两步。** 在 [DeepEP V2.6 的 CUDA 路径](https://github.com/deepseek-ai/DeepEP/blob/009ee50ae7f076c2e73a15318a4429a442971c5f/README.md#L345-L355)，[`lb_get_redundancy_mapping`](https://github.com/deepseek-ai/DeepEP/blob/009ee50ae7f076c2e73a15318a4429a442971c5f/deep_ep/buffers/ep.py#L890-L914) 统计整个 EP 组的路由，按对齐后的专家行数在各 NVLink 域内均衡，返回重映射后的物理 ID 和域内副本表。还要用 [`lb_prefetch_weights`](https://github.com/deepseek-ai/DeepEP/blob/009ee50ae7f076c2e73a15318a4429a442971c5f/deep_ep/buffers/ep.py#L916-L938) 把权重及 scale 放入预留槽，域内所有 rank 都要参与，即使本卡未分到副本。调用 `.wait()` 后再消费权重。只重放 ID 会漏掉复制成本，接口本身也没有规定生产服务多久迁移一次。
- **同叫 DeepEP，先查导入的是哪一个包。** DeepSeek 将 [Ascend/DeepEP 列为社区分支](https://github.com/deepseek-ai/DeepEP-Ascend/blob/574659ecb8808515d9c7dc1e42a49dfc0f4ddf71/README.md#L311-L314)。该分支的 [Mesh+Clos `ElasticBuffer`](https://github.com/Ascend/DeepEP/blob/586e9e2d77a8a6ef87df92f4785cf0aec50cbabe/docs/elastic.md#L24-L38) 在 Ascend 950、CANN 9.2.0 上按每 rank 容量 M 和调用参数选择首次 dispatch 的路径。以其[低时延配置](https://github.com/Ascend/DeepEP/blob/586e9e2d77a8a6ef87df92f4785cf0aec50cbabe/docs/elastic.md#L81-L93)为例，EP64、实际 32 行，每 8 个连续 rank 为一个逻辑 server。M=32 不按 server 去重，M=96 则去重，M=257 已超低时延上限。[选中 LL 后](https://github.com/Ascend/DeepEP/blob/586e9e2d77a8a6ef87df92f4785cf0aec50cbabe/ascend_deepep/backends/mesh_clos/elastic.py#L787-L823)工作区必须恰为 8 GiB，否则报错，[combine 沿用 handle](https://github.com/Ascend/DeepEP/blob/586e9e2d77a8a6ef87df92f4785cf0aec50cbabe/ascend_deepep/backends/mesh_clos/elastic.py#L1139-L1150)。
- **同一模型形状也要看容量。** 北京时间 12 月 30 日合入的 [Ascend/DeepEP #89](https://github.com/Ascend/DeepEP/pull/89) 改的是实验性 [MegaMoE](https://github.com/Ascend/DeepEP/blob/586e9e2d77a8a6ef87df92f4785cf0aec50cbabe/experiments/megamoe/README.md#L111-L117)。这一特例限于 28 核 950DT FullMesh、EP8/16、A8W4 后乘权，模型形状为 H=5120、I=2304、top-6、384 个路由专家加 1 个共享专家。[自动建缓冲区](https://github.com/Ascend/DeepEP/blob/586e9e2d77a8a6ef87df92f4785cf0aec50cbabe/experiments/megamoe/python/deep_ep_experimental/megamoe/backend.py#L133-L156)时，若每卡容量为 3,072–16,384 行，则仅初始化 MTE，小批也沿用它。作者固定 EP8，强制比较普通 MTE 与 URMA。在均匀随机和 rank 0 峰均比 1.1 两种路由下，3,072 行起 20 组中有 19 组 MTE 的最慢 rank 耗时 P50 更低，耗时降幅中位数为 3.09%。这是算子选路依据，未测请求时延。
- **DeepSeek local FFN and migration.** [MegaMoE/Mega Gate operator source](https://github.com/deepseek-ai/DeepGEMM-Ascend/tree/fd5d22d85e17d6b47bab5587a53cde4a7c3c7cf7/deep_gemm/include/deep_gemm) is separate from [DeepInfer expert shuffle](https://github.com/deepseek-ai/DeepInfer/blob/f894829c56c72ac9cfc5ecae95fbe3583c9b0e60/deepinfer/model_executor/eplb/shuffle.py#L115-L164). The latter publishes a layer's mirrored **weights**, synchronizes, overlaps remote reads with local copies and waits before populating extra slots; this does not establish any speed for per-step **token** traffic. The [public deployment Q&A](https://github.com/deepseek-ai/DeepInfer/blob/f894829c56c72ac9cfc5ecae95fbe3583c9b0e60/doc/inference_deployment_qa.md) describes the production design separately from the public offline engine. Its [GPU deployment](https://github.com/deepseek-ai/DeepInfer/blob/f894829c56c72ac9cfc5ecae95fbe3583c9b0e60/doc/inference_deployment_qa.md#L45-L63) uses small prefill groups (EP2–8) when experts already have enough rows, and wide decode groups (EP64–128) to reduce per-step weight traffic. The EP8/64 plot is an offline benchmark. [Ascend stack map](../../organizations/DeepSeek.md#ascend-full-stack-refresh-2026-11-26--28).

</details>

### SGLang 怎样把接收布局交给专家核

SGLang 自动模式按批中是否含 extend 选通信。低时延下[先执行接收回调或等事件](https://github.com/sgl-project/sglang/blob/59d352c8f45f7dbe1ce26663219679e6038f7486/python/sglang/srt/layers/moe/token_dispatcher/deepep.py#L1043-L1095)，再把设备上的实际行数 `masked_m` 和估计值 `expected_m` 交给专家核。估计值可为 9，真实均值却是 8。若拿前者做 EPLB，会丢掉逐专家偏斜。

<details>
<summary>normal 与低时延 · SGLang 的收发顺序、火山引擎部署及 Seed 算子对照</summary>

从 [SGLang v1.0.1](https://github.com/sgl-project/sglang/releases/tag/v1.0.1) 核对安装版本。以下链接固定在主线 `59d352c`。[`DeepEPDispatcher._get_impl`](https://github.com/sgl-project/sglang/blob/59d352c8f45f7dbe1ce26663219679e6038f7486/python/sglang/srt/layers/moe/token_dispatcher/deepep.py#L1384-L1392)读本批是否含 extend。[`auto`](https://github.com/sgl-project/sglang/blob/59d352c8f45f7dbe1ce26663219679e6038f7486/python/sglang/srt/layers/moe/utils.py#L403-L421)有 extend 选 normal，否则选 low_latency。显式指定的模式不变。

| 断点 | 能回答的问题 |
|---|---|
| [两种返回结构](https://github.com/sgl-project/sglang/blob/59d352c8f45f7dbe1ce26663219679e6038f7486/python/sglang/srt/layers/moe/token_dispatcher/deepep.py#L155-L182) | normal 给 `num_recv_tokens_per_expert` 列表。低时延分支同时给出设备上的 `masked_m` 和标量 `expected_m`。 |
| [低时延 `dispatch_a`](https://github.com/sgl-project/sglang/blob/59d352c8f45f7dbe1ce26663219679e6038f7486/python/sglang/srt/layers/moe/token_dispatcher/deepep.py#L1034-L1058) | `expected_m = (本地输入行数 × 组宽 × k + E) // E`，E 为专家数。例如 32 行、组宽 8、k=8、E=256，每个源同样大且无填充时平均 8 行，这个估计却是 9。空输入也能算出 1，不能当接收计数。 |
| [`dispatch_b`](https://github.com/sgl-project/sglang/blob/59d352c8f45f7dbe1ce26663219679e6038f7486/python/sglang/srt/layers/moe/token_dispatcher/deepep.py#L1062-L1095) → [`DeepGemmRunnerInput`](https://github.com/sgl-project/sglang/blob/59d352c8f45f7dbe1ce26663219679e6038f7486/python/sglang/srt/layers/moe/moe_runner/deep_gemm.py#L1597-L1611) | hook 或事件把接收完成接到当前流。沿 `use_masked_gemm=True` 看两种 M 如何一起进入 [FP8 masked GEMM](https://github.com/sgl-project/sglang/blob/59d352c8f45f7dbe1ce26663219679e6038f7486/python/sglang/srt/layers/moe/moe_runner/deep_gemm.py#L1005-L1019)。先核对逐专家有效行，再判断是否有填充。 |
| [`combine_b`](https://github.com/sgl-project/sglang/blob/59d352c8f45f7dbe1ce26663219679e6038f7486/python/sglang/srt/layers/moe/token_dispatcher/deepep.py#L1208-L1218) | 配了重叠流时，先让它等当前流，再调用 hook 或等事件，最后当前流等重叠流。计时截止到最后一个依赖，另看是否有其他微批的有效计算填入。 |

**火山引擎提供了一个显式选路例子。** [GPU 云服务器六机部署文档](https://docs.volcengine.com/docs/gpu/gpu-large-ep-deployment-of-deepseek-r1-model?lang=zh)用 SGLang `v0.5.2.byted.0.0.5.post1.202509291447`。V3.1 命令让两台预填机用 DeepEP normal、32 个冗余专家、EPLB 和双批重叠，四台解码机用 low_latency 和 DP32。预填概述写 DP4 + EP16，命令却传 `--enable-dp-attention --dp-size 16 --tp 16`。重现时先输出实际进程组，再解释通信量。该文无法证明托管服务的配置，也没有给出拆掉单项开关的对照。

**字节跳动 Seed 的 Triton-distributed 提供了独立的算子对照。** 在同一 [`EP_MoE`](https://github.com/ByteDance-Seed/Triton-distributed/blob/5faca681ba50fd6ac5fc7e99db6b885cdd0add2b/python/triton_dist/layers/nvidia/ep_moe.py#L231-L248) 层，固定归一化后的 top-k 和权重。先读 [`torch_fwd`](https://github.com/ByteDance-Seed/Triton-distributed/blob/5faca681ba50fd6ac5fc7e99db6b885cdd0add2b/python/triton_dist/layers/nvidia/ep_moe.py#L170-L227)，用 `all_to_all_single` 交换各目的行数，再分别发激活、系数和 ID。接收端按本地专家稳定排序，第一组 GEMM 后做 SwiGLU 并乘权，再做第二组 GEMM。撤销本地排序，反向交换，再撤销源端排序并按 k 求和。融合实现把[派发和第一组 GEMM](https://github.com/ByteDance-Seed/Triton-distributed/blob/5faca681ba50fd6ac5fc7e99db6b885cdd0add2b/python/triton_dist/function/nvidia/ep_moe_fused.py#L86-L132)接到同一个调用，让激活核读随激活派发的系数，[第二组 GEMM 和归并](https://github.com/ByteDance-Seed/Triton-distributed/blob/5faca681ba50fd6ac5fc7e99db6b885cdd0add2b/python/triton_dist/function/nvidia/ep_moe_fused.py#L133-L167)复用 dispatch 的布局描述。保持路由不变，分别调节收发使用的 SM 数，观察首块就绪和最后一块完成是否都提前。这里没有证据表明火山引擎示例加载了这份实现。

</details>

### NVIDIA 与其他后端怎样拆热点

**TensorRT-LLM** 的 [HALO-R](https://github.com/NVIDIA/TensorRT-LLM/blob/232e515e2ce3a6e53059a70bd51830ba4af91335/tensorrt_llm/_torch/moe/fused_moe/per_layer_dynamic_eplb/layer.py#L309-L379) 允许先拿到物理路由，后等辅助槽权重就绪。把“在哪算”和“何时能读到权重”分开计时，才看得出多复制一份能否缩短最慢 rank 的时间。

**NVIDIA Dynamo** 还会在请求进模型前影响负载。[候选日志](https://github.com/ai-dynamo/dynamo/blob/5386f0b4a176f91b5bf8b94ee96afe0a4f1f5040/lib/router/worker-selection/src/policy.rs#L1060-L1084)按 worker 与 DP rank 记录[缓存命中和在途工作决定的代价](https://github.com/ai-dynamo/dynamo/blob/5386f0b4a176f91b5bf8b94ee96afe0a4f1f5040/lib/router/plugins/builtin/src/default/scorer.rs#L149-L190)。[vLLM handler](https://github.com/ai-dynamo/dynamo/blob/5386f0b4a176f91b5bf8b94ee96afe0a4f1f5040/components/src/dynamo/vllm/handlers.py#L4341-L4364) 把选出的 rank 传给生成引擎，这时没有选 FFN 专家。改变请求去向后，各源实际送进门控的行数也可能改变。

<details>
<summary>Dynamo 的跨节点例子 · 全局 DP 编号如何换到本地</summary>

抽取 [`_to_local_dp_rank`](https://github.com/ai-dynamo/dynamo/blob/5386f0b4a176f91b5bf8b94ee96afe0a4f1f5040/components/src/dynamo/vllm/handlers.py#L2370-L2383) 做 CPU 检查。设 worker 的 `dp_range=(8,8)`，表示全局起点 8、宽度 8。输入 8、9、15 分别交给本地 0、1、7。7 和 16 越界，返回 `None` 交由引擎内部选。另一条 [SGLang decode 路径](https://github.com/ai-dynamo/dynamo/blob/5386f0b4a176f91b5bf8b94ee96afe0a4f1f5040/components/src/dynamo/sglang/request_handlers/llm/decode_handler.py#L965-L996)还分别传递预填和解码的 DP 信息。

让同一批请求分别走固定分配和缓存感知策略，保留请求 ID、选中 worker、全局与本地 DP、实际命中、未命中输入量、每步有效行及图档位。若 TTFT 下降而 decode 尾部上升，先对齐每个源的批量与组内同步长度，再固定路由重放。只比较服务的 DP 请求数无法定位某一层的热专家。

</details>

<details>
<summary>HALO-R 就绪信号、长窗副本成本、SM107 校验和本地 GEMV 分段上限</summary>

**TensorRT-LLM 同一层有两个就绪时刻。** 从 [v1.4.0rc8 预发布版](https://github.com/NVIDIA/TensorRT-LLM/releases/tag/v1.4.0rc8) 的 Wide EP 索引对照[已合入的 HALO-R #20887](https://github.com/NVIDIA/TensorRT-LLM/pull/20887)和主线 `232e515`。在 [`per_layer_dynamic`](https://github.com/NVIDIA/TensorRT-LLM/blob/232e515e2ce3a6e53059a70bd51830ba4af91335/examples/wide_ep/ep_load_balancer/README.md#L306-L318) 下，NVFP4、`MEGAMOE_CUTEDSL`、同一支持多播的 NVLink 域、纯 EP 和 attention DP 等条件先过关，解码图关闭。显式选 [`halo_r`](https://github.com/NVIDIA/TensorRT-LLM/blob/232e515e2ce3a6e53059a70bd51830ba4af91335/examples/wide_ep/ep_load_balancer/README.md#L320-L346) 替换默认 `halo_q`。EP 为 2 到 32 的偶数，每 rank 至少 4 个专家，最多 4 个辅助槽。每个超载 rank 提出最热的 4 个候选专家。

1. [`route`](https://github.com/NVIDIA/TensorRT-LLM/blob/232e515e2ce3a6e53059a70bd51830ba4af91335/tensorrt_llm/_torch/moe/fused_moe/per_layer_dynamic_eplb/layer.py#L309-L379)提交规划与复制，允许先做独立的共享计算。读[两条流](https://github.com/NVIDIA/TensorRT-LLM/blob/232e515e2ce3a6e53059a70bd51830ba4af91335/tensorrt_llm/_torch/moe/fused_moe/per_layer_dynamic_eplb/halo_r_planner.py#L7-L24)，主流等路由计数达到 `auxiliary_sms` 后可用物理槽号。此时辅助槽里的权重仍可能在传。
2. [中继复制](https://github.com/NVIDIA/TensorRT-LLM/blob/232e515e2ce3a6e53059a70bd51830ba4af91335/cpp/tensorrt_llm/kernels/moe/loadBalance/dynamicEplb/moeRebalanceRelayWork.h#L20-L45)让缺少该专家的接收端分担 32 KiB 切片。每片只从原持有者拉一次，再写给所有缺它的接收端。用普通单播搬权重，只多播 READY。最后一个 CTA 发布就绪信号，MegaMoE 读辅助槽前还要等它。若提前拿到槽号却没加速，分开量路由等待、权重等待、收尾等 `copy_idle` 的时间，以及为复制保留 SM 对共享计算的影响。

**长窗口是否值得迁移要另测。** 另一个 [`adaptive` 原型](https://github.com/NVIDIA/TensorRT-LLM/blob/232e515e2ce3a6e53059a70bd51830ba4af91335/examples/wide_ep/ep_load_balancer/README.md#L348-L356)按剩余解码步数估算可收回的复制成本，用较早的独立窗口复核，安装后还可回退。[官方 GB300 数据](https://github.com/NVIDIA/TensorRT-LLM/blob/232e515e2ce3a6e53059a70bd51830ba4af91335/examples/wide_ep/ep_load_balancer/README.md#L394-L411)用 DeepSeek-V4、EP16/32、MTP 3。等批量时每专家每步平均行数为 `EP × 每卡并发 × (1 + 草稿数) × k / E`。16 行时 EP16 的 step 时间增加 0.3%，32 行的收益跨轮不稳定，64–256 行的已测点降低 7.9%–25.4%。这些点来自较早修订版，每点只跑一次或少数几次。`rows_per_expert` 控制统计窗口，不能把 64 写成运行时开关或 HALO-R 收益。

**回到 vLLM 做正确性检查。** [SM107 上的 FlashInfer CuTeDSL](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/docs/serving/expert_parallel_deployment.md#L163-L177)需显式选择 `--moe-backend flashinfer_moe_ep_cutedsl --enable-expert-parallel`，适用 NVFP4/MXFP4 专家。DeepSeek-V4 路由上，[vLLM](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/layers/fused_moe/flashinfer_moe_ep.py#L388-L391)对 `FLASHINFER_SM107_MEGA_CHECK_ROUTES` 用 `setdefault` 写入 0。[所查 FlashInfer 主线](https://github.com/flashinfer-ai/flashinfer/blob/2938602ba6d2d530ca582f231be79f33f59d27c5/flashinfer/moe_ep/backends/mega/kernel/sm107/validation.py#L266-L294)自身也默认关闭。独立测试进程设为 1 才能用这组检查验证同一行有效 ID 不重复、在 `[0,E)` 内且分数有限，−1 槽忽略。设备断言会使该 worker 的 CUDA 上下文失效。

**切开一张卡上的长行段也有上限。** 天数智芯 [vLLM-Iluvatar](https://github.com/Deep-Spark/vllm-iluvatar/blob/ca1976415de89b0d16980a0cf9de2ebb2480ea05/vllm_iluvatar/model_executor/layers/fused_moe/experts/ilu_ixmm_fp4fp8.py#L304-L324) 的 `VLLM_ILU_MOE_SPLIT_GEMV_TILES` 默认关闭。要两次投影都能走成对分组 GEMV、三列布局且路由算子支持，才按 64 行拆分同一专家。这里增加本地行段，未跨 rank 增副本。[ivcore30 指南](https://github.com/Deep-Spark/vllm-iluvatar/blob/ca1976415de89b0d16980a0cf9de2ebb2480ea05/docs/guides/5-how-to-use-dp-ep.md#L489-L502)提醒，锁定的 `ixformer 70d6cfc8` 在多热点重度拆出至少 8 个槽时，解码耗时可能增加 3.2%–11.9%。复核时同时记录非空专家数、拆后槽数和尾块利用率，避免只按峰均比判断。

</details>

<details>
<summary>AMD 的融合与内存可见性、MiniMax M4 的 EP 宽度及重排周期、FlashMLA 的模型边界</summary>

- **AMD 的融合计时和通信正确性各看什么？** [AITER FlyDSL 图 5](https://rocm.blogs.amd.com/software-tools-optimization/flydsl_mega_moe_ep/README.html)在 MI355X、DeepSeek-V4.1-Flash、EP4 prefill、每 rank 16,384 行、A8W4 下回放放置后的路由，40 个层样本、两轮交替，分段同步改为融合执行后均值从 9.896 降至 4.235 ms/层。另一路 MoRI EPv2 的 FlyDSL 单机 dispatch 在可缓存的 cco 窗口上可能读到上一步的行或 ID。v1.2.6 发布后合入的 [修复](https://github.com/ROCm/mori/pull/1315)让[每个 block 在计数信号前执行系统级 release](https://github.com/ROCm/mori/blob/19fdb39e05bbf9feea8b6822c3ff8ca1631e2133/python/mori/ops/dispatch_combine_v2/intranode_kernels.py#L348-L367)。8×MI355X、ROCm 7.2.0、每 rank 至多 512 token，作者在 48,000 次 dispatch 中观察到的旧数据读取从 540 次降至 0。
- **MiniMax M4：为什么不把 EP 一直加宽？** [技术报告 §3.3.3、图 12](https://github.com/MiniMax-AI/MiniMax-M4/blob/d9eb072eccf724f68ad96c53d0a57cd887d4843c/docs/MiniMax_M4_Technical_Report.pdf#page=23) 的 AFD 把多个 attention rank 的小微批送给固定宽度 EP16 FFN 组，以增加每个专家收到的行数，而不迫使 attention 也扩大 batch。模型中 combine 先于 FFN 算力饱和；EP32 降低了交叉点的时间，却没有提高有用的单专家 token 上限。图 12 是归一化分析模型，不是 EP16/32 实机吞吐对照。可检验的预测是：只增加 FFN 侧聚合时，若 combine 等待上升而 step 不再缩短，就不应继续优化单个 GEMM。
- **同一份路由统计，不同生命周期。** [M4 §6.4.2、图 26](https://github.com/MiniMax-AI/MiniMax-M4/blob/d9eb072eccf724f68ad96c53d0a57cd887d4843c/docs/MiniMax_M4_Technical_Report.pdf#page=51) 中，训练用 minibatch 统计做跨节点权重与优化器状态重排，并在单层临时复制热点专家；下一轮 rollout 则在权重同步时部署常驻映射，轮内保持静态。报告的 rollout decode 吞吐 +18% 是联合设计对无 EPLB 基线，不是训练中的临时复制单独加速在线推理。[企业资料总览](../../organizations/MiniMax.md#minimax-m4--modelsystemhardware-co-design-2026-12-04)。
- **Sparse attention.** Read the model's indexer and selected-history contract separately from the fused operator: [DeepSeek FlashMLA](https://github.com/deepseek-ai/FlashMLA/blob/98cea9223f942d0dac14e19a7151da860207d169/README.md) is a V4.1 operator/library artifact with its own KV ABI, not proof that an indexer or compressed-KV variant keeps the dense model's output.

</details>

<a id="a-measurement-recipe-for-unfamiliar-moe-bottlenecks"></a>

### From a layer trace to a serving claim

给出同一批请求的逻辑选择、实际分派、最迟归并和完整 step，再给满足时延约束的成功请求数、质量与总吞吐。比如[双卡历史筛选](platform.md#双卡-ep-筛选与请求配对)里，P3-C8 输出吞吐略升，首 token 的 P95 却更慢。先用[单变量实验](platform.md#怎样判断改动值得保留)解释差异，再决定是否保留改动。

<details>
<summary>从层到服务 · 固定拓扑重放、前缀命中、KV 预算与负结果</summary>

1. **先定位步骤。** 同时记录 step/layer、实际 TP/DP/EP/PP groups、prefill/decode/verify、有效 token 和 graph bucket、逻辑 top-k/权重、物理 slot map 的版本。取 rank 时间线上的 dispatch 完成 → 首个可计算分片 → 最后一个本地 FFN 分片 → combine 可消费；融合核无这些可见边界时，标为整体耗时，用分阶段实现做对照，不把异步提交时间当完成时间。
2. **再做一次可证伪的重放。** 以单机 910B2 为例，先检查版本、算子包与实际路由。若固定平台的 EP2 实际选中 ALLGATHER，就研究已选路径的流量、分组小 M 和负载偏斜。固定捕获的 `topk_ids/weights` 与专家权重，分别改变物理映射、通信实现或分块形状；多个因素变动的性能差只能归给组合方案。无副本支持时，用不增加副本的静态映射或离线重放验证 skew 假设，不声称动态复制有效。
3. **判断收益归属。** 比较相同模型、精度、热身、到达轨迹和输入/输出长度下的最慢层、完整 step、TTFT/ITL 分位数及满足固定阈值的 goodput。冻结 expert 或 KV 配额可以隔离机制；再放开总 HBM 预算内的 admission，看容量是否改变结论。[CRAFT §5.2](https://proceedings.mlsys.org/paper_files/paper/2026/file/3a7f9e485845dac27423375c934cb4db-Paper-Conference.pdf#page=8) 研究的是该给哪些层副本；[VAMP §VI-B 的 LMCache 回放](https://arxiv.org/html/2609.13537v1#S6.SS2) 则把专家页让给前缀：128 会话下从 vLLM 换成 VAMP-15，P99 TTFT 从 29.3 s 降至 4.01 s，60 分钟内完成的轮次占比却从约 95% 降至 72%。多轮任务中，逐 token 变慢会推迟下一轮；别只看已返回的首 token。

**从企业机制到实验假设。** [DeepSeek 部署 Q&A](https://github.com/deepseek-ai/DeepInfer/blob/f894829c56c72ac9cfc5ecae95fbe3583c9b0e60/doc/inference_deployment_qa.md#expert-parallel-load-balancing) 的 GPU 示例区分统计窗口与迁移周期：prefill 从 100 / 1,000 步起，decode 从 1,000 / 10,000 步起。可迁移的是问题，不是这两个默认值：热点持续多久，能否在漂移前收回移动权重和占用 KV 的代价？[vLLM #70343](https://github.com/vllm-project/vllm/pull/70343) 已合入，给出另一种反例：两个串行层的最忙 rank 相反，整体平衡但每层都在等。该 PR 修改的是 ROCm **同步** EPLB 的重排判定；其 MI355X 实测 balancedness 与 offline replay 估计吞吐不是同一证据。

**同样开启 EPLB，缓存命中率会改变判断吗？** [Ascend 的负载估算](https://github.com/vllm-project/vllm-ascend/blob/6b8ce93a75cf0cb118b4b0d02b0d11d8f573dd53/docs/source/user_guide/feature_guide/expert_parallelism_load_balancer.md#L36-L53)中，prefill 看每个 die 每步未缓存的输入 token，decode 看每个 die 的并发数乘验证宽度。[零冗余重排](https://github.com/vllm-project/vllm-ascend/blob/6b8ce93a75cf0cb118b4b0d02b0d11d8f573dd53/docs/source/user_guide/feature_guide/expert_parallelism_load_balancer.md#L68-L78)能拆开同卡上的两个热点，无法把同一专家的请求分给多个副本。把每次迁移的字节、持续受益的步数和挤掉的 KV 页一起记录。

- [vLLM-Ascend 的 A5 对照](https://vllm.ai/blog/2026-12-18-vllm-ascend-eplb)在单机 8×A5、CANN 9.3.0、DeepSeek-V4.1-Flash MXFP、5-token MTP、DP8/TP1/EP8 混部、仅解码全图、16K/1K、并发 64 的 256 个请求上，关闭 EPLB 对比异步 STAIR + HIXL + 8 个冗余专家，输出吞吐 562.5 → 604.5 tok/s，P99 ITL 726.3 → 603.1 ms。期间提交 11 次重排，整体分位数不能排除个别提交有等待，也分不出 HIXL 单项贡献。
- [SGLang 的独立 prefill 对照 §8](https://www.lmsys.org/blog/2026-12-23-deepseek-v41-flash-h200-1p1d)中，DeepSeek-V4.1-Flash、EP4/TP4、DeepEP、并发 8，开 EPLB 后，目标前缀命中率 0.70 时 TTFT 2,299 → 2,085 ms，0.93 时 854 → 856 ms。后者仅差 2 ms，未报告误差区间。[原 PR](https://github.com/sgl-project/sglang/pull/50710) 的双 rank CPU/Gloo 回归检验 E8M0 字节保真，[v1.0.1 的 P2P 视图](https://github.com/sgl-project/sglang/blob/v1.0.1/python/sglang/srt/eplb/expert_location_updater.py#L223-L246)避免数值转换。计时比的是均衡开关，与该文 1P1D 融合实验和 AgentX 回放分开。

</details>

**Related foundations:** [Kernel execution](../kernels-compilers.md) · [Quantized representation](../quantization-compression/papers/README.md#foundations) · [Distributed topology](../distributed-serving.md) · [Request-level scheduling](../runtime-scheduling.md).
