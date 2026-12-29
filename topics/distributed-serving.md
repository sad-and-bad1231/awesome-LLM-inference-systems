# Distributed & Disaggregated Serving

[← Topics](README.md) · [← Home](../README.md)

[固定平台实验](#固定平台实验) · [同题对照](#同题对照) · [问题速查](#问题速查) · [上游](#open-source-ecosystem) · [企业实践](#industry-practice--engineering-developments)

## Overview & principles

Distributed inference changes physical placement of computation and state. TP/PP/EP/CP, disaggregation, KV transfer and topology interact with communication, load imbalance and failure recovery; evaluate goodput and cost, not just aggregate throughput.

### Locate the bottleneck before choosing a parallelism strategy

先标出**什么状态留在谁手里，下一步在等谁**。TP 组共同执行一层，PP 阶段传相邻层的激活，CP 分片序列并合并注意力结果，P/D 则在两个引擎之间交接一份可继续解码的状态。四者都可能在 trace 上出现“等通信”，但修复路径不同。下表是论文的另一种读法，不另建一份书目。

| 观察到的症状 | 怎样排除最相似的另一种原因 | 该读哪组工作 |
|---|---|---|
| **卡加倍，短 decode 反而变慢。** 是算子变小、链路传得慢，还是某个 rank 来得晚？ | 在同一 batch、相同 token 位置上对齐各 rank **上游最后一个 kernel → 同一 collective → 下一消费者**。多数 rank 先到、一个 rank 晚到，先查慢 rank 上游；近同时到达且传输时间随 payload 或映射改变，再查互连。比较相同物理卡数下一个宽 TP 与多个窄 TP 副本，另报每请求 ITL 和全机 goodput。 | [TP 与 fabric](#reduce-tp-communication-or-map-execution-onto-the-fabric)；若空白只在相邻 stage 间出现，转 [PP 气泡](#keep-pipeline-stages-and-microbatches-busy)。 |
| **长历史续写，TTFT 随节点数改善，短续写却不改善。** | 固定完整历史长度，独立扫未缓存后缀；再固定后缀扫历史。新 Q 短时比较传 Q、归并部分注意力与移动大块历史 KV，不把偏离全局注意力语义的方法当等价 CP。 | [Pass-Q/Pass-KV、LoongServe 与近似方法](#distribute-long-context-attention-and-manage-sequence-shards)：前者解决固定上下文下搬什么，后者还解决谁可借出算力、弹性重分片搬多少。 |
| **长 prompt 把别人的 token 间隔拉长；拆 P/D 后 P 排队或 D 空等。** | 先以同卡数的 chunked 共置为对照，固定请求到达、前缀热度和输出长度，区分 prefill 干扰、静态配比错误和交接开销。若 D 无余量，借 D 做 prefill 可能以更差 ITL 换 TTFT。 | [DistServe、Splitwise](#foundations)分别关心双 SLO 容量和阶段设备成本；[阶段借用](#isolate-prefill-and-decode-without-freezing-capacity)与 [EcoServe](https://www.usenix.org/conference/osdi26/presentation/du)的少搬运路线不是同一方案。 |
| **链路没打满，D 已预留页却迟迟没有 token。** | 分开量等分配、等地址/布局、复制、等其余 rank 和可运行后排队。用可用页数、在途字节、每个 rank 最后完成时刻区分容量、传输与状态可消费三种阻塞。只升级网卡不会缩短“第一笔还未提交”的空隙。 | [交接与恢复](#pd-交接前缀恢复与迁移)、[远端显存与活跃 KV 访问](#远端显存与活跃-kv-访问)。一次交接按请求付费，远端注意力则可能每层、每个 decode step 都付费。 |
| **Attention rank 空闲而专家侧落后；或换卡型后流水头尾速度失配。** | 前者按 dispatch→各专家计算→combine 对齐最慢分支，区分 token 倾斜和跨域链路；后者先按设备测本地 stage 服务率，再检查跨设备 layout 转换、复制及两侧排队。不能用平均卡利用率代替其中任一项。 | [Attention/FFN 拆分](#separate-attention-from-expert-or-other-compute)、[异构放置](#异构集群放置pd-配比与跨芯片-kv-交接)。谁被路由到哪个专家属于 [MoE](moe-sparse-execution.md)。 |
| **副本已启动，长请求仍没续上。** | 分别打点：最后一个源端可见 token、源页可释放、目标端首个新增 token、恢复目标吞吐。冷启动看权重/执行图；有状态迁移还须核已提交 token 边界、KV 或循环状态与追赶日志。提前通知下成功迁移不是无预警丢卡恢复。 | [副本冷启动](#权重执行图与副本冷启动)、[请求连续性](#请求连续性迁移和局部故障)：SpotServe、DéjàVu、GDNShift 分别依赖通知窗口、冗余状态与追赶机制。 |

**专题分工。** 页面是否命中、哪些历史必须保留，归 [KV](kv-cache-memory.md)；状态已就绪后，哪条请求先占 step 的 token/slot，归 [Runtime](runtime-scheduling.md)。这里关心的是跨哪个 rank/设备/实例、移动了什么、何时才可消费；同一请求往往要连读三页。

## Open-source ecosystem

### 固定平台实验

[固定实验平台](README.md#固定实验平台) · vLLM `v0.32.0` + vLLM-Ascend `v0.32.0rc1`

**相同设备预算下，阶段隔离能否覆盖交接等待？** 在模型、精度、并发和设备预算相同且支持所选连接器时，比共置与分离。普通 Mooncake P2P 的[传输结果](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py#L2791-L2825)分开发送完成、接收完成、接收失败和无效块。核心[预分配与延迟缓存](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L1242-L1269)之后，[接收完成的请求](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L3175-L3189)在调度器处理完成信号并解阻时回到 WAITING 或 PREEMPTED，后续还要通过准入与分配。

**判读**　用请求 ID 对齐 P 端计算结束、D 端容量就绪、传输完成、首轮实际执行及客户端第一个和第二个输出。固定冷热比例，对比联合达标吞吐和首个间隔。若首字在 P 端发送，只看 TTFT 会隐藏交接等待。分层推送、共享前缀与这条 P2P 路径分开记。

**边界示例**　同一请求已收到完成信号，但活跃槽已满，[等待循环](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L912-L934)可在检查请求前停止。若资源充足，通过解阻后可在本次循环继续尝试准入。把信号到解阻、解阻到实际执行分开，才能判断加带宽是否有用。

### 上游与跨平台资料

以下项目、PR、版本矩阵及 main 源码各有自己的适用范围。实验以本页上方的固定组合为准。

- **Ascend serving:** [vLLM-Ascend P/D design (v0.27.1rc)](https://docs.vllm.ai/projects/ascend/en/v0.27.1rc/developer_guide/Design_Documents/disaggregated_prefill.html) distinguishes decode-side pull from prefill-side layerwise push. The documented asymmetric TP path requires prefill TP to be a larger integer multiple of decode TP; the guide does not support mixing A2 and A3 across the two stages.
- **Ascend communication:** [CANN 9.1 HCCL `Iterate`](https://www.hiascend.com/en-sg/document/detail/en/CANNCommunityEdition/910/API/ascendcopapi/docs/en/api/SIMD-API/advanced_api/hccl_communication/HCCL-Kernel/Iterate-99.md) exposes per-step buffers for supported collective algorithms, so compute can be pipelined with communication at finer granularity. This specific API is documented for Atlas A3, not Atlas A2 or Ascend 950.
- **GPU comparison:** [vLLM disaggregated prefill](https://docs.vllm.ai/en/stable/features/disagg_prefill/) and the [NIXL compatibility matrix](https://docs.vllm.ai/en/stable/features/nixl_connector_compatibility/) show how KV layout and model architecture constrain P/D: replicated MLA KV does not use head splitting under heterogeneous TP. [llm-d](https://llm-d.ai/docs) is a deployment reference; [DeepEP](https://github.com/deepseek-ai/DeepEP) covers MoE token dispatch and combine, a different path from P/D KV transfer.

### Follow a request through P/D: route, reserve, transfer, admit

Reading snapshot: 2026-12-10. The links below pin independently inspected `main` snapshots. The [Ascend CI pairing](https://github.com/vllm-project/vllm-ascend/blob/ee00c3a533b9789f8f91d8b05d16ceb6e61d7f13/.github/vllm-main-verified.commit) names vLLM `5799338f25e53178765f3878425e29b81eedd6ad`; it does **not** pair Ascend with the newer vLLM main cited here. Source presence does not certify a release, a topology, or a hardware run.

| Decision boundary | Read the implementation | Practical consequence |
|---|---|---|
| Who should prefill? | llm-d's [prefix decider](https://github.com/llm-d/llm-d-inference-scheduler/blob/d40d35861332ddab412a0ceb4ea85177801592cd/pkg/epp/framework/plugins/scheduling/profilehandler/disagg/prefix_based_pd_decider.go) estimates the uncached suffix from input length and matched cache blocks; its separate [KV compatibility wrapper](https://github.com/llm-d/llm-d-inference-scheduler/blob/d40d35861332ddab412a0ceb4ea85177801592cd/pkg/epp/framework/plugins/scheduling/profilehandler/disagg/kv_compat.go) can fall back to decode-only or fail the prefill profile explicitly. Dynamo's [conditional bypass](https://github.com/ai-dynamo/dynamo/blob/fbc58ceb4a4e8f8574bf12b606601dbe21bcb2e9/lib/router/host/src/prefill_router/conditional_bypass.rs) can deny local prefill when the configured decode-load gate is busy or unknown. | A prompt can be long but cheap to prefill locally after a prefix hit. Conversely, a long uncached suffix can congest decode. Router cache state is an estimate; it is not proof that the selected destination has usable KV. |
| Who initiates the copy, and what does “finished” mean? | NIXL [pull scheduler](https://github.com/vllm-project/vllm/blob/198327ec5a24368cfb03f0667bc181820d24c048/vllm/distributed/kv_transfer/kv_connector/v1/nixl/pull_scheduler.py) and [worker](https://github.com/vllm-project/vllm/blob/198327ec5a24368cfb03f0667bc181820d24c048/vllm/distributed/kv_transfer/kv_connector/v1/nixl/pull_worker.py): D issues READs. With push, D [registers destination blocks](https://github.com/vllm-project/vllm/blob/198327ec5a24368cfb03f0667bc181820d24c048/vllm/distributed/kv_transfer/kv_connector/v1/nixl/push_scheduler.py#L122-L208) (no `transfer_id` on D → local prefill); P [matches the ID](https://github.com/vllm-project/vllm/blob/198327ec5a24368cfb03f0667bc181820d24c048/vllm/distributed/kv_transfer/kv_connector/v1/nixl/push_worker.py#L421-L454) and issues WRITEs after prefill, not as each layer finishes. | P's `finished_sending` is not proof D received KV. When the lease expires with a WRITE still in `PROC`, the [v0.32.0 test](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/tests/v1/kv_connector/unit/test_nixl_push_connector.py#L1096-L1117) expects the worker to report the request ID. After [#66795](https://github.com/vllm-project/vllm/pull/66795), the [same test](https://github.com/vllm-project/vllm/blob/198327ec5a24368cfb03f0667bc181820d24c048/tests/v1/kv_connector/unit/test_nixl_push_connector.py#L1249-L1285) requires waiting for the WRITE to drain. Lease cleanup can still report the ID even if another WRITE failed. |
| How does Ascend overlap the copy? | The [Mooncake design](https://github.com/vllm-project/vllm-ascend/blob/ee00c3a533b9789f8f91d8b05d16ceb6e61d7f13/docs/source/developer_guide/Design_Documents/disaggregated_prefill.md) separates P-first/D-pull from D-first/layerwise push. With `MooncakeConnectorV2`, `use_layerwise=true` selects experimental push; P records a cache-write event in the layer hook, and `wait_for_save` drains the step's sends. D waits for completion from every P rank, including ranks with no data to send. SWA/circular/Mamba wait for the final chunk rather than exposing each partial chunk. | D reserving space, P recording a device event, and D being allowed to decode are distinct milestones. If P may still write after an HTTP error, D retains the blocks until writes drain; the documented permanently lost-P case can exhaust D's pool. |
| When is D runnable? | SGLang's [decode queues](https://github.com/sgl-project/sglang/blob/d62a6359cabad2b9041e15aae6e14e07b470b6fe/python/sglang/srt/disaggregation/decode.py) allocate destination KV after the handshake, poll transfer, and only then populate the prebuilt-batch metadata used to merge into running decode. Dynamo's [handoff](https://github.com/ai-dynamo/dynamo/blob/fbc58ceb4a4e8f8574bf12b606601dbe21bcb2e9/lib/router/host/src/prefill_router/handoff.rs) separately handles decode admission rejection and cancellation of unneeded prefill. | Application cancellation and safe release of transfer-owned buffers must be tracked separately. A queue removal alone does not retire in-flight writes. |
| Are the P/D layouts compatible? | The [NIXL matrix](https://github.com/vllm-project/vllm/blob/198327ec5a24368cfb03f0667bc181820d24c048/docs/features/nixl_connector_compatibility.md) separates head-sharded attention, replicated MLA KV, and hybrid SSM state: replicated MLA requires no head split; hybrid SSM heterogeneous TP has integer-multiple and state-layout constraints. The [Ascend design](https://github.com/vllm-project/vllm-ascend/blob/ee00c3a533b9789f8f91d8b05d16ceb6e61d7f13/docs/source/developer_guide/Design_Documents/disaggregated_prefill.md) also constrains P/D topology and documents no A2↔A3 mix. | Matching model identifiers or having RDMA is insufficient. Check local/destination dtype, cache-group components, block layout, TP/CP/PP mapping, and supported transport before comparing throughput. |

Where supported, compare co-location, pull and push as separate arms. Sweep uncached suffix length and D slots independently. In the [single-host experiment](#a-single-host-experiment-that-separates-bandwidth-from-capacity), also track how long D holds blocks before first use and after failure: more outstanding reservations can erase a transfer win. For ownership inside an engine, see [KV cache](kv-cache-memory.md).

### Three source checks: group membership, reservation, and usable state

2026-12-11 源码快照。以下 vLLM、SGLang 与 vLLM-Ascend 分别核对；[此版 Ascend 的 CI 配对](https://github.com/vllm-project/vllm-ascend/blob/65278fbc5d0254edca06301638577800bd054eef/.github/vllm-main-verified.commit)是 vLLM `9d86a6a3`，仅说明该快照的 CI 依赖。固定实验使用本页[固定平台实验](#固定平台实验)指定的发布组合。

- **不要从并行度猜通信域。** [vLLM `initialize_model_parallel`](https://github.com/vllm-project/vllm/blob/a4050053a9d21a1cc4f53c57da65ed018fb0e600/vllm/distributed/parallel_state.py#L2128-L2155) 给出 TP2/PP4 八 rank 的反例：TP 对是 (0,1)、(2,3)…，首个 PP 组却是 (0,2,4,6)。[DCP 建组](https://github.com/vllm-project/vllm/blob/a4050053a9d21a1cc4f53c57da65ed018fb0e600/vllm/distributed/parallel_state.py#L2311-L2331) 在既有 rank 上重组，覆盖完整 TP×PCP 时还要保证 rank 顺序与 collective 输出一致。判断“是否跨慢链路”，要拿实际 group 成员去对物理拓扑，不能把每个并行度都乘作新增设备。
- **有空闲 HBM ≠ 能预留 ≠ 传输完成。** SGLang [`_admit_preallocation`](https://github.com/sgl-project/sglang/blob/17f75650225b8be206dac66ca6f628fb5ba25f7a/python/sglang/srt/disaggregation/decode.py#L699-L745) 看分池预算、可回收页和所需状态槽；[`process_decode_queue`](https://github.com/sgl-project/sglang/blob/17f75650225b8be206dac66ca6f628fb5ba25f7a/python/sglang/srt/disaggregation/decode.py#L4702-L4744) 有待恢复的 retracted 请求时暂缓新预分配，但已占页的 transfer 仍会轮询，完成后才移入 waiting queue。[预分配循环](https://github.com/sgl-project/sglang/blob/17f75650225b8be206dac66ca6f628fb5ba25f7a/python/sglang/srt/disaggregation/decode.py#L1823-L1874)遇到本次暂不可排的 LoRA 请求会 `continue`；但[分池 reservation 不满足](https://github.com/sgl-project/sglang/blob/17f75650225b8be206dac66ca6f628fb5ba25f7a/python/sglang/srt/disaggregation/decode.py#L1955-L1970)会 `break`。可验证队首阻塞：保持同优先级、无在途复制和相同可用页，比较“大请求在前、小请求在后”与相反次序；仅前者的小请求若未提交第一笔传输，不能归咎带宽。另记持页传输中、完成后等待调度两段。
- **源端释放与目标端可运行是两个时刻。** Ascend [Mooncake D2RH 设计](https://github.com/vllm-project/vllm-ascend/blob/65278fbc5d0254edca06301638577800bd054eef/docs/source/developer_guide/Design_Documents/disaggregated_prefill.md#L173-L203)及[分组 staged copy 实现](https://github.com/vllm-project/vllm-ascend/blob/65278fbc5d0254edca06301638577800bd054eef/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_d2rh_connector.py#L1356-L1436)：P HBM→D DRAM 完成就允许 P 释放；D 还要分配 HBM、等 H2D 完成。D 主存已有前缀只省第一跳，命中本地 HBM 才可能再省第二跳。这个 connector 不能与“P 逐层写 D HBM”或“D 每步访问远端 KV”互换。

**控制面优化不等于链路提速。** [AscendStore scheduler lookup](#kv-transfer--communication-28) 将地址准备前置；下文只用同为 DRAM 命中的两组恢复前缀试验比较。

### 切完上下文，每个 rank 真有两段 query 可算吗？

[SAGE 分布式并行 · P4](https://workbench.sage.org.ai/#/topics/distributed-parallel-optimization?view=analysis&problem=p4&card=pr-ascend-22983) 的反例要用**本步新调度的 query 长度**来算。以 MRv2、PCP=8、DCP>1 的单条 prefill 为例，只看一个 PCP 组。[固定 Ascend](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/pcp_manager.py#L155-L176) 在[不分摊 decode 的路径](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/context_parallel/common_cp.py#L14-L27)沿用 [Core 的切分规则](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/pcp_manager.py#L222-L282)。225 个 token 按宽度 15 切 16 段，末段为空，于是退回每个 PCP rank 复制 225 行。只多来一个 token，末段有了 1 行，就能切成一个 rank 16 行、其余七个各 30 行。

[Ascend #22983 的切分实现](https://github.com/vllm-project/vllm-ascend/blob/eccac8454d244e870029ee348674ca4491769aff/vllm_ascend/worker/v2/pcp_manager.py#L280-L326)保留每个 rank 15 行头段，把余下 105 行分到八个尾段，225 变成七个 rank 各 28 行、一个 29 行；226 原本就没有空段，仍是 16 和 30。**修的是空尾触发整段复制，不是所有尾部不均。** 对照两版先核各 rank 的 query 区间，再看 padding、等待和步时；切分器输出的总行数之比不是实测加速比。

**没有本地 query，也未必能跳过整个 forward。** [另一处回归测试](https://github.com/vllm-project/vllm-ascend/blob/b2c00a8284640713e585068fe975a43a97b26704/tests/ut/attention/test_attention_v1.py#L1089-L1116)给一个 rank 留 1 行输入、0 个有效 token：仍调用一次 PCP 写缓存路径，[进入 attention 后](https://github.com/vllm-project/vllm-ascend/blob/b2c00a8284640713e585068fe975a43a97b26704/vllm_ascend/attention/attention_v1.py#L1341-L1354)才清零返回，不调用 eager FIA。排查空卡时先分开看本地有效行、物理输入行和仍须参与的 KV 操作。

### 同叫 Mooncake，谁发起、少传哪一块、什么时候能释放？

**先在两端记录 connector 的完整类名和版本。** 下列是三套独立上游实现。复用同一个传输库不代表控制协议相通，更不代表 P、D 可以任意混搭。

| 问题 | 沿源码追到分支 | 最小反例或对照 |
|---|---|---|
| 数据已经复制，D 就能读吗？ | vLLM [#61974](https://github.com/vllm-project/vllm/pull/61974) 后，[普通 Connector 是 P 写，PullConnector 是 D 读](https://github.com/vllm-project/vllm/blob/562b8b37a009ec6062cb0de38ff5856af980c5cd/docs/features/mooncake_connector_usage.md#L21-L31)。后者由 P 出借块并[逐读者记租约](https://github.com/vllm-project/vllm/blob/562b8b37a009ec6062cb0de38ff5856af980c5cd/vllm/distributed/kv_transfer/kv_connector/v1/mooncake/mooncake_pull_connector.py#L68-L157)，D 收到 [DoneAck 时检查过期 ID](https://github.com/vllm-project/vllm/blob/562b8b37a009ec6062cb0de38ff5856af980c5cd/vllm/distributed/kv_transfer/kv_connector/v1/mooncake/mooncake_pull_connector.py#L985-L1000)。 | [过期和丢 ACK 的测试](https://github.com/vllm-project/vllm/blob/562b8b37a009ec6062cb0de38ff5856af980c5cd/tests/v1/kv_connector/unit/test_mooncake_pull_connector.py#L1125-L1179)都让 D 收到完成 ID，目的块 10 却在错误集合。[非空读取结束](https://github.com/vllm-project/vllm/blob/562b8b37a009ec6062cb0de38ff5856af980c5cd/vllm/distributed/kv_transfer/kv_connector/v1/mooncake/mooncake_pull_connector.py#L1087-L1103)还须看失败请求或无效块；空读取可能只释放 P 的块。测试用真实控制通道和模拟数据搬运，不是网络测速。 |
| D 会重放最后一个 token，能省尾块吗？ | vLLM-Ascend [#24103](https://github.com/vllm-project/vllm-ascend/pull/24103) 的 [MemFabric Pull 配方](https://github.com/vllm-project/vllm-ascend/blob/86e5d7adc9ba54365cc85911362d20ca76275571/docs/source/user_guide/feature_guide/hisparse.md#L103-L111)是 **P 用 DCP、D 用 HiSparse 且 PCP=DCP=1**，两端 block size 相同。D [按组读取 host_resident](https://github.com/vllm-project/vllm-ascend/blob/86e5d7adc9ba54365cc85911362d20ca76275571/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake/pull_worker.py#L818-L836)，决定[区间右端](https://github.com/vllm-project/vllm-ascend/blob/86e5d7adc9ba54365cc85911362d20ca76275571/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake/pull_worker.py#L981-L1005)是否含末 token。 | 以 kernel block 128、已算 128、两端 prompt 均为 129 为例：普通组右端是 128，无须再拉；Host Source 右端是 129，必须取尾块。若 P 已截到 128，两者都受远端长度限制。记录实际传输的块，不把少传 1 token 直接折算成节省 1 token 的字节。 |
| P 的某一级已经写完 KV，为什么还等结果？ | SGLang [PP early send](https://github.com/sgl-project/sglang/blob/68aa558e6e57f93a3cc73d1332d3cee48f73d28f/python/sglang/srt/managers/scheduler_pp_mixin.py#L339-L405)允许符合条件的 MLA 非末级在本级 forward 完成后提前发末块，不等结果沿流水线返回；若对端不拉末级、还要本级提供辅助信息，就保留原路径。该开关还要求 Mooncake、统一 radix cache 等，排除 NPU、混合 MLA、KV 校验及 EAGLE。 | [#53821](https://github.com/sgl-project/sglang/pull/53821) 的 DeepSeek-V2-Lite-Chat，双节点 GB300，P PP4、D TP1、并发 8、6k–12k 入/16–32 出：交替三轮的平均输入吞吐 19,253→20,824 tok/s，TTFT p50 的均值 3565→3338 ms。作者没有单独测持页时间；验证 A/B 时另记各级 forward 结束、最后一块发出、D 可消费三个时间点。 |

**失败路径也会拖慢健康请求。** SGLang [#56602](https://github.com/sgl-project/sglang/pull/56602) 区分“清空待发送队列”和“后台线程已放下取出的 chunk”。[P 端释放前的等待](https://github.com/sgl-project/sglang/blob/68aa558e6e57f93a3cc73d1332d3cee48f73d28f/python/sglang/srt/disaggregation/prefill.py#L944-L984)占用调度线程，同一轮共享[默认 5 秒](https://github.com/sgl-project/sglang/blob/68aa558e6e57f93a3cc73d1332d3cee48f73d28f/python/sglang/srt/environ.py#L901-L909)预算；超时会告警并继续释放，不保证所有在途读都结束。固定有效请求和到达时间，只改变取消发生在取出前还是取出后，同时看 `drained/timeout`、健康请求排队和占页时长，才能区分调度被阻塞与带宽不足。

## 组织资源 · 公开 MOD

| 分布式问题 | 公开项目 | 如何分开验证 |
| --- | --- | --- |
| 谁管理副本，续轮去哪 | [RIDE](https://github.com/vLLM-HUST/ride/tree/6c78b113a000a2267a07f16d4df7a9a40818fe05)、[Prefix Router](https://github.com/vLLM-HUST/vllm-hust-prefix-router/tree/ed2652c332c68d48fe37bfcc091ff88836e3050d)、[控制器示例](https://github.com/vLLM-HUST/ride-controller-demo)、[开发模板](https://github.com/vLLM-HUST/ride-controller-template) | 先固定路由测试扩容就绪和缩容排空，再固定副本测命中、排队与 TTFT。 |
| 哪些状态已可用 | [PD KV Transfer Opt](https://github.com/vLLM-HUST/pd-kv-transfer-opt/tree/b80e1c3fec57f1450032b145a3a0b3b2c2cfa867)、[KV Transfer Observability](https://vllm-hust.sage.org.ai/plugins.html#kv-transfer-observability-migration) | 沿 [P/D 路径](#follow-a-request-through-pd-route-reserve-transfer-admit) 对齐双侧 APC、跨机回读、首次解码与整批排空，区分真机和模拟。 |
| 谁提供数据通路 | [PegaFlow](https://vllm-hust.sage.org.ai/plugins.html#pegaflow-vllm-connectors)、[Mooncake](https://github.com/vLLM-HUST/mooncake-hust) · [官方 connector 集成](https://vllm-hust.sage.org.ai/plugins.html#mooncake-vllm-connectors) | 区分外部服务、宿主连接器与活跃请求交接。核查页面所有权和传输完成条件。 |
| 哪个 rank 在等待 | [ADM](https://github.com/vLLM-HUST/ascend-distributed-metadata/tree/3b22853125d5d6a471209bdeb3ee80cae15caee9)、[Unified Communication](https://github.com/vLLM-HUST/vllm-hust-unified-comm/tree/b76ea8a25205edc7224f559eae384f3f079d2b39) | 前者压缩 DP2/4 调度元数据，后者是复用宿主通信组的历史设计，已退出当前公开 MOD 目录。接口接通不等于多卡收益。 |
| 流水是否填满 | [Pipeline Microbatch](https://github.com/vLLM-HUST/vllm-hust-pipeline-microbatch/tree/4fe263f159faf7687316a6a334ac064791754764)、[Prefill Microflow](https://vllm-hust.sage.org.ai/plugins.html#prefill-microflow) | 分开 PP 微批与 GDN/FA 分片。固定并行拓扑或依赖底座，记录气泡、重放及完整生成序列。 |
| 控制面与宿主的边界 | [Instance Controller](https://vllm-hust.sage.org.ai/plugins.html#instance-controller)、[vLLM Local Control Host](https://vllm-hust.sage.org.ai/plugins.html#vllm-local-control-host)、[RIDE Remote Runtime Sidecar](https://vllm-hust.sage.org.ai/plugins.html#ride-runtime-bridge) | 实例控制器的 Ascend 验证覆盖四副本接流和排空缩容；本地宿主与远程 sidecar 是控制接口，不是另一个推理引擎。固定请求负载后核查副本可用性、在途请求和路由接管。 |

## Industry practice & engineering developments

**MiniMax M4 (Dec 2026; first-party report, §§3.3.1–3, 6.4.1).** [System map](../organizations/MiniMax.md#minimax-m4--modelsystemhardware-co-design-2026-12-04): separate indexer devices, DP-to-TP fused GEMM/communication, and AFD with EP16 microbatch aggregation and INT8 combine; Forge adds dynamic P/D roles, KV migration and RDMA checkpoint/teacher switching. Supernode and non-supernode designs have distinct constraints.

Use [DeepSeek’s Ascend stack](../organizations/DeepSeek.md#ascend-full-stack-refresh-2026-11-26--28), [Huawei’s supernode report](https://www.hiascend.com/activities/dynamic-news/796), [Moonshot](../organizations/Moonshot-Kimi.md), [ByteDance](../organizations/ByteDance.md) and [NVIDIA](../organizations/NVIDIA.md) for communication, disaggregated execution and production topology.

### What is open, and which part of serving does it cover?

| System | First-party engineering evidence | Boundary |
|---|---|---|
| DeepSeek V4.1 Flash / DeepInfer | [Offline phase sweeps](https://github.com/deepseek-ai/DeepInfer/blob/f894829c56c72ac9cfc5ecae95fbe3583c9b0e60/README.md#performance-benchmarks) use SM100 P=4/D=64 or Ascend 950 P=8/D=64 within one scale-up domain per phase. | The [production design](#deepseek-production-topology-parallelism-traffic-and-fleet-lifecycle) does not turn these separate sweeps into online P/D measurements. [KV management and load balancing](https://github.com/deepseek-ai/DeepInfer/blob/f894829c56c72ac9cfc5ecae95fbe3583c9b0e60/doc/inference_deployment_qa.md#L19-L21) are not fully open. |
| MiniMax M4 / Forge / MFlashKV | [Forge V2.0](https://www.minimax.io/blog/forge-v2) describes predictive rollout scheduling: AFlow collects live sessions, Forge weighs expected savings against switching cost, and reports a 5–10 s in-place P/D role switch with graphs/address space prepared at startup and weights resharded at the switch. [MFlashKV's public API](https://github.com/MiniMax-AI/MFlashKV/blob/3bcbf26cca40efcdc13659608851bdfb58d89649/API_IOLINK.md) exposes submit/finish on a native stream; caller-owned pages remain live through finish and consumption requires per-request success. | Forge's 5–10 s is a rollout-plane reconfiguration time, not per-request latency. MFlashKV is released storage transport, not the full M4 scheduler or model-aware cache planner. Its pinned [support matrix](https://github.com/MiniMax-AI/MFlashKV/blob/3bcbf26cca40efcdc13659608851bdfb58d89649/README.md#build) distinguishes CUDA Hopper+/RoCE and Ascend 950 AIV/UDMA; the public Ascend example is a same-host DRAM target, not evidence of 910B2 or a full remote-SSD serving run. |
| Huawei xDeepServe / CloudMatrix384 | [Primary system report §5](https://arxiv.org/html/2508.02520) describes D-side capacity checks triggering a DistFlow receive, explicit completion before P releases pages, and a separate A2E/E2A path for Attention–MoE activations. It reports a 910B-P/910C-D deployment over RoCE/VPC. | This is evidence for that stack, not an override of the vLLM-Ascend Mooncake A2/A3 support matrix. The headline 2400 tokens/s per 910C chip at about 50 ms TPOT and the 35 ms TPOT production target are different points. |
| Alibaba RTP-LLM | [作者系统论文 §5、算法 1](https://arxiv.org/html/2605.29639#S5)区分 GPU、本地 CPU、远端 CPU 与分布式存储；本地未命中时，远端 CPU 层通过 RDMA 把块取回本地。 | 这是前缀复用的数据路径，并不证明某次 P/D 交接由 P 推送或 D 拉取。对照两端 reservation、生产者/消费者和最后一次完成事件，不由 RDMA 一词推断传输方向。 |
| NVIDIA Dynamo / GMS | [Shadow engine 设计](https://developer.nvidia.com/blog/restore-llm-inference-capacity-in-seconds-with-shadow-engine-recovery-in-nvidia-dynamo/)将 GPU 权重映射的生命周期与活跃进程分开，热备提前准备通信组和图，针对的是进程退出后的服务能力恢复。[v1.7.0 已知问题](https://docs.dynamo.nvidia.com/dynamo/reference/releases/known-issues)给出两个失效边界。 | 一是 TensorRT-LLM 的 P/D 中，P 上等待 KV 容量的请求可能不计入负载，planner 看见零负载却有积压；二是 vLLM 的 TP、显式 KV 字节预算与 persisted-KV failover 组合可让热备拒绝旧页布局。前者量不到排队需求，后者权重可用却无法接管 KV；都不能用“副本健康”诊断。 |

**Fireworks：少搬字节和少提交传输，是两种优化。** [DeepSeek V4.1 Flash 1017 的 FireAttention 部署说明](https://fireworks.ai/blog/ultra-fast-now-generally-available)把行内 padding 减少和同一 token 块的多层状态连续放置分开：前者使每个 decode step 读取的缓存数据约少 10%，未降低精度；后者把逐层散拷变成少量大传输。可拆成同精度、同有效 token 下的两组对照：固定分组改行跨度，查实际读字节；固定字节改分组，查描述符数和尾块到达。若必须等所有层才可发，批量复制还可能挤掉逐层重叠；这是待检验的取舍，不是该部署报告的回退。[企业入口](../organizations/Fireworks-AI.md)

### DeepSeek production topology: parallelism, traffic and fleet lifecycle

[Production GPU deployment](https://github.com/deepseek-ai/DeepInfer/blob/f894829c56c72ac9cfc5ecae95fbe3583c9b0e60/doc/inference_deployment_qa.md#L41-L69): separate Vision Encoder, Prefill, Decode and storage. P uses EP2–8/DP2–8 to limit imbalance and NVLink traffic; D uses EP64–128/DP64–128 to reduce per-step expert weight traffic. This configuration uses neither TP nor CP. In DeepSeek’s comparison, CP lowers tail TTFT but can worsen expert imbalance and run up to 5% slower end to end than DP.

| Problem | Mechanism |
|---|---|
| Token exchange · Ascend 950 | [DeepEP-Ascend](https://github.com/deepseek-ai/DeepEP-Ascend/blob/f5ea3045ba7f5c181b10f804f1eabd572db7b431/README.md#L3-L21) uses HCOMM/UBMEM/URMA. The reported FP8 dispatch and BF16 combine times exclude final epilogues. [Cached dispatch](https://github.com/deepseek-ai/DeepEP-Ascend/blob/f5ea3045ba7f5c181b10f804f1eabd572db7b431/deep_ep/buffers/ep.py#L404-L428) reuses routing, not activations: [the test](https://github.com/deepseek-ai/DeepEP-Ascend/blob/f5ea3045ba7f5c181b10f804f1eabd572db7b431/tests/ep/test_ep.py#L328-L368) changes token values but keeps the token count and expert indices. A deferred copy epilogue runs on `current_stream_wait()`. |
| Expert relocation · EPLB | [GPU load balancing](https://github.com/deepseek-ai/DeepInfer/blob/f894829c56c72ac9cfc5ecae95fbe3583c9b0e60/doc/inference_deployment_qa.md#L123-L131) replicates hot experts and reassigns them less often in D than P. The [NPU shuffle](https://github.com/deepseek-ai/DeepInfer/blob/f894829c56c72ac9cfc5ecae95fbe3583c9b0e60/deepinfer/model_executor/eplb/shuffle_ops.py#L190-L224) fetches **weights** via [SHMEM UDMA GET](https://github.com/deepseek-ai/DeepInfer/blob/f894829c56c72ac9cfc5ecae95fbe3583c9b0e60/csrc/eplb/asc/udma_copy.asc#L39-L55) on a dedicated stream to overlap local copies and planning, returning a wait function. Measure exposed wait separately from per-step token exchange. |
| Stage sizing and routing | [DeepSeek 生产路由](https://github.com/deepseek-ai/DeepInfer/blob/f894829c56c72ac9cfc5ecae95fbe3583c9b0e60/doc/inference_deployment_qa.md#L133-L161)：P 先按完整上下文分四档，组内按剩余时间额度分配，用已计算前缀与待算 query 长度拟合代价，DP 内取时间预算的 MIN；D 同时平衡运行请求数与总 KV 长度。即使两边各有八条请求，更长的历史也会改变每步 attention 成本。比较路由时固定到达、长度与前缀缓存状态。 |
| Fleet lifecycle | [计划缩容与无预警掉卡](https://github.com/deepseek-ai/DeepInfer/blob/f894829c56c72ac9cfc5ecae95fbe3583c9b0e60/doc/inference_deployment_qa.md#L247-L265)是两条路径：收到终止通知后留 1 分钟给 decode 请求自然结束，再把残余请求及 KV 一次性交给其他引擎；大 EP 域任一卡故障则可能令整个实例不可用，重启时按健康卡数重新确定 EP 度。扩缩容（P 的非缓存 token、D 的运行请求数）不等于正常路由的双负载指标；不要拿有通知的迁移代替硬故障恢复实验。 |
| Cache/routing | [KV case](kv-cache-memory.md#deepseek-production-kv-state-and-storage) shows how shared storage changes placement constraints. |

### 多轮请求跑得更快，是放行时机变了，还是选对了副本？

[SAGE 控制面](https://workbench.sage.org.ai/#/topics/distributed-inference-control-plane?view=scheduling)把“何时恢复”和“去哪里恢复”拆成两个实验。[35B C48 三臂回放](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/tree/ac1d5ed516112c019c1acb63481154aabb90409c/reports/controller-35b-c48-budget-20261126)只有一个 Qwen3.5-35B-A3B BF16、TP2 热实例，物理 KV 容量仍是 913 × 2048，收紧的是调度预算（160 × 2048）。48 个 program 各跑三轮，续轮固定用直连组历史，每臂输出 36,046 tokens。直连、默认限流、收紧预算各跑一次，整批分别用 1514.55、1492.48、713.45 秒，实算 prefill 为 585 万、562 万、236 万 tokens。这里没有第二个副本可选。

**同一报告里的 4.42× 不是整批加速。** 另一个 16 轮负载各自续接本臂输出，前 600 秒引擎成功步数从 50 到 221，但收紧预算后只有 18/48 个 program 完成首轮。要判定是否值得，除了固定历史的整批时间，还要报首轮覆盖率与未获服务者的等待。

[双实例对照](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/tree/ac1d5ed516112c019c1acb63481154aabb90409c/reports/controller-35b-two-devbox-20261125)反过来有两套 TP2，却没触发业务暂停或恢复，两臂前缀命中增量也都是零；单次 654.91 对 678.96 秒不能判定缓存亲和选路的价值。要测选路，就让 A 持有前缀、B 保持冷缓存，只逐档增加 A 的在跑 decode 流数；把相同续轮分别送往两边，核对实际复用量、工具返回到首 token 的时间及原有流的 P99 间隔，找出排队何时抵消少算的 prefill。

## A single-host experiment that separates bandwidth from capacity

设一个可证伪的问题：**拆 P/D 后的首个 token 间隔变长，是 KV 搬得慢，还是 D 在等页？** 先确认第一个客户端 token 在哪侧发出：若由 P 流出，交接延迟可能可见于第一个到第二个 token 的间隔，而不在 TTFT。不能把“D 首个 runnable step”和“客户端首个 token”当成同一时钟事件。

1. **固定比较单位。** 以单机 1–8 张 910B2 为例，先记录芯片拓扑、CANN、固定平台的两份 SHA、实际 connector/缓存布局及图模式。若所选模型以 TP2 放得下且该配对支持同机 P/D，四卡比较 **两套共置 TP2 副本** 与 **1P(TP2)+1D(TP2)**；还可测聚合 TP4，但不要将其与前两者混报。单卡只做阶段/重算成本基线；没有相应 connector 时保留共置结果，不把 CPU 拷贝当 P/D 实测。
2. **先拿证据再改配置。** 每个 request/attempt 对齐 P 结束、D 拿页、拷贝首提交/末完成、D 可运行、D 实际首步和客户端 token；逐 rank 保留 bytes、持有未用的页及 collective 时间线。可重叠的事件画在同一轴上，不相加；跨主机无校时则用单端间隔与握手，不直接相减。Ascend [集群分析说明](https://github.com/Ascend/msprof-analyze/blob/6607a546c64534ae2a8061dd5fa3dd5d9abff7f1/docs/en/user_guide/cluster_analyse_instruct.md#L23-L37)建议 Level1 或以上以取通信矩阵；缺失的 transit/wait 值不是实测零。
3. **做一对能推翻判断的反事实。** 固定到达、前缀、长度、路由和精度，在每请求待传字节近似不变时只改 D 的可用块预算，若延迟只落在“拿页前”，不应先改 transport；固定可用块和在途并发，只改传输 payload 或受控传输服务率，若末完成变早而首步不动，沿时间线找仍在阻塞首步的依赖。记录预算变化后的 admission/拒绝，不能只算幸存者。分别报 P99 TTFT、P99 ITL、单位时间同时满足 TTFT/ITL 门槛的请求数，以及总 offered load。单机能验证等待顺序和暴露代价，不能验证跨机 RoCE 拥塞、CXL 一致性或超节点规模。

**日志里的 transfer 是哪一段？** 固定版 Mooncake P2P 在[取得远端元数据后](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py#L824-L847)才开始计时，包含[拼装地址列表和 `batch_transfer_sync_read`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py#L1022-L1077)，不含[所有拉取结束后按需重排](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py#L749-L779)。同字节、同并发下对比连续与碎片页，分别记录列表长度、组装和读取耗时，不能用日志总时长倒推链路带宽。[HCCL 单测](https://github.com/huawei-csl/pytorch-hccl-tests)用来对照模型侧同一 collective、rank 映射、dtype 与消息大小；单测正常仍可能有线上争用或慢 rank，不能替代 P/D 拉取。

**读论文时也做同一个检验。** [TraCT 2026，§5.1–5.3](https://arxiv.org/html/2612.13607v1#S5) 在两个 A6000 节点、1P1D、100 个 ShareGPT 会话下，TraCT/LMCache 原始吞吐是 **5.45/5.61 req/s**，但按 TTFT≤400 ms 且 ITL≤100 ms 计的 goodput 前者约为后者 **1.9×**。变好的是按时返回的请求数，不是 decode 算得更快；GPU prefix cache 关闭，NIXL 对照经主存 staging 而非 GPUDirect。这个实验是 [KV 专题](kv-cache-memory.md) 所列 TraCT 系列的另一篇稿件，不把两次实验的峰值拼接。

## Foundations

| Paper | Venue | Representative affiliations | Why it matters |
|---|---|---|---|
| [DeepSpeed Inference: Enabling Efficient Inference of Transformer Models at Unprecedented Scale](https://sc22.supercomputing.org/proceedings/tech_paper/tech_paper_pages/pap307.html) | SC 2022 | Microsoft | **[problem]** 超大模型既可能被 latency 约束，又可能连聚合 GPU 内存都装不下，计算/通信/搬运瓶颈依部署而变。<br>**[gap]** 训练并行策略和普通推理库不会同时优化低延迟与资源受限的高吞吐。<br>**[approach]** DeepSpeed Inference 将融合 kernel 和 inference-adapted parallelism 用于低延迟，将异构 CPU/NVMe 分层调度用于容量受限离线吞吐。<br>**[evidence]** SC 对时延系统的大 dense 推理最多 1.9×、trillion-scale sparse 最多 7.3×；吞吐模式是另一口径。<br>**[takeaway]** 先选目标，再区分分布式驻留和异构卸载，避免把大模型能运行等同在线 SLO。 [全文](https://arxiv.org/pdf/2207.00032) |
| [FlexGen: High-Throughput Generative Inference of Large Language Models with a Single GPU](https://proceedings.mlr.press/v202/sheng23a.html) | ICML 2023 | Stanford · UC Berkeley · ETH Zürich | **[problem]** 单卡显存不足以加载大模型和所有 KV，反复搬权重会让单请求缓慢。<br>**[gap]** 简单逐 token 卸载不能把慢 I/O 摊给足够多的离线请求。<br>**[approach]** FlexGen 用优化器规划权重、激活和 KV 在 GPU/CPU/磁盘的放置及流水，并用大有效批和可选压缩摊销。<br>**[evidence]** OPT-175B 的一组实验有效 batch 256 约 0.69 token/s，论文的大幅相对吞吐来自极慢的单卡离线对照。<br>**[takeaway]** 这是容量/离线吞吐方案，不是低时延在线服务。 [全文](https://arxiv.org/pdf/2303.06865) |
| [DistServe: Disaggregating Prefill and Decoding for Goodput-optimized Large Language Model Serving](https://www.usenix.org/conference/osdi24/presentation/zhong-yinmin) | OSDI 2024 | Peking University · UC San Diego · StepFun | **[problem]** 混排的长 prefill 推高 decode token 间隔，两个阶段还需要不同并行与配比。<br>**[gap]** 统一 GPU 后端只能用同一资源编排折衷 TTFT/TPOT，很难兼顾双方 SLO。<br>**[approach]** 拆分 P/D 角色和并行策略，依据可达 goodput 与互连选择部署和 KV 传输。<br>**[evidence]** [OSDI §6.2 图 8–9](https://www.usenix.org/system/files/osdi24-zhong-yinmin.pdf#page=11) 以 90% 请求达标为目标：ShareGPT 对 DeepSpeed-MII 的每卡请求率最高 7.4×；LongBench 摘要（OPT-66B）对 vLLM 固定请求率，同步收紧 TTFT/TPOT 门槛可达 12.6×。<br>**[takeaway]** P/D 的收益来自消除干扰与独立配比，不能跳过 KV handoff 成本。 |
| [Splitwise: Efficient Generative LLM Inference Using Phase Splitting](https://www.microsoft.com/en-us/research/publication/splitwise-efficient-generative-llm-inference-using-phase-splitting/) | ISCA 2024 | Microsoft Research · University of Washington | **[problem]** prompt 计算和生成 token 对算力、带宽和功率的需求不同，而同卡部署绑定设备类型。<br>**[gap]** 单纯换新卡或统一功率限制，可能在不受益的 phase 上浪费成本。<br>**[approach]** 用测得的阶段特征按相同或不同 GPU 型号分池，通过 KV 交接匹配各阶段需求。<br>**[evidence]** 配置设计实验分别报告 1.4× 吞吐且成本低 20%，或同成本与功率约束下 2.35× 吞吐，并非同一结果。<br>**[takeaway]** 在目标工作负载、设备报价和互连下重算最优点，不能将低成本代表低 ITL。 [全文](https://arxiv.org/pdf/2311.18677) |

| [RingAttention with Blockwise Transformers for Near-Infinite Context](https://proceedings.iclr.cc/paper_files/paper/2024/hash/1119587863e78451f080da2a768c4935-Abstract-Conference.html) | ICLR 2024 | UC Berkeley | **[problem]** 训练超长序列时，把完整激活放在单设备上会先触及容量上限。<br>**[gap]** 仅块化单机 Attention 不会扩大可用的总内存。<br>**[approach]** 按 token 分片并沿环传 K/V 块，做在线归一化与计算通信重叠，保留全局 Attention 语义。<br>**[evidence]** [§5.1/Table 3](https://arxiv.org/html/2310.01889#S5.SS1) 的 7B FSDP 训练，32×A100 支持过百万 token，长度约为旧基线 32×。<br>**[takeaway]** 推理的计算通信约束见附录 C，但训练长度上限不是服务吞吐；对照 [推理 CP 的 Pass-Q/Pass-KV](#如何沿序列切分长上下文并动态调节分片)。 |

## Surveys

| Lens | Survey | Publication | Scope |
|---|---|---|---|
| Distributed collectives | [Collective Communication for Distributed LLM Systems: Planning, Runtime Adaptation, and Computation Coordination](https://doi.org/10.1109/MNET.2026.3724863) | IEEE Network 2026 (Early Access) | 覆盖分布式训练与推理的 Collective Communication，按通信规划、Runtime 自适应及算通协同组织研究；包含训练，不等同于 Serving-only Survey。 |

## Research directions (5)

先找决定请求能否继续的资源。一次迭代在等最慢 rank，先查分片与同步；下一阶段迟迟不能运行，先查目标容量、状态有效性与传输；整个副本还不可用，再查冷启动或故障接管。对照 [SAGE 并行优化](https://workbench.sage.org.ai/#/topics/distributed-parallel-optimization)、[P/D 分离](https://workbench.sage.org.ai/#/topics/pd-disaggregation)和[控制面](https://workbench.sage.org.ai/#/topics/distributed-inference-control-plane)时，分别以一次迭代、一次交接和一次副本生命周期为单位。

| Direction | Papers | What to work on |
|---|---:|---|
| [Parallelism & Scale-Up](#parallelism--scale-up-27) | 27 | 在相同 TP/PP/EP/CP 卡数预算下，缩短最慢分片的时间能否抵消重分片与同步？ |
| [Disaggregated Compute Stages](#disaggregated-compute-stages-40) | 40 | P/D、Attention–FFN 或智能体之间交接时，谁分配目标页，谁保证下一步能消费状态？ |
| [KV Transfer & Communication](#kv-transfer--communication-32) | 32 | 固定需要恢复的历史，减少字节、改传输顺序或借带宽，哪一项能让最后所需页更早就绪？ |
| [Fleet Scaling & Reliability](#fleet-scaling--reliability-31) | 31 | 扩容或故障后，副本何时能接流量，已提交的请求何时能续跑？ |
| [Heterogeneous & Edge Serving](#heterogeneous--edge-serving-30) | 30 | 哪段工作值得跨芯片，计入重排、往返和空闲功耗后还能否满足同一时延预算？ |
| **Total** | **160** | |

## 同题对照

先标出每份状态的生产者、持有者、传输完成信号和首个消费者。分离只有在减少的干扰和排队大于新增的排队、布局转换与未被覆盖的传输时才缩短该请求。另按相同预算比较整个集群的达标吞吐。

**前沿问题 · 分离阶段以后，究竟由谁持有最后一份可恢复状态？** [P/D-Serve](#跨池路由怎样平衡隔离和-kv-交接)研究传输，[MemStretch](https://arxiv.org/pdf/2612.41918v1#page=11)推迟预留，[DéjàVu 与 SpotServe](#如何保存和迁移已提交的请求状态)分别处理在途备份和有预告的抢占。把故障放在预留后、接收后和首次提交后三处，按客户端已确认的 token 检查重放、漏发和重复。再按提示长度分桶，看晚预留释放的容量是否以长请求尾延迟为代价。

**从上游到企业实现**

| [上游决策点（独立快照）](#上游与跨平台资料) | [企业公开证据与适用边界](#industry-practice--engineering-developments) |
|---|---|
| [vLLM-Ascend](https://docs.vllm.ai/projects/ascend/en/v0.27.1rc/developer_guide/Design_Documents/disaggregated_prefill.html)区分 D 侧拉取与 P 侧逐层推送，[NIXL](https://docs.vllm.ai/en/stable/features/nixl_connector_compatibility/)矩阵 还限定模型与 KV 布局。先查两端能否解释同一批字节。 | [华为](https://arxiv.org/html/2508.02520)xDeepServe 披露 D 侧检查容量、触发接收、确认后 P 才释放页。[DeepInfer](https://github.com/deepseek-ai/DeepInfer/blob/f894829c56c72ac9cfc5ecae95fbe3583c9b0e60/README.md#performance-benchmarks)离线扫点 分开测阶段，无法还原上述握手、超时和排队。 |

**重点问题** · 点击论文简称进入对应小组。中栏数字沿用作者实验，右栏的[验证范围](README.md#验证范围)针对[固定平台](#固定平台实验)，均为实验建议。

| 小问题与论文 | 已经验证到哪一步 | 结论边界与固定平台验证 |
|---|---|---|
| **长上下文能放下后，吞吐就会上升吗？**<br>[LoongServe](#如何沿序列切分长上下文并动态调节分片) · [Context Parallelism](#如何沿序列切分长上下文并动态调节分片) | 推理 CP 在相同总长 128K 下把新增后缀从 3.2K 拉长到 12.8K，TTFT 更低的传输方式从 Pass-Q 变成 Pass-KV。LoongServe 在 8×A800 的 LWM-1M-Text 服务负载对 MII / LightLLM SplitFuse 最高 3.85× 吞吐。 | 总长度、后缀长度和整体服务吞吐不是同一件事。固定总卡数，核算扩缩序列分片对其他请求的挤占。<br>**本版观测** · 在模型支持的并行配置内固定总卡数和请求轨迹。分别测最长可容纳输入、相同输入下每卡交付量与跨卡暴露等待，记录并行轴的连带变化。 |
| **拆开 P/D 后交接是否划算？**<br>[Inference without Interference](#跨池路由怎样平衡隔离和-kv-交接) · [P/D-Serve](#跨池路由怎样平衡隔离和-kv-交接) | TetriInfer 在四张 V100、OPT-13B、128 条混合请求对 vLLM 平均 TTFT/JCT 低 85%/50%，部分连接由映射模拟。P/D-Serve 在昇腾上整段传输比逐块 D2D 平均时间低 46%。 | 把隔离收益和传输优化分开。D 端预分配、等待、重排和首次 decode 都要跟踪，尤其注意首字由哪端发出。<br>**本版观测** · 给同一请求标记预填完成、接收就绪与首次解码，统计有多少交接被排队掩盖。对照共置时把路由和所有空闲预留卡计入预算。 |
| **应该按阶段还是按组件分设备？**<br>[MegaScale-Infer](#attention-与专家分开后如何聚合和流水) · [Efficient Multi-round LLM Inference over Disaggregated Serving](#多轮请求该跟随原状态还是搬迁) | MegaScale-Infer 用 H20/L40S 分置 MoE 组件，按购置价归一的 decode 吞吐/成本最高为 H20 TensorRT-LLM 的 1.86×。多轮路由研究则把 13.9%–31.7% 的 prefill 改到 D。 | 前者每层都要交换，后者为复用已有会话而改变阶段归属。分别检查微批聚合等待与留在本地节约的传输。<br>**额外条件** · 按层拆 Attention/FFN 需要额外执行与传输路径。按每层往返次数、微批聚合和未覆盖延迟计费，单次 KV 交接不能代表它。 |
| **多模态拆分的增益落在何处？**<br>[Cornserve](#编码和生成分别需要多少副本与并发) · [vLLM-Omni](#如何表达多模态阶段图并传递中间结果) | Cornserve 在 16×A100、20% 音频输出的 Omni 负载上，吞吐为 HF 整体部署 3.81×。vLLM-Omni 在 BAGEL 1024² 下 T2I JCT 23.12→9.64 秒，I2I 41.39→11.12 秒。 | 固定模态占比再看编码、生成和回传队列。首个可播放片段与整图完成要用不同终点。<br>**额外条件** · 需要相同模态编解码器及可分离的执行阶段。固定输入媒体、分辨率与质量，分别记录编码完成、首个可消费片段和最后一帧。 |
| **多副本慢在没命中，还是命中后读不回来？**<br>[MemServe](#怎样缩短交接迁移与前缀恢复的暴露等待) · [DualPath](#怎样缩短交接迁移与前缀恢复的暴露等待) | MemServe 在 8×H800、1P2D 上加缓存，平均/P99 TTFT 低 58%/45%。独立 3FS 网络下，DualPath 对内部 Basic 的在线容量按每秒到达的 agent 数计，DS 27B/660B 为 1.67/2.25×，不是单轮请求吞吐。 | 固定命中字节后才看读路径。没有独立带宽时，借用另一阶段网卡也可能阻塞在途 KV。<br>**代理实验** · 固定命中与恢复字节，改变背景传输负载。若最后所需页到达时间跟随链路拥塞，再检验第二条独立读路径是否存在。 |
| **启动快是否足以应付突发？**<br>[ServerlessLLM](#怎样让权重与执行图尽快进入可服务状态) · [BlitzScale](#怎样让权重与执行图尽快进入可服务状态) | ServerlessLLM 的 OPT-6.7B 平均启动 0.8 秒，Ray Serve 加缓存为 8.2 秒，实验限并发一。BlitzScale 在 32×A800、72B、BurstGPT 上对 ServerlessLLM 的 TTFT/TBT 分别降 75.5%/7.4%。 | 从触发扩容量到首批可服务，另测存量请求是否被抢带宽。启动优化对首字和持续出字影响并不对称。<br>**本版观测** · 同一镜像和模型分别测冷、暖文件缓存。区分进程就绪、图捕获完成与第一批达标响应，另外检查扩容期间存量请求的输出间隔。 |
| **有预告的抢占和突然故障能共用恢复结论吗？**<br>[DéjàVu](#如何保存和迁移已提交的请求状态) · [SpotServe](#如何保存和迁移已提交的请求状态) | DéjàVu 在四机 OPT-66B PP4 注入故障，受影响微批相对无故障的累积延迟倍率由 1.91 降至 1.24。SpotServe 在 AWS T4、LLaMA-30B、四条抢占轨迹下对重并行化的 p99 加速为 1.34–2.43×。 | 先明确预告窗口内能否复制，再验最近已提交 token、重算量、重复输出与未完成请求。微批恢复不能代替用户尾延迟。<br>**额外条件** · 需要可控的故障与恢复机制。分别在交接前、交接后和首次提交后中断，按客户端确认的最后一个 token 查遗漏、重复和重算。 |
| **异构卡划算的条件是什么？**<br>[HexGen-2](#异构芯片怎样匹配阶段与-kv-布局) · [ThunderServe](#异构芯片怎样匹配阶段与-kv-布局) | HexGen-2 用近似相同的时租比较混合 20 卡与 8×H100 的 vLLM，Llama2-70B 在线吞吐 350 对 256 tok/s，软硬件同时改变。ThunderServe 的两张 A5000、40 Gb/s 实验把交接占比 16–30% 降至 4–9%。 | 先固定小时预算与 SLO，再扫有效带宽。占比下降还要核对绝对传输时间和总时长。<br>**额外条件** · 需要实际可协作的多类设备、各自服务曲线和成本。单种设备只能估计在给定目标成本下最多容许的额外通信时间。 |

### 问题速查

括号为论文数。每篇只在一个小问题下完整收录，跨问题对照沿用同一条目。

- **Parallelism & Scale-Up** · [如何沿序列切分长上下文并动态调节分片？](#如何沿序列切分长上下文并动态调节分片)（6） · [流水线微批如何减少阶段空泡？](#流水线微批如何减少阶段空泡)（4） · [怎样在线切换并行布局而不做完整重启？](#怎样在线切换并行布局而不做完整重启)（7） · [如何减少张量并行通信或匹配互连？](#如何减少张量并行通信或匹配互连)（7） · [视频流水提高帧率时，首帧也会更早吗？](#视频流水提高帧率时首帧也会更早吗)（3）
- **Disaggregated Compute Stages** · [跨池路由怎样平衡隔离和 KV 交接？](#跨池路由怎样平衡隔离和-kv-交接)（7） · [同设备或可切换实例如何隔离不同阶段？](#同设备或可切换实例如何隔离不同阶段)（4） · [attention 与专家分开后如何聚合和流水？](#attention-与专家分开后如何聚合和流水)（7） · [attention 能否单独调度以及利用率怎样估算？](#attention-能否单独调度以及利用率怎样估算)（3） · [多轮请求该跟随原状态还是搬迁？](#多轮请求该跟随原状态还是搬迁)（3） · [跨智能体交接怎样修复不兼容的 KV？](#跨智能体交接怎样修复不兼容的-kv)（2） · [多模型和 LoRA 如何共用阶段资源？](#多模型和-lora-如何共用阶段资源)（4） · [编码和生成分别需要多少副本与并发？](#编码和生成分别需要多少副本与并发)（5） · [如何表达多模态阶段图并传递中间结果？](#如何表达多模态阶段图并传递中间结果)（3） · [如何把投机或扩散的工作放到不同阶段？](#如何把投机或扩散的工作放到不同阶段)（2）
- **KV Transfer & Communication** · [怎样缩短交接、迁移与前缀恢复的暴露等待？](#怎样缩短交接迁移与前缀恢复的暴露等待)（8） · [远端显存能否支撑活跃历史的逐步读取？](#远端显存能否支撑活跃历史的逐步读取)（6） · [传输原语、网卡还是 PCIe 先饱和？](#传输原语网卡还是-pcie-先饱和)（7） · [集合通信怎样传达就绪并缩短同步？](#集合通信怎样传达就绪并缩短同步)（6） · [能否通过融合、改序或网络聚合隐藏通信？](#能否通过融合改序或网络聚合隐藏通信)（5）
- **Fleet Scaling & Reliability** · [怎样让权重与执行图尽快进入可服务状态？](#怎样让权重与执行图尽快进入可服务状态)（7） · [集群怎样按成本、功耗和资源可用性放置请求？](#集群怎样按成本功耗和资源可用性放置请求)（7） · [如何保存和迁移已提交的请求状态？](#如何保存和迁移已提交的请求状态)（5） · [如何缩短进程恢复与备用实例接管时间？](#如何缩短进程恢复与备用实例接管时间)（5） · [部分 rank 故障后怎样修复通信和并行组？](#部分-rank-故障后怎样修复通信和并行组)（4） · [外部环境状态和策略权重怎样在集群中流动？](#外部环境状态和策略权重怎样在集群中流动)（3）
- **Heterogeneous & Edge Serving** · [异构芯片怎样匹配阶段与 KV 布局？](#异构芯片怎样匹配阶段与-kv-布局)（8） · [CPU 分担哪些计算才能覆盖数据传输？](#cpu-分担哪些计算才能覆盖数据传输)（5） · [按神经元、层、张量还是页安排驻留？](#按神经元层张量还是页安排驻留)（4） · [移动 SoC 如何按硬件状态决定执行路径？](#移动-soc-如何按硬件状态决定执行路径)（4） · [多设备协作如何处理提案、通信和共享历史？](#多设备协作如何处理提案通信和共享历史)（5） · [非常规硬件如何切分算子与解码工作？](#非常规硬件如何切分算子与解码工作)（4）

<a name="papers-146"></a>

<a name="papers-144"></a>

<a name="papers-150"></a>

<a name="papers-151"></a>

<a name="papers-152"></a>

<a name="papers-157"></a>

## Papers (160)

<a name="parallelism--scale-up-29"></a>

<a name="parallelism--scale-up-26"></a>

### Parallelism & Scale-Up (27)

TP/PP/EP/CP、超节点/机架拓扑与扩展效率。

#### Distribute long-context attention and manage sequence shards

Separate exact sharding from methods that change attention semantics or work on an already sparse workload.

##### 如何沿序列切分长上下文并动态调节分片？

**同题辨析** · [基础方法 RingAttention](#foundations) 沿序列分块传递历史，LoongServe 可随阶段调整分片。最大可容纳长度、精确性和多租户吞吐分别需要证据，近似注意力还应报告质量。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2024 | [LoongServe: Efficiently Serving Long-Context Large Language Models with Elastic Sequence Parallelism](https://doi.org/10.1145/3694715.3695948) | SOSP 2024 | **[problem]** 长短上下文混跑时，固定 SP 划分会把空闲 KV 切成互不可用的份额。<br>**[gap]** 固定阶段资源比例不能给少数超长 Prefill 借出全机算力。<br>**[approach]** LoongServe 按迭代调整 SP 度数，压低 KV 迁移量并做多主 Decode。<br>**[evidence]** [§7/Fig. 10](https://arxiv.org/html/2404.09526) 单机 8×A800-80GB、LWM-1M-Text 多条真实长度 workload 上，较 DeepSpeed MII / LightLLM SplitFuse最高 3.85× 总吞吐；DistServe 4P4D 是独立对照。<br>**[takeaway]** 收益依赖资源可借与状态搬移成本，不是任意 SP 或 vLLM 新版的普遍倍率。 |
| 2025 | [Context Parallelism for Scalable Million-Token Inference](https://proceedings.mlsys.org/paper_files/paper/2025/hash/78834433edc3291f4c6cbbd2759324db-Abstract-Conference.html) | MLSys 2025 | **[problem]** 多轮长上下文的 partial prefill 中，只有后缀产生新 Q，旧 KV 却分布在各节点。<br>**[gap]** 固定传 KV 会在短后缀时暴露环通信，但改传 Q 后还要归并各 rank 的局部注意力结果。<br>**[approach]** 保留精确注意力，在 ring pass-KV 和 pass-Q 加结果交换间选择，并将发送与局部计算重叠。<br>**[evidence]** [Tables 4–5](https://arxiv.org/html/2411.01783v3#S4.SS2.SSS4) 固定 Llama3-405B、四节点 CP4（节点内 TP8/H100）和总长 128000；新增 3200 token 时 pass-Q/KV 的 TTFT 为 1046/1110 ms，新增 12800 时反为 2205/2081 ms。<br>**[takeaway]** 后缀长到足以盖住 KV 通信时，pass-Q 末尾的 All-to-All 变成额外开销；该拓扑在约 5% miss 处近乎打平，不是跨硬件阈值。 |
| 2025 | [Medha: Efficient LLM Inference on Multi-Million Context Lengths Without Approximation](https://www.microsoft.com/en-us/research/publication/medha-efficient-llm-inference-on-multi-million-context-lengths-without-approximation/) | arXiv 2025 (preprint) | **[problem]** 多百万上下文的 Prefill 主要缺算力，随后的 Decode 受注意力读带宽约束。<br>**[gap]** 仅扩 SPP 在 Decode 无法均摊 KV 访问时仍有尾部。<br>**[approach]** 以 SPP+TP 做 Prefill，再加 KVP 维度做 Decode，使计算按 KV 局部展开并精确归并。<br>**[evidence]** [作者稿 Fig. 9/11](https://haoran-qiu.com/pdf/medha-preprint.pdf) 上到 128×H100 时 Prefill SPP 扩展效率超过 80%；Llama-3 8B 10M decode-only 中 KVP=2 将 TPOT 降近 40%。<br>**[takeaway]** 算力规模与 10M Decode 点是两组证据，不能把理论可容纳的长度当满服务实测。 |
| 2025 | [Star Attention: Efficient LLM Inference over Long Sequences](https://proceedings.mlr.press/v267/acharya25a.html) | ICML 2025 | **[problem]** 长序列全局 Attention 的 ring 通信量会随上下文增长。<br>**[gap]** 精确 Ring Attention 为每个分片保留全部历史交互，代价较高。<br>**[approach]** 先用 anchor block 加局部上下文近似建立 KV，再让查询阶段访问所有已生成分片。<br>**[evidence]** [§4/Table 1](https://arxiv.org/html/2411.17116) 的 A100 BF16、Llama-3.1-70B、RULER 64K 对 Ring Attention 得 4.7×，各测试点一般与全局 Attention 差 0–3%。<br>**[takeaway]** 这不是数值等价的通信替换；对使用场景要复测质量。 |
| 2026 | [db-SP: Accelerating Sparse Attention for Visual Generative Models with Dual-Balanced Sequence Parallelism](https://proceedings.mlsys.org/paper_files/paper/2026/hash/db988b089d8d97d0f159c15ed0be6a71-Abstract-Conference.html) | MLSys 2026 | **[problem]** 视觉扩散稀疏 Attention 的 token 分片会同时造成计算与通信不均。<br>**[gap]** 均匀按 token 或头分片无法均摊稀疏图中不均的有效邻接。<br>**[approach]** db-SP 根据稀疏结构联合平衡两种负载，保留原稀疏算子而改并行映射。<br>**[evidence]** [MLSys 正文 §5](https://proceedings.mlsys.org/paper_files/paper/2026/file/db988b089d8d97d0f159c15ed0be6a71-Paper-Conference.pdf) 的八卡视觉生成实验，Wan2.1 端到端加速 1.12–1.26×、CogVideoX1.5 1.16–1.42×。<br>**[takeaway]** 这是视觉扩散的固定稀疏机制，不外推到文本 Decode 或 dense-equivalence。 |
| 2026 | [Tetris: Efficient Long-context LLM Serving with Chunkwise Dynamic Sequence Parallelism](https://doi.org/10.1109/ISCA66397.2026.00098) | ISCA 2026 | **[problem]** 固定按请求切 SP 会把短片段也送到大量设备，长片段反而抢不到并行资源。<br>**[gap]** LoongServe 弹性 SP 仍按请求或迭代跨设备切分，分片粒度与 Prefill 局部负载难匹配。<br>**[approach]** Tetris 用 chunk-wise 动态 SP，按剩余算力合并或拆出 chunk 并适配 P/D 两侧不同的 TP。<br>**[evidence]** [作者早稿 Fig. 8–9](https://arxiv.org/html/2511.06247v1) 的 8 节点共 64×A100-80GB、LLaMA3-70B 在最强基线仍稳定的负载点上，P99 TTFT 低 2.27–4.35×；[作者页](https://leesou.github.io/publications/2026-2-tetris) 对应同一 ISCA 工作。<br>**[takeaway]** 早稿已撤回，指标与配置取自有版本的早稿、条目仍链接正式 DOI；不同负载的最大容量不等于相同 P99 对照。 |

#### Keep pipeline stages and microbatches busy

Unequal work can come from sampling at the tail, variable token arrivals, or dependency bubbles between microbatches.

##### 流水线微批如何减少阶段空泡？

**同题辨析** · DynaPipe 挪动层，gLLM 控制进入流水的 token，Spexis 引入投机。追踪气泡减少的同时核算迁移、节流和无效提案。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2025 | [DynaPipe: Dynamic Layer Redistribution for Efficient Serving of LLMs with Pipeline Parallelism](https://openreview.net/forum?id=D6w7wIN360) | NeurIPS 2025 | **[problem]** Pipeline 末段除了 layer forward 还负责采样，平均分层会让上游反复等尾段。<br>**[gap]** 静态不均等分层需要事先押中输入、输出比例及采样开销。<br>**[approach]** 通过时延预测动态挪动末段 layers，并异步迁移随层归属变化的 KV。<br>**[evidence]** [NeurIPS §4/Fig. 5](https://papers.neurips.cc/paper_files/paper/2025/file/c80873f613504606542457ad715ac3c3-Paper-Conference.pdf) 4×A100-PCIe-40GB、固定输入 512 的消融中，输出 1 时静态平均分层最快且 DynaPipe 近似，输出拉长后动态分层占优；整体多负载均值延迟低 8–41%。<br>**[takeaway]** 先判断尾段是采样还是设备不均衡，并计入迁移前预留的显存。 |
| 2025 | [gLLM: Global Balanced Pipeline Parallelism System for Distributed LLM Serving with Token Throttling](https://arxiv.org/abs/2504.14775) | SC 2025 | **[problem]** Pipeline 相邻迭代的 token 数波动会留下阶段气泡。<br>**[gap]** 固定 Chunked-Prefill 预算限制峰值，却不让相邻微批计算量稳定。<br>**[approach]** gLLM 以 Token Throttling 动态限制 Prefill，并按 KV 压力调整填充。<br>**[evidence]** [§4.4/Fig. 14](https://arxiv.org/html/2504.14775) 的 A800、缩层 Llama3.1-100B，在 80% SLO 达标率下比 vLLM 承载高 79% 的请求率；跨机带宽用禁用 P2P/SHM 模拟。<br>**[takeaway]** 低负载时节流会略增 TTFT；不能把模拟的跨机通信当真实多节点结果。 |
| 2026 | [Revisiting Pipeline Parallelism for LLM Serving](https://www.usenix.org/conference/osdi26/presentation/hwang) | OSDI 2026 | **[problem]** PP 比 TP 少频繁归约，但在线 Prefill 与 Decode 长短微批混跑时会出现三类不平衡。<br>**[gap]** 静态微批或 chunk 无法兼顾 Prefill-Prefill、Prefill-Decode 和 Decode-Decode。<br>**[approach]** 通过动态 chunk 和微批调度，给不同阶段负载选择不同的流水填法。<br>**[evidence]** [OSDI Fig. 9](https://www.usenix.org/system/files/osdi26-hwang.pdf) 的 4×A100-40GB、Qwen2.5-32B 在 AzureConv/CNN/ShareGPT 与 CNN-Reversed 中分别出现 Prefill 主导和 Decode 主导的气泡，goodput 按 P90 TTFT≤2 s、TPOT≤200 ms。<br>**[takeaway]** 不能直接得出 PP 总比 TP 快，先按工作量分布和链路测气泡归因。 |
| 2026 | [Spexis: Speculative Lookahead Scheduling for LLM Inference](https://aclanthology.org/2026.emnlp-main.29/) | EMNLP 2026 Main | **[problem]** 增加 PP 会切细微批，增加 TP 又加通信，Decode 的吞吐可能两头受限。<br>**[gap]** 传统投机只把额外并行用于猜 token，未利用与普通执行并行的阶段空档。<br>**[approach]** Spexis 让投机和普通执行共用 KV，lookahead 预测接受与内存压力，剪掉不划算的推测。<br>**[evidence]** [§7/Fig. 5](https://aclanthology.org/2026.emnlp-main.29.pdf) 的两节点、各一张 RTX PRO 6000、1 GbE 设置、LMSYS-Chat Qwen 对两阶段两微批基线，在归一化延迟门槛下最高承载多 34% 的请求率。<br>**[takeaway]** 这不是直接跟任意 specdec 对比的固定吞吐倍率，硬件互联和现有 PP 基线决定空间。 |

#### Change parallel layouts without paying a full restart

Compare what moves when the layout changes: weights, KV, communication groups, or in-flight requests.

##### 怎样在线切换并行布局而不做完整重启？

**同题辨析** · FlexPipe 改流水阶段，ReMP 预备权重和通信，Shift 与 ConfluxServe 调整序列布局。用切换后持续受益的请求数摊销复制和驻留成本。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2025 | [Seesaw: High-throughput LLM Inference via Model Re-sharding](https://proceedings.mlsys.org/paper_files/paper/2025/hash/cbc4ab80cd77aa0eb87da062fbcddb46-Abstract-Conference.html) | MLSys 2025 | **[problem]** 低带宽 PCIe 上，Prefill 与 Decode 的最优模型切分不同，单一 TP 或 PP 影响其中一侧。<br>**[gap]** 任意频繁变更分片会被重排与 KV 搬运开销抵消。<br>**[approach]** Seesaw 为两阶段分别选并行配置，合并切换次数，用分层 KV buffer 跨布局移动状态。<br>**[evidence]** [§6.4/Fig. 11](https://proceedings.mlsys.org/paper_files/paper/2025/file/cbc4ab80cd77aa0eb87da062fbcddb46-Paper-Conference.pdf) 的 A100 PCIe 对 vLLM，arXiv 摘要和 ShareGPT 总吞吐分别高 46% 和 30%。<br>**[takeaway]** 这是 throughput-oriented 的端到端吞吐，没测在线 TTFT/TPOT SLO。 |
| 2026 | [FlexPipe: Adapting Dynamic LLM Serving Through Inflight Pipeline Refactoring in Fragmented Serverless Clusters](https://doi.org/10.1145/3767295.3769316) | EuroSys 2026 | **[problem]** Serverless 池里零散卡可用而连续设备稀缺，突发时静态模型流水来不及扩容。<br>**[gap]** 调 batch 或等待全流水清空才扩容，会保留已有阶段瓶颈。<br>**[approach]** FlexPipe 按负载拆分或合并在途阶段，利用 KV 有效掩码管理异步移交。<br>**[evidence]** [作者稿 Fig. 13](https://arxiv.org/html/2510.11938) 的生产 trace 复放中，OPT-66B 平均 Prefill 延迟相对 AlpaServe 低 24.38%。<br>**[takeaway]** 不要把部署资源节省或极端 CV 的 goodput 与该端到端环节对照混写，也不是相同 NVLink 条件下的并行机制消融。 |
| 2026 | [FLYING SERVING: On-the-Fly Parallelism Switching for Large Language Model Serving](https://doi.org/10.1145/3797905.3800525) | ICS 2026 | **[problem]** TP 在低负载缩短单请求延迟，但爆发流量会积压，DP 反过来牺牲低载首响。<br>**[gap]** 切换前等最慢 DP 实例清空，会让空闲设备白等。<br>**[approach]** 动态组合 TP/DP，等待时用软抢占先做可继续的工作，高优先级可走硬抢占。<br>**[evidence]** [§6.2/Fig. 8](https://arxiv.org/html/2602.22593) 单节点 8×H200 的突发合成流量，Llama-70B 的 P90 TTFT 相比静态 TP 低 1.66×、相比 Shift 低 1.30×。<br>**[takeaway]** 目前是单节点，且 GPT-OSS-120B 对比未纳入当时不支持该 MoE kernel 的 Shift。 |
| 2026 | [ReMP: Low-Downtime Runtime Model-Parallelism Reconfiguration for LLM Serving](https://arxiv.org/abs/2606.18741) | arXiv 2026 (preprint) | **[problem]** 在线换 TP/PP 要处理跨布局的权重、KV、通信组、worker 生命周期，重启会丢掉已做工作。<br>**[gap]** 常规 restart 没有保留这几类状态的共同切换契约。<br>**[approach]** 保留 host 侧完整权重并双轴重分布 KV，预建通信拓扑与 standby worker。<br>**[evidence]** [实验](https://arxiv.org/html/2606.18741) 在单机 4/8×H100、7B–70B 四模型中，测试切换耗时 1.0–7.4 s，对 restart 快 2.5–25.8×。<br>**[takeaway]** 即便比重启快，秒级切换仍需由负载持续时间摊销，不等同于零停顿。 |
| 2026 | [Shift Parallelism: Low-Latency, High-Throughput LLM Inference for Dynamic Workloads](https://doi.org/10.1145/3779212.3790219) | ASPLOS 2026 | **[problem]** 在线低载要高 TP、突发批量更要吞吐；重迁 KV 会吃掉换布局的收益。<br>**[gap]** 切换至高吞吐布局若要求转移每条请求的 KV，难在秒级流量变化下跟上。<br>**[approach]** Shift 预载少量权重分片，重排头映射使 SP 与 TP 间的 KV 保持不变。<br>**[evidence]** [§4](https://arxiv.org/html/2509.16495) 以 8×H200 NVSwitch 与 FP8 模型为主，对 TP-only 报告交互响应最高快 1.51×、批任务吞吐最高多 50%，属于不同负载。<br>**[takeaway]** 节省搬 KV 不等于没有权重副本或重排成本；也不是在任意 TP/SP 布局之间免费切换。 |
| 2026 | [SPLASH: Switching Parallel Layouts of Attention with Seamless Handoff for LLM Serving](https://arxiv.org/abs/2609.37626) | arXiv 2026-09 (preprint) | **[problem]** 不同上下文与 batch 下，TP、DP-Attention、CP 的速度和 KV 容量拐点不同。<br>**[gap]** 静态固定布局在别的负载区间会有较高通信或 KV 副本浪费。<br>**[approach]** SPLASH 添加 DOP 非对角布局，按工作量选 Attention 方案并设计状态连续交接。<br>**[evidence]** [评测](https://arxiv.org/html/2609.37626) 的 B200 GLM-5.3，跟随适合的布局较固定布局 1.30–1.73× 服务吞吐；DOP 在 128K、batch 1/4 还分别落后 CP 42.2%/35.1%。<br>**[takeaway]** 可取的是找到切换区间并测转换成本，不是把 DOP 说成最优布局。 |
| 2026 | [ConfluxServe: Reconciling Resource Utilization and Parallelism Efficiency across Prefill and Decode in LLM Serving](https://arxiv.org/abs/2610.37810) | arXiv 2026 (preprint; submitted Oct 27) | **[problem]** Prefill 需在较多卡上分工才能守住 TTFT，Decode 扩得太宽却把同步变成瓶颈。<br>**[gap]** 统一并行度迫使两阶段做同样的并行取舍，而静态分离留不出可借容量。<br>**[approach]** 让长 Prefill 使用更宽 SP，Decode 维持本地布局，借负载模型分配 Prefill token 并叠加两类 Attention。<br>**[evidence]** [Fig. 14](https://arxiv.org/html/2610.37810) 对一条 8K Prefill 与每卡 32 条 Decode，重叠 Attention 时延 36.5→28.0 ms，相对于同负载串行；单独还有系统 goodput。<br>**[takeaway]** 该数字只归因 Attention 区间，不能直接报整服务加速。 |

#### Reduce TP communication or map execution onto the fabric

Separate tensor representation and synchronization changes from hardware-specific dataflow and fabric design.

##### 如何减少张量并行通信或匹配互连？

**同题辨析** · 块对角 LoRA 消除部分通信，TPLA 改 latent 分片，SHIP 与光交换改变互连。PROMPTS 在既有拓扑上选分片，先查显存是否够用、能否编译，再比每步通信。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2025 | [Block-Diagonal LoRA for Eliminating Communication Overhead in Tensor Parallel LoRA Serving](https://openreview.net/forum?id=1cjLvtFOmL) | NeurIPS 2025 | **[problem]** TP 推理中的小批量 Adapter 归约很短，collective 的固定时延可能比 GEMM 更大。<br>**[gap]** S-LoRA 继续做跨卡聚合，不分片又增加 Adapter 权重驻留。<br>**[approach]** 训练块对角 Adapter，使每个 TP rank 自己完成该 Adapter 分片计算。<br>**[evidence]** [§5/Fig. 5](https://arxiv.org/html/2510.23346) 的 AWS 8×A100-40GB、Llama-3.1-70B、128 请求对 S-LoRA/NFS-LoRA，小 batch 或大 rank 主要改善 Decode，Prefill 置信区间高度重叠。<br>**[takeaway]** 这是替换 Adapter 结构而非无损重排既有 LoRA；按相同参数数与下游质量比较。 |
| 2026 | [Dataflow Is All You Need](https://proceedings.mlsys.org/paper_files/paper/2026/hash/f502981cbe221d857ad409450a7917c3-Abstract-Conference.html) | MLSys 2026 | **[problem]** 小 batch Decode 的 kernel 间等待与频繁 collective 让多卡 HBM 不能持续供数。<br>**[gap]** 固定 bulk-synchronous GPU 执行让已有重叠空间难跨 kernel 与设备使用。<br>**[approach]** 在 SN40 以静态数据流流水调度通信与算子，并让 draft 工作与主执行共用并行流水。<br>**[evidence]** [MLSys §5.5/Fig. 14](https://proceedings.mlsys.org/paper_files/paper/2026/file/f502981cbe221d857ad409450a7917c3-Paper-Conference.pdf) 的投机 Decode 对比，16×SN40 对 DGX H100 的报告吞吐速度为约 1.7×。<br>**[takeaway]** 这是异构平台、不同器件预算的比较，不是同卡 kernel 优化，也不能外推到 Ascend。 |
| 2026 | [Exploring the Feasibility and Performance of Distributed LLM Serving on Consumer-grade GPUs](https://doi.org/10.1109/2575-8411.2026.00077) | ICDCS 2026 (full paper) | **[full-text pending]** 主题是消费级 GPU 的分布式服务可行性；待核正文设备拓扑、工作负载及方法后再引用性能数据。<br>**待核问题** 消费卡的 PCIe、节点间互连与内存上限分别在哪个负载先饱和？需要同预算的单机或多机基线。 |
| 2026 | [SHIP: SRAM-Based Huge Inference Pipelines for Fast LLM Serving](https://proceedings.mlsys.org/paper_files/paper/2026/hash/9c20f16b05f5e5e70fa07e2a4364b80e-Abstract-Conference.html) | MLSys 2026 | **[problem]** SRAM 容量有限的加速器必须跨大量芯片铺权重与 KV，通信相位及长序列会放大流水瓶颈。<br>**[gap]** 沿用 GPU 的大粒度同步路线未利用可静态映射的流水与路由。<br>**[approach]** SHIP 结合 QuadFour 拓扑与编译期流水规划，使小批量推理跨大量 LPU 仍能交叠。<br>**[evidence]** [MLSys Fig. 6](https://proceedings.mlsys.org/paper_files/paper/2026/file/9c20f16b05f5e5e70fa07e2a4364b80e-Paper-Conference.pdf) 的 LPUv1 collective 测得约 32 KiB 即达 50% 带宽，约 80 KiB 达 90%；Qwen3-235B 对 B200 的 serving sweep 在 Fig. 10。<br>**[takeaway]** 通信微基准与整模型是两种证据；注意 LPU/8×B200 不是等硬件预算。 |
| 2026 | [TPLA: Tensor Parallel Latent Attention for Efficient Disaggregated Prefill & Decode Inference](https://arxiv.org/abs/2508.15881) | ASPLOS 2026 | **[problem]** MLA 压缩了 latent KV，但小 TP 配置仍可能在多个 rank 复制完整 latent 维度。<br>**[gap]** 简单丢掉每个 head 的部分 latent 虽省内存，却不保持原模型表达。<br>**[approach]** TPLA 对 latent 分片并重构各 rank 的贡献，使所有 head 能读完整 latent。<br>**[evidence]** [Table 1](https://arxiv.org/html/2508.15881) 直接转换 MLA 权重的 WikiText-2 perplexity 为 MLA 6.31、TPLA 7.24、截断 GLA 2212；这是短文本质量对照。<br>**[takeaway]** 可隔离 TP 下的容量机会，但不能把转换称无损或把算量模型当在线服务实证。 |
| 2026 | [Workload-Static Optical Circuit Switching For Scalable LLM Inference Decode](https://arxiv.org/abs/2611.05104) | arXiv 2026 | **[problem]** 重复的小 payload Decode collective 往往受每跳开销限制，而不是大流量带宽耗尽。<br>**[gap]** 通用包交换网络不利用固定模型部署后的通信图重复性。<br>**[approach]** 从模型与并行布局推导通信需求，静态设置 OCS 路径，并用分析模型和事件仿真估算行为。<br>**[evidence]** [Fig. 3](https://arxiv.org/html/2611.05104) 的 512 加速器单层网络模拟，1–64 KiB 的 all-reduce 约 3.18–3.26 μs，对 EPS 5.21–5.26 μs。<br>**[takeaway]** 这不是实装硬件对照；动态迁移、共享争用或较大数据量要重新验证。 |
| 2026 | [PROMPTS: Performance Optimization via Multi-Agent Planning for LLM Training and Serving](https://research.google/pubs/prompts-performance-optimization-via-multi-agent-planning-for-llm-training-and-serving/) | MLSys 2026 (Industry Track) | **[problem]** 在不同 TPU 拓扑下手选 ICI mesh 让模型并行调优依赖经验与反复试编译。<br>**[gap]** 黑盒枚举会浪费在明显不合拓扑或无法编译的配置。<br>**[approach]** PROMPTS 让 agent 根据 Profile 与拓扑生成少量 mesh 候选，再用实际验证筛选。<br>**[evidence]** [表 1–2](https://storage.googleapis.com/gweb-research2023-media/pubtools/1038279.pdf#page=7) 八例中仅 Case 6 标为推理：Qwen 32B、两颗 TPU7x，测试 1 个配置、穷举空间仅 2 个，按步时折算吞吐提高 182.86%。<br>**[takeaway]** §5.3 称此例没有初始 mesh，不能断言胜过人工最优；[附录 A.5.3](https://storage.googleapis.com/gweb-research2023-media/pubtools/1038279.pdf#page=29) 移除模型和平台资料后，agent 最初给出的是四芯片方案。 |

#### Pipeline streaming video across devices

<a name="transfer-engineering-lessons-from-deployments-and-composed-workloads"></a>
<a name="真实部署和组合工作负载改变了哪些并行假设"></a>

##### 视频流水提高帧率时，首帧也会更早吗？

**同题辨析** · StreamDiffusionV2 先等输入帧攒满一块，FlashRT 要等首块可用音频。首帧看上游输入何时就绪，稳态看最慢阶段多久能交付下一块；固定输入节奏、分辨率和去噪步数再比。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [StreamDiffusionV2: A Streaming System for Dynamic and Interactive Video Generation](https://proceedings.mlsys.org/paper_files/paper/2026/hash/698cfaf72a208aef2e78bcac55b74328-Abstract-Conference.html) | MLSys 2026 | **[problem]** 实时视频扩散先要在截止前出首帧，还要持续输出而不抖动。<br>**[gap]** 离线批量优化无法直接平衡逐帧 deadline 与多卡出帧率。<br>**[approach]** 流式队列混合按 denoise 步及 layer 划分的流水，配合滚动 KV 和逐帧去噪。<br>**[evidence]** [正式稿图 9–10](https://proceedings.mlsys.org/paper_files/paper/2026/file/698cfaf72a208aef2e78bcac55b74328-Paper-Conference.pdf#page=8) 在 4×H100、14B、512×512、BF16 下，去噪 1 步和 4 步分别为 58.28 和 31.62 FPS；首帧另测 2 步，输入 16 FPS 时为 0.47 s。<br>**[takeaway]** 首帧包含攒帧和处理时间，不能将 0.47 s 和 58.28 FPS 拼成同一配置。 |
| 2026 | [FlashRT: Agent Harness for Guiding Agents to Deploy Real-Time Multimodal Applications](https://arxiv.org/abs/2607.18171) | [ICLR 2027 · Accept](https://openreview.net/forum?id=a3lClegCtb&noteId=ULORHnVbuQ) · [code](https://github.com/Infini-AI-Lab/FlashRT) | **[problem]** 多组件实时会话先要输出首帧，串行按整段音频转视频会把首帧卡在完整生成后。<br>**[gap]** 只换底层 kernel 或不拆数据依赖无法让首帧在中间结果就绪时开始。<br>**[approach]** FlashRT 引导 agent 根据数据流构建流式多卡部署，跨 denoise 步组成流水。<br>**[evidence]** [表 1–2](https://arxiv.org/html/2607.18171v2#S5.SS2) 的 LiveAvatar 从 2 张 B200 流式执行改为 6 张卡分摊去噪步骤，理论可持续帧率从 30.92 升到 133.48 FPS，首输出却从 1.69 变为 1.72 s。<br>**[takeaway]** 约 70× 的首输出改善来自单卡整段生成改为双卡流式；4.3× 是后续扩卡的生成能力之比，不是实际播放帧率。 |
| 2026 | [TeleServe: Serving Interactive Action-Conditioned World Models for Fast Visual Responses](https://arxiv.org/abs/2612.08979v1) | arXiv 2026 (preprint) | **[problem]** 动作到可见响应既依赖本块 RGB，又受上一块播放积压约束，下一块的因果状态就绪是另一个时点。<br>**[gap]** 按整块串行跑去噪、VAE 和写回，把可显示帧跟尚未提交的状态绑住，按 FPS 优化又可能放大动作响应尾延迟。<br>**[approach]** 拆出 denoise/refresh 状态所有权，让 RGB 和 KV 独立完成；用步边界调度及跨会话 refresh 合批覆盖交接。<br>**[evidence]** [全文 §5.2、§5.5 表 3](https://arxiv.org/html/2612.08979v1#S5.SS5)：4×H100、BF16 ABot-World-0、24 会话突发，重新绑定 RGB/KV 后 p95 TTFC 从 1.308 增至 1.539 s，FPS/session 11.858→11.558；另从默认 3:1 单独改为 2:2 分池，p95 A2F-Vis 反从 1.641 降到 1.597 s，但 FPS/session 掉到 9.555，低于表 3 的 11 FPS 排名门槛。<br>**[takeaway]** 后者的播放积压更浅而非服务全面改善；A2F-Vis 是重建的 12 FPS 有序播放、不含网络或屏幕，单列 latest-wins 未答操作，不能只看回答样本的 p95。 |

<a name="disaggregated-compute-stages-33"></a>

<a name="disaggregated-compute-stages-34"></a>

<a name="disaggregated-compute-stages-38"></a>

### Disaggregated Compute Stages (40)

先认清切开的是哪条边：P/D 通常交接已算前缀的 KV，一次交接后可连续生成；attention/expert 分离在每个 MoE 层、每个 decode step 交换激活；音频或图像链可能交接 embedding、token 或 latent。前者要问“搬一次能换多少步”，后两者更怕每步小消息、阶段速率不匹配。多轮对话又改变边界：D 已有历史时，比较“在 D 上算新增后缀，对现有流的干扰”和“送去 P 所增加的排队与状态交接”，不要只比两张卡的峰值算力。

#### Isolate prefill and decode without freezing capacity

##### 跨池路由怎样平衡隔离和 KV 交接？

**同题辨析** · 先按请求拆开三个等待。选 P 时，RTP-LLM 利用前缀，Kairos 可让 D 代算；选 D 时，Prism 处理长生成堆积；选定两端后，P/D-Serve 合并传输，MemStretch 改变预留时机。区分空闲却装不下队首的块和已占用却未开始解码的块，再比较缩短传输与推迟分配各自省下多少块·秒。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2024 | [Inference without Interference: Disaggregate LLM Inference for Mixed Downstream Workloads (TetriInfer)](https://arxiv.org/abs/2401.11181) | arXiv 2024 (preprint) | **[problem]** 混合短聊天、长总结和长生成时，合批会让 Prefill、Decode 相互拖累。<br>**[gap]** 只按总负载摆放请求忽略同一个请求的输入和输出负担可能反向变化。<br>**[approach]** TetriInfer 分阶段执行，用小模型预测输出长度，并分别做 chunked Prefill 和两级 Decode 调度。<br>**[evidence]** [§5.1/Fig. 15](https://arxiv.org/pdf/2401.11181) 的 OPT-13B 与 128 条混合 ShareGPT 请求，对 vLLM 的平均 TTFT/JCT 分别低 85%/50%；测试床为单机四张 V100，不同场景按资源映射模拟目标连接，Fig. 16 才是调度策略消融。<br>**[takeaway]** 长输入短输出场景反而更贵，说明不能把混合请求的均值当作普适 goodput。 |
| 2024 | [P/D-Serve: Serving Disaggregated Large Language Model at Scale](https://arxiv.org/abs/2408.08147) | arXiv 2024 (preprint) | **[problem]** 分离 P/D 后，流量类别、前缀本地性与 P/D 产能比例仍会让处理路径堵塞。<br>**[gap]** 固定服务池和只看排队 token 的调度看不到前缀命中后的真实 Prefill 工作量。<br>**[approach]** 按流量场景组织 P/D 实例，结合需求转发和连续传输后恢复离散页，分别治理负载和传输开销。<br>**[evidence]** [§4.2 图 14(c)](https://arxiv.org/html/2408.08147#S4.SS2) 比较昇腾上逐块 D2D 和整段传输再还原离散页，后者平均传输时间低 46%；图 14(a) 则同时取消预填队列、启用网关重试。<br>**[takeaway]** 在同一 P/D 比例和缓存条件下先区分排队、D2D 数据面和端到端收益。 |
| 2026 | [RTP-LLM: High-Performance Alibaba LLM Inference Engine](https://arxiv.org/abs/2605.29639) | arXiv 2026 (technical report) | **[problem]** 多节点 P/D 处理长共享输入时，前缀命中能缩短 TTFT，却未必提高吞吐。<br>**[gap]** 只看集群总 tokens/s 会遗漏路由重用对 TTFT 的影响，固定 Decode TP/DP 也难匹配业务。<br>**[approach]** RTP-LLM 将流量调度、前缀缓存和独立 P/D 拓扑结合，并提供不同 Decode 布局的对照。<br>**[evidence]** [§8.2 表 4](https://arxiv.org/html/2605.29639#S8.SS2) 的 4P+1D 节点各 8 GPU、Qwen3-Coder-480B-A35B FP8 KV，RTP 与 SGLang 的命中率为 45.09% 和 28.70%，TTFT 为 1338 和 6323 ms，吞吐却是 1082 和 1153 tokens/s。<br>**[takeaway]** 同一批请求还要对齐命中前缀长度，不能把 4.72× 的 TTFT 差距归给传输组件。 |
| 2026 | [PDD: Unleashing Economical and Flexible Heterogeneous LLM Inference via Cross-Datacenter Prefill-Decode Disaggregation](https://arxiv.org/abs/2609.13161) | arXiv 2026 (preprint) | **[problem]** 跨数据中心做 P/D 能选更合适的加速器，却可能让 KV 长尾和 WAN 传输淹没 Decode 延迟收益。<br>**[gap]** 纯跨站点 P/D 把每个请求都强制走远端路径，未区分敏感首阶段和长生成。<br>**[approach]** PDD 将 Prefill 与低延迟 Decode 放近端，把大规模 Decode 放远端，按阶段利用 H100 与 H200。<br>**[evidence]** [§6/表 8](https://arxiv.org/html/2609.13161) 的 DeepSeek-V4-Pro 64K、90% 命中、MTP 关闭，P90 TTFT 10 s 与 P90 TPOT 50 ms 双约束下，9.0→11.5 RPS，按假定 GPU 定价 BCR 高 32.4–37.5%。<br>**[takeaway]** 别把 9.0→11.5 RPS 当同卡数优化：Table 8 的 IDC-PD 是 88 张 H100，PDD 是 43 张 H100 加 32 张 H200，且计入跨机房以太网；评估新部署必须重算链路费、缓存命中和 GPU 价格。 |
| 2026 | [Towards Load-Aware Prefill Deflection for Disaggregated LLM Serving](https://arxiv.org/abs/2607.02043) | arXiv 2026 (preprint) | **[problem]** 混合突发下，P 排队而 D 尚有计算余量，硬性 P/D 会推高 TTFT。<br>**[gap]** 固定重定向阈值与 chunk 看不见 D 当前的 batch 和 KV 占用。<br>**[approach]** Kairos 比较原路径与候选 D 路径的时延，用步时预测选取满足 TBT 余量的 chunks。<br>**[evidence]** [§6.2/Fig. 4](https://arxiv.org/html/2607.02043) 的 Azure A100、DeepSeek-V2-Lite 和 Bursty trace 下，P95 TTFT≤4 s、P95 TBT≤70 ms 双约束下达 9 RPS，常规 P/D 和 TaiChi 的 TTFT 上限均为 7 RPS。<br>**[takeaway]** 该优化借用了 Decode 余量，实测 P95 TBT 高 5–10 ms；不用把预测约束写成逐 token 的硬保证。 |
| 2026 | [Two Birds, One Pass: Unified Prefill and Decode Routing for PD-Disaggregated LLM Serving](https://arxiv.org/abs/2612.14893) | arXiv 2026 (v1 preprint) | **[problem]** P/D 分离后，复用相近请求的前缀并不能防止长生成在个别 D 实例堆积。<br>**[gap]** 只追局部性会压垮 P，D 轮询又忽略未来生成量和 KV 余量。<br>**[approach]** Prism 一次轻量前向提取语义并估计输出长度，P 权衡相似度与负载，D 先筛容量再估工作量，队内兼顾剩余长度和等待时间。<br>**[evidence]** Fig. 9：SGLang、单机 8×A100、4P4D、Llama-3.1-8B、ToolBench 140 req/s，仅把 D 端放置改为轮询，端到端 p99 从 5.7 秒升至近 18 秒。<br>**[takeaway]** 这项消融支持长度感知的 D 端选址，语义邻近本身不等于逐页前缀命中，128 worker 结果来自模拟。 |
| 2026 | [Who Moved My Decode Memory? Recovering Lost KV Cache in Disaggregated LLM Serving](https://arxiv.org/abs/2612.41918v1) | arXiv 2026 (v1 preprint) | **[problem]** 多轮 P/D 服务中，D 的空闲块可能装不下队首，已分配块又可能一直在等 P。<br>**[gap]** Push 过早占住目标页，Pull 等预填结束才取 KV，把交接留在关键路径上。<br>**[approach]** MemStretch 按被插队的块量限制回填，等剩余预填时间接近传输时间才分配，非对称 TP 下分散到多张网卡再经 NVLink 汇聚。<br>**[evidence]** [Fig. 7](https://arxiv.org/pdf/2612.41918v1#page=9) 每机 8×H20，Qwen3 两种规模、HY3-A20B、MiniMax-M2.7 各跑内部编码助手长度分布与 Weka 轨迹，平均完成请求数/s 较同栈 vLLM-Push / Pull 高 29.2% / 26.3%。<br>**[takeaway]** [Fig. 11 与 §5.5](https://arxiv.org/pdf/2612.41918v1#page=11) 的 Qwen3-30B 消融中，最后加入多网卡仅从 1.28× 到 1.29×；235B 内部轨迹的长提示平均 TTFT 还比 Pull 高 1%。 |

##### 同设备或可切换实例如何隔离不同阶段？

**同题辨析** · Nexus 调整设备内资源，TaiChi 使用两类倾向不同的工人，semi-PD 共享存储并切换角色。区分逻辑队列隔离与物理设备隔离。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2025 | [Nexus: Proactive Intra-GPU Disaggregation of Prefill and Decode in LLM Serving](https://arxiv.org/abs/2507.06608) | arXiv 2025 (preprint) | **[problem]** 单 GPU 也会发生 P/D 干扰，机间分离在小部署下又需要单独设备和状态空间。<br>**[gap]** 固定 SM 配额不能适配 KV 压力变化，同一配额下带宽竞争仍会改变 Decode 时间。<br>**[approach]** 用独立阶段执行和按 KV 占用切换的 SM 分配控制器，在同设备上调整两阶段的资源份额。<br>**[evidence]** [§6.2.2/Fig. 10](https://arxiv.org/html/2507.06608) 同为 2×L20、Qwen2.5-14B、Mixed workload，吞吐对 vLLM 为 2.2×、对 SGLang 为 2×，但 P95 TTFT 略高于 SGLang。<br>**[takeaway]** 单卡复用更灵活不等同于尾延迟隔离；不可和异设备 P/D 推出相同的显存/链路代价。 |
| 2026 | [Prefill-Decode Aggregation or Disaggregation? Unifying Both for Goodput-Optimized LLM Serving](https://sc26.supercomputing.org/proceedings/papers/paper_pages/pap819.html) | SC26 | **[problem]** TTFT 与 TPOT 都受约束时，纯聚合和纯分离分别会在阶段干扰和固定资源分割上失效。<br>**[gap]** 只有一个全局 chunk 调节量或一个静态 P:D 比例，不能把余量给当前有违约风险的请求。<br>**[approach]** TaiChi 用可执行两个阶段的 P-heavy/D-heavy 实例及不同 chunk size，再用 flowing Decode 和按长度路由移动延迟预算。<br>**[evidence]** [2025 作者稿 v1 §5 图 16](https://arxiv.org/pdf/2508.01989v1) 8×A100-80GB、Qwen2.5-14B、长文摘要与 Poisson 到达下，90% SLO 达标的最大请求率比纯分离高 77%。[SC26 摘要](https://sc26.supercomputing.org/proceedings/papers/paper_pages/pap819.html)对先进聚合与分离系统报告最高 40%，未在摘要给出同点映射。<br>**[takeaway]** 按 TTFT、TPOT 目标重扫资源划分，核对两版基线和取最大值的范围后再比较。 |
| 2025 | [semi-PD: Towards Efficient LLM Serving via Phase-Wise Disaggregated Computation and Unified Storage](https://arxiv.org/abs/2504.19867) | arXiv 2025 (preprint) | **[problem]** 独立 P/D 等于同时固定两份显存容量，阶段负载移位时 D 可缺 KV 而 P 的容量闲置。<br>**[gap]** 纯分离擅长隔离干扰，但切角色要迁移状态；纯聚合的独立 batch 又仍会争计算。<br>**[approach]** 在同实例中分离阶段执行、统一存储，用低开销 worker 切换和路由调整计算份额。<br>**[evidence]** [§7/Fig. 14](https://arxiv.org/html/2504.19867) 的 8×H200 TP8、DeepSeek-V3 FP8、MATH-500 对 SGLang，报告平均请求 E2E 时延改善 1.49–2.58×，部分 P90 TTFT 略高。<br>**[takeaway]** 共享存储减少迁移不代表没有计算干扰，且实例级 DistServe 对照的设备数不是相同预算。 |
| 2025 | [WindServe: Efficient Phase-Disaggregated LLM Serving with Stream-based Dynamic Scheduling](https://dl.acm.org/doi/10.1145/3695053.3730999) | ISCA 2025 | **[full-text pending]** [ACM SIGARCH 作者报告](https://www.youtube.com/watch?v=Y5ejFkJWD2Q)可定位全局跨阶段调度、减少换出和 stream 并发；不能把这里的 stream 直接解释成 KV 逐层传输。正文图表未核，不列加速比。<br>**待核问题** stream 指执行队列还是具体传输单元？固定阶段比例后，减少换出和并发执行各贡献多少？ |

#### Separate attention from expert or other compute

##### attention 与专家分开后如何聚合和流水？

**同题辨析** · MegaScale-Infer 用微批填流水，xDeepServe 让多个 DP 域轮流对接专家，Janus 还能单独调整两池卡数，EaaS 把专家独立为可缩放的服务。固定两池配比后再比较每层最晚回传时间，才能分开调度和扩容的收益。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [Expert-as-a-Service: Towards Efficient, Scalable, and Robust Large-Scale MoE Serving](https://sc26.supercomputing.org/proceedings/papers/paper_pages/pap132.html) | SC26 | **[problem]** MoE 负载下降时，专家和注意力绑在同一并行组，空闲设备也未必能退回。<br>**[gap]** 组内均衡能缓解热点，固定通信组和切分约束仍限制可选卡数。<br>**[approach]** 把专家独立成服务，按到达动态合批，借助 GPU 发起的点对点通信连接调用方和专家端。<br>**[evidence]** [作者稿 v1 §5.3 图 11](https://arxiv.org/pdf/2509.17863v1#page=11) Hopper 集群弱扩展实验中，请求数从 8192 降至 5120，SGL-EP 和 vLLM-EP 仍配 64 张解码卡，EaaS 可用 40 或 48 张维持相应吞吐。<br>**[takeaway]** 37.5% 是该例从 64 缩到 40 的解码卡数差额，复核时另计预填充、网络负载和调整期间的尾延迟。 |
| 2025 | [Efficient MoE Inference with Fine-Grained Scheduling of Disaggregated Expert Parallelism (FinDEP)](https://arxiv.org/abs/2512.21487) | arXiv 2025 (preprint) | **[problem]** Attention 与专家分离后，按整阶段切分会让流水中的计算和网络空等。<br>**[gap]** PPPipe 扫整步配置，不能自由排布块级 Attention、GEMM 与 A2E/E2A。<br>**[approach]** FinDEP 对算子与网络作线性拟合，搜索分块粒度和重叠顺序。<br>**[evidence]** [§5.3/Table 3](https://arxiv.org/html/2512.21487) 中，DeepSeek-V2、Testbed C（单机 8×H20）、2048 长度，单改 Attention 微批参数 1→4 得 202.67→284.00 tok/s；论文 §5.4 将另组缩层实验写作 training iteration。<br>**[takeaway]** 可以复用其测量加搜索的做法，但不能把缩层迭代数字当在线 Decode 或服务 SLO。 |
| 2025 | [Janus: Disaggregating Attention and Experts for Scalable MoE Inference](https://arxiv.org/abs/2512.13525) | arXiv 2025 (preprint) | **[problem]** MoE 的 Attention 需要随上下文和 KV 独立扩展，专家计算则随 token 负载扩展。<br>**[gap]** 用固定卡数比或把跨 rack 数据当均匀流量会浪费卡，简单逐 expert 跨节点发送也会放大 fanout。<br>**[approach]** 分拆两类实例，按需要做节点内聚合与节点间交换，并在专家池中批调度减轻长尾。<br>**[evidence]** [v4 §5 图 8](https://arxiv.org/html/2512.13525v4#S5) 在最多 4×8 H100 上按 TPOT 目标选配置，每卡吞吐相对 SGLang、重实现的 MegaScale-Infer 和 xDeepServe 分别最高 4.7×、2.2× 和 3.3×。<br>**[takeaway]** 两个拆分基线都在 Janus 上重建，xDeepServe 每次增配 4 张 GPU；3.3× 也包含扩容粒度差异，不是对昇腾超节点的实测。 |
| 2025 | [MegaScale-Infer: Efficient Mixture-of-Experts Model Serving with Disaggregated Expert Parallelism](https://doi.org/10.1145/3718958.3750506) | SIGCOMM 2025 | **[problem]** 当稀疏专家与 Attention 共用同一组 GPU 时，权重驻留与通信要求限制两侧独立扩展。<br>**[gap]** 传统大规模 EP 仍要在同类设备上同时承载两个阶段，较小微批也难掩盖跨池传输。<br>**[approach]** 将 Attention 与专家分别部署，用双向 M2N 和 ping-pong 微批流水叠加两阶段计算与通信。<br>**[evidence]** [SIGCOMM Fig. 9](https://chaojin0310.github.io/files/papers/SIGCOMM25-MegaScale-Infer.pdf) 以 H20/L40S 跑 132B–317B MoE，按归一化购置价计 Decode 吞吐/成本最高为 H20 TensorRT-LLM 1.86×；这不是每卡吞吐。<br>**[takeaway]** 收益依赖传输短于计算及多微批充满流水，不能把 M2N 微基准乘进端到端结果。 |
| 2025 | [Huawei Cloud Model-as-a-Service on the CloudMatrix384 SuperPod](https://arxiv.org/abs/2508.02520) | arXiv 2025 (technical report) | **[problem]** 数百 NPU 上把有状态 Attention 与专家执行强绑定，长短请求与不同资源压力会互相放大。<br>**[gap]** 只有数据并行扩容或用传统两阶段 P/D，不能独立调节 Attention 与专家的供给量。<br>**[approach]** xDeepServe 将 480 个 MLA die 分成 3 个 DP 域轮流对接 288 个专家 die，借两跳转发和常驻核重叠收、算、发。<br>**[evidence]** [§§5.2、7.1](https://arxiv.org/html/2508.02520v6#S7.SS1) 的 CloudMatrix384 上，288 die 共置与 768 die 拆分在固定 2K+2K、启用 MTP 时都报 2400 tokens/s/910C 芯片、TPOT 约 50 ms。<br>**[takeaway]** 两组每个 Attention die 的 batch 分别为 60 和 96，拆分组还另用服务器预填；[§7.2](https://arxiv.org/html/2508.02520v6#S7.SS2) 的 34.8 ms 来自另一组生产流量。 |
| 2025 | [Step-3 is Large yet Affordable: Model-system Co-design for Cost-effective Decoding](https://arxiv.org/abs/2507.19427) | arXiv 2025 (technical report) | **[problem]** 长上下文 Decode 的 KV 带宽瓶颈和 MoE FFN 的算力瓶颈不适合固定用同样的扩展比例。<br>**[gap]** 只沿用同构整模型扩容，会为较快阶段重复购买资源。<br>**[approach]** Step-3 联合设计 MFA 与专家稀疏度，将 KV 和非专家计算留在 Attention 侧，由 StepMesh 三段流水提交 FFN。<br>**[evidence]** [§7.3/Table 8](https://arxiv.org/html/2507.19427) 的 32 张 Hopper GPU、平均 4096 上下文、无 MTP、20 tok/s Decode SLA，报告平均 3910 tok/GPU/s，峰值分钟 4039；DeepSeek-V3 的 2324 来自另一份 H800 profiling。<br>**[takeaway]** 910B 的单价/布局是模型推算，跨来源吞吐也不等于匹配硬件和实现的模型消融。 |
| 2026 | [ASAP: A Disaggregated and Asynchronous Inference System for MoE Prefill](https://arxiv.org/abs/2606.22541) | arXiv 2026 (preprint) | **[problem]** 异构长度的 MoE Prefill 在全局 DP/EP barrier 上等慢请求，导致流水气泡。<br>**[gap]** Chunked Prefill 缩小批内差异却仍要跨阶段对齐，不能去除 barrier 等待。<br>**[approach]** 拆开 Attention 与专家计算，让请求异步流过无全局 barrier 的执行路径，双批交错配合三流通信和计算。<br>**[evidence]** [§5.1–5.2/Figs. 12–13](https://arxiv.org/pdf/2606.22541) 用 CloudMatrix384 的同 32 NPU dies、生产长度加 Poisson 到达，排除超过 32K 的请求；在 5 s TTFT 目标下，ASAP 可承载 20 RPS，同步 ChunkedPrefill 为 10.5。<br>**[takeaway]** 这是 prefill 池在 TTFT 目标下的容量，不是全服务 goodput；同系统去掉双批交错时上限仍有 17.5 RPS，所以不能把相对同步基线的 90% 全归为计算通信重叠。 |

##### attention 能否单独调度以及利用率怎样估算？

**同题辨析** · Weaver 借冷模型设备，KernelFlume 按 token 范围切分，利用率研究揭示固定流水窗的空隙。要同时报告算子忙时和整个分配窗口。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2025 | [Weaver: Efficient Multi-LLM Serving with Attention Offloading](https://www.usenix.org/conference/atc25/presentation/gao) | USENIX ATC 2025 | **[problem]** 多模型服务里热模型的 Decode KV 逐渐挤满显存，冷模型 GPU 则有未用容量。<br>**[gap]** 整模型 TP 复用会扩大低带宽链路上的同步开销。<br>**[approach]** 将热模型的部分 Attention 转至冷模型 Decode GPU，并用 GPU 控制流和 kernel 切分缩短对方长任务的阻塞。<br>**[evidence]** [§5/Fig. 4](https://www.usenix.org/system/files/atc25-gao.pdf) 的 4×L40S PCIe 对比多模型 TP 复用，热模型最大吞吐高至 77%，热负载偏高时冷模型 TPOT 平均多 3–5 ms。<br>**[takeaway]** 治理热点时要同时记录被借用实例的尾部预算，不能只报热流收益。 |
| 2026 | [KernelFlume: Elastic Core-Attention Scaling for Agentic Long-Context Decoding](https://arxiv.org/abs/2606.29207) | arXiv 2026 (preprint) | **[problem]** 长上下文 agentic Decode 的 KV 容量突发使添一整份权重的扩容过重。<br>**[gap]** ServerlessLLM 弹性复制整个实例，无法只补 KV/Attention 的短缺。<br>**[approach]** 把无权重的 Attention 节点按 token range 分片，先发 Q 并跨层流水隐藏远端计算。<br>**[evidence]** [§6.4/Fig. 12](https://arxiv.org/html/2606.29207) 的 Codex/SWE-bench Pro trace 与 Llama-3.1-8B，在单机 A6000 和跨机 H100 报 P99 TPOT 约 74/34 ms，对 ServerlessLLM 的百万输出 token 成本分别低至 −32%/−61%。<br>**[takeaway]** 8B 路径实测，70B 或百万上下文成本为模型外推；成本还依赖计价，不是硬件吞吐。 |
| 2026 | [Revealing the Challenges of Attention-FFN Disaggregation for Modern MoE Models and Hardware Systems](https://arxiv.org/abs/2602.09721) | arXiv 2026 (preprint) | **[problem]** AFD 给 FFN 添节点时，MoE 通信瓶颈可能让有效算力不增反降。<br>**[gap]** 仅比较计算 roofline 或已调优的部署点，看不出 scale-out 带宽和专家数取整的影响。<br>**[approach]** 以通信感知 roofline 分开算子运行时利用率和固定流水时间窗中的占比。<br>**[evidence]** [§§3.1–3.2/Fig. 2](https://arxiv.org/html/2602.09721) 的 DeepSeek-V3/H800 参数化分析里，示例的 2 个 FFN 节点以 400GbE/卡计算仍受节点内 scale-up 约束，继续加节点则可进入 scale-out 受限区。<br>**[takeaway]** 先按目标拓扑测有效带宽和离散专家分配；该图不是 AFD 对 EP 的在线实验。 |

#### Keep a multi-turn session near its usable state

##### 多轮请求该跟随原状态还是搬迁？

**同题辨析** · AMPD、PPD 选择整轮增量 Prefill 的位置，ConServe 倾向让后续轮留在 D。固定同一会话与前缀，再问到哪个时点还能改派、接手方开工前必须拿到什么。若模型或前文已变，先检验[复用后是否需要修复](#跨智能体交接怎样修复不兼容的-kv)。

[SAGE P/D 分离 · 多轮轮中交接](https://workbench.sage.org.ai/#/topics/pd-disaggregation?view=analysis&problem=multiturn-handoff) 把这几件事进一步拆开：

- **派发时切同一轮的工作，不等于执行中改派。** [FluidPD §4.3.1](https://arxiv.org/html/2610.06917v2#S4.SS3.SSS1) 在队列里选 token 切点，D 用已传到的前缀 KV 计算后缀；D 端后续改变 chunk 大小，不等于能迁移已开始的 Prefill。[DepthPivot §§3.3–3.5](https://arxiv.org/html/2612.07221v1#S3.SS3) 派发时固定层切点；D 收到边界 hidden states 后即可跑后半层，P 的前半层 KV 可与之重叠传输，但进入全层逐 token Decode 前必须齐备。前者的依赖是历史 KV → 后缀注意力；后者是边界激活 → 后半层，前半层 KV 在 Decode 前汇合。
- **前半轮已经落在 D₀，能不能让 D₁ 真正接手？** [FlowPrefill §4](https://arxiv.org/html/2602.16603v1#S4) 研究中途抢占，但暂停的 Prefill 在原 P 上恢复；它不能证明跨 D₀→D₁ 迁移已计算的增量 Prefill 有收益。用同一到达轨迹、同样 1P+2D 配额，给轮首固定、轮中改派（理想无交接成本）与轮中改派（真实交接）三组比较；同时量缺失 KV 字节、接手方首次可运行时间、已有流尾部 ITL 与联合 SLO goodput。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [Efficient Multi-round LLM Inference over Disaggregated Serving](https://proceedings.mlr.press/v306/he26r.html) | ICML 2026 | **[problem]** 工具型多轮的后续输入短但 KV 长，反复送 P 意味着更多传输与两侧负载错配。<br>**[gap]** 固定远端 Prefill 忽略逐轮成本和同一 session 可留在 D 的状态。<br>**[approach]** AMPD 将初始和增量 Prefill 分开考虑，离线配置并行度，线上随队列把一部分增量 Prefill 留在 D 并重排 P 队列。<br>**[evidence]** [§5/Fig. 7](https://arxiv.org/html/2602.14516) 的 4 节点、每节点 8×H20 评测中，路由消融把 13.9%–31.7% 的 Prefill 改到 D，本身提高作者定义的 SLO 达标比例；另组端到端对照平均相对 Dynamo 高 67.29%。<br>**[takeaway]** 这是 AMPD 原论文的实机对照，不是 ConServe 自行注入错路由的 AMPD 对照。 |
| 2026 | [Not All Prefills Are Equal: PPD Disaggregation for Multi-turn LLM Serving](https://icml.cc/virtual/2026/poster/64036) | ICML 2026 | **[problem]** 多轮短追加输入若每轮远端 Prefill，反复传长 KV 会拥塞。<br>**[gap]** 把所有 append-prefill 固定留在 D 会在 D 忙时挤占 TPOT，反向全送 P 会增加网络负担。<br>**[approach]** PPD 用预先校准的性能表和按 SLO 加权的路由判断哪些轮留 D。<br>**[evidence]** [全文 Table 1、Fig. 4](https://arxiv.org/pdf/2603.13358)：4×H100、Llama-3.1-8B，在 12–20 QPS 把第二轮全留 D 相对全送 P 的 TTFT 改善是 1P3D 时 73.3%、3P1D 时 24.9%；这是固定路由对照，Fig. 4 另画 PPD 的整请求均值。<br>**[takeaway]** D 上已有状态只省交接，不会凭空增加 D 的算力；同一续轮策略在 D 稀缺时收益缩小。跨机降带宽的部分是模拟，不能把同机改善直接移过去。 |
| 2026 | [Observation, Not Prediction: Conversation-Level Disaggregated Scheduling for Agentic Serving](https://arxiv.org/abs/2606.01839) | arXiv 2026 (preprint; ConServe system) | **[problem]** 工具型多轮请求的中间回合没有直接向用户展示，逐回合迁移却可能挤占外部首响应的容量。<br>**[gap]** 完整分离把短附加 Prefill 也搬回 P，预测式分流容易在高负载积累错路由。<br>**[approach]** ConServe 以会话为单位，首轮远端 Prefill，后续留在 D；用首个外部输出 TTFET 观察真正的交互路径。<br>**[evidence]** [§5/Fig. 10](https://arxiv.org/html/2606.01839) 四 GPU 中用三卡限功耗模拟异构，1.634 conv/s 时仍满足作者设为单请求 5× 的目标；对 AMPD 的双向传输为模拟且注入 10% 错路由。<br>**[takeaway]** 从会话视角测延迟有价值，但不能把该基线当作完整通信实现或保证对所有 append-prefill 成立。 |
##### 跨智能体交接怎样修复不兼容的 KV？

**同题辨析** · [Agent-native inference](../frontiers/README.md#agent-native-inference-systems) 的分支身份能帮助定位历史，不能证明 KV 可直接复用。BRACE 固定模型，修复不同前文对同一消息的影响；Handoff 固定前缀，在同族模型间重新构造 KV。用接收端完整重算作质量基准，再计入发送端占用和网络时间；接收端首字提前与整项任务更快完成需分别验证。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [BRACE: Distortion-Budgeted KV-Cache Communication and Repair for Efficient Multi-Agent LLM Serving](https://arxiv.org/abs/2612.17590) | arXiv 2026 (v1 preprint) | **[problem]** 多智能体转交同一段消息时，接收者前文不同，发送者的 KV 不能直接替代重算。<br>**[gap]** 传文本重做 prefill 慢，整段复用则可能改写答案。<br>**[approach]** 用发送端位置评分和上下文签名估计失真，逐次在文本与整段 KV 加局部重算之间选择。<br>**[evidence]** Fig. 2、附录 M.4：A100、Llama-3.1-8B、127 次 GSM8K 读取、18.7 req/s、首字限时 128.5 ms，相对带前缀缓存的文本路径，达标吞吐 9.1→18.0 req/s，p95 TTFT 341→117 ms。<br>**[takeaway]** 这里串行测接收端 prefill，不含发送端评分、解码和连续批处理，不能直接换算成智能体任务吞吐。 |
| 2026 | [Co-Optimizing Compute and Network for Fast KV Cache Migration Across LLM Agents](https://arxiv.org/abs/2612.34363v2) | arXiv 2026 (v2 preprint) | **[problem]** 同一前缀转给不同权重的智能体时，接收端重算耗时，直接复制又可能答错。<br>**[gap]** [DroidSpeak](kv-cache-memory.md#权重不同的模型凭什么共享历史) 在接收端重算敏感层，发送端空闲算力未参与修复。<br>**[approach]** Handoff 的 CROSS 逐层在复用、发送端或接收端投影、重算间选路，再以整套方案相对重算的任务得分筛选。<br>**[evidence]** [§VI、Fig. 10](https://arxiv.org/pdf/2612.34363v2#page=8) 双机共 16×A100-80GB、BF16、100 Gb/s，数学与长文任务中 OLMo2-7B Base→Instruct 从发送端结束解码到接收端首字的 TTFT 比 DroidSpeak 低 80.7%。<br>**[takeaway]** [Fig. 12、§VIII](https://arxiv.org/pdf/2612.34363v2#page=9) 的 7 对模型 × 3 组测试相对重算最多损失 2.1 个得分点；只测层可对齐的同族模型，带宽突变还需重新规划。 |

#### Share workers across models, adapters or cold weights

##### 多模型和 LoRA 如何共用阶段资源？

**同题辨析** · LoRAServe 按 rank 成本放置，Symbiosis 拆客户端适配器，InfiniLoRA 将其单独扩容，CrossPool 池化其他组件。比较前明确每次调用跨边界的张量。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2025 | [Serving Heterogeneous LoRA Adapters in Distributed LLM Inference Systems (LoRAServe)](https://arxiv.org/abs/2511.22880) | arXiv 2025 (preprint) | **[problem]** 不同 rank 的 Adapter 流量热点移动时，按 Adapter 个数均分会制造局部排队。<br>**[gap]** 静态 S-LoRA 放置看不见 rank 带来的计算成本与流行度变化。<br>**[approach]** LoRAServe 估计 rank 开销，更新放置和路由，RDMA 缓补缺少的权重。<br>**[evidence]** [§V/Fig. 17](https://arxiv.org/html/2511.22880) 的 Azure A100 回放，SLA 下最高比 Toppings 多 20% 请求吞吐、比 S-LoRA 约 2×；把原 trace 五个 adapter 扩展为 50–200 个同 rank 合成身份。<br>**[takeaway]** 到达模式来自生产，而 adapter 基数是合成变量，不能当原样生产集群对照。 |
| 2025 | [Symbiosis: Multi-Adapter Inference and Fine-Tuning](https://doi.org/10.1145/3772052.3772230) | SoCC 2025 | **[problem]** 多个服务各自驻留一套冻结底座时，低并发的独立 Adapter 请求浪费权重显存且难合批。<br>**[gap]** 同一个 TP 副本里的 Adapter 缓存不让租户单独放置自己的计算和状态。<br>**[approach]** Symbiosis 将冻结底座与客户端 Adapter 分开执行，按层传激活并机会式合批。<br>**[evidence]** [作者稿 §4.5/Table 5](https://arxiv.org/html/2507.03220) 的 8×A100-80GB、Llama2-13B、32 个推理作业，机会式合批比无锁步多承载 20% 请求率；混合微调是另组实验。<br>**[takeaway]** 这是同系统调度消融，不是在线多 LoRA 对 vLLM 的 SLO 吞吐领先。 |
| 2026 | [CrossPool: Efficient Multi-LLM Serving for Cold MoE Models through KV-Cache and Weight Disaggregation](https://arxiv.org/abs/2606.24506) | arXiv 2026 (preprint) | **[problem]** 多个低频长上下文 MoE 共存时，每个模型预留峰值 KV 会挤掉可用上下文容量。<br>**[gap]** kvcached 弹性共享显存仍让权重与 KV 抢同一池，DP 也不会让单请求使用所有副本的 KV。<br>**[approach]** 独立汇集 FFN 权重和 KV，把 Attention 放在 KV 侧，以虚拟分页规划容量并跨层传激活。<br>**[evidence]** [§5.3/Fig. 7](https://arxiv.org/html/2606.24506) 的五张 A100-40GB、ShareGPT、每模型 0.8 RPS，DeepSeek-V2-Lite P99 TBT 比 kvcached 低 10.4×；LongAlign Fig. 6 的最大接纳率按容量估算。<br>**[takeaway]** 固定分区在同一短负载可有更低延迟，主要取舍是跨模型长上下文容量，不是内容级 KV 共享。 |
| 2026 | [InfiniLoRA: Disaggregated Multi-LoRA Serving for Large Language Models](https://arxiv.org/abs/2604.07173) | [SIGOPS ATC 2026](https://atc.sigops.org/2026/accepted.html) | **[problem]** 多租户 LoRA 的 Adapter 工作集与 KV 抢显存，缺页会把读取延迟暴露在 Decode 路径。<br>**[gap]** 同机 S-LoRA 必须在 KV 和 Adapter 池间分容量，单纯调整请求优先级不够。<br>**[approach]** 用共享 LoRA Server 独立扩容，GPU 发起通信并流水预取 Adapter。<br>**[evidence]** [§6.2/Fig. 10](https://arxiv.org/html/2604.07173) 相同 GPU 总预算、五个模型与相同主模型配置下，P95 TTFT≤0.25 s/均值 TPOT≤0.10 s 的请求率对 S-LoRA 平均 3.05×，原始吞吐只增 7.3%。<br>**[takeaway]** 不要把 SLO 下承载请求数当原始吞吐；部分 Mixtral 高负载时 TPOT 反而更高。 |

#### Separate encoders and modality-specific generation stages

##### 编码和生成分别需要多少副本与并发？

**同题辨析** · Cornserve 按组件配副本，ElasticMM 动态分资源，TriInfer 回放三种阶段组合。异构 Dynamo 还改变编码卡型：既要扫图像数与到达率，也要给出等成本对照。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [Cornserve: A Distributed Serving System for Any-to-Any Multimodal Models](https://doi.org/10.1145/3786335.3813209) | ACM CAIS 2026 ([Demo](https://github.com/cornserve-ai/cornserve)) | **[problem]** Any-to-Any 请求按模态走不同算子，整体复制时慢组件限制全部实例的吞吐。<br>**[gap]** HF Transformers 整模型实例不能为低速音频生成器单独扩副本。<br>**[approach]** Cornserve 将可共享的任务映射到独立执行器，按组件吞吐配副本并由 Sidecar 传中间状态。<br>**[evidence]** [作者稿 v2 §3 Fig. 3a](https://arxiv.org/pdf/2603.12118v2#page=4)：16×A100-80GB、ServeGen 中 20% 请求生成音频，Qwen2.5-Omni 7B 独立部署 15 个音频生成副本，吞吐为 Hugging Face 整体部署的 3.81×。<br>**[takeaway]** 看模态组合能否摊薄跨组件交接；[早稿](https://arxiv.org/abs/2512.14098v1)后续演变为 [Cornfigurator](https://arxiv.org/abs/2512.14098)，不能将规划器收益再叠加。 |
| 2025 | [ElasticMM: Efficient Multimodal LLMs Serving with Elastic Multimodal Parallelism](https://openreview.net/forum?id=Zd6VyjmN1S) | NeurIPS 2025 | **[problem]** 部分请求要跑高成本视觉编码，静态的纯文本与多模态实例分配会随流量变化失衡。<br>**[gap]** 固定 DistServe 切分不能把多余的设备转给某个短缺阶段。<br>**[approach]** ElasticMM 按模态分队列动态调资源，再独立调节编码、Prefill 与 Decode 的并行度，配合非阻塞编码和多模态 prefix cache。<br>**[evidence]** [§4.2/Fig. 6](https://arxiv.org/html/2507.10069) 的单机 8×A800-80GB、ShareGPT-4o 对 vLLM，Qwen2.5-VL、Llama3.2-Vision 达 SLO 的最大吞吐最高 4.5×、3.2×。<br>**[takeaway]** 实验只覆盖单机，收益并非阶段解耦的单项消融，也没有验证跨节点迁移。 |
| 2026 | [Symbiotic MLLM Serving: Dynamically Balancing Parallelism Across GPUs and Resources Within GPUs](https://doi.org/10.1109/ISCA66397.2026.00173) | ISCA 2026 | **[problem]** 混合高低分辨率请求时，编码器计算随图像尺寸变化而 Decode 更看显存与带宽。<br>**[gap]** 预先固定编码器 TP/DP 或 GPU 划分会错过同卡互补及跨卡扩展机会。<br>**[approach]** Resonator 用 Performance Atlas 按批选择编码器并行度，并在卡内切换 SM 分区或流共享。<br>**[evidence]** [§VI/Fig. 15](https://eprints.whiterose.ac.uk/id/eprint/247428/1/isca2026_resonator.pdf) 的 4×A100 Resonator 对 6×A100 EPD-Serve，Kimi-VL-16B 平均 TTFT 改善最高 2.31×；Fig. 13 另在 8×A100 比较动态与固定策略。<br>**[takeaway]** 不同卡数的 EPD 对照反映资源效率而非等预算机制消融；要看策略贡献优先读同平台图。 |
| 2026 | [TriInfer: Hybrid EPD Disaggregation for Efficient Multimodal Large Language Model Inference](https://openreview.net/forum?id=nNovi8fvGN) | [MLSys 2026](https://proceedings.mlsys.org/paper_files/paper/2026/hash/f068c65585985c25c17f221390774ec7-Abstract-Conference.html) · [HydraInfer 预印本（2025，arXiv:2505.12658v2）](https://arxiv.org/html/2505.12658v2) | **[problem]** 图像分辨率、输入与输出长度变化时，瓶颈会在编码、预填充和解码之间转移。<br>**[gap]** 三阶段共置会相互干扰，平分实例又会让一段排队、另一段闲置。<br>**[approach]** TriInfer 用历史请求和阶段吞吐估算实例配比，回放比较 EP+D、ED+P、E+P+D，实例内按阶段合批并用双 CUDA 流重叠视觉与语言计算。<br>**[evidence]** [正式稿图 9–10](https://proceedings.mlsys.org/paper_files/paper/2026/file/f068c65585985c25c17f221390774ec7-Paper-Conference.pdf#page=9) 在 4×8 H20、LLaVA-NeXT-7B 上，90% SLO 达标时的每卡请求率为 vLLM 0.11.0（eager）的 1.2–2.1×；在 TextCaps 上改为三阶段均分、再关闭阶段调度，goodput 依次为 3.9→2.6→2.2 req/s。<br>**[takeaway]** 两稿共享这组结果；第一步没固定实例配比，不能单独归因于阶段组合，第二步只测了均分下的调度收益。 |
| 2026 | [Workload-Dependent Latency Benefits of Heterogeneous E/PD Disaggregation in Dynamo for Multimodal Inference](https://arxiv.org/abs/2612.15515) | arXiv 2026 (v1 preprint) | **[problem]** 多图请求把视觉编码和 P/D 放在同一卡上，高负载下首字等待陡增。<br>**[gap]** 拆出编码可以分流，但轻载时跨设备交接 embedding 的开销可能超过收益。<br>**[approach]** Dynamo 将图像分批轮询给 Intel B60，以 NIXL RDMA Write 写入 H200 预留缓冲，让编码与其他请求的 prefill 重叠。<br>**[evidence]** Fig. 6a：Qwen3-VL-32B-Instruct-FP8、每请求 20 张图、一个 PD 实例，外加 1 或 4 个编码实例，轻载 TTFT 收益小甚至退化，4 个实例把排队拐点推得最远。<br>**[takeaway]** 这是增配设备后的容量曲线；要判断是否值得拆分，还需匹配成本并扫每请求图像数。 |

##### 如何表达多模态阶段图并传递中间结果？

**同题辨析** · Stage Graph、Walk Graph 与统一编排都要交付中间数据。核对循环次数、流式边背压与取消传播，技术报告和系统论文可能描述关联实现。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [vLLM-Omni: Fully Disaggregated Serving for Any-to-Any Multimodal Models](https://arxiv.org/abs/2602.02204) | arXiv 2026 (technical report) | **[problem]** 混合语音与图像生成需要 AR 和 DiT 互传中间数据，普通文本引擎不管理完整链。<br>**[gap]** 原始整模型执行不能给不同计算阶段独立的 batching 和设备份额。<br>**[approach]** 用 Stage Graph 编排各引擎，同机小消息走队列，大数据走共享内存，跨节点另做调度。<br>**[evidence]** [§4](https://arxiv.org/html/2602.02204) 的 80GB 加速器与 VBench 1024×1024 BAGEL，对原实现 T2I JCT 23.12→9.64 s，I2I 41.39→11.12 s。<br>**[takeaway]** 这些是早期模型端到端对照，不能归因到单一 Connector 或等同后续 Technical Report 的 nightly 数据。 |
| 2026 | [M*: A Modular, Extensible, Serving System for Multimodal Models](https://arxiv.org/abs/2606.12688) | [NeurIPS 2026 · Poster](https://neurips.cc/virtual/2026/poster/148420) | **[problem]** 组合模型有迭代路径与请求动态分支，固定单次流水难复用调度与流式传输。<br>**[gap]** 针对某个模型手写流水难覆盖相同运行时下的生成、理解与 rollout。<br>**[approach]** Walk Graph 用组件、流边与循环定义请求路径，运行时负责分片、batch 与张量传递。<br>**[evidence]** [§4.2](https://arxiv.org/html/2606.12688v2) 的 2×H200 Qwen3-Omni TTS 在 batch 16 时，吞吐是 vLLM-Omni 2.7×、SGLang-Omni 4.0×。<br>**[takeaway]** 不要把模型和 batch 不同的 BAGEL、TTS 和 V-JEPA2 三组结果合成一个加速比。 |
| 2026 | [vLLM-Omni Technical Report: A Unified Serving Runtime for Omni-Modality Generation](https://arxiv.org/abs/2610.09307) | arXiv 2026 | **[problem]** 音频、图片、视频和会话控制的运行期行为不同，仅把模型封装为矩形 stage 不会自动降低延迟。<br>**[gap]** 只看组件吞吐会漏掉编排、数据流与声码器排队。<br>**[approach]** 统一 Orchestrator 管进度和 admission，独立 Stage Replica 用 Connector 连流式中间输出。<br>**[evidence]** [§5.2/Table 5](https://arxiv.org/html/2610.09307) 单张 H200 的 Fixed-Len-2500/900、纯文本 C=32，Omni 与单 thinker vLLM 平均端到端均 13.7 s，TTFT 却为 860 vs 562 ms。<br>**[takeaway]** 这是有价值的负例，报告未拆清 orchestrator 贡献，不能从音频收益推纯文本必然加速。 |

#### Map speculative or diffusion work onto stages

##### 如何把投机或扩散的工作放到不同阶段？

**同题辨析** · Sangam 将大 prefill 的开销带入后续调度，SwiftSpec 拆分树生成与验证。两者都需记录跨阶段在途状态，但完成单位和同步频率不同。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [Sangam: Efficiently Serving Diffusion LLMs with the AR Stack](https://arxiv.org/abs/2607.04206) | arXiv 2026 (preprint) | **[problem]** 全双向 dLLM 的重 Prefill 可能在每个 block 边界重现，不能借 AR 的 chunked prefill 消除干扰。<br>**[gap]** 优先接纳 Prefill 容易阻塞 Decode；固定 P:D 比例会在负载变化时挤一个池。<br>**[approach]** Sangam 把大 Prefill 的超支记入后续迭代，配合 block 边界重路由和受控阶段混用。<br>**[evidence]** [§6/Fig. 7](https://arxiv.org/html/2607.04206) 的 8×H100、LLaDA-8B ShareGPT 7.5 QPS，P99 E2E 比重实现的 dLLM-Serve 低 19%、比条件式分离低 44%。<br>**[takeaway]** 对 Prefill 占比高的 arXiv 长度负载并非总赢；不能用 AR 的 TTFT/ITL 解释这组 E2E。 |
| 2026 | [SwiftSpec: Disaggregated Speculative Decoding and Fused Kernels for Low-Latency LLM Inference](https://doi.org/10.1145/3779212.3790246) | ASPLOS 2026 | **[problem]** 低 batch 自回归推理若串行做 draft 与 verify，后者的空闲会抬高每 token 延迟。<br>**[gap]** 即便已有树状投机，串行生成 draft 树仍占验收的关键路径。<br>**[approach]** SwiftSpec 把树生成与验证分离，异步并行、同步 KV，并用任务定制的低延迟融合算子。<br>**[evidence]** [§5.2/Fig. 7](https://arxiv.org/html/2506.11309) 单机 8×H800 下五模型平均 Decode 速度为同系统串行树基线 1.75×；SGLang 的 2.23× 均值混入三个未用 EAGLE 的 AR 对照。<br>**[takeaway]** 解释收益优先使用匹配 draft 的系统内消融，勿由这一低 batch 结果推出多租户吞吐。 |

<a name="kv-transfer--communication-27"></a>

<a name="kv-transfer--communication-28"></a>

### KV Transfer & Communication (32)

先问要搬什么、谁等这次搬运、搬完何时可消费。远端 KV 命中可能比重算慢；collective microbench 的降幅也不等于请求快了同样多。

**AscendStore 主线变更（另于上方源码快照）：** [vLLM-Ascend #23060](https://github.com/vllm-project/vllm-ascend/pull/23060) 在 [60995df](https://github.com/vllm-project/vllm-ascend/commit/60995dfd3bdb40f0ddf9d479a0bdf448afefd908) 合入 layerwise MemCache 可选 scheduler lookup：同一步合批查询 public key 并获取 read lease，worker 复用地址、补查其他 key，所有 worker 完成后才释放 lease。默认仍为 worker lookup，需 `mp`、兼容 SDK 与同步时钟；五分钟租约过期只告警，worker 仍会提交复制；过期地址不能当成有效数据或完成信号。PR 作者的 A5/CANN 9.3.0 nightly、双机 16×A5、PP2/PCP8/TP1 的 GLM-5.3 128K 输入、1 token 输出、C24 Prefill 中，两个同为 24/24 DRAM 命中的配置给出平均 TTFT 8.688→8.231 s；HBM 对照共享同一前缀，不是匹配比较，也不是 910B2 或已发布版本的证据。

#### P/D 交接、前缀恢复与迁移

先区分 D 的一次性接收、P 的历史前缀恢复和故障迁移，再判断是减少传输量、重排阶段、换存储入口还是用重算省字节。

##### 怎样缩短交接、迁移与前缀恢复的暴露等待？

**同题辨析** · SplitZip 减字节，Nuska 排传输优先级，MemServe 减重复生产，DualPath 借其他链路，Rivus 按层安排主机回填并控制对前向的干扰。先固定需传字节，再逐项放开缓存、编码与选路。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [Rivus: Out of HBM? Serving Infinite Remote CPU KV Cache at Local GPU Speed](https://arxiv.org/abs/2612.40458v1) | arXiv 2026 (preprint) | **[problem]** 分散的主机 KV 页需要在预填充用到对应层前送达，回填本身还会争用前向计算资源。<br>**[gap]** 空闲设备的峰值拷贝带宽无法反映与前向和集合通信并发时的干扰。<br>**[approach]** Rivus 在主机侧合并碎片、按层异步搬运，利用计算可覆盖的窗口分配带宽，昇腾路径用 URMA 提交传输。<br>**[evidence]** [图 16](https://arxiv.org/pdf/2612.40458v1#page=13) 单节点 8×Ascend 950DT、Qwen3-235B-A22B BF16 TP8、聚合 Agent 服务，输入 94K tok/s 时相对 SGLang HiCache 的 NPU 辅助路径，平均 TTFT 从 1.23 降至 0.94 s。<br>**[takeaway]** 这一点全部命中本机主存，只检验设备干扰与回填路径。跨节点读取须另查[图 9](https://arxiv.org/pdf/2612.40458v1#page=9)的分离部署。 |
| 2026 | [SplitZip: Ultra Fast Lossless KV Compression for Disaggregated LLM Serving](https://arxiv.org/abs/2605.01708) | NeurIPS 2026 ([official program](https://neurips.cc/virtual/2026/poster/148973); author manuscript) | **[problem]** 低带宽 P/D 链路上长输入的 BF16 KV 可能主导交接，改成 FP8 又改变数值。<br>**[gap]** 通用无损编码虽能缩小体积，但编码开销可能吃掉通信收益。<br>**[approach]** 用预校准的 16 个 BF16 指数做定长 4-bit 编码，把尾部指数和值的位置无损放进 escape 流。<br>**[evidence]** §4.2 Fig. 2 的 SGLang/Mooncake、batch 1 与 512–128K 输入扫长中，比原 BF16 路径最高 1.30× TTFT 加速；Table 2 的 H200 codec 压缩/解压为 613.3/2181.8 GB/s。<br>**[takeaway]** 公开的是 [codec](https://github.com/Intelligent-Microsystems-Lab/SplitZip)，迁移到快链路需重新比较编码、搬运和解码中最慢的一段。 |
| 2026 | [Stage-Aware Communication Scheduling for Disaggregated LLM Serving (Nuska)](https://arxiv.org/abs/2603.17456) | arXiv 2026 (preprint) | **[problem]** 远端 KV 取回、MoE collectives、P→D 传输共用链路时，前序排队能让请求错过首 token 截止时间。<br>**[gap]** 按流大小或 coflow 统一排序不认识阶段依赖，而精算所有请求 slack 很难。<br>**[approach]** Nuska 以逆多级优先队列延后不急的流并随执行进度提升其优先级，另限制过载请求。<br>**[evidence]** §6.2 Fig. 10 的 8 节点/32×RTX3090 测试床（16 卡用于 Prefill）、Mixtral 8×7B 上，两条 Qwen trace 的平均 TTFT 分别降 20.7% 和 32.3%；最高 2.4× SLO 达标率来自 §6.3 模拟。<br>**[takeaway]** 实机的 TTFT 降幅不等同于模拟的大规模达标率倍数。 |
| 2024 | [MemServe: Context Caching for Disaggregated LLM Serving with Elastic Memory Pool](https://arxiv.org/abs/2406.17565) | arXiv 2024 (preprint) | **[problem]** P/D 拆分后同一会话的可复用前缀分散在不同 Worker，最长本地匹配并不保证最快。<br>**[gap]** 仅本地缓存无法知道远端可补的前缀，整段拉取也可能输给重算。<br>**[approach]** MemPool 提供统一块接口和按请求聚合传输，全局 radix 目录定位副本并由算子成本模型判断是否取回。<br>**[evidence]** [§8.3 Fig. 8](https://arxiv.org/pdf/2406.17565) 在单机 8×H800、Llama2-13B TP2 的 ShareGPT 测试中，1P2D+缓存对 1P2D 的平均和 P99 TTFT 分别下降 58% 和 45%。<br>**[takeaway]** 原型 HBM 用 NCCL P2P、DRAM 用 socket，未验证跨机 RDMA 扩展性。 |
| 2026 | [Efficient KV Cache Migration for Geo-Distributed LLM Inference in Collaborative Edge Computing](https://doi.org/10.1109/2575-8411.2026.00033) | ICDCS 2026 | **[problem]** 异构边缘节点迁移时 WAN 带宽紧、接收 GPU 算力不齐，直接拷完 KV 可能太慢。<br>**[gap]** 只传 KV 或只传激活重算都固定了带宽与算力分摊，难适应目标差异。<br>**[approach]** EdgeFlow 联合决定分层拷 KV 或发送激活重建，并做多目的节点的近似分配。<br>**[evidence]** [作者稿](https://arxiv.org/html/2610.22172) §V-B Fig. 7 在 RTX/A6000 异构测试床上，Llama3.1-70B、512 token、平均 500 Mbps 下迁移时间比全传 KV 低 40%、比纯重建低 18%。<br>**[takeaway]** 论文测的是迁移控制情景，不是正常 P/D 理想网络的稳态吞吐。 |
| 2026 | [DualPath: Accelerating Agentic LLM Inference by Harvesting Disaggregated KV-Cache Storage I/O](https://doi.org/10.1145/3789240.3829159) | SIGCOMM 2026 | **[problem]** 多轮 Agent 的 Prefill storage NIC 被前缀读取打满，Decode 却很少使用自身 storage NIC。<br>**[gap]** 直接 Storage→P 只用到半边存储入口，扩 Prefill 会打破计算资源平衡。<br>**[approach]** 加一条 Storage→D→P 路径，经独立计算网 RDMA 中继，由全局调度平衡两路。<br>**[evidence]** [作者稿 §7 Fig. 10](https://arxiv.org/html/2602.21548v2)：每节点 8×Hopper、独立 3FS 网络、生产 Agent RL 轨迹，TTFT ≤ 4 s 且 TPOT ≤ 50 ms 时，相对内部 Basic 的在线到达容量在 DS 27B（1P1D）和 660B（2P4D）为 1.67× 和 2.25×，平均 1.96×。<br>**[takeaway]** 关键假设是存储与计算网络隔离且 D 有闲置入口，不是让 decode 直接消费冷远端 KV。 |
| 2026 | [When the KV Cache Is Slower Than the GPU: Scaling Remote KV Tiers for Context-Parallel Prefill](https://arxiv.org/abs/2610.21500) | arXiv 2026 (technical report) | **[problem]** PCP8 远端前缀命中若慢于重算，命中越多反而越容易堵塞 Prefill。<br>**[gap]** LMCache 单实例、rank-0 集中读取与同步等待放大了每次命中的固定成本。<br>**[approach]** 将 MLA KV 按 PCP rank 分片，给各 rank 独立 Valkey 实例，并采用异步读取和完成状态修复。<br>**[evidence]** §6.1、6.3 的 8×B300/GLM-5.3 FP8 中 16K 单次远端命中 0.88 s 对重算 0.31 s，生产 trace 回放的重命中 P99 从 83.32 s 降到 0.67 s。<br>**[takeaway]** 按可重算时间而非只按链路峰值判断远端层是否划算，组合改善不全归因于分片。 |
| 2026 | [Full-Pipeline Inference Optimization for MiMo-V2.5 Series: Pushing Hybrid SWA Efficiency to the Limit](https://arxiv.org/abs/2607.13095) | arXiv 2026 (preprint) | **[problem]** Hybrid SWA+全注意力模型的前缀跨实例恢复，不能用全局命中率替代窗口尾部是否有效。<br>**[gap]** 通用前缀树无法单独表达 SWA 尾部仍有效，按缓存亲和性路由也会堆积热门实例。<br>**[approach]** MiMo 用双池和 SWA 感知前缀树、逐层预取与 RDMA GCache，把局部性和负载一起纳入路由。<br>**[evidence]** §3.1 Fig. 4 明示 full/SWA 有效状态分离，§3.2–4 给出生产设计与观测，未公开匹配条件的独立云端基线。<br>**[takeaway]** 严格 O(W) 针对 SWA 层，不是全部 KV，也不等于 GCache 端到端可公开复现。 |

#### 远端显存与活跃 KV 访问

Decode 读活跃历史需要在当前注意力步骤前到达，和多轮间搬出冷状态不是同一个成本模型。

##### 远端显存能否支撑活跃历史的逐步读取？

**同题辨析** · DistAttention 把查询送往历史，Aqua 移动状态，XM-Sparse 只拉必要页。以每步跨设备的查询、结果及历史总字节比较，另计远端排队。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2024 | [Infinite-LLM: Efficient LLM Service for Long Context with DistAttention and Distributed KVCache](https://arxiv.org/abs/2401.02669) | arXiv 2024 (preprint) | **[problem]** 短请求与极长请求混跑时，固定大小实例可能让长请求无法装入，同时其他实例仍有空闲显存。<br>**[gap]** 扩大整个模型的并行宽度会拖慢短请求，直接轮转 KV 又会跨节点搬运大状态。<br>**[approach]** DistAttention 将查询发往 KV 所在处并归并局部结果，配合池化调度与按步限量搬迁。<br>**[evidence]** §7 Fig. 9–10 的 32×A100-80GB 上，相对 vLLM-multi 可容纳 2–19× 上下文长度，动态长度测试相对 vLLM 吞吐约 1.35–1.73×。<br>**[takeaway]** 这是让注意力靠近远端状态，不是 P 到 D 的一次性整块交接。 |
| 2025 | [Aqua: Network-Accelerated Memory Offloading for LLMs in Scale-Up GPU Domains](https://doi.org/10.1145/3676641.3715983) | ASPLOS 2025 | **[problem]** 本地 HBM 耗尽后，CPU DRAM 恢复冷前缀或反复加载活跃 KV 会拖慢生成。<br>**[gap]** CPU 卸载受到 PCIe 带宽限制，相邻 GPU 的空闲显存却无法被独立实例直接使用。<br>**[approach]** Aqua-lib 通过机内 GPU fabric 搬运状态，Aqua-placer 将有余量的实例配给缺内存的工作负载。<br>**[evidence]** [作者稿](https://arxiv.org/html/2407.21255) Fig. 9 中，FlexGen 在单 GPU 上跑 OPT-30B、8192-token 输入时相对 DRAM swap 约 4× generation throughput。<br>**[takeaway]** 这里是内存受限的离线配置，出借方的 HBM 带宽争用仍须计入在线 SLO。 |
| 2026 | [MIDAS: A Dynamic Cross-GPU KV Cache Offloading Framework for LLM on GPU Cluster Systems](https://doi.org/10.1109/ICASSP55912.2026.11461518) | ICASSP 2026 | **[full-text pending]** [ICASSP 议程](https://www.cmsworkshops.com/ICASSP2026/view_paper.php?PaperNum=15035)确认文章与作者，题名指向跨 GPU KV 卸载；IEEE 全文及作者开放稿未取得，暂不转述硬件、撤回协议或吞吐结果。<br>**待核问题** 借出显存的一方重新需要空间时如何归还？远端读取、迁移和恢复对两侧尾延迟有什么影响？ |
| 2026 | [XM-Sparse: High-Throughput Sparse-Attention LLM Serving over Scale-up Memory Pools](https://arxiv.org/abs/2611.22280) | arXiv 2026 (preprint) | **[problem]** 稀疏解码虽然只读 Top-K，但完整历史仍需保存，热 KV 与 K-index 还会挤占 HBM。<br>**[gap]** PCIe 卸载的搬运开销和常驻索引使更大的外部池也难转化成批容量。<br>**[approach]** 融合缺页拉取、解量化和注意力，以 GPU 生成 DMA 描述符来预取可预测的 K-index，并让关键流量先行。<br>**[evidence]** §5 Fig. 9–10 的 SGLang/X-Mem VM 在 GLM-5.3 128K 将 1437.9 提到 1849.3 tok/s/GPU，批量也从 109 增至 209/GPU。<br>**[takeaway]** 比较同一模拟池才接近隔离系统设计，不能把对 PCIe HiSparse 的峰值倍率说成真实池化硬件收益。 |
| 2026 | [SYMPHONY: Enabling Compute-Memory Disaggregation in LLM Serving Systems](https://www.usenix.org/conference/nsdi26/presentation/agarwal) | NSDI 2026 | **[problem]** 多轮交互等待下一轮时，驻留 KV 浪费显存；等新请求到齐再恢复又会增加延迟。<br>**[gap]** 常规 host offload 缺少提前信号，对会话换实例和未命中情况也不够灵活。<br>**[approach]** 用 advisory request 触发恢复，按层和请求优先级控制预取、内存协同与迁移。<br>**[evidence]** §4.2 Fig. 11 的 Llama-3.1-8B/ShareGPT closed-loop 上，SYMPHONY 256 用户的平均 TPOT 20.5 ms 对 vLLM 64 用户的 18.5 ms。<br>**[takeaway]** 这是不同负载点的容量比较，不是 4× 同负载加速；提示质量和客户端集成都影响收益。 |
| 2026 | [UnifiedKV: Cross-Phase KV Pooling for Disaggregated Sparse LLM Serving](https://arxiv.org/abs/2612.15197v1) | arXiv 2026 (preprint) | **[problem]** P/D 分开的稀疏 MLA 服务中，D 装不下完整历史而 P 留有 HBM，读回很少但每步都必须等。<br>**[gap]** 远端按页回填会搬未选 token，MLA TP 每个 rank 单独拉同一 latent KV 还会放大 P 的出口流量。<br>**[approach]** 将冷页留在 P 的 HBM，D 同时用 token buffer 和热页；本地与远端 KV 分开计算 partial attention，经 NVLink Switch multicast 拉齐共享 miss，再按 softmax 统计量合并。<br>**[evidence]** [§6.1](https://arxiv.org/pdf/2612.15197v1#page=8) 的 32×H20-3e 2P2D 研究中，[Fig. 13](https://arxiv.org/pdf/2612.15197v1#page=10) 显示热页配比 12%→40% 时 miss 从 6.0% 降到 1.2%，最大解码并发却从 23.6 降到 13.6。<br>**[takeaway]** 远端 HBM 复用是每步读，不是单次 P/D 交接；先固定页和 token buffer 配额区分读路径与容量，不能把 NVLink multicast 的结果外推为普通 RDMA/PCIe。 |

#### 传输原语、网卡与 PCIe 容量

带宽涨幅只有在实际被优化的链路进入关键路径时才可能转化为 TTFT 或吞吐。

##### 传输原语、网卡还是 PCIe 先饱和？

**同题辨析** · fabric-lib 减通知，UCCL-Tran 改控制路径，TurboBus 借邻居 PCIe，CoordFlow 在共享链路上错开冲突传输；Unison 则在共享链路饱和后给新副本让出带宽。先定位瓶颈，再比较存量请求和排队请求的联合达标。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [CoordFlow: Taming PCIe Contention Collapse via Time-Shared Link Scheduling for LLM Serving](https://arxiv.org/abs/2612.33453v1) | arXiv 2026 (preprint) | **[problem]** 同机 PCIe 上专家换入和卡间通信同时运行，争用同一路径会使总带宽下降。<br>**[gap]** 只限制单类流量不能避免跨流冲突，大块后台拷贝还会拖住后到的集合操作。<br>**[approach]** CoordFlow 按拓扑预排无冲突轮次，在线将传输分块，让实时通信在块边界抢占后台链路。<br>**[evidence]** [§7.4 图 19](https://arxiv.org/pdf/2612.33453v1#page=11) 四张 RTX 6000 Ada 的 NODE 拓扑、专家卸载消融，加入 PCIe 分时后批延迟降 5%–23%，再加优先级抢占进一步降 4%–16%。<br>**[takeaway]** 两段改善的分母不同。这里没有反向 dispatch–combine 交换，评估额外流水要换到存在双向流量的场景。 |
| 2026 | [fabric-lib: RDMA Point-to-Point Communication for LLM Systems](https://proceedings.mlsys.org/paper_files/paper/2026/hash/dea9b4b6f55ae611c54065d6fc750755-Abstract-Conference.html) | MLSys 2026 | **[problem]** 跨云提供商的推理要在不同 RDMA NIC 上完成任意 P/D 配对，不能绑定固定 collective group。<br>**[gap]** ConnectX 的 RC 与 EFA 的 SRD 完成顺序不同，依赖有序传输或特定 NIC 的组件难复用。<br>**[approach]** fabric-lib 用 WriteImm 加 ImmCounter 聚合无序完成，统一两侧 P2P 接口并汇聚多 NIC。<br>**[evidence]** §7 Table 3 的 H200 TP4、Qwen3-235B 和每 GPU 2×200 Gb/s EFA 中，逐层搬运在测试长度下被 Prefill 隐藏，对比同机非拆分剩余 TTFT 差主要来自末 token 多一次 decode。<br>**[takeaway]** 完整判断需区分传输完成通知与接收侧可消费，且不把该重叠结果当作任意跨云链路保证。 |
| 2025 | [Enabling Efficient GPU Communication over Multiple NICs with FuseLink](https://www.usenix.org/conference/osdi25/presentation/ren) | OSDI 2025 | **[problem]** P/D KV 流量和请求到达不均，部分 GPU-NIC 对拥堵而同机接口闲置。<br>**[gap]** NCCL PXN 选路静态，不能在接收侧同样灵活绕到空闲 NIC。<br>**[approach]** 按端口负载动态借用 NIC，以 GPU 中继串联 NVLink 和 RDMA，并由接收侧发 credit。<br>**[evidence]** §6.2 Table 4 在每节点 8×Hopper、8×400 Gb/s ConnectX-7 的实验中，4 NIC binding 情形对照 P50/P99 TTFT 174.46/297.49 ms 降为 122.61/259.73 ms。<br>**[takeaway]** 这是重分配网卡容量对请求路径的收益，不是裸单流带宽或所有拓扑的升幅。 |
| 2026 | [UCCL-Tran: An Extensible Software Transport Layer for GPU Networking](https://www.usenix.org/conference/osdi26/presentation/zhou-yang) | OSDI 2026 | **[problem]** 跨节点 collective 的单路径流可能相撞，而 NIC 固化传输控制难快速迭代。<br>**[gap]** 常规 RC 单流的路径决策和拥塞处理很难按应用加入 multipath。<br>**[approach]** 保留 NIC 数据搬运，把传输控制、路径选择与恢复逻辑移到主机 CPU。<br>**[evidence]** §1、§6 的 ConnectX-7 collective 实验相对既有 NIC 传输最高 4.5× 吞吐，论文同时测量 host CPU 开销。<br>**[takeaway]** 这是扩展传输层的通用证据，不是 vLLM P/D goodput 或任意网络拓扑的收益。 |
| 2026 | [TurboBus: Pooling PCIe Bandwidth for LLM Workloads via Scale-Up Fabrics](https://doi.org/10.1145/3789240.3829130) | SIGCOMM 2026 | **[problem]** 宿主与 GPU 间溢出的 KV 或冷启动权重要穿同一条 PCIe，而相邻 GPU 的 PCIe 仍空闲。<br>**[gap]** 原生 CPU↔GPU 数据路径绑定单设备链路，直接同时复制会引入干扰。<br>**[approach]** 通过 NVLink 将数据流经邻居 GPU 和空闲 PCIe，分块流水并按传输大小分摊带宽。<br>**[evidence]** [作者 PDF](https://www.cse.ust.hk/~kaichen/papers/turbobus-sigcomm26.pdf) Fig. 10 的 FlexGen batch 32、512 入/32 出、90% KV offload 配置，相对 vanilla 的异质共置案例最高 1.6× decode 吞吐。<br>**[takeaway]** 不是远端存储网络提速；邻居忙、无可借的 PCIe 或 NVLink 不够快时收益会缩小。 |
| 2026 | [Deploying RDMA for Large-Scale Inference and Training Workloads (ByteExpress)](https://arxiv.org/abs/2610.12815) | arXiv 2026 (ByteDance production report; preprint) | **[problem]** 推荐推理的参数服务器在高并发时被 TCP 拷贝、连接资源与参数请求尾延迟拖慢。<br>**[gap]** 将 TCP 直接换成 RDMA 不会解决跨层 buffer ownership、发送窗口与 RPC 重试。<br>**[approach]** ByteExpress 将注册内存所有权、零拷贝、QP 复用、接收信用与应用层恢复组合。<br>**[evidence]** §8.1 Fig. 16 在今日头条 300 PS、124 ranker、25 Gb/s CX5 同负载下，参数 Fetch mean/P99 从 12.6/63.1 降至 8.1/35.5 ms。<br>**[takeaway]** 这是推荐参数面测量，不能写成 LLM 在线延迟或 P/D KV 成绩。 |
| 2026 | [Unison: SLO-Driven Bandwidth Scheduling for Elastic LLM Serving](https://arxiv.org/abs/2612.16457) | arXiv 2026 (v1 preprint) | **[problem]** 弹性扩容时，新副本的权重拉取与在线推理争抢计算网络。<br>**[gap]** 一味优先在线流量会拖慢新副本上线，排队请求反而错过首字期限。<br>**[approach]** 按积压、剩余 SLO 时间和搬运进度动态分配带宽，在现有实例服务率与扩容完成时刻之间取舍。<br>**[evidence]** Table 2：六台单卡 Quadro RTX 4000、Llama-3.2-3B、P/D 分离、每源限速 10 Gbps，相对严格优先，TPOT 达标率 100%→98.55%，联合达标率却从 84.22% 升至 93.70%。<br>**[takeaway]** 收益依赖持续争用；先测真实限速窗口和上线提前量，不能外推至空闲的 200 Gbps 网卡。 |

#### Collective、算子重叠与网络聚合

区分减少消息、避免额外 barrier、把通信藏进计算以及将归约下沉到交换设备；逐层微秒和服务 SLO 分开读。

##### 集合通信怎样传达就绪并缩短同步？

**同题辨析** · 分层归约改路径，flash-comm 在块上表达就绪，MSCCL++ 提供可编程原语，Meta HCCL 可预先下发并等设备信号。分别测试小消息启动、大消息饱和和跨 rank 一致性。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [HCCL: Collective Communication for Meta Training and Inference Accelerators](https://sc26.supercomputing.org/proceedings/papers/paper_pages/pap493.html) | SC26 · adjacent | **[problem]** 小消息集合通信等计算结束后才下发时，调度开销容易暴露在推理关键路径上。<br>**[gap]** 仅统计通信流整个事件区间会把等待生产者的时间也算成传输。<br>**[approach]** Meta 在 MTIA 300 上预编译通信依赖，由设备端计算核发信号触发已就绪的通信工作。<br>**[evidence]** [作者稿 v1 §V-F 图 14–15](https://arxiv.org/pdf/2608.00358v1#page=9) 对比 eager 与设备触发，AllToAllvDynamic 示例在通信流显示 123 µs，沿计算流可见 31 µs，其余主要在等就绪。<br>**[takeaway]** 两段时间来自同一条轨迹，不能相除当加速比。可迁移的是跨流计时方法，Meta 的 HCCL 与昇腾同名通信库是不同实现。 |
| 2026 | [Understanding and Improving Communication Performance in Multi-node LLM Inference](https://doi.org/10.1145/3786335.3813165) | CAIS 2026 | **[problem]** 多节点 TP decode 即使算力还有余量，小消息 AllReduce 也可能抵消横向扩卡。<br>**[gap]** NCCL 的现有协议在被测小消息与节点层级下不是最小延迟路径。<br>**[approach]** NVRAR 用 NVSHMEM 实现分层 recursive doubling，并与 TP/PP 选型及通信体积分析配合。<br>**[evidence]** [正式作者稿](https://arxiv.org/html/2511.09557v4) §5.2.1 Fig. 7 对 Perlmutter A100 上 Llama3.1-405B 的 YALIS decode-heavy 批次，相比 NCCL 的 TP 延迟改善 1.17–1.72×；vLLM 另测 70B。<br>**[takeaway]** 不能把 405B 的 YALIS 峰值归到 vLLM 或等价为线上 SLO 收益。 |
| 2026 | [Every Microsecond Matters: Achieving Near Speed-of-Light Latency in GPU Collectives](https://arxiv.org/abs/2607.16100) | arXiv 2026 (preprint) | **[problem]** 长上下文 TP decode 的每层小 AllReduce 往往由固定协议延迟而非链路峰值决定。<br>**[gap]** 旧 NCCL kernel 的同步和通用路径离规模域的可达下限仍有差距。<br>**[approach]** 使用对称内存、NVLS 多播及轻量 LLBuffer 机制，按规模和消息大小选择 device-side one/two-shot。<br>**[evidence]** §VIII-A Fig. 13 在 GB200 NVL72、vLLM batch 8、100–200K 输入和 16K 输出，相对 NCCL legacy 的最优配置 ITL 在 TP4/TP8 分别降 7–13% / 9–11%。<br>**[takeaway]** 实验有特定互联与注册条件，不能由此推断任意集群或默认运行时都获益。 |
| 2026 | [SiFAR: Synchronization-Free All-Reduce for Low-Latency LLM Inference](https://arxiv.org/abs/2607.08973) | arXiv 2026 (preprint) | **[problem]** 小 batch TP decode 中，多次 AllReduce 的跨 rank 等待把尾部同步成本写进每步。<br>**[gap]** 普通 one-/two-shot 要在操作前后维持共享缓冲区依赖。<br>**[approach]** 双缓冲拆掉退出等待，交换机内冗余拉取配合推测式归约和校验重试处理入口等待。<br>**[evidence]** §6 Fig. 21 在 8×H200 TP8、batch 1 的自研 Megakernel 对照中，Llama-3.1-8B 的 P50 TPOT 为基线的 81.4%，Qwen3.5-397B-17B 为 86.3%。<br>**[takeaway]** 对照不是裸 vLLM，优先看去同步在已有融合引擎上还能省多少。 |
| 2026 | [flash-comm: Self-Synchronizing Collective Communication for LLM Decoding](https://arxiv.org/abs/2611.06634) | arXiv 2026 (Nov 4 preprint) | **[problem]** TP decode 的小消息 collective 中，独立的全组同步可占掉多次关键路径。<br>**[gap]** 即便传输已经是 reduce-scatter 加 all-gather，先后两道 barrier 仍强制等待。<br>**[approach]** 将就绪证据嵌入各数据块，配合确定归约顺序和 graph-safe 缓冲轮转。<br>**[evidence]** §5 在 8×B300、DeepSeek-V4-Flash-0731、并发至少 16 下相对 SGLang Custom AR v2 TPOT 降 1.7–6.8%，同设备 AllReduce sweep 中位 −28.8%。<br>**[takeaway]** 单核降幅不能当端到端收益；原对照归约只占 decode 11.4%。 |
| 2026 | [MSCCL++: Rethinking GPU Communication Abstractions for AI Inference](https://www.microsoft.com/en-us/research/publication/msccl-rethinking-gpu-communication-abstractions-for-ai-inference/) | ASPLOS 2026 | **[problem]** 异构 GPU 平台的推理 collective 需要高性能，又不能每换设备就重写整套算法。<br>**[gap]** 低层 send/recv 太窄，而封装过高的统一接口又隐藏 DMA、多播等原语。<br>**[approach]** 以 channel、put 和 signal 等抽象保留关键硬件能力，再用 DSL 拼装 collective。<br>**[evidence]** [会议稿 PDF](https://utadvnetworks.github.io/papers/MSCCL%2B%2B.pdf) §7.3 Fig. 12 的两台 H100、TP16 SGLang DeepSeek-V3 decode 吞吐平均为默认对照的 1.31×。<br>**[takeaway]** 区分论文的引擎集成、生产采用与现代基线，不能把单节点 H100/MI300X microbench 直接外推到线上。 |

##### 能否通过融合、改序或网络聚合隐藏通信？

**同题辨析** · TokenWeave 交错批次，MixServe 联合 TP 与 EP，Turbo 下沉部分计算。报告减少的暴露时间以及占用通信资源后其他流量的代价。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [TokenWeave: Efficient Compute-Communication Overlap for Distributed LLM Inference](https://proceedings.mlsys.org/paper_files/paper/2026/hash/73ba81c7b25134a559c8a9c39ec1a4c3-Abstract-Conference.html) | MLSys 2026 | **[problem]** TP 的 AllReduce 与随后 RMSNorm 会让计算拆批后仍卡在 HBM 读写和 SM 竞争。<br>**[gap]** 只开通信 stream 或只用 Multimem，不能隐藏仍然串行的归一化。<br>**[approach]** 将 TP batch 拆分交错执行，以 Multimem 融合 AllReduce、残差和 RMSNorm，限制通信核 SM 数。<br>**[evidence]** Table 1 在 8×H100 DGX 融合核比拆开最高 1.39×，Fig. 11 另测多个模型在 ShareGPT、arXiv 和固定长度形状的整体 tok/s。<br>**[takeaway]** 区分单核的收益与拆批端到端收益，且需要足够独立工作来填满重叠窗口。 |
| 2026 | [MixServe: An Automatic Distributed Serving System for MoE Models with Hybrid Parallelism Based on Fused Communication Algorithm](https://doi.org/10.1109/2575-8411.2026.00076) | ICDCS 2026 | **[problem]** 跨节点 MoE 的高宽度 TP 会跨慢链路归约，而高 EP 也可能带来负载与通信不均。<br>**[gap]** 固定并行组合和串行 AR/A2A 无法同时适配硬件层级和负载。<br>**[approach]** 成本模型择取混合 TP–EP，拆分 AG/RS 并与跨节点 dispatch/combine 异步重叠。<br>**[evidence]** [作者稿](https://arxiv.org/html/2601.08800) §IV-C Fig. 11 的 Ascend 910B Qwen3 在平衡 DP/EP 的配置为 383.14 ms TTFT、150.08 tok/s，H20 的最佳配比不同；Fig. 12 另测 910B 上 DeepSeek-R1 的同步/异步消融。<br>**[takeaway]** 在 NPU 已有作者实验，但不能把最优配比或结果直接移植到另一拓扑。 |
| 2025 | [Mercury: Unlocking Multi-GPU Operator Optimization for LLMs via Remote Memory Scheduling](https://doi.org/10.1145/3731569.3764798) | SOSP 2025 | **[problem]** 多节点注意力和 GEMM 的最优访问顺序随远端数据布局和链路层级变化。<br>**[gap]** 先切算子再以固定通信模板拼接，会漏掉访问错峰和多层重叠机会。<br>**[approach]** 以 CommIR 的 shard、replicate 和 shift 表示数据布局与访问调度，并编译成通信和本地计算内核。<br>**[evidence]** [作者 PDF](https://storage.googleapis.com/yuke_profile/sosp25ae-paper4.pdf) §6 Fig. 9 在 H100、batch 16 的 MHA 算子测试最高约 4×，比对包括 USP 与 Ulysses。<br>**[takeaway]** 评价单位是多 GPU 算子而非在线请求，优先借鉴跨拓扑的编译抽象。 |
| 2026 | [Turbo: Efficiently Serving Long-Context Large Language Models with In-Network Aggregation](https://doi.org/10.1145/3789240.3829140) | SIGCOMM 2026 | **[problem]** 跨机 CP 的长上下文 decode 若传原始 KV，带宽和汇聚端 incast 会抬高 TPOT。<br>**[gap]** 只传查询和局部结果虽能缩字节，但仍要在 GPU 或网络端串行接收、归并分片结果。<br>**[approach]** Turbo 将查询广播和 softmax 感知的分段聚合下沉到可编程交换机，结合负载感知聚合树。<br>**[evidence]** [正式稿](https://www.comp.nus.edu.sg/~lijl/papers/turbo_sigcomm26.pdf) §6.1 Fig. 9 的四节点 8×RTX3090、Tofino2、Llama-2-7B/ShareGPT，相对 Pass-KV ring 的 TPOT 最高降低 37%。<br>**[takeaway]** 大规模结果另为 NS-3 模拟，交换机有限精度且需看误差评估，不同于无损 KV 编码。 |
| 2025 | [ScaleFusion: Scalable Inference of Spatial-Temporal Diffusion Transformers for High-Resolution Long Video Generation](https://proceedings.mlsys.org/paper_files/paper/2025/hash/a2fe4bb50fc6f3564cee1551d6309fea-Abstract-Conference.html) | MLSys 2025 | **[problem]** 长时高清 ST-DiT 视频的时空 attention 跨机并行时，通信可能吞掉算力扩展收益。<br>**[gap]** 直接应用 Ulysses 或 RingAttention 未利用空间层、时间层的规律。<br>**[approach]** 根据时空 attention 结构在层内与跨层安排数据交换和计算重叠。<br>**[evidence]** §5 在 EC2 p4d 由 1 台 8×A100 扩到 4 台 32×A100 时，同一方案获得 3.60× 强扩展。<br>**[takeaway]** 相邻视频生成案例可迁移的是依赖规划，不是自回归 KV 传输或 TTFT 结论。 |

<a name="fleet-scaling--reliability-30"></a>

### Fleet Scaling & Reliability (31)

先问谁要恢复：**副本能接新请求**看权重和执行图是否还在（Dynamo、Foundry）；**原用户能接着读流**看已提交的 token、KV/递推状态和连接（OpenTela、GDNShift）；**集群吞吐何时恢复**看剩余 rank 能否先降级服务、何时再并入（EEP、RaidServe）。同一次故障可有三个不同的秒数，不能都叫恢复时间。

#### 权重、执行图与副本冷启动

先拆重量级初始化：读权重、搬权重、建运行时、捕获执行图；不同论文压缩的是不同部分。

##### 怎样让权重与执行图尽快进入可服务状态？

**同题辨析** · ServerlessLLM 优化加载格式，BlitzScale 和 FaaScale 从活副本播种，Foundry 固化执行环境。模型数据到齐、图可运行和首请求结束是三个时刻。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2024 | [ServerlessLLM: Low-Latency Serverless Inference for Large Language Models](https://www.usenix.org/conference/osdi24/presentation/fu) | OSDI 2024 | **[problem]** 无请求时释放 GPU 的 serverless 服务，在新请求到来时仍要读取大权重并初始化引擎。<br>**[gap]** 常驻热副本占昂贵 GPU，只缓存 checkpoint 又没有消除搬运和恢复长尾。<br>**[approach]** ServerlessLLM 采用面向快速加载的 checkpoint 格式、跨存储层并行加载及本地性调度，并以 live migration 腾挪实例。<br>**[evidence]** [OSDI 正文 §7.4/Fig. 10](https://www.usenix.org/system/files/osdi24-fu.pdf) 的 OPT-6.7B/GSM8K，模型平均启动 0.8 s，对照 Ray Serve 和 Ray Serve + Cache 分别为 12.1 和 8.2 s；各系统并发上限设为一，keep-alive 设为各自装载时长。<br>**[takeaway]** 对照有不同的本地性与 I/O 路径，模型启动耗时也不同于用户请求 TTFT。 |
| 2025 | [BlitzScale: Fast and Live Large Model Autoscaling with O(1) Host Caching](https://www.usenix.org/conference/osdi25/presentation/zhang-dingyan) | OSDI 2025 | **[problem]** 负载突发时扩副本不仅要加载权重，还要避免从正在服务的 GPU 搬运造成尾延迟。<br>**[gap]** 仅靠 host 缓存或让单个源给所有目标发送，扩得越多越容易压垮存储/网络端。<br>**[approach]** 部署中从活实例分片借出权重，经多条链流水播种，在新实例未全部装好时交错调度层与请求。<br>**[evidence]** [OSDI 正文 §6.1/Fig. 17、Table 1](https://www.usenix.org/system/files/osdi25-zhang-dingyan.pdf) 中 75.5%/7.4% 分别是 **Qwen2.5-72B、BurstGPT、Cluster A（4×8 A800）** 相对 ServerlessLLM 的 TTFT/TBT 降幅；8B 用的是另一条 trace，并非这对数字的来源。<br>**[takeaway]** O(1) 指 host 缓存开销，不代表新增实例无需搬权重或完全无稳态扰动。 |
| 2026 | [Accelerating Model Loading in LLM Inference by Programmable Page Cache](https://www.usenix.org/conference/fast26/presentation/liu-yubo) | FAST 2026 | **[problem]** 大模型初启时在页缓存命中、SSD 读取及 NPU 处理之间切换，固定预读常不能填满存储链路。<br>**[gap]** 预先读入所有权重占 DRAM，盲目异步预读会在内存紧张时引发争用。<br>**[approach]** MAIO 用可编程页缓存协调权重访问、动态预读和内存回收，按照模型加载顺序隐藏 I/O。<br>**[evidence]** §5 Fig. 6 在 8×Ascend 910B2 的多模型测试中，充足内存下加载时间比 SLLM-NPU 最多低 17%；后者仅用 Transformers 对比 loading。<br>**[takeaway]** 不能把 loading 图当作 vLLM 端到端启动对照，内存吃紧实验要单独看。 |
| 2026 | [FaaScale: Unlocking Fast LLM Scaling for Serverless Inference](https://openreview.net/forum?id=jgL8LuOVyT) | MLSys 2026 | **[problem]** 突发到达时，等扩容目标加载完整权重后才服务会浪费逐步到位的算力。<br>**[gap]** 从 SSD 冷装载或等待 collective 全员完成都不能在部分权重就绪时接活。<br>**[approach]** FaaScale 从热 GPU 分发权重，再让装好不同 block 的设备先形成临时推理流水。<br>**[evidence]** [正式稿](https://home.cse.ust.hk/~weiwa/papers/faascale_mlsys26.pdf) §7.4 Fig. 10 的 30 分钟 BurstGPT 片段中，相对 FaaSNet/NCCL/ServerlessLLM 分别少用 17.8%/18.1%/31.3% GPU 时间。<br>**[takeaway]** 这是同负载下弹性供给的资源节省；短时未装满的流水有同步和中间张量传输成本。 |
| 2026 | [HydraServe: Minimizing Cold Start Latency for Serverless LLM Serving in Public Clouds](https://www.usenix.org/conference/nsdi26/presentation/lou) | NSDI 2026 | **[problem]** 公有云新副本若在一台机器串行拉完整权重、建容器并启 runtime，首请求会等整个关键路径。<br>**[gap]** 既有 ServerlessLLM 即便局部缓存也受单机装载和初始化限制。<br>**[approach]** HydraServe 临时用跨机流水并行分担冷装载，并重叠拉权重、复制和初始化，之后重新组合服务端点。<br>**[evidence]** §8.2 Fig. 7 的 V100 测试床上，相对 serverless vLLM 冷启动快 2.1–4.7×，相对 ServerlessLLM 快 1.7–3.1×。<br>**[takeaway]** 这是首请求启动收益，后续共享 GPU 的干扰与转回热路径需要单独核算。 |
| 2026 | [Foundry: Template-Based CUDA Graph Context Materialization for Fast LLM Serving Cold Start](https://arxiv.org/abs/2604.06664) | arXiv 2026 (preprint) | **[problem]** 弹性增加 decode 副本时，权重已预热也可能因多种图 shape 反复 capture 而晚几分钟就绪。<br>**[gap]** JIT 缓存只保存部分编译状态，仍需运行模型暖机和构建图。<br>**[approach]** Foundry 离线固化拓扑、执行上下文与 kernel 二进制，并在在线阶段按 rank 修补通信状态以重建可执行图。<br>**[evidence]** §6 Fig. 7 的 H200 Qwen3-235B-A22B EP8，在预热环境内相较 vLLM with graphs 从 650 s 降到 3.9 s 初始化。<br>**[takeaway]** 不是容器和权重首次准备时间，也不覆盖各 stage 拓扑不同的 PP。 |
| 2026 | [Janus: Multi-LLM Serving at Production Scale](https://doi.org/10.1145/3830418.3843867) | SOSP 2026 | **[problem]** 生产多模型流量呈长尾分布且秒级突发，静态隔离的副本既浪费卡又赶不上高峰。<br>**[gap]** 定时重平衡反应慢，临时拉整套权重也太晚；单纯快速扩则看不到模型间的资源互补。<br>**[approach]** Janus 将慢速全局布局、快速扩缩容和器件间 model fork 闭环结合，用运行时向量 packing 共置模型。<br>**[evidence]** [SOSP 正式稿](https://zirui.cool/assets/pdf/Janus_SOSP26.pdf) §7 在 768 设备上回放来自 62 应用、4560 万日请求的 60.3 万样本，token SLO 达标 97–100%，相对静态 ServerlessLLM 少 27% 设备小时。<br>**[takeaway]** 达标对照和设备小时对照不是同一个说法；以正式稿区分生产采样回放和开源 README 的 24% 数字（[公开 artifact](https://github.com/Janus2026/Janus)）。 |

#### 集群容量、放置与成本控制

区分可逐请求改的路由、需等待资源变化的扩缩容，以及运行中调整模型布局、频率和供电的代价。

##### 集群怎样按成本、功耗和资源可用性放置请求？

**同题辨析** · DynamoLLM 联调频率和分片，TAPAS 看热电余量，LLM-PILOT 选 VM。跨域共享还受可用性和重试影响，单卡标价不足以说明单位达标成本。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2025 | [DynamoLLM: Designing LLM Inference Clusters for Performance and Energy Efficiency](https://ieeexplore.ieee.org/document/10946802) | HPCA 2025 | **[problem]** 请求长度、负载和交互门槛变化时，始终以最高频率和固定 TP 服务会过度消耗电力。<br>**[gap]** 只分别调副本数、TP 或 GPU 频率不能利用它们的组合空间。<br>**[approach]** DynamoLLM 将请求分池，为不同池联动调副本、分片宽度与频率，并复用权重以降低重配置成本。<br>**[evidence]** [作者稿](https://arxiv.org/html/2408.00741) §V Fig. 6 的一小时 Conversation trace、Llama2-70B/H100 上，相对最高频率 TP8 SinglePool 节省 35% 能耗。<br>**[takeaway]** 不要把不同 trace 的 53% 峰值套到同一实验，也不要与 NVIDIA Dynamo 的故障恢复混为一谈。 |
| 2025 | [TAPAS: Thermal- and Power-Aware Scheduling for LLM Inference in Cloud Platforms](https://doi.org/10.1145/3676641.3716025) | ASPLOS 2025 | **[problem]** GPU 容量看似充足的机房仍会因局部热峰值或供电尖峰被迫节流。<br>**[gap]** 只按集群空闲 GPU 放置，未考虑一排机架共享供电或冷却，也不能用请求路由纠偏。<br>**[approach]** 按热/电余量放置 VM，动态路由请求并调节模型运行配置以处理波峰。<br>**[evidence]** §5 的集群加生产 trace 实验在维持 P99 延迟时将最高温度降低 17%、排级峰值功率降低 23%，97%/99% 节流事件改善来自规模仿真。<br>**[takeaway]** 节省电力、降低瞬时峰值与释放机架可超售容量是不同指标。 |
| 2026 | [AdaGen: Workload-Adaptive Cluster Scheduler for Latency-Optimal LLM Inference Serving](https://dl.acm.org/doi/10.1145/3767295.3769345) | EuroSys 2026 | **[full-text pending]** [EuroSys 目录](https://2026.eurosys.org/papers.html)和[合作者实验室](https://kknetsyslab.cs.ucr.edu/publications-0)均指向同一篇 ACM 论文；本轮未取得可通读的版本，尚不能确认它如何定义最优延迟、在何种负载下优于基线。<br>**待核问题** 所谓最优对应均值、分位数还是带约束的目标？到达假设、在线可见信息和对照策略是否一致？ |
| 2026 | [Efficient LLM Serving on Commodity GPU Clusters with Data-Reduced Cross-Instance Orchestration (EcoServe)](https://www.usenix.org/conference/osdi26/presentation/du) | OSDI 2026 | **[problem]** 高带宽互联缺失时，P/D 固定分离的每请求 KV 交换可能使 commodity GPU 集群失去性能优势。<br>**[gap]** 单引擎混跑有 Prefill/Decode 干扰，固定 P/D 又会大量跨机搬 KV。<br>**[approach]** EcoServe 将一组实例组成宏实例，错开各自 Prefill 与 Decode 时段，并依据信号拆分或合并宏实例。<br>**[evidence]** §5 Fig. 8 在被测模型与数据集上，相对共置系统的平均 90% SLO goodput 提升在 L20/A800/H100 分别为 1.97×/1.91×/1.29×。<br>**[takeaway]** 收益随互联和模型的 prefill/decode 比变化，不能把一个低带宽实验推广到全部 H100 部署。 |
| 2026 | [LLM-PILOT: SLO-Aware and Cost-Efficient LLM Serving on Public Cloud VM Clusters via Offloading](https://doi.org/10.1109/CCGRID68966.2026.00023) | CCGrid 2026 | **[problem]** 公有云廉价 VM 显存不够，KV 或 attention 卸载能让模型装入，但慢链路可能违反实时 SLO。<br>**[gap]** 按单机显存或单价挑配置忽略访问路径，也可能牺牲交互延迟换吞吐。<br>**[approach]** LLM-PILOT 用实测校准解析模型，联合搜索 VM 组合与 KV/attention offload 路径。<br>**[evidence]** [作者正式稿](https://discos.sogang.ac.kr/file/2026/intl_conf/CCGRID_2026_J_Kim.pdf) §V 的实时预算 $2/h 以上的模拟配置探索中，相对 High-End 基线成本效率 110 对 53.7，即 2.05×。<br>**[takeaway]** 配置价格与 51% 成本节省由模型估算，不是独立的生产账单；论文另有 AWS 实测用于校准。 |
| 2026 | [OpenTela: Unifying Decentralized Computing Resources for Heterogeneous LLM Serving](https://www.usenix.org/conference/osdi26/presentation/yao) | OSDI 2026 | **[problem]** 跨机构 GPU/HPC 节点容量会变化，网络位置与硬件性能不一，集中固定的节点列表容易过期。<br>**[gap]** 直接把所有算力当同一集群不能处理动态成员或受限网络，也可能给慢卡分到不合适的模型。<br>**[approach]** OpenTela 使用分布式发现和路由、按可用性重试以及异构模型放置策略来适应节点进出。<br>**[evidence]** §5 Fig. 4 在最多 64×GH200 的 HPC 实验中随机终止节点，吞吐随活跃副本数变化，未观测到用户侧 HTTP 错误。<br>**[takeaway]** 失败发生在响应流开始之后，标准服务 API 不保证迁移同一条流：OpenTela 对非流式请求透明重试，已开始的流则要求客户端自行重试；“没有 HTTP 错误”不能替代流连续性测试。 |
| 2026 | [WANSpec: Leveraging Global Compute Capacity for LLM Inference](https://arxiv.org/abs/2602.18931) | arXiv 2026 (preprint) | **[problem]** 繁忙区的 draft 计算抢占本可用于验证的 GPU，而外区有廉价空闲算力。<br>**[gap]** 让跨区的每次 draft token 串行等 RTT 会抵消加速，猜错时又需要同步状态。<br>**[approach]** WANSpec 将 draft 移到远端，按分支概率冗余推测，控制端按熵决定局部补算或跨网同步。<br>**[evidence]** §5.2 Fig. 7 的 Llama-3.3-70B/3.2-1B 模拟在约 20 ms RTT 的代表性设置中，适用启发式较本地投机约快 10%，盲目跳过 draft 在较高 RTT 也可变慢。<br>**[takeaway]** [§5.4 云实测](https://arxiv.org/pdf/2602.18931) 改用 Llama-3.1-8B/3.2-1B 和约 10/15/70 ms RTT；跨地区 70 ms 时生成时间可上升。不能把 70B 目标模型的模拟加速与 8B 实机串成同一结论。 |

#### 请求连续性、迁移和局部故障

先明确失效的是请求 KV、进程、端点、单卡还是整机，再比较源端释放、停顿、容量恢复和重并入。

##### 如何保存和迁移已提交的请求状态？

**同题辨析** · DéjàVu 复制进行中的 KV，SpotServe 利用预告，GhostServe 以冗余编码保护。按失效时刻统计未保护区间和恢复所需的最少存活节点。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [Live Migration of Gated DeltaNet Requests: Exact Catch-Up and the Cost of Log Backlog](https://arxiv.org/abs/2611.26153) | arXiv 2026 (Nov preprint) | **[problem]** Gated DeltaNet 的循环状态在迁移过程中还会继续更新，源端释放快不代表下一 token 快。<br>**[gap]** 背景快照若落后，目的端仍要追日志；仅比较传输字节会漏掉 replay 和停顿。<br>**[approach]** GDNShift 在 background snapshot、compact logs 和输入重放间选择，并把严格等价与允许算术差异分开。<br>**[evidence]** [现行稿 §5](https://arxiv.org/pdf/2611.26153) 的 120 个 pure-GDN 配置中，严格等价且以 handoff gap 为目标时，compact logs 的均值为 149.5 ms，后台 snapshot 为 790.8 ms；若只求源端早释放，exact catch-up 为 42.7 ms，对照为 818.0 ms。<br>**[takeaway]** 同一个紧凑日志方案在严格模式迁移期只有 25.75 tok/s，不迁移对照为 37.57（匹配 token 数）；gap、源释放和迁移中的连续输出速率是三个不同目标，混合模型还须对齐 KV 与递推 state。 |
| 2024 | [DéjàVu: KV-cache Streaming for Fast, Fault-tolerant Generative LLM Serving](https://proceedings.mlr.press/v235/strati24a.html) | ICML 2024 | **[problem]** PP 的生成流水遇到单阶段故障，已执行生成步骤的 KV 可能随 worker 一起消失。<br>**[gap]** 直接重启流水需要从头生成，而仅靠 spot 通知不能覆盖突发故障。<br>**[approach]** DéjàVuLib 以 token 粒度异步流式复制各阶段 KV，故障时从最后一个已复制步骤重启相关生成。<br>**[evidence]** [作者全文](https://arxiv.org/html/2403.01876) §5.2.3 Fig. 14 的四机 OPT-66B/PP4 故障注入，相对无故障的该 microbatch 累积延迟由 1.91× 上升幅度降至 1.24×。<br>**[takeaway]** 复制可减少重算，不等于用户连接不断；论文的 P/D 效率和恢复收益来自不同测试。 |
| 2024 | [SpotServe: Serving Generative Large Language Models on Preemptible Instances](https://arxiv.org/abs/2311.15566) | ASPLOS 2024 | **[problem]** 云 spot 实例被抢占会破坏在途流水与 TP 组，重跑依赖的长请求容易聚成尾延迟。<br>**[gap]** 只将请求改派到剩余副本会浪费生成进度，单纯重算并行布局也不会保留 KV。<br>**[approach]** SpotServe 在通知窗口内按细粒度提交状态，通过映射和重分片更新资源分配并恢复请求。<br>**[evidence]** [§6.2 Fig. 6](https://arxiv.org/pdf/2311.15566) 的 AWS T4 上 LLaMA-30B 稳定负载/四条抢占 trace 下，相对 Reparallelization 的 P99 加速 1.34–2.43×，相对 Rerouting 为 2.14–9.13×。<br>**[takeaway]** 保留源状态依赖云提前通知；另一个成本试验以平均和尾延迟回退换低单价。 |
| 2026 | [GhostServe: A Lightweight Checkpointing System in the Shadow for Fault-Tolerant LLM Serving](https://openreview.net/forum?id=xKjYiUgeOK) | MLSys 2026 | **[problem]** 活跃长请求丢掉 KV 时，完整拷贝检查点占主机带宽，全量重算则增加故障停顿。<br>**[gap]** 镜像复制写入每份状态，不能用较小的冗余换恢复开销。<br>**[approach]** GhostServe 按块计算纠删码并把 parity 异步保存在主存，恢复时按代价选择部分重建和部分重算。<br>**[evidence]** [作者稿](https://arxiv.org/html/2605.00831) §6 Fig. 4 在 8×H200、batch 16、LLaMA-3-70B 和 64K 输入下，恢复所测状态用时不足 5 s，对照 SSD 方法接近 2 分钟。<br>**[takeaway]** 故障通过清空 worker buffer 注入，恢复假设故障 GPU 能加入；该图只量恢复 50% 分块至可恢复执行，不包含所有重建连接或 CUDA Graph 的时间。 |
| 2026 | [Resuming Vision-Language Inference across Onboard Interruptions (OrbitWeaver)](https://arxiv.org/abs/2610.29183) | arXiv 2026 (preprint; Oct 22 announcement) | **[problem]** 星上短执行窗口遇到总线断电时，VLM 长请求会反复失去已完成的输入与生成进度。<br>**[gap]** 每步保存所有 KV 写入过多，只存 token IDs 又会在复电后重算大段前缀。<br>**[approach]** OrbitWeaver 根据视觉、Prefill、Decode 各阶段选择检查点，并重排恢复 I/O 和计算以减少关键路径。<br>**[evidence]** [全文 §6](https://arxiv.org/pdf/2610.29183) 在 Sat-1/Sat-2 部署 72 小时：每星 25 条 Qwen3-VL-2B 请求（32K 输入、64 token 输出），总线共强制关机 91 次、50 条中 41 条被打断，最终 50 条全部完成。<br>**[takeaway]** 相邻 VLM 场景有不同的断电与 SSD 约束，不能将所有地面对照倍率当作在轨结果。 |

##### 如何缩短进程恢复与备用实例接管时间？

**同题辨析** · PhoenixOS、GCR 保存设备与进程状态，热备提前准备权重和图，SwiftReboot 按变更逐项重用。先问接管后能否继续旧请求，再问多久可以接新请求。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2025 | [PhoenixOS: Concurrent OS-level GPU Checkpoint and Restore with Validated Speculation](https://doi.org/10.1145/3731569.3764813) | SOSP 2025 | **[problem]** 通用 GPU 进程 checkpoint/rerestore 若复制整片设备状态，会长时间暂停推理、中断迁移。<br>**[gap]** 脏页几乎全量搬运的 stop-and-copy 不利用运行中 kernel 读写集。<br>**[approach]** PhoenixOS 用推测加验证识别 GPU buffer 访问，以写时复制和并发拷贝推进检查点及恢复。<br>**[evidence]** [正式稿](https://ipads.sjtu.edu.cn/zh/publications/sosp25-wei.pdf) Fig. 12 跨节点 Llama3.3-70B inference 迁移停顿 3.7 s，对 Singularity 12.35 s。<br>**[takeaway]** 这是通用进程恢复，不等于保住某个 vLLM 请求的连续流或提供 online goodput。 |
| 2026 | [GPU Checkpoint/Restore Made Fast and Lightweight](https://www.usenix.org/conference/fast26/presentation/zeng) | FAST 2026 | **[problem]** 系统级 GPU checkpoint 要既快又不拖正常执行，哪怕只改了部分显存也可能被迫整片复制。<br>**[gap]** 只依赖驱动暂停拷贝或全面 API 截获，往往在数据面、控制面或日常开销上有瓶颈。<br>**[approach]** GCR 组合驱动控制状态保存与异步数据传输，并提供增量 checkpoint。<br>**[evidence]** §6 Fig. 11 的多 workload 设备实验，平均 checkpoint latency 相对 cuda-ckpt/PhOS 分别降低 72.1%/63.6%。<br>**[takeaway]** 跨训练、推理应用的 checkpoint 平均不是 vLLM 故障后的 TTFT，且要与恢复指标分开。 |
| 2026 | [ShadowLLM: Resource-Efficient Hot Standby for Heterogeneous Edge LLM Serving](https://doi.org/10.1109/2575-8411.2026.00051) | ICDCS 2026 | **[full-text pending]** [ICDCS 正式议程](https://icdcs2026.icdcs.org/program/main-technical-sessions/)确认边缘热备论文，IEEE 正文及作者开放稿未取得；不把同名 EMNLP 稀疏论文当作证据。<br>**待核问题** 热备实际复制了权重、执行图还是会话状态？主节点失效后旧请求能否续跑，还是只恢复新请求？ |
| 2026 | [Fast Recovery for LLM Serving via Decoupled Device Memory Lifetime in Dynamo](https://arxiv.org/abs/2609.25451) | arXiv 2026-09 (preprint) | **[problem]** 进程退出但 GPU 完好时，重启仍重新加载权重和 capture graph，造成不必要的副本容量损失。<br>**[gap]** 把进程生命周期与设备内存绑定，无法在故障后重用仍正确的状态。<br>**[approach]** Dynamo 将权重交给 GMS 常驻，shadow 共享权重并持有独立 runtime；设备状态无效时改用持久 Snapshot。<br>**[evidence]** §5 在四模型 vLLM/SGLang 故障注入里 shadow 在设备保留故障下小于 7 s，较 warm restart 快 13–29×，额外占 4–8 GiB/GPU。<br>**[takeaway]** Shadow 恢复的是可接单副本，当前实现仍要重建在途请求，近乎无缝续写还缺 scheduler 元数据、KV 映射和内容；79% 是历史 in-place recovery 损失 GPU-hours 的反事实估算。 |
| 2026 | [SwiftReboot: Fast LLM Inference Engine Restart through Fine-Grained Resource Reuse](https://arxiv.org/abs/2612.16000) | arXiv 2026 (v1 preprint) | **[problem]** 更新模型权重时，整进程重启会连可复用的执行资源一起销毁。<br>**[gap]** 整体保留旧状态又可能让新权重读到旧 KV，资源的失效条件并不相同。<br>**[approach]** 把资源放入独立服务，按依赖逐项判定复用或重建，用探针验证可用性。<br>**[evidence]** §8.2.1 E1.2：8×H100、TP8、Qwen3-235B-A22B，同架构换权重时重载权重并丢弃 KV，复用执行资源使 SGLang 重启从 129.6 秒降至 92.7 秒。<br>**[takeaway]** 无变更的 E1.1 中 Dynamo 反而快约 3 秒，验证开销要计入；重启用时也不等于故障请求恢复用时。 |

##### 部分 rank 故障后怎样修复通信和并行组？

**同题辨析** · Connex 修复传输路径，Tarragon 用冗余恢复，RaidServe 重排设备，EEP 改成员。切换后需验证新旧通信轮次隔离以及模型分片完整。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [Connex: Endpoint Mobility Primitives for Dynamic LLM Serving](https://doi.org/10.1145/3789240.3829200) | SIGCOMM 2026 | **[problem]** 扩容或故障切换导致端点变动时，PP/P-D 的已发数据可能卡在失效路由或旧连接上。<br>**[gap]** 固定 NCCL 组以全局重建恢复通信，可能把单端点变动扩成集群尾延迟。<br>**[approach]** Connex 将逻辑端点和传输路由分离，做带 epoch 的本地切换、流续接和基于 credit 的显式背压。<br>**[evidence]** [正式稿](https://yanyinglin.github.io/assets/pdf/Connex-Sigcomm26.pdf) 的五节点 GPU 实验中，在合成及生产派生 churn 下相对 NCCL 基线 P99 尖峰最高降 85%，切换达到亚秒级。<br>**[takeaway]** 保护传输与重路由不等于凭空保住请求状态，应用必须提供可恢复的状态或副本。 |
| 2026 | [Making MoE based LLM inference resilient with Tarragon](https://arxiv.org/abs/2601.01310) | arXiv 2026 (preprint) | **[problem]** 宽专家并行服务中，单 worker 故障可能冻结完整请求路径。<br>**[gap]** 仅重启 worker 再恢复粗粒度状态的对照会让所有活跃请求长时间停顿。<br>**[approach]** Tarragon 将可恢复状态增量 checkpoint，利用冗余执行资源让故障域不必覆盖整个实例。<br>**[evidence]** §6 Fig. 9 的 GCP H200 Mixtral-8×7B 单 worker 故障注入，相对 MegaScale-style 对照将 stall 从约 64 s 减至 0.3–0.4 s。<br>**[takeaway]** 这是被测故障恢复协议的停顿，不代表整节点失联、备份同故障域或任意 MoE 拓扑都能达成。 |
| 2026 | [RaidServe: High-performance Resilient Serving](https://proceedings.mlsys.org/paper_files/paper/2026/hash/507b4aacefe5325908e24f042617b741-Abstract-Conference.html) | MLSys 2026 | **[problem]** 节点内部分 GPU 失效后，粗粒度 TP 回退可能让尚可用的 GPU 闲置。<br>**[gap]** 均匀 TP 形状要求固定整除，直接停掉整组或缩到 TP4 浪费剩余算力。<br>**[approach]** RaidServe 组合异质 TP 布局、重分配设备状态和常驻恢复缓冲以继续服务。<br>**[evidence]** §4.3 Fig. 9 以 8×H100 实测为基础的故障 trace 回放中，同设 10 s 重配置，相对 Standard TP 的 Llama3.1-70B/Mixtral 平均吞吐分别 1.28×/1.71×。<br>**[takeaway]** 10 s 是 trace 回放的设定，不是实测恢复耗时；[§4.3.3/Table 3、Fig. 13](https://proceedings.mlsys.org/paper_files/paper/2026/file/507b4aacefe5325908e24f042617b741-Paper-Conference.pdf) 的 500 请求注入试验中，host KV 备份再加按需装载，设备恢复从 530 到 120 ms，每请求最大 TBT 的 P99 从 572 到 229 ms。 |
| 2026 | [Surviving Partial Rank Failures in Wide Expert-Parallel MoE Inference](https://arxiv.org/abs/2605.10670) | arXiv 2026 | **[problem]** 宽 EP 中少数 rank 宕机，固定 membership 会迫使健康 rank 一起丢 runtime 并重新装载。<br>**[gap]** 传统 communicator 绑定整个组，不具备按 token 路由和专家可用性联合降级的接口。<br>**[approach]** EEP 使用可变 membership、GPU 端连接表和 epoch 过渡，先以剩余专家容量恢复再接回修复 rank。<br>**[evidence]** §6.3–6.4 Fig. 10–11 的 SGLang 单 rank 故障对照有 11 s 恢复、8 s 重并入停顿，52 s 回到原吞吐 95%，固定组 348 s 才重新可用。<br>**[takeaway]** 分清两次短暂停顿和完整容量恢复；不等同于任意 rank 失效后零停机。 |

#### 相邻系统：Agent 外部状态与 RL 权重分发

这里搬运的不一定是生成中的 KV：外部查询结果、工作流状态和 rollout 权重分别衡量。

##### 外部环境状态和策略权重怎样在集群中流动？

**同题辨析** · Cortex 管语义状态，SAGE 管工作流背压，TensorHub 分发权重。它们提供邻近机制，不能把目录命中或更新吞吐直接解释为推理延迟。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [Cortex: Achieving Low-Latency, Cost-Efficient Remote Data Access For LLM via Semantic-Aware Knowledge Caching](https://www.usenix.org/conference/nsdi26/presentation/ruan-cortex) | NSDI 2026 | **[problem]** Agent 反复访问跨区搜索或代码资源，远端 RPC 延迟和费用会超过本地推理的优化空间。<br>**[gap]** exact-match cache 漏掉语义等价的请求，直接按向量命中又可能返回错误知识。<br>**[approach]** Cortex 将语义元素和成本元数据绑在一起，先召回再由共址的轻量模型判断能否复用。<br>**[evidence]** 正式稿 Fig. 7 的 Zipf 0.99 搜索负载在 Musique 上较 exact cache 最高 3.6× 吞吐、85% 以上命中；Fig. 9 SWE-Bench 约 +20% 吞吐。<br>**[takeaway]** 这是 Agent 外部知识而非模型 KV；正式稿为 85% 和 20%，不要引用 USENIX 摘要网页的误排倍率。 |
| 2026 | [SAGE: A Dataflow-Native Framework for Modular, Controllable, and Transparent LLM-Augmented Reasoning](https://proceedings.mlr.press/v306/liu26co.html) | ICML 2026 | **[problem]** 检索、生成、存储和工具以 RPC 各自扩容时，下游堵塞会沿 Agent 工作流放大尾延迟。<br>**[gap]** 每段只调自己的吞吐和队列，无法统一控制入口并看到等待由哪个算子造成。<br>**[approach]** SAGE 将声明式工作流编成带有界队列和背压的执行计划，在共同控制面做 admission 和 operator 级观测。<br>**[evidence]** [正式稿 PDF](https://raw.githubusercontent.com/mlresearch/v306/main/assets/liu26co/liu26co.pdf) §5.5 Fig. 6 在多工作流争用中错峰 admission 对同时启动将 P99 从 77 s 降至 33 s，吞吐从 43.6 降至 30.7 tasks/s。<br>**[takeaway]** 降低利用率换尾延迟不是免费加速；这是工作流执行而非 vLLM token scheduler 的实验。 |
| 2026 | [TensorHub: Scalable and Elastic Weight Transfer for LLM RL Training](https://arxiv.org/abs/2604.09107) | SOSP 2026 (preprint Apr; UW–ByteDance Seed) | **[problem]** RL rollout 扩缩容或训练更新权重时，大批 rollout 同时拉同一份 tensor 会堵住 trainer 出口。<br>**[gap]** 固定 collective group 在节点弹性变化下协调重，所有副本直接拉 trainer 又易争用。<br>**[approach]** TensorHub 用全局引用目录和拓扑感知的流水 P2P 转发，让最先接收的 rollout 自己成为中继。<br>**[evidence]** §6 Fig. 7 在 8 GPU worker group 的单 shard 50 GB 微基准中为 2.2 s、22 GB/s，NCCL/UCX 分别为 18.8/18.1 GB/s。<br>**[takeaway]** 这里传的是 RL rollout 权重而非在线用户 KV，吞吐对比也不是训练或 rollout 完成时间。 |

<a name="heterogeneous--edge-serving-27"></a>

<a name="heterogeneous--edge-serving-28"></a>

<a name="heterogeneous--edge-serving-29"></a>

### Heterogeneous & Edge Serving (30)

异构部署真正的边界在接口：谁生产什么精度和布局的状态、何时能交给下一阶段，以及显存或带宽不够时是否还有可接受的退路。

#### 异构集群放置、P/D 配比与跨芯片 KV 交接

先定阶段放在哪块芯片，再讲清 layout、精度、传输和重算的成本；同名 Helix 按机制区分。HAWK 将 GPU 放 P、Tenstorrent 放 D，问“跨芯片布局能否不拖累服务”；HMA-Serve 反向放置，问“能否用较廉价的 P 算力满足 SLO”。前者控制 P，后者连 P 的设备数与精度也变了。移植前先固定设备、格式和请求分布测交接，再单独更换阶段设备；两篇的倍率不能用于给芯片排序。

##### 异构芯片怎样匹配阶段与 KV 布局？

**同题辨析** · HAWK 处理跨设备落位，Helix 以流量建模，HexGen-2 和 ThunderServe 选择异构 P/D 组合。SQD 再把解码拆到层内，取决于哪些访问会随历史增长。先固定功耗口径与目标时延，再查转换、传输和实际吞吐；代理芯片的能效不能代替整机墙上功耗。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [HyCoInfer: Cloud-Edge Collaborative Inference for Large Language Models on Heterogeneous GPU-FPGA Architectures](https://arxiv.org/abs/2611.22086) | arXiv 2026 (preprint) | **[problem]** 云 GPU 的 decode 队列拥堵时可借边缘 FPGA，但长前缀跨 WAN 把调度收益吃掉。<br>**[gap]** 把请求和原始 KV 全量发往 FPGA 没有利用逐层就绪，也不适应带宽变化。<br>**[approach]** HyCoInfer 以链路和 GPU/FPGA 队列联合选路，执行逐层传输、D 侧预计算及自适应残差向量量化。<br>**[evidence]** §V Fig. 5 的 2×V100+Alveo U280、限速 500 Mbps 上，Qasper 相对 cloud-only vLLM 的请求 goodput 4.11×、平均延迟降 56.2%。<br>**[takeaway]** 同硬件的朴素 GPU＋U280 对照更能辨认软件贡献：Qasper 在 100 Mbps 下请求 goodput 为它的 3.45×，平均延迟低 67.7%；不能把 500 Mbps 对 cloud-only 的增益全归于压缩。 |
| 2026 | [HAWK: Heterogeneity-Aware KV Cache Transfer for Efficient GPU-NPU Phase-Disaggregated LLM Inference](https://arxiv.org/abs/2610.29873) | arXiv 2026 (preprint) | **[problem]** GPU Prefill 与另一厂商的 NPU Decode 输出/消费布局不同，接收后转置让 KV 交接延迟变大。<br>**[gap]** host-staged 交接增加拷贝，直接 RDMA 到连续缓冲也可能无法直接被 NPU attention 读取。<br>**[approach]** HAWK 在 GPU 先按目标通道重排数据，RDMA 直接落到 NPU layout-aware 缓冲，使交接完成后可直接读。<br>**[evidence]** [§5.1、§5.3.4 Fig. 14](https://arxiv.org/html/2610.29873#S5) 固定 Llama-3.1-70B、两侧 TP4、200 Gb/s IB 与 A100 prefill，换 4×p150a 做 decode 后，在各自 90% SLO 达标点上，Chatbot、Summarization 输出吞吐较 GPU→GPU 直接 RDMA 分别低 0.48%、7.88%。<br>**[takeaway]** 普通单块连续 NPU 接收缓冲在服务中因通道内存分配失衡而 OOM，缺少该对照的吞吐数字；Tenstorrent 的逐通道布局不代表昇腾。 |
| 2025 | [Cauchy: A Cost-Efficient LLM Serving System through Adaptive Heterogeneous Deployment](https://doi.org/10.1145/3772052.3772264) | SoCC 2025 | **[problem]** 多模型各自有不同输入输出比和 SLO，而同种卡在 P 和 D 的每元产出并不相同。<br>**[gap]** 按模型流量在同质副本间调度忽略了显卡互补性与不同组合的有效容量。<br>**[approach]** Cauchy 离线标定 GPU combo 的 goodput 与成本，用 ILP 分配，再按 goodput 加权进行两层路由。<br>**[evidence]** [§4.2 Figs. 6–7](https://zhangmenghao.github.io/papers/SoCC2025-Cauchy.pdf) 在 Azure 到达轨迹、DailyMail/ShareGPT/LongWriter 分别为 54/50/6 QPS 时，相对同样使用混合卡的 Mélange，三种负载每美元处理的 token 数分别高 24.4%/16.4%/38.3%。<br>**[takeaway]** Mélange 用静态聚合副本；只保留聚合部署、允许动态调配的 Cauchy* 在上述负载也已高 13.4%/7.8%/17.1%，所以整套收益不能只归因于 P/D 混卡。 |
| 2025 | [Helix: Serving Large Language Models over Heterogeneous GPUs and Network via Max-Flow](https://www.cs.cmu.edu/~rvinayak/papers/Helix_ASPLOS_2025_Serving_LLMs_over_Heterogeneous_GPUs_and_Network_via_Max_Flow.pdf) | ASPLOS 2025 | **[problem]** 显存不同的 GPU 混合时，按单类硬件复制模型可能装不下长序列，慢链路也会卡住流水。<br>**[gap]** 给快卡和慢卡套同一层切分会浪费空闲显存或把弱链路变成全局瓶颈。<br>**[approach]** ASPLOS Helix 将 GPU 和链路容量建成最大流网络，联合决定层放置与请求路径。<br>**[evidence]** [正式作者稿](https://arxiv.org/html/2406.01566v2) §6.3 Fig. 6，GCP 同区 4 A100+8 L4+12 T4 的 LLaMA-70B 在线对 Swarm decode 吞吐 2×，但平均 decode latency 高 16%。<br>**[takeaway]** 跨区与高度混合拓扑是另设模拟；不能把本地吞吐改善理解成更低的端到端请求延迟。 |
| 2025 | [HexGen-2: Disaggregated Generative Inference of LLMs in Heterogeneous Environment](https://openreview.net/pdf?id=Cs6MrbFuMq) | ICLR 2025 | **[problem]** 不同 GPU 与网络链路共存时，按统一假设配置 P/D 实例及各自并行度会失衡。<br>**[gap]** 只看组内计算速度，可能把频繁交接 KV 的两个实例放到慢链路两端。<br>**[approach]** HexGen-2 先将 GPU 分组为 P/D 实例并选择组内并行策略，再用最大流分配跨组通信量，据此交换分组并重新估算吞吐。<br>**[evidence]** [ICLR 正式稿 Fig. 4、Tables 3–4](https://proceedings.iclr.cc/paper_files/paper/2025/file/0b941a1e5fbce23fe46b049999d04ed0-Paper-Conference.pdf)：Llama2-70B 在线吞吐 350 对 256 tok/s 是混合 20 卡 HexGen-2（$28.8/h）对 8×H100 vLLM（$29.5/h），不是同硬件加速。<br>**[takeaway]** 附录 G 固定 4×H100、OPT-30B，HexGen-2 与 DistServe **均拆 P/D**：重 prefill、轻 decode 时前者选更多副本，吞吐 365 对 302 tok/s；两阶段都重时为 683 对 692，比较的是部署策略而非拆分与共置。 |
| 2025 | [ThunderServe: High-performance and Cost-efficient LLM Serving in Cloud Environments](https://proceedings.mlsys.org/paper_files/paper/2025/hash/c2a0e26dd9ee7d57e92bb1c24b39659a-Abstract-Conference.html) | MLSys 2025 | **[problem]** 云里只能租到不同显卡和链路时，固定同质 P/D 配比会让某阶段闲、另一阶段堵。<br>**[gap]** 只按卡的峰值能力部署忽略跨实例传 KV 与请求波动。<br>**[approach]** ThunderServe 搜索实例放置、并行度和 P/D 路由；低带宽交接时将 16-bit KV 打包为 4-bit，D 收到后即解量化，attention 并非在 4-bit 驻留 KV 上执行。<br>**[evidence]** [§4 “KV cache compression technique”、Table 2](https://proceedings.mlsys.org/paper_files/paper/2025/file/c2a0e26dd9ee7d57e92bb1c24b39659a-Paper-Conference.pdf) 的 LLaMA-7B、2×A5000、40 Gb/s 子实验中，交接通信占端到端时间的比例从 16–30% 降至 4–9%。<br>**[takeaway]** 这是有损传输编码的通信占比，不是端到端加速比或 D 侧 KV 容量收益；Table 2 检验量化后的任务分数，另看 Appendix I 的吞吐与质量对照。 |
| 2026 | [HBM Is Not All You Need: Efficient Disaggregated LLM Serving across Memory-heterogeneous Accelerators](https://arxiv.org/abs/2606.29986) | arXiv 2026 (preprint) | **[problem]** Prefill 和 Decode 都用 HBM GPU 时，Prefill 算力瓶颈可能让昂贵带宽空闲。<br>**[gap]** 混用 GDDR 与 HBM 设备后又会遇到不同 KV 格式和跨设备恢复开销。<br>**[approach]** HMA-Serve 在 Tenstorrent P 用原生 BFP8，把逐层压缩 KV 经 RoCE 送往 BF16 A100 D 并延迟解量化。<br>**[evidence]** [§4.1 Fig. 3](https://arxiv.org/html/2606.29986v1#S4.SS1) 的 4×p150b P＋1×A100 D 对双 A100 的 DistServe-Homo；90% 请求同时满足 TTFT/TPOT 时，Qwen3-4B（512 入/512 出）仅 24 对 45.6 req/s，14B（2048 入/256 出）则报告 3.2×。<br>**[takeaway]** 这两点同时改了模型、长度和 P 的 DP/TP，不能反推出通用 prompt 长度阈值；100 Gb/s RoCE、关闭前缀缓存与以双 A100 单请求空载 TTFT/TPOT 的 5× 为各自 SLO 也须一同记录。 |
| 2026 | [Rethinking Heterogeneous System Disaggregation for Subquadratic Attention](https://arxiv.org/abs/2609.13134v1) | arXiv 2026 (v1 preprint) | **[problem]** 混合注意力解码时，扫描整段历史与只读固定窗口的层对容量需求差别很大。<br>**[gap]** 统一按 Attention/FFN 切池会把两种访问放在一起，每层还要往返传激活。<br>**[approach]** SQD 把全历史扫描或稀疏索引选择放到预填侧，把有界注意力与 FFN 放在另一池，用交错微批覆盖传输。<br>**[evidence]** [§5、Fig. 8](https://arxiv.org/pdf/2609.13134v1#page=9) 8×B200 限制部分 SM 作代理，虚拟权重、聊天/RAG/Agent 三负载下，GLM-5.2、Nemotron 3 Ultra、Gemma 4 的平均 tokens/J 较同功耗口径的 Attention/FFN 分离分别高 38%、16%、36%。<br>**[takeaway]** 代理侧只计 SM 功耗并组合两池步时，相对未分离 GPU 仅保留 63%–97% 的解码吞吐；Rubin + LPX 的预测另来自功耗与时延模型。 |

#### 端侧内存不足时的 CPU/GPU 联合执行

先查显存被权重还是活跃 KV 占满，再查等待发生在 H2D 还是 CPU 算子：HeteGen 拆权重计算、FlexInfer 为 P/D 分别选执行路径，NEO 保持权重常驻、把部分请求的 KV **连同 attention** 移到 CPU。若只在冷启动慢，UMLoad 改的是文件页和装载峰值；稳态 tok/s 不能回答这个问题。

##### CPU 分担哪些计算才能覆盖数据传输？

**同题辨析** · HeteGen 分摊张量，FlexInfer 按阶段选设备，NEO 将注意力留在 KV 旁。主机计算与拷贝若同时打满内存通道，理论重叠难以兑现。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2024 | [HeteGen: Efficient Heterogeneous Parallel Inference for Large Language Models on Resource-Constrained Devices](https://proceedings.mlsys.org/paper_files/paper/2024/hash/5431dca75a8d2abc1fb51e89e8324f10-Abstract-Conference.html) | MLSys 2024 | **[problem]** 模型超出单卡显存时，逐层卸载会让 PCIe 搬参数占住生成关键路径。<br>**[gap]** 只从主存搬权重把 CPU 算力闲置，而固定的 CPU/GPU 比例也难覆盖不同带宽与显存余量。<br>**[approach]** HeteGen 令部分张量并行在 CPU 和 GPU 执行，异步搬参数，并按延迟节省与显存占用选择常驻模块。<br>**[evidence]** [§5 Fig. 8、Table 3](https://proceedings.mlsys.org/paper_files/paper/2024/file/5431dca75a8d2abc1fb51e89e8324f10-Paper-Conference.pdf) 固定 batch 1、512 入/64 出、相同显存占用时，OPT-30B 吞吐较 FlexGen 最高增加 317%；同系统去掉模块调度后仅保留完整方案 32.1% 的性能。<br>**[takeaway]** 它加速的是权重搬运受限执行；有富余显存或 CPU 太弱时，最优比例会变。 |
| 2025 | [FlexInfer: Flexible LLM Inference with CPU Computations](https://proceedings.mlsys.org/paper_files/paper/2025/hash/698cfaf72a208aef2e78bcac55b74328-Abstract-Conference.html) | MLSys 2025 | **[problem]** 单 GPU 装不下模型时，Prefill 与 Decode 对 CPU 算力、显存与 PCIe 带宽的需求并不一致。<br>**[gap]** 固定 GPU 卸载或固定 CPU 执行会将不合适的路径用于另一个阶段。<br>**[approach]** FlexInfer 根据硬件和请求长度估算代价，按阶段在 CPU-only、权重流和 SplitGen 等执行策略间选择。<br>**[evidence]** [§6.2 Fig. 8](https://proceedings.mlsys.org/paper_files/paper/2025/file/698cfaf72a208aef2e78bcac55b74328-Paper-Conference.pdf) 以 512 入/32 出、batch 1–32 测四个 30B–70B 模型，A100/无 AMX 与 H100/有 AMX 主机上相对 FlexGen 的平均端到端延迟分别低 75%/76%。<br>**[takeaway]** Fig. 8 的 FlexGen 基线把全部权重和 KV 放在 CPU；只改成尽量填满 GPU 的 FlexGen Opt 就已比它降 23%/50%，不能将 FlexInfer 的全部差距归于 AMX 或 P/D 分治。 |
| 2025 | [LIA: A Single-GPU LLM Inference Acceleration with Cooperative AMX-Enabled CPU-GPU Computation and CXL Offloading](https://doi.org/10.1145/3695053.3731092) | ISCA 2025 | **[full-text pending]** SPR＋A100 的[作者脚本](https://github.com/ece-fast-lab/ISCA-2025-LIA/blob/e6dd47d36fcfa45ffa411e70920681828d04301b/examples/cpu/inference/python/llm/scripts/cxl_offloading.sh#L11-L39)在 OPT-30B、batch 900、输入 32、输出上限 32/64/128/256 下只切换 CXL 权重卸载；另一组仅开 CXL，分别把 batch 提到 1580/1350/1150/1050，也把 prefill 微批数从 2 改成 4/3/3/3。前者可检验等负载代价，后者探索容量和吞吐，不能归因为单请求更快。[OPT-175B 示例用 dummy 权重](https://github.com/ece-fast-lab/ISCA-2025-LIA/blob/e6dd47d36fcfa45ffa411e70920681828d04301b/README.md#51-creating-dummy-model-weights-only-for-opt-175b)；以上是脚本对照，不是论文实测数字。<br>**待核问题** 先在 batch 900 隔离 CXL 开关，再固定微批数测容量上限。论文中哪些收益包含了同时放大 batch 的影响？ |
| 2025 | [NEO: Saving GPU Memory Crisis with CPU Offloading for Online LLM Inference](https://proceedings.mlsys.org/paper_files/paper/2025/hash/66a026c0d17040889b50f0dfa650e5e0-Abstract-Conference.html) | MLSys 2025 | **[problem]** 在线批处理在权重常驻后仍可能被 KV 显存限制，空闲计算单元无法接更多 Decode。<br>**[gap]** 每步将 KV 搬回 GPU 会撞上 PCIe，固定把请求送 CPU 又会让慢侧拖住整个批次。<br>**[approach]** NEO 把部分请求的 KV 与其注意力一起留在主机，用非对称流水和负载感知调度协调两侧。<br>**[evidence]** §5 在 AWS T4/A10G 和 H100 测试中，相近延迟下对 GPU-only 的吞吐峰值改善分别为 7.5×、26% 和 14%。<br>**[takeaway]** Fig. 9 中短输出时，挪部分请求去 CPU 反而可能慢于 GPU-only SwiftLLM；Fig. 10b 的双 H100 上是 SwiftLLM 基线比 vLLM 少 8.8% 吞吐，不能把前述 offload 倍率直接套给 vLLM。 |
| 2026 | [Efficient, VRAM-Constrained xLM Inference on Clients](https://proceedings.mlsys.org/paper_files/paper/2026/hash/7cd265ae802235b8d5778a4a96ff22dd-Abstract-Conference.html) | MLSys 2026 | **[problem]** VRAM 很小的桌面/笔记本运行大模型和长上下文时，按层卸载可能让大片参数或状态搬运无法与执行重叠。<br>**[gap]** 固定 GPU 层数、只卸载 MoE FFN 或把 VLM 全驻留都可能在紧预算下退化。<br>**[approach]** 以 pipelined sharding 联合规划 CPU/GPU 模型分片与流水，单独使用 uKV 解决 KV 预算。<br>**[evidence]** MLSys 正式稿 Fig. 2 的客户端 cli3、batch 1、Qwen-235B/64K 对 llama.cpp 相同 VRAM 预算的 TPS 峰值 30×，该组跨测例平均 3.7×。<br>**[takeaway]** 30× 来自特定严重受限形状，不是一般机器收益；VLM 显存和 batch 吞吐为不同测试。 |

##### 按神经元、层、张量还是页安排驻留？

**同题辨析** · Kairox 跟随热度，层级与张量规划控制驻留，UMLoad 管文件后备页。粒度更细可能省流量，也会增加调度、缺页和映射成本。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [Kairox: Adaptive GPU-CPU Hybrid LLM Inference via Online Neuron Balancing](https://www.usenix.org/conference/osdi26/presentation/jiang-yapeng) | OSDI 2026 | **[problem]** 紧显存本地推理中，激活稀疏模型的 MLP 热神经元会随上下文变化，静态放置易让 CPU 过载。<br>**[gap]** 随 miss 立即把所有新神经元搬到 GPU 又会造成过多一次性传输，动态收益被 reload 吃掉。<br>**[approach]** Kairox 根据在线热度与 CPU/GPU 负载调整 neuron 缓存，延迟搬入短期未复用权重并异步传输。<br>**[evidence]** §9 的 RTX 3080 Ti/4090 本地 batch 1 对照比较 llama.cpp、PowerInfer 等；Fig. 10 的静态 TAM 消融相对直接搬入将 reload latency 降约 1.8–2.2×。<br>**[takeaway]** 消融量的是 reload，非总 tok/s；依赖适用的激活稀疏模型，不能外推到任意 dense LLM。 |
| 2026 | [Layer-Wise CPU-GPU Scheduling for LLM Inference on Memory-Limited Consumer GPUs](https://doi.org/10.1007/978-3-032-35251-4_21) | Euro-Par 2026 | **[problem]** 消费级单卡 batch 1 decode 时逐层加载超显存权重，让 PCIe 等待支配延迟。<br>**[gap]** 纯 GPU 按需拉权重或只切 CPU/GPU 层，未主动安排 CPU 执行为下一次 H2D 创造重叠窗口。<br>**[approach]** 离线标定每层计算与传输，以驻留/流式 GPU/CPU 三种层模式安排循环，Prefill 则全 GPU。<br>**[evidence]** [作者稿 Figs. 6–7](https://arxiv.org/html/2611.01393) 的桌面 CPU/GPU、256 入/32 出下，OPT-30B 相对 SplitGen 快 1.5×，Llama2-70B 则延迟高 22%；前者隐藏了 99.6% 的传输，后者的传输几乎全部暴露。<br>**[takeaway]** 负收益来自 host 内存压力与时序不稳，不能用在小模型测出的重叠率预测大模型。 |
| 2026 | [Automated Tensor Scheduling for Hybrid CPU-GPU LLM Inference on Consumer Devices](https://arxiv.org/abs/2607.10183) | arXiv 2026 (preprint) | **[problem]** 同一层的张量对 GPU 的耗时收益差别很大，静态整层 CPU/GPU offload 会把显存花在不该常驻的张量上。<br>**[gap]** 固定策略忽略 prefill/decode 窗口变化，多发 copy 也可能串在同一个 copy engine。<br>**[approach]** ATSInfer 以张量为单位放置，再用动态规划决定按负载晋升哪些权重、何时传输，与 CPU 异步执行协调。<br>**[evidence]** §5 Fig. 15 的 Qwen3-14B、RTX 3060、1024 入/128 出消融显示，Decode 的主要收益来自异步与动态迁移，静态放置贡献较小。<br>**[takeaway]** 该 RTX 3060 上 TPOT 约 40 ms，重算策略约 9 ms、重建图约 7 ms；实现以 15% 阈值和至少 5 个近期 TPOT 的间隔限频，不是逐 token 重排。 |
| 2026 | [UMLoad: Fast On-Demand Model Loading on Unified Memory Architecture](https://arxiv.org/abs/2611.04253) | arXiv 2026 (submitted Nov 3; v2 revised Nov 4) | **[problem]** UMA 虽共享物理内存，照搬独显 loader 仍重复拷已在内存的权重，并同步清零大块运行时内存。<br>**[gap]** 流水 loader 只能重叠部分传输，普通零拷贝共享又可能破坏独立写语义。<br>**[approach]** UMLoad 将文件后备页移交给 GPU，CPU 将来访问再重建，并由 GPU 与 CPU 流水完成分配页清零。<br>**[evidence]** [§7.1 Fig. 8、Table 2](https://arxiv.org/pdf/2611.04253#page=9) 对各平台可运行配置取均值：Intel/AMD/Jetson 的加载时间较流水基线分别低 62.7%/19.9%/22.3%，而不是把相对 vanilla 的最大值 71.9% 当成相对流水收益。<br>**[takeaway]** AMD/Jetson 的原生 Qwen2.5-7B loader 因瞬时峰值内存不足未跑通；这说明容量边界，不能记作有限倍率，更不能当成稳态 decode 加速。 |

#### 边云协作与移动 SoC 运行时

跨设备 pipeline、分支推测和片上硬件各有带宽与响应约束，不套数据中心模型。

##### 移动 SoC 如何按硬件状态决定执行路径？

**同题辨析** · ExecuTorch 给出导出与后端边界，HeteroInfer 测形状，ShadowNPU 预测重要性，UniExit 调退出点。记录不支持的算子回退和热稳定后质量。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [ExecuTorch - A Unified PyTorch Solution to Run ML Models On-Device](https://proceedings.mlsys.org/paper_files/paper/2026/hash/236f915dd02af4f11927f67330b21d4b-Abstract-Conference.html) | MLSys 2026 | **[problem]** 从 PyTorch 落到手机、嵌入式和不同芯片时，不同后端编译图、权重格式与内存生命周期难以复用。<br>**[gap]** 前端导出或单平台 runtime 本身不足以覆盖多后端执行与部署前数值验证。<br>**[approach]** ExecuTorch 统一 torch.export/AOT 图表示，按硬件把子图委托给 XNNPACK、Vulkan、Qualcomm 等后端。<br>**[evidence]** 正式稿 App. C.9 Table 2 的 Galaxy S25 Ultra 上，GS32 Qwen3-0.6B 的 QNN Prefill 1463–1542 tok/s 对 XNNPACK 717–733，但 Decode 61–62 对 72–73 tok/s。<br>**[takeaway]** 同框架配置覆盖多平台不意味着各后端性能可互换，比较要匹配量化、delegate 与算子覆盖。 |
| 2025 | [Characterizing Mobile SoC for Accelerating Heterogeneous LLM Inference](https://doi.org/10.1145/3731569.3764808) | SOSP 2025 | **[problem]** 手机 SoC 上 GPU/NPU 共享内存也不代表共享调度，NPU 静态 shape 和同步可能吞掉协作收益。<br>**[gap]** 额外搬运或把整层一律给 NPU，在 Decode 的小 matvec 和动态输入上容易失去优势。<br>**[approach]** HeteroInfer 按实测张量 shape 切权重或激活，再做阶段感知的 GPU/NPU 工作分摊和快速同步。<br>**[evidence]** [作者稿](https://arxiv.org/html/2501.14794) §5 Fig. 12 在 Snapdragon 移动设备、Llama-7B 多轮对话中，Hetero-tensor 相对 MNN/llm.npu 的端到端延迟分别快 2.06×/3.40×。<br>**[takeaway]** 端侧 float 支持、同步实现和散热共同决定结果，不能把移动 NPU 的分工直接套到 Ascend 服务。 |
| 2026 | [ShadowNPU: System and Algorithm Co-design for NPU-Centric On-Device LLM Inference](https://doi.org/10.1145/3745756.3809205) | MobiSys 2026 | **[problem]** 手机整数 NPU 算全精度注意力难保质量，全部回到 CPU/GPU 又占用 UI 或其他应用资源。<br>**[gap]** 直接量化全注意力对激活分布敏感，固定块稀疏也可能丢重要 token。<br>**[approach]** ShadowNPU 用 NPU pilot 预测 token 重要性，让 CPU/GPU 只算选中项并以 attention head 流水重叠。<br>**[evidence]** [作者稿](https://arxiv.org/html/2508.16703) §5 Fig. 10–11 的 MI14、一颗中核预算下较 C/G-Full 单注意力最多快 6.9×、端到端最多 4.5×；Table 6 平均质量低 0.4 pp。<br>**[takeaway]** 对照受明确定义的资源上限，近似稀疏不是无损，不能把 kernel 倍率称为整体加速。 |
| 2026 | [UniExit: A Unified Latency-Aware Early-Exit Runtime for Heterogeneous Edge AI](https://arxiv.org/abs/2611.09159) | arXiv 2026 (Nov 6 preprint; SenSys 2027 acceptance **author-claimed**) | **[problem]** 手机和边缘 GPU 的动态频率/竞争会使固定 early-exit 的耗时预估失效，导致错过截止时间。<br>**[gap]** 每层都运行候选输出头会多算，且静态 profile 不能反映分享算力后下一阶段的花费。<br>**[approach]** UniExit 先用当前硬件状态和剩余预算预测到下个可用出口的时间，再决定是否运行当前位置出口头。<br>**[evidence]** [§7 Table 7](https://arxiv.org/pdf/2611.09159#page=12) 的 WikiText-103 动态 DVFS 下，加预测失准回退后，Orin Nano 的截止时间达标率从 92.82% 到 97.41%，Xavier NX 从 90.72% 到 96.46%。<br>**[takeaway]** 该消融不是生成输出质量等价，边云 CNN 测试也不是云 LLM 性能。 |

##### 多设备协作如何处理提案、通信和共享历史？

**同题辨析** · ALSpec 和 PipeSD 依赖可重叠的候选计算，EdgeTP 切模型，CrossInfer 绑定历史版本。高 RTT 对逐层同步与一次交接的影响不同。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2025 | [Attention-Level Speculation](https://proceedings.mlr.press/v267/cai25g.html) | ICML 2025 | **[problem]** 长上下文 decode 的注意力随上下文增长，继续加 TP 卡缩减 attention 时会撞上同步开销。<br>**[gap]** 只把 attention 分离串行算仍在关键路径，直接接受近似 output 又损失质量。<br>**[approach]** ALSpec 并行算精确与近似 attention，先用近似输出推进后续层；按层比较两者的相对 L2 误差，低于阈值则保留，否则退回精确输出并重算。<br>**[evidence]** [PMLR 正式稿](https://raw.githubusercontent.com/mlresearch/v267/main/assets/cai25g/cai25g.pdf) §5.2 的 8×Tenstorrent N150、Llama3.1-8B，在 96K/87.5% 命中点相对全 TP 的估算单用户吞吐为 1.65×。<br>**[takeaway]** 芯片 kernel profiling 不含主机 dispatch；A100/H100 的正确性模拟另外测，近似验证不是逐 token 无条件等价。 |
| 2026 | [EdgeTP: Enabling Distributed Full-size Large Language Model Inference on Edge Devices with Tensor Parallelism](https://doi.org/10.1109/2575-8411.2026.00134) | ICDCS 2026 | **[full-text pending]** [ICDCS 议程](https://icdcs2026.icdcs.org/program/main-technical-sessions/)确认设备侧 TP 论文；同组随后发表了增加作者的 [IEEE Transactions on Computers 论文](https://doi.org/10.1109/TC.2026.3733643)，是另一 DOI，不能用期刊的设备或数字填补会议正文的空缺。<br>**待核问题** 会议版的设备数、分片轴、链路及每步同步次数是什么？需和后续期刊实验分开。 |
| 2026 | [PipeSD: An Efficient Cloud-Edge Collaborative Pipeline Inference Framework with Speculative Decoding](https://proceedings.mlr.press/v306/han26k.html) | ICML 2026 | **[problem]** 边缘 draft 和云端 verify 一轮一等时，网络 RTT 抵消了投机解码的计算收益。<br>**[gap]** 每 token 通信或固定树批大小难同时适应边端性能与带宽变化。<br>**[approach]** PipeSD 把 draft token 分批传输与后续 draft 生成重叠，按通信/计算状态选择批边界与阈值。<br>**[evidence]** [§5 Tables 1、6](https://arxiv.org/pdf/2605.13319#page=8) 的实机场景 1（ThinkBook Ultra 9→A800，上行 20 Mbps），HumanEval 每个已接受 token 的平均时间为 194 ms（Vanilla）、164 ms（仅流水＋定长）、147 ms（无流水＋双阈值）、129 ms（两者都有）。<br>**[takeaway]** 2.16× 峰值来自 GSM8K 场景 3：在同一笔记本注入延迟模拟 IoT，并非真机 IoT 测量；Table 2 的焦耳数也只计云 GPU。 |
| 2026 | [Shared Context, Separate Engines: Streaming Vision–Language Inference on Edge SoCs](https://arxiv.org/abs/2610.35309) | arXiv 2026 (preprint; Oct 27 announcement) | **[problem]** 边缘视频连续到帧而问答异步加入，单引擎可能被新帧或长回答堵住，使短查询 TTFT 恶化。<br>**[gap]** 两个引擎独立维护上下文会重算或读到不同版本，简单并发无法保证可消费状态。<br>**[approach]** CrossInfer 将查询绑定到到达时已发布的历史版本，每个回答独占其后缀；M4 Max 可让 Metal 做 query prefill，把 KV、位置与末步 logits 交给 CPU 采样首 token 并继续 decode，GPU 回去摄入新帧。<br>**[evidence]** §5 的 M4 Max、Qwen2.5-VL-3B、32 帧 1 fps、128-token 回答，相对已有 context reuse 的 GPU-only 对照 P95 TTFT 3.56→0.86 s，整答 P95 仅降 20%。<br>**[takeaway]** [v5 §§3.2–3.3、5.2](https://arxiv.org/pdf/2610.35309v5) 的这条 live stream 请求吞吐只增 9.3%；另一个已有积压的实验最高增 35%，不能用积压峰值预测实时问答。 |
| 2026 | [Edge-Authored, Cloud-Advised: Sparse Candidate Guidance for Collaborative LLM Decoding](https://arxiv.org/abs/2612.18531v1) | arXiv 2026 (preprint) | **[problem]** 端侧保留本地策略与 token 提交权时，怎样利用云模型的候选而不把裁决也交给云端？<br>**[gap]** 云端替端侧续写无法看到本地约束，而传完整词表仍不能消除同步轮次。<br>**[approach]** SCCG 将云端未来位置的 top-m 候选及分数打包成非绑定 logits 偏置，端侧仍在全词表上选择并提交。<br>**[evidence]** [v1 Table 2](https://arxiv.org/pdf/2612.18531v1#page=6) 的 Multi-News 身份粗化规则下，SCCG-Prob 合规率 74.0%，低于 Edge-only 81.0%；另在 [200 个 MS MARCO 样本](https://arxiv.org/pdf/2612.18531v1#page=7)上用两张 A100 分测处理时间，三种变体每百个端侧输出 token 需 16.90–19.01 轮并传 12.16–13.70 KiB 双向净载荷，5 Mbps/120 ms 无重叠模拟中约 99% 的网络增量来自 RTT。<br>**[takeaway]** 小包与少往返是两个目标；端到端网络结论是模拟，不是实机延迟、无损解码或隐私保证。 |

#### 非常规硬件与算子级分片

把商用设备实测、性能模型和架构模拟明确拆开。

##### 非常规硬件如何切分算子与解码工作？

**同题辨析** · MeshRT 静态安排片上事件，HELIX 以兼容图分配任务，HeteroLLM 随序列长度改回 GPU，PUD-LLM 引入近似修正。先分出硬件映射和算法改动，再看误差。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [MeshRT: Compile-Time Governed Wafer-Scale Runtime for Low-Latency High-Throughput Inference](https://doi.org/10.1145/3830418.3843856) | SOSP 2026 | **[problem]** 晶圆级多核推理的流水很快，但线上混批、MoE 和动态 KV 状态难写进静态核间计划。<br>**[gap]** 每次运行时决策都回主机或做全片同步会损失低延迟，完全固定 batch 又利用不足。<br>**[approach]** MeshRT 将事件与重配置安全点编进每核 schedule，片上传递请求描述并异步重复调度。<br>**[evidence]** [作者稿 §§6.1、6.4 Fig. 10](https://arxiv.org/pdf/2611.08508v1#page=12) 的4K context、micro-batch 1 同映射对照，作者用实机组件周期合成 Qwen3.5-9B（2 晶圆）与 GPT-OSS-20B（4 晶圆）指标：治理相对静态 WaferLLM 分别多 40 μs（9.5%）与 25 μs（7.6%）/步。<br>**[takeaway]** 35B/120B 是用双晶圆组件数据投影到 6/8 晶圆，H200 集群则由单个数据并行实例理想线性外推；这些吞吐与功耗预算不能当作整机端到端实测。 |
| 2026 | [HELIX: HEterogeneous LLM Inference with FleXible and Fine-Grained Partitioning](https://arxiv.org/abs/2611.06513) | arXiv 2026 | **[problem]** 异构加速器的最优拆分细至子算子，固定 Attention–FFN 边界会错过 mixer 或投影。<br>**[gap]** 硬编码 A/F 放置或逐算子贪心都忽略 residual 依赖、两卡显存和搬运代价。<br>**[approach]** HELIX 以 torch.fx 形成带依赖的设备兼容 DAG，按容量、profile 和跨设备代价用动态规划选择分片。<br>**[evidence]** §7.2 Fig. 5 的 H100+3DCIM 模型评估中，Bamba 9B 在小 batch 的细粒度划分相对 A/F 快约 1.7–3.2×，测量单位为单 decode step。<br>**[takeaway]** 这是 profile 与建模的设备组合，不是实机服务 SLO；不要与同名 ASPLOS 2025 GPU 集群 Helix 混淆。 |
| 2026 | [Accelerating LLM Decoding with In-DRAM Parallelism](https://arxiv.org/abs/2611.02401) | arXiv 2026 | **[problem]** batch 小的 decode 反复搬权重，DRAM 内并行可省 I/O，但 bit-serial 某些投影仍限制速度。<br>**[gap]** PUD 基线没有充分利用不同列或不同 bank 的并行，直接扩大并行又受同 token 依赖限制。<br>**[approach]** PUD-LLM 按层相似性先预测投影再近似修正，以 SIMD/MIMD 两种映射让计算藏进读取。<br>**[evidence]** Fig. 13 的性能仿真在 Gemma-12B/m-PUD 相对基础 PUD 最高 1.41×，并用 WikiText-2 限制相对量化对照的 PPL 上升不超过 5%。<br>**[takeaway]** [§5、Figs. 13–14](https://arxiv.org/pdf/2611.02401#page=8) 中 Gemma-12B 的 QKV 与 gate/up 原占 54.6%，局部快 2.13×，其余不变才得到约 1.41×；分母仅含 Transformer blocks，不含 embedding、末层归一化、LM head 和采样。 |
| 2026 | [HeteroLLM: Efficient Deployment Framework for Fine-grained Disaggregated LLM Inference](https://arxiv.org/abs/2612.15731) | arXiv 2026 (v1 preprint) | **[problem]** 稀疏注意力中的索引和筛选占用 GPU，但拆出这些步骤会增加跨设备数据交换。<br>**[gap]** 固定让 FPGA 处理筛选，超长序列下可能比全 GPU 更慢。<br>**[approach]** 在稠密算子留在 GPU 的前提下，以测量与代价模型决定 DSA 索引或 LServe 页评分、筛选是否交给 FPGA。<br>**[evidence]** Figs. 8–9：AMD MI210 与 U55C 组合在稀疏注意力工作负载上较 GPU 基线几何平均加速 1.13×，DSA 从 512K、LServe 从 1M 起回退到 GPU。<br>**[takeaway]** 这是特定设备组合的切换点，要把候选规模、筛选和跨设备交接一起重测。 |
