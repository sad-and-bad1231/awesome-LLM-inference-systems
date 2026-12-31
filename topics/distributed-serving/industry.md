<a name="分布式推理与-pd-分离--工程实现"></a>

# 分布式与分离式服务 · 工业实现

[← 专题入口](../distributed-serving.md) · [组织与固定平台](platform.md) · [研究问题与论文](papers/README.md)

[CPU 跑两个副本](platform.md#先让两个副本接单) · [固定平台实验](platform.md#固定平台实验) · [并行组](#并行组里的请求怎样执行) · [交接](#follow-a-request-through-pd-route-reserve-transfer-admit) · [故障](#故障后谁还能继续出字) · [企业](#industry-practice--engineering-developments) · [多轮选路](#多轮请求跑得更快是放行时机变了还是选对了副本)

**解码端已有前 128 个 token 的 KV。输入长 129，最后一个位置还要从另一张卡拉取吗？**

要看传输目标。固定版 Ascend V1 对普通布局还会申请加载，对需要截尾的布局则把最后一个位置留给本地计算。[两条路径](#从-p-返回到-d-第一次执行)的解码起点可能相同。分辨两者要看实际读取列表。

从[缓存页](../kv-cache-memory/industry.md)走到两个独立副本。A 有前缀却在排队，B 空闲但要重算。把续轮分别送到 A 和 B，记录少算了多少 token、原有流多等了多久。这一步只改变请求去向。

再把同样两张卡改成一张预填充（P）、一张解码（D）。长输入不再直接挤占另一张卡的解码步，但多了一次 KV 交接，闲置容量也未必能互借。用两个开启分块预填充的共置副本作对照，固定精度、到达、前缀和输出长度，比较每秒完整返回且首字时延（TTFT，客户端首个有效输出）与后续生成时延均达标的请求，另报拒绝、断流与排空。



## 首字变慢，先看哪一步

给一条请求串起 `业务 ID → 尝试号 → P/D 实例及各自引擎请求号 → DP rank → step / 层 / 组`。从最后一个已确认的动作往下查。

| 最后看到什么 | 下一处看哪里 |
|---|---|
| 代理选中实例 | 确认实际 DP 副本、队列、本地前缀和页预算。发回 HTTP 200 还要验流尾 |
| D 已拿页，没读数据 | 查缺块、远端元数据和端口队列。若没有缺块，可能只需通知 P 清理 |
| 数据已到，D 仍未计算 | 查最后一个必需 rank、格式转换、失败集合、调度槽和第一次前向 |
| 首步已发出，下一次出字晚 | 查慢 rank 前一算子、归约、专家交换和相邻流水段。用已交付 token 核对重试、迁移与故障 |

**专题分工。** 页面是否命中、哪些历史必须保留，归 [KV](../kv-cache-memory.md)；状态已就绪后，哪条请求先占 step 的 token/slot，归 [Runtime](../runtime-scheduling.md)。这里关心的是跨哪个 rank/设备/实例、移动了什么、何时才可消费；同一请求往往要连读三页。

<details>
<summary>按症状找对照实验与研究问题</summary>



## Overview & principles

Distributed inference changes physical placement of computation and state. TP/PP/EP/CP, disaggregation, KV transfer and topology interact with communication, load imbalance and failure recovery; evaluate goodput and cost, not just aggregate throughput.

### Locate the bottleneck before choosing a parallelism strategy

### 对照相似症状，再选并行方式

先标出**什么状态留在谁手里，下一步在等谁**。TP 组共同执行一层，PP 阶段传相邻层的激活，CP 分片序列并合并注意力结果，P/D 则在两个引擎之间交接一份可继续解码的状态。四者都可能在 trace 上出现“等通信”，但修复路径不同。下表是论文的另一种读法，不另建一份书目。

| 观察到的症状 | 怎样排除最相似的另一种原因 | 该读哪组工作 |
|---|---|---|
| **卡加倍，短 decode 反而变慢。** 是算子变小、链路传得慢，还是某个 rank 来得晚？ | 在同一 batch、相同 token 位置上对齐各 rank **上游最后一个 kernel → 同一 collective → 下一消费者**。多数 rank 先到、一个 rank 晚到，先查慢 rank 上游；近同时到达且传输时间随 payload 或映射改变，再查互连。比较相同物理卡数下一个宽 TP 与多个窄 TP 副本，另报每请求 ITL 和全机 goodput。 | [TP 与 fabric](papers/01-parallelism.md#reduce-tp-communication-or-map-execution-onto-the-fabric)；若空白只在相邻 stage 间出现，转 [PP 气泡](papers/01-parallelism.md#keep-pipeline-stages-and-microbatches-busy)。 |
| **长历史续写，TTFT 随节点数改善，短续写却不改善。** | 固定完整历史长度，独立扫未缓存后缀；再固定后缀扫历史。新 Q 短时比较传 Q、归并部分注意力与移动大块历史 KV，不把偏离全局注意力语义的方法当等价 CP。 | [Pass-Q/Pass-KV、LoongServe 与近似方法](papers/01-parallelism.md#distribute-long-context-attention-and-manage-sequence-shards)：前者解决固定上下文下搬什么，后者还解决谁可借出算力、弹性重分片搬多少。 |
| **长 prompt 把别人的 token 间隔拉长；拆 P/D 后 P 排队或 D 空等。** | 先以同卡数的 chunked 共置为对照，固定请求到达、前缀热度和输出长度，区分 prefill 干扰、静态配比错误和交接开销。若 D 无余量，借 D 做 prefill 可能以更差 ITL 换 TTFT。 | [DistServe、Splitwise](papers/README.md#foundations)分别关心双 SLO 容量和阶段设备成本；[阶段借用](papers/02-disaggregation-1.md#isolate-prefill-and-decode-without-freezing-capacity)与 [EcoServe](https://www.usenix.org/conference/osdi26/presentation/du)的少搬运路线不是同一方案。 |
| **链路没打满，D 已预留页却迟迟没有 token。** | 分开量等分配、等地址/布局、复制、等其余 rank 和可运行后排队。用可用页数、在途字节、每个 rank 最后完成时刻区分容量、传输与状态可消费三种阻塞。只升级网卡不会缩短“第一笔还未提交”的空隙。 | [交接与恢复](papers/03-transfer.md#pd-交接前缀恢复与迁移)、[远端显存与活跃 KV 访问](papers/03-transfer.md#远端显存与活跃-kv-访问)。一次交接按请求付费，远端注意力则可能每层、每个 decode step 都付费。 |
| **Attention rank 空闲而专家侧落后；或换卡型后流水头尾速度失配。** | 前者按 dispatch→各专家计算→combine 对齐最慢分支，区分 token 倾斜和跨域链路；后者先按设备测本地 stage 服务率，再检查跨设备 layout 转换、复制及两侧排队。不能用平均卡利用率代替其中任一项。 | [Attention/FFN 拆分](papers/02-disaggregation-1.md#separate-attention-from-expert-or-other-compute)、[异构放置](papers/05-heterogeneous.md#异构集群放置pd-配比与跨芯片-kv-交接)。谁被路由到哪个专家属于 [MoE](../moe-sparse-execution.md)。 |
| **副本已启动，长请求仍没续上。** | 分别打点：最后一个源端可见 token、源页可释放、目标端首个新增 token、恢复目标吞吐。冷启动看权重/执行图；有状态迁移还须核已提交 token 边界、KV 或循环状态与追赶日志。提前通知下成功迁移不是无预警丢卡恢复。 | [副本冷启动](papers/04-fleet-1.md#权重执行图与副本冷启动)、[请求连续性](papers/04-fleet-1.md#请求连续性迁移和局部故障)：SpotServe、DéjàVu、GDNShift 分别依赖通知窗口、冗余状态与追赶机制。 |

</details>



## 沿一条请求读开源实现

### 上游与跨平台资料

**先沿固定版走一遍。** [vLLM 0.32.0 + Ascend 0.32.0rc1](platform.md#固定平台实验) 用 `MooncakeConnectorV1`。另查 Ascend `51133d99` 的 CI 配对 Core `49130c54`。下文 CPU 复核仅调用 Python 分支或回放记录，设备数据均标明原出处。

<details>
<summary>固定提交、候选版、CI 配对与旧快照的时间范围</summary>

开发版取北京时间 2027-01-01 凌晨核对的源码快照。历次标注为「main 快照」的用例保留原提交，以各链接的 SHA 为准。

| 读哪套实现 | 可以核对什么 |
|---|---|
| [固定组合](platform.md#固定平台实验) | [vLLM v0.32.0](https://github.com/vllm-project/vllm/releases/tag/v0.32.0) + [vLLM-Ascend v0.32.0rc1](https://github.com/vllm-project/vllm-ascend/releases/tag/v0.32.0rc1)，下文固定版源码分别锁到 `5df63a72`、`24487f4f`。用它复核原实验。 |
| Ascend 候选版 | [v0.35.0rc1](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc1/docs/source/community/versioning_policy.md#L20-L28) 和 [rc2](https://github.com/vllm-project/vllm-ascend/releases/tag/v0.35.0rc2) 都配 Core 0.35.0、Mooncake 0.3.14.post1。[版本表](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/docs/source/community/versioning_policy.md#L24-L29) 中 CANN 基础镜像从 `9.3.0_20261203200000` 变为 `9.3.0_20261222201300`，rc2 另锁 ops-transformer 20261217 构建。 |
| 上游开发版 | Core [`051b29b9`](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/distributed/parallel_state.py#L2313-L2322) 与 [v0.36.0](https://github.com/vllm-project/vllm/releases/tag/v0.36.0) 分开读。Ascend [`51133d99` 的主线 CI 锁定](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/.github/vllm-main-verified.commit#L1) 为 Core `49130c54`，[发布对照标签](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/.github/vllm-release-tag.commit#L1) 为 `v0.36.0`。CI 结果只覆盖对应提交。复现时分别记录 CI 配对、发布依赖与本机安装。 |

以下保留早期设计和 12 月的独立快照。后续 PR 状态核至北京时间 2026-12-30 清晨。[Ascend v0.35.0rc1 的配套表](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc1/docs/source/community/versioning_policy.md#L20-L28)列的是 vLLM 0.35.0、CANN `9.3.0_20261203200000` 和 Mooncake 0.3.14.post1。下文 vLLM 0.36.0 与 Mooncake 0.3.15-rc1 分开读，实验仍用本页[固定组合](platform.md#固定平台实验)。

## Open-source ecosystem

- **Ascend serving:** [vLLM-Ascend P/D design (v0.27.1rc)](https://docs.vllm.ai/projects/ascend/en/v0.27.1rc/developer_guide/Design_Documents/disaggregated_prefill.html) distinguishes decode-side pull from prefill-side layerwise push. That version’s asymmetric TP path requires prefill TP to be a larger integer multiple of decode TP; the guide does not support mixing A2 and A3 across the two stages.
- **Ascend communication:** [CANN 9.1 HCCL `Iterate`](https://www.hiascend.com/en-sg/document/detail/en/CANNCommunityEdition/910/API/ascendcopapi/docs/en/api/SIMD-API/advanced_api/hccl_communication/HCCL-Kernel/Iterate-99.md) exposes per-step buffers for supported collective algorithms, so compute can be pipelined with communication at finer granularity. This specific API is documented for Atlas A3, not Atlas A2 or Ascend 950.
- **GPU comparison:** [vLLM disaggregated prefill](https://docs.vllm.ai/en/stable/features/disagg_prefill/) and the [NIXL compatibility matrix](https://docs.vllm.ai/en/stable/features/nixl_connector_compatibility/) show how KV layout and model architecture constrain P/D: replicated MLA KV does not use head splitting under heterogeneous TP. [llm-d](https://llm-d.ai/docs) is a deployment reference; [DeepEP](https://github.com/deepseek-ai/DeepEP) covers MoE token dispatch and combine, a different path from P/D KV transfer.
- **NIXL / UCX:** [v1.6.0](https://github.com/ai-dynamo/nixl/blob/v1.6.0/src/plugins/ucx/ucx_backend.cpp#L42-L54) leaves scatter-gather list (SGL) offload disabled by default. On [main after #2988](https://github.com/ai-dynamo/nixl/blob/4b74414130ace44e5b0018a544f9c283777435ae/src/plugins/ucx/ucx_backend.cpp#L51-L74), builds with SGL headers default to on, but failover error handling or a loaded UCX older than 1.24 forces [ordinary transfers](https://github.com/ai-dynamo/nixl/blob/4b74414130ace44e5b0018a544f9c283777435ae/fern/docs/pages/user-guide/backends/ucx.md#L63-L67) even with SGL requested. Check the runtime library and error mode before attributing a change in submission overhead to the NIC.

</details>

### 并行组里的请求怎样执行

**网关选实例。** 固定 Ascend 示例的 [`handle_completions_impl`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/examples/disaggregated_prefill_v1/load_balance_proxy_server_example.py#L1074-L1087) 用请求体字节数估负载。[`assign_instances`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/examples/disaggregated_prefill_v1/load_balance_proxy_server_example.py#L982-L1032) 先选 P，等 P 返回再选 D，只转交非空的 `kv_transfer_params`。打开 `--enable-prefill-affinity` 后，[`X-Session-Id` 或消息首轮](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/examples/disaggregated_prefill_v1/load_balance_proxy_server_example.py#L231-L257) 可[绑定 P](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/examples/disaggregated_prefill_v1/load_balance_proxy_server_example.py#L398-L427)，D 仍按负载选。P、D 各一实例且 DP1 时，没有副本选择可比较。

**引擎客户端选 DP rank。** [异步多进程客户端](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/core_client.py#L155-L167) 在外部均衡时每个 DP rank 有自己的客户端。走内部均衡时，[`DPLBAsyncMPClient.get_core_engine_for_request`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/core_client.py#L1642-L1697) 先沿用在途流的绑定，再看指定 rank、特殊 pooling 路由。普通新请求才逐个打分，[CI 配套 Core](https://github.com/vllm-project/vllm/blob/49130c548905a096cc70e91a16de356e1ac4b834/vllm/v1/engine/core_client.py#L1938-L1999) 与[主线](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/engine/core_client.py#L1938-L1999) 也保留这条路径。分值取下式的最小者，平分时从轮转起点扫描。

```text
score = max(client_count × 本客户端发往该引擎的在途请求数, waiting + running)
        + 6 × waiting × max(0, kv_cache_usage - 0.5)
```

CPU 复核时，每次重建单客户端空在途表。A 等 1 跑 3，B 等 0 跑 5。A 的 KV 占用从 50% 调到 75%，得分从 4 变成 5.5，选址由 A 翻到 B。同一在途 ID 再指定另一 rank，仍返回原绑定。选完后客户端已把本地等待数加上 `client_count` 并轮换起点，所以不能用同一份旧快照解释一批连续决策。评分不含请求级前缀命中量。

**一个副本内哪些卡要一起完成？** 张量并行（TP）把同一层切给多卡，常在层内通信。流水线并行（PP）按层分段，一个请求仍需走完各段，要看并发批能否填满流水线。数据并行（DP）分请求，专家并行（EP）分专家，两个 DP rank 的请求可能去同一张卡找专家。上下文并行（CP）再按位置拆长序列，预填充看 PCP，解码看 DCP。双卡 1P1D 各自 TP1，先跳到[交接](#follow-a-request-through-pd-route-reserve-transfer-admit)。扩展并行度再查下表。

| 路径 | 从调用处跟到实际数据 | 优先检查 |
|---|---|---|
| TP | [`RowParallelLinear.forward`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/model_executor/layers/linear.py#L1762-L1783) 在局部 GEMM 后仅当 `reduce_results` 且 TP>1 才调用 [`get_tp_group().all_reduce`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/distributed/communication_op.py#L12-L14)。[`GroupCoordinator`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/distributed/parallel_state.py#L724-L750) 经自定义算子或直接转给设备通信器。 | 先核模型是否用这层、有无融合或延迟归约，再按组名和消息字节对齐每个 rank 的上一算子、归约和下一消费者。 |
| PP | [GPU worker](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu_worker.py#L1302-L1356) 与 [Ascend worker](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/worker.py#L874-L924) 在下一步前等上一笔发送，非首级有 forward 时异步接收 `AsyncIntermediateTensors`，非末级转发 `IntermediateTensors`。给定 TP 组时，[默认按元素数能否整除](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/distributed/parallel_state.py#L1067-L1079) 决定是否[切片发送](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/distributed/parallel_state.py#L1195-L1226)、由[接收端 TP 组还原](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/distributed/parallel_state.py#L1332-L1356)。固定 Ascend 的 MRv2 开启 SP 时不传此组。 | 模型交给 PP 的逻辑行数和链路实际搬的切片要分开。先看 hidden states、residual、padding，再量旧发送阻塞和接收后 all-gather。 |
| EP | 固定 Ascend [有 DP 汇总时按最大 token 数选方法](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ascend_forward_context.py#L159-L181)，常规 [`MoECommMethod.fused_experts`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/fused_moe/moe_comm_method.py#L136-L185) 依次做 `token_dispatch`、专家 MLP、带着 `combine_metadata` 做 `token_combine`。[DeepEP](https://github.com/deepseek-ai/DeepEP) 也处理此类 token 交换。 | 同层对齐各 rank 的接收 token 数、MLP 和 combine 到达时间。另查热专家迁移的权重字节。固定版 [LoRA + 多卡 EP](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ascend_forward_context.py#L419-L445) 选 ALLTOALL，[主线](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ascend_forward_context.py#L538-L569) 在 FULL 图或相应捕获中改选 ALLGATHER，某些逐路由归一化组合会直接拒绝。 |

<details>
<summary>画出八卡 TP / PP / DP / EP / DCP 组，定位物理卡和空批</summary>

**先画组。** 常规多进程、非弹性路径从 [GPU 初始化](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu_worker.py#L1664-L1681) 或 [NPU 的 `hccl` 初始化](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/worker.py#L1442-L1466) 进 `ensure_model_parallel_initialized`。在 [`initialize_model_parallel`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/distributed/parallel_state.py#L2135-L2158) 里，把 rank 按外层副本、DP、PP、PCP、TP 排列。固定其余坐标就能读出 TP 对和 [PP 阶段链](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/distributed/parallel_state.py#L2254-L2269)。MoE 的 [EP 组](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/distributed/parallel_state.py#L2273-L2304) 在同一 PP 阶段横跨 DP×PCP×TP，具体是否走专家并行还要查 `enable_expert_parallel` 和算子选择。

- 令 DP2、PP2、PCP1、TP2。rank 0 与 1 做 TP，与 2 接 PP，与 4 在同一 DP 组，所在 EP 组为 (0,1,4,5)。把 rank 4 放到另一台机器，即使所有 TP 对都在机内，专家交换仍可能出机。
- [DCP 复用已有 rank](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/distributed/parallel_state.py#L2216-L2241)。[固定版校验](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/config/parallel.py#L590-L603) 要求 PCP=1 时 DCP 整除 TP，PCP>1 时只允许 1、PCP 或 TP×PCP。把上例改为 PP1、PCP2、DCP4，首个 DCP 组的顺序变为 (0,2,1,3)。检查分片位置要保留这个顺序。

**从 rank 定位物理卡。** [Ascend #28755](https://github.com/vllm-project/vllm-ascend/pull/28755) 合入后，按节点保存[启动时的 `worker-device` 日志](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/worker/worker.py#L699-L705)，拿 executor 报出的全局 rank 反查本地 rank、设备和物理卡。[映射测试](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/tests/ut/worker/test_worker_device_binding.py#L46-L69) 模拟可见卡为 8–15，`npu:2` 对应物理卡 10。映射失败时[省去 `physical_npu`](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/worker/worker.py#L726-L756)。`SIGKILL` 不会触发退出钩子，别等第二条日志。

到 [`DPEngineCoreProc`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/core.py#L2350-L2373) 时，问题变成各 rank 能否一起停止。没有执行请求、本地或全局仍有工作且 executor 未休眠时，空 rank 可跑 `execute_dummy_batch`。该循环[第 1 步及此后规定间隔](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/core.py#L2410-L2427) 才对齐状态。[`sync_dp_state`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/config/parallel.py#L850-L875) 在 CPU 组对两个 int32 求和，分别检查是否有人未完成、是否全员同意暂停。部分 rank 已请求暂停也会保持运行。看见空批先对齐这两个计数，再找占住通信域的真实请求。

</details>

<details>
<summary>从归约追到 NCCL、HCCL 和量化分支，核对采样与阈值</summary>

**同一条 all-reduce 调到了哪里？** 固定版 [`CudaCommunicator.all_reduce`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/distributed/device_communicators/cuda_communicator.py#L362-L446) 会按平台和输入检查对称内存、FlashInfer、自定义归约等路径。走到 [PyNcclCommunicator](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/distributed/device_communicators/pynccl.py#L268-L299) 才能从这条分支直接看到 `ncclAllReduce` 和所用流。若 PyNCCL 缺失、禁用或未返回张量，则复制输入后调用 `torch.distributed.all_reduce`，底层仍取决于进程组。用 [`NCCL_DEBUG=INFO` 与 `NCCL_DEBUG_SUBSYS=INIT,GRAPH,NET,COLL`](https://docs.nvidia.com/deeplearning/nccl/user-guide/docs/env.html#nccl-debug-subsys) 查拓扑和网络选择。按 [NCCL 流语义](https://docs.nvidia.com/deeplearning/nccl/user-guide/docs/usage/streams.html) 标记设备上的完成和消费，CPU 返回只能说明已入队。

固定版 [NPU 平台](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/platform.py#L221-L226) 选 [`NPUCommunicator`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/device_communicators/npu_communicator.py#L38-L62)，常规归约沿[基类](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/distributed/device_communicators/base_device_communicator.py#L249-L252) 进入 HCCL 设备组。看 [msprof-analyze](https://github.com/Ascend/msprof-analyze/blob/6607a546c64534ae2a8061dd5fa3dd5d9abff7f1/docs/en/user_guide/cluster_analyse_instruct.md#L23-L58) 时，Level1 以上采集小通信任务，先查 `analysis.db` 和通信矩阵，缺失值不要填零。[CANN 9.1 HCCL `Iterate`](https://www.hiascend.com/en-sg/document/detail/en/CANNCommunityEdition/910/API/ascendcopapi/docs/en/api/SIMD-API/advanced_api/hccl_communication/HCCL-Kernel/Iterate-99.md) 配合 Prepare 可按算法步骤取得缓冲、交叠计算。[该版支持表](https://www.hiascend.com/document/detail/en/CANNCommunityEdition/910/API/ascendcopapi/docs/en/api/SIMD-API/advanced_api/hccl_communication/HCCL-Kernel/Iterate-99.md)只列 Atlas A3 支持，A2 和 950PR/DT 均不支持。看到 HCCL 事件还需核是否真调用这个接口。

**可复核的阈值。** Ascend 主线 [通信器](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/distributed/device_communicators/npu_communicator.py#L180-L205) 支持 `--additional-config '{"quantized_all_reduce_config":{"enable":true,"quant_dtype":"int8"}}'`。先排除 [FlashComm1/SP 将选项关闭](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ascend_config.py#L1178-L1189)、[设备与 TP 限制](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ascend_config.py#L589-L616)。A2 的 TP2 默认阈值为 [8,388,608 个元素](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/distributed/device_communicators/int8_all_reduce.py#L115-L128)。CPU 调用 [`_skip_reason`](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/distributed/device_communicators/int8_all_reduce.py#L165-L197)，模拟 BF16、组可用、末维 4096，2047 行返回 `below_threshold`，2048 行通过。实际[未命中走普通归约](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/distributed/device_communicators/int8_all_reduce.py#L199-L225)，命中先[按通道做 FP32 MAX，再做 INT8 SUM、反量化](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/distributed/device_communicators/int8_all_reduce.py#L241-L262)。此时要同时检查两笔通信、量化误差和端到端时延。[`QAR-HIT/SKIP`](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/distributed/device_communicators/int8_all_reduce.py#L83-L91) 可在预热和捕获期出现，不能用日志行数推算图回放次数。

</details>

<details>
<summary>Ascend 升级的尺寸、空文本与 MegaMoE 退回条件</summary>

**从两处 rc2 回归理解边界。**

1. [Ascend #27773](https://github.com/vllm-project/vllm-ascend/pull/27773) 记录了 A3、GLM-5.3、TP2/PP2/PCP8、FlashComm1 下的尺寸错误。末个本地 MoE 层每 rank 给出 1024 行，Core 0.35.0 接收方期待 2048 行。[rc2 的 DeepSeek V2 补丁](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/vllm_ascend/patch/worker/patch_deepseek_v2.py#L457-L473) 在要求整行、非空阶段末层走 SP 时，把 hidden states 与 residual [拼起来归集一次再裁 padding](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/vllm_ascend/patch/worker/patch_deepseek_v2.py#L385-L389)。[用例](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/tests/ut/patch/worker/test_patch_deepseek_v2.py#L379-L409) 包含单 token、某 rank 只有 padding 的情况。主线[可保持 SP 分片跨阶段传递](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/patch/worker/patch_deepseek_v2.py#L431-L459)，先核双方约定，不能无条件再聚一次。
2. [Ascend #28061](https://github.com/vllm-project/vllm-ascend/pull/28061) 报告 A3 上 DeepSeek-V4.1 分离式 decode 的空文本和 TPOT 回退。rc2 [在 dense 草稿捷径前检查活动的 MegaMoE](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/vllm_ascend/utils.py#L1716-L1734)。[A2/A3 必须保留 DP 同步的用例](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/tests/ut/core/test_utils.py#L850-L890) 可一路跟到 [`global_bs`](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/vllm_ascend/ops/fused_moe/token_dispatcher.py#L129-L151)。跳过同步会填入容量上界，保留同步才置零，后者才允许把已有 `mc2_mask` 传为 [`x_active_mask`](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/vllm_ascend/ops/fused_moe/moe_comm_method.py#L605-L621)。950 的这条接口要求空掩码。对照时把空输出率与有效请求 TPOT 一起报，避免把错误提前结束记成提速。

取 DP2、PP1、PCP2、TP2，取 EP8 且关闭 LoRA。

**八卡 A2 也有 MegaMoE 入口吗？** Ascend [v0.35.0rc1 的 A2](https://github.com/vllm-project/vllm-ascend/blob/4ec488863837a0b4562a6217c302c3fa96652d9f/vllm_ascend/device/hardware_profile.py#L451-L481) 已开放 CANN MegaMoE 整数量化路径，[950（A5）](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/device/hardware.py#L53-L60) 的 [MXFP 能力](https://github.com/vllm-project/vllm-ascend/blob/3f890258a62f558a234ab4d8b8c9bd4c1223eb41/vllm_ascend/device/hardware_profile.py#L577-L605)仍未授予 A2。[选择器](https://github.com/vllm-project/vllm-ascend/blob/4ec488863837a0b4562a6217c302c3fa96652d9f/vllm_ascend/ascend_forward_context.py#L362-L387)先查融合路径。以 main 的 `enable_fused_mc2=2` 为例，[配置解析](https://github.com/vllm-project/vllm-ascend/blob/3f890258a62f558a234ab4d8b8c9bd4c1223eb41/vllm_ascend/ascend_config.py#L1034-L1051)会探测 `cann_ops_transformer` 并归一为 1，[模型不满足条件](https://github.com/vllm-project/vllm-ascend/blob/3f890258a62f558a234ab4d8b8c9bd4c1223eb41/vllm_ascend/ascend_config.py#L1230-L1237)会把开关降为 0。仅看 `FUSED_MC2` 分不出 [MegaMoE 与 `dispatch_ffn_combine`](https://github.com/vllm-project/vllm-ascend/blob/3f890258a62f558a234ab4d8b8c9bd4c1223eb41/vllm_ascend/ops/fused_moe/moe_comm_method.py#L742-L759)。[main 快照](https://github.com/vllm-project/vllm-ascend/blob/3f890258a62f558a234ab4d8b8c9bd4c1223eb41/vllm_ascend/ascend_forward_context.py#L136-L176)在 A2 无 KV transfer 配置且不融合共享专家时还检查批量。取 `max_num_seqs=16`、无投机、其余条件满足，给[选择器](https://github.com/vllm-project/vllm-ascend/blob/3f890258a62f558a234ab4d8b8c9bd4c1223eb41/vllm_ascend/ascend_forward_context.py#L412-L437)传 16 和 17 个 token，前者可走 MegaMoE，后者退回普通 MC2/ALLGATHER 判断。按上面的 EP8、无 LoRA 配置，普通 MC2 要求至少 16 个 rank，因而回到 ALLGATHER。另见[带草稿的批次上限](../moe-sparse-execution/industry.md#上游与跨平台资料)。这是 910B2 可核对的代码分支，缺该卡同配置的算子轨迹与性能对照。

</details>

<a name="从-p-返回到-d-首步沿源码追一条请求"></a>



### 从 P 返回到 D 第一次执行

固定版先看 [`build_prefill_request`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/examples/disaggregated_prefill_v1/load_balance_proxy_server_example.py#L855-L871)。代理向 P 要一个非流式 token，并把原始请求交给 D 续算，客户端只看 D 的流。P 在 HTTP 响应里给出**定位 KV 所需的元数据**，KV 本身由两端 worker 交接。

| 追踪点 | 交接的数据或信号 | 还要等什么 |
|---|---|---|
| 进程启动 | [注册 KV 缓冲区](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py#L2646-L2738)，保存各组层号、基址、块长与字节跨度，发布握手和 Transfer Engine RPC 端口 | 两侧 HTTP 正常也须核对握手、注册和布局 |
| P 结束 | [`MooncakeConnectorScheduler.request_finished`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py#L2068-L2095) 检查 `do_remote_decode` 和 `FINISHED_LENGTH_CAPPED`，有块才延迟释放。返回 `remote_request_id`、引擎、主机、端口、各组块号与并行布局 | P 持有源页。代理的 `release_prefill_kv` 只改负载 |
| D 预留 | [`Scheduler.schedule`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L975-L991) 把本地已算长度交给 [V1 的 `get_num_new_matched_tokens`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py#L1956-L1973)。有正缺口才异步加载。[分配成功后](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L1284-L1293)登记待写块和完整块表，[异步请求进入 `WAITING_FOR_REMOTE_KVS`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L1320-L1348) | `num_computed_tokens` 可能已前移，KV 页仍不可读 |
| D 拉取 | [`start_load_kv`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py#L3930-L3972) 按 rank、端口和组拆任务。[查对端布局与 RPC 地址](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py#L818-L844)，组装地址列表，调用 [`batch_transfer_sync_read`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py#L1009-L1066) | worker 后台线程内同步读，须等末批且未决数为零，再按需转换。失败也会通知 P 清理 |
| 两端收尾 | P 收 [`DONE_RECVING_MSG`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py#L376-L399)，按需累计通知。D 由 [`KVOutputAggregator`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/distributed/kv_transfer/kv_connector/utils.py#L87-L130) 汇齐预期报告 | P 收到释放通知或超时可以还页。D 须核对 `finished_recving`、`failed_recving`、无效块和可用前缀 |

**回到 129 个位置。** 设 D 已算 128，普通布局的逻辑缺口是 1，物理搬运仍按块或分片计。全命中且无需额外重放时，[调度器仍退到 128](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L3155-L3189)，重跑末位置采样。若状态组要求截尾，传输目标本来就是 128，D 本地完成末步。两条路径都可能从 128 开始算，判定是否交接要看实际读列表。

**D 何时算就绪？** 最后一个必需 rank 已写完并完成布局转换，调度器收到聚合结果、排除失败、确认可用前缀。把这个时刻和首次进入 `RUNNING`、首次执行分开记，差值会暴露调度等待。

固定版在 [consumer 开启统计](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L436-L441) 后查 [`vllm:num_requests_kv_fetch_by_stage`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/metrics/loggers.py#L569-L591)。`waiting_to_start` 增多先查预留与调度，`in_progress` 增多按端口拆队列和实际读。若传输在排空，`completed_waiting` 仍持续增长，先查[下一轮能否转为 RUNNING](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L1365-L1371)。这是按引擎统计的各阶段当前请求数，取消或失败也会改变它，判断单条请求还得回 trace。

<details>
<summary>固定版断点 · 从请求 ID 和调度批次追到地址列表与回收</summary>

先用同一业务 ID、尝试号和 P/D 两个引擎号查日志。固定 Completions 的 [API 层](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/openai/completion/serving.py#L141-L181) 给输入加子序号，[`InputProcessor`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/input_processor.py#L353-L371) 默认再加 8 位随机后缀。D 接收任务用本地号索引，查 P 端时切到 `remote_request_id`。

**调度。** [`EngineCore.step`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/core.py#L657-L682) 依次调度、提交执行、处理取消、更新结果。若用[批队列](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/core.py#L698-L783)，本次取回的结果可能来自更早提交的批次，必须按对应的 `SchedulerOutput` 关联。[`Scheduler.schedule`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L975-L991) 传入本地已算长度。`None` 表示本次还不能判断，0 表示没有新增匹配。[V1 的返回值](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py#L1956-L1973) 是新增 token 数与是否异步加载。CPU 把本地长度固定为 128、prompt 设为 129，普通组得到 `(1, True)`，模拟[使用压缩或包含状态组](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py#L1801-L1804) 对应的 `need_truncate=True`，[N 大于 1 时取 N−1](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py#L1897-L1902)，得到 `(0, False)`。这是逻辑 token 差，实际搬多少看块和分组。

**页表。** [分配成功后](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L1284-L1293) 调 `update_state_after_alloc`。V1 记录本地待填块、完整块表和外部 token 数，清掉本次 `do_remote_prefill`，再由 [`build_connector_meta`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py#L1983-L2031) 生成 `MooncakeConnectorMetadata`。[异步请求进入 `WAITING_FOR_REMOTE_KVS`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L1320-L1348)，此时 `num_computed_tokens` 已可前移，页仍不能给 attention 读。

**提交。** 固定版 Ascend [Model Runner V1（MRv1）](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v1/model_runner.py#L2686-L2701) 使用 Core [`KVConnectorModelRunnerMixin`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/kv_connector_model_runner_mixin.py#L69-L106)。若本步有同步加载，先 `start_load_kv` 再 forward。否则把启动放到退出 forward 上下文时，即使[零 token](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v1/model_runner.py#L2467-L2471) 也能经 [`kv_connector_no_forward`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/kv_connector_model_runner_mixin.py#L24-L37) 推进交接。V1 的 [`start_load_kv`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py#L3930-L3972) 按远端 rank、握手端口和缓存组拆分。对照[同一端口串行队列](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py#L665-L709)、[地址列表与同步读](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py#L1022-L1077)、[末批收尾和格式转换](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py#L711-L787)，分别找提交前、读期间和读后的空档。

固定 Ascend [也可选 MRv2](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/worker.py#L596-L610)，其 [`execute_model`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/model_runner.py#L736-L757) 委托 Core，走 [`pre_forward`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/kv_connector.py#L70-L91)、[`post_forward` 与 `no_forward`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/kv_connector.py#L131-L161)。核实实际 runner 再下断点。这里 `has_sync_kv_loads` 描述整个调度步。同批别的请求要求同步时，V1 的启动时机也会前移。

**没有复制也要清理。** [预留前被拒](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py#L2051-L2066)可排一笔空接收，[无本地待填块且无额外复制任务](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py#L818-L822)直接跳过读。冷启动先取远端元数据，后续查缓存。注意 `src_list` 在此调用里存 D 本地地址，`dst_list` 存 P 远端地址，读方向仍是 P → D。按实际 `sum(length_list)` 记每笔提交量，失败重试另列。

**回执。** [V1 worker](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py#L2791-L2825) 返回 `finished_sending`、`finished_recving`、`failed_recving`，另取无效块。[`KVOutputAggregator`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/distributed/kv_transfer/kv_connector/utils.py#L87-L130) 按预期报告数分别汇合收发，暂存的请求级失败[随接收完成一起上报](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/distributed/kv_transfer/kv_connector/utils.py#L168-L185)。P 的[超时回收也会进完成集合](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py#L219-L259)。Core [对已结束者释放页，对仍在等 KV 者标记完成待调度](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L3221-L3235)。后者还需[确认有效前缀、按需重放尾段、重新排队](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L3132-L3189)，才能等到真正的首步。

**把请求拆成可核对的时间段。** 对每个 attempt 记录 P 产出元数据、D 预留、首笔提交、最后所需 rank 的数据可读、汇总完成、D 首步、客户端首两个有效 token、源页释放。再记每组实际字节、描述符数、占而未用的页数，以及失败后的持页时间。跨主机没有校时就用各端间隔与握手顺序。若提交提前而 D 首步不变，先查余下 rank 和调度机会。若 D 首步已提前而 TTFT 不变，再核代理缓存、重试和客户端解析。

**提交到完成之间，网卡忙了多久？** TensorRT-LLM [#20860](https://github.com/NVIDIA/TensorRT-LLM/pull/20860) 在主线提供了观测点。导入库前在 `TLLM_PROFILE_CUSTOM_REGIONS` 中选 `kv`，按线程开启 PyTorch profiler 并接 [ExecutionTraceObserver](https://github.com/NVIDIA/TensorRT-LLM/blob/6d092a6bd29fcafa09a35f1ffbdb1bda00dbe245/docs/source/developer-guide/kv-transfer-profiler.md#L15-L67)。仅在同一次运行且 `kv.request_id_scope=run` 时按 `kv.transfer_id` 跨 worker 关联，保留方向和 rank。`submit` 只测 CPU 提交，[异步接收轮询](https://github.com/NVIDIA/TensorRT-LLM/blob/6d092a6bd29fcafa09a35f1ffbdb1bda00dbe245/tensorrt_llm/_torch/disaggregation/profiler.py#L442-L462)时才观察到完成、失败或取消。提交至终态的间隔含排队和轮询等待，不能据此反推链路带宽。

</details>

**拉取失败后怎么走？** 固定版[默认 `kv_load_failure_policy=fail`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/config/kv_transfer.py#L88-L91)。按[逻辑组和 HMA 条件](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py#L2205-L2210)选择报错粒度。启用重算时，单组块级错误按[首个坏块](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L3260-L3339)回退可用前缀。[请求级错误](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L3341-L3354)在 `recompute` 下将已算长度清零，释放后仍可能重新命中本地前缀。默认策略[以错误结束](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L2306-L2330)。区分传输成功、重算成功和请求失败。

<details>
<summary>主线断点 · runner 迁移、异步在途上限与同步加载失败</summary>

按 Ascend `51133d99` 和 Core `49130c54` 的 CI 组合追。普通生成使用 [NPU runner v2](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/worker/worker.py#L794-L805)，由 [`super().execute_model`](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/worker/v2/model_runner.py#L908-L936) 进 [Core runner](https://github.com/vllm-project/vllm/blob/49130c548905a096cc70e91a16de356e1ac4b834/vllm/v1/worker/gpu/model_runner.py#L2315-L2363)。[V1 注册项](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/distributed/kv_transfer/__init__.py#L85-L100) 仍指向 [原 P2P 入口](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py#L4073-L4108)。在 [`ActiveKVConnector.pre_forward`](https://github.com/vllm-project/vllm/blob/49130c548905a096cc70e91a16de356e1ac4b834/vllm/v1/worker/gpu/kv_connector.py#L208-L238) 绑定元数据并启动同步加载，[`post_forward`](https://github.com/vllm-project/vllm/blob/49130c548905a096cc70e91a16de356e1ac4b834/vllm/v1/worker/gpu/kv_connector.py#L278-L314) 启动尚未提交的加载并收结果，[零步路径](https://github.com/vllm-project/vllm/blob/49130c548905a096cc70e91a16de356e1ac4b834/vllm/v1/worker/gpu/kv_connector.py#L353-L366)也能推进。

不要默认有步间轮询。[开关](https://github.com/vllm-project/vllm/blob/49130c548905a096cc70e91a16de356e1ac4b834/vllm/v1/worker/gpu/kv_connector.py#L175-L179) 还要求 PP1、非 pooling 和 connector 明确支持。此版 [V1](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py#L1634-L1656) 及其 [Mixin](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/distributed/kv_transfer/utils/mooncake_transfer_engine.py#L218-L234) 沿用[基类默认关闭](https://github.com/vllm-project/vllm/blob/49130c548905a096cc70e91a16de356e1ac4b834/vllm/distributed/kv_transfer/kv_connector/v1/base.py#L220-L229)。

**CPU 反例。** 两个版本分别调用接收线程的任务计数方法。提交两笔，其中第二笔有结束标志，先完成第二笔得到 `False`，补齐第一笔才是 `True`。用模拟页表、无抢占及无额外重放的请求调用两版解阻方法，正常全命中得到 `WAITING / 128`，注入请求级失败并选重算得到 `WAITING / 0`。主线还要[重算预留和队列负载](https://github.com/vllm-project/vllm/blob/49130c548905a096cc70e91a16de356e1ac4b834/vllm/v1/core/sched/scheduler.py#L4261-L4278)。这些结果不包含搬运、设备同步或模型输出。

**运行槽满了，还能拉下一笔 KV 吗？** 对照 [SAGE 交接长尾](https://workbench.sage.org.ai/#/topics/pd-disaggregation?view=analysis&problem=network-tail) 与 [vLLM v0.36.0 配置](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/vllm/config/scheduler.py#L79-L102)。默认仍等空槽。设 `max_num_inflight_kv_loads` 后，未暂停时可从[异步队列](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/vllm/v1/core/sched/scheduler.py#L1200-L1225)先启动加载，`max_async_kv_loads_per_step` 另限每步启动数。在途上限若是 2，一条已完成待运行、一条[已取消但尚未收尾](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/vllm/v1/core/sched/scheduler.py#L3559-L3575)，即使 `in_progress` 为 0 也不能再开一条。[v0.36](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/vllm/v1/core/sched/scheduler.py#L3241-L3249) 和 [main 快照](https://github.com/vllm-project/vllm/blob/a072c124bf6ad490609466d358139f2653c2b32b/vllm/v1/core/sched/scheduler.py#L3343-L3351)都把这两类请求计入在途额度。用取消到回收的时间核对占槽。

CPU 单独调用主线 [`_admits_inflight_kv_load`](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/core/sched/scheduler.py#L3342-L3350)，复核上例。只清除取消集合的一项，结果即从拒绝变为允许。

**另看 Core 独立快照。** 该快照[异步请求级失败](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/core/sched/scheduler.py#L4392-L4407) 发生在等待态，选 `recompute` 时重设已算长度。对支持同步加载的其他路径，若加载失败，[本步 forward 可能已经读过坏块](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/core/sched/scheduler.py#L4409-L4449)，需按组追到共享者并逐出污染块。[重算路径](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/core/sched/scheduler.py#L4477-L4517) 还要丢旧输出、抢占并重新调度，不能只改一个计数。比较两种策略时按成功传输、重算成功、请求失败分别报数。

</details>

代理流断开也可能与 KV 传输无关。固定版对单次网络读取解析 JSON，遇到分片会漏改 `usage`，甚至把末尾两个事件粘在一起。看[固定版 CPU 复现](platform.md#在-cpu-上复现代理分片)和[升级后同输入对照](platform.md#可复核的版本差异)。

<details>
<summary>同一请求换到 llm-d、Dynamo、NIXL push 或 Ascend 逐层推送</summary>

**换一套实现，逐项检查下列约定。** 表中是 2026-12-10 的独立源码快照。[当时 Ascend CI](https://github.com/vllm-project/vllm-ascend/blob/ee00c3a533b9789f8f91d8b05d16ceb6e61d7f13/.github/vllm-main-verified.commit) 锁定 Core `5799338f25e53178765f3878425e29b81eedd6ad`。部署入口见 [vLLM P/D 文档](https://docs.vllm.ai/en/stable/features/disagg_prefill/)、[NIXL 兼容表](https://docs.vllm.ai/en/stable/features/nixl_connector_compatibility/)、[llm-d](https://llm-d.ai/docs)。

| 交接问题 | 读哪条路径 | 可以推到哪里 |
|---|---|---|
| 谁来做 prefill？ | llm-d-router 的[前缀判断](https://github.com/llm-d/llm-d-router/blob/d40d35861332ddab412a0ceb4ea85177801592cd/pkg/epp/framework/plugins/scheduling/profilehandler/disagg/prefix_based_pd_decider.go)用输入长度和命中块估未缓存后缀，[兼容性检查](https://github.com/llm-d/llm-d-router/blob/d40d35861332ddab412a0ceb4ea85177801592cd/pkg/epp/framework/plugins/scheduling/profilehandler/disagg/kv_compat.go)允许回退到 D 独做或显式拒绝 P 配置。Dynamo 的[条件旁路](https://github.com/ai-dynamo/dynamo/blob/fbc58ceb4a4e8f8574bf12b606601dbe21bcb2e9/lib/router/host/src/prefill_router/conditional_bypass.rs)在已配置的 D 负载门限触发或负载未知时可拒绝本地预填。 | 长输入可能只剩很短后缀，冷后缀也可能拖累在跑的 D。路由估计要在目的端核验。 |
| 谁发起复制？ | NIXL pull 的 [scheduler](https://github.com/vllm-project/vllm/blob/198327ec5a24368cfb03f0667bc181820d24c048/vllm/distributed/kv_transfer/kv_connector/v1/nixl/pull_scheduler.py) 和 [worker](https://github.com/vllm-project/vllm/blob/198327ec5a24368cfb03f0667bc181820d24c048/vllm/distributed/kv_transfer/kv_connector/v1/nixl/pull_worker.py) 由 D 发 READ。push 由 D [登记目标块](https://github.com/vllm-project/vllm/blob/198327ec5a24368cfb03f0667bc181820d24c048/vllm/distributed/kv_transfer/kv_connector/v1/nixl/push_scheduler.py#L122-L208)，缺 `transfer_id` 时在 D 本地预填。P [匹配 ID](https://github.com/vllm-project/vllm/blob/198327ec5a24368cfb03f0667bc181820d24c048/vllm/distributed/kv_transfer/kv_connector/v1/nixl/push_worker.py#L421-L454) 后在 prefill 完成时发 WRITE，粒度是请求。 | 租约过期时 WRITE 仍为 `PROC`，[v0.32.0 测试](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/tests/v1/kv_connector/unit/test_nixl_push_connector.py#L1096-L1117)要求报告 ID。[#66795](https://github.com/vllm-project/vllm/pull/66795) 后[同一用例](https://github.com/vllm-project/vllm/blob/198327ec5a24368cfb03f0667bc181820d24c048/tests/v1/kv_connector/unit/test_nixl_push_connector.py#L1249-L1285)要求先排空 WRITE。其他 WRITE 失败时租约清理仍可报告 ID，不能据此确认 D 已收到。 |
| Ascend 怎么重叠？ | [Mooncake 设计](https://github.com/vllm-project/vllm-ascend/blob/ee00c3a533b9789f8f91d8b05d16ceb6e61d7f13/docs/source/developer_guide/Design_Documents/disaggregated_prefill.md)区分先 P 后 D 拉取和先 D 预留再逐层推送。此快照普通 V2 用 `use_layerwise=true` 走实验性 push，先核[版本与卸载限制](#three-source-checks-group-membership-reservation-and-usable-state)。P 在层钩子记录写缓存事件，`wait_for_save` 排空本步发送。 | D 等所有 P rank，包括无数据者。SWA、环形缓存和 Mamba 等到末个 chunk。若 HTTP 已报错但 P 仍可能写，D 仍须留页。设计文档指出 P 永久失联可耗尽 D 页池。 |
| 何时进入 decode？ | SGLang [D 侧队列](https://github.com/sgl-project/sglang/blob/d62a6359cabad2b9041e15aae6e14e07b470b6fe/python/sglang/srt/disaggregation/decode.py)在握手后分配 KV，轮询传输后才填入合并到运行批所需的预构建元数据。Dynamo [handoff](https://github.com/ai-dynamo/dynamo/blob/fbc58ceb4a4e8f8574bf12b606601dbe21bcb2e9/lib/router/host/src/prefill_router/handoff.rs)分别处理 D 拒绝准入和取消多余的 P。 | 应用撤单和停止访问传输缓冲区要分别跟踪，移出队列不能保证写已排空。 |
| 两端如何对齐？ | [NIXL 矩阵](https://github.com/vllm-project/vllm/blob/198327ec5a24368cfb03f0667bc181820d24c048/docs/features/nixl_connector_compatibility.md)区分按头分片、复制的 MLA KV 和混合 SSM。异宽 TP 下，复制 MLA 无须切头，混合 SSM 仍有整数倍和状态布局约束。[Ascend v0.27.1rc 指南](https://docs.vllm.ai/projects/ascend/en/v0.27.1rc/developer_guide/Design_Documents/disaggregated_prefill.html)要求非对称时 P 的 TP 是 D 的更大整数倍，[该设计](https://github.com/vllm-project/vllm-ascend/blob/ee00c3a533b9789f8f91d8b05d16ceb6e61d7f13/docs/source/developer_guide/Design_Documents/disaggregated_prefill.md)也不支持 A2 与 A3 混搭。 | 逐组核对 dtype、组成、块布局、TP/CP/PP 映射和传输支持。模型名相同、有 RDMA 只解决其中一部分问题。 |

按[单机实验](platform.md#a-single-host-experiment-that-separates-bandwidth-from-capacity)在支持的组合上分别比较共置、pull、push，独立扫描未缓存后缀与 D 的槽位。交接加快却让更多请求持页时，要计入预留造成的容量损失。引擎内所有权见 [KV 专题](../kv-cache-memory/industry.md)。

</details>

<details>
<summary>提前发送与取消 · NIXL、AIBrix、TensorRT-LLM 的回执和负例</summary>

**能否早一个调度步发 KV？** [Core 0.36.0 的 NIXL push](https://github.com/vllm-project/vllm/blob/v0.36.0/vllm/distributed/kv_transfer/kv_connector/v1/nixl/push_scheduler.py#L300-L325) 在请求结束时登记块，再[通过后续元数据交给 worker](https://github.com/vllm-project/vllm/blob/v0.36.0/vllm/distributed/kv_transfer/kv_connector/v1/nixl/push_scheduler.py#L368-L375)。主线 [#69857](https://github.com/vllm-project/vllm/pull/69857) 把可发时间提前到最后一次 prefill 的 forward 完成，仍按请求发。沿这条路径查三处。

- **准入。** [`NixlPushConnector` 的开关](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/distributed/kv_transfer/kv_connector/v1/nixl/push_scheduler.py#L111-L117) 限 CUDA 类平台的非 consumer、无 host buffer、未开 KV 校验。P 还要有[远端 decode 和 transfer ID](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/distributed/kv_transfer/kv_connector/v1/nixl/push_scheduler.py#L174-L184)。[`ForwardAnchoredSends`](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/distributed/kv_transfer/kv_connector/utils.py#L1236-L1299) 只跟踪 `max_tokens=1` 且不可续传的请求，排除 HiSparse 主机块配置、本步或在途同步加载等情形。末块齐备才写 [`push_armed_blocks`](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/distributed/kv_transfer/kv_connector/v1/nixl/push_scheduler.py#L398-L409)。已准备发送的请求暂时[不可抢占](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/core/sched/scheduler.py#L2099-L2100)。
- **可写。** [`wait_for_save`](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/distributed/kv_transfer/kv_connector/v1/nixl/push_worker.py#L282-L294) 记录 CUDA event 并唤醒写线程。匹配 D 的登记后，线程[等到 event 再提交 WRITE](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/distributed/kv_transfer/kv_connector/v1/nixl/push_worker.py#L631-L641)。缺少 D 登记时，提前备好源块也无法提前写。
- **可释放。** [完成处理](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/distributed/kv_transfer/kv_connector/v1/nixl/push_worker.py#L877-L914) 记住先完成的 WRITE，等请求正式确认。取消也要等在途写结束。[模拟测试](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/tests/v1/kv_connector/unit/test_nixl_push_connector.py#L2390-L2413) 给两条请求分别返回 `DONE` 与 `PROC`，首轮都不报告。确认第一条并取消第二条后只报告第一条，第二条到 `ERR` 后也进入 `finished_sending`。

用模拟页表把 128 个 prompt token 分两步各调度 64 个。CPU 依次调用 `track`、`arm`、`finish`。第一步都不允许提前发送。第二步只有普通单 token 请求通过，此时不能抢占，`finish` 后解除限制。改成同步加载、两 token 上限或可续传，第二步均未通过。

[PR 作者的 ABBA 对照，第 2.1 节](https://github.com/vllm-project/vllm/pull/69857)在两节点各 2×H200、400 Gbit/s RoCEv2、Qwen3-32B、P TP1/PP2、D TP2/PP1 下，以 0.65 QPS 泊松到达、每轮 16 条 16,384-token 输入测试。两次基线和两次改版各取轮内中位数再平均，交接空档 2084.6→234.3 ms，端到端 TTFT 5756.3→4618.1 ms。样本小，测试构建与最终提交的释放保护有差别。不能把交接空档的降幅当成 TTFT 或网卡带宽的改善。

**与网关一起验证。** [AIBrix #4106](https://github.com/vllm-project/aibrix/pull/4106) 在 [`VLLMHandler`](https://github.com/vllm-project/aibrix/blob/18e67722bd22e7068bfa603f65c9c494d0b3012b/pkg/plugins/gateway/algorithms/pd/engine/vllm.go#L60-L76) 选中 `shfs` agent 时为每次派发新建 ID，[两侧复用同一个 `transfer_id`](https://github.com/vllm-project/aibrix/blob/18e67722bd22e7068bfa603f65c9c494d0b3012b/pkg/plugins/gateway/algorithms/pd/transfer/shfs.go#L58-L115)。P 响应没有交接参数或为 `null`，D 请求就不补元数据。与 [Core 缺 ID 回到本地 prefill](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/distributed/kv_transfer/kv_connector/v1/nixl/push_scheduler.py#L135-L149) 对读。作者在双 GPU、Envoy、独立网关、Qwen3-1.7B、1P1D 上，Core 0.36.0 push 的基线单次请求返回 503，补丁后并发和重试用例输出对齐单实例。0.35.0 push 忽略新字段，共用 trace ID 的旧问题仍在。验收时一并查 D 外部命中，HTTP 200 也可能是 D 重做。

**P/D 的哪条回执能放行下一步？**

- **取消后能否复用源页？** 北京时间 12 月 30 日合入的 [TensorRT-LLM #21873](https://github.com/NVIDIA/TensorRT-LLM/pull/21873) 覆盖原生 context-first HTTP 路径。CTX 已返回、GEN 尚未接手时，[前端仍能取消已发布的交接](https://github.com/NVIDIA/TensorRT-LLM/blob/840c5c8e0329dee262e6f1758852f44614d9baa5/tensorrt_llm/serve/openai_disagg_service.py#L764-L777)，[命中停止字符串的用例](https://github.com/NVIDIA/TensorRT-LLM/blob/840c5c8e0329dee262e6f1758852f44614d9baa5/tests/unittest/serve/test_context_cancellation_http.py#L1086-L1117)无需另发 GEN 请求。[保护模式](https://github.com/NVIDIA/TensorRT-LLM/blob/840c5c8e0329dee262e6f1758852f44614d9baa5/docs/source/features/disagg-serving.md#L231-L253)需显式启用，限对称 TP1/2、PP1、CP1、BF16 MHA/GQA、V2 缓存管理器及直连异步 NIXL 等条件，并禁用重试。回执只确认已关闭准入或取消已入队，两端仍须保留资源，直到确认传输不再访问这些页。
- **通知是否发出？** [NIXL #3076](https://github.com/ai-dynamo/nixl/pull/3076) 提议在 libfabric 控制请求池扩容时[按缓冲区地址分别注册每个新块](https://github.com/ai-dynamo/nixl/blob/8f1ead76d167eb6c8782faaefac027676b2d1103/src/utils/libfabric/libfabric_rail.cpp#L220-L225)，避免 libfabric 的 TCP provider 拒绝重复注册键。作者在同一进程的两个 agent 间用 libfabric 2.7.0 双向发送 12,000 条通知，一次基线有 1,679 次提交失败，改后三次均为 0。尚未合入，未测 EFA、CXI 或跨机传输。
- **收到第一条通知就能解码吗？** [vLLM #78855](https://github.com/vllm-project/vllm/pull/78855) 仍是 NIXL push 提案。D 端与 P 端所有 PP 阶段完成握手后[一次公布发送方计数](https://github.com/vllm-project/vllm/blob/e4f14668035ab7c3acba4a014a5bc5d46e6864e8/vllm/distributed/kv_transfer/kv_connector/v1/nixl/base_worker.py#L1247-L1272)，此前[暂存早到通知](https://github.com/vllm-project/vllm/blob/e4f14668035ab7c3acba4a014a5bc5d46e6864e8/vllm/distributed/kv_transfer/kv_connector/v1/nixl/push_worker.py#L858-L879)，并[保留等待接收的远端实例信息](https://github.com/vllm-project/vllm/blob/e4f14668035ab7c3acba4a014a5bc5d46e6864e8/vllm/distributed/kv_transfer/kv_connector/v1/nixl/push_worker.py#L530-L539)。[两阶段 CPU 用例](https://github.com/vllm-project/vllm/blob/e4f14668035ab7c3acba4a014a5bc5d46e6864e8/tests/v1/kv_connector/unit/test_nixl_push_connector.py#L1912-L1941)在第二条通知后才标记接收完成，未验证多机 RDMA。

</details>

<details>
<summary>英文源码对照 · 路由、预留、传输和重新准入</summary>

### Follow a request through P/D: route, reserve, transfer, admit

The table follows independently inspected `main` snapshots from 2026-12-10. The [Ascend CI pairing](https://github.com/vllm-project/vllm-ascend/blob/ee00c3a533b9789f8f91d8b05d16ceb6e61d7f13/.github/vllm-main-verified.commit) names vLLM `5799338f25e53178765f3878425e29b81eedd6ad`. Its CI result covers that revision only. Source presence does not certify a release, a topology, or a hardware run.

| Decision boundary | Read the implementation | Practical consequence |
|---|---|---|
| Who should prefill? | llm-d-router's [prefix decider](https://github.com/llm-d/llm-d-router/blob/d40d35861332ddab412a0ceb4ea85177801592cd/pkg/epp/framework/plugins/scheduling/profilehandler/disagg/prefix_based_pd_decider.go) estimates the uncached suffix from input length and matched cache blocks; its separate [KV compatibility wrapper](https://github.com/llm-d/llm-d-router/blob/d40d35861332ddab412a0ceb4ea85177801592cd/pkg/epp/framework/plugins/scheduling/profilehandler/disagg/kv_compat.go) can fall back to decode-only or fail the prefill profile explicitly. Dynamo's [conditional bypass](https://github.com/ai-dynamo/dynamo/blob/fbc58ceb4a4e8f8574bf12b606601dbe21bcb2e9/lib/router/host/src/prefill_router/conditional_bypass.rs) can deny local prefill when the configured decode-load gate is busy or unknown. | A prompt can be long but cheap to prefill locally after a prefix hit. Conversely, a long uncached suffix can congest decode. Router cache state is an estimate; it is not proof that the selected destination has usable KV. |
| Who initiates the copy, and what does “finished” mean? | NIXL [pull scheduler](https://github.com/vllm-project/vllm/blob/198327ec5a24368cfb03f0667bc181820d24c048/vllm/distributed/kv_transfer/kv_connector/v1/nixl/pull_scheduler.py) and [worker](https://github.com/vllm-project/vllm/blob/198327ec5a24368cfb03f0667bc181820d24c048/vllm/distributed/kv_transfer/kv_connector/v1/nixl/pull_worker.py): D issues READs. With push, D [registers destination blocks](https://github.com/vllm-project/vllm/blob/198327ec5a24368cfb03f0667bc181820d24c048/vllm/distributed/kv_transfer/kv_connector/v1/nixl/push_scheduler.py#L122-L208) (no `transfer_id` on D → local prefill); P [matches the ID](https://github.com/vllm-project/vllm/blob/198327ec5a24368cfb03f0667bc181820d24c048/vllm/distributed/kv_transfer/kv_connector/v1/nixl/push_worker.py#L421-L454) and issues WRITEs after prefill, not as each layer finishes. | P's `finished_sending` is not proof D received KV. When the lease expires with a WRITE still in `PROC`, the [v0.32.0 test](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/tests/v1/kv_connector/unit/test_nixl_push_connector.py#L1096-L1117) expects the worker to report the request ID. After [#66795](https://github.com/vllm-project/vllm/pull/66795), the [same test](https://github.com/vllm-project/vllm/blob/198327ec5a24368cfb03f0667bc181820d24c048/tests/v1/kv_connector/unit/test_nixl_push_connector.py#L1249-L1285) requires waiting for the WRITE to drain. Lease cleanup can still report the ID even if another WRITE failed. |
| How does Ascend overlap the copy? | The [Mooncake design](https://github.com/vllm-project/vllm-ascend/blob/ee00c3a533b9789f8f91d8b05d16ceb6e61d7f13/docs/source/developer_guide/Design_Documents/disaggregated_prefill.md) separates P-first/D-pull from D-first/layerwise push. In this design snapshot, `use_layerwise=true` selects experimental push on the ordinary `MooncakeConnectorV2` path. Check the [version and offload restrictions](#three-source-checks-group-membership-reservation-and-usable-state) before enabling it. P records a cache-write event in the layer hook, and `wait_for_save` drains the step's sends. D waits for completion from every P rank, including ranks with no data to send. SWA/circular/Mamba wait for the final chunk rather than exposing each partial chunk. | D reserving space, P recording a device event, and D being allowed to decode are distinct milestones. If P may still write after an HTTP error, D retains the blocks until writes drain; the documented permanently lost-P case can exhaust D's pool. |
| When is D runnable? | SGLang's [decode queues](https://github.com/sgl-project/sglang/blob/d62a6359cabad2b9041e15aae6e14e07b470b6fe/python/sglang/srt/disaggregation/decode.py) allocate destination KV after the handshake, poll transfer, and only then populate the prebuilt-batch metadata used to merge into running decode. Dynamo's [handoff](https://github.com/ai-dynamo/dynamo/blob/fbc58ceb4a4e8f8574bf12b606601dbe21bcb2e9/lib/router/host/src/prefill_router/handoff.rs) separately handles decode admission rejection and cancellation of unneeded prefill. | Application cancellation and safe release of transfer-owned buffers must be tracked separately. A queue removal alone does not retire in-flight writes. |
| Are the P/D layouts compatible? | The [NIXL matrix](https://github.com/vllm-project/vllm/blob/198327ec5a24368cfb03f0667bc181820d24c048/docs/features/nixl_connector_compatibility.md) separates head-sharded attention, replicated MLA KV, and hybrid SSM state: replicated MLA requires no head split; hybrid SSM heterogeneous TP has integer-multiple and state-layout constraints. The [Ascend design](https://github.com/vllm-project/vllm-ascend/blob/ee00c3a533b9789f8f91d8b05d16ceb6e61d7f13/docs/source/developer_guide/Design_Documents/disaggregated_prefill.md) also constrains P/D topology and documents no A2↔A3 mix. | Matching model identifiers or having RDMA is insufficient. Check local/destination dtype, cache-group components, block layout, TP/CP/PP mapping, and supported transport before comparing throughput. |

Where supported, compare co-location, pull and push as separate arms. Sweep uncached suffix length and D slots independently. In the [single-host experiment](platform.md#a-single-host-experiment-that-separates-bandwidth-from-capacity), also track how long D holds blocks before first use and after failure: more outstanding reservations can erase a transfer win. For ownership inside an engine, see [KV cache](../kv-cache-memory.md).

</details>

<a name="通信域预留与可消费状态怎么分辨"></a>



### 换一种交接实现，等待发生在哪里

保持请求和有效前缀相同，先确定谁预留、谁搬、谁能读。

| 待解释的等待 | 最短对照 |
|---|---|
| SGLang 1.0.1 的 D 队首一直不动 | [分池检查](https://github.com/sgl-project/sglang/blob/v1.0.1/python/sglang/srt/disaggregation/decode.py#L1960-L1975)失败会释放已有前缀锁并退出本轮预留。[`process_decode_queue`](https://github.com/sgl-project/sglang/blob/v1.0.1/python/sglang/srt/disaggregation/decode.py#L4734-L4766) 仍可轮询已占页传输。交换一长一短两条请求的队列顺序，记录第一笔提交和轮询间隔 |
| P 已释放，D 还在等 | [Mooncake D2RH 设计](https://github.com/vllm-project/vllm-ascend/blob/65278fbc5d0254edca06301638577800bd054eef/docs/source/developer_guide/Design_Documents/disaggregated_prefill.md#L173-L203) 的第一跳终点是 D 主存。再查 D 分配 HBM 与 H2D。逐层 push 则要确认所有潜在写入都已排空 |
| 入口能找到热前缀，D 却做了预填 | NIXL push 在 D [登记目标块](https://github.com/vllm-project/vllm/blob/198327ec5a24368cfb03f0667bc181820d24c048/vllm/distributed/kv_transfer/kv_connector/v1/nixl/push_scheduler.py#L122-L208)时缺 `transfer_id` 可转本地，[匹配 ID](https://github.com/vllm-project/vllm/blob/198327ec5a24368cfb03f0667bc181820d24c048/vllm/distributed/kv_transfer/kv_connector/v1/nixl/push_worker.py#L421-L454)后才能由 P 发起 WRITE。对照 [Dynamo 的候选与实际选择](#多轮请求跑得更快是放行时机变了还是选对了副本)，分别核 ID、命中和交接字节 |

<details>
<summary>通信域、预留和两跳恢复 · 早期快照、SGLang 1.0.1 与 AscendStore</summary>

### Three source checks: group membership, reservation, and usable state

2026-12-11 源码快照。以下 vLLM、SGLang 与 vLLM-Ascend 分别核对；[此版 Ascend 的 CI 配对](https://github.com/vllm-project/vllm-ascend/blob/65278fbc5d0254edca06301638577800bd054eef/.github/vllm-main-verified.commit)是 vLLM `9d86a6a3`，仅说明该快照的 CI 依赖。固定实验使用本页[固定平台实验](platform.md#固定平台实验)指定的发布组合。

- **不要从并行度猜通信域。** [vLLM `initialize_model_parallel`](https://github.com/vllm-project/vllm/blob/a4050053a9d21a1cc4f53c57da65ed018fb0e600/vllm/distributed/parallel_state.py#L2128-L2155) 给出 TP2/PP4 八 rank 的反例：TP 对是 (0,1)、(2,3)…，首个 PP 组却是 (0,2,4,6)。[DCP 建组](https://github.com/vllm-project/vllm/blob/a4050053a9d21a1cc4f53c57da65ed018fb0e600/vllm/distributed/parallel_state.py#L2311-L2331) 在既有 rank 上重组，覆盖完整 TP×PCP 时还要保证 rank 顺序与 collective 输出一致。判断“是否跨慢链路”，要拿实际 group 成员去对物理拓扑，不能把每个并行度都乘作新增设备。
- **有空闲 HBM ≠ 能预留 ≠ 传输完成。** SGLang [`_admit_preallocation`](https://github.com/sgl-project/sglang/blob/17f75650225b8be206dac66ca6f628fb5ba25f7a/python/sglang/srt/disaggregation/decode.py#L699-L745) 看分池预算、可回收页和所需状态槽；[`process_decode_queue`](https://github.com/sgl-project/sglang/blob/17f75650225b8be206dac66ca6f628fb5ba25f7a/python/sglang/srt/disaggregation/decode.py#L4702-L4744) 有待恢复的 retracted 请求时暂缓新预分配，但已占页的 transfer 仍会轮询，完成后才移入 waiting queue。[预分配循环](https://github.com/sgl-project/sglang/blob/17f75650225b8be206dac66ca6f628fb5ba25f7a/python/sglang/srt/disaggregation/decode.py#L1823-L1874)遇到本次暂不可排的 LoRA 请求会 `continue`；但[分池 reservation 不满足](https://github.com/sgl-project/sglang/blob/17f75650225b8be206dac66ca6f628fb5ba25f7a/python/sglang/srt/disaggregation/decode.py#L1955-L1970)会 `break`。可验证队首阻塞：保持同优先级、无在途复制和相同可用页，比较“大请求在前、小请求在后”与相反次序；仅前者的小请求若未提交第一笔传输，不能归咎带宽。另记持页传输中、完成后等待调度两段。
- **源端释放与目标端可运行是两个时刻。** Ascend [Mooncake D2RH 设计](https://github.com/vllm-project/vllm-ascend/blob/65278fbc5d0254edca06301638577800bd054eef/docs/source/developer_guide/Design_Documents/disaggregated_prefill.md#L173-L203)及[分组 staged copy 实现](https://github.com/vllm-project/vllm-ascend/blob/65278fbc5d0254edca06301638577800bd054eef/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_d2rh_connector.py#L1356-L1436)：P HBM→D DRAM 完成就允许 P 释放；D 还要分配 HBM、等 H2D 完成。D 主存已有前缀只省第一跳，命中本地 HBM 才可能再省第二跳。这个 connector 不能与“P 逐层写 D HBM”或“D 每步访问远端 KV”互换。

[再看 SGLang v1.0.1](https://github.com/sgl-project/sglang/releases/tag/v1.0.1)。[分池检查](https://github.com/sgl-project/sglang/blob/v1.0.1/python/sglang/srt/disaggregation/decode.py#L1960-L1975) 失败时会解已有前缀锁并跳出循环。[`process_decode_queue`](https://github.com/sgl-project/sglang/blob/v1.0.1/python/sglang/srt/disaggregation/decode.py#L4734-L4766) 仍把恢复、预分配和轮询分开，按轮询间隔处理已持页的传输。记录队首等待时也要记录轮询间隔，避免把迟观察到的完成归给链路。

[百度飞桨 FastDeploy #7981](https://github.com/PaddlePaddle/FastDeploy/pull/7981) 限制 P 端在跑的 prefill。[`FD_MAX_INFLIGHT_PREFILL`](https://github.com/PaddlePaddle/FastDeploy/blob/18625676003709643f795685b2790168c49b9650/fastdeploy/envs.py#L193) 缺省 20，只有 P 的 [`_fetch_request`](https://github.com/PaddlePaddle/FastDeploy/blob/18625676003709643f795685b2790168c49b9650/fastdeploy/engine/common_engine.py#L911-L942) 先扣 `len(resource_manager.running)`，再和可用 batch 及配置上限取小。19 条运行时最多新取 1 条。这个上限不计 D 的在途 KV。

**控制面优化不等于链路提速。** [AscendStore scheduler lookup](papers/03-transfer.md#kv-transfer--communication-28) 将地址准备前置；下文只用同为 DRAM 命中的两组恢复前缀试验比较。

主线 [`use_scheduler_lookup` 缺省关闭](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/docs/source/user_guide/feature_guide/kv_cache_pool_ascend_store.md#L1708-L1710)，需 Memcache、逐层传输、`mp` 与跨机时钟同步。核对[启动日志中的租约持有方](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/layerwise/pool_scheduler.py#L83-L97) 和 [`_prepare_scheduler_read_lease`](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/layerwise/pool_scheduler.py#L187-L211)。地址查询只取有效 DRAM 地址，若加租约的结果数异常，就让可能加成功的租约自然过期，以免误解锁早一轮仍在用的键。对照时只比较同为 DRAM 命中的两组前缀恢复，另记租约有效期和实际复制开始时间。

**先选 connector，再看 950 的协议。** 固定版 Ascend 的 [V2 仍指向 pull](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake/connector.py#L239-L271)，push 类未实现，逐层发送另走 [MooncakeLayerwiseConnector](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/__init__.py#L121-L125)。[v0.35.0rc1 配套 Core 0.35.0](https://github.com/vllm-project/vllm-ascend/blob/4ec488863837a0b4562a6217c302c3fa96652d9f/docs/source/community/versioning_policy.md#L24-L28) 的 [V2](https://github.com/vllm-project/vllm-ascend/blob/4ec488863837a0b4562a6217c302c3fa96652d9f/vllm_ascend/distributed/kv_transfer/__init__.py#L96-L108) 经 [SFA 适配](https://github.com/vllm-project/vllm-ascend/blob/4ec488863837a0b4562a6217c302c3fa96652d9f/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_sfa/connector.py#L26-L40)，稀疏卸载要求 pull，普通路径才按 [`use_layerwise=true`](https://github.com/vllm-project/vllm-ascend/blob/4ec488863837a0b4562a6217c302c3fa96652d9f/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake/connector.py#L374-L396) 选 push。V2 选 [`transfer_backend=memfabric`](https://github.com/vllm-project/vllm-ascend/blob/4ec488863837a0b4562a6217c302c3fa96652d9f/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake/connector.py#L68-L70) 时，[worker](https://github.com/vllm-project/vllm-ascend/blob/4ec488863837a0b4562a6217c302c3fa96652d9f/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake/transport.py#L16-L27) 与 [main 快照](https://github.com/vllm-project/vllm-ascend/blob/3f890258a62f558a234ab4d8b8c9bd4c1223eb41/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake/transport.py#L16-L27)在缺省协议时传入 `device_urma`，不会走[底层的 `sdma` 默认值](https://github.com/vllm-project/vllm-ascend/blob/4ec488863837a0b4562a6217c302c3fa96652d9f/vllm_ascend/distributed/kv_transfer/utils/memfabric_transfer_engine.py#L105-L125)。底层注释标明 950PR/DT 用 URMA、A3 用 SDMA 或 device RDMA，未给出 910B2 自动回退。910B2 先核 [A2 机内 HCCS、机间 RDMA](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/tutorials/features/pd_disaggregation_mooncake_multi_node.md#L14) 与 [V1](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake_connector.py#L2225-L2231) 的 [`ascend` 初始化](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/utils/mooncake_transfer_engine.py#L36-L44)，失败直接报错。[950 超节点 UB 平面](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/tutorials/features/pd_disaggregation_mooncake_multi_node.md#L123-L135)的结果不能外推。

</details>

<details>
<summary>长上下文 · 225 和 226 个位置的差异、DCP 分组与草稿布局</summary>

### 切完上下文，每个 rank 真有两段 query 可算吗？

[SAGE 分布式并行 · P4](https://workbench.sage.org.ai/#/topics/distributed-parallel-optimization?view=analysis&problem=p4&card=pr-ascend-22983) 的反例要用**本步新调度的 query 长度**来算。以 MRv2、PCP=8、DCP>1 的单条 prefill 为例，只看一个 PCP 组。[固定 Ascend](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/pcp_manager.py#L155-L176) 在[不分摊 decode 的路径](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/context_parallel/common_cp.py#L14-L27)沿用 [Core 的切分规则](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/pcp_manager.py#L222-L282)。225 个 token 按宽度 15 切 16 段，末段为空，于是退回每个 PCP rank 复制 225 行。只多来一个 token，末段有了 1 行，就能切成一个 rank 16 行、其余七个各 30 行。

[Ascend #22983 的切分实现](https://github.com/vllm-project/vllm-ascend/blob/eccac8454d244e870029ee348674ca4491769aff/vllm_ascend/worker/v2/pcp_manager.py#L280-L326)与 [v0.35.0rc1](https://github.com/vllm-project/vllm-ascend/blob/4ec488863837a0b4562a6217c302c3fa96652d9f/vllm_ascend/worker/v2/pcp_manager.py#L282-L325) 在这条 DCP>1 路径上均保留每个 rank 15 行头段，把余下 105 行分到八个尾段，225 变成七个 rank 各 28 行、一个 29 行；226 原本就没有空段，仍是 16 和 30。**修的是空尾触发整段复制，不是所有尾部不均。** 对照两版先核各 rank 的 query 区间，再看 padding、等待和步时；切分器输出的总行数之比不是实测加速比。

**没有本地 query，也未必能跳过整个 forward。** [另一处回归测试](https://github.com/vllm-project/vllm-ascend/blob/b2c00a8284640713e585068fe975a43a97b26704/tests/ut/attention/test_attention_v1.py#L1089-L1116)给一个 rank 留 1 行输入、0 个有效 token：仍调用一次 PCP 写缓存路径，[进入 attention 后](https://github.com/vllm-project/vllm-ascend/blob/b2c00a8284640713e585068fe975a43a97b26704/vllm_ascend/attention/attention_v1.py#L1341-L1354)才清零返回，不调用 eager FIA。排查空卡时先分开看本地有效行、物理输入行和仍须参与的 KV 操作。

**同样 TP8，P 端到底有几套 KV？** [vLLM v0.36.0](https://github.com/vllm-project/vllm/blob/v0.36.0/vllm/config/vllm.py#L1875-L1893) 的 NIXL pull 在 PCP=1 时只放行 DCP=1 或 DCP=TP。[#77578](https://github.com/vllm-project/vllm/pull/77578) 合入主线后，MLA 可用 `1 < DCP < TP`。以分片的 MLA latent 为例，P TP8/DCP4 → D TP8/DCP8。P0–3 和 P4–7 各有一套 KV，D4 [匹配第二组中的 P4](https://github.com/vllm-project/vllm/blob/32a5b8bc8b30fc18d3874560309a08ce29b8eaa0/vllm/distributed/kv_transfer/kv_connector/utils.py#L1013-L1076)，读取请求内位置 4、12… 的块（从 0 编号）。[回归测试](https://github.com/vllm-project/vllm/blob/32a5b8bc8b30fc18d3874560309a08ce29b8eaa0/tests/v1/kv_connector/unit/test_tp_mapping.py#L273-L315)分别核每个缺块恰读一次、每个 P 收齐预期通知。[握手](https://github.com/vllm-project/vllm/blob/32a5b8bc8b30fc18d3874560309a08ce29b8eaa0/vllm/distributed/kv_transfer/kv_connector/v1/nixl/validation.py#L124-L153)仍要求两端 DCP 一方整除另一方且逻辑块等大，push 或 MLA 混 Mamba 还要求 DCP 相同。

**草稿的 KV 也按同一规则切吗？** 若 MLA 目标按 DCP 分块，GQA 草稿却在每个 rank 保留全部块、按 TP 切头，[按 DCP 组配对](https://github.com/vllm-project/vllm/blob/32a5b8bc8b30fc18d3874560309a08ce29b8eaa0/vllm/distributed/kv_transfer/kv_connector/v1/nixl/base_worker.py#L360-L390)可能把不同头写进同一位置。[#78514](https://github.com/vllm-project/vllm/pull/78514) 尚未合入，[拟议测试](https://github.com/vllm-project/vllm/blob/37d82ab408da71f71ab7b093b0129efd83701291/tests/v1/kv_connector/unit/test_tp_mapping.py#L237-L266)要求同宽 TP 时草稿只读同编号 rank，异宽 TP 时若所需 rank 不在握手集合则拒绝。验收要分别核对目标块位置和草稿头的字节范围。

[修订提案](https://github.com/vllm-project/vllm/blob/c90e41924a7b51a385617ec414a9c6c7809875dc/vllm/distributed/kv_transfer/kv_connector/v1/nixl/base_worker.py#L358-L408) 按 `AttentionSpec.dcp_sharded` 决定是否按 DCP 组配对。整份保留的草稿缓存按 TP 配对，有多个副本就优先选握手范围内的。作者另用四节点共 16×GB300 跑 NIXL pull、DeepSeek-V2-Lite-Chat + 16 KV 头 EAGLE 草稿（草稿 DCP1）、FP8 KV、块长 64。放开部分 DCP 限制后，P TP8/DCP4 → D TP8/DCP2，GSM8K 1,319 题，两版 NIXL 失败数均为 0，但从 `418ae1bf` 到 `f5b5d865d8`，D 端描述符 57,680→34,912，草稿接受率 25.76%→27.07%。这是 PR 中间版本的对照，未给出 TTFT。

**DCP 复制的是哪一份投影？** 尚未合入的 [SGLang #63009](https://github.com/sgl-project/sglang/pull/63009) 让 Llama 目标模型的 [K/V 权重在 DCP 组内复制](https://github.com/sgl-project/sglang/blob/73d14673b1b8995e5d7917cfebe7bd05f59c9623/python/sglang/srt/models/llama.py#L212-L237)，Q/O 仍按 attention TP 切分。TP2、DCP2、4 个 KV 头时，每个 rank 对本地位置都需要 4 个头。作者在双进程 CPU、Triton 解释模式的合成测试中，KV 误差超过 0.003 的用例从 10/12 降到 0/12。2026-12-30 清晨尚在提案阶段的 [vLLM-Ascend #29355](https://github.com/vllm-project/vllm-ascend/pull/29355) 于北京时间 12 月 31 日合入。它对接 [Core `61a780da`](https://github.com/vllm-project/vllm-ascend/blob/60d22403a18e1a09dce40ac6553d9fb308ab497a/.github/vllm-main-verified.commit#L1) 时检查的是 [dense MLA 的 Q 投影组](https://github.com/vllm-project/vllm-ascend/blob/60d22403a18e1a09dce40ac6553d9fb308ab497a/vllm_ascend/attention/context_parallel/common_cp.py#L22-L49)。PCP 大于 1、启用 SFA 或 LoRA 时不走 Q 复制，不能据此推断上述 Llama 路径已在昇腾验证。再核 Ascend [主线的选择顺序](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/attention/context_parallel/common_cp.py#L22-L50)，DCP≤1 直接关闭，非 Core 0.36.0 时还可能由显式 Q_PROJ 组大小决定是否请求复制。

</details>

<details>
<summary>历史记录 · 两份 DCP 提案在 12 月 30 日清晨的状态</summary>

此处保留当次核对记录。Ascend #29355 已于北京时间 12 月 31 日合入，当前分支条件见上文。

**DCP 复制的是哪一份投影？** 两个提案尚未合入。[SGLang #63009](https://github.com/sgl-project/sglang/pull/63009) 让 Llama 目标模型的 [K/V 权重在 DCP 组内复制](https://github.com/sgl-project/sglang/blob/73d14673b1b8995e5d7917cfebe7bd05f59c9623/python/sglang/srt/models/llama.py#L212-L237)，Q/O 仍按 attention TP 切分。TP2、DCP2、4 个 KV 头时，每个 rank 对本地位置都需要 4 个头。作者在双进程 CPU、Triton 解释模式的合成测试中，KV 误差超过 0.003 的用例从 10/12 降到 0/12。[vLLM-Ascend #29355](https://github.com/vllm-project/vllm-ascend/pull/29355) 对接 [Core `61a780da`](https://github.com/vllm-project/vllm-ascend/blob/60d22403a18e1a09dce40ac6553d9fb308ab497a/.github/vllm-main-verified.commit#L1) 时检查的是 [dense MLA 的 Q 投影组](https://github.com/vllm-project/vllm-ascend/blob/60d22403a18e1a09dce40ac6553d9fb308ab497a/vllm_ascend/attention/context_parallel/common_cp.py#L22-L49)。PCP 大于 1、启用 SFA 或 LoRA 时不走 Q 复制，不能据此推断上述 Llama 路径已在昇腾验证。

</details>

### 同叫 Mooncake，谁发起、少传哪一块、什么时候能释放？

固定 Ascend V1 由 D 拉取。另看 vLLM Core，[`MooncakeConnector` 由 P 写，`MooncakePullConnector` 由 D 读](https://github.com/vllm-project/vllm/blob/562b8b37a009ec6062cb0de38ff5856af980c5cd/docs/features/mooncake_connector_usage.md#L21-L31)。后者即使收到完成 ID，租约过期也可能令目标块失效。SGLang DSA 的 [末块发送](https://github.com/sgl-project/sglang/blob/d13945b5875cd5d253fa3061b76fd200eebf7a76/python/sglang/srt/disaggregation/mooncake/conn.py#L3892-L3910) 还需交接 index-K 等模型附加状态。两端记录完整类名、布局和版本后才可比较实际字节。

<details>
<summary>按组核交接 · 租约、尾块、索引、空发送、取消与不同 TP 宽度</summary>

**先在两端记录 connector 的完整类名和版本。** 下列是三套独立上游实现。复用同一个传输库不代表控制协议相通，更不代表 P、D 可以任意混搭。[vLLM 的兼容表](https://github.com/vllm-project/vllm/blob/3e9433c5c4168e9d7b0772d3d1e7ff9cff3e8a0a/docs/features/mooncake_connector_compatibility.md#L21-L39)还区分按请求、逐层和 pull，同一模型换模式也要重查。

| 问题 | 沿源码追到分支 | 最小反例或对照 |
|---|---|---|
| 数据已经复制，D 就能读吗？ | vLLM [#61974](https://github.com/vllm-project/vllm/pull/61974) 后，[普通 Connector 是 P 写，PullConnector 是 D 读](https://github.com/vllm-project/vllm/blob/562b8b37a009ec6062cb0de38ff5856af980c5cd/docs/features/mooncake_connector_usage.md#L21-L31)。后者由 P 出借块并[逐读者记租约](https://github.com/vllm-project/vllm/blob/562b8b37a009ec6062cb0de38ff5856af980c5cd/vllm/distributed/kv_transfer/kv_connector/v1/mooncake/mooncake_pull_connector.py#L68-L157)，D 收到 [DoneAck 时检查过期 ID](https://github.com/vllm-project/vllm/blob/562b8b37a009ec6062cb0de38ff5856af980c5cd/vllm/distributed/kv_transfer/kv_connector/v1/mooncake/mooncake_pull_connector.py#L985-L1000)。 | [过期和丢 ACK 的测试](https://github.com/vllm-project/vllm/blob/562b8b37a009ec6062cb0de38ff5856af980c5cd/tests/v1/kv_connector/unit/test_mooncake_pull_connector.py#L1125-L1179)都让 D 收到完成 ID，目的块 10 却在错误集合。[非空读取结束](https://github.com/vllm-project/vllm/blob/562b8b37a009ec6062cb0de38ff5856af980c5cd/vllm/distributed/kv_transfer/kv_connector/v1/mooncake/mooncake_pull_connector.py#L1087-L1103)还须看失败请求或无效块；空读取可能只释放 P 的块。测试用真实控制通道和模拟数据搬运，不是网络测速。 |
| D 会重放最后一个 token，能省尾块吗？ | vLLM-Ascend [#24103](https://github.com/vllm-project/vllm-ascend/pull/24103) 的 [MemFabric Pull 配方](https://github.com/vllm-project/vllm-ascend/blob/86e5d7adc9ba54365cc85911362d20ca76275571/docs/source/user_guide/feature_guide/hisparse.md#L103-L111)是 **P 用 DCP、D 用 HiSparse 且 PCP=DCP=1**，两端 block size 相同。D [按组读取 host_resident](https://github.com/vllm-project/vllm-ascend/blob/86e5d7adc9ba54365cc85911362d20ca76275571/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake/pull_worker.py#L818-L836)，决定[区间右端](https://github.com/vllm-project/vllm-ascend/blob/86e5d7adc9ba54365cc85911362d20ca76275571/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake/pull_worker.py#L981-L1005)是否含末 token。 | 以 kernel block 128、已算 128、两端 prompt 均为 129 为例：普通组右端是 128，无须再拉；Host Source 右端是 129，必须取尾块。若 P 已截到 128，两者都受远端长度限制。记录实际传输的块，不把少传 1 token 直接折算成节省 1 token 的字节。 |
| P 的某一级已经写完 KV，为什么还等结果？ | SGLang [PP early send](https://github.com/sgl-project/sglang/blob/68aa558e6e57f93a3cc73d1332d3cee48f73d28f/python/sglang/srt/managers/scheduler_pp_mixin.py#L339-L405)允许符合条件的 MLA 非末级在本级 forward 完成后提前发末块，不等结果沿流水线返回；若对端不拉末级、还要本级提供辅助信息，就保留原路径。该开关还要求 Mooncake、统一 radix cache 等，排除 NPU、混合 MLA、KV 校验及 EAGLE。 | [#53821](https://github.com/sgl-project/sglang/pull/53821) 的 DeepSeek-V2-Lite-Chat，双节点 GB300，P PP4、D TP1、并发 8、6k–12k 入/16–32 出：交替三轮的平均输入吞吐 19,253→20,824 tok/s，TTFT p50 的均值 3565→3338 ms。作者没有单独测持页时间；验证 A/B 时另记各级 forward 结束、最后一块发出、D 可消费三个时间点。 |
| D 收齐各层 latent KV 就能做稀疏检索吗？ | SGLang [#61633](https://github.com/sgl-project/sglang/pull/61633) 已合入主线，修复 Mooncake 的 DSA 按层切分。未共享 CP/TP 组时，每个 D 都需要各 P 分管层的 index-K。[末块发送](https://github.com/sgl-project/sglang/blob/d13945b5875cd5d253fa3061b76fd200eebf7a76/python/sglang/srt/disaggregation/mooncake/conn.py#L3892-L3910)和[等宽 attention TP 的注册数](https://github.com/sgl-project/sglang/blob/d13945b5875cd5d253fa3061b76fd200eebf7a76/python/sglang/srt/disaggregation/common/conn.py#L2378-L2386)都要区分是否共享。 | P attention TP1/CP4 → D TP4，作者用 CPU Mooncake TCP（8 层目标 + 1 层 MTP）复现旧版各 D 缺 7 层 index-K，修后为 0。另有[内存复制测试](https://github.com/sgl-project/sglang/blob/d13945b5875cd5d253fa3061b76fd200eebf7a76/test/registered/unit/disaggregation/test_dsa_sharded_pd_transfer.py#L355-L374)在 `Success` 后逐字节比两类状态。[8×B300 复测](https://github.com/sgl-project/sglang/actions/runs/52393401045)通过，[GLM-5.2-NVFP4 主用例](https://github.com/sgl-project/sglang/blob/11ad5cbbc6c1b6d03f4107de559124d578c159b6/test/registered/e2e/models/test_dsa_glm52_pd_mtp_cp_layersplit.py#L23-L48)的 0.935 是 GSM8K 通过门槛。 |

**没有新 KV 页，能省掉末次发送吗？** SGLang [#62631](https://github.com/sgl-project/sglang/pull/62631) 已合入主线。[`_send_kv`](https://github.com/sgl-project/sglang/blob/56e7e12fe74f03d840904d208dbe522534e148ac/python/sglang/srt/disaggregation/prefill.py#L2741-L2766) 即使末段为空也要交接首 token 和 bootstrap room。默认元数据在主存。用 `SGLANG_CUSTOM_MEM_POOL=INTRA_NODE_NVLINK` 放到 GPU 后，提前拷完页号时元数据可能尚未写入，D 会一直等。修复后[单测核对顺序](https://github.com/sgl-project/sglang/blob/56e7e12fe74f03d840904d208dbe522534e148ac/test/registered/unit/disaggregation/test_dcp_pack.py#L209-L227)为页号事件、写元数据、新事件、发送。作者在单机 H200 上用 NVLink 跑 Qwen3-8B，一张卡做 P、四个 D 服务。打开默认关闭的 `SGLANG_DISAGG_PREFILL_POLL_TRANSFERS_WHILE_WAITING`，旧版三次启动都停滞。修复版两次均完成 584 条请求，其中一次还包含 #62579。

**失败路径也会拖慢健康请求。** SGLang [#56602](https://github.com/sgl-project/sglang/pull/56602) 区分“清空待发送队列”和“后台线程已放下取出的 chunk”。[P 端释放前的等待](https://github.com/sgl-project/sglang/blob/68aa558e6e57f93a3cc73d1332d3cee48f73d28f/python/sglang/srt/disaggregation/prefill.py#L944-L984)占用调度线程，同一轮共享[默认 5 秒](https://github.com/sgl-project/sglang/blob/68aa558e6e57f93a3cc73d1332d3cee48f73d28f/python/sglang/srt/environ.py#L901-L909)预算；超时会告警并继续释放，不保证所有在途读都结束。固定有效请求和到达时间，只改变取消发生在取出前还是取出后，同时看 `drained/timeout`、健康请求排队和占页时长，才能区分调度被阻塞与带宽不足。另看 P/D 角色切换。尚未合入的 [#62959](https://github.com/sgl-project/sglang/pull/62959) 提议，若某层失败、其他层仍在写，就在 [worker 退出超时](https://github.com/sgl-project/sglang/blob/593b481333629e3ae3e467a5bd59ecb6de217ae3/python/sglang/srt/disaggregation/mooncake/conn.py#L527-L535)时拒绝切换并保留注册内存。其 CPU 复现没有测 GPU 切换时延。

**同一批能接不同宽度的 P 吗？** [vLLM-Ascend v0.35.0rc1](https://github.com/vllm-project/vllm-ascend/releases/tag/v0.35.0rc1) 的实验性 [LayerwisePoolConnector](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc1/vllm_ascend/distributed/kv_transfer/pd_pool/connector.py#L26-L39) 由 D 按请求读 [`pool_pd_store_tp`](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc1/vllm_ascend/distributed/kv_transfer/pd_pool/scheduler.py#L166-L176)，缺省用本地 TP。[校验](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc1/vllm_ascend/distributed/kv_transfer/pd_pool/scheduler.py#L91-L116)要求生产者 Store TP 是 D 的正整数倍，跨 TP 还要有相容的 schema。D TP2 可以同批接 TP2、TP4，TP3 会被拒绝。[混批测试](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc1/tests/ut/distributed/ascend_store/test_pd_pool.py#L1066-L1144)用内存后端核对逐块恢复及续写键，该版 MemCache 交接用的 soft pin 仍是模拟实现。另一路 MooncakeConnectorV2 若开 [`local_decode_benchmark`](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc1/vllm_ascend/distributed/kv_transfer/kv_p2p/mooncake/connector.py#L154-L171)，D 会把每条请求改为虚拟预填，跳过 prompt KV 传输。

**共享 DRAM 后，D 直接读池吗？** [Ascend #29589](https://github.com/vllm-project/vllm-ascend/pull/29589) 给出 Qwen3.6-35B-A3B-W8A8、单机 910B3 的新配方。八卡主机上[实际用六卡](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/docs/source/tutorials/models/Qwen3.6-35B-A3B.md#L1882-L1896)，四个 P 各 TP1/DP1，D 为一个 TP1/DP2 端点。[P](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/docs/source/tutorials/models/Qwen3.6-35B-A3B.md#L2109-L2129) 与 [D](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/docs/source/tutorials/models/Qwen3.6-35B-A3B.md#L2252-L2273) 都配 `MultiConnector`，但 `AscendStoreConnector.enable_lookup` 在 P 为真、D 为假。[前缀查存走 Memcache，当前请求交接走 MooncakeConnectorV2](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/docs/source/tutorials/models/Qwen3.6-35B-A3B.md#L1270-L1278)。先按[实例隔离 engine ID 和 lookup IPC 标识](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/docs/source/tutorials/models/Qwen3.6-35B-A3B.md#L2023)，再固定 D、只换 P，分别看恢复前缀与 P→D 的实际字节。`lookup_rpc_port` [只标识本机 IPC](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/docs/source/user_guide/feature_guide/kv_cache_pool_ascend_store.md#L1717-L1719)，仍需逐进程检查 TCP 握手和控制端口有无重叠。作者给出了该部署的验证说明，缺该配方在 910B2 上的收益对照。

**单源回退也要查组。** P/D 交接发生前先核对目标端点还能恢复哪些滑窗或递推组。若使用混合缓存，核对[区间读取退回单源的 CPU 反例](../kv-cache-memory/industry.md#同样命中-96-个-token数据从哪里来什么时候可用)，同时保存每组块数与重放起点。

</details>

<details>
<summary>按设备核链路 · NIXL / UCX、Google TCPXO、Mooncake 多网卡与微测后端</summary>

**NIXL 下层也有分支。** [v1.6.0 的 UCX 后端](https://github.com/ai-dynamo/nixl/blob/v1.6.0/src/plugins/ucx/ucx_backend.cpp#L42-L54) 默认关闭 scatter-gather list（SGL）卸载。[#2988 后的主线](https://github.com/ai-dynamo/nixl/blob/4b74414130ace44e5b0018a544f9c283777435ae/src/plugins/ucx/ucx_backend.cpp#L51-L74)在有 SGL 头文件时默认开启。启用 failover 错误处理或实际加载的 UCX 低于 1.24 时，即使请求开启，也会走[普通传输](https://github.com/ai-dynamo/nixl/blob/4b74414130ace44e5b0018a544f9c283777435ae/fern/docs/pages/user-guide/backends/ucx.md#L63-L67)。先检查运行库和错误模式，再把提交成本变化归到网卡。

**Google Cloud 上能否照搬 TCPXO 配置？** [NIXL #2600](https://github.com/ai-dynamo/nixl/pull/2600) 合入了 GPUDirect-TCPXO 插件。[`registerMem`](https://github.com/ai-dynamo/nixl/blob/a0a8baa80a9d3e4ca3d4019fdf243a2b302d69eb/src/plugins/gpudirect_tcpxo/tcpxo_backend.cpp#L372-L385) 只收 `VRAM_SEG`，非显存段返回不支持。[关闭硬件构建](https://github.com/ai-dynamo/nixl/blob/a0a8baa80a9d3e4ca3d4019fdf243a2b302d69eb/src/plugins/gpudirect_tcpxo/README.md#L95-L100) 会用桩替代 RxDM、DXS 并跳过 CUDA 调用。[插件说明](https://github.com/ai-dynamo/nixl/blob/a0a8baa80a9d3e4ca3d4019fdf243a2b302d69eb/src/plugins/gpudirect_tcpxo/README.md#L1-L6) 写有 A3 High 和 Mega，但 [Compute Engine 的机型表](https://docs.cloud.google.com/compute/docs/gpus/gpudirect)把 TCPXO 分配给 A3 Mega，High/Edge 列为 TCPX。这里只采用双方一致的 Mega 范围。查 [RxDM 固页和 IPU 路径](https://github.com/ai-dynamo/nixl/blob/a0a8baa80a9d3e4ca3d4019fdf243a2b302d69eb/src/plugins/gpudirect_tcpxo/README.md#L32-L40) 及已加载的传输插件，不能凭软件单测推定高带宽。此处 A3 是云实例系列名。

**RDMA 有多张网卡，为什么只用其中几张？** [Mooncake v0.3.15-rc1](https://github.com/kvcache-ai/Mooncake/releases/tag/v0.3.15-rc1) 中 TENT 的 [`enable_smart_scheduling`](https://github.com/kvcache-ai/Mooncake/blob/v0.3.15-rc1/docs/source/design/tent/slice-spraying.md#L234-L242) 默认关闭。[`allocateInRound`](https://github.com/kvcache-ai/Mooncake/blob/v0.3.15-rc1/mooncake-transfer-engine/tent/src/transport/rdma/quota.cpp#L657-L694) 按掩码与 NUMA 条件筛选，默认只在第一个有可用设备的优先级内轮询。[`endRound`](https://github.com/kvcache-ai/Mooncake/blob/v0.3.15-rc1/mooncake-transfer-engine/tent/src/transport/rdma/quota.cpp#L734-L745) 才按卡累加本轮分派字节。先对照启动报告和各端口流量，分派计数不能代替对端完成。[#6883 的微测](https://github.com/kvcache-ai/Mooncake/pull/6883)用单机双 RoCE 网卡、主存 WRITE、每批 4,096 个不相邻的 4 KiB 块。8 线程带宽 24.95→29.70 GB/s，单线程仅 14.27→14.49 GB/s。两臂都叠加了其他补丁，不能当成候选版的 GPU 交接收益。

**只选一张卡能缩短启动吗？** Mooncake [#6902](https://github.com/kvcache-ai/Mooncake/pull/6902) 合入主线后，[CPU 探测](https://github.com/kvcache-ai/Mooncake/blob/608f25b92a5717f05806d83759e085b2f9f8bff6/mooncake-transfer-engine/tent/src/platform/cpu_probe.cpp#L153-L161)先按名称排除设备，再打开端口。作者在 8 网卡主机上关掉 CUDA、保留通知，交替运行，选 1 张时初始化中位数 112→44 ms（12 次），全选为 222→217 ms（6 次）。CUDA、ROCm、Ascend 各自的探测路径原本就不在此处打开设备。

**微测到底选了哪个后端？** [Mooncake v0.3.15-pre2 的 `tebench`](https://github.com/kvcache-ai/Mooncake/blob/v0.3.15-pre2/mooncake-transfer-engine/benchmark/main.cpp#L488-L498) 按 `--backend=classic` 创建 runner，但启用 TENT 的构建仍可能受 `MC_USE_TENT=1` 或旧名 `MC_USE_TEV1=1` 影响。主线 [#6894](https://github.com/kvcache-ai/Mooncake/pull/6894) 在[两端](https://github.com/kvcache-ai/Mooncake/blob/f80ed5ab61e302d9ba1d61930204de4c0587cdd8/docs/source/performance/mooncake/tebench.md#L38-L44) 都[先清除变量再构造 Classic runner](https://github.com/kvcache-ai/Mooncake/blob/f80ed5ab61e302d9ba1d61930204de4c0587cdd8/mooncake-transfer-engine/benchmark/main.cpp#L644-L650)。作者用本机 4 KiB TCP 读写在 `44a3ce8` 复现崩溃，修后通过 10/10。修改只涉及微测，传输库的后端选择逻辑未变。

</details>

### 故障后谁还能继续出字

单次加载失败查 `kv_load_failure_policy`。进程组故障查主线 `request_failure_policy` 和通信组恢复。计划缩容先停止派单，再排空或迁移旧流。分列最后已交付 token、故障轮次、状态切换、通信组重建、首次正确应答和恢复原有 goodput 的时间。热备接单不等于旧流恢复。[已出字，换实例怎样续推？](#华为-mindie-motor-怎样续推已出字的请求)

<details>
<summary>Ascend 重试与缩容、SGLang 暂停和 MindIE Motor 续推</summary>

一次加载失败、进程组故障和有计划缩容需要不同证据。以下按 Ascend `51133d99` 与其 CI 指定的 Core `49130c54` 阅读。固定版 NPU 的 [`_NpuAll2AllManager`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/device_communicators/npu_communicator.py#L23-L39) 仅提供占位检查，不能把下面的恢复流程当成固定版已有能力。

1. **先确定旧请求的去向。** 启用 `--enable-fault-tolerance` 后，[`EngineCoreSentinel.on_fault`](https://github.com/vllm-project/vllm/blob/49130c548905a096cc70e91a16de356e1ac4b834/vllm/v1/fault_tolerance/engine_core_sentinel.py#L164-L221) 处理可能被失败步骤写坏的块。[`request_failure_policy`](https://github.com/vllm-project/vllm/blob/49130c548905a096cc70e91a16de356e1ac4b834/vllm/config/fault_tolerance.py#L43-L49) 默认 `fail`，结束未完成请求。选 `recompute` 才把运行请求抢占回队，并清理旧的在途计数。这与 connector 的 `kv_load_failure_policy` 分开。诊断期间和进程已死时都不能直接当作 `UNHEALTHY` [接收恢复命令](https://github.com/vllm-project/vllm/blob/49130c548905a096cc70e91a16de356e1ac4b834/vllm/v1/fault_tolerance/engine_core_sentinel.py#L120-L139)。
2. **重试要处理旧传输。** [`retry` 的 `abort=true`](https://github.com/vllm-project/vllm/blob/49130c548905a096cc70e91a16de356e1ac4b834/vllm/v1/fault_tolerance/engine_core_sentinel.py#L360-L370) 可覆盖保留请求的选择。Ascend [`WorkerSentinel.retry`](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/worker/sentinel/npu_worker_sentinel.py#L186-L220) 先协调故障分类与传输处理，再重置、恢复通信组和所需资源，成功后才清故障标记。可沿 [Mooncake 接收与执行线程退出](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/worker/sentinel/mooncake_recovery.py#L126-L145) 及[支持的 worker 类型](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/worker/sentinel/mooncake_recovery.py#L147-L174) 核对，严格模式下不能把未支持的 connector 当成已恢复。记录 `reset_prefix_cache`、`kv_transfer_recovered`，另验首笔新交接。
3. **移除 rank 要重新安置专家。** Core [核对失效 DP 集合](https://github.com/vllm-project/vllm/blob/49130c548905a096cc70e91a16de356e1ac4b834/vllm/v1/fault_tolerance/engine_core_sentinel.py#L372-L423)，若移走原 store 主节点还需新地址和端口。[worker](https://github.com/vllm-project/vllm/blob/49130c548905a096cc70e91a16de356e1ac4b834/vllm/v1/worker/sentinel/gpu_worker_sentinel.py#L206-L266) 根据 TP/PCP 推导失效 EP rank，重分配专家并退役旧通信器。Ascend [`scale_down`](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/worker/sentinel/npu_worker_sentinel.py#L338-L398) 要求 EPLB 与冗余专家，拒绝 950。普通 MC2 还要求关闭融合 MC2、不用 hierarchy 且具备 V2 dispatch 接口。最后需通过 dummy batch。[四卡测试设计](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/tests/e2e/pull_request/four_card/fault_tolerance/test_fault_tolerance_e2e.py#L525-L553) 移走 DP rank 1，让 2、3 重映射为 1、2，并在幸存者上验证新请求。它不验证旧流逐 token 连续交付。

**扩 EP 时，旧流必须停多久？** [SGLang #45560](https://github.com/sgl-project/sglang/pull/45560) 已合入主线。[默认同步扩容](https://github.com/sgl-project/sglang/blob/9d91aa7eeddbaabf8d451179347ca1a3b90368cd/docs/docs/advanced_features/expert_parallelism.mdx#L263-L286)，开启 `--elastic-ep-live-scale` 才能让旧 rank 在新成员建连时继续服务。需 Mooncake PG、支持 live connect 的 NIXL EP CUDA wheel（≥1.5.0），并将 `--max-ep-size` 设得比起始 EP 大。attention TP/CP、DCP、PP 均为 1，不支持投机解码。复用图还需 dense TP1、DP LM head 和非 LP 分发算法。开启 `--elastic-ep-reuse-cuda-graph` 后，仅新 rank 捕获图，旧 rank [检查图与缓冲地址](https://github.com/sgl-project/sglang/blob/9d91aa7eeddbaabf8d451179347ca1a3b90368cd/python/sglang/srt/elastic_ep/live_scale.py#L217-L242)，最终[排空重叠结果并接纳新成员](https://github.com/sgl-project/sglang/blob/9d91aa7eeddbaabf8d451179347ca1a3b90368cd/python/sglang/srt/managers/scheduler.py#L2655-L2661)仍会暂停。PR 作者在五个 H100 80GB 节点上跑 DeepSeek-V3 FP8，EP32→40，128 条长流固定在原 rank，另加 8 条短请求/秒。与同步扩容相比，在线准备加图复用把提交到 ready 从 51.08 缩到 24.37 秒，窗口内最长输出空档从 36.21 缩到 1.37 秒。故障补员仍走同步路径。

#### 华为 MindIE Motor 怎样续推已出字的请求？

按[部署条件](https://github.com/Ascend/MindIE-Motor/blob/0c3b64871da8d589627ed5e728072c7642db1ae5/docs/zh/user_guide/features/fault_tolerance/request_rescheduler.md#L27-L50)开启默认关闭的 `reschedule_config.enable`。vLLM 的 `n=1` 文本流尚未结束，遇到可重试故障先查[续推资格](https://github.com/Ascend/MindIE-Motor/blob/0c3b64871da8d589627ed5e728072c7642db1ae5/motor/coordinator/router/rescheduler/rescheduler.py#L139-L158)。要有健康实例，输入和已输出的 token ID 都须完整。[拼接 ID](https://github.com/Ascend/MindIE-Motor/blob/0c3b64871da8d589627ed5e728072c7642db1ae5/motor/coordinator/router/rescheduler/rescheduler.py#L224-L252) 后，可转换的 Chat 改走 Completions。[单测](https://github.com/Ascend/MindIE-Motor/blob/0c3b64871da8d589627ed5e728072c7642db1ae5/tests/coordinator/router/test_rescheduler.py#L353-L425)中输入 `[1,2]`，已出 `[10]`，P、D 都收到 `[1,2,10]`。`max_tokens` 在 P 端保持 1，D 端[从 8 减到 7](https://github.com/Ascend/MindIE-Motor/blob/0c3b64871da8d589627ed5e728072c7642db1ae5/motor/coordinator/router/rescheduler/rescheduler.py#L266-L293)。再让下一段可见文本缺少 ID，或给 Chat 加 `tools`，均应拒绝续推。

</details>

<a name="企业部署与社区实现"></a>



## 企业实践与部署边界

沿同一条请求对读 [DeepSeek 的昇腾栈](../../organizations/DeepSeek.md#ascend-full-stack-refresh-2026-11-26--28)、[华为超节点披露](https://www.hiascend.com/activities/dynamic-news/796)、[Moonshot](../../organizations/Moonshot-Kimi.md)、[字节跳动与火山引擎](../../organizations/ByteDance.md)和 [NVIDIA](../../organizations/NVIDIA.md)。查部署时先确定谁负责准入、谁拥有传输缓冲、故障时谁能回收。报告所述拓扑只对应报告中的系统。

<a name="公开实现能验证服务的哪一段"></a>



### 公开实现能验证什么

| 从公开资料能查到哪里 | 下一步怎样核验 |
|---|---|
| DeepInfer 公开分阶段容量和计算扫点，生产资料另述 P、D 选址 | 先读[公开代码与生产拓扑](#deepseek-production-topology-parallelism-traffic-and-fleet-lifecycle)。两条离线曲线缺交接与排队，不能相加当在线 TTFT |
| NVIDIA Dynamo 负责选 worker，NIXL 负责传输 | [Dynamo v1.8.0 已知问题](https://docs.nvidia.com/dynamo/v1.8.0/reference/releases/known-issues)提到 P/D 重启后可能挂起或返回 500。权重热备唤醒后，单独验证旧页复用和第一次新交接 |
| 火山 VKE 的部署模板与方舟缓存 API 公开了不同层次 | [ServingKit 部署指南](https://docs.volcengine.com/docs/vke/deploying-a-text-model-ai-inference-application?lang=zh)里 P、D 默认开 RDMA，路由器默认关。[Chat/Responses 的隐式缓存约定](https://docs.volcengine.com/docs/ark/context-cache?lang=zh)中 `prompt_cache_key` 只增强亲和，不能反推出内部打分和生产拓扑 |

<details>
<summary>厂商证据 · DeepSeek、MiniMax、华为、阿里、NVIDIA、IBM / Red Hat 和 AMD</summary>

| 系统 | 有一手证据的机制或结果 | 证据边界与反例 |
|---|---|---|
| DeepSeek V4.1 Flash / DeepInfer | [分阶段离线扫描](https://github.com/deepseek-ai/DeepInfer/blob/f894829c56c72ac9cfc5ecae95fbe3583c9b0e60/README.md#performance-benchmarks)用 SM100 的 P4、D64，或 Ascend 950 的 P8、D64。每个阶段各自在一个 scale-up 域内测量。 | [生产设计](#deepseek-production-topology-parallelism-traffic-and-fleet-lifecycle)解释配置选择。两次扫描没有在线交接，[KV 管理和负载均衡](https://github.com/deepseek-ai/DeepInfer/blob/f894829c56c72ac9cfc5ecae95fbe3583c9b0e60/doc/inference_deployment_qa.md#L19-L21)也未完整公开。 |
| MiniMax M4 / Forge / MFlashKV | [M4 报告导读，3.3.1–3、6.4.1 节](../../organizations/MiniMax.md#minimax-m4--modelsystemhardware-co-design-2026-12-04)区分超节点内外方案，含独立 indexer、DP→TP GEMM 与通信融合、AFD 的 EP16 微批聚合与 INT8 combine。Forge 涉及 KV 迁移及经 RDMA 切换检查点、教师模型。[Forge V2.0](https://www.minimax.io/blog/forge-v2) 从 AFlow 取会话信息，比较收益和切换成本，预建图与地址空间、切换时重分片权重。 | 披露的 5–10 s 是 rollout 原地切换 P/D 角色的时间。[MFlashKV 接口](https://github.com/MiniMax-AI/MFlashKV/blob/3bcbf26cca40efcdc13659608851bdfb58d89649/API_IOLINK.md)在原生流上提交和完成，调用者持页到 finish，逐请求确认成功再消费。[支持矩阵](https://github.com/MiniMax-AI/MFlashKV/blob/3bcbf26cca40efcdc13659608851bdfb58d89649/README.md#build)区分 Hopper 及更新 GPU 的 RoCE 与 950 的 AIV/UDMA。公开昇腾示例只到同机 DRAM，不能验证 910B2、远端 SSD 整链或 M4 的调度与缓存规划。 |
| 华为 xDeepServe / CloudMatrix384 | [系统报告第 5 节](https://arxiv.org/html/2508.02520)中，D 检查容量后触发 DistFlow 接收，显式确认完成才释放 P 的页。Attention–MoE 激活另走 A2E/E2A。作者报告 910B 做 P、910C 做 D，经 RoCE/VPC 连接。 | 这套部署不改变 vLLM-Ascend Mooncake 的 A2/A3 兼容范围。每 910C 芯片约 2400 tokens/s 对应约 50 ms TPOT，另述的 35 ms 是生产目标。 |
| Alibaba RTP-LLM | [作者系统论文第 5 节、算法 1](https://arxiv.org/html/2605.29639#S5)区分 GPU、本地 CPU、远端 CPU 与分布式存储。本地未命中时，远端 CPU 层通过 RDMA 把块取回本地。 | 这是前缀复用的数据路径，并不证明某次 P/D 交接由 P 推送或 D 拉取。对照两端 reservation、生产者/消费者和最后一次完成事件，不由 RDMA 一词推断传输方向。 |
| NVIDIA Dynamo / GMS | [Shadow engine 设计](https://developer.nvidia.com/blog/restore-llm-inference-capacity-in-seconds-with-shadow-engine-recovery-in-nvidia-dynamo/)将 GPU 权重映射的生命周期与活跃进程分开，热备提前准备通信组和图。[v1.7.0 已知问题](https://docs.dynamo.nvidia.com/dynamo/reference/releases/known-issues)包括 TensorRT-LLM P 端因等 KV 容量而未计入负载的请求，以及 vLLM 在 TP、显式 KV 字节预算和持久化接管组合下拒收旧页布局。 | [v1.8.0 发布组合](https://docs.nvidia.com/dynamo/v1.8.0/reference/releases/v1-8-0)是 vLLM 0.35.0、SGLang 1.0.0、TensorRT-LLM 1.4.0rc5。[该版列出](https://docs.nvidia.com/dynamo/v1.8.0/reference/releases/known-issues) vLLM TP2 留存 KV 时热备可能唤醒失败，禁用持久化则另分配缓存。另一故障是 P 或 D 被驱逐或重启后，NIXL RDMA 可挂起 30 秒或报 HTTP 500。分别验权重接管、旧页可用和首笔新交接。 |
| IBM Research / Red Hat · CurveBender | [GLM-5.3 生产试点，图 9–10](https://llm-d.ai/blog/running-llm-d-in-production)每组 32×H100，P、D 按同一版本滚动替换。约五周内，停派后排空中位数分别为 98、169 秒。一次 130 分钟的滚动升级中，代理记录约 10.5 万次成功响应，路由器没有因容量拒绝请求。 | [llm-d-router v1.1.0](https://github.com/llm-d/llm-d-router/blob/v1.1.0/pkg/epp/framework/plugins/requesthandling/screener/disaggregatedsetrollout/README.md#L147-L160) 中，Coordinator 将 P 选定的 `x-llm-d-disagg-revision` 带到 D。[已带版本的请求](https://github.com/llm-d/llm-d-router/blob/v1.1.0/pkg/epp/framework/plugins/requesthandling/screener/disaggregatedsetrollout/screener.go#L79-L112)不再重选，找不到匹配端点[返回 503](https://github.com/llm-d/llm-d-router/blob/v1.1.0/pkg/epp/framework/plugins/requesthandling/screener/disaggregatedsetrollout/README.md#L617-L624)。服务持续接流也可能丢失热前缀，报告中另一次升级的 P 端缓存命中占比从 95.9% 降到 90.8%。 |
| AMD · MoRI-IO | [llm-d 的 MI355X 对照，附录 A–B](https://llm-d.ai/blog/serving-long-context-workloads-with-llm-d-and-mori)在两台各 8 卡、GLM-5.3 Quark（MXFP4 专家、FP8 attention）、每卡一个会话、256k 热历史 + 30k 新输入、输出 1k 时，1P1D 各 DP8/EP8/TP1，D 经 RDMA 只读缺块。相对每节点两个四卡共置副本，引擎步时 P99 从 316–322 降到 71–73 ms，客户端 TTFT P90 从 6.2 增至 14.0–14.1 秒，每卡输出从 37.6 降到 31.8 tok/s。 | 每个部署或节点只跑一次，分批、会话绑定与副本宽度也变了。另看 [ATOM #4047](https://github.com/ROCm/ATOM/pull/4047) 合入的 [UALoE 配方](https://github.com/ROCm/ATOM/blob/f425522d1709a0073040b526a20a1619681e7ef5/recipes/pd_disaggregation_guide.md#L324-L338)，双节点 MI455X 跑 DeepSeek-V4.1-Flash，P、D 各 TP1/DP4/EP4。[fabric 要求 D 选 write](https://github.com/ROCm/ATOM/blob/f425522d1709a0073040b526a20a1619681e7ef5/atom/kv_transfer/disaggregation/moriio/settings.py#L40-L73)，D [等计算流用完旧页和 STATE 槽](https://github.com/ROCm/ATOM/blob/f425522d1709a0073040b526a20a1619681e7ef5/atom/kv_transfer/disaggregation/moriio/fabric_connector.py#L236-L260)才请 P 写入。 |

</details>

<details>
<summary>英文资料对照 · 公开实现与报告分别覆盖哪一步</summary>

## Industry practice & engineering developments

**MiniMax M4 (Dec 2026; first-party report, §§3.3.1–3, 6.4.1).** [System map](../../organizations/MiniMax.md#minimax-m4--modelsystemhardware-co-design-2026-12-04): separate indexer devices, DP-to-TP fused GEMM/communication, and AFD with EP16 microbatch aggregation and INT8 combine; Forge adds dynamic P/D roles, KV migration and RDMA checkpoint/teacher switching. Supernode and non-supernode designs have distinct constraints.

Use [DeepSeek’s Ascend stack](../../organizations/DeepSeek.md#ascend-full-stack-refresh-2026-11-26--28), [Huawei’s supernode report](https://www.hiascend.com/activities/dynamic-news/796), [Moonshot](../../organizations/Moonshot-Kimi.md), [ByteDance](../../organizations/ByteDance.md) and [NVIDIA](../../organizations/NVIDIA.md) for communication, disaggregated execution and production topology.

### What is open, and which part of serving does it cover?

| System | First-party engineering evidence | Boundary |
|---|---|---|
| DeepSeek V4.1 Flash / DeepInfer | [Offline phase sweeps](https://github.com/deepseek-ai/DeepInfer/blob/f894829c56c72ac9cfc5ecae95fbe3583c9b0e60/README.md#performance-benchmarks) use SM100 P=4/D=64 or Ascend 950 P=8/D=64 within one scale-up domain per phase. | The [production design](#deepseek-production-topology-parallelism-traffic-and-fleet-lifecycle) does not turn these separate sweeps into online P/D measurements. [KV management and load balancing](https://github.com/deepseek-ai/DeepInfer/blob/f894829c56c72ac9cfc5ecae95fbe3583c9b0e60/doc/inference_deployment_qa.md#L19-L21) are not fully open. |
| MiniMax M4 / Forge / MFlashKV | [Forge V2.0](https://www.minimax.io/blog/forge-v2) describes predictive rollout scheduling: AFlow collects live sessions, Forge weighs expected savings against switching cost, and reports a 5–10 s in-place P/D role switch with graphs/address space prepared at startup and weights resharded at the switch. [MFlashKV's public API](https://github.com/MiniMax-AI/MFlashKV/blob/3bcbf26cca40efcdc13659608851bdfb58d89649/API_IOLINK.md) exposes submit/finish on a native stream; caller-owned pages remain live through finish and consumption requires per-request success. | Forge's 5–10 s is a rollout-plane reconfiguration time, not per-request latency. MFlashKV is released storage transport, not the full M4 scheduler or model-aware cache planner. Its pinned [support matrix](https://github.com/MiniMax-AI/MFlashKV/blob/3bcbf26cca40efcdc13659608851bdfb58d89649/README.md#build) distinguishes CUDA Hopper+/RoCE and Ascend 950 AIV/UDMA; the public Ascend example is a same-host DRAM target, not evidence of 910B2 or a full remote-SSD serving run. |
| Huawei xDeepServe / CloudMatrix384 | [Primary system report §5](https://arxiv.org/html/2508.02520) describes D-side capacity checks triggering a DistFlow receive, explicit completion before P releases pages, and a separate A2E/E2A path for Attention–MoE activations. It reports a 910B-P/910C-D deployment over RoCE/VPC. | This is evidence for that stack, not an override of the vLLM-Ascend Mooncake A2/A3 support matrix. The headline 2400 tokens/s per 910C chip at about 50 ms TPOT and the 35 ms TPOT production target are different points. |
| Alibaba RTP-LLM | [作者系统论文 §5、算法 1](https://arxiv.org/html/2605.29639#S5)区分 GPU、本地 CPU、远端 CPU 与分布式存储；本地未命中时，远端 CPU 层通过 RDMA 把块取回本地。 | 这是前缀复用的数据路径，并不证明某次 P/D 交接由 P 推送或 D 拉取。对照两端 reservation、生产者/消费者和最后一次完成事件，不由 RDMA 一词推断传输方向。 |

</details>

<details>
<summary>火山的缓存命中口径与 Fireworks 的布局对照</summary>

**火山引擎公开的是哪层配置？** [ServingKit 部署指南](https://docs.volcengine.com/docs/vke/deploying-a-text-model-ai-inference-application?lang=zh)中，支持分离的模板分别配置 P、D 与可选 Sglang-router。P、D 默认开 RDMA，路由器默认关闭。对照[套件说明](https://docs.volcengine.com/docs/vke/servingkit-overview?lang=zh)时，查服务实例和网络设备即可验证部署选择。方舟 [Chat/Responses 的隐式缓存约定](https://docs.volcengine.com/docs/ark/context-cache?lang=zh)则把 `prompt_cache_key` 作为亲和提示。同一键建议每分钟不超过 15 次，扩缩容或故障切换可改派。固定前缀、长度和速率，分别看 Chat 的 `usage.prompt_tokens_details.cached_tokens` 与 TTFT。Batch 的 `cached_tokens` 固定为 0，不能作命中率。文档未公开方舟内部的实例打分、KV 协议或豆包生产拓扑。

**Fireworks：少搬字节和少提交传输，是两种优化。** [DeepSeek V4.1 Flash 1017 的 FireAttention 部署说明](https://fireworks.ai/blog/ultra-fast-now-generally-available)把行内 padding 减少和同一 token 块的多层状态连续放置分开：前者使每个 decode step 读取的缓存数据约少 10%，未降低精度；后者把逐层散拷变成少量大传输。可拆成同精度、同有效 token 下的两组对照：固定分组改行跨度，查实际读字节；固定字节改分组，查描述符数和尾块到达。若必须等所有层才可发，批量复制还可能挤掉逐层重叠；这是待检验的取舍，不是该部署报告的回退。[企业入口](../../organizations/Fireworks-AI.md)

</details>

<a name="deepseek-如何确定并行度分派请求与恢复容量"></a>



### DeepSeek 的生产拓扑、选址与扩缩容

[生产 GPU 拓扑](https://github.com/deepseek-ai/DeepInfer/blob/f894829c56c72ac9cfc5ecae95fbe3583c9b0e60/doc/inference_deployment_qa.md#L41-L69)将视觉编码、P、D 与存储分开。P 用 EP2–8/DP2–8 控制不均与 NVLink 流量，D 用 EP64–128/DP64–128 减少每步读取专家权重的开销。该配置未用 TP、CP。作者称 CP 虽能降低尾部 TTFT，也可能加重专家不均，在其端到端对照中比 DP 最多慢 5%。

<details>
<summary>公开源码能验证页预算和全组待办，生产报告另给分阶段路由与迁移条件</summary>

**从公开代码能核到哪里？** [DeepInfer 的发布范围](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/README.md#L33-L44) 明列缺失的完整 KV 系统、阶段拆分与跨 DP 负载均衡。可以直接验下面两个更小的问题。

- [`profile_num_available_blocks`](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/deepinfer/worker/base.py#L227-L244) 从预算扣除峰值占用与两份状态空间。[world 组先 SUM 求平均](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/deepinfer/worker/base.py#L261-L290)，NPU 上计划字节向下对齐 1 GiB，再取各 rank 可用大页折算块数的 MIN 限制计划块数，最后向下取偶数。例如计划 1024 块、最紧 rank 只能给 999 块，实际统一到 998 块。扩 EP 后先查各 rank 的 `free_1g`，平均空闲内存解释不了这条上限。
- [建组代码](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/deepinfer/model_executor/parallel_utils/parallel_state.py#L143-L181) 同时建 DP 设备组和 Gloo CPU 组。[`has_unfinished_requests`](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/deepinfer/engine/llm_engine.py#L694-L708) 把调度器和结构化输出构建器的待办合在一起。开启 `DEEPINFER_ZERO_OVERHEAD_SCHEDULING` 时走 CPU 组，关闭时走设备组，多 rank 对未完成标志做 MAX。这个判断只回答是否还有请求待办，无法推出哪台机器会被选中。

| 问题 | 机制和验证点 |
|---|---|
| 950 上交换 token | [DeepEP-Ascend](https://github.com/deepseek-ai/DeepEP-Ascend/blob/f5ea3045ba7f5c181b10f804f1eabd572db7b431/README.md#L3-L21) 用 HCOMM/UBMEM/URMA。FP8 dispatch、BF16 combine 披露时间不含末尾处理。[缓存的 dispatch](https://github.com/deepseek-ai/DeepEP-Ascend/blob/f5ea3045ba7f5c181b10f804f1eabd572db7b431/deep_ep/buffers/ep.py#L404-L428) 复用路由，[测试](https://github.com/deepseek-ai/DeepEP-Ascend/blob/f5ea3045ba7f5c181b10f804f1eabd572db7b431/tests/ep/test_ep.py#L328-L368)保留 token 数与专家索引、替换 token 值。延迟的复制收尾发生在 `current_stream_wait()`，测到消费者才算完整。 |
| EPLB 搬专家 | [GPU 负载均衡](https://github.com/deepseek-ai/DeepInfer/blob/f894829c56c72ac9cfc5ecae95fbe3583c9b0e60/doc/inference_deployment_qa.md#L123-L131)复制热门专家，D 的重放置频率低于 P。[NPU shuffle](https://github.com/deepseek-ai/DeepInfer/blob/f894829c56c72ac9cfc5ecae95fbe3583c9b0e60/deepinfer/model_executor/eplb/shuffle_ops.py#L190-L224) 在专用流用 [SHMEM UDMA GET](https://github.com/deepseek-ai/DeepInfer/blob/f894829c56c72ac9cfc5ecae95fbe3583c9b0e60/csrc/eplb/asc/udma_copy.asc#L39-L55) 取**权重**，与本地复制和规划重叠，返回等待函数。把消费者暴露出的等待与每步 token 交换分开测。 |
| P 拉取，D 接收分派 | [生产路由](https://github.com/deepseek-ai/DeepInfer/blob/f894829c56c72ac9cfc5ecae95fbe3583c9b0e60/doc/inference_deployment_qa.md#L133-L161)按完整上下文 <16K、16–64K、64–256K、≥256K 分组，前缀跨引擎可访问，各 P 引擎按剩余时间额度从不同组拉取请求，组内分给当前额度负载最低的 rank。单卡 FIFO，用已算前缀与待算 query 长度拟合代价，在 32,768-token 预算内求 chunk，DP 组对时间预算取 MIN。D 同时平衡运行请求数与总 KV 长度。即使两侧各有八条请求，更长历史仍会增加 attention 成本。比较路由时固定到达、长度和前缀状态。 |
| 机群生命周期 | [计划缩容与意外故障](https://github.com/deepseek-ai/DeepInfer/blob/f894829c56c72ac9cfc5ecae95fbe3583c9b0e60/doc/inference_deployment_qa.md#L247-L265)分两条路径。收到终止通知后给 decode 1 分钟自然结束，再把残余请求和 KV 一次性交给其他引擎。大 EP 域一张卡故障可能使整个实例不可用，重启时按健康卡数重定 EP 度。扩缩容各看 P 的非缓存 token、D 的运行请求数，别套用正常路由的双负载指标。有通知的迁移也不能验证突然掉卡后的恢复。 |
| 缓存与选址 | [KV 专题](../kv-cache-memory/industry.md#deepseek-production-kv-state-and-storage)说明共享存储怎样改变选址约束。要测亲和路由，先核是否所有副本都能访问同一前缀。 |

</details>

<details>
<summary>英文资料对照 · 生产拓扑、并行、选址与扩缩容</summary>

### DeepSeek production topology: parallelism, traffic and fleet lifecycle

[Production GPU deployment](https://github.com/deepseek-ai/DeepInfer/blob/f894829c56c72ac9cfc5ecae95fbe3583c9b0e60/doc/inference_deployment_qa.md#L41-L69): separate Vision Encoder, Prefill, Decode and storage. P uses EP2–8/DP2–8 to limit imbalance and NVLink traffic; D uses EP64–128/DP64–128 to reduce per-step expert weight traffic. This configuration uses neither TP nor CP. In DeepSeek’s comparison, CP lowers tail TTFT but can worsen expert imbalance and run up to 5% slower end to end than DP.

| Problem | Mechanism |
|---|---|
| Token exchange · Ascend 950 | [DeepEP-Ascend](https://github.com/deepseek-ai/DeepEP-Ascend/blob/f5ea3045ba7f5c181b10f804f1eabd572db7b431/README.md#L3-L21) uses HCOMM/UBMEM/URMA. The reported FP8 dispatch and BF16 combine times exclude final epilogues. [Cached dispatch](https://github.com/deepseek-ai/DeepEP-Ascend/blob/f5ea3045ba7f5c181b10f804f1eabd572db7b431/deep_ep/buffers/ep.py#L404-L428) reuses routing, not activations: [the test](https://github.com/deepseek-ai/DeepEP-Ascend/blob/f5ea3045ba7f5c181b10f804f1eabd572db7b431/tests/ep/test_ep.py#L328-L368) changes token values but keeps the token count and expert indices. A deferred copy epilogue runs on `current_stream_wait()`. |
| Expert relocation · EPLB | [GPU load balancing](https://github.com/deepseek-ai/DeepInfer/blob/f894829c56c72ac9cfc5ecae95fbe3583c9b0e60/doc/inference_deployment_qa.md#L123-L131) replicates hot experts and reassigns them less often in D than P. The [NPU shuffle](https://github.com/deepseek-ai/DeepInfer/blob/f894829c56c72ac9cfc5ecae95fbe3583c9b0e60/deepinfer/model_executor/eplb/shuffle_ops.py#L190-L224) fetches **weights** via [SHMEM UDMA GET](https://github.com/deepseek-ai/DeepInfer/blob/f894829c56c72ac9cfc5ecae95fbe3583c9b0e60/csrc/eplb/asc/udma_copy.asc#L39-L55) on a dedicated stream to overlap local copies and planning, returning a wait function. Measure exposed wait separately from per-step token exchange. |
| Stage sizing and routing | [DeepSeek 生产路由](https://github.com/deepseek-ai/DeepInfer/blob/f894829c56c72ac9cfc5ecae95fbe3583c9b0e60/doc/inference_deployment_qa.md#L133-L161)：P 先按完整上下文分四档，组内按剩余时间额度分配，用已计算前缀与待算 query 长度拟合代价，DP 内取时间预算的 MIN；D 同时平衡运行请求数与总 KV 长度。即使两边各有八条请求，更长的历史也会改变每步 attention 成本。比较路由时固定到达、长度与前缀缓存状态。 |
| Fleet lifecycle | [计划缩容与无预警掉卡](https://github.com/deepseek-ai/DeepInfer/blob/f894829c56c72ac9cfc5ecae95fbe3583c9b0e60/doc/inference_deployment_qa.md#L247-L265)是两条路径：收到终止通知后留 1 分钟给 decode 请求自然结束，再把残余请求及 KV 一次性交给其他引擎；大 EP 域任一卡故障则可能令整个实例不可用，重启时按健康卡数重新确定 EP 度。扩缩容（P 的非缓存 token、D 的运行请求数）不等于正常路由的双负载指标；不要拿有通知的迁移代替硬故障恢复实验。 |
| Cache/routing | [KV case](../kv-cache-memory/industry.md#deepseek-production-kv-state-and-storage) shows how shared storage changes placement constraints. |

</details>

### 多轮请求跑得更快，是放行时机变了，还是选对了副本？

**先证明有第二个可用副本，再证明换了目的地。** [35B C48 三臂回放](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/tree/ac1d5ed516112c019c1acb63481154aabb90409c/reports/controller-35b-c48-budget-20261126)只有一个热实例。[双实例对照](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/tree/ac1d5ed516112c019c1acb63481154aabb90409c/reports/controller-35b-two-devbox-20261125)虽有两套 TP2，前缀命中增量却都为零。做一次可反转的对照，让 A 热、B 冷，逐档增加 A 的在跑流。每档分别投给两端，查目的端真实复用、工具返回到首字、原有流 P99 间隔和路由器最终选择。

<details>
<summary>放行与选址 · 单实例预算、双实例负例和用户覆盖率</summary>

[SAGE 控制面](https://workbench.sage.org.ai/#/topics/distributed-inference-control-plane?view=scheduling)把“何时恢复”和“去哪里恢复”拆成两个实验。[35B C48 三臂回放](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/tree/ac1d5ed516112c019c1acb63481154aabb90409c/reports/controller-35b-c48-budget-20261126)只有一个 Qwen3.5-35B-A3B BF16、TP2 热实例，物理 KV 容量仍是 913 × 2048，收紧的是调度预算（160 × 2048）。48 个 program 各跑三轮，续轮固定用直连组历史，每臂输出 36,046 tokens。直连、默认限流、收紧预算各跑一次，整批分别用 1514.55、1492.48、713.45 秒，实算 prefill 为 585 万、562 万、236 万 tokens。这里没有第二个副本可选。

**同一报告里的 4.42× 不是整批加速。** 另一个 16 轮负载各自续接本臂输出，前 600 秒引擎成功步数从 50 到 221，但收紧预算后只有 18/48 个 program 完成首轮。要判定是否值得，除了固定历史的整批时间，还要报首轮覆盖率与未获服务者的等待。

[双实例对照](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/tree/ac1d5ed516112c019c1acb63481154aabb90409c/reports/controller-35b-two-devbox-20261125)反过来有两套 TP2，却没触发业务暂停或恢复，两臂前缀命中增量也都是零；单次 654.91 对 678.96 秒不能判定缓存亲和选路的价值。要测选路，就让 A 持有前缀、B 保持冷缓存，只逐档增加 A 的在跑 decode 流数；把相同续轮分别送往两边，核对实际复用量、工具返回到首 token 的时间及原有流的 P99 间隔，找出排队何时抵消少算的 prefill。

</details>

<details>
<summary>NVIDIA Dynamo · 复算候选翻转、组别约束与 trace 字段</summary>

**哪一条请求会让选路翻转？** [Dynamo v1.8.0 前端](https://github.com/ai-dynamo/dynamo/blob/v1.8.0/docs/fern/pages/developer-guide/knowledge-base/modular-components/router/configuration-and-tuning.md#L109-L126)可选 `dynamo-two-tier-cost-fn`。[按默认参数推演](https://github.com/ai-dynamo/dynamo/blob/v1.8.0/lib/router/plugins/builtin/src/two_tier_cost_fn.rs#L118-L167)，8 块请求在 A 只命中 6 块锁页主存，在 B 全未命中。A、B 各有 40、8 条活跃请求，差值恰好 32，A 的加权命中 6 × 0.75 = 4.5 块，超过一半，选 A。若 A 多一条，差值超过 32 且最大负载大于最小的 1.1 倍，便直接选 B。[#20711](https://github.com/ai-dynamo/dynamo/pull/20711) 提议让 KV 模式默认启用该策略，尚未合入。

**最长命中能把长请求送进短请求组吗？** 北京时间 12 月 30 日合入的 [Dynamo #19265](https://github.com/ai-dynamo/dynamo/pull/19265) 提供可选的 `dynamo-sita`。[按组估算](https://github.com/ai-dynamo/dynamo/blob/13758e8de6e931f8c3d3b7f74d921e041d62d67a/lib/router/plugins/builtin/src/sita.rs#L431-L467)只扣本组最深命中，取容得下剩余工作的最短一组。[单测](https://github.com/ai-dynamo/dynamo/blob/13758e8de6e931f8c3d3b7f74d921e041d62d67a/lib/router/plugins/builtin/src/sita.rs#L1186-L1199)关闭溢出和借用。10,000 个输入 token，短组全冷，中组命中 2,000，长组命中 9,500，候选仍是中组的 4、5 号 worker。去掉中组命中，才改选 6、7 号。PR 中的时延数字取自早期实现，插件改过分组条件，未按新逻辑复测。

**怎样看见落选候选？** [Dynamo 主线 #19740](https://github.com/ai-dynamo/dynamo/pull/19740) 可在前端设置 [`DYN_REQUEST_TRACE=1` 与 `DYN_REQUEST_TRACE_RECORDS=request_end,router_selection`](https://github.com/ai-dynamo/dynamo/blob/5386f0b4a176f91b5bf8b94ee96afe0a4f1f5040/docs/fern/pages/reference/observability/request-traces.mdx#L14-L18)。按 [`worker_type` 分 P、D](https://github.com/ai-dynamo/dynamo/blob/5386f0b4a176f91b5bf8b94ee96afe0a4f1f5040/docs/fern/pages/reference/observability/request-traces.mdx#L148-L165)，用请求 ID 关联 `request_end`，保留候选的 worker ID、DP rank 与代价。默认只保留最低 16 个及实际派发者，`DYN_REQUEST_TRACE_ROUTER_SELECTION_TOP_K=0` 才留全部。按 [`build_selection_trace`](https://github.com/ai-dynamo/dynamo/blob/5386f0b4a176f91b5bf8b94ee96afe0a4f1f5040/lib/router/worker-selection/src/policy.rs#L1002-L1027)，只有评分器声明对应输入才有 `candidate_overlap_blocks` 和 `candidate_active_prefill_tokens`，分别是计分用的有效命中块与已预订 prefill token。负载为空表示未观测，P/D 的 D 侧不跟踪这笔预填预订。另在引擎核真实命中与等待，不能把候选分值直接当毫秒。

</details>

<details>
<summary>谁先选 D · llm-d、Ray、vLLM-Router 与多轮部署实测</summary>

**D 在什么时候选定？** [llm-d Coordinator 的对照](https://llm-d.ai/blog/coordinator-disaggregation-without-a-sidecar)要求全部请求走远端 P。Sidecar 在入口一次选好 P、D，[Coordinator](https://github.com/llm-d/llm-d-router/blob/c198dabd9571bcad156244edc2e401be037c234c/docs/coordinator_architecture.md#L87-L95) 在 P 结束后再选 D，能看见期间腾出的容量，但多一次调度。Qwen3-VL-235B-A22B-Instruct 在四台各 8×H200、2P2D、每组 TP8、NIXL/RDMA 上突发 420 条图文请求，输出长短不一，两次运行的 P99 TTFT 均值从 147 降到 124 秒。另测 1P3D 时，瓶颈在 P，额外调度使 TTFT 增加 4%–8%。

**相同路由配置能否换引擎？** [910B3 示例](https://github.com/llm-d/llm-d/blob/829de3fca381a434d0722816b5b216d2ae196ca4/guides/pd-disaggregation/README.md#L668-L677)在单机四卡运行 Qwen3-32B、1P1D 各 TP2，路由配置共用，vLLM 用 `MooncakeConnectorV1`，SGLang 通过 Service 找 MemFabric store。[#3129](https://github.com/llm-d/llm-d/pull/3129) 报告了集群验证，未给出跨机对照。另看 llm-d-router 主线的 Coordinator。[`validateHandoffs`](https://github.com/llm-d/llm-d-router/blob/c198dabd9571bcad156244edc2e401be037c234c/pkg/coordinator/pipeline/builder/builder.go#L249-L266) 对 `kv-nixl` P 接 `kv-sglang` D 的组合，gRPC 在启动时拒绝，HTTP 能通过这一检查。

**另一种后选 D 的实现。** [Ray Serve #68874](https://github.com/ray-project/ray/pull/68874) 的 [`LLMPDRouter`](https://github.com/ray-project/ray/blob/b489f700c2375cf4977c1d82a682ec9270df0f7f/python/ray/llm/_internal/serve/serving_patterns/prefill_decode/pd_router.py#L38-L56) 为 P、D 分别维护 `KVTokenTracker`。P 看已排队和本次未缓存的 token，D 看解码负载，可再计本地缓存和并发。[可拆分的单 prompt](https://github.com/ray-project/ray/blob/b489f700c2375cf4977c1d82a682ec9270df0f7f/python/ray/llm/_internal/serve/serving_patterns/prefill_decode/pd_router.py#L92-L135) 先等 P，再选 D，由 HAProxy 直发 D。没有可用 token ID 时 D 独做，P 返回业务错误时则直接回给客户端。[P 失败或取消](https://github.com/ray-project/ray/blob/b489f700c2375cf4977c1d82a682ec9270df0f7f/python/ray/llm/_internal/serve/serving_patterns/prefill_decode/pd_router.py#L156-L169) 要释放预订。测故障影响时分别核 tracker 预订、实际持页和重试记录。

**多轮 P/D 中，绑住 D 还要绑 P 吗？** [vLLM-Router #797](https://github.com/vllm-project/router/pull/797) 合入主线的[静态 gRPC + NIXL pull 路径](https://github.com/vllm-project/router/blob/4800e05601aeccc9dfede92b63def7d19ec3dfb5/docs/program_scheduling/pd-program-scheduling.md#L70-L129)可选 KV-aware Program 调度。首次在有余量的 D 中比较已预留 token 加本轮缺失 token，任一候选缺估价则全组改比 Program 数和 worker 负载两者的较大值。续轮保留仍可用的 D，每轮按[积压和预计重算量重选 P](https://github.com/vllm-project/router/blob/4800e05601aeccc9dfede92b63def7d19ec3dfb5/src/policies/pd/program.rs#L10-L109)。绑定不锁页。

[12 月 28 日 AgentX Full 分离部署回放，图 16、18](https://vllm.ai/blog/2026-12-28-vllm-router-agent-aware-scheduling)用 DeepSeek-V4.1-Flash-1017、vLLM 0.32.0 + DSpark，两台各 8×H20-3e 分担 P、D，各 TP4×DP2。并发 128，每组单次回放一小时。相对 0.1.15 固定 P、D 的一致性哈希，实验版 P 端命中率同为约 95%，两条 P 队列长度之差的绝对值均值从 29.22 降至 9.33 条。P 平均排队从 29.27 降到 14.88 秒，网关另等约 16.87 秒（含等待目标 D 接纳的 14.90 秒），客户端平均 TTFT 只从 41.30 降到 37.64 秒。各段统计的请求集合略有差别，实验版还改了 worker 的进度上报与本地 KV 预算检查。[同一报告的共置对照](../runtime-scheduling/industry.md#industry-practice--engineering-developments)另列，910C 只测了共置。

</details>

<details>
<summary>能否从 D 取回前缀，过载时要改派还是拒绝</summary>

**换到冷 P 后，能否从上轮 D 读回前缀？** [AWS 图 3–4](https://aws.amazon.com/blogs/machine-learning/improve-ttft-for-multi-turn-agentic-workloads-with-bi-directional-kv-transfer-in-vllm/)用两台各 8×H200 的 P5en、EFA、1P1D 各 TP8 跑 Qwen3-32B BF16。只关 P 端前缀缓存，24k 前缀下开启双向传输让平均 TTFT 从 778 降到 460 ms。P 已经有热前缀时要另测。[复现配置](https://github.com/vllm-project/vllm-project.github.io/blob/7c5fb44dfcfeb0f85745004bf675e2a9c01ce108/_posts/2026-10-12-bidirectional-kvxfer-multiturn-agentic-workload.md#L156-L204)用 vLLM 0.29.0 加 #40186 流式元数据补丁、NIXL 1.4.1，[脚本](https://github.com/vllm-project/vllm-project.github.io/blob/7c5fb44dfcfeb0f85745004bf675e2a9c01ce108/assets/repro/2026-10-12-bidirectional-kvxfer-multiturn-agentic-workload/run_multiturn_sweep.sh#L26-L33)默认两个客户端、10 个会话各 10 轮。代理按 `conversation_id` 转交 D 的块位置。另查 [vLLM 0.36.0](https://github.com/vllm-project/vllm/blob/v0.36.0/vllm/distributed/kv_transfer/kv_connector/v1/nixl/base_scheduler.py#L165-L201)，`bidirectional_kv_xfer` 默认关闭。启用后 D 默认留块 480 秒，P [先扣本地已算部分](https://github.com/vllm-project/vllm/blob/v0.36.0/vllm/distributed/kv_transfer/kv_connector/v1/nixl/pull_scheduler.py#L69-L105)，可多取的部分不足 64 个 token 就跳过回读。

**提高前缀命中的收益有多少来自选路？** [llm-d 的 TPU v7 三臂对照，图 3](https://llm-d.ai/blog/scaling-256k-tpu-tiered-kv-cache-on-llm-d)用 Qwen3.5-397B-A17B-FP8、FP8 KV、AgentX 256k，两副本各 DP8/EP8/TP1，每个 DP 引擎有 40 GiB 主存缓存。并发 128，以 HBM + 本地主存轮询为基线，只改为前缀和负载打分，输入吞吐为 1.49×。再加共享 Lustre 后为 1.66×。同一路由下，加存储的增量约 11%。16 个引擎各限 8 条活跃序列，仍要看排队。

**半数副本掉线后，减少改派能否救回请求？** [llm-d 12 月故障注入，结果 1](https://llm-d.ai/blog/keeping-prefix-cache-routing-resilient-under-pod-disruptions)用 Qwen3-32B、vLLM 0.31.0、8 个 TP2 副本（16×H200），20 QPS 跑 720 秒，第 150 秒删 4 个 Pod。关闭流控，采用相同的 `full` 估时，[改派时排除 KV 占用 ≥85% 的冷候选](https://github.com/llm-d/llm-d-router/blob/8cbe3977bf555a930e5a1cfde1a920cd0a51e3b1/pkg/epp/framework/plugins/scheduling/filter/prefixcacheaffinity/plugin.go#L445-L460)后，故障期 `load_override` 从 793 降至 46 次，全程 HTTP 200 比例仅从 30.4% 升到 32.6%。结果 2 另开推测索引，启用流控的两组都早于这项修复。在流控上再加前缀准入，1,388 次超时归零，却出现 1,195 次 HTTP 429。应同时报超时、拒绝、断流和恢复后的排队。

**给候选打分的权重也能拿来决定拒绝吗？** llm-d-router [#5876](https://github.com/llm-d/llm-d-router/pull/5876) 在主线修正了过载时的前缀准入。[单测](https://github.com/llm-d/llm-d-router/blob/6d80b3710d36fbadef23126f3f526033767c5509/pkg/epp/framework/plugins/requesthandling/admitter/prefixcacheaware/plugin_test.go#L164-L217)中，7 块全部命中锁页主存，乘 0.8 向下取整得 5，拿 5/7 去比 0.8 会错拒。现在[准入用命中块数](https://github.com/llm-d/llm-d-router/blob/6d80b3710d36fbadef23126f3f526033767c5509/pkg/epp/framework/plugins/requesthandling/admitter/prefixcacheaware/plugin.go#L293-L311)，7/7 放行，权重留给排序。若启用推测索引，预测命中也算在内，验收时还要核对实际少算了多少。

</details>

回到[多实例与单机 1P1D 实验](platform.md)，用同一证据检查候选、实际执行者、持页时间和联合达标率。
