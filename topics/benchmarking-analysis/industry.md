# 评测与系统分析 · 工业实现

[← 专题入口](../benchmarking-analysis.md) · [组织与固定平台](platform.md) · [研究问题与论文](papers/README.md)

[固定平台实验](platform.md#固定平台实验) · [问题速查](papers/README.md#问题速查)

**压测目标到达率相同，服务端为什么看到两种流量，达标率该用哪个分母？**

## Overview & principles

同一份计划，四个时刻。请求定在 0 ms，15 ms 才建任务，40 ms 拿到名额并开始计时，80 ms 读到首个输出事件。压测报 **40 ms**，补回客户端等待是 **65 ms**，从计划算却要 **80 ms**。以 70 ms 为限，前两种算法都会放过这次迟到。先确定用户从何时开始等，再看哪段值得优化。

[追一条请求](#从输入样本到首个可见文本) → [选择到达过程](#从压测的到达过程读起) → [核验负载](#trace-要保留哪一种因果关系) → [逐项判分](#请求都达标了吗先还原联合分布再选择分母) → [对齐日志](#把-clientengine-与设备日志对齐) → [复核瓶颈](#先分清变慢的三种原因再开-profiler) → [企业对照](#industry-practice--engineering-developments)

<details>
<summary>比较前先定交付单位、工作量与观察窗</summary>

先选业务交付单位。补全服务关心一次请求何时出字，工具会话关心依赖完成后整项任务能否按期交付。前者可按外部时刻发起，后者要让前一轮结果决定后续请求。客户端设了并发上限，即使回放器按时创建任务，服务端也可能只看到按上一批完成速度放行的请求。

| 想回答的问题 | 先取的证据 | 还要补的对照 |
|---|---|---|
| 提交的工作相同吗？ | 真实 trace 给出到达、长度、会话或块身份。回放后另存实际输入 ID 摘要、发出时刻、完成原因与输出长度。 | 对齐模型、模板、采样、精度、缓存状态和硬件拓扑，单列失败与未发送。 |
| 哪一步变快？ | 微基准隔离单个方法或算子，逐步 trace 说明哪个 rank 在等谁。 | 匹配生产形状、核实实际分支及回退，找出未被并行工作遮住的时间。 |
| 能承载多少流量？ | 仿真筛配置，固定到达流的端到端测量给出质量通过且联合达标的请求数。 | 同时报每秒达标数、计划请求达标比例、排空时间。先做同配置 A/A，再比较改动前后。 |

Systems analysis connects workload, hardware, execution traces and observable latency/throughput/quality. Separate microbenchmarks, production traces, simulation and end-to-end serving; identify what is actually on the critical path.

</details>

## Open-source ecosystem

### 从输入样本到首个可见文本

从 [vLLM-Ascend 的在线示例](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/developer_guide/performance_and_debug/performance_benchmark.md#L113-L142)进入。客户端仍是 `vllm bench serve`，设备分支在服务端。以下沿 [vLLM v0.32.0](https://github.com/vllm-project/vllm/tree/5df63a7203cdb9328d824a27b682e77c7b9928be) 的 Python 客户端和 [vLLM-Ascend v0.32.0rc1](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/community/versioning_policy.md#L20-L26) 走一次单提示、`n=1`、流式 `/v1/completions` 的普通采样。910B2 走 A2，配套 CANN 9.2.1、PyTorch 2.10.0、torch_npu 2.10.0.post7。[上游版本差异](#上游与跨平台资料)单列。

| 跟着请求 `runA-7` 走 | 在哪里停下来查 |
|---|---|
| 样本 → HTTP | 对照 [`SampleRequest`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/datasets/datasets.py#L73-L91) 和[最终请求体](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/lib/endpoint_request_func.py#L206-L225)。文本要核对服务端分词，预分词输入要核对 ID 顺序。另存计划时刻和实际请求头发送时刻。 |
| 前端 → 队列 | `x-request-id` 对应响应 `cmpl-runA-7`。第一个提示的外部 ID 再加 `-0`，引擎默认[再加随机后缀](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/input_processor.py#L353-L371)。按运行、原行号、尝试号留映射，查入队、首次调度和抢占。 |
| 调度 → 设备 | 一条长输入可跨多步，一步可混入别人的 decode。按内部 ID 读[本步 token 预算的分配结果](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/output.py#L232-L255)，再跟同一批到 [NPUWorker](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/worker.py#L874-L908)。回收异步结果时要配回原批。 |
| 设备 → 用户 | [输出处理器](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/output_processor.py#L761-L805)做反分词和停止检查。记录首个非空 `choices` 列表、首段可见正文、最后一次输出和协议结束。前两个事件能相隔很久。 |

<details>
<summary>核对 tokenizer、特殊 token 与实际输入长度</summary>

`random` 的 [ID → 文本 → ID](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/datasets/datasets.py#L723-L764) 可能改变长度。固定版只有 [random 与 prefix_repetition](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L2164-L2170) 会调用[服务端对齐](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L81-L153)。首条为字符串才探测 `/tokenize`，显式不加特殊 token。首条等长或探测失败就整批返回。发现不符才逐项检查，过长的截断再反分词，短的和单项异常的保留。CPU 用假接口验证。每行目标均为 2，首行实际为 2，第二行实际为 4，只探测一次，第二行原样保留。仅将首行改为 3，两行都进入截断和反分词。把首行探测改成抛错，又整批跳过。

[CompletionRequest](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/openai/completion/protocol.py#L117-L123) 默认允许加特殊 token。[OnlineRenderer](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/renderers/online_renderer.py#L700-L750) 构造 [tok_params](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/openai/completion/protocol.py#L289-L300)，[异步渲染](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/renderers/base.py#L712-L736) 区分文本与已有 ID 的输入，再做后处理。`timed_trace` 直接交 ID。对照输入摘要和 [首片回显](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/openai/completion/serving.py#L363-L381)，把截断与特殊 token 差异单列。客户端先拿样本长度，读到[末包 `usage.prompt_tokens`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/lib/endpoint_request_func.py#L272-L278) 才用返回值覆盖。只看 `input_lens` 无法确认来源。

</details>

<details>
<summary>沿源码核对六处打点、请求 ID 和明细数组</summary>

1. **认出同一条请求。** [`BenchmarkServingSubcommand.cmd`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/cli/benchmark/serve.py#L5-L22) 进 [`main_async`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L2003-L2010)。`--dataset-name timed_trace` 让 [`get_samples`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/datasets/datasets.py#L2274-L2283) 交给 `TimedTrace.sample`，填入 [`SampleRequest`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/datasets/datasets.py#L73-L91) 的 `prompt`、`prompt_len`、`expected_output_len`、`timestamp` 与 `request_id`。例如 [`--request-id-prefix runA-`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L1831-L1837) 的第 8 行得到 `runA-7`。保留原始行号，重排或重试时另存逻辑 ID 到尝试 ID 的映射。
2. **看请求何时真正进入计时。** [`benchmark`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L1025-L1081) 消费 `get_request`，合并逐请求参数，创建 `RequestFuncInput` 和异步任务。[`limited_request_func`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L969-L985) 拿到并发名额才调用后端。后端在 [`session.post` 前](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/lib/endpoint_request_func.py#L226-L235)记录 `start_time`。若计划到达、建任务前、函数打点、首个 `choices` 分别为 0、15、40、80 ms，明细 `queue_times` 为 25 ms，内置 TTFT 为 40 ms。补回等待仍只有 65 ms，从计划算是 80 ms。70 ms 的门槛下，结论会翻转。
3. **把前端 ID 接到引擎。** 客户端写 [`x-request-id`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/lib/endpoint_request_func.py#L139-L146)，服务端[优先读请求头](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/serve/engine/serving.py#L133-L142)，生成[响应 ID](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/openai/completion/serving.py#L141-L146) `cmpl-runA-7`，再[按提示索引](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/openai/completion/serving.py#L177-L210)把 `cmpl-runA-7-0` 传给 `generate`。[`InputProcessor.assign_request_id`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/input_processor.py#L353-L371) 保留 `external_req_id`，默认再加 8 位随机后缀作为内部 ID。查日志先确认代理是否保留请求头，不能用响应 ID 对所有层做全等匹配。
4. **看这一批究竟做了多少工作。** [`Scheduler.add_request`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L2630-L2647) 在开启统计时记 `QUEUED`。[`schedule` 先取单调时间](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L624-L634)，[准入时记 `SCHEDULED`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L1345-L1357)。读 [`SchedulerOutput`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/output.py#L232-L255) 的 `num_scheduled_tokens[req_id]` 和 `scheduled_spec_decode_tokens`。`scheduled_cached_reqs` 表示 worker 已有请求资料，不能用来算前缀命中。实际 prefill 来源看 [`PromptTokenStats`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/metrics/stats.py#L441-L468) 的本地计算、本地命中和外部 KV，按引擎取[计数器增量](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/metrics/loggers.py#L1260-L1271)。
5. **把批次与输出配回去。** [`EngineCore.step`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/core.py#L657-L687) 提交 `execute_model`，结果为 `None` 时另走 `sample_tokens`，处理取消后才 `update_from_output`。若 [`max_concurrent_batches > 1`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/core.py#L218-L245)，`step_with_batch_queue` 可[先交新批](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/core.py#L717-L731)再[取早先的 future 和配套调度结果](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/core.py#L767-L786)。看[是否产生可发输出](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L2199-L2206)以及 [`EngineCoreOutput.new_token_ids` 与 `events`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L2261-L2284)。一次执行可能没有新 token，也可能一次交付多个。
6. **区分出字、结束与成功。** [`StreamedResponseHandler`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/lib/endpoint_request_func.py#L23-L62) 将字节流还原为消息。[`async_request_openai_completions`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/lib/endpoint_request_func.py#L242-L287) 从首个非空 `choices` 列表到最后一个这样的列表记时，`text` 可以为空，尾部 usage 只更新计数。固定版 HTTP 200 下即使中途出现 `error`，只要先见过 `choices` 且正常读完，仍可能置 `RequestFuncOutput.success=True`。逐条核原始流中的错误、结束原因、`[DONE]`、首段实际文字和最终 token 数，另做质量验收。

**让计时可复算。** 给 `vllm bench serve` 加 `--save-result --save-detailed --goodput ttft:500 tpot:50 e2el:20000`。这里给出[毫秒门槛示例](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L1820-L1830)，[明细数组](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L1287-L1302)用秒，按 `gather` 的任务顺序对齐，没有逐项 ID、计划时刻和原始 SSE。另记 `(run, session, turn, attempt, input_index)`，留存请求侧单调时钟与流式事件。若只剩聚合直方图，就无法补出逐请求联合达标数。

</details>

<details>
<summary>排队或停顿发生在调度、执行还是流式输出</summary>

- **等候准入。** 先查 [token 预算与分块开关](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L1155-L1170)。关掉分块且普通文本超预算时，等待队列可以停在这里。再看 [`allocate_slots`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L1253-L1282)，返回 `None` 则本轮未准入。运行中申请失败时还可能[触发抢占](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L778-L813)，[清零进度并重新排队](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L1585-L1613)。核对后续实际重算和抢占次数，不能只看首次排队。
- **有输出却没发。** [`stream_interval`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/output_processor.py#L249-L256) 取请求和服务设置中较大者。普通 DELTA 输出在[首次、攒够间隔或结束](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/output_processor.py#L317-L346)时放行。即使设 1，[消费者落后时](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/output_processor.py#L53-L84)也可合并。单独把间隔从 1 改成 4，保持输入、生成 ID、实际批次相同，检查引擎输出、服务写出和客户端消息三列时间。仅最后一列拉长，继续查转发、缓冲和解析。
- **ID 已经结束。** [已取消请求的后到输出被忽略](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/output_processor.py#L710-L722)，反分词检测到停止串还可能向引擎[发起中止](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/output_processor.py#L807-L827)。把请求终态和资源释放分别留证。

</details>

### 上游与跨平台资料

以下固定版结论对应上面的 Python 客户端。换服务、客户端、插件时分三次复验。只升级客户端无法补回服务没上报的计时，也不会更换 worker。

<details>
<summary>发布组合、两列服务计时与逐次采集的版本边界</summary>

核查于北京时间 2027-01-01。客户端、引擎、插件分别标版本。[vLLM v0.36.0](https://github.com/vllm-project/vllm/releases/tag/v0.36.0) 与 [vLLM-Ascend v0.35.0rc2](https://github.com/vllm-project/vllm-ascend/releases/tag/v0.35.0rc2) 是各自发布页的版本。后者仍为候选版，[配套表](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/docs/source/community/versioning_policy.md#L20-L29)列 vLLM v0.35.0、CANN `9.3.0_20261222201300` 与 torch_npu `2.13.0.post1+dev20261216`。下文对照 [vLLM `051b29b`](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/benchmarks/serve.py#L2362-L2396)、[Ascend `51133d9`](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/worker/worker.py#L1592-L1633) 两份独立主线快照。早先快照与提案均保留原提交，不能拿它们替换[固定实验平台](../README.md#固定实验平台)。

**升级后沿用同一份分析脚本吗？**

以下两条客户端和 worker 记录中的 `main` 链接指向较早的固定提交。复查新版本时先核实字段是否仍存在。

- vLLM [v0.36.0 客户端](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/vllm/benchmarks/lib/endpoint_request_func.py#L114-L129)把服务端毫秒值转为秒。[v0.36.0](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/vllm/benchmarks/serve.py#L415-L427) 与 [main 快照](https://github.com/vllm-project/vllm/blob/a072c124bf6ad490609466d358139f2653c2b32b/vllm/benchmarks/serve.py#L463-L475)只要有一个有效读数，就输出按请求位置排列的 `server_queue_times`、`server_ttfts`，缺项为 `null`，全缺则两列都没有。需[保存明细](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/vllm/benchmarks/serve.py#L2517-L2533)，[goodput](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/vllm/benchmarks/serve.py#L693-L716)仍用客户端值。

- [vLLM #78857](https://github.com/vllm-project/vllm/pull/78857) 尚未合入，提议给 Rust 客户端的 [多轮明细](https://github.com/vllm-project/vllm/blob/b6f7e8b56ab55921a19b69ccbe6ea04f820441e3/docs/benchmarking/cli.md#L304-L310)加上同名两列，按[实际尝试的轮次](https://github.com/vllm-project/vllm/blob/b6f7e8b56ab55921a19b69ccbe6ea04f820441e3/rust/src/bench/src/output/json.rs#L551-L565)保留 `turn_indices` 和成功标记。作者的合成流中，失败的一轮仍有 0 秒排队、0.061 秒服务端 TTFT，HTTP 503 则两项均缺。先按轮次对齐再筛选成功请求。

- [Ascend v0.35.0rc1 配套 vLLM v0.35.0](https://github.com/vllm-project/vllm-ascend/blob/3f890258a62f558a234ab4d8b8c9bd4c1223eb41/docs/source/community/versioning_policy.md#L20-L28)。该版 [worker](https://github.com/vllm-project/vllm-ascend/blob/4ec488863837a0b4562a6217c302c3fa96652d9f/vllm_ascend/worker/worker.py#L1590-L1622)和 [main 快照](https://github.com/vllm-project/vllm-ascend/blob/3f890258a62f558a234ab4d8b8c9bd4c1223eb41/vllm_ascend/worker/worker.py#L1394-L1426)都能接收单次窗口参数并在新会话开始前更新名称，可依[采集指南](https://github.com/vllm-project/vllm-ascend/blob/4ec488863837a0b4562a6217c302c3fa96652d9f/docs/source/developer_guide/performance_and_debug/service_profiling_guide.md#L62-L65)按会话传 `profiler_kwargs.with_stack`。[新封装](https://github.com/vllm-project/vllm-ascend/blob/3f890258a62f558a234ab4d8b8c9bd4c1223eb41/vllm_ascend/profiler/torch_npu_profiler.py#L100-L125)立即启动失败会向上抛错，延迟启动失败则记录并停止。升级客户端不会改变服务器上已装的插件。

</details>

### 从压测的到达过程读起

**开环**按外部时刻发起，查计划、发出、到达服务的差距。**闭环**等上次操作完成，经过思考或工具时间再继续。目标速率再加并发上限会让到期任务在客户端积压。`--request-rate inf` 加有限名额能测饱和补位，却不会生成真实会话依赖。

**`max_concurrent_requests` 可能高估瞬时并发。** 在同一秒内先后完成两条请求，区间分别为 [0,100) 和 [200,300) ms。[固定版按秒分桶](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L679-L728)和 [v0.36.0](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/vllm/benchmarks/serve.py#L738-L785) 的 CPU 复算均报 2，瞬时峰值只有 1。用同一时钟回放每次尝试的开始与结束，按半开区间扫描，同一时刻先减后加。若要量连接占用，结束取 EOF 或断开，另留等待名额的区间。

<details>
<summary>vLLM 速率、文件时间、探针与预热盐的回退</summary>

**先决定谁控制到达。** 外生负载测供给能否跟上需求，保留每个计划到达时刻，核对每秒计划数、实际发出数、服务端收到数与积压。固定并发测已有用户持续占用名额时的完成能力，要记录前驱和思考时间。`--request-rate inf` 只消除按速率生成的等待，叠加并发上限后，客户端名额随完成释放。[主线的两条路径](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/benchmarks/serve.py#L550-L617)仍由 `self_timed` 分流，按 trace 计时优先于速率和 ramp。

- **固定平台的客户端到达。** [到达生成器](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L454-L516)在不使用 trace 时间戳、有限固定速率、无 ramp 且累计间隔非零时，将末次计划到达缩放至请求数除以目标速率。`burstiness=1` 的原始间隔服从指数分布，仍要另存缩放后的计划时刻。[保存逐请求明细](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L2380-L2397)用 `--save-result --save-detailed`。[`start_times - queue_times`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L1290-L1298)逐项只能还原创建任务前的时刻。生成器用 `time.time()` 排程，任务和请求用 `perf_counter()` 计时。重算计划到达延迟时，在生成器起点另记单调时钟，再加计划偏移。
- **同一份 Mooncake 文件会变成多长的输入？** 固定版 [CLI 示例](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/docs/benchmarking/cli.md#L1089-L1112)用 `--dataset-name timed_trace --timed-trace-chunk-hash-size 512 --timed-trace-sec-multiplier 0.001`。[FAST’25 首个示例](https://github.com/kvcache-ai/Mooncake/blob/c5a92b45bc43b2b14cfd11b2081f07e5b292df92/FAST25-release/README.md#L31-L55)有 14 个 hash、6,955 个输入 token、时间戳 27,482 ms。误用[默认值 16 和 1](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/datasets/datasets.py#L1689-L1710)只生成 224 token，计划时刻也变成 27,482 秒。[展开器](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/datasets/datasets.py#L1480-L1511)不补缺块，按 hash 和本段实际长度生成词表内的合成 ID。跨进程只锁 `--seed` 仍可能因 Python 字符串 `hash()` 改变内容，另固定 `PYTHONHASHSEED`、tokenizer 并比对 ID 摘要。
- **到达时间相同，冷缓存也相同吗？** `timed_trace` [限 `vllm` / `openai` completions 后端，设 `ignore_eos`，默认按文件计时](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L2141-L2162)，按[文件行序与相对秒数](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/datasets/datasets.py#L1549-L1576)发起，过期的目标[不再等待](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L498-L516)。`--no-self-timed` 才改用生成器的速率。默认 `--request-rate inf` 时，即使 trace 有明确到达间隔，[含等待的 E2EL 汇总](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L1318-L1327)仍不会生成。若开启[就绪检查或预热](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L843-L917)，它们会复用首条输入，可能提前填入前缀。记录两项设置和首轮实际命中，冷缓存对照需在预热后确认前缀已清空。

**同一批首条输入，预热会污染测量吗？** [#66701](https://github.com/vllm-project/vllm/pull/66701) 之后，[v0.35.0](https://github.com/vllm-project/vllm/blob/4cc0dd4cb95e7cbe783e2532778520cfda95b914/vllm/benchmarks/serve.py#L934-L958) 和 [v0.36.0](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/vllm/benchmarks/serve.py#L940-L968) 的就绪请求使用独立 `cache_salt`。[主线判据](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/benchmarks/serve.py#L116-L132)只认 HTTP 400/422 为可能不接受 salt，因而[就绪检查可改发无盐请求](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/benchmarks/serve.py#L980-L1004)。[预热](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/benchmarks/serve.py#L1032-L1055)则要整批无成功且至少有一条被这样拒绝，才无盐重发整批。[上游模拟服务](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/tests/benchmarks/test_serve_cache_salt.py#L81-L100)覆盖了 503 与 400 混合的情况。它只能验证客户端发送的字段，仍须用首条实测的缓存计数确认隔离是否生效。

**低频探针能跟上卡顿吗？** [固定版](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L990-L1009)探针与主请求共用 session，每次应答后再睡一个周期，[计时结束还会等探针退出](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L1081-L1091)。[v0.35.0](https://github.com/vllm-project/vllm/blob/4cc0dd4cb95e7cbe783e2532778520cfda95b914/vllm/benchmarks/serve.py#L1093-L1104)已独立连接，仍是答完再睡。[v0.36.0](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/vllm/benchmarks/serve.py#L1091-L1116) 和[主线](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/benchmarks/serve.py#L1135-L1160)改从本次开始算下一次，且[先结算主流量时长](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/vllm/benchmarks/serve.py#L1188-L1200)。[#74170 的本机模拟](https://github.com/vllm-project/vllm/pull/74170)让主请求占 2 秒，探针目标 20 次/秒、每次延迟 40 ms，改动前后分别收到 22 和 40 次。探针仍串行，若每次耗时超过 50 ms，慢时段仍会少采。连同实际探针间隔和启停探针的对照一起报告。

</details>

<details>
<summary>Ascend 扫 QPS 的进程复用与就绪失败</summary>

**每档 QPS 都是冷启动吗？** 昇腾仓库的 [`serving-tests.json`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/benchmarks/tests/serving-tests.json#L30-L53) 为 Qwen3-8B 列出 1、4、16、`inf`，每档 200 条 ShareGPT。[固定版 `run_serving_tests`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/benchmarks/scripts/run-performance-benchmarks.sh#L209-L270) 每个用例只启动一次服务，再逐档调用 `vllm bench serve --save-result`。同进程会延续编译、分配器及可能存在的缓存状态。该例还写了 `load_format=dummy` 和 `disable_log_stats`，[随机权重](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/benchmarks/README.md#L46-L50)不支持质量判定，[关闭统计](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/docs/features/per_request_metrics.md#L60-L69)也与 `--enable-per-request-metrics` 冲突。要看首字分解，先换真实权重并开启统计。按版本核对参数能否被接受，另存各档的退出码、有效样本数和最终命令。

[旧版就绪检查](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/benchmarks/scripts/run-performance-benchmarks.sh#L56-L71)只看固定端口 curl 的退出状态，HTTP 500 也可能被放行，超时后仍会进入扫速率循环。[#24355](https://github.com/vllm-project/vllm-ascend/pull/24355) 合入后，[rc2](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/benchmarks/scripts/run-performance-benchmarks.sh#L73-L94) 和[主线](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/benchmarks/scripts/run-performance-benchmarks.sh#L235-L297)检查启动 PID、配置端口与 HTTP 错误，失败时中止该测试。两版脚本均含[按进程名清理](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/benchmarks/scripts/run-performance-benchmarks.sh#L100-L110)，在共享机上只取用例和[单独的 CLI](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/docs/source/developer_guide/performance_and_debug/performance_benchmark.md#L105-L146)，不要整段运行。

</details>

<details>
<summary>SGLang 的时间原点、占位历史与前驱依赖</summary>

下条 SGLang 回放说明对应早期生成器。后文另列 v1.0.1 的时间原点与多轮调度。

- **SGLang：文件里叫会话，压测是否真的等待回复？** [生成器选择](https://github.com/sgl-project/sglang/blob/dc392032c2813fa5141842e34a98eb73f4836165/python/sglang/benchmark/serving.py#L1569-L1591)中 native `sglang` + Mooncake 读取毫秒时间戳并忽略 `--request-rate`；[`--mooncake-num-rounds` 的实现](https://github.com/sgl-project/sglang/blob/dc392032c2813fa5141842e34a98eb73f4836165/python/sglang/benchmark/datasets/mooncake.py#L63-L124)按原始记录的开始时间到达，却将该记录的各轮连续发出，用占位的 `story` 补历史，而不等待前一轮真实回复。它适合构造共享前缀的 burst，不是闭环工具会话。普通 [rate 模式](https://github.com/sgl-project/sglang/blob/dc392032c2813fa5141842e34a98eb73f4836165/python/sglang/benchmark/serving.py#L1091-L1131)才按有限 rate 采样指数间隔；并发上限可以让实际 HTTP 发送落后。

**拿两行 trace 检查时间原点。** 构造两行毫秒时间戳，按 `28482, 27482` 排列。固定版 vLLM 逐行读、乘 0.001，从回放起点等到 28.482 秒才交出首条，第二条已过期，紧接着交出。[SGLang v1.0.1](https://github.com/sgl-project/sglang/releases/tag/v1.0.1) 的 [`MooncakeDataset.load`](https://github.com/sgl-project/sglang/blob/48602b700b00aab999a28a1925c8012bec4c604a/python/sglang/benchmark/datasets/mooncake.py#L33-L47)先取文件前 N 条，[再排序并减去最早时间](https://github.com/sgl-project/sglang/blob/48602b700b00aab999a28a1925c8012bec4c604a/python/sglang/benchmark/datasets/mooncake.py#L60-L81)，`slowdown_factor=1` 时目标为 0 和 1 秒。[主线](https://github.com/sgl-project/sglang/blob/59d352c8f45f7dbe1ce26663219679e6038f7486/python/sglang/benchmark/datasets/mooncake.py#L63-L96)将每个 hash 拼入带 128 个 `hi` 的文本，再套模板。相同文件可能同时换了请求次序、首条空闲和上下文长度。此例用模拟时钟和替代 tokenizer 做了 CPU 函数检查，只比较生成器交出样本的顺序，不含 HTTP 或引擎排队。

[`sglang.benchmark.serving` 已转发](https://github.com/sgl-project/sglang/blob/48602b700b00aab999a28a1925c8012bec4c604a/python/sglang/benchmark/serving.py#L1-L21)到 [`python -m sglang.benchmark.server_traffic`](https://github.com/sgl-project/sglang/blob/59d352c8f45f7dbe1ce26663219679e6038f7486/docs/docs/developer_guide/benchmark_and_profiling.mdx#L41-L52)。看 [`is_multi_turn` 与 semaphore](https://github.com/sgl-project/sglang/blob/48602b700b00aab999a28a1925c8012bec4c604a/python/sglang/benchmark/server_traffic.py#L257-L284) 的嵌套关系。Mooncake 单条记录的多轮作为独立任务竞争名额。若要让回复影响下一轮，按[文档](https://github.com/sgl-project/sglang/blob/48602b700b00aab999a28a1925c8012bec4c604a/docs/docs/developer_guide/server_traffic.mdx#L101-L101)用 `--dataset-name agentic-trace --backend sglang-oai-chat`，[加载器](https://github.com/sgl-project/sglang/blob/48602b700b00aab999a28a1925c8012bec4c604a/python/sglang/benchmark/datasets/agentic_trace.py#L78-L100)取每轮新增消息，[`wrap_multi_turn_request_func`](https://github.com/sgl-project/sglang/blob/48602b700b00aab999a28a1925c8012bec4c604a/python/sglang/benchmark/server_traffic.py#L190-L234) 在同一个并发名额内逐轮等待并追加 `output.generated_text`。这能让历史随回复改变，后续工具输入仍取自文件。要比较同一个模型调用，须检查两组历史是否已分叉。

</details>

<details>
<summary>更换负载生成器时复核 TensorRT-LLM、MLPerf Inference 与 Endpoints</summary>

- **TensorRT-LLM：同一个 seed 能固定哪些工作？** `v1.4.0rc8` 的 [`prepare-dataset` 示例](https://github.com/NVIDIA/TensorRT-LLM/blob/6ba5e9afb4141286f446130a23bc160ba1f149e5/docs/source/developer-guide/perf-analysis.md#L170-L176)把长度标准差都设为 0，观察不到[输入与输出长度分用种子](https://github.com/NVIDIA/TensorRT-LLM/blob/6ba5e9afb4141286f446130a23bc160ba1f149e5/tensorrt_llm/bench/dataset/prepare_synthetic_data.py#L63-L121)的变化。有离散度时，正态与均匀生成器用 `seed + 1` 抽输出长度（正态路径按 2³² 取模），旧数据集与新生成的请求未必相同。另一个变量是停止条件。12 月 23 日合并的 [`resolve_end_id`](https://github.com/NVIDIA/TensorRT-LLM/blob/6f58e1579976bd2d37d67215fa41b2af7070bcfc/tensorrt_llm/bench/benchmark/utils/general.py#L211-L225)在未显式指定结束 ID 时，投机路径遵守 EOS，普通路径忽略 EOS。[服务压测](https://github.com/NVIDIA/TensorRT-LLM/blob/6f58e1579976bd2d37d67215fa41b2af7070bcfc/tensorrt_llm/serve/scripts/benchmark_serving.py#L1070-L1077)无法判断服务端是否启用投机时仍遵守 EOS。比较前保存实际请求对、结束原因和生成长度。
- **MLPerf Inference 和 Endpoints 量的是什么？** 传统 [LoadGen](https://github.com/mlcommons/inference/blob/a2d775dfc1a7a770f89ad32a179c4f7645e1f7e8/loadgen/README.md) 的 [Server 与 Offline 规则](https://github.com/mlcommons/inference_policies/blob/d3eba2f21026d868ad65cdcad2bb81e4a17ce3d3/inference_rules.adoc#L138-L146)分别用 Poisson 到达和一次提交全量样本。固定版本、模型与质量档、division、scenario 和系统规模。[Endpoints v1.0](https://docs.mlcommons.org/endpoints-submission-docs/understand/what-is-mlperf-endpoints/) 的 Agentic 图另用[完成轮次的输出 token 总和除以轮次耗时之和](https://github.com/mlcommons/endpoints_policies/blob/c0466b21235c311a508633c9e82d5790554e69cb/endpoints_rules.md#L1304-L1308)，排除工具执行时间。纵轴 `system_tps` 除以整段墙钟时间。两轴都不能回答多少任务按期完成。[客户端报表](https://github.com/mlcommons/endpoints/blob/719746338d2e05b56ebe784dd601458190cba2d8/src/inference_endpoint/metrics/report.py#L622-L635)在有失败或主计数缺失时留空 `e2e_avg_interactivity`。[反例](https://github.com/mlcommons/endpoints/blob/719746338d2e05b56ebe784dd601458190cba2d8/tests/unit/metrics/test_report_builder.py#L308-L325)中两条请求各耗 1 和 9 s，仅成功者产出 100 token，不能拿混合耗时算成 10 tok/s。

</details>

### Trace 要保留哪一种因果关系？

**最小反例。** 原 trace 第 1 轮 0 ms 发出、100 ms 完成，第 2 轮 300 ms 发出。目标端第 1 轮若变成 360 ms，独立请求的固定到达仍在 300 ms 发送；有依赖的 `timestamp` 最早 360 ms，`idle_gap` 则在 560 ms。三者对 queueing、活跃会话数和 warm KV 的压力不同；要先说明要复现什么才有资格比较。

<details>
<summary>从 BurstGPT、Azure、Copilot、Mooncake、OTel 或 Weka 选回放器</summary>

| 输入与回放 | 能保留 | 不能据此推出 |
|---|---|---|
| [BurstGPT 请求日志](https://github.com/HPMLL/BurstGPT/blob/main/README.md) | 到达时间、请求和响应长度、状态等生产分布，用于外生波动 | 原始 prompt、prefix identity、逐轮依赖；相同长度不代表相同 KV |
| 微软 [Azure 2024](https://github.com/Azure/AzurePublicDataset/blob/77ed9f007086c68a9780a2091a1259523fef508d/AzureLLMInferenceDataset2024.md#L20-L34) 与 [GitHub Copilot 2026](https://github.com/Azure/AzurePublicDataset/blob/77ed9f007086c68a9780a2091a1259523fef508d/GitHubCopilotCodingAgentDataset2026.md#L3-L11) | 前者给调用时间及输入、输出长度。后者为 6 月 1–7 日非企业用户会话样本，[数据卡](https://github.com/Azure/AzurePublicDataset/blob/77ed9f007086c68a9780a2091a1259523fef508d/analysis/GitHubCopilotCodingAgents/DATASET_CARD.md#L30-L53)区分 301,026 个会话、9,310,255 次 LLM 调用和 7,767,261 个工具批次。[同轮内按 `request_id → message_id` 关联](https://github.com/Azure/AzurePublicDataset/blob/77ed9f007086c68a9780a2091a1259523fef508d/analysis/GitHubCopilotCodingAgents/schema.json#L10-L48)，保留 `UserCancel` 和工具失败 | 用 `tool_batches[].duration_ms` 看批次墙钟，直接相加工具时长可能重复计重叠。`cached` 只给数量，[无原文与工具结果](https://github.com/Azure/AzurePublicDataset/blob/77ed9f007086c68a9780a2091a1259523fef508d/GitHubCopilotCodingAgentDataset2026.md#L72-L79)，只能按元数据建模，不能重做任务质量评测 |
| [Mooncake FAST’25 发布说明](https://github.com/kvcache-ai/Mooncake/blob/c5a92b45bc43b2b14cfd11b2081f07e5b292df92/FAST25-release/README.md#L17-L57) + [GuideLLM Mooncake 模式](https://github.com/vllm-project/guidellm/blob/0cb73f86ceee5647fe4949db62185035638706a8/docs/en/guides/trace_replay.md#L85-L98) | 两份真实 trace 保留采样窗口内相对到达毫秒、长度与共享的 512-token prefix block ID；第三份 synthetic 的到达是 Poisson 生成。记录具体文件，不混用更早的 arXiv 单文件 | GuideLLM 每行独立、同一 `copies` pass 内共享重映射 ID；既不复现工具依赖，也不证明目标引擎已分配或读取同一物理 KV |
| [GuideLLM 多轮调度](https://github.com/vllm-project/guidellm/blob/0cb73f86ceee5647fe4949db62185035638706a8/src/guidellm/benchmark/profiles/replay.py#L23-L40)与 [OTel 输入分组](https://github.com/vllm-project/guidellm/blob/0cb73f86ceee5647fe4949db62185035638706a8/src/guidellm/data/deserializers/trace_otel.py#L621-L650) | 有前驱、时间及 duration 的输入可分别保留原定时刻或完成后的空闲。对于逐 span 一行的 OTel 文件，只有相邻的相同 `trace_id` 才归为同一会话 | 交错输入 A,B,A 会形成三个会话；[上游测试](https://github.com/vllm-project/guidellm/blob/0cb73f86ceee5647fe4949db62185035638706a8/tests/unit/data/deserializers/test_trace_otel.py#L591-L620)覆盖此例。先分组/核对服务调用数；工具 span 不作为请求发送，回放成功不等于重跑任务成功。[dispatch delay](https://github.com/vllm-project/guidellm/blob/0cb73f86ceee5647fe4949db62185035638706a8/docs/en/guides/metrics.md#L242-L258)还需拆分前驱未完成与前驱完成后仍未发出；`users/concurrent` 没有独立的开放到达目标，勿照搬这项解释 |
| [AIPerf v0.15.0 的 Weka 回放](https://github.com/ai-dynamo/aiperf/blob/d0bc7f36a578db20ecffea175d90e47e1e77b519/docs/tutorials/weka-trace.md#L87-L124) | `--agentic-replay-lifecycle finite` 让每条根轨迹只进入一次。以各自首次 HTTP 请求为时间原点，后续既受相对时刻限制，也要等前驱事件。[后台子树排空](https://github.com/ai-dynamo/aiperf/blob/d0bc7f36a578db20ecffea175d90e47e1e77b519/src/aiperf/timing/strategies/agentic_replay.py#L405-L439)才把并发名额交给下一条轨迹 | Weka 的部分跨流依赖由时间戳推断。客户端收到响应体 EOF 与模型提交末 token 是两个事件。该模式不允许预热、按时长截断或循环补样，不能直接拿来估算稳态容量 |
| [TraceLab cache accounting](https://github.com/uw-syfi/TraceLab/blob/5c6550b0d08beff983e9159fe2575e7a2334c8c1/docs/prompt_cache_accounting.md) 与 [Nixon 等的 FreeInference 负载分析 §7](https://arxiv.org/html/2612.11778v1) | 前者核对各提供方已缓存和新增 token 的口径。后者比较 benchmark agent 与真人驱动会话的长间隔和上下文增长 | `prefix_tokens` 计数不能恢复共享块身份。按 16-token 块模拟，在文中重算和存储单价下，15 分钟时基础设施成本最低，为 1 分钟 TTL 的 0.42 倍。见 [FreeInference §6.3 图 11b](https://arxiv.org/pdf/2612.11778v1#page=9)（PDF 第 9 页，对应 HTML 图 10b）。PDF 图 10 比较重算量与存储开销。换设备或价格需重新估算 |

**选择 BurstGPT 样本。** [v2.0 文件说明](https://github.com/HPMLL/BurstGPT/blob/d895a53bb7b8ec137d0d2fe203b335835a78c10a/README.md#L23-L48)区分含失败和 `without_fails` 版本，[六份 CSV 的表头](../../communities/research-labs.md#过滤失败以后峰值还是同一秒吗)并不相同。第 1、2 组的原始版和去失败版都只有 6 列，只有第 3 组的两份文件有 `Session ID` 和 `Elapsed time`。提交时间以秒计，第 3 组的耗时也以秒计，覆盖完整回复。去掉零响应失败记录会改变到达率。会话归组不能恢复原始 prompt、共享的 KV 或显式前驱，完整耗时也无法拆成 TTFT 和逐 token 间隔。

**刚开始压测时，哪些会话占着并发名额？** 假设长短会话数量相同，每条分别占用 90 秒和 10 秒。按条数等概率抽取时，初始约一半名额给长会话，长期却约占九成。AIPerf [#1779](https://github.com/ai-dynamo/aiperf/pull/1779) 合并的 [`--trajectory-start-weighting`](https://github.com/ai-dynamo/aiperf/blob/c00e6c7ed98403fb424166fbc6f0b70887d90c55/docs/benchmark-modes/trajectory-start-weighting.md#L7-L19)只改变初始抽样，默认关闭。[有放回抽样](https://github.com/ai-dynamo/aiperf/blob/c00e6c7ed98403fb424166fbc6f0b70887d90c55/src/aiperf/timing/trajectory_source.py#L661-L740)可按可选起点数或相应的 `max_tokens` 总量加权，后者可能只是输出上限，且漏掉工具等待。需启用 cache bust 或允许重复使用数据集，[不能与 finite 同用](https://github.com/ai-dynamo/aiperf/blob/c00e6c7ed98403fb424166fbc6f0b70887d90c55/src/aiperf/timing/trajectory_source.py#L285-L299)。

</details>

**请求数没变，输入却只剩 3%。** [Mooncake FAST’25](https://github.com/kvcache-ai/Mooncake/blob/c5a92b45bc43b2b14cfd11b2081f07e5b292df92/FAST25-release/README.md#L17-L55) 每个 hash 代表 512 个 token，时间单位为 ms。把块长错设为 16，Conversation 和 Tool & Agent 只保留 3.19% 和 3.23% 的输入。正确展开后，前者有 99.92% 的请求具备候选前缀，按 token 算只占 37.33%。[复算三份原始文件](platform.md#真实负载回放)后，还得核对服务实际跳过的计算。

<details>
<summary>三份 trace 的请求、token 分母及每秒突发</summary>

**Mooncake 的请求分母和 token 分母。** 对 [官方 FAST’25 trace](https://github.com/kvcache-ai/Mooncake/tree/ebb4dc703813154d759bf7db4d5484a214403465/FAST25-release/traces)，按 timestamp 分组；每组先查更早出现的最长有序 hash 前缀，再插入整组，每块 512 token，仅计完整块。两种独立 CPU 算法得到相同结果，不模拟 prefill 完成、容量、淘汰或 DMA：

| Trace | 至少一块候选匹配的请求 | 候选前缀 token / 输入 token |
|---|---:|---:|
| Conversation | 12,021 / 12,031（99.92%） | 37.33% |
| Tool & Agent | 23,592 / 23,608（99.93%） | 57.02% |
| Synthetic | 1,761 / 3,993（44.10%） | 65.04% |

有任意候选块的比例不能替代 token 分母，更不能替代物理已就绪并跳过 prefill 的 token。

**请求数对了，负载还剩多少？** 在上表同一提交的两份真实文件上做 CPU 核对。每份都有 1,180 个不同的到达时刻，均从 0 ms 开始，同一时刻最多分别有 28 和 47 个请求。文档中的 27,482 ms 是格式示例。按[固定版的截断规则](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/datasets/datasets.py#L1480-L1575)，读完全部行、块长设为 512 时，Conversation 与 Tool & Agent 分别保留 144,793,823 和 202,940,084 个输入 token。误用 16 时分别仅剩 4,616,000 和 6,553,856 个，约为原量的 3.19% 和 3.23%。这是送入客户端样本的长度，尚未经过服务端。要复现突发，除总量外还要检查同一计划时刻下首尾两条请求实际发出的时间差。

</details>

<details>
<summary>只用 Python 标准库检查原始 JSONL 的突发与输入量</summary>

在上述 `FAST25-release/traces` 目录下运行。每行先按可展开的块数截断，再对整份文件求和。

```python
from collections import Counter
import json
from pathlib import Path

for name in ("conversation", "toolagent"):
    rows = [json.loads(s) for s in Path(f"{name}_trace.jsonl").read_text().splitlines()]
    ts = Counter(r["timestamp"] for r in rows)
    print(name, len(rows), min(ts), len(ts), max(ts.values()))
    for block in (512, 16):
        print(block, sum(min(r["input_length"], block * len(r["hash_ids"])) for r in rows))
```

</details>

<details>
<summary>llm-d 重复会话对缓存冷启动的影响</summary>

**清空缓存，首轮也会命中吗？** [llm-d 的 MMShopBench 回放，§§1–3](https://llm-d.ai/blog/agentic-multimodal-benchmark-llm-d)用 16×H200、8 个 TP2 副本跑 Qwen3-VL-32B-Instruct，vLLM 0.30.0、AIPerf 0.8.0，`ignore_eos=true`，两组按种子配对，各清缓存重跑三次。并发 4,096 时仅有 288 条不同会话，总共重复 32 遍，同一首轮也可跨会话复用。相对 K8s Service 的 +54% 吞吐只计客户端文本输入和输出。每轮输入平均 552 个文本 token，服务端含图像约 1,696 个。另报去重后的首轮命中率及实际重算量，才能区分重复数据和多轮历史的收益。

</details>

### 从真实负载挑对照：先分观测单位，再看相关性

把一次业务任务记为一个 program。假设 10 个程序各有两次必需调用，18 次按时成功。两次失败集中在同一程序时最多交付 9 个，分属两个时最多 8 个。工具超时、输出不合格还会继续扣减。按程序保留依赖、重试、取消和最后结果，分母包含未启动和未完成者。只评服务时另报每次调用。

从 [SAGE 负载库](https://workbench.sage.org.ai/#/workloads/library) 选含突发、长上下文或工具等待的切片。冻结同一批程序，按[组内回放入口](platform.md#从请求到多轮任务)区分前缀压力、工具耗时和会话树并发。

<details>
<summary>逐项配对会话、模型调用、step 和 rank</summary>

[SAGE 负载库](https://workbench.sage.org.ai/#/workloads/library)可按方向选样、构造方案和查阅[有权查看的回传记录](https://github.com/intellistream/auto-research-report-website/blob/9376a8e191c64567685f4d0b945b8f010b02fb45/workloads/README.md#L39-L43)。[IntelliStream 的工作台说明](https://github.com/intellistream/auto-research-report-website/blob/9376a8e191c64567685f4d0b945b8f010b02fb45/workloads/README.md#L15-L25)区分临时启动和接入已有服务，固定次序的开关对照还要复查冷暖与引擎实际触发。核验构造计划可用 [vLLM-HUST 的 `studio_plan --profile`](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/src/vllm_hust_benchmark/studio_plan.py#L525-L583)，其 `runtime=not_executed` 只给长度与突发等摘要。[历史采集目录](https://github.com/intellistream/auto-research-report-website/blob/9376a8e191c64567685f4d0b945b8f010b02fb45/workloads/history/catalog.json#L1-L82)列出四组预计算结果，不能据此还原原始轨迹。模型调用开始也未必是用户到达。选 benchmark 前，把以下三类单位分别落表。

| 观测单位 | 配对依据 | 拒绝哪种捷径 |
|---|---|---|
| 会话／任务 | 会话 ID、轮次依赖、工具等待、任务结果 | 把重试、探针或内部模型调用当作独立任务；只保留请求长度的边际分布。 |
| 外部请求／模型调用 | 可核验的逻辑请求 ID 与 attempt；同一指标的端点、单位、时钟和结束原因 | 用时间接近或字段同名做 join；把失败、截断和缺测混成 0，或跨时钟直接相减。 |
| Scheduler step／worker rank／profile window | trace 范围、批及 step ID、rank 与时钟对齐；记录请求覆盖和缺测原因 | 同一步服务多个请求，把整个 step 的时间重复计成每条请求的独占成本；把 rank 或 step 数当独立样本数。 |

</details>

<details>
<summary>复核 SAGE 历史包中的相关性与展示偏差</summary>

**相关性排查，先核对散点数。** [FrontierScience TP2 历史包](https://github.com/intellistream/auto-research-report-website/blob/9376a8e191c64567685f4d0b945b8f010b02fb45/workloads/history/c4c2ffe74c440d19f782.json.gz)中，`decode_ns` 与 `ttft_ns` 在同批 160 条请求上的 Spearman ρ 约 −0.934。先按运行、并发和输出规则分层，不能推断缩短首字会拖慢 Decode。[SWE-bench Pro 历史包](https://github.com/intellistream/auto-research-report-website/blob/9376a8e191c64567685f4d0b945b8f010b02fb45/workloads/history/a36947b06a3b47a92bb6.json.gz)中，4,858 条请求的 client wall 与 server HTTP duration ρ 约 0.978，标记为定义相关，先校对端点与重试。保留有效配对数、总数与独立任务数，[共测、执行配对与公式核验](https://github.com/intellistream/auto-research-report-website/blob/716d5039424c51bd55089cf286a1eb0e82140585/workloads/observatory.js#L647-L689)分开看。

**只读显示点，相关方向也会翻转。** 解压上述 SWE 包，在 `within_class_analysis.units[].pairs[]` 选 `left=decode_ns`、`right=ttft_ns`。包内全量 `n=4858`，`rho≈+0.022`。只对 `points` 里 137 对 x、y 分别取秩（并列取平均）再算 Pearson，复算得到 −0.113。`display_policy` 说明示例点会保留极值和标记异常，不能当作随机样本。全量系数沿用发布值，复算仅覆盖显示点。

**让 benchmark 能否定你的解释。** 从同一批任务取得短／长上下文、冷／暖前缀、工具阻塞／立即可运行的分层；固定 tokenizer、质量、输出上限、到达或依赖规则，基线与新机制复用这些任务 ID。用请求分布和达标交集检查典型流量，再单列一种可复现的压力场景；如果只有带 profiler 的子集足够定位，只将归因写到该子集。禁止用两个不同数据集的摘要拼作 A/B。

</details>

### 请求都达标了吗？先还原联合分布，再选择分母

流式 completions 的 **TTFT** 从请求函数打点算到首个非空 `choices` 列表，**E2EL** 从同一起点算到最后一个这样的列表。即使 `text` 为空也可能触发计时。两包分别在 20、100 ms 到达，各含 3 个 token。vLLM 只观测到一次 **ITL 80 ms**，按每请求计算的 **TPOT 却是 16 ms**，即 `(100−20)/(6−1)`。AIPerf 的 `inter_token_latency` 若读到首包有 3 个，按 `80/(6−3)` 得 **26.67 ms**。同一个 20 ms 门槛，判断翻转。

**达标要在同一行判定。** 1,000 条成功请求中，首字和 TPOT 各有 9 条超限，两边 P99 都可合格。失败 ID 重合则 991 条同时过线，错开就只剩 982 条。再从计划表逐条核对终态与质量，每个逻辑请求最多交付一次。以达标数除以计划数报比例，除以声明的窗口秒数报 goodput。内置 goodput 只看客户端判成功且通过所选门槛的请求，未覆盖语义质量。

<details>
<summary>vLLM、SGLang、AIPerf 的阈值、首包分母与单 token 边界</summary>

先从压测记录中取 `计划 → 尝试 → 成功终态 → 质量合格 → 所有 SLO 同时通过` 五个计数。若按逻辑请求验收，重试最多交付一次，从首次计划时刻算到最终结果，所有尝试都计资源。设交付并达标的唯一请求数为 G，计划请求数为 N。`G/N` 是业务达标比例，`G/秒` 是达标请求速率。标明观察窗是否含排空、是否让迟到完成的请求进入分子，另列窗口末尾尚未完成的数量。工具内置值按各自的成功标志和时间原点计算，默认不会替你检查语义质量。

**首块不等于首个输出 ID。** [SGLang #63689 的客户端](https://github.com/mehdibencheqroun/sglang-known-lengths/blob/6a9e48749ea7deefcef81ba0fd24904ac6a70bb2/client.py#L9-L22)从发送计到 `iter_any()` 首次收到数据。按[原始记录](https://github.com/mehdibencheqroun/sglang-known-lengths/tree/6a9e48749ea7deefcef81ba0fd24904ac6a70bb2/results)和[分位插值](https://github.com/mehdibencheqroun/sglang-known-lengths/blob/6a9e48749ea7deefcef81ba0fd24904ac6a70bb2/p99.py)独立复算，`hidden / known / known_repeat` 各 1,000 条，输出均为 1,293,565 token。首块等待超过 10 秒的分别有 94、270、270 条。首组上限 8,192，后两组把上限设成逐条实际长度且打开 `ignore_eos`。样本为特意挑选的同一序列，首组只跑一次。不能把差异归因于单个开关，也不能推断线上出现率。另查[准入与续块检查](../runtime-scheduling/industry.md#sglang-如何决定混批与等待)。

**首包有三个 token，同一条请求能否通过 20 ms 的门槛？** 构造一次成功的流式响应，客户端起点 0，两个有效内容事件在 20、100 ms，各交付 3 个 token，末尾 usage 报 6 个。设 TTFT 限 500 ms，后续平均间隔限 20 ms，观测窗 1 秒。下列结果来自 CPU 上抽取的计数函数与构造记录，未启动服务。可把 [AIPerf 单测](https://github.com/ai-dynamo/aiperf/blob/d0bc7f36a578db20ecffea175d90e47e1e77b519/tests/unit/metrics/test_inter_token_latency_metric.py#L89-L110)的时间差等比例换成毫秒复算。

| 计分路径 | 计算与结果 | 换一个边界条件 |
|---|---|---|
| vLLM Python [固定版 `calculate_metrics`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L605-L663) 与[主线](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/benchmarks/serve.py#L705-L761) | TPOT 为 `80 / (6−1) = 16 ms`，通过。[两次事件间的 ITL](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/lib/endpoint_request_func.py#L258-L277)只有一个 80 ms。 | 输出数为 0 或缺失时按文本重分词，没 tokenizer 则记 1。最终长度 ≤1 的请求用 0 判 TPOT，但不进 TPOT 分布。[空分布也会打印 0](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L744-L770)。 |
| SGLang [v1.0.1](https://github.com/sgl-project/sglang/blob/48602b700b00aab999a28a1925c8012bec4c604a/docs/docs/developer_guide/server_traffic.mdx#L250-L266) 与[主线](https://github.com/sgl-project/sglang/blob/59d352c8f45f7dbe1ce26663219679e6038f7486/python/sglang/benchmark/goodput.py#L26-L55) | [`calculate_goodput`](https://github.com/sgl-project/sglang/blob/48602b700b00aab999a28a1925c8012bec4c604a/python/sglang/benchmark/goodput.py#L26-L55) 也得 16 ms。若另有一条失败且窗口仍为 1 秒，则为 1 req/s，`slo_attainment=0.5`，失败留在分母。 | 多轮 [`gather` 后按轮展开](https://github.com/sgl-project/sglang/blob/59d352c8f45f7dbe1ce26663219679e6038f7486/python/sglang/benchmark/server_traffic.py#L441-L486)，全程时长还可能包含停止采集与读取 `server_info`。单轮达标不代表任务成功。 |
| NVIDIA [AIPerf v0.15.0](https://github.com/ai-dynamo/aiperf/releases/tag/v0.15.0) Python [`--goodput`](https://github.com/ai-dynamo/aiperf/blob/d0bc7f36a578db20ecffea175d90e47e1e77b519/docs/tutorials/goodput.md#L41-L52) | [首个](https://github.com/ai-dynamo/aiperf/blob/d0bc7f36a578db20ecffea175d90e47e1e77b519/src/aiperf/metrics/types/ttft_metric.py#L44-L56)到[末个](https://github.com/ai-dynamo/aiperf/blob/d0bc7f36a578db20ecffea175d90e47e1e77b519/src/aiperf/metrics/types/request_latency_metric.py#L36-L49)合格内容包间 80 ms。按 [#1279](https://github.com/ai-dynamo/aiperf/pull/1279) 开 `--per-chunk-usage` 且首包确报 3 时，[`inter_token_latency`](https://github.com/ai-dynamo/aiperf/blob/d0bc7f36a578db20ecffea175d90e47e1e77b519/src/aiperf/metrics/types/inter_token_latency_metric.py#L42-L78) 为 `80 / (6−3) ≈ 26.67 ms`，不通过。 | 首包数缺失、非正或 ≥ 总长时退回减 1，此例又为 16 ms。若显式允许空首包且它触发 TTFT，分母用总长。[总长 <2 时该指标缺测](https://github.com/ai-dynamo/aiperf/blob/d0bc7f36a578db20ecffea175d90e47e1e77b519/src/aiperf/metrics/types/inter_token_latency_metric.py#L114-L131)。 |

AIPerf [`GoodRequestCountMetric`](https://github.com/ai-dynamo/aiperf/blob/d0bc7f36a578db20ecffea175d90e47e1e77b519/src/aiperf/metrics/types/good_request_count_metric.py#L40-L97) 把显示单位换成内部单位，按指标方向逐项比较，等于阈值也算通过，所需值缺失则不达标。[`GoodputMetric`](https://github.com/ai-dynamo/aiperf/blob/d0bc7f36a578db20ecffea175d90e47e1e77b519/src/aiperf/metrics/types/goodput_metric.py#L24-L36) 除以[观察时长](https://github.com/ai-dynamo/aiperf/blob/d0bc7f36a578db20ecffea175d90e47e1e77b519/src/aiperf/metrics/metric_dicts.py#L217-L238)，指定窗口时用窗口差，否则取 benchmark 时长。此处不外推到后来合入的[实验性 Rust 实现](https://github.com/ai-dynamo/aiperf/pull/1868)。

</details>

<details>
<summary>不用启动服务，在已安装的 vLLM 环境复算两个内容事件</summary>

分别在固定版和 v0.36.0 的 Python 环境运行。输入时间单位是秒，SLO 是毫秒。预期前两列为 16、80，末列由 2 变 6。若把门槛 20 改成 15，应改为断言 goodput 为 0。

```python
from vllm.benchmarks.datasets import SampleRequest
from vllm.benchmarks.lib.endpoint_request_func import RequestFuncOutput
from vllm.benchmarks.serve import calculate_metrics

sample = SampleRequest(prompt=[1], prompt_len=1, expected_output_len=6)
out = RequestFuncOutput(success=True, prompt_len=1, output_tokens=6,
                        ttft=0.020, latency=0.100, itl=[0.080])
m, counts = calculate_metrics([sample], [out], dur_s=1.0, tokenizer=None,
                              selected_percentiles=[99],
                              goodput_config_dict={"ttft": 500, "tpot": 20})
assert counts == [6] and m.request_goodput == 1
print(m.mean_tpot_ms, m.mean_itl_ms, m.max_output_tokens_per_s)
```

这里直接构造 [`RequestFuncOutput`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/lib/endpoint_request_func.py#L88-L105)。上面的 CPU 核对只抽取了对应版本的函数和必要字段，未验证模型输出、HTTP 传输或设备性能。

</details>

<details>
<summary>合包、稳态窗口、失败状态及四系统配对</summary>

**把合包和分桶分开查。** 将两次事件改到 980、1,060 ms，设第一包交付 1 个、第二包交付 5 个。以请求起点为 0，跨过 1 秒边界。按实际 ID 数，两个桶分别为 1、5。vLLM [固定版](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L685-L710)以事件计为 1、1，[#50677](https://github.com/vllm-project/vllm/pull/50677) 后 [v0.36.0](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/vllm/benchmarks/serve.py#L749-L769) 与[主线](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/benchmarks/serve.py#L794-L814)均摊为 3、3。版本变化修正了总量，仍可能低估最忙一秒。需要精确峰值时，用 `return_token_ids=true` 保存每个返回片段的实际 ID 与到达时刻，再按同一起点分桶。

**稳态窗口能否替换全程？** SGLang [`--steady-state-concurrency-ratio 0.8`](https://github.com/sgl-project/sglang/blob/48602b700b00aab999a28a1925c8012bec4c604a/docs/docs/developer_guide/server_traffic.mdx#L269-L281) 从[成功且时延为正的请求](https://github.com/sgl-project/sglang/blob/48602b700b00aab999a28a1925c8012bec4c604a/python/sglang/benchmark/steady_state.py#L48-L96)重建并发，取并发不低于 `ceil(峰值 × 0.8)` 的最长连续段，同长取最早一段。输出按[落入窗口的事件比例](https://github.com/sgl-project/sglang/blob/48602b700b00aab999a28a1925c8012bec4c604a/python/sglang/benchmark/steady_state.py#L122-L140)分摊。失败多、排空长的方案可能留下很好看的短窗口。同时报全程、所选时间段、失败数与排空时长，容量决策仍看相同外部到达下的联合达标。

**两个 p99 都合格，不等于 99% 的请求同时合格。** 设 1,000 个成功请求，TTFT 和 TPOT 各有 9 个超限，其余都明显低于各自阈值。两项边际分布完全不变：超限 ID 重合时 991 个同时达标，完全错开时只有 982 个。vLLM [逐请求做交集](https://github.com/vllm-project/vllm/blob/a072c124bf6ad490609466d358139f2653c2b32b/vllm/benchmarks/serve.py#L711-L761)，再除以[整次时长](https://github.com/vllm-project/vllm/blob/a072c124bf6ad490609466d358139f2653c2b32b/vllm/benchmarks/serve.py#L853-L861)得到达标请求每秒。按同一 ID 表另列失败、取消、未发送。没有每请求配对记录，就不能用两张直方图恢复这个交集。

**成功请求是谁判的？** vLLM Python 主线在[计时请求失败](https://github.com/vllm-project/vllm/blob/a072c124bf6ad490609466d358139f2653c2b32b/vllm/benchmarks/serve.py#L1342-L1351)时，[`--save-result`](https://github.com/vllm-project/vllm/blob/3899c9510e2d2f5283d5f78f4ad0738d324dde4e/docs/benchmarking/cli.md#L204-L211)会区分 429、503 和未记录状态的 `unknown`。但 HTTP 200 后也可能取消。对先返回一个 delta、再收到 `response.completed` 且 `response.status=cancelled` 的[同一条流](https://github.com/vllm-project/vllm/blob/246814314515e66f3dd6ee7d720baf7b9b695b37/tests/benchmarks/stream_cases.json#L1377-L1397)，[Rust 客户端](https://github.com/vllm-project/vllm/blob/246814314515e66f3dd6ee7d720baf7b9b695b37/rust/src/bench/src/backends/openai_responses.rs#L197-L219)在 12 月 28 日合入了将取消计为失败的修复，[Python 路径](https://github.com/vllm-project/vllm/blob/a072c124bf6ad490609466d358139f2653c2b32b/vllm/benchmarks/lib/endpoint_request_func.py#L669-L699)仍可计作成功（[#77130](https://github.com/vllm-project/vllm/pull/77130) 待合并）。先保存终态再求交集。最长流式间隔 `max_itl` 也还在 [#78822 提案](https://github.com/vllm-project/vllm/pull/78822)中，不能把 TPOT 达标当作每次停顿都达标。

截至北京时间 2027-01-01 04:17，#78822 已转为草案。

**同一条轨迹在四套系统上有几个可比请求？** [vLLM-Router 12 月 28 日报告，图 11a、13](https://vllm.ai/blog/2026-12-28-vllm-router-agent-aware-scheduling)在 16×H20-3e、DeepSeek-V4.1-Flash-1017、vLLM 0.32.0 + DSpark、P/D 共置、C128 上各回放一次 AgentX Full。每组吞吐只计一小时内开始并成功结束的请求。逐轮 TTFT 则按 `source_trace_id / conversation_id / turn_index` 取四组交集，再排除一条输出长度不同的记录，留下 6,727 条。相比 0.1.15，实验版引擎平均排队 19.58→8.52 s，网关另等 5.63 s。阶段样本略有不同，报告按未舍入数据估计合计约 14.14 s。[#797](https://github.com/vllm-project/router/pull/797) 已将调度逻辑作为可选项合入主线，报告比较的整套配置还改变了协议与 tokenizer 缓存。

</details>

<details>
<summary>P/D 计数与正确性检查</summary>

**P/D 响应里 `created_cache_tokens` 为零，P 端就没写吗？** [llm-d Router #6403](https://github.com/llm-d/llm-d-router/pull/6403) 已于北京时间 2026 年 12 月 31 日合入，涉及 Mooncake HTTP sidecar。[同一组模拟响应](https://github.com/llm-d/llm-d-router/blob/959d90f53ee7199e02b35d31a5144e6e99d1d2f9/pkg/sidecar/proxy/connector_mooncake_test.go#L601-L629)中，P 报告 384 个命中、1,664 个新写 token，D 报告 2,047 和 0。D 先返回时，[流式响应](https://github.com/llm-d/llm-d-router/blob/959d90f53ee7199e02b35d31a5144e6e99d1d2f9/pkg/sidecar/proxy/connector_pd_common.go#L240-L253)等 P 再改写计数，[非流式响应](https://github.com/llm-d/llm-d-router/blob/959d90f53ee7199e02b35d31a5144e6e99d1d2f9/pkg/sidecar/proxy/connector_pd_common.go#L320-L333)不等，仍可返回 D 的 0。比较跨实例复用时要保留响应模式和两端完成顺序。

[#6403 的合并版本](https://github.com/llm-d/llm-d-router/blob/431a497b258238c73b2f743c907e7a722e029ac8/pkg/sidecar/proxy/connector_pd_common.go#L240-L255)保留上述差别，[合并后的测试](https://github.com/llm-d/llm-d-router/blob/431a497b258238c73b2f743c907e7a722e029ac8/pkg/sidecar/proxy/connector_mooncake_test.go#L624-L629)还区分 P 明报 0 和只报写入量。前者可覆盖 D 的非零值，后者只补写入字段，保留 D 的命中计数。这里的逻辑仅指 Mooncake HTTP 的对应路径。

**传输没报错，也不等于所有状态逐字节一致。** vLLM [双端启用 KV checksum](https://github.com/vllm-project/vllm/blob/562b8b37a009ec6062cb0de38ff5856af980c5cd/vllm/config/kv_transfer.py#L117-L125)默认关闭，[平台判断](https://github.com/vllm-project/vllm/blob/562b8b37a009ec6062cb0de38ff5856af980c5cd/vllm/distributed/kv_transfer/kv_checksum/checksum.py#L137-L148)要求 Triton 和 CUDA-like 或 XPU。验收 P/D 时把下面三种情况分开：

| 观察 | 如何判读 |
|---|---|
| 完整覆盖且校验相等 | [普通 attention 块的算法](https://github.com/vllm-project/vllm/blob/562b8b37a009ec6062cb0de38ff5856af980c5cd/vllm/distributed/kv_transfer/kv_checksum/checksum.py#L5-L51)按请求中的绝对 token 位置、片内位置与全局层/头给 8 字节片段加奇数权，模 2⁶⁴ 求和。能检出单片变化，但多片可以抵消。[#74148 的反例](https://github.com/vllm-project/vllm/pull/74148)：首层首头两个 token 各两片，量值 (1,0)、(0,1)，交换前后分别为 1+7 和 3+5，都等于 8。 |
| 覆盖不齐或校验不符 | [P 块长 32、D 块长 16、本地命中 16](https://github.com/vllm-project/vllm/blob/562b8b37a009ec6062cb0de38ff5856af980c5cd/tests/v1/kv_connector/unit/test_kv_checksum_scheduler.py#L650-L674)时，D 只拉到 P 首块的后半，无法拿整块和单独半块比较。它是未验证，不是已证实损坏；[两者均可触发失败策略](https://github.com/vllm-project/vllm/blob/562b8b37a009ec6062cb0de38ff5856af980c5cd/tests/v1/kv_connector/unit/test_kv_checksum_scheduler.py#L706-L754)，需分开统计失败与本地重算。 |
| 两端都跳过某组 | [组覆盖单测](https://github.com/vllm-project/vllm/blob/562b8b37a009ec6062cb0de38ff5856af980c5cd/tests/v1/kv_connector/unit/test_kv_checksum_scheduler.py#L797-L816)中双方都跳过的组不参与判定，只有单端跳过则不能通过该组比较。逐组列出已核验范围，对未覆盖的状态另做抽样字节或确定性输出对照；别把没报 mismatch 计作全组通过。 |

**跨平台的“零差异”比较了哪些值？** [vLLM 12 月 15 日报告](https://vllm.ai/blog/2026-12-15-zero-mismatch-gpu-atlas950-deepseek-v41)用 DeepSeek-V4.1-Flash-1017，4 张 NVIDIA GPU 跑装有外部插件的 vLLM 0.31.0，8 张昇腾 950DT 跑独立 PyTorch 训练端。在两步 GSM8K GRPO LoRA、每步 16 条的[验证记录](https://github.com/vllm-project/zero-mismatch-rl/blob/ce82da94bd577f7c7eade20d99b4dbb86a1a136b/cases/deepseek-v4.1-flash-xarch-gpu-ascend950/manifest.json#L95-L160)中，每次更新前对齐 40 层 forward，逐位相同的是 3,466 个已采样 token 的原始 FP32 logprob。结论不覆盖全词表或两个默认引擎的自由生成。[用例 #15](https://github.com/vllm-project/zero-mismatch-rl/pull/15) 仍在评审。

</details>

<details>
<summary>2026-12-30 历史记录 · 次日 #6403 已合入，当前行为见上方合并版测试</summary>

以下按各项目的发布标签、合并提交或提案判读，状态截至北京时间 2026-12-30 核查时。上游更新不改变[固定平台实验](platform.md#固定平台实验)的版本。

**P/D 响应里 `created_cache_tokens` 为零，P 端就没写吗？** [llm-d Router #6403](https://github.com/llm-d/llm-d-router/pull/6403) 是 Mooncake HTTP sidecar 的未合入提案。[同一组模拟响应](https://github.com/llm-d/llm-d-router/blob/959d90f53ee7199e02b35d31a5144e6e99d1d2f9/pkg/sidecar/proxy/connector_mooncake_test.go#L601-L629)中，P 报告 384 个命中、1,664 个新写 token，D 报告 2,047 和 0。D 先返回时，[流式响应](https://github.com/llm-d/llm-d-router/blob/959d90f53ee7199e02b35d31a5144e6e99d1d2f9/pkg/sidecar/proxy/connector_pd_common.go#L240-L253)等 P 再改写计数，[非流式响应](https://github.com/llm-d/llm-d-router/blob/959d90f53ee7199e02b35d31a5144e6e99d1d2f9/pkg/sidecar/proxy/connector_pd_common.go#L320-L333)不等，仍可返回 D 的 0。比较跨实例复用时要保留响应模式和两端完成顺序。

</details>

### 把 client、engine 与设备日志对齐

先把 [`llm_request` span](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/output_processor.py#L893-L937) 的外部 ID 对上请求。假设没有抢占，服务端排队 30 ms、调度后 10 ms 才出首批。末尾 usage 里的 `time_to_first_token_ms` 只报 10 ms，对应 span 的 prefill。span 的 TTFT 已含排队，起点和终点也与客户端不同。延迟分布只在逐条对齐后计算。

再将请求关联到参与的多个调度批，沿批次、rank、图回放和 stream 找设备事件。**请求 span 没有替你标出独占的 kernel。** 缺少显式关联时，保留该窗口的批级结果，并报告匹配覆盖率。

<details>
<summary>三种 TTFT、首段正文与 OTel 的打点位置</summary>

**为什么一条请求有三个首 token 时延？** 固定版 [`OutputProcessor`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/output_processor.py#L939-L958) 把引擎输出和批时间传给 [`IterationStats`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/metrics/stats.py#L501-L523)。[`RequestStateStats`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/metrics/stats.py#L547-L578) 保留首次 `SCHEDULED`，抢占后再调度不会重置。`first_token_ts` 取首个输出批的[引擎时间戳](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/__init__.py#L259-L290)，不可与另一主机的单调时钟直接相减。

| 在哪里读 | 从何时算到何时 | 可据此定位什么 |
|---|---|---|
| [末尾 usage 的 `metrics`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/openai/completion/serving.py#L458-L492) | 启用 `--enable-per-request-metrics`、统计及 usage，单提示且 `n=1`。[`queue_time_ms`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/generate/base/serving.py#L59-L89) 从入队到首次调度，`time_to_first_token_ms` 从首次调度到首批输出。 | 队列等 30 ms，调度后用 10 ms，则该字段为 10 ms。调度内的准备、重调度和等待可能都在后段，不能当成纯 NPU kernel 时长。 |
| [Prometheus 直方图](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/metrics/loggers.py#L1284-L1287) 与 [OTel 请求 span](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/output_processor.py#L886-L915) | `time_to_first_token_seconds` 取统计轮时刻减 `arrival_time`。配置 [`--otlp-traces-endpoint`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/config/observability.py#L38-L44) 后，[完成路径](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/output_processor.py#L822-L827)写 span，TTFT 用 `first_token_latency`，另列 queue 和 prefill。 | 对应上行 10 ms 的是 span 中的 prefill。不要把队列时长再加到 span 的 TTFT 上。用 `external_req_id` 对齐，另核对 span 覆盖数。 |
| [客户端与用户](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/docs/benchmarking/cli.md#L284-L302) | 客户端从请求函数打点算至首个符合解析规则的事件，用户还可能等发送名额、可见正文或首个可用工具参数。 | 同请求分段后再求分位数。跨端相减只在边界配对时有意义，剩余时间还含前处理、解析和传输。 |

**推理模型多久才给正文？** [#56914](https://github.com/vllm-project/vllm/pull/56914) 后，[v0.36.0 的流式 chat](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/vllm/entrypoints/openai/chat_completion/serving.py#L725-L734) 与[主线](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/entrypoints/openai/chat_completion/serving.py#L680-L689)在首个非空 `delta_message.content` 记录该批 `last_token_ts`。[`time_to_first_content_token_ms`](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/vllm/entrypoints/generate/base/serving.py#L71-L80) 仍从调度算起。[文档示例](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/docs/features/per_request_metrics.md#L64-L98)中首输出 108.2 ms，首正文 268.2 ms，差 160 ms。仅推理或工具输出时不能补填 TTFT。当前 [Python bench 解析](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/benchmarks/lib/endpoint_request_func.py#L120-L135)只取队列和首输出两项，分析正文等待须另存原始 usage 及客户端到达时刻。

**单独核对 span。** 固定版服务保留统计，装好 OTel 依赖。在同机已有受控 gRPC collector 监听 4317 时，服务进程设 `OTEL_EXPORTER_OTLP_TRACES_PROTOCOL=grpc`，追加 `--otlp-traces-endpoint 127.0.0.1:4317`。[该版 gRPC 导出未加密](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/tracing/otel.py#L60-L103)，只在隔离环境使用。切换到 `http/protobuf` 时改用对应 HTTP 接收地址。检查 [AsyncLLM 初始化与开关](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/async_llm.py#L137-L177)、[请求头传递](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/openai/completion/serving.py#L174-L209)和[结束时的记录](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/output_processor.py#L807-L827)。先送单条预检，按外部 ID 查队列、prefill、decode、TTFT 和完成计时，再数正式轮次中有多少计划 ID 能匹配。缺 span 先查请求是否进到完成路径、采样和批量导出是否排空。

另用一组 CPU 合成记录，调用 [末包构造函数](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/generate/base/serving.py#L45-L97)与 [`do_tracing`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/output_processor.py#L877-L937)，用内存接收属性，未启动 collector。引擎相对入队的首次调度、首批、末批分别为 30、40、120 ms，生成 6 个 token。另设统计轮相对请求到达的首批和末批为 44、125 ms。末包报队列 30、首字 10、生成 80、平均间隔 16 ms，`tokens_per_second` 是 `6/0.090 = 66.67`。span 的 TTFT 为 0.044 s，E2E 为 0.125 s，对应 `cmpl-runA-7-0`。两套计时各用自己的起点。不要把多出的 4 ms 直接归给网络。

</details>

<details>
<summary>采集从 HTTP 到 NPU 的控制路径、版本差异与 P/D 覆盖</summary>

**从 HTTP 200 追到真实采集窗口。** 对照客户端结果、引擎日志、每个 rank 的导出目录，缺一项就标记覆盖不明。

- **固定版 910B2。** [自动选 worker 且未开 Xlite](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/platform.py#L1480-L1489)时，A2 使用 [`NPUWorker`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/device/hardware_profile.py#L294-L307)。[`/start_profile`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/serve/profile/api_router.py#L19-L45) 能解析窗口参数，[`AsyncLLM.start_profile`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/async_llm.py#L1094-L1128) 下发到执行器，但 [`Executor.profile`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/executor/abstract.py#L285-L308) 在 RPC 前[检查签名](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/executor/abstract.py#L42-L51)。[固定 worker](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/worker.py#L1360-L1388)只收开关与前缀，逐次传 `delay_iterations` 或 `max_iterations`，即使是 0 也会被拒。新启动的会话还会沿用首次创建的 trace 名。
- **窗口数的是执行调用。** 按[固定版指南](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/developer_guide/performance_and_debug/service_profiling_guide.md#L36-L56)在启动时配 `profiler=torch`、`torch_profiler_dir`。假设设了 `delay_iterations=2, max_iterations=3` 且采集正常，[`execute_model` 在进 runner 前](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/worker.py#L888-L908) 调 `step()`，[封装每次计一步](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/profiler/torch_npu_profiler.py#L62-L86)，[第 2 次开始、第 5 次先停](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/profiler/wrapper.py#L130-L164)，覆盖第 2–4 次。不要拿 3 个请求或 3 个 token 对齐窗口。仍须 [`/stop_profile`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/async_llm.py#L1129-L1135) 结束前端会话。
- **升级到配套的 v0.35.0 与 rc2。** [API](https://github.com/vllm-project/vllm/blob/4cc0dd4cb95e7cbe783e2532778520cfda95b914/vllm/entrypoints/serve/profile/api_router.py#L20-L46) 与 [worker](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/vllm_ascend/worker/worker.py#L1590-L1627) 已能逐次传窗口、名称和 `profiler_kwargs`。[固定版](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/profiler/torch_npu_profiler.py#L36-L76)把 `torch_profiler_with_stack` 映射到 `with_modules`，算子栈固定关闭。[rc2 默认值](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/vllm_ascend/profiler/torch_npu_profiler.py#L38-L68)要求同时启用该项和 `torch_npu_profiler_with_stack` 才开算子栈，[单次 `profiler_kwargs.with_stack`](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/docs/source/developer_guide/performance_and_debug/service_profiling_guide.md#L87-L99) 可覆盖。[主线](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/profiler/torch_npu_profiler.py#L84-L125)立即启动失败上抛，延迟启动失败记录并停止。与 `msmonitor_use_daemon` 互斥。
- **检查导出。** [昇腾插件](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/vllm_ascend/profiler/torch_npu_profiler.py#L70-L98)配置 CPU、NPU、Level1 和 `tensorboard_trace_handler`。[华为 Ascend PyTorch 主线](https://github.com/Ascend/pytorch/blob/c65b6a4edce3344c77715caa3d8c2981574bd594/torch_npu/profiler/profiler.py#L197-L218)默认自动同步解析，[回调](https://github.com/Ascend/pytorch/blob/c65b6a4edce3344c77715caa3d8c2981574bd594/torch_npu/profiler/profiler.py#L273-L289)可进入分析。以安装版本为准，仅有原始 `*_ascend_pt` 时再按[离线解析说明](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/docs/source/developer_guide/performance_and_debug/service_profiling_guide.md#L128-L155)处理。在 [`trace_view.json`](https://github.com/Ascend/pytorch/blob/c65b6a4edce3344c77715caa3d8c2981574bd594/docs/zh/developer_notes/ascend_pytorch_profiler_user_guide.md#L1653-L1665) 查框架下发、CANN 与 NPU 的依赖，用 [`kernel_details.csv`](https://github.com/Ascend/pytorch/blob/c65b6a4edce3344c77715caa3d8c2981574bd594/docs/zh/developer_notes/ascend_pytorch_profiler_user_guide.md#L1680-L1693) 的 stream 和时长回看算子。`Step Id` 依赖 schedule 打点，异步跨越预热边界也可能缺失，应另保留 worker 步号与窗口对应关系。多 stream 重叠部分不能直接相加。若采集线程干扰严重，按 [#25809 配套指南](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/docs/source/developer_guide/performance_and_debug/service_profiling_guide.md#L30-L56) 在服务启动前设 `PROFILING_MODE=dynamic`，按 NPU worker 的 PID 每 rank 分别 attach `msprof`。这一路读 `PROF_*`，只能看到 CANN 和 NPU 层，缺少 PyTorch 算子映射。

**入口代理决定采到了谁。** [Ascend 指南中的 P/D 示例代理](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/docs/source/developer_guide/performance_and_debug/service_profiling_guide.md#L157-L164)不转发采集请求，P、D 要各自控制。另一条路径是 vLLM 12 月 31 日合并的 [EPD 示例 #78955](https://github.com/vllm-project/vllm/pull/78955)。[按角色各抽一个实例](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/examples/disaggregated/disaggregated_encoder/disagg_epd_proxy.py#L1951-L1973)，[保存成功启动的目标](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/examples/disaggregated/disaggregated_encoder/disagg_epd_proxy.py#L1985-L2036)后定向停止。[回归测试](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/tests/v1/ec_connector/unit/test_epd_proxy.py#L432-L446)中一次部分成功返回 502，再启动得到 409，停止只命中已启动的 PD。[主线客户端](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/benchmarks/serve.py#L1080-L1091)遇 409 不替别人停止，502 则[在正常收尾时尝试停止](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/benchmarks/serve.py#L1648-L1658)，[模拟测试](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/tests/benchmarks/test_serve_failures.py#L86-L111)中两者都能完成压测。[v0.36.0](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/vllm/benchmarks/serve.py#L1583-L1591)还仅凭 `profile` 开关发停止请求。验收时对照实际处理请求的实例列表，不能把选中一个实例当作覆盖所有副本。

</details>

<details>
<summary>跨后端对齐流式返回、P/D、传输计数与多 rank 采集</summary>

1. **固定输入与负载。** 写明 trace 来源版本/采样区间，以及输入/输出长度、tokenizer、prefix 重用和冷暖策略；注明闭环并发或开环到达、实际发出和失败/取消，单独测隔离负载及逼近 SLO 的负载。升级时保留**最终生效值**。[SGLang 1.0 发布说明](https://www.lmsys.org/blog/2026-12-04-sglang-v1/)指出，旧版会把部分模式的 `--speculative-num-steps` 自动改成 1。v1.0.1 的 [DFLASH](https://github.com/sgl-project/sglang/blob/48602b700b00aab999a28a1925c8012bec4c604a/python/sglang/srt/arg_groups/speculative_hook.py#L388-L401) 和 [DSpark](https://github.com/sgl-project/sglang/blob/48602b700b00aab999a28a1925c8012bec4c604a/python/sglang/srt/arg_groups/speculative_hook.py#L975-L985) 省略该项才补 1，显式传 3 会拒绝启动。
2. **标明首包和后续间隔究竟是哪个事件。** vLLM v0.36.0 的 [completions](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/vllm/benchmarks/lib/endpoint_request_func.py#L280-L312) 收到首个非空 `choices` 列表即计 TTFT，即便 `text` 为空。[chat](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/vllm/benchmarks/lib/endpoint_request_func.py#L404-L419) 过滤仅有角色的开场包，但推理、工具调用和不含 `role` 的空字符串 `content` 也能触发 TTFT。SGLang [native `/generate`](https://github.com/sgl-project/sglang/blob/4775d5672993396156efed5e87f1d007e8715b3a/python/sglang/benchmark/traffic_requests.py#L1009-L1025) 有累计 token 数时，把[相邻包的间隔平摊](https://github.com/sgl-project/sglang/blob/4775d5672993396156efed5e87f1d007e8715b3a/python/sglang/benchmark/traffic_requests.py#L275-L296)到增量 token。其 [OpenAI chat](https://github.com/sgl-project/sglang/blob/4775d5672993396156efed5e87f1d007e8715b3a/python/sglang/benchmark/traffic_requests.py#L814-L839) 先记有文本、推理或工具片段的帧，[`sglang-oai[-chat]` 汇总](https://github.com/sgl-project/sglang/blob/44f44446775b119912c0b1f2cc75c130afb2af23/python/sglang/benchmark/traffic_metrics.py#L120-L159)取得正 acceptance length 时再按重分词数摊平。后续一个包带来 4 个 token、距上包 40 ms，客户端停顿一次 40 ms，native 统计可以是四个 10 ms。并排保留原始 SSE 时刻、服务端 commit 数和首个用户可见文本。用关联 ID 对齐排队、prefill、decode 和传输。
3. **P/D 拆分时，先问 TTFT 从哪台机器起算。** SGLang 的 prefill-first 路由可以转发 P 的接收时间；D 启用 header overrides 并收到 `x-override-pd-prefill-received-ts` 时，才把此前经过的时间加到 [TTFT 直方图](https://github.com/sgl-project/sglang/blob/a96652ab64d2b52c6f403a7add2e5d63c7a70570/python/sglang/srt/managers/tokenizer_manager.py#L4479-L4489)。[缺 header，或 P 的时钟超前](https://github.com/sgl-project/sglang/blob/a96652ab64d2b52c6f403a7add2e5d63c7a70570/test/registered/unit/managers/test_tokenizer_manager_rid_cleanup.py#L964-L1005)时不加；对齐主机时钟，仍单独量客户端首个可见 token。该改动不改 D 的本地端到端直方图，所以同一请求的 D 侧 TTFT 可以大于本地 E2E，不代表引擎变慢。
4. **固定平台先测性能，再定位等待。** 对齐[采集窗口](platform.md#固定平台实验)、图档位、拓扑、缓存和运行编号。`bench serve --profile` [发出无请求体的 POST](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/lib/endpoint_request_func.py#L159-L184)，[采集请求失败时压测仍会继续](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L938-L962)。逐 rank 查 trace 是否生成、覆盖哪些步。仅采主机需另配工具。先报无采集结果，用同条件采集轮定位 host 提交、设备执行及 collective 的等待，跨 rank 重叠时间只计一次。

第 2 步的简写对应 [`sglang-oai` 和 `sglang-oai-chat` 两种汇总入口](https://github.com/sgl-project/sglang/blob/44f44446775b119912c0b1f2cc75c130afb2af23/python/sglang/benchmark/traffic_metrics.py#L120-L159)。对照时记下实际的客户端模式。

**跨机 trace 为什么少了一个进程？** [SGLang #63014](https://github.com/sgl-project/sglang/pull/63014) 提议按 [完整主机 ID 和 PID](https://github.com/sgl-project/sglang/blob/7c076f9dac3e73d86e90addcb03076cb5728866e/scripts/convert_otel_2_perfetto.py#L225-L255) 分配 Perfetto 轨道。作者用合成 OTLP 数据复现，主机 A、B 同报 PID 42 时，转换后从一条轨道恢复为两条。提案只改离线转换，尚未合入，也未在真实集群验证。

| 要对齐的观测 | 触发、回退与判据 |
|---|---|
| 客户端停顿与 TTFT | EvalScope [12 月 29 日合入的修复及其对照实验](https://github.com/modelscope/evalscope/pull/2605)用 Python 3.12、llm-d 模拟器固定 TTFT 50 ms，流式开环 100 req/s，每轮 1,000 条，交替各跑十轮。客户端先回收再冻结已有对象，最高 TTFT 从 146.0 降至 64.7 ms，均值变化不足 1 ms。[`evalscope perf` 专用进程](https://github.com/modelscope/evalscope/blob/9b617b621d68828bd308206d2f5ab9f5ab81c414/evalscope/perf/main.py#L225-L240)会调用 `gc.freeze()`，直接调用 `run_perf_benchmark` 不会。 |
| HTTP 200 与有效计数 | 同日合入的 [EvalScope Chat Completions 检查](https://github.com/modelscope/evalscope/blob/e6dac45e29af566ce519adbed04fa7e28ca2c341/evalscope/perf/plugin/api/default_api.py#L79-L98)区分主计数和可选字段。[JSON 与 SSE 测试](https://github.com/modelscope/evalscope/blob/e6dac45e29af566ce519adbed04fa7e28ca2c341/tests/perf/test_perf_streaming.py#L643-L682)中，`completion_tokens` 是字符串 `"2"` 时只判该请求失败。若主计数为整数 7 和 2，仅 `cached_tokens` 是字符串 `"4"`，请求仍成功，缓存数留空。未知的缓存量不能按零命中处理。 |
| 峰值吞吐与合包 | SGLang [v1.0.1](https://github.com/sgl-project/sglang/blob/48602b700b00aab999a28a1925c8012bec4c604a/python/sglang/benchmark/traffic_metrics.py#L163-L176) 在全程峰值统计中给每个重建时刻加 1。[12 月 19 日合并后](https://github.com/sgl-project/sglang/blob/44f44446775b119912c0b1f2cc75c130afb2af23/python/sglang/benchmark/traffic_metrics.py#L190-L222)，每个时刻分摊该请求的输出量，缺服务端计数时峰值改用重分词长度。[测试](https://github.com/sgl-project/sglang/blob/44f44446775b119912c0b1f2cc75c130afb2af23/test/registered/bench_fn/test_bench_serving_peak_throughput.py#L192-L208)将 40 token 分成 10 包、每秒 5 包，峰值由每秒计 5 次变为 20 tok/s。分摊仍不能还原各包实际大小，且[平均吞吐](https://github.com/sgl-project/sglang/blob/44f44446775b119912c0b1f2cc75c130afb2af23/python/sglang/benchmark/traffic_metrics.py#L265-L271)另有原始和重分词两列。 |
| 多 rank 的采集窗口 | SGLang 12 月 22 日合并的 [#60193](https://github.com/sgl-project/sglang/pull/60193) 修正了先退出的 rank 导出 trace、其余 rank 仍在采集 collective 的错位。非 V2 profiler 下，`profile_by_stage` 且 attention DP 有 `dp_step_id` 时，[等所有 rank 就绪后同步启动](https://github.com/sgl-project/sglang/blob/478c50258de8646e7797f4b53be4a05d37a93dc7/python/sglang/srt/managers/scheduler_components/profiler_manager.py#L549-L608)，经过 `num_steps` 个编号步后结束。设正的最小 batch 后，空闲 rank 也会挡住起点。无编号时仍按本地批次判定。 |
| 一次 KV 传输的起止 | TensorRT-LLM 12 月 29 日合并的 [KV profiler](https://github.com/NVIDIA/TensorRT-LLM/blob/6d092a6bd29fcafa09a35f1ffbdb1bda00dbe245/docs/source/developer-guide/kv-transfer-profiler.md#L15-L67) 要在 import 前让 `TLLM_PROFILE_CUSTOM_REGIONS` 包含 `kv`，逐线程启 PyTorch profiler 并挂 `ExecutionTraceObserver` 才能保留关联字段。跨 worker 只连同一运行中 `kv.request_id_scope=run` 的 ID。从 CPU 提交到观察到终态的间隔可能包含调度和轮询，[字节数](https://github.com/NVIDIA/TensorRT-LLM/blob/6d092a6bd29fcafa09a35f1ffbdb1bda00dbe245/tensorrt_llm/_torch/disaggregation/profiler.py#L196-L205)只在成功接收且有本地计数时按接收 rank 求和，不用这段时间反推链路带宽。 |
| 传输完成与成功 | vLLM-Ascend [MS Service Metric](https://github.com/vllm-project/vllm-ascend/blob/b97b6badadfbc6ab4127100c2a17d9fb94aef322/docs/source/user_guide/configuration/ms_service_metric.md#L64-L109) 的 Ascend 指标需要支持 provider 发现的插件，PyPI 26.0.0 会漏掉这些序列。单 API server 启动前设 `PROMETHEUS_MULTIPROC_DIR` 并执行 `ms-service-metric on`。[Mooncake 的 pull/push scheduler hook](https://github.com/vllm-project/vllm-ascend/blob/528da8f0638f7d2d67fbbc5b86a6380d9a013cfd/vllm_ascend/observability/ms_metrics/config/kv_transfer_metrics.yaml#L7-L21) 按跨 TP 汇总后的请求计终态，失败是[其中的子集](https://github.com/vllm-project/vllm-ascend/blob/528da8f0638f7d2d67fbbc5b86a6380d9a013cfd/vllm_ascend/observability/ms_metrics/handlers/kv_transfer.py#L158-L192)。若两条都结束、一条失败，[计数为 2 和 1](https://github.com/vllm-project/vllm-ascend/blob/528da8f0638f7d2d67fbbc5b86a6380d9a013cfd/tests/ut/observability/test_ms_metrics_provider.py#L375-L393)。切到 worker 侧 `get_transfer_results` 时按 rank 记，不能沿用请求分母。 |

</details>

### 先分清变慢的三种原因，再开 profiler

先让同配置 A/A 跑过同一段负载，把受损请求和同形状的正常请求配对。假设受损请求多了一次 50 ms 的流式停顿，按下表选择下一轮只改的一项。

| 看到什么 | 怎样排除另一种解释 |
|---|---|
| 客户端排队长，服务入队后正常 | 只放宽客户端名额。查实发偏移和服务等待，确认积压是否只是换了位置。 |
| 长 prefill 加入后 decode 间隔跳升 | 保持请求和 token 总量，把长请求移出目标步。若停顿随混排移动，核对实际分块、图档、KV 压力和重算。 |
| 同档位仍慢，某 rank 的通信段很长 | 对齐各 rank 到达同步点的时刻。晚到就向前找 host 下发或慢算子。到齐后仍长，再测相同消息量和拓扑下的通信。 |

只在采集轮定位，在无采集轮检验尾延迟和达标数。[复查一次真实图回放](platform.md#组织实验的观测条件)，同一份数据库可能因为缺少一份流映射而显示零次回放。

<details>
<summary>A/A、交错重复、质量边界和历史基线</summary>

**先做 A/A，确认比较本身稳定。** 取一段含长短请求、共享前缀和突发的负载，在相同二进制、拓扑和功耗设置下生成两个标签，交错运行。每个独立重复都从约定的冷暖状态开始，复用同一到达表、输入 ID 摘要、输出政策与失败规则。无采集轮用于计分，另取同条件短窗口定位。按以下顺序检查。

1. 按计划 ID 左连接实际尝试，查未发、取消、超时和重复，分层看计划到发出延迟与实际并发。固定并发下还要核对下一轮何时被放行。若 A/A 两边实际发出的请求集合不同，先找发压器、探针、超时和缓存差异。
2. 对确定性场景，固定同一请求历史，先比输入与已交付 token、结束原因，再查首次分歧步骤的候选 ID 和 logprob。允许随机性或近似计算时，预先约定任务指标与可接受损失，保留全部计划样本。强制长度回放、沿参考答案打分、自然停止三组分别报告。
3. 每轮重算联合达标率、goodput、尾延迟与质量，保留差值及随执行顺序的变化。重复单位用独立运行或会话，别把同一个批中的 token 当成独立重复。按运行交错做 A/B 或 ABBA，留出一段未调参的流量复验。若改动幅度落在 A/A 波动内，或换顺序就反向，报告证据不足。再做一次仅切换 profiler 的对照，单独估计采集扰动。

[SAGE「推理优化定位」](https://workbench.sage.org.ai/#/topics/inference-diagnosis)在这里归入测量与归因：从负载和症状选观测点、区分竞争解释，再指出该回到哪个技术专题。它不是固定平台实验手册，部署命令、原始 trace 和真实 A/B 仍留在对应研究项目。

[SAGE 推理优化定位 · 问题三、四、七](https://workbench.sage.org.ai/#/topics/inference-diagnosis?view=analysis) 的关键是**不同假设用不同对照**：

| 现象 | 对照与判据 |
|---|---|
| 工作量变了 | 先按执行阶段、真实 token／图档形状、上下文与 batch 匹配；同 RPS 不能控制每步工作量。若匹配后差异消失，先解释工作量，不归为算子回归。 |
| 相似工作量里偶发慢步 | [StriaTrace §5.4.1、Fig. 7](https://www.usenix.org/system/files/osdi26-wu-haonan.pdf#page=8) 用按 token 数条件化的历史 P99 筛异常；在论文 P/D 设定中，P 用批内 prompt 长度和，D 用 batch size。它是经验异常边界，不是设备性能上限。用同类正常步与异常步对齐关键依赖；通信 span 变长时先区分晚到等同步和到齐后通信确实慢。 |
| 同样的活一直做得慢 | 冻结上一版或一组可行配置，重放同一负载；滚动基线可能把持续退化学成正常。StriaTrace [§7、附录 C.2](https://www.usenix.org/system/files/osdi26-wu-haonan.pdf#page=19) 的跨版本案例查出了 H20 上 FlashAttention tile 从 `(64,128,128)` 落到 `(128,128,128)`。无告警不等于没回归，也不等于没有优化空间。 |

</details>

<details>
<summary>同样的停顿、慢 rank 和局部快而服务不快的实例</summary>

**一段很长的 all-reduce 在等什么？** [vLLM 与 AMD 的 TP8 诊断，图 1–3](https://vllm.ai/blog/2026-12-15-when-the-trace-blamed-all-reduce)在 8×MI355X 跑 gpt-oss-120b。4,096-token prefill 按两遍 BF16 通信估算约 39 MB，实际 INT4 发送更少。用同机干净运行的 150–240 GB/s 折算，数据传输约 0.16–0.26 ms，而各 rank 到达相差 7.81 ms。先核对各 rank 上一次 host 提交、HIP Graph 回退和 CPU 争用。该估算没包括启动与等待，不能拿来替代实测 collective 时间。

**局部变快之后，复测服务。** 已合并的 [vLLM #63096](https://github.com/vllm-project/vllm/pull/63096) 在 MI355X、`ROCM_AITER_UNIFIED_ATTN`、`k=3` 下将草稿循环单独计时缩短 16%–19%。Llama-3.1-8B-Instruct + EAGLE3 服务端用合成拒绝采样固定接受长度 2.78，并发 1/8/32 的总 tok/s 中位数只变化 +0.1%/+0.2%/−0.6%。另取同形状的诊断轮，检查少掉的时间原本是否挡在请求关键路径上。

**相同的用户延迟，可能需要完全不同的修复。** [SAGE SLO 单请求回放](https://workbench.sage.org.ai/#/topics/slo-inference-execution) 的教学设定中，四 token 在 80/100/120/140 ms 到达。第二个 Decode 步加 30 ms，无论是混入 Prefill 还是等慢 rank，TTFT 仍为 80 ms，TPOT 都从 20 变 30 ms，最大 ITL 都从 20 变 50 ms。不要用客户端曲线替代根因：先看这个 step 的真实 prefill/decode 行，再看各 rank 进入同步点的时间与到齐后的通信。对比实验一次改变一个因素，保留另外一个作为负对照。该算例按逐 token 返回，不是实机数据，也不是适用于投机合包的 ITL 定义。

</details>

<details>
<summary>分清采集慢化、CI 门槛变化与模型外推</summary>

**捕获图内的开销如何归属？** [LLMProf · SC26](https://sc26.supercomputing.org/proceedings/papers/paper_pages/pap579.html) 的[报告第 10–11、23 页](https://sc26.supercomputing.org/proceedings/papers/paper_files/pap579s4-file2.pdf#page=10)示范用预分配 GPU 缓冲区记录区间，回放后恢复模型层级。以无采集为参照，H100 上总吞吐平均慢化倍数为 LLMProf 1.04、Nsight Systems 1.14、PyTorch 1.46。比较调度方案前先做一次开关采集的同配置对照，并分开看 TTFT 和 TPOT。

**CI 由红变绿，吞吐改善了吗？** [TPU Inference #4097](https://github.com/vllm-project/tpu-inference/pull/4097) 于 12 月 8 日合并，只改回归测试。Qwen3-4B 关闭前缀缓存，tpu7x 用 TP2、tpu6e 用 TP1。[随机输入 50、输出 128 的压测](https://github.com/vllm-project/tpu-inference/blob/063aed08879213ab18d2d02eb80d671a33d90d6e/tests/e2e/test_model_loader.py#L228-L249)从一次 20 条改为预热后每次 100 条、取三次 req/s 中位数。[断言](https://github.com/vllm-project/tpu-inference/blob/063aed08879213ab18d2d02eb80d671a33d90d6e/tests/e2e/test_model_loader.py#L274-L301)也变了。若 `flax_nnx` 比 `vllm` 低 12%，同一组数在 tpu7x 通过（低于 15%），在 tpu6e 失败（须低于 10%）。两边还要求相对 `vllm` 的吞吐偏差幅度小于 25%。

**预测点在表内，延迟就都来自实测吗？** AIConfigurator v0.12.0 的 [`--forward-model fpm`](https://github.com/ai-dynamo/aiconfigurator/blob/7bdd746cedc46f4d555ccbd3d0d2194c4015219f/docs/cli_user_guide.md#L18-L20) 用指定模型、系统、后端与版本的整次 forward 数据，默认仍为 `op_level`。[查询](https://github.com/ai-dynamo/aiconfigurator/blob/7bdd746cedc46f4d555ccbd3d0d2194c4015219f/aic-core/rust/aiconfigurator-core/src/operators/fpm_forward.rs#L235-L271)逐轴拒绝越界，但[加载数据时](https://github.com/ai-dynamo/aiconfigurator/blob/7bdd746cedc46f4d555ccbd3d0d2194c4015219f/aic-core/rust/aiconfigurator-core/src/perf_database/fpm_forward.rs#L762-L829)默认会把 decode 的 `fake_fallback` 延迟替换为线性外推值。锚点取同配置、同 batch 下 KV 量严格小于该点的两个最近 `real_kv` 点。锚点不足或外推非正、非有限时保留原值，坐标和磁盘表都不变。验证高 KV 区间时按原标记分层，另起进程设 [`AIC_FPM_FAKE_FALLBACK_RAW=1`](https://github.com/ai-dynamo/aiconfigurator/blob/7bdd746cedc46f4d555ccbd3d0d2194c4015219f/aic-core/rust/aiconfigurator-core/src/perf_database/fpm_forward.rs#L75-L82) 关闭替换作对照，留出同图档的真实请求测误差。

</details>

### 昇腾算子评测与整引擎验收

从慢步提取真实形状、布局和分支，先验证写回值及未写区，再用隔离计时估算最多能节省多少。回到同一批请求看这段工作是否挡住后继。若候选没有触发、被并行任务遮住，或使其他请求变慢，分别记录。

<details>
<summary>离线 latency、throughput 和在线 serve 的分界</summary>

**同一个优化，先定三种计时范围。**

| 范围 | 入口、分支与判定 |
|---|---|
| CPU 准备或单算子 | 固定请求数、数据形状、布局、dtype、缓存状态和 dispatch。计时外检查返回结果、原地副作用、未写区、回退路径和调用次数。 |
| 离线整批延迟 | 固定版 [`vllm bench latency`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/latency.py#L96-L163) 构造一次随机 ID 批，预热后反复用同一批跑 `generate` 或 beam search。若启用前缀缓存，注意重复输入的热态。`--profile` 分支预热后只采一次即返回，不产出普通计时分布。 |
| 离线吞吐与在线交付 | [`bench throughput` 同步路径](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/throughput.py#L122-L151)默认计整次 `generate`。`--prequeue-requests` 暂停调度，计时仍含入队、唤醒和排空，且[不能搭配异步引擎](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/throughput.py#L636-L639)。[固定版异步路径](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/throughput.py#L1024-L1046)仅回传耗时，[分子](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/throughput.py#L1076-L1096)退回样本的预期输出长度。同步有 `RequestOutput` 时按实际 token IDs 求和。最终用 `bench serve` 在相同外生负载下复测，另比同质量、同 SLO 的最大可持续达标速率。 |

</details>

<details>
<summary>KV 池 CPU 正反结果与 910B2、950 的写回选路</summary>

**昇腾 KV 池，为什么同一个补丁既能大幅加速，也会慢一点？** [vLLM-Ascend #20544](https://github.com/vllm-project/vllm-ascend/pull/20544) 将未结束请求放入索引，先扣掉新调度 ID。只剩一个就查列表，多个时按相对规模做差集或交集，最后仍[按原字典顺序触发回调](https://github.com/vllm-project/vllm-ascend/blob/52c83cad40e27e38e9ae2d58238537e3e974db87/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_scheduler.py#L811-L833)。租约后的[全局虚拟地址（GVA）刷新](https://github.com/vllm-project/vllm-ascend/blob/52c83cad40e27e38e9ae2d58238537e3e974db87/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/layerwise/pool_worker.py#L1957-L1974)用 `setdefault` 记住重复 key 的首个位置，避免反复线性查找。对照[当前调度实现](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_scheduler.py#L843-L868)时要匹配未结束和已调度两组基数。

作者在 Linux aarch64、Python 3.12.13、NumPy 1.26.4、Torch 2.10.0+cpu、即时模拟存储下做两组 ABBA，候选为 `52c83cad`。对原版 `24a76e84`，4,096 条未结束请求全部已调度时，过滤中位数从 96.1575 降到 0.2439 **ms**。换成评审中版本 `d068d947` 作对照，4,096 个已调度缓存请求 ID 中找不到 4 个待处理 ID 时，反而从 96.5750 升至 103.5700 **μs**。两项基线和单位都不同。

读 [rc2 的 `measure`](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/benchmarks/benchmark_kv_pool_metadata.py#L217-L238) 复核计时边界。默认 5 轮 ABBA、每段 3 次，每版每场景 30 个样本，重置和校验均在计时外。核对[回调顺序](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/benchmarks/benchmark_kv_pool_metadata.py#L109-L124)、[地址数组和两次元数据查询、一次租约调用](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/benchmarks/benchmark_kv_pool_metadata.py#L181-L201)及[实际加载路径和原始样本](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/benchmarks/README.md#L221-L252)。这里的“已调度”不表示外部存储命中。要解释首字收益，还要看该方法是否延后下一批提交、设备是否因此空等，以及同负载下请求达标数有无变化。

**同一条缓存写回在 910B2 和 950 上走哪条路？** 固定版把[两者识别为 A2 与 A5](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/device/hardware.py#L25-L75)，[适配器](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/device/device_op.py#L2096-L2105)由硬件配置选择。以 [indexer 的 `scatter_cache`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/indexer.py#L278-L310) 为例，先分开 K 与可选的 scale 写入，再固定 BF16、二维行写和合法槽位，只改变目标行间是否留空隙。[A2](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/device/hardware_profile.py#L281-L308) 装有 `npu_scatter_nd_update_sk` 且行内连续、行间无重叠时，[两种布局均可走 SK](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/device/device_op.py#L94-L142)。[A5](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/device/hardware_profile.py#L355-L365) 改走独立分支，[仅连续目标可用 `npu_scatter_pa_cache`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/device/device_op.py#L1029-L1053)，行间有空隙或缺该算子则回到通用 `npu_scatter_nd_update_`。照[上游回归用例](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/tests/e2e/nightly/single_node/ops/singlecard_ops/test_scatter_nd_update_sk.py#L166-L221)核对三条路径调用次数、原地址和整块字节（含未写区）。本版 910B2 有 SK 和通用分支，不能据 950 的 PA 路径外推性能。

</details>

<details>
<summary>CANNBench、厂商披露和 InferRSI 的独立验收</summary>

| 要验证什么 | 可用证据 | 复查要点 |
|---|---|---|
| 生成的算子能否在目标卡执行 | [CANNBench 公开任务](https://cannbench.com/benchmarks/official-tasks) · [版本与子集](https://cannbench.com/api/public/catalog?context=eval_page) | 2.1.1 全集有 60 个算子、1,200 个用例，Micro 子集只有 16 个算子、320 例。先固定任务包、子集和实测卡型，再核对精度通过率与逐例耗时。[V1.1.2](https://cannbench.com/updates/cann-bench-v1-1-2-launch) 的 53 个算子、1,060 例中，950DT 元数据含按带宽推导的代理基线，不能与[光明实验室 A3 实测](https://www.gml.ac.cn/kydt/1015.html)混排。 |
| 厂商披露的能力覆盖哪些工作 | [DeepSeek V4.1-Flash-1214](https://api-docs.deepseek.com/zh-cn/news/news261214/) | Internal-Ascend-Kernel-Bench 针对 950DT 复杂算子，Internal-RSI-Infra-Bench 还含通信、容错和集群排障。两套均为内部评测，不能直接用公开 CANNBench 还原其分数。 |
| 优化是否经独立服务验收 | [InferRSI 架构](https://github.com/InferMatrixLab/InferRSI/blob/754085548376e782ced33436595697913cb479a7/docs/architecture.md) · [状态管理](https://github.com/InferMatrixLab/InferRSI/blob/754085548376e782ced33436595697913cb479a7/src/inferrsi/harness/manager/_state.py) | 对启用服务评测的任务，沿 `_service_final_reason` 检查待处理尝试、轮次与截止时间；未完成规定轮次或已超时都不能直接交付搜索时的最高分。再用[整引擎基准](papers/01-workload-2.md#系统优化-agent-的成绩能否在新流量上复现)对比固定负载与独立复验。 |
| 如何证明确实测了冷 prefill | [InferRSI Qwen4-35B-A3B 题包](https://github.com/InferMatrixLab/InferRSI/blob/5391f816a47c9c763f8cf25cfba82afdb8aa2ecb/docs/benchmarks/qwen4-35b-ttft-benchmark.md#L60-L96) · [启动参数检查](https://github.com/InferMatrixLab/InferRSI/blob/5391f816a47c9c763f8cf25cfba82afdb8aa2ecb/src/inferrsi/benchmark/tasks/qwen4-35b-ttft-npu/benchmark.py#L1517-L1525) | 12 月 29 日合并的 W4A8、C1、128K 任务默认面向两张 910B4，TP2。基线和候选都须显式关闭前缀缓存，逐条检查[预热与计时请求](https://github.com/InferMatrixLab/InferRSI/blob/5391f816a47c9c763f8cf25cfba82afdb8aa2ecb/src/inferrsi/benchmark/tasks/qwen4-35b-ttft-npu/benchmark.py#L1283-L1346)的唯一前缀和 `cached_tokens`（默认上限 0，缺失拒收）。换配置后重采基线，按 Needle 召回、自然停止和 TPOT 退化上限验收。A3、A5 预留配置即使放行也只给 `INCONCLUSIVE`。 |

**优化 Agent 的两次搜索可以配对吗？** [InferRSI 12 月 29 日合并的离线比较协议](https://github.com/InferMatrixLab/InferRSI/blob/d61c89f1e9073d8d648f31ee7b92caec4b473738/src/inferrsi/benchmark/README.md#L87-L108)要求事先确定重复方式。[构造测试](https://github.com/InferMatrixLab/InferRSI/blob/d61c89f1e9073d8d648f31ee7b92caec4b473738/tests/benchmark/test_evaluation_compare.py#L21-L58)中，两组相对基线的收益按执行顺序分别为 `(2, 3, 200)` 和 `(100, 1, 100)`。独立重复比较两组中位数，得到 3/100 = 0.03。若负载、种子和设备条件确实按第 2、3、1 轮对应，[按 `pair_key` 配对](https://github.com/InferMatrixLab/InferRSI/blob/d61c89f1e9073d8d648f31ee7b92caec4b473738/src/inferrsi/benchmark/evaluation/comparison.py#L123-L184)的比值为 2、0.03、2，中位数为 2。两种设计甚至会给出相反方向。缺一轮时保留空位，只报可观察子集，不能看完结果再配对。

</details>

## Industry practice & engineering developments

先统一接口、结束事件、质量要求和排空窗口。DeepInfer 离线步频要结合接受长度折算吞吐，Dynamo 部分评分只计达标请求的输出 token。火山方舟按输入 token 加权算缓存命中。[Go SDK 何时重试，怎样确认流结束？](#方舟-go-sdk-重试几次怎样确认流已完成)

<details>
<summary>火山方舟 · 前缀复用、多轮历史、重试与流结束</summary>

**火山方舟如何区分前缀复用与多轮历史？** [上线前性能评测指南](https://docs.volcengine.com/docs/ark/go-live-benchmark-guide?lang=zh)分 `run_prefix.sh` 与 `run_multiturn.sh`。同机同网、相同并发和生成上限下，前者固定共享前缀与独有后缀长度，后者按会话和轮次看上下文增长。报告 TTFT 含网络往返，E2E 到最后内容包，缓存命中率按 `Σcached_tokens / Σprompt_tokens`。例如两次调用分别为 90/100 和 0/900，合并后为 9%，逐请求均值却为 45%。这是文档口径的算例，不能从接入点读数反推内部路由、KV 驻留或清退策略。

#### 方舟 Go SDK 重试几次，怎样确认流已完成？

用 v1.2.81 和本地 `RoundTripper` 模拟 [Chat 建流](https://github.com/volcengine/volcengine-go-sdk/blob/ed08bb39ccc2585ccf7069c89c810d6cdc46504f/service/arkruntime/client.go#L516-L538)，依次返回 429、429、200。[默认](https://github.com/volcengine/volcengine-go-sdk/blob/ed08bb39ccc2585ccf7069c89c810d6cdc46504f/service/arkruntime/config.go#L9-L56) `RetryTimes=2`，[含首次最多尝试 3 次](https://github.com/volcengine/volcengine-go-sdk/blob/ed08bb39ccc2585ccf7069c89c810d6cdc46504f/service/arkruntime/utils/retry.go#L23-L44)。两次限流都返回 `{"error":{"message":"rate"}}`，[`APIError` 429 触发重试](https://github.com/volcengine/volcengine-go-sdk/blob/ed08bb39ccc2585ccf7069c89c810d6cdc46504f/service/arkruntime/client.go#L635-L645)，实测 1 次调用发出 3 次 HTTP 请求。将[错误正文](https://github.com/volcengine/volcengine-go-sdk/blob/ed08bb39ccc2585ccf7069c89c810d6cdc46504f/service/arkruntime/client.go#L674-L688)换成 `not-json`，只发 1 次。换成空正文，`RequestError` [解包](https://github.com/volcengine/volcengine-go-sdk/blob/ed08bb39ccc2585ccf7069c89c810d6cdc46504f/service/arkruntime/model/error.go#L46-L48)出 `io.EOF`，又发 3 次。

拿到流后，用 [`Recv()`](https://github.com/volcengine/volcengine-go-sdk/blob/ed08bb39ccc2585ccf7069c89c810d6cdc46504f/service/arkruntime/utils/stream_reader.go#L87-L133) 读相同正文，一份追加 `data: [DONE]` 行，另一份直接关流。两者最终都返回 `io.EOF`，只有前者置 `IsFinished=true`。单列缺终止标记的请求，建流重试不会补发后半段。

</details>

<details>
<summary>DeepInfer 步频、假设接受率、采集扰动与评分失败</summary>

**DeepSeek：离线一“步”与线上一个 token。** [DeepInfer 公布的 Pareto 曲线](https://github.com/deepseek-ai/DeepInfer/blob/f894829c56c72ac9cfc5ecae95fbe3583c9b0e60/README.md#L85-L96)在 Ascend 950 上用 8 卡 prefill、64 卡 decode。[benchmark 计数器](https://github.com/deepseek-ai/DeepInfer/blob/f894829c56c72ac9cfc5ecae95fbe3583c9b0e60/examples/benchmark.py#L392-L419)按 `avg_SPS × 活跃请求数 × (1+nextn) / CP` 报 decode tok/s/卡。默认 64 个请求、`nextn=5`，相当于每步按 384 个 token 全收。但 [128K 的 NPU sweep](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/examples/README.md#L161-L179) 用 `nextn=3`、EP64、CP1，[关闭变长接受](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/examples/sweep/run_sweep.sh#L32-L35)后，[绘图](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/examples/sweep/plot_pareto.py#L58-L68)给用户速度和每卡吞吐同乘 `1 + 3 × 0.75 = 3.25`，75% 是假设值。尚未合并的 [#361](https://github.com/deepseek-ai/DeepInfer/pull/361) 提议[统计提交量](https://github.com/deepseek-ai/DeepInfer/blob/030e462e2871abc62d9f6090825e868c784004ec/examples/_decode_metrics.py#L19-L41)，取各 DP driver 都无 flush 的共同区间，按连续段累加最慢耗时，再按 driver 数和 CP 折算。

[`PROFILE` 的窗口说明](https://github.com/deepseek-ai/DeepInfer/blob/f894829c56c72ac9cfc5ecae95fbe3583c9b0e60/examples/README.md#L77-L89)指出导出时把两步 prefill 和三步 decode 首尾拼接，中间的预热和测速不在图里。B=1 时 trace 内步时最多增加近 50%，结束后仍可残留约 7–11% 的扰动。因此从 decode 采集前的稳态窗口取 SPS，只用 trace 看组成。[批不变性](https://github.com/deepseek-ai/DeepInfer/blob/f894829c56c72ac9cfc5ecae95fbe3583c9b0e60/tests/models/test_batch_invariant.py)另测同一 prompt 在不同组批下的结果。

12 月 1 日 [DeepSeek 线上披露](https://mp.weixin.qq.com/s/8Y1J1SYx3F6qTCtIlD3pWg)（[可读的数字转述](https://original.ifeng.com/c/8yVWc84vTIv)）针对 950DT-PC16 的生产流量，输入缓存命中率 97.20%，每卡 prefill 26.03K tok/s 不含命中、929.6K 含命中。两种分子相差约 36 倍，不能据此推断算子提速。

**把相同历史与自由生成分开验收。** DeepInfer [`_run_batch_invariant`](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/tests/models/test_batch_invariant.py#L52-L68) 设置 `DEEPINFER_BATCH_INVARIANT=1`。[组批先生成](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/tests/models/test_batch_invariant.py#L85-L105)，逐条复查时把批内输出 ID 写入 `golden_token_ids`，经[引擎传给序列](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/deepinfer/engine/llm_engine.py#L584-L604)。[比较项](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/tests/models/test_batch_invariant.py#L40-L46)包括采样 ID、logprob、top-5 ID 及对应 logprob。这样可以沿同一条历史定位首次数值分歧。若产品要求自然终止下任务成功，另在不注入参考 token 的条件下检查结束原因、答案与多轮工具调用，保留失败输出。

**同一输出也可能换一个分数。** DeepInfer 的[离线评分器](https://github.com/deepseek-ai/DeepInfer/blob/f894829c56c72ac9cfc5ecae95fbe3583c9b0e60/eval/score.py#L52-L82)把非空且非 `stop` 的结束原因（如 `length`）判错，跳过 LLM judge。缺失结束原因不触发这条规则。于是两份同样含正确答案的文本，一份正常结束、一份截断，可以得到不同结果。[未解析比例](https://github.com/deepseek-ai/DeepInfer/blob/f894829c56c72ac9cfc5ecae95fbe3583c9b0e60/eval/score.py#L191-L199)的分母仅是实际送评的 rollout，而[规则与 judge 一致率](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/eval/score.py#L191-L204)却按整批算。若一批全是 `length`，两列都为错，一致率可达 100%，实际送审数是 0。[#429](https://github.com/deepseek-ai/DeepInfer/pull/429) 提议[只比可解析且有判决的样本](https://github.com/deepseek-ai/DeepInfer/blob/8edeff45c64ea452ebf4c5625df113b5e9e8abad/eval/score.py#L191-L197)，无可比样本时返回空值，尚未合并。比较生成预算时另报完成、送审、可比三项计数，保留原文、结束原因与评分器版本。

</details>

<details>
<summary>GuideLLM 接受率与 Dynamo 的两种 goodput</summary>

**平均接受率按请求还是按草稿 token 加权？** GuideLLM [12 月 19 日合入的统计](https://github.com/vllm-project/guidellm/blob/3c42ab7ef9219342e6343407b9ce3aa98589d60c/docs/en/guides/metrics.md#L38-L60)要求 vLLM 开 `--per-request-spec-decode-metrics summary` 或 `detailed`，流式响应还要包含 usage。两条成功请求分别接受 2/4、0/16 个草稿 token。[先汇总计数](https://github.com/vllm-project/guidellm/blob/3c42ab7ef9219342e6343407b9ce3aa98589d60c/src/guidellm/benchmark/metrics/speculative.py#L369-L420)得 10%，逐请求等权平均得 25%。若分别验证 2 和 8 步，含额外目标 token 的接受长度相应为 1.2 和 1.5。别拿请求均值估整机产出。

**NVIDIA Dynamo：相同的 goodput 排名，排空积压的速度可能不同。** [v1.8.0 的实验性 Sweeper](https://github.com/ai-dynamo/dynamo/blob/96860ccd59476b3531cde661bd4e381aab0fd16f/docs/fern/pages/developer-guide/knowledge-base/modular-components/ai-simulate-experimental/sweeper-experimental/optimization-goals.md#L28-L78)看达标请求贡献的**输出 token**，vLLM 则计达标请求数。每卡口径除以按时间平均的已配置 GPU 数。[Planner 在线调参的回放评分](https://github.com/ai-dynamo/dynamo/blob/96860ccd59476b3531cde661bd4e381aab0fd16f/components/src/dynamo/planner/retune/sweep.py#L418-L469)还把 Goodput 折回固定到达窗口，Throughput 却保留排空时间。[上游构造测试](https://github.com/ai-dynamo/dynamo/blob/96860ccd59476b3531cde661bd4e381aab0fd16f/components/src/dynamo/planner/tests/unit/test_retune_sweep.py#L127-L155)：900 s 窗口、2 卡、60 万输出 token 中 30 万达标，排空另用 100 或 300 s。两者 Goodput 都是 333.3 tok/s，Throughput 则为 600 与 500 tok/s。这是评分单测。

**同一项目的实机图又换了分子。** [Planner Retune 报告的计分说明](https://github.com/ai-dynamo/dynamo/blob/96860ccd59476b3531cde661bd4e381aab0fd16f/docs/fern/pages/blog/2026/planner-retune.mdx#L112-L115)将图中的 goodput 按达标**请求数**计算。[H200 波动负载实验](https://github.com/ai-dynamo/dynamo/blob/96860ccd59476b3531cde661bd4e381aab0fd16f/docs/fern/pages/blog/2026/planner-retune.mdx#L255-L335)用 AIPerf 向两组 Qwen3-32B、vLLM 0.33 部署各按固定时刻回放一次相同的两小时轨迹，共 3,472 条请求。两边均可伸缩到 1–4 卡，第二小时实验组同时调整路由和缩容参数。达标率 62.5%→68.6%，平均占卡 2.93→3.08，每卡达标请求速率提高 4.6%。这是调参和容量共同变化的单次对照，实时调参[默认关闭，仅供开发集群](https://github.com/ai-dynamo/dynamo/blob/96860ccd59476b3531cde661bd4e381aab0fd16f/docs/fern/pages/kubernetes/auto-deployment/planner-live-retune.md#L13-L20)。

</details>

<details>
<summary>MiniMax M4 频率联动和多层延迟</summary>

**MiniMax M4 的收益来自哪几个算子？** [2026 年 12 月技术报告 §3.3.4](https://github.com/MiniMax-AI/MiniMax-M4/blob/d9eb072eccf724f68ad96c53d0a57cd887d4843c/docs/MiniMax_M4_Technical_Report.pdf)在持续 prefill 下交错跑 ABBA 并记录频率。改变输出投影的分块顺序与数据复用后，多层时延降低近 6%，其中过半收益来自未改代码的下游 MSA2 和 MoE 算子频率升高。按[系统说明](../../organizations/MiniMax.md#minimax-m4--modelsystemhardware-co-design-2026-12-04)区分 §3.2.4 中 MGraph 对同步训练做的全 rank 关键路径回放。图 1 在相同用户速度下比较不同模型和硬件，图 6 排除 indexer/TopK，图 12 为分析估算。报告不足以还原生产服务调度。

</details>

<details>
<summary>MiniMax M4 · 原始 ABBA 对照与图表口径</summary>

**MiniMax M4 (Dec 2026, first-party report).** In [§3.3.4](https://github.com/MiniMax-AI/MiniMax-M4/blob/d9eb072eccf724f68ad96c53d0a57cd887d4843c/docs/MiniMax_M4_Technical_Report.pdf), interleaved ABBA runs with frequency measurements expose power coupling during sustained prefill. Changing the output projection’s tile order and data reuse cut multi-layer latency by nearly 6%. Over half the gain came from unchanged downstream MSA2 and MoE kernels running at higher clocks. The [system map](../../organizations/MiniMax.md#minimax-m4--modelsystemhardware-co-design-2026-12-04) also covers MGraph (§3.2.4), whose all-rank critical-path replay estimates the impact of removing a slowdown in synchronous training. Figure 1 compares different models and hardware at matched user speed, Figure 6 excludes indexer/TopK and Figure 12 is analytical.

</details>

<details>
<summary>AgentX 的可比配置、SageMaker 目标与阿里卡时</summary>

**同一条 Pareto 曲线，运行参数相同吗？** [AMD 12 月的 GLM-5.3-Flash 报告，表 1、2](https://www.amd.com/en/developer/resources/technical-articles/2026/tokenspeed-sets-the-state-of-the-art-for-glm-5-3-flash.html)用 TokenSpeed 在 4×MI355X、TP4、FP8 KV 下回放 AgentX，每点 3,600 s。会话并发从 1 到 48，每卡输入加输出从 6,236 升到 68,699 tok/s，P90 交互速度从 360 降到 75 输出 tok/s/人，后者排除了排队和 TTFT。核对 InferenceX 的 [C1](https://github.com/SemiAnalysisAI/InferenceX/blob/21f31766e26affcb8600436dcd62c377c5db7d96/inferencex-e2e/benchmarks/single_node/srt-slurm-recipes/glm5.3flash/tokenspeed/mi355x-fp8/agentx/agg-variants.yaml#L58-L107) 和 [C48](https://github.com/SemiAnalysisAI/InferenceX/blob/21f31766e26affcb8600436dcd62c377c5db7d96/inferencex-e2e/benchmarks/single_node/srt-slurm-recipes/glm5.3flash/tokenspeed/mi355x-fp8/agentx/agg-variants.yaml#L202-L218)，MTP 步数从 5 降到 3，后者还启用混合组批和每卡 160 GB 主机缓存。吞吐曲线用合成的参考接受长度，真实采样另见表 4。

**推荐排第一就达标了吗？** [SageMaker AI 的数值目标](https://aws.amazon.com/blogs/machine-learning/set-numeric-targets-in-amazon-sagemaker-ai-inference-recommendations/)每个任务只设一项 `PerformanceTarget.Constraints`。延迟看单副本 p50 或 p90，吞吐或费用按部署规模判定。[官方示例](https://docs.aws.amazon.com/sagemaker/latest/dg/generative-ai-inference-recommendations-numeric-targets.html)要求 TTFT ≤300 ms，首选配置仍为 341.2 ms、`NOT_MET`。保留 `TargetEvaluations`、失败比例和副本路由条件。缺失评估字段时应检查 SDK 与账户支持，不能认定已执行此约束。

**另一种工业 trace 记录的是卡时。** [Alibaba xMaaS 公开字段](https://github.com/alibaba/clusterdata/blob/3858992ca41bf92082e6d6522ddf0bebd14e838b/cluster-trace-v2026-maas/docs/schema.md#L10-L56)中 daily 表按实例天内分段，`gpu_hours` 可加。weekly 表把 20 s 观测聚合成 5 min 均值。若要还原所有观测的均值，按各窗口贡献的 `samples` 加权。[发布说明](https://github.com/alibaba/clusterdata/blob/3858992ca41bf92082e6d6522ddf0bebd14e838b/cluster-trace-v2026-maas/README.md#L39-L53)另列按小时的应用样本。用它按 online/offline、预填充/解码和设备类型分析分配卡时、常驻显存。不要从五分钟均值“重建”请求到达、TTFT 分位数或峰值利用率。

</details>

**证据顺序。** 先用公开配方重建 shape、parallelism 和 oracle；再用实时 trace 或固定 SLO 对比；最后才用离线 sweep 或仿真解释现象。MiniMax 的跨 rank what-if 与 DeepSeek 的 offline Pareto 都是分析方法，不是另一套 benchmark result。可按[核验规则](../../STRICT_REVIEW.md)复查数据来源。

要判断是否上线，仍要看端到端对照和受损请求。
