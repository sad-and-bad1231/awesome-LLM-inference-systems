<a name="runtime--scheduling"></a>

<a name="runtime--scheduling--从一次请求到设备执行"></a>

# 运行时与调度 · 工业实现

[← 专题入口](../runtime-scheduling.md) · [组织与固定平台](platform.md) · [研究问题与论文](papers/README.md)

[固定平台与实验](platform.md#固定平台实验) · [公开 MOD](platform.md#组织资源--公开-mod) · [同题对照](papers/README.md#同题对照) · [问题速查](papers/README.md#问题速查) · [全部专题](../README.md) · [首页](../../README.md)

**长提示正在算，三个短请求迟迟没有首字。** 先跟一条短请求，找出它第一次失去运行机会的位置。到达相同、预算相同，谁先拿到 KV、哪一批先回传，都会改变首字时间。

## Overview & principles

[执行链](#一次请求怎样变成一个批次) · [版本对照](#上游与跨平台资料) · [图与 runner](#execution-graphs-and-hostdevice-coordination) · [排查时序](#沿时间线定位等待) · [工具调用与续轮](#工具返回后谁还占着资源) · [社区与企业对照](#industry-practice--engineering-developments)

| 看到的现象 | 先取一条证据 | 下一步 |
|---|---|---|
| 没进引擎 | [单请求准入](#一次请求怎样变成一个批次)前后的 ID、拒绝原因、网关放行时间 | [分清入口与引擎排队](#沿时间线定位等待) |
| 引擎在排队 | 步首是 WAITING 还是 RUNNING，谁拿走了预算 | 等待中看 [ShortRequestFirst](#谁能越过队首)，运行中看[单步预算](#upstream-implementation) |
| 分到 token 却没出字 | 按批核对实际 query、补位、最慢 rank 和回传 | [图与主机提交](#execution-graphs-and-hostdevice-coordination) · [跨 rank 协调](#跨-rank-等待与分离部署) |
| 续轮变慢 | 记录工具完成、新请求入队、原副本与实际命中 | [席位和缓存](#工具返回后谁还占着资源) · [网关与服务](#industry-practice--engineering-developments) |
| 吞吐上升，P99 变差 | 保留失败、排空和进入尾部的请求身份 | [复算 R11 的两组正反序对照](platform.md#r11-重载为什么先查预算) |

<details>
<summary>横向比较时固定哪些条件 · 排队、混批、迁移与扩缩容</summary>

| 现象 | 先查哪一层 | 能区分原因的对照 |
|---|---|---|
| 短提示排在长提示后 | 单请求准入 | ShortRequestFirst 改变 waiting 的顺序。在同一到达流上看长短两组的排队尾部与饥饿，另查长请求是否已在 RUNNING。 |
| 长 prefill 让输出断续 | 单步预算 | 按 [Sarathi-Serve](https://www.usenix.org/conference/osdi24/presentation/agrawal) 分开改变分块与混批，再与分步、P/D 分离比。先固定工作量，报 TTFT、TPOT、相邻输出间隔和满足两项时限的吞吐。 |
| 小批 decode 仍有空档 | 图与主机提交 | 看异步队列深度、补位、重放覆盖、采样和拷贝的设备时间线，以及图占用的内存。 |
| 一个 rank 拖住整个数据并行组 | 跨 rank 协调 | 区分 DyntraLB 的本地暂停、[Preble](https://proceedings.iclr.cc/paper_files/paper/2025/hash/5bc342f48de8264779952fac378f96dc-Abstract-Conference.html) 的新请求放置与 [Llumnix](https://www.usenix.org/conference/osdi24/presentation/sun-biao) 的在途迁移。对齐最慢 rank、暂停和搬运开销。 |
| 引擎快，用户仍超时 | 网关与服务 | [llm-d Request Scheduler](https://llm-d.ai/docs/dev/architecture/router/scheduling) 选端点，[NVIDIA Dynamo Planner](https://docs.dynamo.nvidia.com/dynamo/knowledge-base/modular-components/planner/overview) 调副本容量。固定突发形状，分开量局部性、入口排队、启动与扩缩容滞后。 |

</details>

<details>
<summary>英文对照 · 四种时间尺度与跨系统实验条件</summary>

Runtime control spans four timescales: **one iteration** (which tokens enter a batch), **one request** (when to admit, pause or resume it), **one replica group** (where it runs, whether ranks wait for each other), and **the fleet** (how much P/D capacity is available). Graph capture and host/device overlap change how a chosen step executes; neither is a queue policy.

| Start with this symptom | Compare these mechanisms | Read and measure |
|---|---|---|
| Long prefills delay token streaming | Decode-first mixed batching, budgeted/chunked prefill, separate steps or P/D roles | [Sarathi-Serve](https://www.usenix.org/conference/osdi24/presentation/agrawal) and the upstream token budget below. Report TTFT and TPOT/ITL, plus loaded goodput, not only mean tokens/s. |
| Short prompts wait behind long requests | Admission priority or aging, then budget and preemption | [ShortRequestFirst](#upstream-implementation) changes waiting order; it cannot remove interference from work already running. Compare per-length queue time and starvation as well as short-request TTFT. |
| One DP rank limits step throughput | Intra-D rank scheduling, replica placement or state migration | Compare local pausing (DyntraLB), new-request placement ([Preble](https://proceedings.iclr.cc/paper_files/paper/2025/hash/5bc342f48de8264779952fac378f96dc-Abstract-Conference.html)) and actual state movement ([Llumnix](https://www.usenix.org/conference/osdi24/presentation/sun-biao)). Record rank skew, waiting, and any pause/transfer cost. |
| Small decode batches expose host gaps | Async scheduling, graph capture/replay, or stage-specific device optimizations | Check the actual device timeline, executed and padded tokens, capture coverage, sampling/copy cost, and memory. [Execution graphs](#execution-graphs-and-hostdevice-coordination) shows why a replay is not a fused kernel. |
| SLO misses persist even with a fast engine | Front-door routing/admission and slower capacity control | [llm-d Request Scheduler](https://llm-d.ai/docs/dev/architecture/router/scheduling) selects an endpoint; [NVIDIA Dynamo Planner](https://docs.dynamo.nvidia.com/dynamo/knowledge-base/modular-components/planner/overview) changes replica capacity. Record traffic shape, locality, startup/scale lag and the exact SLO. |

</details>

## Open-source ecosystem

### 一次请求怎样变成一个批次

<a name="固定平台实验"></a>

#### 固定版请求路径

从[固定实验平台](../README.md#固定实验平台)的 [910B2（A2）](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/device/hardware.py#L25-L34) 入手，锁定 Core [v0.32.0](https://github.com/vllm-project/vllm/tree/5df63a7203cdb9328d824a27b682e77c7b9928be) 与插件 [v0.32.0rc1](https://github.com/vllm-project/vllm-ascend/tree/24487f4f48ee99cf45d86d1c504e645549b8c1ef)。跟踪单候选、非 beam 的普通文本 Chat。下表按数据依赖排列，异步执行时不同批次会重叠。

| 断点 | 沿同一请求追什么 | 怎样判断下一步 |
|---|---|---|
| ① [POST `/v1/chat/completions`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/openai/chat_completion/api_router.py#L41-L76) | `OpenAIServingChat` [渲染](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/openai/chat_completion/serving.py#L296-L313) → [`engine_client.generate`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/openai/chat_completion/serving.py#L375-L403) → `AsyncLLM.add_request` | 留下子请求 ID、优先级与会话 ID。流式回复与流式输入分开。 |
| ② [InputProcessor](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/async_llm.py#L471-L514) | 渲染后的输入走 `process_inputs`，原始提示走异步处理，构造 [`EngineCoreRequest`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/input_processor.py#L538-L563)。[`assign_request_id`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/input_processor.py#L354-L371) 保留 `external_req_id`，默认给内部 ID 加随机后缀。 | [单请求先查额度、登记输出再发 ADD](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/async_llm.py#L558-L575)。没发 ADD 的请求不会出现在引擎等待队列。 |
| ③ [`AsyncMPClient`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/core_client.py#L1296-L1303) → EngineCore | [`preprocess_add_request`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/core.py#L1089-L1111) 经 [`Request.from_engine_core_request`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/request.py#L244-L265) 建状态，结构化输出还可先启动语法初始化。 | [`EngineCore.add_request`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/core.py#L535-L549) → [`Scheduler.add_request`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L2616-L2647)。新请求等待准入，同 ID 的可恢复输入另查已有会话。 |
| ④ [EngineCore](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/core.py#L657-L732) → [schedule](#upstream-implementation) | [`max_concurrent_batches > 1`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/core.py#L216-L245) 走 [`step_with_batch_queue`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/core.py#L698-L758)。记录本批的 [`SchedulerOutput`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/output.py#L232-L260) 和逐请求 `num_scheduled_tokens`。 | 先看预算和运行槽，再查 KV 分配。中间 prefill 分块虽获批，这一步仍不出字。 |
| ⑤ [Executor](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/executor/abstract.py#L250-L276) → [NPUWorker.execute_model](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/worker.py#L874-L909) | worker 调用 [NPUModelRunner](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/model_runner.py#L706-L755)，普通 MRv2 路径进入 Core [分派图与准备输入](#固定版与主线的-runner)。 | 对照逻辑行、物理行和实际 replay。生成路径另追 [sample_tokens](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/worker.py#L945-L950)。 |
| ⑥ [结算](#沿时间线定位等待) → [输出处理任务](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/async_llm.py#L848-L870) | `update_from_output` 按原批更新请求。[OutputProcessor](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/output_processor.py#L761-L803) 做反分词、停止串检查和裁剪，把 `RequestOutput` 放回请求队列。 | [generate 逐次取出](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/async_llm.py#L761-L779) → [Chat SSE](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/openai/chat_completion/serving.py#L537-L590)。首包可能只有角色与空正文，另计首个输出 ID 与首个有效内容。 |

**版本边界。** 北京时间 2027-01-01 03:31 复核 [Core `362c923`](https://github.com/vllm-project/vllm/blob/362c923f3a48dcd3f3b6312e13326ef18b737149/vllm/v1/core/sched/scheduler.py#L1186-L1224)。与页内引用的 [Core `051b29b`](https://github.com/vllm-project/vllm/tree/051b29b9ed79ed25ddad64805c4afecc90df9502) 相比，`async_llm.py`、`scheduler.py`（V1 主调度器）和 `output_processor.py` 内容相同。插件主线 [Ascend `51133d9`](https://github.com/vllm-project/vllm-ascend/tree/51133d998eea2dbfb16d14cadbcc75c7df652dd5) 的 [`vllm-main-verified.commit`](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/.github/vllm-main-verified.commit#L1) 指向 [Core `49130c5`](https://github.com/vllm-project/vllm/tree/49130c548905a096cc70e91a16de356e1ac4b834)。追父类与插件联动时用这对提交。下文标明作者测量、CPU 复算和条件推演，未在固定设备复测。

<details>
<summary>主线入口、异步批队列与输出处理的源码对照</summary>

- **输入。** [HTTP 路由](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/entrypoints/openai/chat_completion/api_router.py#L43-L67) → [生成分支](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/entrypoints/openai/chat_completion/serving.py#L342-L367) → [`AsyncLLM.generate`](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/engine/async_llm.py#L817-L840)。对照固定版 [`generate`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/async_llm.py#L736-L758) 和[并行采样](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/async_llm.py#L519-L550)，保存父子映射。主线[处理输入并等 LoRA 就绪](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/engine/async_llm.py#L530-L572)后再分配 ID。按[请求结构](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/engine/input_processor.py#L605-L635)核对[检查准入、登记输出、发送](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/engine/async_llm.py#L590-L635) → [`ADD` 消息](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/engine/core_client.py#L1438-L1445)。

- **引擎。** [前端块哈希与请求构造](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/engine/core.py#L1355-L1367) → [登记或续轮](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/core/sched/scheduler.py#L3559-L3589) → [持块、异步加载候选或普通等待队列](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/core/sched/scheduler.py#L3273-L3288)。无批队列时[直通路径](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/engine/core.py#L708-L736)调 `schedule → execute_model`，结果为 `None` 时再采样。[批队列](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/engine/core.py#L790-L832)可先发下一批，结构化输出依赖前步时[延迟采样](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/engine/core.py#L864-L897)须等重叠请求结算。

- **执行。** 固定版 `NewRequestData` 安装状态（[V2 包含抢占后恢复](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L1417-L1447)），`CachedRequestData` 给 worker 已有状态传差量。主线[同名结构](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/core/sched/output.py#L282-L307)的 new 还包括续轮重装。缓存命中得另查 KV。断言 `total_num_scheduled_tokens == sum(num_scheduled_tokens.values())`，另记草稿 ID、编码器输入和结束 ID。

- **返回。** 主线 [executor 接口](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/executor/abstract.py#L291-L317)与插件 [执行](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/worker/worker.py#L1006-L1044)、[采样](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/worker/worker.py#L1067-L1072)可分别查。沿 [批输出切片](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/engine/async_llm.py#L932-L964) → [反分词和入队](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/engine/output_processor.py#L921-L966) → [流式编码](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/entrypoints/openai/chat_completion/serving.py#L427-L465) 区分设备结果迟到和前端回包迟到。

</details>

<details>
<summary>发 ADD 前的拒绝与内部 DP 选址 · 两个可手算的边界</summary>

**入口会在哪个边界拒绝？** [`AsyncLLM.check_admission`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/async_llm.py#L316-L374) 对 `max_num_queued_reqs` 比较“当前未完成数 + 本次 `n` 是否超过限额”，有共享统计时取共享值。对 `max_num_queued_tokens` 比较“[本进程仍在 prefill 的完整 prompt 长度之和](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/output_processor.py#L532-L541)是否已达限额”，不预加新输入，也不扣前缀命中或分块进度。[请求限额 10、已有 7 条](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/tests/v1/engine/test_admission_control.py#L323-L346)时 `n=3` 能过第一关。token 限额 1000、已有 999 时新长提示也能过第二关，[子请求登记](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/async_llm.py#L532-L575)后可能超限。[主线仍分两次判定](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/engine/async_llm.py#L399-L430)。按原因数[拒绝次数](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/tests/v1/engine/test_admission_control.py#L366-L388)，从同一到达流跟踪 [503](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/tests/v1/engine/test_admission_control.py#L513-L527)、重试和最终达标数。

**哪一个 rank 收到请求？** 开启内部 DP 负载均衡时，[发 ADD 前先选引擎](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/core_client.py#L1582-L1597)。[固定版 `DPLBAsyncMPClient`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/core_client.py#L1642-L1697) 和[主线](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/engine/core_client.py#L1938-L1996)先沿用在途流式输入的绑定，再查显式 rank 等指定目标。普通新请求取最低分，同分按当轮扫描次序取第一名。设 w、r、u 分别为等待数、运行数和 KV 使用率，c 为前端客户端进程数，i 为本进程在该 rank 的在途请求数。

```text
score = max(c × i, w + r) + 6 × w × max(0, u − 0.5)
```

假设本地在途下界均不生效，A 有 2 等待、2 运行、KV 使用率 100%，得 10 分。B 有 0 等待、6 运行，得 6 分，反而选 B。把 A 的使用率降到 50%，就会选 A。记录选择当时的快照、在途数和轮换起点，不能用事后的全局平均值推断某次选址。外部路由和本地重排在不同时间发生。

</details>

<a name="读懂一次-schedule"></a>

### Upstream implementation

**一长三短，谁先拿到预算？** 步首长提示在 RUNNING，还差至少 256 个 token。三条各 8 个 token 的短提示已在等。固定调度预算和输入预算各 256、4 个槽、[chunked prefill](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/docs/configuration/optimization.md#L53-L68) 开、普通文本、KV 充足。关前缀缓存、投机、特殊对齐和自适应阈值。只改 `--long-prefill-token-threshold`。

| 阈值 | 长请求获批 | 三条短提示本步获批 | 步末剩余预算 |
|---|---:|---:|---:|
| 0 | 256 | 0 | 0 |
| 224 | [224](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L703-L712) | 8 + 8 + 8 | 8 |

分给请求的 `q` 行同时消耗调度与输入预算。若另需 `d` 个草稿槽，输入预算还要多扣 `d`。在 CPU 上抽取固定版 `schedule`，模拟请求、KV 与输出对象，两组得到表中结果。第二组只用 248 行。若步首只数到长请求，阈值失效，它仍拿到 256 行。若分给短请求的余量够，排在最前的一条却拿不到块，后两条也进不来。对照[逐步探针](platform.md#分块与等待顺序)，查实际等待和首字。

<details>
<summary>逐行核对 RUNNING、两笔预算、缺块抢占和等待队列</summary>

1. **算需求。** 固定版[先扫 RUNNING](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L640-L688)，其中可以有未做完的 prefill。对本步有资格的请求，从[提示和输出加草稿](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/request.py#L295-L304)再加 `num_output_placeholders`，减 `num_computed_tokens`，得到尚需推进的行数。若长提示阈值为正，先截到阈值，再[按两笔预算和模型长度取最小值](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L703-L725)，后面还有对齐和编码器检查。[主线循环](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/core/sched/scheduler.py#L877-L920)也会跳过尚未到 PP 解码步的请求。不能把“先扫运行队列”简化成“所有 decode 必先于所有 prefill”。
2. **扣两笔预算。** [调度和输入预算](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L609-L617)分别从 `max_num_scheduled_tokens` 和 `max_num_batched_tokens` 开始，前者[默认取后者](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L132-L144)。设当前余量为 `S`、`B`，候选请求额外占 `d` 个草稿槽，则 `q ≤ min(S, B − d)`。[运行请求](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L846-L859)与新准入请求都按[调度余量减 q，输入余量减 q+d](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L1343-L1368)计。草稿长 K 时，[每请求额外草稿槽](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/config/speculative.py#L1888-L1926)在常规串行 MTP 为 0，DFlash 为 K。普通计算路径 `B ≤ d` 时先退出循环。
3. **查 KV。** [运行请求](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L761-L805)本步无可算行可以跳过，缺块时先看 connector 是否有待释放块。需要抢占时，FCFS 取 running 尾部，priority 取 `(priority, arrival_time)` 最大者。牺牲者的块若无法立即释放，抢占也解不了当前缺口。若本步已经给它分过行，[撤销时退还两笔预算](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L808-L839)。[主线](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/core/sched/scheduler.py#L1006-L1063)另查 connector 是否允许抢占和编码器分配能否回滚。[Ascend #22718](https://github.com/vllm-project/vllm-ascend/pull/22718) 展示了为什么删掉游标之前的请求还要回移游标，否则会漏排下一条。
4. **再看等待队列。** 本步发生抢占就不接新请求。[等待循环](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L899-L932)先查持块队列，可跳过被阻塞者。但普通文本关闭分块且[剩余预算放不下](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L1158-L1170)，或 [KV 分配失败](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L1253-L1282)会退出。[`scheduler_reserve_full_isl` 默认开启](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/config/scheduler.py#L190-L197)，[先验整段当前序列能否容纳](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/kv_cache_manager.py#L518-L544)，实际只按本步所需位置及 lookahead 分配，[还要留预留块和水位余量](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/kv_cache_manager.py#L561-L579)。缩小 chunk 后首块明明够放，队首仍可能进不来。

**在主线首尾各设一个断点。** 在[步首](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/core/sched/scheduler.py#L828-L839)，全停可以把调度预算清零，PP 的微批上限也可进一步压低它。关闭分块时[最长提示必须在一步内放下](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/docs/configuration/optimization.md#L115-L121)，除了输入总量还要查调度上限与投机占位。到[步末断言](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/core/sched/scheduler.py#L1896-L1908)处核验两笔余量非负，比较本步调度请求数和运行队列长度，允许部分运行请求未获批。

**水位何时生效。** [allocate_slots](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/kv_cache_manager.py#L509-L541) 只在 `has_scheduled_reqs` 为真且候选为 WAITING 或 PREEMPTED 时加水位。固定版[等待循环传 `bool(self.running)`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L1255-L1278)。即使某个运行请求本步被跳过，它仍在队列中。全序列先验按当前长度与模型上限的较小值计算，不含未来整段生成。[实际分配](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/kv_cache_manager.py#L561-L579)再从空闲块扣其他在途预留。记录是哪次检查返回 `None`，才能知道缩小分块是否有用。

</details>

<details>
<summary>复核阈值、Mamba 对齐与 MTP2 补位</summary>

按[批量参数](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/engine/arg_utils.py#L1702-L1754)复查上例。固定版只数 [RUNNING 和两个等待队列](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L2608-L2610)，独占时[忽略阈值](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L640-L655)。启用 [`long_prefill_token_threshold_adaptive`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/config/scheduler.py#L79-L90) 时，正阈值至少为 `输入预算 // 请求数`。主线[`_effective_long_prefill_threshold`](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/core/sched/scheduler.py#L3594-L3604)在关闭分块时返回 0。按[固定平台实验](platform.md#固定平台实验)配对同一步入队的请求，另报没有竞争的轮次。[公开 MOD 的两组异向结果](platform.md#组织资源--公开-mod)说明短提示 TTFT 还受其他条件影响。

- **配置上限等于实际分块吗？** 只看 [Mamba 层且缓存模式为 align](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L375-L379) 的[非末块](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L723-L727)。从位置 0 开始，提示 6144，步预算 4096，块长 2048，无共享前缀或额外[检查点](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/kv_cache_interface.py#L1110-L1122)。长请求先排、有竞争且关闭自适应阈值时，[首块上限 3072 和 3584 都得到 2048](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L507-L556)。上限 1024 放不下一整块，可先走 1024。独占时三档首步均可走 4096。
- **换成 MTP2 时**　串行 MTP 的额外草稿槽 `d=0`，新请求仍可能[占用 3 行预算](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L1131-L1153)。静态投机、只差一个 prompt token、已有上下文、这步尚未调度 prefill 且模型长度允许时，若请求的可用 token 预算为 2，就退出等待循环，达到 3 才能补齐。核对[对齐后撤销补位的分支](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L1172-L1193)和[最终写入的占位符](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L1370-L1375)。

</details>

### 上游与跨平台资料

[固定版与升级实验](platform.md#版本和设备怎么换)分开看。评估运行条件时，保存实际构建、设备和开关。插件的[发布对照标签](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/.github/vllm-release-tag.commit#L1)是 `v0.36.0`，[PR 工作流](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/.github/workflows/pr_test.yaml#L233-L245)把目标分支和 `main2main` 交给[选版函数](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/.github/workflows/scripts/pr_ci_prepare.py#L356-L382)。主线 CPU 单测同时列入锁定提交和标签，端到端默认只测锁定提交。两项配置均不能证明某个组合已在 A2 运行。

<details>
<summary>已发版、功能矩阵与 12 月历史快照</summary>

**先锁版本，再改开关。** [vLLM 年鉴](https://yearbook.vllm.ai/zh/)把支持配置默认启用异步调度列在 v0.14.0，投机解码的异步步间衔接列在 v0.19.0。它们是历史节点。实际运行要核对两仓提交、镜像、CANN、驱动、设备代际、模型与功能组合。[Core 调优指南](https://docs.vllm.ai/en/latest/configuration/optimization/)和[插件功能矩阵](https://docs.vllm.ai/projects/ascend/en/main/user_guide/support_matrix/feature_matrix.html)可查选项，源码决定是否触发。

| 用途 | 可复查的边界 |
|---|---|
| 已发布版本 | [Core v0.36.0](https://github.com/vllm-project/vllm/releases/tag/v0.36.0) 单独看。[Ascend v0.35.0rc1](https://github.com/vllm-project/vllm-ascend/releases/tag/v0.35.0rc1) 与 [v0.35.0rc2](https://github.com/vllm-project/vllm-ascend/releases/tag/v0.35.0rc2) 均配套 Core v0.35.0。rc2 是修复版，CANN 9.3.0 基础镜像构建号 `20261222201300`，ops-transformer 为 `20261217`，不要按同一构建日期替换。950DT 的验证范围不含上面的 A2。 |
| 旧版源码定位 | 2026-12-08 的 [Core `cc5391e`](https://github.com/vllm-project/vllm/tree/cc5391ef5811f1f7efe7629a073b7f995bc43739) 与 [插件 `8c990b6`](https://github.com/vllm-project/vllm-ascend/tree/8c990b602b257a02f7e0c338619d615f44c12601) 是两份独立快照，当时[插件锁定](https://github.com/vllm-project/vllm-ascend/blob/8c990b602b257a02f7e0c338619d615f44c12601/.github/vllm-main-verified.commit)的是 [vLLM bb3c77d](https://github.com/vllm-project/vllm/commit/bb3c77db33af7fe5117a125bbf138a38099f59bc)。对照 [V1 Scheduler](https://github.com/vllm-project/vllm/blob/cc5391ef5811f1f7efe7629a073b7f995bc43739/vllm/v1/core/sched/scheduler.py#L744-L793)、[分配与抢占](https://github.com/vllm-project/vllm/blob/cc5391ef5811f1f7efe7629a073b7f995bc43739/vllm/v1/core/sched/scheduler.py#L934-L1028)、[AsyncScheduler](https://github.com/vllm-project/vllm/blob/cc5391ef5811f1f7efe7629a073b7f995bc43739/vllm/v1/core/sched/async_scheduler.py#L18-L62)、[EngineCore](https://github.com/vllm-project/vllm/blob/cc5391ef5811f1f7efe7629a073b7f995bc43739/vllm/v1/engine/core.py#L777-L846) 和 [Ascend MRv2](https://github.com/vllm-project/vllm-ascend/blob/8c990b602b257a02f7e0c338619d615f44c12601/vllm_ascend/worker/v2/model_runner.py#L832-L937)，可分清预算、输出占位和执行重叠。[稀疏 MLA 与 PCP 的改动](https://github.com/vllm-project/vllm/commit/cc5391ef5811f1f7efe7629a073b7f995bc43739)还要查层能力与 DCP 设置，单有后端名称无法判定支持。 |

</details>

<details>
<summary>历史版本与源码对照 · 2026 年 12 月的 Core、插件和调度边界</summary>

以下项目、PR、版本矩阵及 main 源码各有自己的适用范围。实验以本页上方的固定组合为准。[vLLM 年鉴](https://yearbook.vllm.ai/zh/)将支持配置默认启用异步调度列在 v0.14.0，投机解码的异步步间衔接列在 v0.19.0。核对年末行为时也要分开看 [Core v0.36.0](https://github.com/vllm-project/vllm/releases/tag/v0.36.0) 与 [Ascend v0.35.0rc1](https://github.com/vllm-project/vllm-ascend/releases/tag/v0.35.0rc1)。后者配套 Core v0.35.0，发布说明中的 950DT 验证不能外推到上方 A2。

**Code snapshots (2026-12-08):** [vLLM main](https://github.com/vllm-project/vllm/tree/cc5391ef5811f1f7efe7629a073b7f995bc43739) and [vLLM-Ascend main](https://github.com/vllm-project/vllm-ascend/tree/8c990b602b257a02f7e0c338619d615f44c12601) are separate source reads, not a tested pair. Ascend's [verified-main pin](https://github.com/vllm-project/vllm-ascend/blob/8c990b602b257a02f7e0c338619d615f44c12601/.github/vllm-main-verified.commit) is [vLLM bb3c77d](https://github.com/vllm-project/vllm/commit/bb3c77db33af7fe5117a125bbf138a38099f59bc); pin the actual pair, CANN/driver, model, device and feature combination before reproducing a path.

| Decision | vLLM | vLLM-Ascend scope |
|---|---|---|
| Admit requests and assign tokens | [V1 Scheduler](https://github.com/vllm-project/vllm/blob/cc5391ef5811f1f7efe7629a073b7f995bc43739/vllm/v1/core/sched/scheduler.py#L744-L793) advances computed tokens toward prompt + output + draft demand under scheduled-token and input budgets. [Allocation/preemption](https://github.com/vllm-project/vllm/blob/cc5391ef5811f1f7efe7629a073b7f995bc43739/vllm/v1/core/sched/scheduler.py#L934-L1028) shows why available KV blocks also constrain the batch. [Tuning guide](https://docs.vllm.ai/en/latest/configuration/optimization/) explains the public controls. | [ShortRequestFirst queue](https://github.com/vllm-project/vllm-ascend/blob/8c990b602b257a02f7e0c338619d615f44c12601/vllm_ascend/core/short_request_first_scheduler.py#L148-L183) prioritizes recovery, aged long, short, then long in FCFS. [Platform checks](https://github.com/vllm-project/vllm-ascend/blob/8c990b602b257a02f7e0c338619d615f44c12601/vllm_ascend/platform.py#L1478-L1516) exclude disaggregated D and batch-job-aware scheduling for ShortRequestFirst. |
| Keep work in flight | [AsyncScheduler](https://github.com/vllm-project/vllm/blob/cc5391ef5811f1f7efe7629a073b7f995bc43739/vllm/v1/core/sched/async_scheduler.py#L18-L62) reserves output/draft placeholders; [EngineCore](https://github.com/vllm-project/vllm/blob/cc5391ef5811f1f7efe7629a073b7f995bc43739/vllm/v1/engine/core.py#L777-L846) can enqueue execution before retiring earlier outputs. Structured output can defer sampling when grammar state needs the preceding result. | [Ascend MRv2](https://github.com/vllm-project/vllm-ascend/blob/8c990b602b257a02f7e0c338619d615f44c12601/vllm_ascend/worker/v2/model_runner.py#L832-L937) extends the upstream runner. Scheduling overlap, deferred sampling and device replay are separate mechanisms; inspect the [Ascend feature matrix](https://docs.vllm.ai/projects/ascend/en/main/user_guide/support_matrix/feature_matrix.html) for the configuration in use. |
| Handle DP imbalance | [DP coordinator](https://github.com/vllm-project/vllm/blob/cc5391ef5811f1f7efe7629a073b7f995bc43739/vllm/v1/engine/coordinator.py#L200-L303) publishes per-engine statistics and coordinates waves; that is distinct from external endpoint selection or moving active requests. | [DyntraLB](https://github.com/vllm-project/vllm-ascend/blob/8c990b602b257a02f7e0c338619d615f44c12601/docs/source/user_guide/feature_guide/dyntra_lb.md#L1-L52) uses KV-block counts to plan local admission and pause/resume across DP ranks of a **single-node disaggregated D instance** with DP > 1. Paused requests retain KV on their original rank. It cannot be combined with balance scheduling; the latter applies to mixed deployments. |
| Execute the chosen batch | [MRv2 graph dispatch](https://github.com/vllm-project/vllm/blob/cc5391ef5811f1f7efe7629a073b7f995bc43739/vllm/v1/worker/gpu/cudagraph_utils.py#L554-L631) chooses captured execution or fallback; [CUDA Graph design](https://docs.vllm.ai/en/v0.32.0/design/cuda_graphs/) explains batch descriptors and full/piecewise scope. | [ACLGraph wrapper](https://github.com/vllm-project/vllm-ascend/blob/8c990b602b257a02f7e0c338619d615f44c12601/vllm_ascend/compilation/acl_graph.py#L161-L237) captures with torch.npu.graph; [Ascend graph modes](https://docs.vllm.ai/projects/ascend/en/main/user_guide/feature_guide/graph_mode.html) explain integration and constraints. [CANN ACL Graph 9.1.x](https://www.hiascend.com/document/detail/en/CANNCommunityEdition/910/others/acldevg/runtime_doc_dev_0045.html) describes lower-level stream task capture/replay and marks that raw API overview trial-use. |

**Evidence boundary.** Source and tests tell you which path exists and what it guards. They do not tell you what path a given capture used or what throughput it delivered. The vLLM main [sparse MLA/PCP graph change](https://github.com/vllm-project/vllm/commit/cc5391ef5811f1f7efe7629a073b7f995bc43739) is a concrete example: layer capability and DCP configuration affect an allowed combination; a backend name alone does not establish support.

</details>

### 谁能越过队首

**先判别队列和版本。** 固定版 [ShortRequestFirst](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/user_guide/feature_guide/short_request_first.md#L15-L39)（SRF）把普通等待请求分成恢复、短、长三类，短队列按到达顺序取。主线可改成 SJF。[安装 SJF 时清零的是调度器的 `cache_aware_window`](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/core/short_request_first_scheduler.py#L402-L427)，前缀缓存仍可命中。外层和短队列都用 FCFS 时窗口可以保留。

**一个容易漏看的反例。** 短请求 S 长 48、命中 0，长请求 L 长 512、命中 32。老化阈值 100 ms，等了 200 ms。SRF 按队列迭代时三组都返回 S、L，但下一次 pop 不同。

| 短队列策略 | 配置窗口 → 安装后 | pop 前长队首已等 | 实际先取 |
|---|---|---|---|
| FCFS | 0 → 0 | 200 ms | L，已老化 |
| FCFS | 2 → 2 | 0 ms | S，重排重置了老化时间 |
| SJF | 2 → 0 | 200 ms | L，已老化 |

这里在 CPU 上抽取插件 `51133d9` 与其锁定的 Core `49130c5` 队列和重排方法，模拟时钟、请求与命中，不运行整机。Core [排序后移除整个窗口再逆序前插](https://github.com/vllm-project/vllm/blob/49130c548905a096cc70e91a16de356e1ac4b834/vllm/v1/core/sched/scheduler.py#L3302-L3329)。SRF [移除时删时间戳](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/core/short_request_first_scheduler.py#L331-L350)，[前插时重新分类并记时](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/core/short_request_first_scheduler.py#L303-L311)，[实际出队还要查老化](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/core/short_request_first_scheduler.py#L228-L239)。比较 FCFS 与 SJF 时先同时关窗口，再单测重排。

<details>
<summary>用两个请求复核窗口与老化 · 插件主线与配套 Core</summary>

在两仓和导入依赖已就绪的独立环境运行。这里给出直接导入版。上表复核时使用同一段输入与抽取的源码，未测试完整插件导入。使用率取 0.5，恰好达到阈值。先查[初始化](https://github.com/vllm-project/vllm/blob/49130c548905a096cc70e91a16de356e1ac4b834/vllm/v1/core/sched/scheduler.py#L456-L466)，再查[是否调用重排](https://github.com/vllm-project/vllm/blob/49130c548905a096cc70e91a16de356e1ac4b834/vllm/v1/core/sched/scheduler.py#L1186-L1192)。本例直接设置实例上的窗口，模拟通过这两道门槛的普通等待步。

```python
from types import SimpleNamespace as NS
from unittest.mock import patch
from vllm.v1.core.sched.request_queue import SchedulingPolicy, create_request_queue
from vllm.v1.core.sched.scheduler import Scheduler
from vllm.v1.request import RequestStatus
from vllm_ascend.core.short_request_first_scheduler import install_short_request_first_waiting_queue as install

class R:
    def __init__(self, name, n, hits):
        self.request_id, self.num_tokens, self.hits = name, n, hits
        self.num_prompt_tokens, self.arrival_time = n, 0.
        self.num_computed_tokens = self.num_output_tokens = 0
        self.status = RequestStatus.WAITING

for policy, window in [("fcfs", 0), ("fcfs", 2), ("sjf", 2)]:
    s = NS(policy=SchedulingPolicy.FCFS, waiting=create_request_queue(SchedulingPolicy.FCFS),
           queued_workload_tally=None, cache_aware_window=window, cache_aware_threshold=.5,
           kv_cache_manager=NS(usage=.5, get_num_cached_tokens=lambda r: r.hits))
    with patch("time.monotonic", return_value=1.0) as tick:
        q = install(s, threshold=256, long_max_wait_ms=100, short_queue_policy=policy)
        for r in (R("S", 48, 0), R("L", 512, 32)):
            q.add_request(r)
        tick.return_value = 1.2
        if s.cache_aware_window:
            Scheduler._reorder_waiting_by_cached_prefix(s)
        print(policy, window, s.cache_aware_window, [r.request_id for r in q],
              round(q._long_head_wait_ms()), q.pop_request().request_id)
```

再把 L 的命中改成 0，两项同分，不会删掉再插回。CPU 复跑三组都先取 L。把老化关闭再测，单独比较两个短请求的首发顺序。

</details>

<details>
<summary>固定版的恢复优先级与主线的两种排序规则</summary>

SRF 在固定版用 FCFS、异步、普通混部，[排除 batch-job 和 KV consumer](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/platform.py#L1172-L1196)。先只切换 `--additional-config` 中的 `scheduler_config.short_request_first_config.enabled`。它只[替换普通 waiting 队列](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/core/short_request_first_scheduler.py#L331-L365)，默认按 `num_prompt_tokens ≤ 256` 划入短队列，[恢复请求优先，长队首老化后可越过短请求](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/core/short_request_first_scheduler.py#L148-L182)。`long_max_wait_ms` 默认为 0，关闭老化。[测试中](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/tests/ut/core/test_short_request_first_scheduler.py#L98-L131)短请求已被 peek 选中，随后即使长请求超时，本次 pop 仍取短请求。旧主线的[队列](https://github.com/vllm-project/vllm-ascend/blob/8c990b602b257a02f7e0c338619d615f44c12601/vllm_ascend/core/short_request_first_scheduler.py#L148-L183)与[平台检查](https://github.com/vllm-project/vllm-ascend/blob/8c990b602b257a02f7e0c338619d615f44c12601/vllm_ascend/platform.py#L1478-L1516)可对照。看[实际越队次数](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/core/short_request_first_scheduler.py#L213-L244)和各长度段等待 P99，按最终 `scheduler_cls` 核对实现。固定版[异步子类](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/core/short_request_first_scheduler.py#L370-L384)在父类初始化后安装队列，主线[按同步或异步选类](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/platform.py#L1463-L1479)，[两个构造器](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/core/short_request_first_scheduler.py#L436-L465)都传入短队列策略。

- **保护即将用到的前缀。** Core [v0.36.0](https://github.com/vllm-project/vllm/blob/v0.36.0/vllm/config/scheduler.py#L277-L296) 和 [main](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/config/scheduler.py#L283-L302) 的 `--cache-aware-admission-window` 默认 0，使用率阈值默认 0.5。[FCFS 且有前缀缓存](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/core/sched/scheduler.py#L455-L465)时才保留窗口。[本步未抢占、未全停且未延后 prefill](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/core/sched/scheduler.py#L1185-L1195)，使用率达到阈值后，在[普通 waiting 队首 N 个位置](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/core/sched/scheduler.py#L3290-L3328)中仅重排未计算过的 WAITING 请求，按[只读探测的命中 token 数](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/core/kv_cache_manager.py#L410-L430)降序，同分维持顺序。阻塞项和已开始项的**位置**不动，前后的候选仍可对换。[四槽用例](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/tests/v1/core/test_scheduler.py#L1682-L1712)把 `cold, blocked, started, warm, tail` 变为 `warm, blocked, started, cold, tail`。看 [5 个 16-token 块、两条 48-token 提示](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/tests/v1/core/test_scheduler.py#L1644-L1679)的驱逐对照时注意[测试主动把阈值改为 0](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/tests/v1/core/test_scheduler.py#L1586-L1597)。

- **缩短短队列内部的等待。** 插件 [#27375](https://github.com/vllm-project/vllm-ascend/pull/27375) 在[主线配置](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/docs/source/user_guide/feature_guide/short_request_first.md#L17-L43)中加 `short_queue_policy="sjf"`，[rc2 的安装函数](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/vllm_ascend/core/short_request_first_scheduler.py#L338-L361)还没有这个参数。[外层仍要求 FCFS](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/platform.py#L1437-L1479)。短队列[以入队时的 `num_tokens` 排堆](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/core/short_request_first_scheduler.py#L41-L64)，再按到达时间和插入次序打破平局，重入时重新取长度。[恢复、老化长请求](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/tests/ut/core/test_short_request_first_scheduler.py#L99-L143)仍优先。主线还[拒绝 diffusion 配置和不兼容的自定义调度器](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/platform.py#L1457-L1479)。

</details>

<details>
<summary>两份作者实测 · 命中率持平、长短组分化与对照顺序</summary>

两个反例说明为什么要按长度和压力分组。**下表来自 PR 作者，均非固定平台复现。**

| 来源与条件 | 结果与局限 |
|---|---|
| [Core #54625 的 §1b](https://github.com/vllm-project/vllm/pull/54625)，`76c6f3f2`，Kimi-K3 FP4、8×MI355X、DCP8，agent 编程轨迹，每组 2029 s。关闭 KV offload，未设固定 prefill 间隔，阈值 0。 | 并发 48，窗口 0→16，P90 每用户生成速度 11.50→12.07 tok/s，吞吐 10,384→10,279 tok/s/GPU，服务端前缀命中率同为 94.2%。并发 44 时另测窗口 64，相对关闭，吞吐下降 12.9%，P90 下降 8.6%。不能与同时改间隔、开启 LMCache 的组合实验合算。 |
| [插件 #27375 四卡对照](https://github.com/vllm-project/vllm-ascend/pull/27375)，Core `99330f37`，插件 `055dc12` 加 `007d4df`，4 张 Ascend 910、DSpark，100 条 GSM8K 均进入 256 阈值以内的短队列。 | 短队列 FCFS→SJF，平均 TTFT 18.168→16.362 s，最短 25 条 19.297→3.159 s，最长 25 条却从 20.573 升至 30.845 s。两组均答对 97/100，共享主机各跑一次。老化只管长队列，持续短流量下较长的**短**提示仍可能饥饿。 |

补查 [#27375 追加对照](https://github.com/vllm-project/vllm-ascend/pull/27375)。输入长 44–147。阈值 256 时虽然两臂总分相同，仍有 4 道题抽取答案不同。另一组四卡把阈值固定为 87，按输入长度排序，第 51–75 条仍在短队列，平均 TTFT 9.47→19.77 s。只把 FCFS 阈值从 87 调到为最短组挑选的 63，最短 25 条已从 14.696 降至 3.423 s。两项同时改就无法隔离堆排序的作用。

</details>

### 跨 rank 等待与分离部署

先区分三种停顿。某个 rank 主动推迟 prefill，要看组内投票。等待外部 KV，要记匹配、加载启动、可读和首次消费。已有请求被暂停，再查它的块有没有释放。

<details>
<summary>混部 DP 的 prefill 间隔、动态等待成本和调度单测</summary>

**何时让多个 rank 在同一步一起做 prefill？** DP 下可先看固定版 [`prefill_schedule_interval`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/config/scheduler.py#L203-L206)。[步号从 0 开始](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/core.py#L2318-L2325)，间隔大于 1 且步号不是间隔的整数倍时请求延后。若[已有非 prefill 的运行请求且未受 prefill 容量限制](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L634-L638)，[做了一半的 chunk 也会跳过](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L686-L690)。[异步加载、只差末 token](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L1109-L1118) 的情况另判。只看新入队数会漏掉运行中长提示的停顿。

Core [v0.36.0 已有另一种选择](https://github.com/vllm-project/vllm/blob/v0.36.0/vllm/config/scheduler.py#L245-L275)。主线用 [`--enable-prefill-hold`](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/engine/arg_utils.py#L1935-L1954) 时，[要求 MoE、DP>1、PP=1](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/config/vllm.py#L1612-L1636)，[不能与固定间隔 >1 叠加](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/config/scheduler.py#L435-L438)。在混部 DP attention + EP 中，某个 rank 的 prefill 会拖长其他 rank 的 decode，[每步 CPU 归约](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/config/scheduler.py#L259-L281)让各 rank 按相同输入作决定。

1. [每个 rank 上报](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/core/sched/dp_prefill_hold.py#L52-L75)上步用时、已完成的 prefill 行、下一步可做的行数、运行中 decode 数和等待量。[可用预算](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/core/sched/dp_prefill_hold.py#L301-L310)先扣掉 decode 的两笔支出，再给新的 prefill 留一份草稿槽。
2. [在线模型](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/core/sched/dp_prefill_hold.py#L3-L14)用固定开销、最忙 rank 的千 token 数 M、全组千 token 数 S 拟合 `F + aM + bS` 毫秒。[决定是否再等一步](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/core/sched/dp_prefill_hold.py#L406-L455)时只计可摊薄的固定成本与负载不均带来的损失。合并工作仍要付 `bS`。等待成本随排队量和 `prefill_hold_ttft_weight` 增长，增大权重倾向早放行。
3. [只有 `wait` 和 `idle` 保持延后](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/core/sched/dp_prefill_hold.py#L312-L358)。冷启动、没有 decode，或某个无 decode 的 rank 已能做 prefill，均可放行。[`prefill_hold_max_wait` 默认 1 秒](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/config/scheduler.py#L270-L282)，约束单次延后。[异步回归用例](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/tests/v1/core/test_dp_prefill_hold.py#L215-L273)中上轮已放行的 prefill 此时才完成，那段时间不计入本轮等待。长提示可能多次被延后，不能把参数直接当成 TTFT 上界。

**如何只用 CPU 核对策略？** 在对应 Core `051b29b` 源码和已装测试依赖的环境中，先运行这组[合成负载用例](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/tests/v1/core/test_dp_prefill_hold.py#L18-L89)。[只存在 `bS` 的对照](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/tests/v1/core/test_dp_prefill_hold.py#L188-L214)应直接给出 `cost`，不因把多个 rank 凑在一起而等待。再查[长提示阈值测试](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/tests/v1/core/test_scheduler.py#L2324-L2371)。预算 1024、阈值 400 时，独占可取 1024，有一条短提示等待时只取 400。改成阈值 100 再开自适应，两条竞争时长提示取 512。以下只检查调度分支。

```sh
python3 -m pytest -q tests/v1/core/test_dp_prefill_hold.py -k 'ski_rental or max_wait or async_released or idle_n_avail'
python3 -m pytest -q tests/v1/core/test_scheduler.py -k 'long_prefill_threshold or cache_aware_admission or prefill_progress'
```

</details>

<details>
<summary>分离 D 端 · DyntraLB、草稿槽和异步回载</summary>

**只在 D 端重新分配运行机会。** [Core 的 DP coordinator](https://github.com/vllm-project/vllm/blob/cc5391ef5811f1f7efe7629a073b7f995bc43739/vllm/v1/engine/coordinator.py#L200-L303) 发布引擎统计并协调各轮。插件 [DyntraLB](https://github.com/vllm-project/vllm-ascend/blob/8c990b602b257a02f7e0c338619d615f44c12601/docs/source/user_guide/feature_guide/dyntra_lb.md#L1-L52) 按 KV 块估算各 rank 压力，让某些请求留在原 rank 暂停，保留其 KV，后续恢复。该快照的混部 balance scheduling 与之互斥。主线[只准单机、分离 D 端、`kv_consumer` 且 DP>1](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/platform.py#L1481-L1504)，[同时启用 recompute](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/docs/source/user_guide/feature_guide/dyntra_lb.md#L39-L46) 会选组合调度器。分开看各 rank 的实际行数、KV 占用、暂停时间和最慢一步。

**目标 token 放得下，输入张量也放得下吗？** Ascend 单机 DP>1 的分离式 D 端关闭 recompute 调度时，[v0.35.0rc1 的 DyntraLB](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc1/vllm_ascend/core/dyntra_lb_scheduler.py#L445-L459) 与 [12 月 29 日合入的 #28350](https://github.com/vllm-project/vllm-ascend/pull/28350) 不同。后者[按请求另扣草稿槽](https://github.com/vllm-project/vllm-ascend/blob/fd0d6db0e2a8732a54b3c14b1c89e68da52a2b39/vllm_ascend/core/dyntra_lb_scheduler.py#L712-L719)，只[异步接收 KV](https://github.com/vllm-project/vllm-ascend/blob/fd0d6db0e2a8732a54b3c14b1c89e68da52a2b39/vllm_ascend/core/dyntra_lb_scheduler.py#L974-L985) 时不占输入行。[同步及异步 CPU 用例](https://github.com/vllm-project/vllm-ascend/blob/fd0d6db0e2a8732a54b3c14b1c89e68da52a2b39/tests/ut/core/test_dyntra_lb_scheduler.py#L2091-L2101)给 8 条请求各排至多 4 个目标 token，输入上限 32。独立 `draft_model` 每条多占一行，实际只排 7 条（6×4 + 1 = 25 个目标 token，另占 7 个草稿槽），同例 MTP 可排 8×4。这里核的是形状约束，未测 NPU 吞吐。

**换版本后，运行槽已满还能启动 KV 加载吗？**　固定版[先检查运行槽](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L912-L926)，已启动的异步加载会[持块等待，暂不进 RUNNING](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L1320-L1345)。vLLM [v0.36.0](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/vllm/v1/core/sched/scheduler.py#L1168-L1225) 和 [12 月 29 日 main](https://github.com/vllm-project/vllm/blob/a072c124bf6ad490609466d358139f2653c2b32b/vllm/v1/core/sched/scheduler.py#L1220-L1243) 有 `loads_only` 分支。未暂停、未发生本步抢占，且设置了 [`max_num_inflight_kv_loads`](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/vllm/config/scheduler.py#L79-L101) 时，即使槽满或调度预算用尽，也能从 [connector 预判可异步加载的队列](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/vllm/v1/core/sched/scheduler.py#L3172-L3187)尝试启动加载。[真实匹配和限额](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/vllm/v1/core/sched/scheduler.py#L1456-L1473)仍须通过。[在途限额](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/vllm/v1/core/sched/scheduler.py#L3241-L3249)还计入已完成待准入和中止未清理的加载。只配每步启动上限无法打开这条路径。分别记启动、KV 就绪、首次执行，另核所用 Ascend connector 的匹配与到达通知。

**异步回载没用计算预算，为什么队首仍进不来？** [vLLM v0.36.0](https://github.com/vllm-project/vllm/blob/v0.36.0/vllm/v1/core/sched/scheduler.py#L1628-L1638) 开启投机解码时，为异步回载[另留固定的投机步块数](https://github.com/vllm-project/vllm/blob/v0.36.0/vllm/v1/core/sched/scheduler.py#L405-L416)，不重复计算 Mamba 组。[主线 #75724](https://github.com/vllm-project/vllm/pull/75724) 将首个 decode 步的需求交给[分配器](https://github.com/vllm-project/vllm/blob/e1f75835d62144258d05ea90d75dd466c0a74282/vllm/v1/core/kv_cache_manager.py#L688-L712)，先按 `max_model_len` 截断，再算还缺的块，同时扣除[其他在途请求的预留](https://github.com/vllm-project/vllm/blob/e1f75835d62144258d05ea90d75dd466c0a74282/vllm/v1/core/sched/scheduler.py#L1654-L1666)。[上游回归用例](https://github.com/vllm-project/vllm/blob/e1f75835d62144258d05ea90d75dd466c0a74282/tests/v1/core/test_kv_load_admission_e2e.py#L18-L70)中，可用 15 块、每块 16 token，模型上限 240。232-token prompt 从 CPU 恢复 224，重算 8 个后，末块仍有 8 个空位。用例要求返回 4 个 token 且外部命中增量为 224，单看请求完成会漏掉全量重算。

</details>

<details>
<summary>匹配提速但 TTFT 无显著变化，少抢占但续轮命中下降</summary>

**匹配慢与传输慢怎么区分？** 插件主线 [#16585](https://github.com/vllm-project/vllm-ascend/pull/16585) 让[非逐层 AscendStore](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/release_notes/fragments/16585.yaml#L4-L9) 在调度器直接查询 Mooncake 或 MemCache。[共享池、HiSparse、无法获知缓存组所属 PP 段](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_scheduler.py#L1179-L1190)保留 worker RPC。[直接查询异常](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_scheduler.py#L1241-L1275)返回零命中，已标记加载失败的请求跳过查询。应分别标出查键、GET、完成通知和首次使用。作者在**较早补丁** `d0cf43118` 上用单张 950PR、Qwen3-0.6B、混部 MemCache，4,096-token 缓存前缀加合成后缀哈希的 64K 回放中，查询 P50 约 1,190→676 μs。另用输入 4,097、输出 16、并发 1 做 16 对端到端试验，每组 960 请求，各轮请求时延 P50 的几何均值 202.6→197.9 ms，p=0.38，TTFT 也无显著变化。作者说明重定基后的代码未重跑设备对照。

**减少抢占会牺牲下一轮命中吗？** [vLLM #78851](https://github.com/vllm-project/vllm/pull/78851) 尚未合入。[混合 Mamba 模型启用前缀缓存、保留间隔为 0 且无 KV connector](https://github.com/vllm-project/vllm/blob/de5122c42cef2eb6e677ade03647def48113a175/docs/features/automatic_prefix_caching.md#L34-L38) 时，[调度器](https://github.com/vllm-project/vllm/blob/de5122c42cef2eb6e677ade03647def48113a175/vllm/v1/core/sched/scheduler.py#L474-L485)只在运行中请求缺块时尝试回收。只有各循环状态组都已越过检查点、相应块可写且总数能补足缺口，才[成组回收](https://github.com/vllm-project/vllm/blob/de5122c42cef2eb6e677ade03647def48113a175/vllm/v1/core/single_type_kv_cache_manager.py#L2427-L2475)。作者在单张 RTX 5090 上测 Qwen3.8-27B-NVFP4，51 块预算下两轮抢占从 4 次降到 0 次，第二轮命中从 11/16 降到 5/16。增至 77 块后两边均为 16/16。高压下两组各自沿用上一轮生成文本，复测还需固定续轮输入。

看[复验条件与失败用例](platform.md#版本和设备怎么换)。

</details>

<a name="同样多的-token-怎样变成不同的设备步"></a>

### Execution graphs and host–device coordination

**同为 64 行。** 一步有 64 条单 token 解码，另一步有一条 57-token prefill 加 7 条解码。实际请求数、最长 query、KV 访问和采样量都不同。固定并行度、缓存冷热、runner 和图档位，先比较分派，再对[设备时间线](platform.md#从日志定位到热点)。

### 固定版与主线的 runner

**先确认实际 runner。** A2 上排查普通文本目标模型，先读[选择规则](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/mrv2_utils.py#L69-L133)和 [worker 分派](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/worker.py#L595-L610)。未指定 `VLLM_USE_V2_MODEL_RUNNER` 时通常用 V2，但 `ngram`、独立 `draft_model` 等会退到 V1。换投机方法时，先排除 runner 也跟着变了。

沿 [`dispatch_cg_and_sync_dp`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/model_runner.py#L1783-L1812) 取最终描述符。所有 rank 都零行时仍可有 connector 工作。普通非微批路径下，[FULL 调 `run_fullgraph`，PIECEWISE 调 `run_pw_graph`，NONE 直接调模型](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/model_runner.py#L1997-L2044)。没有兼容描述符可以落到 NONE，细粒度并行若要求全程捕图则报错。已经选定 FULL 却找不到图会[触发断言](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/cudagraph_utils.py#L550-L563)。

插件主线中，FULL 的更新分支与直接重放成功后共用一条 `info_once` 日志。固定版的更新分支没有这条日志。核对捕获成功、实际调用和设备执行三个事件，[`aclmdlRIExecuteAsync`](https://github.com/Ascend/pytorch/blob/c65b6a4edce3344c77715caa3d8c2981574bd594/torch_npu/csrc/core/npu/interface/AclInterface.cpp#L1257-L1267) 返回仅说明提交，不能当作设备完成。

<details>
<summary>固定版 · 末 token、图兼容性与日志盲区</summary>

[固定版的两个对照](platform.md#固定平台实验)可按下面的顺序设断点。MRv2 普通文本路径关闭 PCP 和投机，重放观察限定为目标模型的 FULL 步。

| 问题 | 选择与回退 | 容易误判的观测 |
|---|---|---|
| prompt 的末 token 能走 decode 图吗？ | [Ascend 先调用 Core](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/model_runner.py#L867-L872)。若每个未完提示均[已有上下文且只追加一个非草稿 token](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/model_runner.py#L1322-L1352)，才可尝试统一长度的匹配。无历史的单 token 提示不符合该条件。 | 匹配成功时[输入仍从 prompt 取](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/model_runner.py#L1043-L1058)。 |
| 图描述符缺失会怎样？ | 按[图模式](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/user_guide/feature_guide/graph_mode.md#L31-L44)查[请求数、token 数、最长 query、活跃 LoRA 和微批数](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/cudagraph_utils.py#L106-L133)。[无兼容描述符返回 `NONE`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/cudagraph_utils.py#L518-L547)。 | DP>1 且 [o_proj 或 MLP 的细粒度 TP>1](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/model_runner.py#L187-L191) 时，[落到 NONE 会报错](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/model_runner.py#L874-L897)。 |
| 没有日志就能判定 eager 吗？ | [V1 非 breakable 路径](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v1/model_runner.py#L4853-L4880)进 [ACLGraphWrapper](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/compilation/acl_graph.py#L288-L302)。V2 [换入图管理器](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/model_runner.py#L1587-L1616)，由 [Core 按这一步的描述符分派](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/model_runner.py#L1997-L2009)。 | 若[首个有实现的后端](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/aclgraph_utils.py#L67-L80)是 [AscendAttentionBackend 或其子类](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/utils.py#L1876-L1881)，[更新分支](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/aclgraph_utils.py#L145-L199)仍调用[父类的 replay](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/cudagraph_utils.py#L550-L563)，但绕过另一支的 `V2 target model` 一次性日志。 |

</details>

<details>
<summary>主线 · 从 NPUWorker 到 CANN 的任务更新与事件依赖</summary>

**主线中 `V2 target model` 日志的位置已经变了。** 旧版 [`00e8ae8` 的普通 worker](https://github.com/vllm-project/vllm-ascend/blob/00e8ae870d83364c464ec18fcf588a8a510d5216/vllm_ascend/worker/worker.py#L706-L721) 已直接构造 V2（纯编码器除外），[FULL 重放](https://github.com/vllm-project/vllm-ascend/blob/00e8ae870d83364c464ec18fcf588a8a510d5216/vllm_ascend/worker/v2/aclgraph_utils.py#L152-L204)仍按后端分支。不要用它反推[固定版的 V1 回退](platform.md#固定平台实验)。跟踪 `51133d9` 插件和它锁定的 `49130c5` Core 时，按以下顺序下断点。

| 路径 | 这一步查什么 |
|---|---|
| [`NPUWorker` 选 `NPUModelRunner`](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/worker/worker.py#L793-L806) → [`execute_model`](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/worker/worker.py#L1006-L1043) | [插件先处理被抢占请求的 KV 交接](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/worker/v2/model_runner.py#L883-L914)，再决定 DP 元数据同步和是否强制运行草稿，随后[调用父类](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/worker/v2/model_runner.py#L927-L946)。不要按源文件名中的 `gpu` 判断硬件。 |
| [`gather_batch_req_state → dispatch_cg_and_sync_dp`](https://github.com/vllm-project/vllm/blob/49130c548905a096cc70e91a16de356e1ac4b834/vllm/v1/worker/gpu/model_runner.py#L1998-L2059) | 本地行数、decode 图资格、PCP 重分后的行数、活跃 LoRA 和 DP 协调一起决定 `BatchExecutionDescriptor`。profiling 或需动态更新交叉注意力的编码器输入可要求 eager。[自适应验证可在分派后回填预算](https://github.com/vllm-project/vllm/blob/49130c548905a096cc70e91a16de356e1ac4b834/vllm/v1/worker/gpu/model_runner.py#L2062-L2086)，随后准备输入、块表和槽映射。 |
| [`_prepare_inputs_impl`](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/worker/v2/model_runner.py#L1149-L1171) → [写输入缓冲区](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/worker/v2/model_runner.py#L1363-L1396) | 对照逻辑行数、描述符行数和 `num_tokens_after_padding`，核对填充尾部及掩码。细粒度并行要求图执行时，[`NONE` 会报错](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/worker/v2/model_runner.py#L1112-L1120)。 |
| [FULL、PIECEWISE 与直接执行](https://github.com/vllm-project/vllm/blob/49130c548905a096cc70e91a16de356e1ac4b834/vllm/v1/worker/gpu/model_runner.py#L2307-L2358) | FULL 调 [`ModelAclGraphManager`](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/worker/v2/model_runner.py#L1939-L1967)。`graphs[desc].tasks` 非空[走更新分支](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/worker/v2/aclgraph_utils.py#L154-L197)，否则直接调父类。现在两支成功后都执行同一条 `info_once`，它只证明曾经成功，不能计算覆盖率。Breakable PIECEWISE 则要看[分段外是否刷新待用输入](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/worker/v2/aclgraph_utils.py#L134-L152)。 |

**调用顺序为什么是先 replay 再 update？** [捕获时](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/worker/v2/model_runner.py#L853-L864)，[`torch_cuda_wrapper`](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/worker/v2/utils.py#L133-L151) 将 `torch.cuda.CUDAGraph` 指向继承 `torch.npu.NPUGraph` 的 [`UpdatableGraph`](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/compilation/updatable_graph.py#L68-L84)。[注册可更新任务](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/compilation/updatable_graph.py#L120-L154)时先往捕获流插入外部事件等待，再记录任务组句柄。运行时先解析本轮参数，让更新流等当前流已有工作，再由 [Core 等待上次 offload 的传入并提交重放](https://github.com/vllm-project/vllm/blob/49130c548905a096cc70e91a16de356e1ac4b834/vllm/v1/worker/gpu/cudagraph_utils.py#L629-L642)。[更新流逐任务](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/compilation/updatable_graph.py#L156-L174)执行 `graph_task_update_begin/end` 并记录对应事件，图中等待点约束了真正消费参数的时间。排查卡顿时对齐事件与任务组，不能只按 Python 返回先后推断设备读写顺序。

**追到华为 CANN。** 在独立的 [Ascend/pytorch `c65b6a4`](https://github.com/Ascend/pytorch/tree/c65b6a4edce3344c77715caa3d8c2981574bd594) 快照上，从 [Python `NPUGraph.replay`](https://github.com/Ascend/pytorch/blob/c65b6a4edce3344c77715caa3d8c2981574bd594/torch_npu/npu/graphs.py#L644-L647) 到 [C++ `NPUGraph::replay`](https://github.com/Ascend/pytorch/blob/c65b6a4edce3344c77715caa3d8c2981574bd594/torch_npu/csrc/core/npu/NPUGraph.cpp#L395-L411)，先确认捕获成功，在当前 NPU 流调用 `aclmdlRIExecuteAsync`。开启 blocking 且非外部流时还会同步。对照[异步 API 说明](https://www.hiascend.com/doc_center/source/zh/canncommercial/900/API/runtimeapi/aclcppdevg_03_1822.html)与 [CANN ACL Graph 9.1.x](https://www.hiascend.com/document/detail/en/CANNCommunityEdition/910/others/acldevg/runtime_doc_dev_0045.html) 的试验特性标记。检查实际安装的 torch_npu、CANN 和阻塞开关，分别量主机提交、执行与显式同步。

</details>

<details>
<summary>形状对照 · 满预算、补位和静态核启动成本</summary>

执行图复用提交和依赖。[GraCE (OSDI 2026)](https://www.usenix.org/conference/osdi26/presentation/ghosh)、[CANN graph-autofusion](https://gitcode.com/cann/graph-autofusion/blob/master/autofuse/README_en.md) 的编译变换与核融合会改变设备工作，单次 replay 不能证明发生了融合。对照[图描述符设计](https://docs.vllm.ai/en/v0.32.0/design/cuda_graphs/)、[Ascend 图模式](https://docs.vllm.ai/projects/ascend/en/main/user_guide/feature_guide/graph_mode.html)与[验证行数示例](../decoding-acceleration/platform.md#decode-图回放了究竟跑了几行)。

先记录逻辑行数、补位行数和实际重放次数。

**满预算的两步能共用一张图吗？** 先分清三个量。假设本步有 4056 行预填充和 40 行解码，下一步换成 4000 和 96，两步都是 4096 行。先核对请求槽、各段长度、后端支持的图模式和最终分派，再算零补位命中率。先按[逐 token 回放](../benchmarking-analysis/papers/01-workload-1.md#回放是否保留突发会话和缓存身份)固定工作量，再固定调度序列，比较只捕满预算档、调优多档与直接执行，分别记构图时间、常驻显存和稳态步耗时。目标与草稿分开记，尾块回退也计入分母。[SLOWeave](papers/01-batching-2.md#如何切分-prompt-和批预算减少相互阻塞)改变送来的形状，[PolyGraph](../kernels-compilers/papers/04-fusion.md#动态图形状变化与共驻任务怎样避免反复启动)改变核如何执行给定形状。

**为什么不选补位更少的图？** [vLLM MRv2 的单卡示例](https://github.com/vllm-project/vllm/blob/43c683b61efae131ab443c6a44b26858f903e1c1/docs/design/cuda_graphs.md#L83-L119)采用 `FULL_AND_PIECEWISE`。同为 5 条请求、15 个新 token，`[3,3,3,3,3]` 的统一解码优先用 6 槽、18 行 FULL 图，而 `[11,1,1,1,1]` 走 16 行 PIECEWISE 图，attention 按实际边界执行。[v0.36.0 分派](https://github.com/vllm-project/vllm/blob/v0.36.0/vllm/v1/worker/gpu/cudagraph_utils.py#L557-L601)先试相应 query 长度的解码图，再试按 token 数查到的兼容图，均不匹配才返回 `NONE`。按[SAGE 的上下文对照](https://workbench.sage.org.ai/#/topics/slo-inference-execution?view=analysis&problem=context-mix)，还应在固定批宽和 KV 总长下单独改变历史长度分布。

**Ascend 免模型编译，冷启动还要编译什么？** [12 月 28 日插件回顾 §2.4](https://vllm.ai/blog/2026-12-28-vllm-ascend-hardware-plugin) 中的 Breakable ACLGraph 在运行时切段。按[主线的静态核配置](https://github.com/vllm-project/vllm-ascend/blob/fd0d6db0e2a8732a54b3c14b1c89e68da52a2b39/docs/source/user_guide/feature_guide/graph_mode.md#L222-L236)，MRv2 不做 `torch.compile` 模型编译，若 `enable_static_kernel` 开启且 `enable_npugraph_ex` 关闭，[图预热](https://github.com/vllm-project/vllm-ascend/blob/fd0d6db0e2a8732a54b3c14b1c89e68da52a2b39/vllm_ascend/worker/v2/aclgraph_utils.py#L74-L92)仍会[收集算子、编译或复用静态核](https://github.com/vllm-project/vllm-ascend/blob/fd0d6db0e2a8732a54b3c14b1c89e68da52a2b39/vllm_ascend/compilation/static_kernel.py#L70-L90)，否则直接预热。另开 `enable_super_kernel` 时，还要在[捕获后逐段优化](https://github.com/vllm-project/vllm-ascend/blob/fd0d6db0e2a8732a54b3c14b1c89e68da52a2b39/vllm_ascend/compilation/breakable_aclgraph.py#L66-L79)。静态核路径要求 CANN ≥9.1 和支持隔离安装的 TorchNPU，按文档用 PP1，草稿也走图时两端 TP 相同。分别报冷缓存启动、热启动和稳态重放。

下面的 main 指 3f89025 这份旧主线快照。

下段中的 `main` 指当时的开发快照，Core 配对只适用于该快照。

**950DT 的解码图能直接搬到 910B2 吗？**　Ascend [v0.35.0rc1 配套 Core v0.35.0](https://github.com/vllm-project/vllm-ascend/blob/4ec488863837a0b4562a6217c302c3fa96652d9f/docs/source/user_guide/release_notes.md#L3-L5)，普通文本 [worker 直接构造 V2](https://github.com/vllm-project/vllm-ascend/blob/4ec488863837a0b4562a6217c302c3fa96652d9f/vllm_ascend/worker/worker.py#L784-L795)。[950 属于 A5](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/device/hardware.py#L53-L58)。以 Hy4-Flash 为例，[官方只验证了 950DT](https://github.com/vllm-project/vllm-ascend/blob/4ec488863837a0b4562a6217c302c3fa96652d9f/docs/source/tutorials/models/HY4-Flash.md#L9-L13)，[分离部署示例](https://github.com/vllm-project/vllm-ascend/blob/4ec488863837a0b4562a6217c302c3fa96652d9f/docs/source/tutorials/models/HY4-Flash.md#L610-L621)的 P 端用 NONE，D 端用 FULL_DECODE_ONLY。[该版校验](https://github.com/vllm-project/vllm-ascend/blob/4ec488863837a0b4562a6217c302c3fa96652d9f/vllm_ascend/models/hy_v4_flash/model.py#L37-L73)和 [main](https://github.com/vllm-project/vllm-ascend/blob/3f890258a62f558a234ab4d8b8c9bd4c1223eb41/vllm_ascend/models/hy_v4_flash/model.py#L39-L70) 都拒绝其他图模式，未强制 eager 时要求 FP8 KV。切到 Ascend main 时还需[核对配套的 Core 提交 15ed2a4](https://github.com/vllm-project/vllm-ascend/blob/3f890258a62f558a234ab4d8b8c9bd4c1223eb41/.github/vllm-main-verified.commit)。此配方在 910B2 上尚未证实，不能由 A2 已有 ACLGraph 路径推得。

</details>

### 尾批、空闲 rank 与正确性

当请求陆续退出时，按 rank 对齐活请求、图槽、Q 和 KV 分段，再查空闲侧有无跳过同一组 collective。先验完整输出和无挂起，才比较延迟。

<details>
<summary>尾批越界、草稿投票与空文本 · A3 和 A5 的边界</summary>

**同一个图，满批能跑，为什么请求陆续结束后才报错？** 沿 [SAGE ACLGraph 的动态元数据问题](https://workbench.sage.org.ai/#/topics/aclgraph?view=analysis&problem=p2)，看 [Ascend #22156](https://github.com/vllm-project/vllm-ascend/pull/22156) 的 A5 DFlash2 反例：5 个活请求占 6 个图槽，builder 为 Q 尾部补了一个虚拟请求。草稿端重写的 6 段 Q 已覆盖尾部，KV 长度却还剩 7 项。[FIA 修复](https://github.com/vllm-project/vllm-ascend/blob/2f41be5d8f579cab1cf6c1b09b1b1c55ccea8eb1/vllm_ascend/worker/v2/spec_decode/dflash/speculator.py#L274-L290)将 KV 长度与块表同时截到 **6 而非 5**。固定图档，让活请求数先降再升，逐步核对 Q 分段、KV 长度和块表行对应谁；不用这套约定的后端要另查。

**空闲 rank 什么时候也必须跑草稿？** [Ascend #25736](https://github.com/vllm-project/vllm-ascend/pull/25736) 的故障在目标模型之后：8 张 A5、2P2D、每实例 TP2、Qwen3.8-Flash-Next W4A8 C8、MTP3，忙闲两组的目标图和草稿 prefill 图都各重放 112 次，草稿 decode 却为 34 对 1。空闲侧本地跳步后，同一个 EP 组只有部分成员进入 MoE dispatch。

以下目标分派逻辑对应修复时的 `86e5d7a` 快照。

[MRv2 目标分派](https://github.com/vllm-project/vllm-ascend/blob/86e5d7adc9ba54365cc85911362d20ca76275571/vllm_ascend/worker/v2/model_runner.py#L957-L977) 把 `includes_draft_vote=True` 交给 [DP 同步判定](https://github.com/vllm-project/vllm-ascend/blob/86e5d7adc9ba54365cc85911362d20ca76275571/vllm_ascend/utils.py#L1603-L1652)：DP>1、启用 EP 且草稿模型为 MoE 时，这次元数据归约还承担下一轮能否跳过草稿的投票，不能仅因当前批为空而跳过。对同一不均衡到达流，按 rank 对齐跳步投票、实际草稿步与 collective 序号；换 dense 草稿只移除这项约束，并不保证其他同步也消失。原故障未进入稳态，恢复完成率不能换算为吞吐增益。

**还有一种保证全组一致的做法。** 后续 [#26975](https://github.com/vllm-project/vllm-ascend/pull/26975) 引入固定宽度 DSpark 同步执行。当前主线遇到依赖集体通信的草稿时，[仅静态 DSpark 继续检查能否省掉 DP 元数据同步](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/worker/v2/model_runner.py#L167-L178)。目标与草稿要分别通过[通信方式、KV consumer、容错与图模式等判断](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/utils.py#L1799-L1863)，LM head 也不能要求该同步。满足时[非 profiling 步强制草稿，dummy 步也不跳过](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/worker/v2/model_runner.py#L900-L906)，[提案器按全宽执行](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/worker/v2/spec_decode/dspark/speculator.py#L363-L378)，本地 K 仍控制哪些草稿有效。少一次元数据归约可能多做空闲侧计算。比较时一起数 collective、dummy 计算、有效接纳和最慢 rank 耗时。

**一个不能省同步的配置。** [rc2 修复 #28061](https://github.com/vllm-project/vllm-ascend/pull/28061) 中，A3 DeepSeek-V4.1 分离 D 端曾出现空文本。[硬件要求同步、启用 fused MC2 且实际支持 MegaMoE](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/vllm_ascend/utils.py#L1712-L1734) 时，在 dense 草稿快速路径之前就禁止跳过。[A2、A3、A5 参数化测试](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/tests/ut/core/test_utils.py#L850-L895)可查降级后的差异。A5 没有这条特定限制，仍要查其余条件。先校验非空输出和完整完成率，再评估 TPOT。

</details>

<details>
<summary>跨流依赖、观测开销与消掉 CPU 工作后仍无提速的反例</summary>

**“等数据就绪”和“允许覆盖数据”是两条不同的依赖。** [SAGE 流水线剖析](https://workbench.sage.org.ai/#/topics/pipeline-reordering?view=analysis&problem=host-buffer) 给出两类不同生命周期：[ShardQ #66052](https://github.com/vllm-project/vllm/pull/66052) 中，CPU 已开始构造下一步，DMA 却还没读本步的 pinned 索引。只换 GPU 目标照样挂；[回归测试](https://github.com/vllm-project/vllm/blob/12eb1d4eec9288b21f5d6d0ac31ffe84f47d91da/tests/v1/attention/test_shardq.py#L172-L223)延迟拷贝，连续构造两步，再查第一步的索引和区间是否被改写。[DeepEP HT #60735](https://github.com/vllm-project/vllm/pull/60735) 则是另一端：通信完成后专家可以开始读，但读完前另一微批不能拿走同一块显存。`record_stream` 告诉分配器还有哪个流在用它，不能替代等待通信完成的事件。

**观测本身也有成本。** [#23492](https://github.com/vllm-project/vllm-ascend/pull/23492) 用已有主机镜像[向量化长度维护](https://github.com/vllm-project/vllm-ascend/blob/cad15ec6d1850f9085307207f24c7341f5b65253/vllm_ascend/worker/v2/model_runner.py#L1673-L1704)，仍有条件性 D2H 等待，NPU 上的长度仍需按拒绝数修正。[A3 TP16 发布记录](https://github.com/vllm-project/vllm-ascend/blob/cad15ec6d1850f9085307207f24c7341f5b65253/release_notes/fragments/23492.yaml#L3-L12)区分局部 CPU 与端到端。[#25038](https://github.com/vllm-project/vllm-ascend/pull/25038) 为图模式安全移除了序列并行的 padding 指标钩子，先确认插桩不会破坏捕获。[Core #71416](https://github.com/vllm-project/vllm/pull/71416) 按实际捕获的最大范围构造草稿注意力元数据，[SGLang #50272](https://github.com/sgl-project/sglang/pull/50272) 把折叠的 SWA 重放行纳入 DP 形状投票。这两种错误都可能在逻辑 token 数看起来正确时发生。

**消掉两次 CPU 重建，出字就会更快吗？** 北京时间 12 月 30 日合入的 [vLLM #77292](https://github.com/vllm-project/vllm/pull/77292) 在 [Mistral 5 SparseMQA](https://github.com/vllm-project/vllm/blob/ff5779bc5714b5fddee841320838712ca873dfdd/vllm/models/mistral/mistral5/nvidia/sparse_mqa.py#L361-L364) 的 prefill CP 为 1 时，允许[原地更新草稿元数据](https://github.com/vllm-project/vllm/blob/ff5779bc5714b5fddee841320838712ca873dfdd/vllm/models/mistral/mistral5/nvidia/sparse_mqa.py#L393-L400)。作者在单张 GB300 上跑 Mistral-5-Nano-MXFP4、MTP 3、批量 1–64，消除了 eager 回退，捕获融合的多步草稿图占 0.71 GiB。每块输出间隔（chunk ITL）变化在 ±30 μs 内（<0.4%）。作者解释，异步调度已将两次 CPU 重建与 72 层验证重叠。同一 PR 的四卡 ShardQ 单层加速不能算到这张图上。

</details>

<a name="沿时间线定位等待"></a>

### Source lab: follow a batch, not just the token budget

**先把调度步与返回步配起来。** 固定版 [`_update_after_schedule`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L1616-L1642) 先推进 `num_computed_tokens` 和 `num_in_flight_tokens`，[`AsyncScheduler`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/async_scheduler.py#L25-L57) 再给非中间分块的请求预留输出占位与后续草稿。[批队列优先填充，取旧批结果时携带原 `SchedulerOutput`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/core.py#L748-L786)。[`update_from_output`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L2077-L2128) 用 `req_id_to_index` 找到返回行、扣减在途数，正常请求按拒绝数回退进度。一个新排入的 batch 和这一轮返回给用户的 token 可能属于不同请求。

**跟一条被抢占的请求。** 固定版[异步抢占用例](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/tests/v1/core/test_scheduler.py#L1448-L1504)中有 10 个可用块，每块 16 token，A、B 各预填 80。A 先返回，下一行要第 11 块，B 在结果返回前被抢占。[B 的进度与输出占位清零](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L1589-L1614)，在途份额记为 stale。B 的旧批返回 ID 42，仍追加一次，不能再扣已清零的占位。检查 `num_stale_output_tokens` 归零后才能重入。

**分开量客户端和引擎。** 客户端把计划到达至完成拆成发包滞后、发送到首个有效输出、首个输出到结束。引擎内另量 QUEUED 到首次 SCHEDULED、首调度到首个 Core 输出、首末 Core 输出间隔。后两段都可能含抢占。先找出端到端最慢的一组请求，再看这些请求的分段，不能把各段 P99 相加。

<details>
<summary>异步占位、拒绝回退与取消 · 哪些结果仍能交付</summary>

- **普通抢占。** [先推进](https://github.com/vllm-project/vllm/blob/5cff9138becafbcb3435f7564c321d082dfc37bf/vllm/v1/core/sched/scheduler.py#L2004-L2024)、[后回退](https://github.com/vllm-project/vllm/blob/5cff9138becafbcb3435f7564c321d082dfc37bf/vllm/v1/core/sched/scheduler.py#L2646-L2680)之间若被抢占，[普通抢占](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L1589-L1614)释放块、重置计算进度。[迟到结果](https://github.com/vllm-project/vllm/blob/5cff9138becafbcb3435f7564c321d082dfc37bf/vllm/v1/core/sched/scheduler.py#L1956-L2002)仍可交付，不能再冲减重置后的计数。[应交付的在途输出收齐前](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L934-L939)，[暂不重入](https://github.com/vllm-project/vllm/blob/51df69b7fac723e24ddfa5a67bd6f6f33bbe5ec7/vllm/v1/core/sched/scheduler.py#L1178-L1188)，防止同一位置被采样两次。
- **丢弃或中止。** [主动重置运行请求的前缀缓存](https://github.com/vllm-project/vllm/blob/51df69b7fac723e24ddfa5a67bd6f6f33bbe5ec7/vllm/v1/core/sched/scheduler.py#L3722-L3735)和[要求 KV 交付的特定分支](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L833-L841)标记丢弃旧输出。客户端中止时，[先处理 abort 再结算](https://github.com/vllm-project/vllm/blob/51df69b7fac723e24ddfa5a67bd6f6f33bbe5ec7/vllm/v1/engine/core.py#L855-L873)，[已结束或不存在的请求被跳过](https://github.com/vllm-project/vllm/blob/51df69b7fac723e24ddfa5a67bd6f6f33bbe5ec7/vllm/v1/core/sched/scheduler.py#L2650-L2678)。即使设备完成了工作也未必交付。对仍存活的请求，[DELTA 的发送间隔](https://github.com/vllm-project/vllm/blob/51df69b7fac723e24ddfa5a67bd6f6f33bbe5ec7/vllm/v1/engine/output_processor.py#L389-L427)还可能让首 token 先发、中间合并、结束时刷出。
- **完成与释放。** [SGLang #51952](https://github.com/sgl-project/sglang/pull/51952) 把最终输出发布与状态释放分开，辅助消费者路径可以先释放。量用户完成时间之外，也要量下一请求真正取得空槽与 KV 块的时刻。

固定版[异步 KV 加载](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L1320-L1369)已写 `num_computed_tokens`，状态却可能还是 `WAITING_FOR_REMOTE_KVS`。必须等加载结果。对普通自回归步，若预留 1 个采样位置与 2 个草稿，返回 2 个 ID 且未触发停止，先[回退一个被拒草稿](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L2105-L2128)，再[冲销两个实际输出](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/async_scheduler.py#L59-L76)，本步占位净增为 0。

Core 主线另有[在途采样步数](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/core/sched/async_scheduler.py#L29-L55) `num_output_placeholder_steps`。[接近生成上限](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/core/sched/scheduler.py#L594-L606)时按全拒绝下至少会出的 token 估计。[非迟到步结算](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/core/sched/scheduler.py#L2836-L2844)和[抢占清零](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/core/sched/scheduler.py#L2125-L2144)都要对齐。

</details>

<details>
<summary>按请求和步号采集指标 · 直方图、日志与主机计时</summary>

| 观察点 | 如何采集 | 怎样解释 |
|---|---|---|
| 到达与拒绝 | 每个逻辑请求关联 Program、轮次、尝试、外部与内部 ID。记录计划到达、实际发送、网关放行、成功或错误、重试和终止时间。对照固定版 [`vllm:admission_rejections`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/metrics/loggers.py#L847-L859) 的 reason 和[按原因划分的等待数](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/metrics/loggers.py#L525-L558)。 | `capacity` 与暂时受 LoRA、KV 交接等阻塞的 `deferred` 分开计。统计从相同到达流开始的端到端等待，重试不当成新成功。 |
| 排队、执行与回包 | 固定版[前端是墙钟，EngineCore 事件用单调钟](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/metrics/stats.py#L263-L275)。按请求关联 [QUEUED、首次 SCHEDULED、PREEMPTED](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/metrics/stats.py#L556-L579)，记录各阶段自身时钟的差值。 | [普通请求的排队区间](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/metrics/stats.py#L590-L612)到首次调度为止。之后的抢占会计入 prefill 或 decode。`TPOT = (末次输出时刻 − 首次输出时刻) / (生成 token 数 − 1)`，单 token 时实现填零，统计中单列。不要跨进程直接相减不同钟源，或相减两个 P99。 |
| 执行形状 | 按 engine、rank、步号记录 `num_scheduled_tokens` 分布、上下文长度、命中与新增块、草稿占位、[DP 协调后的 `batch_desc.cg_mode`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/model_runner.py#L1783-L1803)、填充行和真实 replay。固定版 FULL 且无自适应验证管理器时，[构造 query 边界](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/model_runner.py#L988-L1008)会[按统一长度补请求，或给混批追加一条 dummy](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/model_runner.py#L1509-L1546)。 | 按稳态目标模型执行步报 FULL、PIECEWISE、NONE 分派占比及实有 replay，分开报草稿、dummy、预热和[零 token 的 connector 路径](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/model_runner.py#L1743-L1748)。同时看[抢占计数](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/metrics/loggers.py#L737-L744)、最慢 rank 和设备上暴露的空档。 |
| 输出节奏 | [统计逻辑](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/metrics/stats.py#L514-L553)按新 ID 数累加生成量，ITL 样本按相邻 Core 输出时间戳产生。用[原生 TTFT、ITL、TPOT、队列直方图](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/metrics/loggers.py#L930-L975)定位变化，再回到逐请求记录。 | [DELTA 可积攒后再发](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/output_processor.py#L324-L345)。分别保存采样、接纳、实际发出 ID 数和客户端首个有效内容、各事件的 token 数与最大间隔。SSE 心跳、空首包和批量返回都不能当作一次模型解码。 |

**打开迭代日志后，`elapsed_ms` 能跨版本直接比较吗？** 固定版打开 [`--enable-logging-iteration-details`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/engine/arg_utils.py#L1683-L1686) 并保留统计，[日志](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/metrics/loggers.py#L185-L214)给出 context/generation 的请求与 token 数、dummy 标记和 KV 使用率。[耗时取主机单调钟](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/core.py#L578-L623)。在[批队列路径](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/core.py#L767-L784)，计时从取出旧批、等待结果附近开始，已重叠的执行时间可能不会出现。

当前 Core [`gpu_iteration_timing`](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/config/vllm.py#L678-L699) 要求 CUDA、单 API 进程、生成模型、匹配的 executor 和多进程等条件。[未计时记录](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/engine/core.py#L628-L672)的 [`elapsed_ms` 可为空](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/metrics/stats.py#L199-L213)，[日志会略去耗时](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/metrics/loggers.py#L204-L219)。[自定义 stat logger](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/config/observability.py#L104-L123) 还能读 `scheduled_workload` 与 `queued_workload`，多 API 进程时单个进程只见部分步。Ascend 要另对齐 NPU 时间线。计时缺失不表示执行耗时为零。

**已有快照怎么复核？** 在 [vLLM 5cff913](https://github.com/vllm-project/vllm/tree/5cff9138becafbcb3435f7564c321d082dfc37bf) 中按[单步循环](https://github.com/vllm-project/vllm/blob/5cff9138becafbcb3435f7564c321d082dfc37bf/vllm/v1/engine/core.py#L715-L744)和[批队列](https://github.com/vllm-project/vllm/blob/5cff9138becafbcb3435f7564c321d082dfc37bf/vllm/v1/engine/core.py#L777-L846)找到同一批，从[运行队列](https://github.com/vllm-project/vllm/blob/5cff9138becafbcb3435f7564c321d082dfc37bf/vllm/v1/core/sched/scheduler.py#L817-L925)追到[缺块或延后释放](https://github.com/vllm-project/vllm/blob/5cff9138becafbcb3435f7564c321d082dfc37bf/vllm/v1/core/sched/scheduler.py#L927-L958)，再比[分派前形状](https://github.com/vllm-project/vllm/blob/5cff9138becafbcb3435f7564c321d082dfc37bf/vllm/v1/worker/gpu/model_runner.py#L1910-L1974)、[重放与回退](https://github.com/vllm-project/vllm/blob/5cff9138becafbcb3435f7564c321d082dfc37bf/vllm/v1/worker/gpu/model_runner.py#L2175-L2207)及[末段 prefill 能否匹配 decode 图](https://github.com/vllm-project/vllm/blob/5cff9138becafbcb3435f7564c321d082dfc37bf/vllm/v1/worker/gpu/model_runner.py#L1432-L1486)。旧主线 [MRv2 分派](https://github.com/vllm-project/vllm/blob/cc5391ef5811f1f7efe7629a073b7f995bc43739/vllm/v1/worker/gpu/cudagraph_utils.py#L554-L631)、[`torch.npu.graph` 捕获](https://github.com/vllm-project/vllm-ascend/blob/8c990b602b257a02f7e0c338619d615f44c12601/vllm_ascend/compilation/acl_graph.py#L161-L237)也保留作版本对照。零模型 token 步仍可能做 connector 工作，冷启动的单 token 提示和带历史的最后一行要分组。

</details>

<details>
<summary>反例 · 加深在途队列与减少回传线程开销</summary>

**设备步变快，为什么反而更值得加深队列？** [SAGE 在途深度案例](https://workbench.sage.org.ai/#/topics/pipeline-reordering?view=analysis&problem=host-device)对应的 [vLLM #64145](https://github.com/vllm-project/vllm/pull/64145) 的 MRv2 异步路径把[在途批上限](https://github.com/vllm-project/vllm/blob/949de0581ae886c12dfc9b10910f4123b60847d5/vllm/config/vllm.py#L647-L654)设为 `PP + depth − 1`，不是加大单批。作者双 GB300 托盘、TP8、DeepSeek-V4.1-Flash 单请求 DSpark 7，depth 2→6 时，特化路径为 885→1,359 tok/s，常规草稿路径仅 899→942。先看设备是否在等下一轮输入；设备步已经盖住主机往返时，排得更深也难再省时。[合入代码](https://github.com/vllm-project/vllm/blob/949de0581ae886c12dfc9b10910f4123b60847d5/vllm/v1/engine/core.py#L851-L864)还要等同一请求的在途结果返回再做延迟采样；[临近输出上限](https://github.com/vllm-project/vllm/blob/949de0581ae886c12dfc9b10910f4123b60847d5/vllm/v1/core/sched/scheduler.py#L541-L558)按全拒绝时仍会产出的 token 算，不能把草稿占位都当作输出。

**Mooncake 读请求积压，先看网络还是提交线程？** 北京时间 12 月 30 日合入的 [M* #1788](https://github.com/mstar-project/mstar/pull/1788) 让 [异步读取器直接向线程池提交任务](https://github.com/mstar-project/mstar/blob/eac63ab1c4be2dab3caf4bd3be4c1c5c5f4df78d/mstar/communication/tensors.py#L397-L408)，省去每次遍历全部在途读取。作者用 4 张 H200 跑 GLM-5.3-Flash，经 TCP 逐 token 传回张量，每次启动测 256 个请求，每个请求定长输出 256 token。64 路对话下，仅计成功回复的输出吞吐从三次启动的 471、655、771 tok/s 变为 2,592、2,601 tok/s，失败从 57/768 降至 0/512。16 路时无提升。瓶颈在回复回传，不能从这组服务吞吐估算 P/D 的 KV 带宽。

</details>

<details>
<summary>怎样验收达标吞吐 · 分块、分离与迁移的对照条件</summary>

**以相同到达流验收。** 对每次逻辑请求同时检查成功、输出正确性和既定 TTFT/TPOT 时限。报告达标请求数除以观测秒数，另报达标数占所有计划到达请求的比例、拒绝率、取消率、窗口结束未完成数与排空时间。多轮业务再按整条任务统计完成时间和工具等待。固定输出序列有助于控制计算量，独立做自由生成核查，避免把回放当质量验证。

| 要排除的混淆 | 对照设计 |
|---|---|
| 分块和混批同时改变 | [Sarathi-Serve](https://www.usenix.org/system/files/osdi24-agrawal.pdf) 表 4 分别切换混批和分块，TTFT、TBT 有取舍。基线用当前混部与分块，保留论文原版 vLLM 环境。 |
| 阶段分离和设备布局同时改变 | [DistServe](https://www.usenix.org/system/files/osdi24-zhong-yinmin.pdf) 图 10 是阶段匹配、机内 NVLink 交接，图 11 的放置消融为模拟。固定设备总量与拓扑，比联合达标吞吐。 |
| 队列策略与状态搬运同时改变 | [FastServe](https://www.usenix.org/system/files/nsdi26-wu-bingyang.pdf) 图 14 与同引擎 FCFS 比时还移除了主动 KV 管理，纵轴是按长度归一的 E2E。图 16 单看队列，图 17 看压力下的主动换出。[Llumnix](https://www.usenix.org/system/files/osdi24-sun-biao.pdf) 图 10 分开量迁移停顿和运行中 decode 开销，先查接收方是否空闲、状态能否恢复及切换是否安全。 |

</details>

<details>
<summary>英文对照 · 从特定提交追踪执行批次、取消与回退</summary>

At [vLLM 5cff913](https://github.com/vllm-project/vllm/tree/5cff9138becafbcb3435f7564c321d082dfc37bf), start with [EngineCore schedule / executor / output](https://github.com/vllm-project/vllm/blob/5cff9138becafbcb3435f7564c321d082dfc37bf/vllm/v1/engine/core.py#L715-L744) and compare [queued execution](https://github.com/vllm-project/vllm/blob/5cff9138becafbcb3435f7564c321d082dfc37bf/vllm/v1/engine/core.py#L777-L846). The scheduler scans [RUNNING first](https://github.com/vllm-project/vllm/blob/5cff9138becafbcb3435f7564c321d082dfc37bf/vllm/v1/core/sched/scheduler.py#L817-L925), which can include an in-progress chunked prefill; this is not a globally strict decode-first order. Token and input budgets are not sufficient if [KV allocation or a deferred free](https://github.com/vllm-project/vllm/blob/5cff9138becafbcb3435f7564c321d082dfc37bf/vllm/v1/core/sched/scheduler.py#L927-L958) blocks the step.

- **Logical work vs device shape:** [Worker dispatch](https://github.com/vllm-project/vllm/blob/5cff9138becafbcb3435f7564c321d082dfc37bf/vllm/v1/worker/gpu/model_runner.py#L1910-L1974) distinguishes eligibility, actual query rows, DP synchronization and graph coverage; [replay / eager branches](https://github.com/vllm-project/vllm/blob/5cff9138becafbcb3435f7564c321d082dfc37bf/vllm/v1/worker/gpu/model_runner.py#L2175-L2207) use the physical shape. Measure capture mode, padded rows and slowest rank. A zero-model-token step can still do connector work. In this GPU snapshot, [a prefill row can qualify for a decode graph](https://github.com/vllm-project/vllm/blob/5cff9138becafbcb3435f7564c321d082dfc37bf/vllm/v1/worker/gpu/model_runner.py#L1432-L1486) when PCP is off and each prefilling request adds one non-draft token over existing context. A one-token cold prompt fails that check.
- **Optimistic vs committed:** [Schedule advances counts](https://github.com/vllm-project/vllm/blob/5cff9138becafbcb3435f7564c321d082dfc37bf/vllm/v1/core/sched/scheduler.py#L2004-L2024) before execution completes, while [rejections roll them back](https://github.com/vllm-project/vllm/blob/5cff9138becafbcb3435f7564c321d082dfc37bf/vllm/v1/core/sched/scheduler.py#L2646-L2680). [Stale outputs after preemption](https://github.com/vllm-project/vllm/blob/5cff9138becafbcb3435f7564c321d082dfc37bf/vllm/v1/core/sched/scheduler.py#L1956-L2002) have separate bookkeeping and can be delivered in ordinary preemption without mutating the reset counters. [Ordinary preemption blocks re-admission](https://github.com/vllm-project/vllm/blob/51df69b7fac723e24ddfa5a67bd6f6f33bbe5ec7/vllm/v1/core/sched/scheduler.py#L1178-L1188) until deliverable old output drains, so the same position is not sampled twice. An explicit [prefix-cache reset of running requests](https://github.com/vllm-project/vllm/blob/51df69b7fac723e24ddfa5a67bd6f6f33bbe5ec7/vllm/v1/core/sched/scheduler.py#L3722-L3735) instead marks old output to be dropped. An abort is different from deliverable stale output: [EngineCore drains aborts before settling the returned batch](https://github.com/vllm-project/vllm/blob/51df69b7fac723e24ddfa5a67bd6f6f33bbe5ec7/vllm/v1/engine/core.py#L855-L873); the [scheduler skips finished/missing requests](https://github.com/vllm-project/vllm/blob/51df69b7fac723e24ddfa5a67bd6f6f33bbe5ec7/vllm/v1/core/sched/scheduler.py#L2650-L2678) even if device work completed. For a surviving request the [DELTA output interval](https://github.com/vllm-project/vllm/blob/51df69b7fac723e24ddfa5a67bd6f6f33bbe5ec7/vllm/v1/engine/output_processor.py#L389-L427) can send the first token, accumulate several, and flush on finish. Count proposed slots, accepted IDs, emitted IDs and client chunk times separately: two requests with identical model-token times can have different stream gaps.
- **Ascend version boundary:** in [snapshot `00e8ae8`](https://github.com/vllm-project/vllm-ascend/blob/00e8ae870d83364c464ec18fcf588a8a510d5216/vllm_ascend/worker/worker.py#L706-L721), the regular worker constructs V2 directly unless it is encoder-only. Its [FULL replay](https://github.com/vllm-project/vllm-ascend/blob/00e8ae870d83364c464ec18fcf588a8a510d5216/vllm_ascend/worker/v2/aclgraph_utils.py#L152-L204) still splits by backend. Do not use this worker to infer the [fixed release’s V1 fallback](platform.md#固定平台实验).

| Pressure to reproduce | Pairwise reading and control |
|---|---|
| Mixed-step stalls | [Sarathi-Serve](https://www.usenix.org/system/files/osdi24-agrawal.pdf) Table 4 separately toggles hybrid batching and chunking, with mixed TTFT and TBT trade-offs. Use current colocated chunking as a strong baseline rather than the paper's historical default vLLM. |
| Local interference vs deployment layout | [DistServe](https://www.usenix.org/system/files/osdi24-zhong-yinmin.pdf) Fig.10 reports intra-node NVLink handoff with matched stages; Fig.11 placement ablation is simulated. Compare equal device budgets, topology and joint TTFT/TPOT goodput. |
| Queue sorting vs moving active requests | [FastServe](https://www.usenix.org/system/files/nsdi26-wu-bingyang.pdf) Fig.14 compares same-engine FCFS but also removes proactive KV management; Fig.16 isolates queue policy and Fig.17 tests proactive swapping under pressure. The Fig.14 axis is length-normalized E2E latency, not decode TPOT. [Llumnix](https://www.usenix.org/system/files/osdi24-sun-biao.pdf) Fig.10 separately measures migration stall and running decode overhead. An idle target, restorable state and a safe switchover cannot be assumed. |

**Main delta after this trace.** Ascend [#23492](https://github.com/vllm-project/vllm-ascend/pull/23492) [vectorizes CPU length bookkeeping](https://github.com/vllm-project/vllm-ascend/blob/cad15ec6d1850f9085307207f24c7341f5b65253/vllm_ascend/worker/v2/model_runner.py#L1673-L1704) over existing mirrors; it does not remove the conditional D2H wait or change rejection-corrected NPU state. The [A3 TP16 release-note experiment](https://github.com/vllm-project/vllm-ascend/blob/cad15ec6d1850f9085307207f24c7341f5b65253/release_notes/fragments/23492.yaml#L3-L12) separates isolated CPU work from end-to-end throughput. [#25038](https://github.com/vllm-project/vllm-ascend/pull/25038) removes the sequence-parallel padding metric hook for graph-mode safety; choose supported capture-safe instrumentation rather than assuming this metric remains available.

**December 9 source audit.** [Ascend #22718](https://github.com/vllm-project/vllm-ascend/pull/22718) fixes the priority cursor: a skipped request can still be removed as a victim before the cursor, so the next runnable row must not be skipped. [Core #71416](https://github.com/vllm-project/vllm/pull/71416) builds draft attention metadata for the actual captured maximum extent, not just logical token budget. [SGLang #50272](https://github.com/sgl-project/sglang/pull/50272) includes folded SWA replay rows in the DP agreement on execution shape. [SGLang #51952](https://github.com/sgl-project/sglang/pull/51952) also distinguishes final output publication and state release; the auxiliary-consumer path can release first.

</details>

## 工具返回后，谁还占着资源

**先分清两个生命周期。** 引擎的可恢复输入流沿同一内部请求推进。Agent 调完工具再发独立 HTTP 请求时，连续性要靠外部控制器的 Program 标识、逻辑席位和实际缓存。相同的会话名本身不能证明引擎留了槽。

<details>
<summary>可恢复输入的槽位与长度 · WAITING_FOR_STREAMING_REQ</summary>

- **引擎会话。** 固定版[可恢复流式输入](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/async_llm.py#L620-L646)结束一段时，[扣掉未落实的输出占位，丢弃迟到输出](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L2465-L2491)。未收到下一段就进 `WAITING_FOR_STREAMING_REQ`，不在 RUNNING 内，仍占准入槽，[未完成数](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L2803-L2811)却扣掉它。若 [`max_num_active_seqs`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/config/scheduler.py#L69-L77) 限为 2，已有一条运行、一条等输入，第三条不能进。该参数只降低准入上限，runner 容量仍看 `max_num_seqs`。看[下一段到达](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L2616-L2634)时[会话转回 WAITING](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L1678-L1691) 的时刻。

**流式续轮的 prompt 究竟有多长？** [vLLM v0.36.0 前端](https://github.com/vllm-project/vllm/blob/v0.36.0/vllm/v1/engine/output_processor.py#L261-L278) 只拼接输入块。主线先以 [#76094](https://github.com/vllm-project/vllm/pull/76094) 对齐[调度器](https://github.com/vllm-project/vllm/blob/2e184bc6c5bca84873a085a4589e3e447a5512a6/vllm/v1/core/sched/scheduler.py#L2179-L2211)，把上轮除最后一次采样外的输出 ID 纳入新 prompt，再以 [#68603](https://github.com/vllm-project/vllm/pull/68603) 处理超长更新。收到空的 `LENGTH` 时，[前端回滚](https://github.com/vllm-project/vllm/blob/2e184bc6c5bca84873a085a4589e3e447a5512a6/vllm/v1/engine/output_processor.py#L264-L301)输入和输出游标。对照[相同的三块输入](https://github.com/vllm-project/vllm/blob/2e184bc6c5bca84873a085a4589e3e447a5512a6/tests/v1/engine/test_output_processor.py#L1854-L1903)，中间块正常时末轮有 8 个 prompt token，被丢弃时只有 5 个。排查 `--max-num-queued-tokens` 拒绝时，先对齐已接受的块与排队计数。

</details>

### vLLM-Router 的 Program 准入与续轮

**让 A 调工具，B 争同一个席位。** 在混部、单可用目标、只有一个 Program 席位时，A 首轮声明还会回来。输出流结束后 A 进入 Acting，再发 B。让工具分别在有效 TTL 前后返回，固定两轮输入 ID 和生成预算。[v0.2.0 的过期处理](https://github.com/vllm-project/router/blob/v0.2.0/src/admission/scheduler_lifecycle.rs#L649-L682)仅暂停 Active、Acting、零在途且已到期的 Program。

在过期处理之前，先看 B 是否仍在网关。确认已暂停再让 A 返回，检查 B 是否已获席、A 是否重新排队。即使 A 回原 rank 也要查实际命中，暂停没有发出引擎 KV 驱逐指令。若容量校验未通过，提前返回也可能等待。见[单变量复验](platform.md#会话与程序准入)。

<details>
<summary>触发字段、gRPC 选址、绑定提交与 HTTP 远端故障</summary>

**工具返回时，是沿用席位还是重新排队？** [vLLM-Router v0.1.18.1](https://github.com/vllm-project/router/blob/v0.1.18.1/docs/program_scheduling/program-scheduling.md#L3-L14) 已有 Program 调度。启用 `--enable-program-scheduling` 后，默认只处理带 `vllm_xargs.agentic_context` 的请求，其余走普通请求路由。[12 月 28 日合入的 #797](https://github.com/vllm-project/router/pull/797) 在 [gRPC 的 `--policy kv_aware` 路径](https://github.com/vllm-project/router/blob/4800e05601aeccc9dfede92b63def7d19ec3dfb5/docs/program_scheduling/program-scheduling.md#L77-L97)上另设 `capacity_first_binding=true` 和 `binding_strategy=kv_aware`。先找有余量的 rank，再按可复用前缀和负载选址。两个 Program 同时看中最后一个席位时，[提交绑定](https://github.com/vllm-project/router/blob/4800e05601aeccc9dfede92b63def7d19ec3dfb5/src/admission/capacity.rs#L117-L153)还要重查队首、拓扑版本和容量，过期选择不占位。

[Router v0.2.0 发布说明](https://github.com/vllm-project/router/releases/tag/v0.2.0)已收录 #797、#814、#838。通过 `--program-scheduling-config-json` 把 [`program_scheduling_enable_key` 改为 `auto`](https://github.com/vllm-project/router/blob/0cc6a5f6ae0f6f787a87cc97cc4f23e1b7be3fa8/docs/program_scheduling/program-scheduling.md#L3-L14) 后，`x-session-id` 等也能触发，标准对象仍优先。[gRPC 绑定](https://github.com/vllm-project/router/blob/0cc6a5f6ae0f6f787a87cc97cc4f23e1b7be3fa8/docs/program_scheduling/program-scheduling.md#L77-L102)要求容量优先和 KV 感知策略成对设置。有可复用前缀时按“已有剩余 prefill + 新增 prefill”乘以纳入后的活跃数打分。都不能复用时，先比活跃数，再比剩余 prefill。活跃数取网关在途数和 worker 最新有效运行数的较大者。[只读候选到提交之间](https://github.com/vllm-project/router/blob/0cc6a5f6ae0f6f787a87cc97cc4f23e1b7be3fa8/src/admission/capacity.rs#L117-L156)可能因并发而失去名额。先查 `/scheduling/diagnostics` 中的 rank 数与观测新鲜度，再按 Program 关联选址、提交、首 token、完成、工具等待和恢复。

- 合部署下，工具等待期间仍占逻辑席位。[TTL 到期](https://github.com/vllm-project/router/blob/4800e05601aeccc9dfede92b63def7d19ec3dfb5/src/admission/scheduler_lifecycle.rs#L649-L681)只暂停没有在途请求的 Acting Program，不驱逐引擎的 KV。提前返回也可能因新上下文装不下而[交还空闲席位，在原绑定上排队](https://github.com/vllm-project/router/blob/4800e05601aeccc9dfede92b63def7d19ec3dfb5/docs/program_scheduling/program-scheduling.md#L326-L334)。若用 `binding_only` 做亲和性对照，须[同时换回旧绑定策略](https://github.com/vllm-project/router/blob/4800e05601aeccc9dfede92b63def7d19ec3dfb5/src/config/validation.rs#L155-L171)，不能据此单独归因 TTL。
- [静态 gRPC P/D](https://github.com/vllm-project/router/blob/4800e05601aeccc9dfede92b63def7d19ec3dfb5/docs/program_scheduling/pd-program-scheduling.md#L70-L118) 要求 NIXL pull，保留可用的 D 绑定，每轮重选 P。另看 **HTTP warm remote** 在主线 [#814](https://github.com/vllm-project/router/pull/814) 的修复。仅在 D 上做 LocalAppend 不等 P。若一开始就要远程执行，或本地拒绝后转远程，[申请 P 许可前](https://github.com/vllm-project/router/blob/50e12f79b79fa37aa160adf60fd08efa96ad2c2f/src/routers/http/pd_warm_remote/turn.rs#L284-L308)先查可用性，拿到后复查。P 已不可用时[返回 503](https://github.com/vllm-project/router/blob/50e12f79b79fa37aa160adf60fd08efa96ad2c2f/docs/program_scheduling/pd-program-scheduling.md#L208-L221)，避免占着 D 等待，退到 cold 路径仍可能排队。

</details>

<details>
<summary>分块进行中 · 剩余计算、驻留量与预留容量</summary>

**分块初期，Router 应相信 2,000 还是 8,010？** 在混部的 [#838](https://github.com/vllm-project/router/pull/838) 中，前者是瞬时驻留估计，后者是仍然有效的承诺。[`binding_reservation_fits`](https://github.com/vllm-project/router/blob/0cc6a5f6ae0f6f787a87cc97cc4f23e1b7be3fa8/src/admission/scheduler_admission.rs#L896-L915) 仅对容量优先、非 P/D 且设置 token 容量的路径加这道检查。预留下界加新增需求不能超过容量乘低水位比例。实际使用量单独检查，避免把同一请求算两遍。

| [测试容量 10,000、解码缓冲 10](https://github.com/vllm-project/router/blob/0cc6a5f6ae0f6f787a87cc97cc4f23e1b7be3fa8/src/admission/capacity/tests.rs#L108-L119)，已有请求预留 8,010 | 决策及反例 |
|---|---|
| 实际驻留约 2,000，下一条需 3,010 | [该 rank 不能接](https://github.com/vllm-project/router/blob/0cc6a5f6ae0f6f787a87cc97cc4f23e1b7be3fa8/src/admission/capacity/tests.rs#L879-L920)。另有空 rank 时只留下另一个候选，旧选择在提交时也会失败。当前请求完成、预留释放后再评估。 |
| 新增 1,990，实际使用率 20% 或 90% | [两者都恰好够预留，只有 20% 一组被放行](https://github.com/vllm-project/router/blob/0cc6a5f6ae0f6f787a87cc97cc4f23e1b7be3fa8/src/admission/capacity/tests.rs#L923-L958)。较高的实测占用仍能阻止准入。打分用的使用量并未改写为预留量。 |
| 同一 Program 带新输入返回 | [保留原上下文与本轮 prompt 中较大的一项](https://github.com/vllm-project/router/blob/0cc6a5f6ae0f6f787a87cc97cc4f23e1b7be3fa8/docs/program_scheduling/program-scheduling.md#L332-L340)，只对增长部分重检。[已让出席位的返回请求](https://github.com/vllm-project/router/blob/0cc6a5f6ae0f6f787a87cc97cc4f23e1b7be3fa8/src/admission/capacity/tests.rs#L845-L876)同样要等在途预留释放。 |

**做了一半的 prefill 还有多少工作？** 同一次分块可使剩余计算减少，物理驻留上升，逻辑预留不变。不要让三个数共用一个字段。

1. [Core 主线 `--enable-prefill-progress`](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/docs/configuration/optimization.md#L132-L135) 默认关闭。[Router v0.2.0 的混部说明](https://github.com/vllm-project/router/blob/0cc6a5f6ae0f6f787a87cc97cc4f23e1b7be3fa8/docs/load_balancing/kv_aware.md#L44-L52)要求 Rust 前端与 gRPC，预期最低 Core 版本写的是 `0.37.0`。上线前须确认 Core 构建实际支持该协议。没有报告时 Router 保留初估。Python OpenAI 服务的[排队 token 统计](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/engine/output_processor.py#L661-L670)仍取完整 prompt 长度，[纯进度消息也不结束 prefill](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/engine/output_processor.py#L869-L894)。
2. [#68044](https://github.com/vllm-project/vllm/pull/68044) 和 [#76695](https://github.com/vllm-project/vllm/pull/76695) 之后，[`take_prefill_progress`](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/request.py#L440-L452) 先从乐观进度扣除在途行。尚有剩余时，初次、剩余量回升或相对上次至少推进全长的 1/32 才报告。[无新输出、非迟到、尚未产出 token](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/core/sched/scheduler.py#L3054-L3066) 时可发独立消息。[640-token 提示每步做 16](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/tests/v1/core/test_scheduler.py#L2401-L2439)，前五步依次报 `624、无、592、无、560`。抢占后可再报 624，迟到的首 token 不能附带重排后的剩余量。
3. [`PrefillProgress`](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/rust/proto/inference.proto#L261-L274) → [`progress_only`](https://github.com/vllm-project/router/blob/0cc6a5f6ae0f6f787a87cc97cc4f23e1b7be3fa8/src/backend/grpc.rs#L1034-L1045) → [`apply_prefill_progress`](https://github.com/vllm-project/router/blob/0cc6a5f6ae0f6f787a87cc97cc4f23e1b7be3fa8/src/policies/kv_aware.rs#L675-L705)。[Rust 测试](https://github.com/vllm-project/router/blob/0cc6a5f6ae0f6f787a87cc97cc4f23e1b7be3fa8/src/policies/kv_aware.rs#L5693-L5715)让同 worker 另一条始终占 7，本请求从 100 改报 30，合计 37。转 decode 后余 7，若再报 80 则变 87，释放后迟到的 300 被忽略。检查每次增减的归属，元数据消息不能充当首 token。

</details>

### Ascend 的续轮能否留在 D 端

**在 D 上没找到可用前缀，谁重做 prefill？** Router 的 NIXL 绕行可能让 D 全量重算。Ascend 示例代理区分尚未出字的回退与已经出字的错误。对一次续轮记初始路由、最终路由、回退原因和命中统计来源。

<details>
<summary>两条不同的 D 端路径 · 严格命中门槛、停止原因和实测代价</summary>

**一个容易混淆的 P/D 分支。** Router [#766](https://github.com/vllm-project/router/pull/766) 的 [NIXL pull prefill bypass](https://github.com/vllm-project/router/blob/0cc6a5f6ae0f6f787a87cc97cc4f23e1b7be3fa8/docs/load_balancing/kv_aware.md#L200-L220) 默认关闭。`--decode-policy kv_aware` 下，单文本 `n=1`、选定的 D 空闲、前缀已验证且估计未命中数严格小于默认 2048，才有机会绕过 P。[`busy_prefill` 缺 P 预算](https://github.com/vllm-project/router/blob/0cc6a5f6ae0f6f787a87cc97cc4f23e1b7be3fa8/src/routers/http/vllm_pd_router/prefill_bypass.rs#L475-L544)会恢复 P→D，组合策略还能尝试短后缀。[比例边界用严格不等号](https://github.com/vllm-project/router/blob/0cc6a5f6ae0f6f787a87cc97cc4f23e1b7be3fa8/src/routers/http/vllm_pd_router/prefill_bypass.rs#L754-L764)。直发后若 D 上的块被驱逐，D 可能全量重算，不再经 P 重试。这和上面的 HTTP warm remote 是两套判定。

**先看未命中之后谁负责重算。** 上面的 Router 绕行策略与 Ascend [#19884](https://github.com/vllm-project/vllm-ascend/pull/19884) 的独立示例代理有不同的回退约定。后者已在[插件 v0.35.0rc2](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/docs/source/user_guide/feature_guide/decoder_append_prefill.md#L40-L51)，官方端到端验证写明 Atlas A3，目标为 PP1。下面沿这个标签走一轮，[主线的路由入口](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/examples/disaggregated_prefill_v1/decoder_append_prefill_proxy_server.py#L1297-L1336)和[本地命中判定](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/core/decoder_append_prefill_scheduler.py#L66-L85)可并排核对。

1. **绑定。** 在[代理开 `--enable-decoder-append-prefill`](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/docs/source/user_guide/feature_guide/decoder_append_prefill.md#L185-L201)，各 D 端在 `--additional-config` 中设 `scheduler_config.decoder_append_prefill_enable=true`，须是 `kv_consumer` 且启用前缀缓存。[主线校验](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/platform.py#L1548-L1599)还排除同一 D 端的 DyntraLB、ShortRequestFirst 和 batch-job。每轮送完整历史和稳定的 `X-Session-ID`。[首轮经 P/D 绑定 D 与 DP rank](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/docs/source/user_guide/feature_guide/decoder_append_prefill.md#L24-L27)，TTL 内单提示、`n=1` 的续轮才尝试[直发并标记 `require_decoder_cache_hit=1`](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/examples/disaggregated_prefill_v1/decoder_append_prefill_proxy_server.py#L1483-L1510)。同会话并发会[返回 409](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/examples/disaggregated_prefill_v1/decoder_append_prefill_proxy_server.py#L1624-L1657)。绑定不预留 KV。
2. **重查。** [`_handle_blocked_waiting_request`](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/vllm_ascend/core/decoder_append_prefill_scheduler.py#L160-L198) 先等在途旧输出和 LoRA 槽，再按[本地可恢复的共同边界](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/vllm_ascend/core/decoder_append_prefill_scheduler.py#L66-L85)查块。新请求的 `local_hits` 必须**严格大于**重建滑窗需要的 `prefix_replay_tokens`。[32-token 测试](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/tests/ut/core/test_decoder_append_prefill_scheduler.py#L278-L334)中，命中 16、无重放可只排 16 行。命中和重放均为 16 时连槽都不分配。远端命中不能补救，分配失败后下次要重查。[同一被抢占请求的恢复](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/vllm_ascend/core/decoder_append_prefill_scheduler.py#L211-L244)另看 connector 是否真有该请求的恢复状态。
3. **结算。** [拒绝记录跟随本批 `SchedulerOutput`](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/vllm_ascend/core/decoder_append_prefill_scheduler.py#L90-L130)，还会核对请求对象，避免误伤重用 ID 的新请求。[零输出且整数 `stop_reason=-1`](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/examples/disaggregated_prefill_v1/decoder_append_prefill_proxy_server.py#L1837-L1882) 才能带原历史和生成预算回退。已输出后丢失 KV 为 `-2`，报错以免重复生成。对照[代理测试](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/tests/ut/examples/disaggregated_prefill_v1/test_decoder_append_prefill_proxy.py#L573-L612)，按请求 ID 联查 D→P→D 三次交互、`proxy_metrics.initial_route`、`final_route`、`admission_fallback` 和 `cached_tokens_source`。回退后这里的命中来自 P。

**把 P 的队列移到了哪里？** [PR 作者的 MRv2 结果](https://github.com/vllm-project/vllm-ascend/pull/19884)使用 Core `544f182` 和插件 `1d848d2`，三张 NPU，P TP1、D TP1/DP2/EP2，Qwen3-30B-A3B-Instruct-2507 BF16、eager、异步、分块。90 个三轮会话在 120 s 内到达，轮间 10 s，首轮输入 12,254–12,288，每轮最多输出 64 token，续轮带真实回复。先跑普通 P/D 再换缓存命名空间跑实验组。两组均 270 次协议成功、269 次答对，180 次续轮中 113 次本地成功、67 次回退。到达窗口内 P 排队峰值 60→27，从本轮可发送时起算的 TTFT P95 为 68.007→30.243 s，**TPOT P95 却从 216.0 升至 345.5 ms**。含思考和排空的总耗时 295.233→182.717 s。复查时同时看 D 端混批比例与未参与续轮的请求，不能只看 P 的排队。

</details>

### 按完整任务比较延迟和吞吐

[R11 公开回放](platform.md#r11-重载为什么先查预算)中，主对照的输出吞吐提高 14.85%，请求 P99 却从 295.14 升至 320.01 s。从程序到达算到第三轮完成，程序 P99 从 390.92 降至 341.13 s。反序对照的请求 P99 也下降。先定验收单位，再判断哪类用户受益。

<details>
<summary>AgentX 实测 · 网关排队、引擎排队与生成耗时</summary>

**前缀命中率约 95%，排队还剩在哪里？** [vLLM-Router 的 AgentX Full 回放，§3、图 9–13](https://vllm.ai/blog/2026-12-28-vllm-router-agent-aware-scheduling) 比较 0.1.15 一致性哈希与[合部署实验版](https://github.com/vllm-project/router/commit/d6d2811e386acc51dca5d5999b32aee568f6282f)，使用 DeepSeek-V4.1-Flash-1017、vLLM 0.32.0 和 DSpark。每点仅一次一小时回放，吞吐只计窗口内开始并成功完成的请求。网关和引擎等待都进入客户端 TTFT，协议、分词缓存与调度同时变化。

- **16 张 H20-3e，双机、每机 TP4×DP2，并发 128 个会话。** 两组命中率接近。引擎平均排队 19.58→8.52 s，实验组还有约 5.63 s 网关等待。两段样本略有不同，合计 14.14 s 是作者估值。结合 [Frontiers 的 TTFT、TPOT 与输出吞吐对照](../../frontiers/papers/agent.md#agent-native-inference-systems)看，首 token 后的生成多用 4.37 s，平均请求 E2E 只缩短 1.21 s。
- **双机 Ascend 910C，每机 16 die、DP4×TP4，W4A8。** 实验组从会话并发 64 提到 96，平均 TPOT 由 63.72 升至 216.49 ms，输出吞吐由 994.85 降至 572.67 tok/s。这里改变的是并发。作者标注的插件为 0.32.0，Router 实验构建早于[主线合入](#上游与跨平台资料)。

对应的上游变更见 [Router #797](https://github.com/vllm-project/router/pull/797)，实验配置仍按报告中的构建核对。

**多智能体任务先拆依赖还是先分资源？** [Grape](https://sc26.supercomputing.org/proceedings/papers/paper_pages/pap251.html) 的 SC26 摘要从 TaskFlow 拆出能并行推进的微任务，[CoreFlow](https://sc26.supercomputing.org/proceedings/papers/paper_pages/pap104.html) 则按上下文长度和复用差异分区并调整缓存位置。复核时先固定任务图和工具返回时间，分别记录可运行任务数、分区排队与跨区搬运。只有单条顺序工具链时，不能预设有可展开的并行分支。

</details>

<a name="社区与企业实现对照"></a>

## Industry practice & engineering developments

### SGLang 如何决定混批与等待

**未完成的长请求在哪里？** 在 [SGLang v1.0.1](https://github.com/sgl-project/sglang/releases/tag/v1.0.1) 的普通文本路径，[`get_next_batch_to_run`](https://github.com/sgl-project/sglang/blob/48602b700b00aab999a28a1925c8012bec4c604a/python/sglang/srt/managers/scheduler.py#L5003-L5031) 合并上一批前把未完的 `chunked_req` 排除。[`get_new_batch_prefill` 内构造 `PrefillAdder`](https://github.com/sgl-project/sglang/blob/48602b700b00aab999a28a1925c8012bec4c604a/python/sglang/srt/managers/scheduler.py#L5433-L5477) 时计入需要混入的解码行，先试续块。若[没有内存预算容纳续块](https://github.com/sgl-project/sglang/blob/48602b700b00aab999a28a1925c8012bec4c604a/python/sglang/srt/managers/scheduler_components/prefill_admission.py#L944-L975)，续块函数返回该请求却没把它放进 `can_run_list`，`chunked_req_waits` 会让 [`add_one_req` 返回 `NO_TOKEN`](https://github.com/sgl-project/sglang/blob/48602b700b00aab999a28a1925c8012bec4c604a/python/sglang/srt/managers/scheduler_components/prefill_admission.py#L1244-L1252)，[为新请求抢占也会被挡住](https://github.com/sgl-project/sglang/blob/48602b700b00aab999a28a1925c8012bec4c604a/python/sglang/srt/managers/scheduler_components/prefill_admission.py#L1657-L1665)。对照 vLLM 的 RUNNING 扫描，先核对请求所在容器，再比较哪一轮获批。

<details>
<summary>混批资格、未缓存工作量、动态限流和 H200 上的负结果</summary>

[`--chunked-prefill-size`](https://github.com/sgl-project/sglang/blob/48602b700b00aab999a28a1925c8012bec4c604a/docs/docs/advanced_features/server_arguments.mdx#L505-L509) 生效时，还要打开默认关闭的 [`--enable-mixed-chunk`](https://github.com/sgl-project/sglang/blob/48602b700b00aab999a28a1925c8012bec4c604a/docs/docs/advanced_features/server_arguments.mdx#L2887-L2891) 才会[尝试混批](https://github.com/sgl-project/sglang/blob/48602b700b00aab999a28a1925c8012bec4c604a/python/sglang/srt/managers/scheduler.py#L1612-L1619)。[`mix_with_running` 前](https://github.com/sgl-project/sglang/blob/48602b700b00aab999a28a1925c8012bec4c604a/python/sglang/srt/managers/scheduler.py#L5774-L5801)排除任一批需要 logprob、新批有输入 embedding、运行批有 beam 成员等情形，过滤即将结束的请求，再验解码 KV。申请 prefill 后若 decode 行已放不下，它们可等下一解码步。对同一输入分别开关 logprob 并记真实混入行数，注意 logprob 自身也有成本。

**输出长度已知，谁仍然要等？** [SGLang #63689](https://github.com/sgl-project/sglang/issues/63689)（北京时间 2027-01-01 04:17 仍开放）给出两个检查点。在 `48602b7`，[本请求入批后才判断下一候选](https://github.com/sgl-project/sglang/blob/48602b700b00aab999a28a1925c8012bec4c604a/python/sglang/srt/managers/scheduler_components/prefill_admission.py#L1425-L1428)，[续块预算](https://github.com/sgl-project/sglang/blob/48602b700b00aab999a28a1925c8012bec4c604a/python/sglang/srt/mem_cache/prefill_budget.py#L380-L389)取分块上限和剩余总量的较小值，非正时暂停。当前请求能入批，后续请求仍可能排队。单张 A40 上 Qwen3-8B 的三次回放均约 486 token/s，首个数据块 p99 却从 92.9 秒变为 162.5 和 162.7 秒。核对[记录与两项同时改变的参数](../benchmarking-analysis/industry.md#请求都达标了吗先还原联合分布再选择分母)。

**等计算还是等数据？** 主线 [#63127](https://github.com/sgl-project/sglang/pull/63127) 修正 `/v1/loads` 中的 `num_waiting_uncached_tokens`。[已匹配前缀的普通等待请求](https://github.com/sgl-project/sglang/blob/cec9693794527e8c6bf25337371ab43f87bf8802/python/sglang/srt/managers/scheduler_components/load_inquirer.py#L106-L146)按 [`max(0, 长度 − max(匹配长度, 已确认存储区间终点))`](https://github.com/sgl-project/sglang/blob/cec9693794527e8c6bf25337371ab43f87bf8802/python/sglang/srt/mem_cache/common.py#L208-L219) 计，未做前缀匹配的路径可按近期 miss 率估计，纯 D 返回 0。PR 的合成例子中，12,000-token 提示，联合匹配 1,000，预取因前段已驻留而裁到 `(5000, 9000)`，旧值 7,000，新值 3,000。撤销后若匹配仍为 1,000，则回到 11,000。对照[区间测试](https://github.com/sgl-project/sglang/blob/cec9693794527e8c6bf25337371ab43f87bf8802/test/registered/unit/managers/test_load_inquirer.py#L98-L114)。负载报告可先减掉已确认但尚在传输的部分，排序要等数据暂存就绪。

**限流后，为什么运行数没有立刻降下来？** [SGLang #57834](https://github.com/sgl-project/sglang/pull/57834) 的 [`--max-running-requests-cap`](https://github.com/sgl-project/sglang/blob/68aa558e6e57f93a3cc73d1332d3cee48f73d28f/docs/docs/advanced_features/server_arguments.mdx#L486-L491) 已进入 [v1.0.1](https://github.com/sgl-project/sglang/blob/v1.0.1/python/sglang/srt/managers/scheduler.py#L5165-L5184)，它只限制准入，启动时分配的池保持不变。设 attention-DP=4，每 rank 启动容量为 8，无 PP，其他限制不生效。[每 rank 上限](https://github.com/sgl-project/sglang/blob/68aa558e6e57f93a3cc73d1332d3cee48f73d28f/python/sglang/srt/managers/scheduler.py#L5151-L5194) 是 `min(8, max(1, cap // 4))`：全局参数 10 对应每 rank 2，四个 rank 可补入的总在途数上限为 8；参数 1 仍给每 rank 留 1，不能当作严格的全局信号量。

- 在已有 6 条运行请求的 rank 上把上限降到 2，观察旧请求自然退出和新请求何时补入；再调高，[更新逻辑](https://github.com/sgl-project/sglang/blob/68aa558e6e57f93a3cc73d1332d3cee48f73d28f/python/sglang/srt/managers/scheduler_components/internal_state.py#L195-L214) 会清除旧的 `batch_is_full`，不必等下一条退出。即使还有准入名额，也可能被请求行不足或 beam 预留挡住。
- 对比两份读数：[内部拓扑字段](https://github.com/sgl-project/sglang/blob/68aa558e6e57f93a3cc73d1332d3cee48f73d28f/python/sglang/srt/managers/scheduler_components/internal_state.py#L71-L80) `effective_max_running_requests_per_dp` 取启动容量，[负载查询](https://github.com/sgl-project/sglang/blob/68aa558e6e57f93a3cc73d1332d3cee48f73d28f/python/sglang/srt/managers/scheduler_components/load_inquirer.py#L277-L293) 的 `max_running_requests` 取当前上限。前者仍为 8、后者为 2，不是更新丢失。再看排队与 TTFT，避免只报告批次变小后的 ITL。

**KV 已到，D 端还可以等多久？** SGLang 主线 [#54634](https://github.com/sgl-project/sglang/pull/54634) 在[已有请求槽和驻留行检查之后](https://github.com/sgl-project/sglang/blob/ff733af56aaf6f583bfedd5123b839a92a0e26e2/python/sglang/srt/disaggregation/decode.py#L3652-L3671)，才应用可选的 [`--disaggregation-decode-admission-cap`](https://github.com/sgl-project/sglang/blob/ff733af56aaf6f583bfedd5123b839a92a0e26e2/docs/docs/advanced_features/server_arguments.mdx#L3635-L3642)。达到 `k` 条未完成请求时，新请求先等。重入请求移到前面，队首健康检查也可越过 `k`。设置 `--disaggregation-decode-admission-max-wait-ms` 后，[连续放行队首已超时或豁免的请求](https://github.com/sgl-project/sglang/blob/ff733af56aaf6f583bfedd5123b839a92a0e26e2/python/sglang/srt/disaggregation/admit_cap.py#L129-L187)，仍受空槽限制。计时从该检查首次看到请求算起，槽满时可能尚未计时，不能把它当作 TTFT 上界。PP>1 或启用 decode host receive 时[校验拒绝](https://github.com/sgl-project/sglang/blob/ff733af56aaf6f583bfedd5123b839a92a0e26e2/python/sglang/srt/arg_groups/pd_disaggregation_hook.py#L258-L277)。

作者移植前用 GB300、Kimi-K3.1-Pro FP4、Dynamo + SGLang、1P5D（P 为 TP8/DCP8，D 为 TP8）、DFlash 8、AgentX 并发 24。D 端上限 8，`k=1`、等待 1.5 s，同栈 A/B 的 P90 tok/s/user 提高 3.02%。另两次完整运行还改了 P/D 绑定等路径，不能把 15.2% 的差距归给限流。PR 作者注明，移植后通过了 CPU 单测，未在 GB300 重跑这组对照。

**首 token 更早，余下 token 却更慢。** [SGLang 的 H200 报告 §2](https://www.lmsys.org/blog/2026-12-23-deepseek-v41-flash-h200-1p1d) 中，[#51749](https://github.com/sgl-project/sglang/pull/51749) 仍为开放 PR。DeepSeek-V4.1-Flash-1017 在 CP 交错切分下，把有界重算的尾层按行数分档，启动时捕获，[运行时缺可用图就退回 eager](https://github.com/sgl-project/sglang/blob/33818ab935c99a23d0163b767521346cb4f688c8/python/sglang/srt/models/deepseek_v4_replay_tail.py#L494-L516)。单机 8 张 H200，P 用 TP4/CP4/EP4，D 用 TP4/attention DP4/EP4，DSpark 6 个验证位置。输入 65,536、输出 512 token，目标命中率 0.93，并发 32 时，启用尾段图的部署比基线平均 TTFT 少 488.17 ms，后续生成多 139.77 ms，平均 E2E 少 348.40 ms。种子、KV 容量和采集也有调整。另一次匹配配置、分批执行的复测中，八组 TPOT 仍高 3.90%–7.78%，原因未隔离。

</details>

### DeepSeek DeepInfer 如何让各 rank 选同一种步

**两次表决解决不同故障。** DeepSeek 的[公开离线引擎](https://github.com/deepseek-ai/DeepInfer/blob/700814822b63fd04b73146b7deb346380cd90351/README.md#news)将 prompt 和 decode 分步执行。沿 [`NORMAL` 调度](https://github.com/deepseek-ai/DeepInfer/blob/68f0edbe7f273b2465303b014a5b763b0d3643df/csrc/engine/scheduler.hpp#L318-L384)到[当前离线实现](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/csrc/engine/scheduler.hpp#L340-L385)，先看本 rank 的缓存水位与队首可调度性。ALL 尝试点要全员愿意，非零 decode 步上的 ANY 尝试点只需一个 rank 愿意，两者相遇按 ANY。再对**实际排出的 prefill** 做一次全组 OR。若所有 rank 都因槽满或缺块落空，改跑 decode，避免空 prefill 不断把步号归零。若至少一个成功，其他 rank 可陪跑空 prompt 步维持一致。按 DP 组记录意愿、实际准入、空步和 decode 推进四个量。

<details>
<summary>区分离线执行与生产配额 · 采样、后处理与批次不变性</summary>

**生产调度只按公开披露解读。** [部署问答](https://github.com/deepseek-ai/DeepInfer/blob/700814822b63fd04b73146b7deb346380cd90351/doc/inference_deployment_qa.md#data-parallel-load-balancing)和[后续版本](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/doc/inference_deployment_qa.md#L137-L147)描述按上下文长度分档、DP 内取时间预算 MIN，并用二次模型 `cost(q,c)` 按已有前缀 c 和剩余时间求本步 q，受 32,768-token 预算约束。D 端兼顾请求数和 KV 总长。这套时间配额与上面的离线投票不同，线上路由、拟合参数和服务 SLO 不能由公开调度器还原。

**DeepInfer 何时才能读上一轮结果？** [12 月 10 日修订的部署问答](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/doc/inference_deployment_qa.md#L326-L336)更正了 CPU 提交顺序。开启 `DEEPINFER_ZERO_OVERHEAD_SCHEDULING` 后，[离线 worker](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/deepinfer/worker/worker.py#L123-L162) 先提交本轮 forward，处理上轮结果，必要时等长度修正，再提交本轮采样。[上轮采样完成事件](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/deepinfer/worker/worker.py#L278-L287)仍要等。关闭时[本轮同步并结算](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/deepinfer/worker/worker.py#L188-L197)，取消在途 prefill 也要[先排空写入](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/deepinfer/engine/llm_engine.py#L677-L684)。比较两种模式应量设备空闲区间，不能把整段 CPU 后处理都算成节省。

| 沿 2026-11-28 性能更新继续追 | 执行边界 |
|---|---|
| [主图](https://github.com/deepseek-ai/DeepInfer/blob/700814822b63fd04b73146b7deb346380cd90351/deepinfer/worker/cuda_graph_runner.py)、[目标采样与验证](https://github.com/deepseek-ai/DeepInfer/blob/700814822b63fd04b73146b7deb346380cd90351/deepinfer/worker/target_sampling_cuda_graph_runner.py)、[草稿图](https://github.com/deepseek-ai/DeepInfer/blob/700814822b63fd04b73146b7deb346380cd90351/deepinfer/worker/dflash_cuda_graph_runner.py) | 目标采样与验证也可入图，融合锁页主机 I/O。三者共享池、顺次重放，主图与目标按 `total_q` 选档，草稿看请求数。持久输入输出与回放完成事件保护 mask 生命周期。对照 [Ascend 图模式](https://docs.vllm.ai/projects/ascend/en/main/user_guide/feature_guide/graph_mode.html)时核对实际行、补位、内存与回退。 |
| [调度器](https://github.com/deepseek-ai/DeepInfer/blob/700814822b63fd04b73146b7deb346380cd90351/csrc/engine/scheduler.hpp)、[采样元数据](https://github.com/deepseek-ai/DeepInfer/blob/700814822b63fd04b73146b7deb346380cd90351/csrc/engine/prepare_sample.cpp)、[拷贝流](https://github.com/deepseek-ai/DeepInfer/blob/700814822b63fd04b73146b7deb346380cd90351/csrc/copy_streams.hpp)、[Ascend 验证输入](https://github.com/deepseek-ai/DeepInfer/blob/700814822b63fd04b73146b7deb346380cd90351/deepinfer/model_executor/layers/tilelang_ops/asc/prepare_verification_input.py) | CPU 可与设备重叠准备工作，捕获外的拷贝流仍需确认完成，在途写入结束前保留状态。[`update_mtp_runtime`](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/csrc/engine/scheduler.hpp#L703-L713) 输入序列数、图大小、forward 与 sampler 时间。CP、SWA、EPLB 和启动也有改动，不能全部归给调度。见[栈与版本](../../organizations/DeepSeek.md#ascend-full-stack-refresh-2026-11-26--28)。 |
| [模型执行器](https://github.com/deepseek-ai/DeepInfer/blob/68f0edbe7f273b2465303b014a5b763b0d3643df/deepinfer/worker/model_runner.py#L318-L395)与[批次不变性测试](https://github.com/deepseek-ai/DeepInfer/blob/68f0edbe7f273b2465303b014a5b763b0d3643df/tests/models/test_batch_invariant.py) | 分开量 forward、采样、CPU 后处理、暴露的主机空档及图内存对 KV 容量的影响。固定 token 回放可查 ID 和 logprob，无法保证任意随机采样轨迹相同。 |

</details>

<details>
<summary>英文对照 · 离线引擎、执行图与生产调度披露</summary>

**DeepInfer November 28 performance update:** [public offline engine](https://github.com/deepseek-ai/DeepInfer/blob/700814822b63fd04b73146b7deb346380cd90351/README.md#news) captures target sampling/verification in device graphs with fused pinned-host I/O, overlaps prefill post-processing with execution, and optimizes CP/SWA/EPLB/startup. Read [scheduler](https://github.com/deepseek-ai/DeepInfer/blob/700814822b63fd04b73146b7deb346380cd90351/csrc/engine/scheduler.hpp) and [Ascend verification input preparation](https://github.com/deepseek-ai/DeepInfer/blob/700814822b63fd04b73146b7deb346380cd90351/deepinfer/model_executor/layers/tilelang_ops/asc/prepare_verification_input.py); separate step overlap from production admission/routing/SLO scheduling. [Stack overview](../../organizations/DeepSeek.md#ascend-full-stack-refresh-2026-11-26--28).

Execution graphs reuse a launch/dependency graph as request count, query length, KV slots and sampling state change. They are not compiler IR or fused device kernels. Track coverage, padding, metadata movement, memory-pool lifetime, replay correctness, startup and exposed host gaps. The [Ascend verification example](../decoding-acceleration/platform.md#decode-图回放了究竟跑了几行) separates prompt progress, captured row count and actual output tokens.

| Mechanism | First-party reading route | Trade-off |
|---|---|---|
| Capture/replay and buckets | [vLLM-Ascend graph mode](https://docs.vllm.ai/projects/ascend/en/main/user_guide/feature_guide/graph_mode.html) · [DeepInfer main runner](https://github.com/deepseek-ai/DeepInfer/blob/700814822b63fd04b73146b7deb346380cd90351/deepinfer/worker/cuda_graph_runner.py) | Actual rows vs bucket padding, graph memory and fallback; replay does not fuse kernels. |
| Sampling/verification coverage | [Target sampling](https://github.com/deepseek-ai/DeepInfer/blob/700814822b63fd04b73146b7deb346380cd90351/deepinfer/worker/target_sampling_cuda_graph_runner.py) · [DFlash graph](https://github.com/deepseek-ai/DeepInfer/blob/700814822b63fd04b73146b7deb346380cd90351/deepinfer/worker/dflash_cuda_graph_runner.py) | Main/target/draft share a pool and replay sequentially; main/target choose by total_q, draft by request count. Persistent inputs/outputs and replay-done event protect pinned mask lifetime. |
| Host/device overlap | [Scheduler](https://github.com/deepseek-ai/DeepInfer/blob/700814822b63fd04b73146b7deb346380cd90351/csrc/engine/scheduler.hpp) · [Sampling metadata](https://github.com/deepseek-ai/DeepInfer/blob/700814822b63fd04b73146b7deb346380cd90351/csrc/engine/prepare_sample.cpp) · [Copy stream](https://github.com/deepseek-ai/DeepInfer/blob/700814822b63fd04b73146b7deb346380cd90351/csrc/copy_streams.hpp) | CPU prepares work while device runs; in-flight state ownership and copy completion are correctness constraints. Copy-stream API operates outside capture. |
| Compilation vs replay | [GraCE (OSDI 2026)](https://www.usenix.org/conference/osdi26/presentation/ghosh) · [CANN graph-autofusion](https://gitcode.com/cann/graph-autofusion/blob/master/autofuse/README_en.md) · [Kernels](../kernels-compilers.md) | IR rewrite/fusion changes device work, replay reduces submission overhead. |

**DeepInfer scheduling case.** Public scheduler supports separated prompt/decode steps, DP ALL/ANY prefill votes, tracks in-flight writes before releasing state, and feeds MTP runtime by sequence count/graph size/forward and sampler time. [Production Q&A](https://github.com/deepseek-ai/DeepInfer/blob/700814822b63fd04b73146b7deb346380cd90351/doc/inference_deployment_qa.md#data-parallel-load-balancing) separately describes a fitted quadratic cost(q,c) solving chunk size from time quota, DP MIN budget and decode routing by request count + total KV length. The public code's DP votes govern offline engine steps; the Q&A describes online load balancing, including logic coupled to DeepSeek's infrastructure.

**Admission intent is not admission.** Public DeepInfer [NORMAL scheduling](https://github.com/deepseek-ai/DeepInfer/blob/68f0edbe7f273b2465303b014a5b763b0d3643df/csrc/engine/scheduler.hpp#L318-L384) supplements the ALL/ANY prefill-intent vote with a second OR vote on actual admission: if every rank wants prefill but cannot allocate, it falls back to decode rather than issuing empty prefill repeatedly. The [production quota disclosure](https://github.com/deepseek-ai/DeepInfer/blob/700814822b63fd04b73146b7deb346380cd90351/doc/inference_deployment_qa.md#data-parallel-load-balancing) uses a different reduction on time budget; do not identify the two algorithms.

**Decode-step attribution.** [DeepInfer model runner](https://github.com/deepseek-ai/DeepInfer/blob/68f0edbe7f273b2465303b014a5b763b0d3643df/deepinfer/worker/model_runner.py#L318-L395) separates forward, sampling and CPU post-processing; [batch-invariance test](https://github.com/deepseek-ai/DeepInfer/blob/68f0edbe7f273b2465303b014a5b763b0d3643df/tests/models/test_batch_invariant.py) checks IDs/logprobs with golden-token replay. Measure admitted queries, executed graph tiers, per-stage device time, exposed host gaps and graph-pool/KV capacity; golden-token replay does not establish arbitrary stochastic path equivalence. [Forge V2.0](https://www.minimax.io/blog/forge-v2) and M4 §6.4.1 disclose P/D role switching with pre-captured runtime states and on-demand physical mappings, distinct from shape-bucket dispatch.

</details>

### NVIDIA、Ray Serve 与其他网关的准入时刻

按 [1.8.0 worker](https://github.com/ai-dynamo/dynamo/blob/v1.8.0/lib/backends/common/src/worker.rs#L1084-L1090) 和 [12 月 28 日更正的文档](https://github.com/ai-dynamo/dynamo/blob/a43f7a92bec468d2e4f306cbb72a37f9e04fe088/docs/fern/pages/developer-guide/knowledge-base/concepts/fault-tolerance/admission-control-architecture.md#L43-L108)，统一后端的 LLM 分支创建准入队列，[RawEngine](https://github.com/ai-dynamo/dynamo/blob/v1.8.0/lib/backends/common/src/worker.rs#L1189-L1194) 直接转发。后端准入默认关闭。启用两个限额后，排队请求要等两者都有余量。[中间元数据不释放等待名额](https://github.com/ai-dynamo/dynamo/blob/v1.8.0/lib/backends/common/src/admission_gate.rs#L1975-L2026)，首个生成 token 或完成才释放。若流仍继续，请求名额要等流结束或丢弃才归还。先核对是哪一道限额挡住了下一条请求。

<details>
<summary>Dynamo 双限额、模拟转发与 TensorRT-LLM 挂起回滚</summary>

**Dynamo 的第一个返回包会腾出名额吗？** NVIDIA [Dynamo 1.8.0 的 sidecar 报告](https://developer.nvidia.com/blog/run-any-inference-engine-in-its-own-container-with-a-more-modular-dynamo/)分开测试转发与推理。图 4 以无 GPU 的模拟引擎发出每流 100 tok/s，测试 2,048 个并发会话的 CPU 扩展性。图 5 才是 GB200 NVL72 上 DeepSeek-V4.1-Flash 的 AgentX 回放。两者都没有隔离准入策略的效果。

[Dynamo v1.8.0](https://github.com/ai-dynamo/dynamo/releases/tag/v1.8.0) 中，[`DYN_BACKEND_ADMISSION_ENGINE_REQUEST_LIMIT` 和 `DYN_BACKEND_ADMISSION_ENGINE_REQUEST_WAITING_LIMIT`](https://github.com/ai-dynamo/dynamo/blob/96860ccd59476b3531cde661bd4e381aab0fd16f/lib/backends/common/src/admission_gate.rs#L117-L144) 任设一个才开启准入。`DYN_BACKEND_ADMISSION_REQUEST_QUEUE_LIMIT` 默认 0，[无容量直接拒绝](https://github.com/ai-dynamo/dynamo/blob/96860ccd59476b3531cde661bd4e381aab0fd16f/lib/backends/common/src/admission_gate.rs#L3682-L3703)。若只把排队上限设为正数而未设引擎限额，创建 gate 会失败。以单 rank、总名额 2、首 token 前名额 1、队列 4 为例，[测试中的三元组](https://github.com/ai-dynamo/dynamo/blob/96860ccd59476b3531cde661bd4e381aab0fd16f/lib/backends/common/src/admission_gate.rs#L5034-L5059)（在引擎中、等待首 token、门外排队）从 `(1,1,1)` 变成 `(2,1,0)`，第一条流仍未结束。[bootstrap 或缓存报告](https://github.com/ai-dynamo/dynamo/blob/96860ccd59476b3531cde661bd4e381aab0fd16f/lib/backends/common/src/admission_gate.rs#L5061-L5085)不能触发这次转换。

**TensorRT-LLM 的驱逐数增加，队列就有进展吗？** [v1.4.0rc8](https://github.com/NVIDIA/TensorRT-LLM/releases/tag/v1.4.0rc8) 之后合入主线的 [#24793](https://github.com/NVIDIA/TensorRT-LLM/pull/24793) 区分正常驱逐与临时恢复失败。高压下，V2 scheduler 可先恢复挂起的目标 KV，再因扩容或草稿分配失败而停下。[普通 STOP 分支](https://github.com/NVIDIA/TensorRT-LLM/blob/1d56453313997460c9b927c1a75a6ece1c2000ba/tensorrt_llm/_torch/pyexecutor/scheduler/scheduler_v2.py#L4083-L4103)在缓存活跃且无待完成的 connector 加载时重新挂起，只有原先已活跃的请求才记为驱逐。[模拟回归](https://github.com/NVIDIA/TensorRT-LLM/blob/1d56453313997460c9b927c1a75a6ece1c2000ba/tests/unittest/_torch/pyexecutor/kv_cache/test_kv_cache_v2_scheduler.py#L8453-L8490)把停滞阈值设为 3，前两次空转保留累计值，第三次才报告失败。回滚没有净释放页，若每次都重置计数，服务可一直空转。

</details>

<details>
<summary>Ray Serve、llm-d、AIBrix · 选址、准入和失败重试</summary>

**同用 Dynamo 选址服务，路由失败后能否直接交给副本？** [Ray 2.61.0](https://github.com/ray-project/ray/releases/tag/ray-2.61.0) 中 [`KVAwareRouter.choose_replicas`](https://github.com/ray-project/ray/blob/57eb4449db0fd947ffd304817e4e063bcf7adeb3/python/ray/llm/_internal/serve/routing_policies/kv_aware/kv_aware_router.py#L100-L145) 先过滤 LoRA 候选，过滤后为空就返回空列表。无 token ID 或无 tracker 且仍有候选时随机选一个。随后合入的 [Ray Serve LLM #68874](https://github.com/ray-project/ray/pull/68874) 才是这里对照的 P/D 路径，不能当作该标签已有的配置。

- [入口内的 Dynamo selection service](https://github.com/ray-project/ray/blob/b489f700c2375cf4977c1d82a682ec9270df0f7f/doc/source/serve/llm/user-guides/kv-aware-routing.md#L31-L43) 负责打分，生命周期由 Ray Serve 管。[两阶段选择](https://github.com/ray-project/ray/blob/b489f700c2375cf4977c1d82a682ec9270df0f7f/doc/source/serve/llm/user-guides/kv-aware-routing.md#L264-L274)在无会话绑定时先按排队 prefill 与新增未命中量选 P，执行后再按 decode 负载选 D，默认 D 的 KV 重叠权重为 0。`x-session-id` 可让两阶段各自保留副本，分阶段设 `session_affinity_ttl_s: 0` 才能排除亲和影响。
- [`LLMPDRouter.route_request`](https://github.com/ray-project/ray/blob/b489f700c2375cf4977c1d82a682ec9270df0f7f/python/ray/llm/_internal/serve/serving_patterns/prefill_decode/pd_router.py#L81-L131) 对被截断的请求体返回 413，解析后没有可拆分 token ID 的由 D 单独服务。P 返回请求错误时透传，[P 死亡、取消或拒绝](https://github.com/ray-project/ray/blob/b489f700c2375cf4977c1d82a682ec9270df0f7f/python/ray/llm/_internal/serve/serving_patterns/prefill_decode/pd_router.py#L153-L169)时要核对 tracker 是否归还预留名额。[P/D 路由失败返回 503](https://github.com/ray-project/ray/blob/b489f700c2375cf4977c1d82a682ec9270df0f7f/doc/source/serve/llm/user-guides/kv-aware-routing.md#L289-L313)，普通路由器的自动回退不能照搬。HAProxy 等 P 完成才拿到路由结果，拆分入口耗时时要避免重复计算 prefill。

**网关放行后，能否按时出字？** 分开检查以下决策。它们来自不同项目，各自有独立开关，不能假定一次请求经过全部路径。

| 决策 | 触发与回退 | 反例或读数 |
|---|---|---|
| llm-d Router 会丢弃这个请求吗？ | 主线 [#5876](https://github.com/llm-d/llm-d-router/pull/5876) 的 [Alpha 准入插件](https://github.com/llm-d/llm-d-router/blob/6d80b3710d36fbadef23126f3f526033767c5509/pkg/epp/framework/plugins/requesthandling/admitter/prefixcacheaware/README.md#L3-L18)只在池饱和度达到阈值时筛低优先级请求。[命中比例](https://github.com/llm-d/llm-d-router/blob/6d80b3710d36fbadef23126f3f526033767c5509/pkg/epp/framework/plugins/requesthandling/admitter/prefixcacheaware/plugin.go#L292-L311)取候选端点上预计命中的块数除以总块数，允许计入推测命中。 | 假设 SGLang 的 7 块全在 `cpu_pinned`，权重 0.8。旧分数截断后 5/7 过不了 0.8，新比例 7/7 可通过。层级权重仍可影响排序，放行不保证命中该端点。 |
| 只给一项 SLO，另一项算超时吗？ | llm-d 主线 [#5002](https://github.com/llm-d/llm-d-router/pull/5002) 的[流式预测](https://github.com/llm-d/llm-d-router/blob/700c92e0b57d7ff19915f1f19e7bce988b36e73c/pkg/epp/framework/plugins/requesthandling/dataproducer/predictedlatency/README.md#L13-L18)中，只给 TPOT 时，[提供 decode 的端点](https://github.com/llm-d/llm-d-router/blob/700c92e0b57d7ff19915f1f19e7bce988b36e73c/pkg/epp/framework/plugins/requesthandling/dataproducer/predictedlatency/prediction.go#L118-L135)可将 TTFT 标为有效、余量记零。只给 TTFT 时，[仍保护在途请求的 TPOT](https://github.com/llm-d/llm-d-router/blob/700c92e0b57d7ff19915f1f19e7bce988b36e73c/pkg/epp/framework/plugins/requesthandling/dataproducer/predictedlatency/prediction.go#L188-L217)。 | 假设缓冲系数为 1，端点上已有请求要求 TPOT 低于 50 ms。新请求即使只设 TTFT，预测 TPOT 为 60 ms 也不能通过该检查。用预测余量选址后，仍须逐请求核对实测。 |
| 刚腾出名额，哪个副本能接手？ | AIBrix [#4057](https://github.com/vllm-project/aibrix/pull/4057) 合入后，完成回调唤醒 SLO 队列时[重新取可路由的 Pod](https://github.com/vllm-project/aibrix/blob/e3ee808078aeaa9002139d4207f3a61a31264bba/pkg/cache/cache_trace.go#L506-L518)，集合为空就不调用 `Route`。 | 尚未就绪的 Pod 也可能积压为零。分别追踪首次到达和完成回调两条路径上的候选集及 503。 |

**网关还报 `throughput`，副本按什么排序？** 北京时间 12 月 30 日合入的 [AIBrix #4085](https://github.com/vllm-project/aibrix/pull/4085) 把这个策略名[映射到负载均衡](https://github.com/vllm-project/aibrix/blob/2ceb82339f257549048425395b016c761b9454e8/pkg/plugins/gateway/algorithms/router.go#L770-L771)。旧策略用[过去一天的每请求平均 token 数](https://github.com/vllm-project/aibrix/blob/2ceb82339f257549048425395b016c761b9454e8/pkg/plugins/gateway/algorithms/load_balance.go#L41-L46)打分，新请求涌入时这个值可能不变。[双 Pod 单测](https://github.com/vllm-project/aibrix/blob/2ceb82339f257549048425395b016c761b9454e8/pkg/plugins/gateway/algorithms/load_balance_test.go#L95-L130)中，无论是否自动混合策略，都选了较空闲的副本。按测试中的混合权重，原名称和 `load-balance` 会给同一信号计两次权重。这里不涉及 P/D 的 `AIBRIX_BUCKET_SERVE_MODE`，也未测集群吞吐。

</details>

<details>
<summary>P/D 的队首阻塞 · AMD ATOM 与 TorchTPU</summary>

**P/D 的队首阻塞怎样解除？** 先确认等的是本地计算、远端接收还是同组 rank 的同意。

- AMD 在 [MI355X 的 ATOM 分析](https://rocm.blogs.amd.com/software-tools-optimization/atom-optimiztion/README.html)中用 PrefillDelayer 协调 DP 阶段，减少混跑时的填充。12 月 24 日合入的 [#4578](https://github.com/ROCm/ATOM/pull/4578) 按[连接器角色](https://github.com/ROCm/ATOM/blob/6b08b8d46b632cd3393ec5d687542812006361ad/atom/kv_transfer/disaggregation/pd_admission.py#L320-L346)区分谁可以先走。D 端延后本地 prefill 的一轮，仍可接收远程 KV，[最多跳过](https://github.com/ROCm/ATOM/blob/6b08b8d46b632cd3393ec5d687542812006361ad/atom/model_engine/scheduler.py#L2537-L2550) `min(16, max_num_seqs)` 条本地 prefill。P 端队首放不进 HBM 或本轮预算时，允许后面能放下的先走，[从首次越过起计 5 s](https://github.com/ROCm/ATOM/blob/6b08b8d46b632cd3393ec5d687542812006361ad/atom/kv_transfer/disaggregation/blocked_head_walk.py#L18-L43) 后恢复阻塞。分别量接收等待和长请求最坏排队，早期 MI355X 结果无法验证这次改动。
- [vLLM TorchTPU #4106](https://github.com/vllm-project/vllm-torchtpu/pull/4106) 合入的 Raiden Stage 3 批量准入逻辑，将空闲槽与各候选的未超时标志合成[一次 TP CPU 组 MIN 归约](https://github.com/vllm-project/vllm-torchtpu/blob/b27e8a8aafa3a2f051ceeb05819fc06f48fd7a75/src/vllm_torchtpu/distributed/kv_transfer/stage3_admission.py#L103-L140)。但[基础连接器](https://github.com/vllm-project/vllm-torchtpu/blob/b27e8a8aafa3a2f051ceeb05819fc06f48fd7a75/src/vllm_torchtpu/distributed/kv_transfer/tpu_connector.py#L5930-L5960)的 `_stage3_batched_admission_enabled()` 返回 `False`，未覆盖此方法的连接器仍逐条检查。先确认实际分支，再数每步 collective。

</details>

### 服务接口能验证什么

**火山方舟的 429。** [在线 default 流量](https://docs.volcengine.com/docs/ark/traffic-burst-handling-best-practices?lang=en)按 RPM、TPM 与并发检查，在途覆盖排队、传输、计算和回传。按[上线 FAQ](https://docs.volcengine.com/docs/ark/go-live-faq?lang=zh)用 `error.code` 区分配额 `ModelAccountTpmRateLimitExceeded` 和 Seed 2.0 起的突发保护 `RequestBurstTooFast`。固定总量，对比平滑与集中到达，合并重试等待。接口无法证明 worker 已满。

<details>
<summary>方舟缓存字段、OpenAI 与 Fireworks 的服务边界</summary>

[方舟缓存约定](https://docs.volcengine.com/docs/ark/context-cache?lang=zh)中，`prompt_cache_key` 可改善路由亲和。Chat 读取 `usage.prompt_tokens_details.cached_tokens`，Responses 读取 `usage.input_tokens_details.cached_tokens`，Batch Chat 的固定零值不能拿来估计未命中率。[ServingKit](https://docs.volcengine.com/docs/vke/servingkit-overview?lang=en) 公开支持多种推理引擎和 P/D 分离，未据此认定[方舟或豆包](../../organizations/ByteDance.md)使用某个开源调度器。

**厂商所说的优先，保护哪一段？** [OpenAI 的生产负载均衡说明](https://openai.com/index/gpt-5-6-frontier-intelligence-efficiency/)把跨地域容量和加速器选址、集群内按负载和上下文及缓存分流、实例内工作划分分开。它没有披露队列次序。[Fireworks Flex 与 Spot 的正式服务说明](https://fireworks.ai/blog/flex-spot-generally-available)则直接区分请求与会话。Flex 不抢占已运行的请求，Spot 在容量紧张时优先已有会话，新会话可能要等。用 `service_tier: "spot"` 回放时，分别统计新会话首次放行、按 `Retry-After` 重试的总等待和续轮 TTFT。续轮优先不能推导出 KV 常驻。

</details>

<details>
<summary>亲和与命中的差别 · FastDeploy、xLLM、RTP-LLM 与 MiniMax</summary>

**“命中”是选回原副本，还是设备已有可读的 KV？** 对照相同会话的两轮请求，分别记录路由时的估计、实际落到的 rank 和少做的 prefill token。

- 百度 [FastDeploy Go Router](https://github.com/PaddlePaddle/FastDeploy/blob/d923caf15e1eb0da8e2efd75b0152e65cefeeddd/docs/online_serving/router.md#L297-L298) 的 [`cache_aware`](https://github.com/PaddlePaddle/FastDeploy/blob/d923caf15e1eb0da8e2efd75b0152e65cefeeddd/fastdeploy/golang_router/internal/scheduler/handler/prefill_cache_aware.go#L57-L132) 先看负载。[绝对差和相对差同时超阈](https://github.com/PaddlePaddle/FastDeploy/blob/d923caf15e1eb0da8e2efd75b0152e65cefeeddd/fastdeploy/golang_router/internal/scheduler/handler/prefill_cache_aware.go#L136-L160)时退到 `process_tokens`，否则结合估计前缀命中和负载选 P。选定即记录前缀，[会话命中计数](https://github.com/PaddlePaddle/FastDeploy/blob/d923caf15e1eb0da8e2efd75b0152e65cefeeddd/fastdeploy/golang_router/internal/scheduler/handler/prefill_cache_aware.go#L236-L254)只检查同一 session 是否回到上次的 worker。即使期间驱逐了全部 KV，这个计数也可能增加。
- 京东 [xLLM Service](../../organizations/JDCloud.md) 的 CAR 无法指定实例内 DP rank。[估算复用](https://github.com/xLLM-AI/xllm/blob/04c69b073a55be1086e8a439ec6296c52a385e82/xllm-service/xllm_service/scheduler/loadbalance_policy/cache_aware_routing.cpp#L34-L79)时只采信当前实例且已同步的记录，按设备命中和加权的 host-only 命中计算，取各 rank 最小值。缺任一 rank 时[按零收益选 P](https://github.com/xLLM-AI/xllm/blob/04c69b073a55be1086e8a439ec6296c52a385e82/xllm-service/xllm_service/scheduler/loadbalance_policy/cache_aware_routing.cpp#L152-L178)，D 另看显存缓存占用和队列。
- 阿里 [RTP-LLM 技术报告](https://arxiv.org/abs/2611.00967)与[原 TCP 实现](https://github.com/alibaba/rtp-llm/blob/efb58012fff299698b13dea3d86b8d7884536d69/rtp_llm/cpp/cache/connector/p2p/transfer/tcp/TcpTransferService.cc#L123-L137)留作历史资料。原链接本次返回 404，[同一提交的第三方存档](https://github.com/macrogrants/alibaba-rtp-llm/blob/efb58012fff299698b13dea3d86b8d7884536d69/rtp_llm/cpp/cache/connector/p2p/transfer/tcp/TcpTransferService.cc#L123-L137)可核对 D 端排队超时、取消和拷贝失败分支，只有拷贝成功才回报完成。Program 级约定见 [Frontiers](../../frontiers/README.md)。

**在闭环任务里改 P/D 比例。** MiniMax M4 的 [技术报告 §§3.3.4–5、6.4](https://github.com/MiniMax-AI/MiniMax-M4/blob/d9eb072eccf724f68ad96c53d0a57cd887d4843c/docs/MiniMax_M4_Technical_Report.pdf) 区分低并发降延迟的 Fast MegaEngine 与预测工具返回和剩余轨迹的 Forge。[Forge V2.0](https://www.minimax.io/blog/forge-v2) 与 M4 §6.4.1 披露预捕获角色状态、预留虚拟映射与按需映射物理内存，预测节省超过切换成本才改角色。权重重分片仍有代价，策略权重变化后旧 KV 失效。这里是闭环 RL 容量案例，无法据此推出通用在线服务收益。见[架构图解](../../organizations/MiniMax.md#minimax-m4--modelsystemhardware-co-design-2026-12-04)。

</details>

<details>
<summary>英文对照 · MiniMax 技术报告、跨专题入口与 SAGE 问题</summary>

**MiniMax M4 (Dec 2026; [technical report §§3.3.4–5, 6.4](https://github.com/MiniMax-AI/MiniMax-M4/blob/d9eb072eccf724f68ad96c53d0a57cd887d4843c/docs/MiniMax_M4_Technical_Report.pdf)).** Fast MegaEngine handles sparse-concurrency latency; Forge forecasts tool returns and remaining trajectories, reserves role-specific virtual mappings, and changes P/D roles only when projected savings exceed switching cost. Weight resharding still matters; across policy weights prior KV is invalid. The closed-loop RL capacity case is disclosed evidence, not an open router or a general online-serving result. [Architecture map](../../organizations/MiniMax.md#minimax-m4--modelsystemhardware-co-design-2026-12-04).

Cross-topic reading: [Decoding](../decoding-acceleration.md) for verification policy; [Kernels](../kernels-compilers.md) for compiler transforms; [Distributed](../distributed-serving.md) for graph startup/failover (Foundry/EEP). Keep paper ownership unchanged.

**Companion problems:** the public [SAGE Workbench SLO topic](https://workbench.sage.org.ai/#/topics/slo-inference-execution) traces client clocks and device execution through mixed batches, graph padding, I/O and host launch gaps; [P/D disaggregation](https://workbench.sage.org.ai/#/topics/pd-disaggregation) separates pairing, admission, queue policy and recovery. These are reading routes, not version support claims.

</details>

**继续排查。** [SAGE 的 SLO 专题](https://workbench.sage.org.ai/#/topics/slo-inference-execution)从客户端时钟追到混批、补位、I/O 和提交空档，[P/D 分离专题](https://workbench.sage.org.ai/#/topics/pd-disaggregation)区分配对、准入、排队和恢复。验证策略看[解码加速](../decoding-acceleration/industry.md)，变换与融合看[算子与编译](../kernels-compilers/industry.md)，图启动和故障切换（Foundry、EEP）看[分布式服务](../distributed-serving/industry.md)。这些入口用于比较机制，版本支持以上游代码为准。

相关专题入口 · [解码加速](../decoding-acceleration.md) · [算子与编译](../kernels-compilers.md) · [分布式服务](../distributed-serving.md)
