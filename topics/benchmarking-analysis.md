# Benchmarking & Systems Analysis

[← Topics](README.md) · [← Home](../README.md)

[固定平台实验](#固定平台实验) · [同题对照](#同题对照) · [问题速查](#问题速查) · [上游](#open-source-ecosystem) · [企业实践](#industry-practice--engineering-developments)

## Overview & principles

Systems analysis connects workload, hardware, execution traces and observable latency/throughput/quality. Separate microbenchmarks, production traces, simulation and end-to-end serving; identify what is actually on the critical path.

## Open-source ecosystem

### 固定平台实验

[固定实验平台](README.md#固定实验平台) · vLLM `v0.32.0` + vLLM-Ascend `v0.32.0rc1`

**客户端排队改变了哪个达标指标？** 固定同一请求序列、计划到达间隔、随机种子、缓存状态与服务配置，对比不同客户端并发上限。[客户端等待](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L969-L985) `client_queue_time` 从创建任务前计到请求函数打点，含调度和等待并发名额，不含任务创建前的迟到。[结果汇总](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L1318-L1327)只在设置并发上限时汇总成功请求的队列延迟，额外的含等待 E2EL 还要求有限请求率。将失败、超时及未如期发出的请求单列。

**判读**　[内置 goodput](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L624-L663)按请求函数起点逐条判断成功请求是否同时达标，不含客户端等待。输出计数 ≤1 时，TPOT 按 0 参与判断，却不进入均值。另按计划到达重算 TTFT 和 E2E，TPOT 仍从首个输出后计算。不同分布的 p99 不能相加。

**边界示例**　计划 0 ms 到达，[创建任务前](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L1070-L1081)已是 15 ms，[completions 在调用 `session.post` 前](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/lib/endpoint_request_func.py#L228-L270)打点为 40 ms，首个非空 `choices` 列表在 80 ms 到达。内置 TTFT 为 40 ms，加客户端等待后为 65 ms，从计划到达算是 80 ms，按 70 ms 门槛就会翻转。40 ms 不是网卡发包时刻，80 ms 也未必已有可见文字。

### 上游与跨平台资料

以下项目、PR、版本矩阵及 main 源码各有自己的适用范围。实验以本页上方的固定组合为准。

**捕获图内的开销如何归属？** [LLMProf · SC26](https://sc26.supercomputing.org/proceedings/papers/paper_pages/pap579.html) 的[报告第 10–11、23 页](https://sc26.supercomputing.org/proceedings/papers/paper_files/pap579s4-file2.pdf#page=10)示范用预分配 GPU 缓冲区记录区间，回放后恢复模型层级。以无采集为参照，H100 上总吞吐平均慢化倍数为 LLMProf 1.04、Nsight Systems 1.14、PyTorch 1.46。比较调度方案前先做一次开关采集的同配置对照，并分开看 TTFT 和 TPOT。

### 昇腾算子评测与整引擎验收

| 要验证什么 | 可用证据 | 复查要点 |
|---|---|---|
| 生成的算子能否在目标卡执行 | [CANNBench 公开任务](https://cannbench.com/benchmarks/official-tasks) · [V1.1.2 变更](https://cannbench.com/updates/cann-bench-v1-1-2-launch) · [光明实验室 A3 实践](https://www.gml.ac.cn/kydt/1015.html) | V1.1.2 的 53 个算子、1060 个公开用例未变，新增 950DT 元数据含按带宽推导的代理基线。分别保留实测卡型、用例、参考实现和通过率，A3 榜单与该版推导值不能混排。 |
| 厂商披露的能力覆盖哪些工作 | [DeepSeek V4.1-Flash-1214](https://api-docs.deepseek.com/zh-cn/news/news261214/) | Internal-Ascend-Kernel-Bench 针对 950DT 复杂算子，Internal-RSI-Infra-Bench 还含通信、容错和集群排障。两套均为内部评测，不能直接用公开 CANNBench 还原其分数。 |
| 优化是否经独立服务验收 | [InferRSI 架构](https://github.com/InferMatrixLab/InferRSI/blob/754085548376e782ced33436595697913cb479a7/docs/architecture.md) · [状态管理](https://github.com/InferMatrixLab/InferRSI/blob/754085548376e782ced33436595697913cb479a7/src/inferrsi/harness/manager/_state.py) | 对启用服务评测的任务，沿 `_service_final_reason` 检查待处理尝试、轮次与截止时间；未完成规定轮次或已超时都不能直接交付搜索时的最高分。再用[整引擎基准](#系统优化-agent-的成绩能否在新流量上复现)对比固定负载与独立复验。 |

### 从压测的到达过程读起

- **固定平台的客户端到达。** [到达生成器](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L454-L516)在不使用 trace 时间戳、有限固定速率、无 ramp 且累计间隔非零时，将末次计划到达缩放至请求数除以目标速率。`burstiness=1` 的原始间隔服从指数分布，仍要另存缩放后的计划时刻。[保存逐请求明细](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L2380-L2397)用 `--save-result --save-detailed`；[`start_times - queue_times`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L1290-L1298)逐项只能还原创建任务前的时刻。
- **SGLang：文件里叫会话，压测是否真的等待回复？** [生成器选择](https://github.com/sgl-project/sglang/blob/dc392032c2813fa5141842e34a98eb73f4836165/python/sglang/benchmark/serving.py#L1569-L1591)中 native `sglang` + Mooncake 读取毫秒时间戳并忽略 `--request-rate`；[`--mooncake-num-rounds` 的实现](https://github.com/sgl-project/sglang/blob/dc392032c2813fa5141842e34a98eb73f4836165/python/sglang/benchmark/datasets/mooncake.py#L63-L124)按原始记录的开始时间到达，却将该记录的各轮连续发出，用占位的 `story` 补历史，而不等待前一轮真实回复。它适合构造共享前缀的 burst，不是闭环工具会话。普通 [rate 模式](https://github.com/sgl-project/sglang/blob/dc392032c2813fa5141842e34a98eb73f4836165/python/sglang/benchmark/serving.py#L1091-L1131)才按有限 rate 采样指数间隔；并发上限可以让实际 HTTP 发送落后。
- **MLPerf：区分 scenario、合规指标和目标部署。** [LoadGen](https://github.com/mlcommons/inference/blob/master/loadgen/README.md)的 Offline/Server 是不同的到达和指标设定；[规则](https://github.com/mlcommons/inference_policies/blob/master/inference_rules.adoc)还约束准确率和有效运行。比较官方结果要固定版本、模型/质量档、division、scenario 和系统规模；Server 的随机到达不能代替你的 trace 或用户会话模型。

### Trace 要保留哪一种因果关系？

| 输入与回放 | 能保留 | 不能据此推出 |
|---|---|---|
| [BurstGPT 请求日志](https://github.com/HPMLL/BurstGPT/blob/main/README.md) | 到达时间、请求和响应长度、状态等生产分布，用于外生波动 | 原始 prompt、prefix identity、逐轮依赖；相同长度不代表相同 KV |
| [Mooncake FAST’25 发布说明](https://github.com/kvcache-ai/Mooncake/blob/c5a92b45bc43b2b14cfd11b2081f07e5b292df92/FAST25-release/README.md#L17-L57) + [GuideLLM Mooncake 模式](https://github.com/vllm-project/guidellm/blob/0cb73f86ceee5647fe4949db62185035638706a8/docs/en/guides/trace_replay.md#L85-L98) | 两份真实 trace 保留采样窗口内相对到达毫秒、长度与共享的 512-token prefix block ID；第三份 synthetic 的到达是 Poisson 生成。记录具体文件，不混用更早的 arXiv 单文件 | GuideLLM 每行独立、同一 `copies` pass 内共享重映射 ID；既不复现工具依赖，也不证明目标引擎已分配或读取同一物理 KV |
| [GuideLLM 多轮调度](https://github.com/vllm-project/guidellm/blob/0cb73f86ceee5647fe4949db62185035638706a8/src/guidellm/benchmark/profiles/replay.py#L23-L40)与 [OTel 输入分组](https://github.com/vllm-project/guidellm/blob/0cb73f86ceee5647fe4949db62185035638706a8/src/guidellm/data/deserializers/trace_otel.py#L621-L650) | 有前驱、时间及 duration 的输入可分别保留原定时刻或完成后的空闲。对于逐 span 一行的 OTel 文件，只有相邻的相同 `trace_id` 才归为同一会话 | 交错输入 A,B,A 会形成三个会话；[上游测试](https://github.com/vllm-project/guidellm/blob/0cb73f86ceee5647fe4949db62185035638706a8/tests/unit/data/deserializers/test_trace_otel.py#L591-L620)覆盖此例。先分组/核对服务调用数；工具 span 不作为请求发送，回放成功不等于重跑任务成功。[dispatch delay](https://github.com/vllm-project/guidellm/blob/0cb73f86ceee5647fe4949db62185035638706a8/docs/en/guides/metrics.md#L242-L258)还需拆分前驱未完成与前驱完成后仍未发出；`users/concurrent` 没有独立的开放到达目标，勿照搬这项解释 |
| [TraceLab cache accounting](https://github.com/uw-syfi/TraceLab/blob/main/docs/prompt_cache_accounting.md) 与 [FreeInference §7](https://arxiv.org/html/2612.11778v1) | 前者让人核对各提供方已缓存和新增 token 的口径；后者区分 benchmark agent 与真实人驱动会话的长间隔与上下文增长 | `prefix_tokens` 单个计数不构造每段共享身份；FreeInference Fig. 10 的 15 分钟成本最低是该定价假设下的建模，不是测出来的 GPU/NPU 统一 TTL |

**最小反例。** 原 trace 第 1 轮 0 ms 发出、100 ms 完成，第 2 轮 300 ms 发出。目标端第 1 轮若变成 360 ms，独立请求的固定到达仍在 300 ms 发送；有依赖的 `timestamp` 最早 360 ms，`idle_gap` 则在 560 ms。三者对 queueing、活跃会话数和 warm KV 的压力不同；要先说明要复现什么才有资格比较。

**Mooncake 的请求分母和 token 分母。** 对 [官方 FAST’25 trace](https://github.com/kvcache-ai/Mooncake/tree/ebb4dc703813154d759bf7db4d5484a214403465/FAST25-release/traces)，按 timestamp 分组；每组先查更早出现的最长有序 hash 前缀，再插入整组，每块 512 token，仅计完整块。两种独立 CPU 算法得到相同结果，不模拟 prefill 完成、容量、淘汰或 DMA：

| Trace | 至少一块候选匹配的请求 | 候选前缀 token / 输入 token |
|---|---:|---:|
| Conversation | 12,021 / 12,031（99.92%） | 37.33% |
| Tool & Agent | 23,592 / 23,608（99.93%） | 57.02% |
| Synthetic | 1,761 / 3,993（44.10%） | 65.04% |

有任意候选块的比例不能替代 token 分母，更不能替代物理已就绪并跳过 prefill 的 token。

### 把 client、engine 与设备日志对齐

1. **固定输入与负载。** 写明 trace 来源版本/采样区间，以及输入/输出长度、tokenizer、prefix 重用和冷暖策略；注明闭环并发或开环到达、实际发出和失败/取消，单独测隔离负载及逼近 SLO 的负载。
2. **标明首包和后续间隔究竟是哪个事件。** vLLM 的 [OpenAI completions 客户端](https://github.com/vllm-project/vllm/blob/5e3e86e77e1172227be9625e1a5b33a81b155a95/vllm/benchmarks/lib/endpoint_request_func.py#L279-L318)收到首个非空 `choices` 列表即计 TTFT，即便 `text` 为空；[chat 路径](https://github.com/vllm-project/vllm/blob/5e3e86e77e1172227be9625e1a5b33a81b155a95/vllm/benchmarks/lib/endpoint_request_func.py#L475-L506)过滤没有流式输出的 choice。SGLang [native `/generate`](https://github.com/sgl-project/sglang/blob/dc392032c2813fa5141842e34a98eb73f4836165/python/sglang/benchmark/serving.py#L773-L796)将一个 SSE 间隔平摊到这次增加的 token；其 [OpenAI chat](https://github.com/sgl-project/sglang/blob/dc392032c2813fa5141842e34a98eb73f4836165/python/sglang/benchmark/serving.py#L550-L577)先记有内容的 chunk，[`sglang-oai[-chat]` 的投机汇总](https://github.com/sgl-project/sglang/blob/dc392032c2813fa5141842e34a98eb73f4836165/python/sglang/benchmark/serving.py#L1154-L1187)在取得正 acceptance length 时还会按重分词数摊平。后续一个包带来 4 个 token、距上包 40 ms：客户端真正停顿一次 40 ms，native 统计可以是四个 10 ms，均不是设备逐 token 时间戳。并排保存原始 SSE 时刻、服务端 commit 数、工具/推理与首个用户可见文本；用关联 ID 对齐队列、prefill、decode、transfer 和各 rank 的关键路径。
3. **P/D 拆分时，先问 TTFT 从哪台机器起算。** SGLang 的 prefill-first 路由可以转发 P 的接收时间；D 启用 header overrides 并收到 `x-override-pd-prefill-received-ts` 时，才把此前经过的时间加到 [TTFT 直方图](https://github.com/sgl-project/sglang/blob/a96652ab64d2b52c6f403a7add2e5d63c7a70570/python/sglang/srt/managers/tokenizer_manager.py#L4479-L4489)。[缺 header，或 P 的时钟超前](https://github.com/sgl-project/sglang/blob/a96652ab64d2b52c6f403a7add2e5d63c7a70570/test/registered/unit/managers/test_tokenizer_manager_rid_cleanup.py#L964-L1005)时不加；对齐主机时钟，仍单独量客户端首个可见 token。该改动不改 D 的本地端到端直方图，所以同一请求的 D 侧 TTFT 可以大于本地 E2E，不代表引擎变慢。
4. **固定平台先测性能，再定位等待。** [Ascend worker.profile](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/worker.py#L1360-L1388)在未启用 profiler 时拒绝采集，首次启动创建带 rank 后缀的 TorchNPU profiler，重启沿用首次名称。[本版封装](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/profiler/torch_npu_profiler.py#L36-L76)同时采集 CPU、NPU，且与 `msmonitor_use_daemon` 互斥。仅主机采集需另行配置工具。不同采集轮次另保留时间窗和运行编号。固定输入、图档位、拓扑和缓存状态，先报无采集结果，再对齐 host 提交、设备执行和 collective 的关键路径。服务端排队与客户端等待分开，跨 rank 的耗时不能简单相加。

### 从真实负载挑对照：先分观测单位，再看相关性

[SAGE 负载分析](https://workbench.sage.org.ai/workloads/index.html) 的公开结果是**预计算摘要**，不是保证可回放的原始请求轨迹。[采集目录](https://github.com/intellistream/auto-research-report-website/blob/716d5039424c51bd55089cf286a1eb0e82140585/public/workload-data/catalog.json)把工作负载分类与已有采集分开；同属某一类，不代表配置匹配或已有实测。模型调用开始时间也不一定是用户到达时间。选 benchmark 前，把以下三类单位分别落表：

| 观测单位 | 配对依据 | 拒绝哪种捷径 |
|---|---|---|
| 会话／任务 | 会话 ID、轮次依赖、工具等待、任务结果 | 把重试、探针或内部模型调用当作独立任务；只保留请求长度的边际分布。 |
| 外部请求／模型调用 | 可核验的逻辑请求 ID 与 attempt；同一指标的端点、单位、时钟和结束原因 | 用时间接近或字段同名做 join；把失败、截断和缺测混成 0，或跨时钟直接相减。 |
| Scheduler step／worker rank／profile window | trace 范围、批及 step ID、rank 与时钟对齐；记录请求覆盖和缺测原因 | 同一步服务多个请求，把整个 step 的时间重复计成每条请求的独占成本；把 rank 或 step 数当独立样本数。 |

**相关性排查，不是机制证明。** [FrontierScience TP2 公开摘要](https://workbench.sage.org.ai/workloads/index.html?capture=c4c2ffe74c440d19f782)把同一批的 160 条请求配对后，`decode_ns` 对 `ttft_ns` 的 Spearman ρ 约 −0.934；这不是“优化首字会让 Decode 变慢”的证据。[SWE-bench Pro 公开摘要](https://workbench.sage.org.ai/workloads/index.html?capture=a36947b06a3b47a92bb6)里 4,858 条请求的 client wall 与 server HTTP duration ρ 约 0.978，发布数据将其标为定义相关，不是独立的因果发现。前者先按源运行、负载、并发和输出规则重新分层；后者先校对端点与重试／等待，而不是优化相关系数。记录有效配对数／总数，以及独立运行或任务数：[页面会区分共测、执行配对与公式核验](https://github.com/intellistream/auto-research-report-website/blob/716d5039424c51bd55089cf286a1eb0e82140585/workloads/observatory.js#L647-L689)。

**让 benchmark 能否定你的解释。** 从同一批任务取得短／长上下文、冷／暖前缀、工具阻塞／立即可运行的分层；固定 tokenizer、质量、输出上限、到达或依赖规则，基线与新机制复用这些任务 ID。用请求分布和达标交集检查典型流量，再单列一种可复现的压力场景；如果只有带 profiler 的子集足够定位，只将归因写到该子集。禁止用两个不同数据集的摘要拼作 A/B。

### 先分清变慢的三种原因，再开 profiler

[SAGE「推理优化定位」](https://workbench.sage.org.ai/#/topics/inference-diagnosis)在这里归入测量与归因：从负载和症状选观测点、区分竞争解释，再指出该回到哪个技术专题。它不是固定平台实验手册，部署命令、原始 trace 和真实 A/B 仍留在对应研究项目。

[SAGE 推理优化定位 · 问题三、四、七](https://workbench.sage.org.ai/#/topics/inference-diagnosis?view=analysis) 的关键是**不同假设用不同对照**：

| 现象 | 对照与判据 |
|---|---|
| 工作量变了 | 先按执行阶段、真实 token／图档形状、上下文与 batch 匹配；同 RPS 不能控制每步工作量。若匹配后差异消失，先解释工作量，不归为算子回归。 |
| 相似工作量里偶发慢步 | [StriaTrace §5.4.1、Fig. 7](https://www.usenix.org/system/files/osdi26-wu-haonan.pdf#page=8) 用按 token 数条件化的历史 P99 筛异常；在论文 P/D 设定中，P 用批内 prompt 长度和，D 用 batch size。它是经验异常边界，不是设备性能上限。用同类正常步与异常步对齐关键依赖；通信 span 变长时先区分晚到等同步和到齐后通信确实慢。 |
| 同样的活一直做得慢 | 冻结上一版或一组可行配置，重放同一负载；滚动基线可能把持续退化学成正常。StriaTrace [§7、附录 C.2](https://www.usenix.org/system/files/osdi26-wu-haonan.pdf#page=19) 的跨版本案例查出了 H20 上 FlashAttention tile 从 `(64,128,128)` 落到 `(128,128,128)`。无告警不等于没回归，也不等于没有优化空间。 |

**局部变快之后，复测服务而不是相加 span。** [vLLM #63096](https://github.com/vllm-project/vllm/pull/63096) 在 MI355X、`k=3` 把单独计时的草稿循环缩短 16%–19%，但服务吞吐在并发 1/8/32 只变动 +0.1%/+0.2%/−0.6%，作者未宣称净吞吐收益。性能轮不挂重采集；另取同形状的诊断轮，检查少掉的时间原本是否挡在请求关键路径上。

**相同的用户延迟，可能需要完全不同的修复。** [SAGE SLO 单请求回放](https://workbench.sage.org.ai/#/topics/slo-inference-execution) 的教学设定中，四 token 在 80/100/120/140 ms 到达。第二个 Decode 步加 30 ms，无论是混入 Prefill 还是等慢 rank，TTFT 仍为 80 ms，TPOT 都从 20 变 30 ms，最大 ITL 都从 20 变 50 ms。不要用客户端曲线替代根因：先看这个 step 的真实 prefill/decode 行，再看各 rank 进入同步点的时间与到齐后的通信。对比实验一次改变一个因素，保留另外一个作为负对照。该算例按逐 token 返回，不是实机数据，也不是适用于投机合包的 ITL 定义。

### 请求都达标了吗？先还原联合分布，再选择分母

**两个 p99 都合格，不等于 99% 的请求同时合格。** 设 1,000 个成功请求，TTFT 和 TPOT 各有 9 个超限，其余都明显低于各自阈值。两项边际分布完全不变：超限 ID 重合时 991 个同时达标，完全错开时只有 982 个。vLLM [逐请求做交集](https://github.com/vllm-project/vllm/blob/562b8b37a009ec6062cb0de38ff5856af980c5cd/vllm/benchmarks/serve.py#L657-L716)，再除以[整次时长](https://github.com/vllm-project/vllm/blob/562b8b37a009ec6062cb0de38ff5856af980c5cd/vllm/benchmarks/serve.py#L805-L813)得到达标请求每秒。按同一 ID 表另列失败、取消、未发送；没有每请求配对记录，就不能用两张直方图恢复这个交集。

**传输没报错，也不等于所有状态逐字节一致。** vLLM [双端启用 KV checksum](https://github.com/vllm-project/vllm/blob/562b8b37a009ec6062cb0de38ff5856af980c5cd/vllm/config/kv_transfer.py#L117-L125)默认关闭，[平台判断](https://github.com/vllm-project/vllm/blob/562b8b37a009ec6062cb0de38ff5856af980c5cd/vllm/distributed/kv_transfer/kv_checksum/checksum.py#L137-L148)要求 Triton 和 CUDA-like 或 XPU。验收 P/D 时把下面三种情况分开：

| 观察 | 如何判读 |
|---|---|
| 完整覆盖且校验相等 | [普通 attention 块的算法](https://github.com/vllm-project/vllm/blob/562b8b37a009ec6062cb0de38ff5856af980c5cd/vllm/distributed/kv_transfer/kv_checksum/checksum.py#L5-L51)按请求中的绝对 token 位置、片内位置与全局层/头给 8 字节片段加奇数权，模 2⁶⁴ 求和。能检出单片变化，但多片可以抵消。[#74148 的反例](https://github.com/vllm-project/vllm/pull/74148)：首层首头两个 token 各两片，量值 (1,0)、(0,1)，交换前后分别为 1+7 和 3+5，都等于 8。 |
| 覆盖不齐或校验不符 | [P 块长 32、D 块长 16、本地命中 16](https://github.com/vllm-project/vllm/blob/562b8b37a009ec6062cb0de38ff5856af980c5cd/tests/v1/kv_connector/unit/test_kv_checksum_scheduler.py#L650-L674)时，D 只拉到 P 首块的后半，无法拿整块和单独半块比较。它是未验证，不是已证实损坏；[两者均可触发失败策略](https://github.com/vllm-project/vllm/blob/562b8b37a009ec6062cb0de38ff5856af980c5cd/tests/v1/kv_connector/unit/test_kv_checksum_scheduler.py#L706-L754)，需分开统计失败与本地重算。 |
| 两端都跳过某组 | [组覆盖单测](https://github.com/vllm-project/vllm/blob/562b8b37a009ec6062cb0de38ff5856af980c5cd/tests/v1/kv_connector/unit/test_kv_checksum_scheduler.py#L797-L816)中双方都跳过的组不参与判定，只有单端跳过则不能通过该组比较。逐组列出已核验范围，对未覆盖的状态另做抽样字节或确定性输出对照；别把没报 mismatch 计作全组通过。 |

## 组织资源 · 公开 MOD

| 观测对象 | 公开项目 | 读数边界 |
| --- | --- | --- |
| 多轮程序 | [AgentX Bench](https://github.com/vLLM-HUST/agentx-bench/tree/795554d052068ac9eb63f5a1d2cea468dbb48c50)、[SWE Prefix Reuse](https://github.com/vLLM-HUST/swe-prefix-reuse/tree/ef43ced21e870e2faa1122f89f831ddf39443bf6)、[EvoScientist](https://github.com/vLLM-HUST/EvoScientist) | 区分 256K 官方回放、闭环前缀复用和科研 Agent 应用。记录完整程序耗时、实际重算量与工具等待。 |
| 引擎事件 | [Request Lifecycle Profiler](https://vllm-hust.sage.org.ai/plugins.html#request-lifecycle-profiler)、[KV Transfer Observability](https://vllm-hust.sage.org.ai/plugins.html#kv-transfer-observability-migration)、[Profiling](https://github.com/vLLM-HUST/vllm-hust-profiling) | 用请求 ID 对齐入队、搬运、首次执行和结束。另跑无采集对照，检查事件遗漏。 |
| 统一评测 | [负载与证据库](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks)、[MMLU-Pro](https://github.com/vLLM-HUST/hust-eval-client-mmlu-pro)、[HLE-Verified](https://github.com/vLLM-HUST/hust-eval-client-hle-verified)、[FrontierScience](https://github.com/vLLM-HUST/hust-eval-client-frontierscience) | 固定题单、顺序与生成预算，分别报任务质量和输出吞吐，保留失败分母。 |
| 图与时间线 | [TraceLoom](https://vllm-hust.sage.org.ai/plugins.html#traceloom)、[Ascend Graph Memory Tracker](https://vllm-hust.sage.org.ai/plugins.html#memory-tracker) | TraceLoom 将 profiler 事件关联 scheduler step；Memory Tracker 记录图捕获显存分配并导出 Perfetto，后者仅有有限单卡覆盖。区分分析功能、采集开销和性能归因。 |
| 服务成本估算 | [LLM Serving Cost Pricing Model](https://vllm-hust.sage.org.ai/plugins.html#llm-serving-cost-pricing-model) | 离线 CLI 研究工具，按固定 workload 核对成本分母与资源用量；不声明进程内定价动作，也不替代真实吞吐/SLO 测量。 |

## Industry practice & engineering developments

**MiniMax M4 (Dec 2026; first-party report, §§3.1, 3.2.4, 3.3.4).** [System map](../organizations/MiniMax.md#minimax-m4--modelsystemhardware-co-design-2026-12-04): ABBA interleaving and measured frequency expose cross-operator power coupling; MGraph uses all-rank dependency critical paths and what-if replay. Figure 1 compares different models/hardware at matched user speed; Figure 6 excludes indexer/TopK; Figure 12 is analytical, not measured.

**DeepSeek：离线一“步”与线上一个 token。** [DeepInfer 公布的 Pareto 曲线](https://github.com/deepseek-ai/DeepInfer/blob/f894829c56c72ac9cfc5ecae95fbe3583c9b0e60/README.md#L85-L96)在 Ascend 950 上用 8 卡 prefill、64 卡 decode。当前 [benchmark 计数器](https://github.com/deepseek-ai/DeepInfer/blob/f894829c56c72ac9cfc5ecae95fbe3583c9b0e60/examples/benchmark.py#L392-L419)按 `avg_SPS × 活跃请求数 × (1+nextn) / CP` 报 decode tok/s/卡：默认 64 个请求、`nextn=5` 即按 384 token/步计，不能代替线上实际接受并交付的 token。[`PROFILE` 的窗口说明](https://github.com/deepseek-ai/DeepInfer/blob/f894829c56c72ac9cfc5ecae95fbe3583c9b0e60/examples/README.md#L77-L89)还记录 B=1 时 trace 内步时最多接近膨胀 50%，结束后仍可残留约 7–11% 的扰动；因此从采集前的独立稳态窗口取 SPS，只用 trace 看组成。[批不变性](https://github.com/deepseek-ai/DeepInfer/blob/f894829c56c72ac9cfc5ecae95fbe3583c9b0e60/tests/models/test_batch_invariant.py)另测同一 prompt 在不同组批下的结果。12 月 1 日 [DeepSeek 线上披露](https://mp.weixin.qq.com/s/8Y1J1SYx3F6qTCtIlD3pWg)（[可读的数字转述](https://original.ifeng.com/c/8yVWc84vTIv)）针对 950DT-PC16 的生产流量，输入缓存命中率 97.20%，每卡 prefill 26.03K tok/s 不含命中、929.6K 含命中。分子不同，不是同一算子的 36 倍性能提升。

**NVIDIA Dynamo：相同的 goodput 排名，排空积压的速度可能不同。** [实验性 Sweeper](https://github.com/ai-dynamo/dynamo/blob/f8811ac92ebd96b4d209fe4323962221ddec1f25/docs/fern/pages/developer-guide/knowledge-base/modular-components/ai-simulate-experimental/sweeper-experimental/optimization-goals.md#L28-L78)看达标请求贡献的**输出 token**，不是 vLLM 的请求数；每卡口径除以按时间平均的已配置 GPU 数。[Planner 在线调参的回放评分](https://github.com/ai-dynamo/dynamo/blob/f8811ac92ebd96b4d209fe4323962221ddec1f25/components/src/dynamo/planner/retune/sweep.py#L418-L469)还把 Goodput 折回固定到达窗口，Throughput 却保留排空时间。[上游构造测试](https://github.com/ai-dynamo/dynamo/blob/f8811ac92ebd96b4d209fe4323962221ddec1f25/components/src/dynamo/planner/tests/unit/test_retune_sweep.py#L127-L155)：900 s 窗口、2 卡、60 万输出 token 中 30 万达标，排空另用 100 或 300 s。两者 Goodput 都是 333.3 tok/s，Throughput 则为 600 与 500 tok/s。它检验评分规则，不是实机容量；按请求、按 token、按 GPU 秒优化前先写清业务目标。

**另一种工业 trace：卡时，不是请求。** [Alibaba xMaaS 公开字段](https://github.com/alibaba/clusterdata/blob/3858992ca41bf92082e6d6522ddf0bebd14e838b/cluster-trace-v2026-maas/docs/schema.md#L10-L56)中 daily 表按实例天内分段，`gpu_hours` 可加；weekly 表把 20 s 观测聚合成 5 min 均值。[发布说明](https://github.com/alibaba/clusterdata/blob/3858992ca41bf92082e6d6522ddf0bebd14e838b/cluster-trace-v2026-maas/README.md#L39-L53)另列按小时的应用样本。用它按 online/offline、预填充/解码和设备类型分析分配卡时、常驻显存；不要从五分钟均值“重建”请求到达、TTFT 分位数或峰值利用率。

**同一输出也可能换一个分数。** DeepInfer 的[离线评分器](https://github.com/deepseek-ai/DeepInfer/blob/f894829c56c72ac9cfc5ecae95fbe3583c9b0e60/eval/score.py#L52-L82)把显式非 `stop` 的结束原因（如 `length`）判错，不送 LLM judge；缺失结束原因不触发这条规则。于是两份同样含正确答案的文本，一份正常结束、一份截断，可以得到不同结果。[未解析比例](https://github.com/deepseek-ai/DeepInfer/blob/f894829c56c72ac9cfc5ecae95fbe3583c9b0e60/eval/score.py#L191-L199)的分母仅是实际送评的 rollout，而非整批请求。比较不同生成预算时保留原文、结束原因和评分器版本，另报完成率；不能把换评分器解释为引擎速度或模型能力变化。

**证据顺序。** 先用公开配方重建 shape、parallelism 和 oracle；再用实时 trace 或固定 SLO 对比；最后才用离线 sweep 或仿真解释现象。MiniMax 的跨 rank what-if 与 DeepSeek 的 offline Pareto 都是分析方法，不是另一套 benchmark result。可按[核验规则](../STRICT_REVIEW.md)复查数据来源。

## Foundations

| Paper | Venue | Representative affiliations | Why it matters |
|---|---|---|---|
| [Efficiently Scaling Transformer Inference](https://proceedings.mlsys.org/paper_files/paper/2023/hash/c4be71ab8d24cdfb45e3d06dbfca2780-Abstract-mlsys2023.html) | MLSys 2023 | Google Research | **[problem]** 大模型在 TPU 多芯片执行时，prefill、decode 对算力、通信和权重/KV 内存的压力不同。<br>**[gap]** 一套静态切分适合高吞吐，未必适合交互低时延；注意力头数也限制可用的分片。<br>**[approach]** 用分析模型对照 1D/2D weight-stationary、gathered 布局和 MQA，再实测效率和延迟的 Pareto 前沿。<br>**[evidence]** [MLSys 全文](https://proceedings.mlsys.org/paper_files/paper/2023/file/c4be71ab8d24cdfb45e3d06dbfca2780-Paper-mlsys2023.pdf) §4.4/Fig. 1：PaLM-540B、context 2,048 时，低延迟前沿 INT8 权重、batch 64 为 28.5 ms/token，BF16 最低 36.9 ms/token；batch ≥512 时比较的是每 token 的 chip-seconds，而非同一个延迟点。<br>**[takeaway]** 这里 INT8 减少权重读取，矩阵乘仍用 BF16；小 batch 在读权重时获益，batch 做大转为算术受限后，INT8/BF16 的单位 token 成本趋近。 |

**Related foundations:** [runtime scheduling](runtime-scheduling.md#foundations) and [distributed serving](distributed-serving.md#foundations).

## Research directions (6)

Engineering directions organize the research literature by primary mechanism; related work may cross topic boundaries.

| Direction | Papers | What to work on |
|---|---:|---|
| [Serving Benchmarks & Workloads](#serving-benchmarks--workloads-27) | 27 | Benchmark 定义、真实 Trace、Agent/多模态负载。 |
| [Performance & Efficiency Studies](#performance--efficiency-studies-31) | 31 | 端到端吞吐、尾延迟、能耗以及优化技术的独立评估。 |
| [Profiling & Diagnosis](#profiling--diagnosis-8) | 8 | 性能分析器、Tracing、可观测性和异常定位。 |
| [Models & Simulators](#models--simulators-20) | 20 | 性能建模、容量估计、仿真和边界分析。 |
| [Correctness & Reliability](#correctness--reliability-15) | 15 | 输出一致性、运行时 Bug、可靠性及数值语义检查。 |
| [Kernel Benchmarks](#kernel-benchmarks-10) | 10 | 单算子评测与自动生成 Kernel 的 Correctness/Speed 验收。 |
| **Total** | **107** | |

## 同题对照

先确认到达是否真的发出、失败是否还在分母、TTFT 是否从计划到达计时。联合达标吞吐按同一窗口内同时满足全部条件的完成请求数除以窗口秒数。分别通过两个边际分位数不能推出同一批请求联合通过。

**从上游到企业实现**

| [上游决策点（独立快照）](#上游与跨平台资料) | [企业公开证据与适用边界](#industry-practice--engineering-developments) |
|---|---|
| [vLLM 的秒桶](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L685-L724)按覆盖该秒的成功请求数计并发，按首个输出与后续 ITL 事件数计峰值。两个请求分别占 0–250、400–650 ms，`max_concurrent_requests` 为 2，实际从未重叠。若 [completions](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/lib/endpoint_request_func.py#L255-L275) 每个请求只有两次非空 `choices` 事件，另报 4 个输出 token，`max_output_tokens_per_s` 为 4，而[输出总量](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L744-L752)为 8。 | [DeepInfer](https://github.com/deepseek-ai/DeepInfer/blob/f894829c56c72ac9cfc5ecae95fbe3583c9b0e60/examples/benchmark.py#L392-L419)离线计数器按步频和配置槽位折算，[采集说明](https://github.com/deepseek-ai/DeepInfer/blob/f894829c56c72ac9cfc5ecae95fbe3583c9b0e60/examples/README.md#L77-L89)还记录了 trace 扰动。与线上已提交 token 对齐前，先恢复真实接受量和无采集窗口。 |

**重点问题** · 点击论文简称进入对应小组。中栏数字沿用作者实验，右栏的[验证范围](README.md#验证范围)针对[固定平台](#固定平台实验)，均为实验建议。

| 小问题与论文 | 已经验证到哪一步 | 结论边界与固定平台验证 |
|---|---|---|
| **相同 RPS 能复现缓存压力吗？**<br>[BurstGPT](#回放是否保留突发会话和缓存身份) · [TraceLab](#回放是否保留突发会话和缓存身份) · [KVCache Cache in the Wild](#回放是否保留突发会话和缓存身份) | [BurstGPT 图 13–14](https://arxiv.org/html/2401.17644v5#S5.SS1) 把两条流量的前 2000 请求都缩放到 0.326 RPS；更突发的一组平均 token 延迟和吞吐都更高，不是只打乱到达的消融。TraceLab 中非零的人工轮间等待中位 1.4 分钟，LLM span 中位 5.7 秒。《KVCache Cache in the Wild》两条轨迹的 80% 复用时间分别在 10 分钟与 10 秒内。 | 保留会话身份、工具停顿与复用距离，再打乱身份作对照。压掉等待会同时改变并发和缓存寿命。<br>**本版观测** · 保持计划到达和长度分布，打乱同会话前缀身份，再对照命中、重算与 TTFT。逐请求保存实际发出时间，排除限流改写负载。 |
| **接受长度相同为何速度和尾延迟不同？**<br>[On Evaluating Performance of LLM Inference Serving Systems](#哪项延迟真正预示-slo-或任务失败) · [SPEED-Bench](#投机接受率何时无法预测速度) · [When Does Better Acceptance Pay? A Controlled Study of Speculative Decoding](#投机接受率何时无法预测速度) | SPEED-Bench 的 70B、B32、贪心、草稿长 3 下，两法 AL 同为 2.44，速度为 1.60/1.90×。另一项 4×H100、0.25 QPS 的逐请求 TPOT 中位数改善，p99 却升至 AR 的 1.16×，不是逐 token 间隔的 p99。 | 按并发记草稿、验证、回滚与排队。再像预算扫描研究那样固定采样温度，找吞吐开始回落的位置。<br>**本版观测** · 对同一温度和负载的运行，按接受长度分桶，再比较相同桶内轮时、验证行数与尾间隔。保留未投机请求对总吞吐的贡献。 |
| **系统优化 agent 胜过同预算搜索吗，换流量还能赢吗？**<br>[InferenceBench](#系统优化-agent-的成绩能否在新流量上复现) · [ServerBench](#系统优化-agent-的成绩能否在新流量上复现) | InferenceBench 在单 H100 上按场景各给 2 小时；相对朴素 PyTorch 的四场景几何均值，SMAC 调 vLLM 为 11.53×，最佳 agent 为 8.08×。[ServerBench 图 12](https://arxiv.org/html/2611.06841v1#S10.SS5) 中，同一 27B 系统和 16 会话，开发与最终回放的合格价值比例从 76.0% 降至 16.8%；两组流量的初始可推进分支不同。 | 等预算搜索检验优化方法的增量，留出流量检验提交结果能否复用；两关分别验，不用一个综合分代替。<br>**代理实验** · 将调参和验收按会话与时间拆开。同一候选配置在两份未见流量上重放，分别记录正确性失败和达标吞吐，不把选优窗口当测试集。 |
| **每 token 能耗应该除以哪个数？**<br>[TokenPowerBench](#如何界定采样窗口与设备能耗边界) · [Only Accepted Tokens Count](#如何把能量分摊到有效输出和任务) | TokenPowerBench 在 405B/H100 上测到 FP8 权重较 FP16 每 token 能耗约低 30%。Only Accepted Tokens Count 限均值 25 ms/token、分别取达标的最低能耗配置，10/11 模型投机节省 18–69% 的每输出 token 板卡能耗。 | 统计已提交输出，草稿与拒绝计算仍进能耗。若基线达不到门槛，单列可行性，避免硬算节能率。<br>**额外条件** · 需要边界明确的功率遥测。对同一时间窗积分，分别除以提交量和合格提交量。重试成本保留在分子，另报空闲扣除策略。 |
| **采集器会不会制造被观察的停顿？**<br>[ProfInfer](#如何低扰动关联请求主机和设备事件) · [StriaTrace](#如何低扰动关联请求主机和设备事件) | ProfInfer 的 BCC 配置让 decode 慢 1.63–3.67%，只收 token/graph 约 0.1%。StriaTrace 在 8×H20-3e 上仅采 host 时 median 与 p99 TPOT 扰动均低于 1%。 | 同一到达流轮换关闭、host、设备三档。若改进与扰动同量级，需独立无采集复测。<br>**本版观测** · 用相同预热和请求序列，交错运行无采集与 CPU、NPU 联合采集。若采集使图路径变化，该轮只用于定位，另报扰动。 |
| **模拟器的平均误差能否支撑扩容？**<br>[Vidur](#模拟器能否重现排队缓存和动态吞吐) · [LLMServingSim 2.0](#模拟器能否重现排队缓存和动态吞吐) | Vidur 静态 P95 最大误差 3.33% 排除排队，动态测在容量 85%。LLMServingSim 2.0 在 A6000/H100 的时序吞吐平均误差为 5.14/3.29%。 | 分别验峰值位置、排队拐点和策略排序。平均误差小仍可能选错刚好跨过 SLO 的配置。<br>**额外条件** · 需要可输入相同到达轨迹的模拟器。固定一个排队拐点附近的留出负载，比较预测与实测是否选中相同最小资源配置。 |
| **缓存压缩和缓存复用如何分别验真？**<br>[The Pitfalls](#缓存改变后怎样验证决策保持一致) · [When KV Cache Reuse Fails in Multi-Agent Systems](#缓存改变后怎样验证决策保持一致) | The Pitfalls 对相同淘汰条件重算压缩评分。When KV Cache Reuse Fails 的渐进细化消融中，不打乱候选时 JCR 100%→28.76%，任务准确率只从 45.09% 到 43.79%。 | 前者查比较是否公平，后者查决策是否稳定。用同一输入全重算作配对参考，保留逐例决策变化。<br>**本版观测** · 先用未压缩的全重算和合法前缀复用核对下一步输出与任务决策。若另有压缩路径，加入只压缩和同时开启两组，检查交互项。 |
| **生成 kernel 的正确率就是可替换率吗？**<br>[KernelBench](#通过正确性后还有多少内核真正快于强基线) · [KernelBench-Verified](#通过正确性后还有多少内核真正快于强基线) | KernelBench 中 DeepSeek-R1 在 L40S 单次生成对 Eager，三级 fast₁ 为 12/36/2%。Verified 中 GPT-5.5 在 H200 每题试五次：247 道有效题里 4 题未通过、112 题正确但不快、131 题正确且快于 TF32 基线。 | Fast@1 的 1 指严格超过 1×，不是只试一次。两套实验的设备、模型和预算都变了，不能直接排名。<br>**额外条件** · 固定题单、参考实现和容差，报告剔除项及原因。对过线题继续检查是否实际替换、是否缩短端到端时间。 |

### 问题速查

括号为论文数。每篇只在一个小问题下完整收录，跨问题对照沿用同一条目。

- **Serving Benchmarks & Workloads** · [回放是否保留突发、会话和缓存身份？](#回放是否保留突发会话和缓存身份)（8） · [哪项延迟真正预示 SLO 或任务失败？](#哪项延迟真正预示-slo-或任务失败)（6） · [设备时间、等待占用和任务成本怎样分摊？](#设备时间等待占用和任务成本怎样分摊)（7） · [系统优化 agent 的成绩能否在新流量上复现？](#系统优化-agent-的成绩能否在新流量上复现)（6）
- **Performance & Efficiency Studies** · [供给、调度和并行通信分别限制多少容量？](#供给调度和并行通信分别限制多少容量)（7） · [压缩、分片和访存如何改变实际瓶颈？](#压缩分片和访存如何改变实际瓶颈)（5） · [投机接受率何时无法预测速度？](#投机接受率何时无法预测速度)（5） · [如何界定采样窗口与设备能耗边界？](#如何界定采样窗口与设备能耗边界)（4） · [如何把能量分摊到有效输出和任务？](#如何把能量分摊到有效输出和任务)（5） · [端侧与异构设备的标称算力能兑现多少？](#端侧与异构设备的标称算力能兑现多少)（5）
- **Profiling & Diagnosis** · [怎样隔离冷启动、硬件与软件栈差异？](#怎样隔离冷启动硬件与软件栈差异)（3） · [如何低扰动关联请求、主机和设备事件？](#如何低扰动关联请求主机和设备事件)（4） · [怎样追踪跨工具调用的完整等待？](#怎样追踪跨工具调用的完整等待)（1）
- **Models & Simulators** · [设备与算子模型怎样预测执行时间？](#设备与算子模型怎样预测执行时间)（4） · [模拟器能否重现排队、缓存和动态吞吐？](#模拟器能否重现排队缓存和动态吞吐)（5） · [如何预测拓扑、分离或卸载的收益边界？](#如何预测拓扑分离或卸载的收益边界)（8） · [怎样给不确定负载下的容量和排队设界？](#怎样给不确定负载下的容量和排队设界)（3）
- **Correctness & Reliability** · [缓存改变后怎样验证决策保持一致？](#缓存改变后怎样验证决策保持一致)（4） · [如何定位数值漂移并检验批不变性？](#如何定位数值漂移并检验批不变性)（6） · [运行时异常与恢复怎样做回归验证？](#运行时异常与恢复怎样做回归验证)（5）
- **Kernel Benchmarks** · [通过正确性后还有多少内核真正快于强基线？](#通过正确性后还有多少内核真正快于强基线)（5） · [新 ISA、DSL 和端侧后端如何检验泛化？](#新-isadsl-和端侧后端如何检验泛化)（4） · [通信怎样在同一拓扑同时验收正确性与性能？](#通信怎样在同一拓扑同时验收正确性与性能)（1）

<a name="papers-100"></a>

<a name="papers-105"></a>

<a name="papers-106"></a>

## Papers (111)

<a name="serving-benchmarks--workloads-23"></a>

### Serving Benchmarks & Workloads (27)

把 benchmark 先按它想复现的生产现象区分，再核对到达、输出、设备与应用信号是否匹配。

#### 真实流量到达、会话依赖与 cache 身份

##### 回放是否保留突发、会话和缓存身份？

**同题辨析** · BurstGPT 保留真实请求到达，ServeGen 构造工作负载，TraceLab 还暴露工具与人等待，AgentReplay 进一步固定逐轮 token 身份。统计长度直方图之外，至少复查并发峰值、复用时间和依赖顺序。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [AgentReplay: Token-Wise Trace Replay Is Essential for Fair Serving System Performance Benchmarking](https://arxiv.org/abs/2609.32283v1) | [ICLR 2027 · Accept](https://openreview.net/forum?id=dAMG7n2cPR&noteId=k864gpugYi) | **[problem]** 同一 agent 任务只要生成内容稍有差异，后续工具调用和输入规模就可能分叉。<br>**[gap]** 贪心解码仍会漂移，只锁长度又会改写前缀命中和 MoE 专家分布。<br>**[approach]** 保留正常自回归计算，强制提交记录的 token，按依赖触发后续请求，可选固定工具耗时及专家选择，调度和组批仍由被测系统决定。<br>**[evidence]** [§4.1 图 3](https://arxiv.org/pdf/2609.32283v1#page=6) vLLM、Qwen3.6-35B-A3B，每条件 50 次，贪心执行换成 token 与工具回放后，SymPy 的累计模型加工具时间变异系数由 114.93% 降至 1.30%。<br>**[takeaway]** 固定轨迹用于定位系统差异，再用自然生成验证任务结果。若研究路由本身，应单列固定专家和自由路由两组。 |
| 2025 | [BurstGPT: A Real-World Workload Dataset to Optimize LLM Serving Systems](https://doi.org/10.1145/3711896.3737413) | KDD 2025 | **[problem]** 平均 RPS 相同的两条流量，在突发程度和输出长度分布不同的情况下会给服务带来不同排队与失败模式。<br>**[gap]** 平稳随机或只合成长度的输入无法解释 production burst。<br>**[approach]** 记录提交时刻、输入/输出 token 数与失败；时间缩放保留到达间隔的相对形状，基准按长度从外部文本池选 prompt、由模型决定输出长度，不回放用户原文或逐条原输出。<br>**[evidence]** [作者全文](https://arxiv.org/html/2401.17644) Fig. 13 在单 A800/vLLM 上用首 2,000 请求把 BurstGPT 与 MAF2 对齐到 0.326 RPS，比较延迟、吞吐、KV 用量和失败。<br>**[takeaway]** [发布字段](https://github.com/HPMLL/BurstGPT#schema)区分会话 ID（只在对话模式提供）和完整响应耗时（不是 TTFT）；同一会话不是共享前缀哈希，剔除失败的版本也不能重估原始失败率。 |
| 2026 | [ServeGen: Workload Characterization and Generation of Large Language Model Serving in Production](https://www.usenix.org/conference/nsdi26/presentation/xiang-servegen) | NSDI 2026 | **[problem]** 只匹配总体 RPS 与长短分布的 synthetic trace 仍可能错估动态到达下的 SLO 和 P/D 配额。<br>**[gap]** 独立抽样抹平客户端的长尾、burst 和会话共享历史，聚合直方图一样不意味着请求编排一样。<br>**[approach]** 按 client 拟合到达过程并合成时间戳，按会话构造共享历史，再合并各 client；这种 workload 保留目标统计规律，不是同一批生产请求的时间戳回放。<br>**[evidence]** [NSDI 全文](https://www.usenix.org/system/files/nsdi26-xiang-servegen.pdf) 图 21：4 节点共 32×H20、SGLang TP4/Qwen2.5-72B，在基础 SLO（TTFT 8 s、TBT 60 ms）和单独收紧 TBT 两种情形，ServeGen 均选 2P6D，NAIVE 在相同总体速率下却不把它排首位。<br>**[takeaway]** 选择 P/D 比例要对动态供给建模；单一合成到达过程只能作为控制，不是 SLO 容量签字。 |
| 2026 | [TraceLab: Characterizing Coding Agent Workloads for LLM Serving](https://arxiv.org/abs/2606.30560) | arXiv 2026 (preprint) | **[problem]** 开发者真实 coding session 跨反复工具调用、人类等待和 KV 重用，不能当独立 ChatCompletion 请求。<br>**[gap]** 小型单轮 benchmark 或只有 API length 的 trace 不能描述 session 的 idle、context compaction 和工具比例。<br>**[approach]** 按会话记录模型、工具与人等候；prefix 取服务商报告的缓存读取量，Claude 的 append 含新建缓存的输入，Codex 则用总输入减 cached input，不用相邻两轮的文本长度猜命中。<br>**[evidence]** [全文](https://arxiv.org/html/2606.30560) 约 4,300 个会话（35 万 LLM 步、43 万工具调用）；表 7 的正值人等候中位 1.4 分钟，单次观测 LLM span 中位 5.7 秒；图 11 在这批日志中观察到间隔超过一小时后几乎都未命中，并不是服务商公开的 TTL 保证。<br>**[takeaway]** Fig. 12 的 85.4%→98.6% 是 1 分钟→1 小时全中/全失阈值模型，悬停/活跃 KV 容量比约 0.74→5.07；这不是生产 TTL 或设备容量实测。用会话边和真实等待验收；这些计数既不是可跨请求匹配的 prefix ID，也不是本机 KV 就绪证据，LLM span 还包含 TTFT 和日志开销。 |
| 2026 | [Validation-driven Deployment of LLM Inference Platforms for Agentic Workloads](https://arxiv.org/abs/2611.25905) | arXiv 2026 (preprint) | **[problem]** 用公开/合成请求负载给 Agent 生产部署定规模时，会丢掉真实会话的请求依赖、模型输出及路由分布。<br>**[gap]** 长度或开放环 trace 可以先 bring-up，却不保证抓到 live workflow 的后续请求和 KV 行为。<br>**[approach]** replay 用历史 assistant 输出与后续输入的匹配推断依赖，缺匹配时用最近的不重叠 span；后继等前驱完成并经过原间隙，替换为本轮模型输出，但重用记录的工具结果而不执行外部工具。<br>**[evidence]** [全文](https://arxiv.org/html/2611.25905) Table 5 的四个大型 MoE bring-up 中，目标场景捕获负载的最优并发约为公开 trace 的 0.5×，吞吐约 60%。<br>**[takeaway]** 这比固定到达压测更能反映回复变慢如何拖延下一轮，却不是 live 任务成功率；仅凭时间邻近推断的边也不等于已证实的因果。 |
| 2025 | [KVCache Cache in the Wild: Characterizing and Optimizing KVCache Cache at a Large Cloud Provider](https://www.usenix.org/conference/atc25/presentation/wang-jiahao) | USENIX ATC 2025 | **[problem]** 线上 KV 块的复用冷暖、时间与请求类型相关，若用统一 TTL 或匿名 IID 请求会错估机会。<br>**[gap]** 单看跨轮会话或全局平均值漏掉跨独立请求复用和不同群体的复用时间差。<br>**[approach]** 以每 4 个连续 token 的带盐哈希匿名化输入和输出，在各自 trace 内重建共同前缀和复用间隔，按条件复用概率做 eviction；每份 trace 用自己的盐。<br>**[evidence]** [作者全文](https://arxiv.org/html/2506.02634) Fig. 12：Trace A 的 80% 复用时间落在 10 分钟内，Trace B 同分位在 10 秒内。<br>**[takeaway]** 已有同一前缀只说明有复用机会，加载时是否命中还取决于容量、驱逐与放置；不能跨 trace 比较盐化 ID，也不能从复用分位直接设全局 TTL。 |
| 2026 | [Model-as-a-Service in the Wild: Characterizing Production LLM Inference Clusters at Scale](https://github.com/alibaba/clusterdata/blob/master/cluster-trace-v2026-maas/README.md) | [ACM SIGOPS ATC 2026](https://doi.org/10.1145/3828523.3857044) | **[problem]** 生产 MaaS 同时放 online 和 offline 作业、不同模型变种与大量异构卡，单一开源 API trace 看不到底层部署压力。<br>**[gap]** 按模型调用数平均会遗漏作业生命周期、模型变种和 GPU-hours 不成比例。<br>**[approach]** 对阿里云跨模型、实例、GPU 类型的集群级 trace 进行分层统计，并发布重现脚本。<br>**[evidence]** [作者全文](https://www.lingyunyang.com/assets/files/xmaas-atc26.pdf) 表 2 的 online/offline 分别为 1.7M/132.6M 实例与 148.0M/217.9M 已分配 GPU-hours；图 16 又以 GPU Time 加权比较实例利用率，不能把实例数、已分配小时或 SM busy 当同一分母。<br>**[takeaway]** 这组 trace 可指导分层容量分析，不能当成含原 prompt 和逐请求 latency 的通用回放文件。 |
| 2024 | [The Importance of Workload Choice in Evaluating LLM Inference Systems](https://doi.org/10.1145/3642970.3655823) | EuroMLSys workshop 2024 | [full-text pending] [作者投影片，第 5 页](https://www.cl.cam.ac.uk/research/srg/netos/euromlsys2024/slides/S2_3__03.pdf#page=5)把 A100 40GB 的 Poisson 到达与离线 1,000 请求吞吐分开；[图 2 notebook](https://github.com/muse-research-lab/llm-inference-workload-eval/blob/fde15515a58f947d7e886d7f21b4066c2a2322be/analysis.ipynb#L273-L295) 的在线指标取每请求 `(finish−arrival)/output_tokens` 的 p95，再按 [187.5 ms/token 门槛扫描到达率](https://github.com/muse-research-lab/llm-inference-workload-eval/blob/fde15515a58f947d7e886d7f21b4066c2a2322be/analysis.ipynb#L518-L535)。这个分子含首字前等待，不等于 TPOT 或 TTFT/ITL 联合达标。<br>**待核问题** 全文仍待核；固定输出长度并改用逐请求 TTFT/ITL 联合门槛后，在线与离线排序是否翻转？ |

#### 哪些指标能预测实际 SLO 或任务质量

##### 哪项延迟真正预示 SLO 或任务失败？

**同题辨析** · 推理任务需区分可见首字与隐藏思考，Agent 取决于关键分支，VLA 还受观测陈旧影响。先选用户可感知的终点，再决定记录哪些中间延迟。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2025 | [On Evaluating Performance of LLM Inference Serving Systems](https://arxiv.org/abs/2507.09019) | arXiv 2025 (preprint) | **[problem]** 同一 spec decode 配置可能改善中位 TPOT 但恶化尾部和首 token，单个速度数字容易选错策略。<br>**[gap]** 均匀摊销一轮产生的多个 token、只报某个百分位或对比不同 workload 都可能掩盖可见停顿。<br>**[approach]** 明确 queue/prefill/decode 边界，用到达时间、匹配负载和 token deadline 对照吞吐与尾部。<br>**[evidence]** [全文](https://arxiv.org/html/2507.09019) Fig. 3：ShareGPT4、0.25 QPS、Llama-3 70B、4×H100 时 spec decode 的请求内平均解码时间（Td/Nd）的中位数约为 AR 的 1/1.3，p99 却为 1.16 倍，TTFT 也上升。<br>**[takeaway]** 判断是否接受 spec 应看目标 SLO 的整条分布和 streaming gap，不看 accepted length 或中位数一个值。 |
| 2026 | [Reasoning Language Model Inference Serving Unveiled: An Empirical Study](https://iclr.cc/virtual/2026/poster/10011393) | ICLR 2026 | **[problem]** 长推理输出以及稀疏可见 token 改变了 reasoning 模型的服务瓶颈，沿用普通 AR 基线可能选错资源配比。<br>**[gap]** 只给 prefill 固定一半卡的 PD 方案在 decode 主导时可能留下一张闲卡，还要付 KV 传输。<br>**[approach]** 在不同规模、数据集和推理预算下记录可见首 token、输出规模、质量与系统吞吐，对比 1P1D 和单池。<br>**[evidence]** [作者全文](https://arxiv.org/html/2510.18672) 表 1：两张 RTX 4090 的 7B/GSM8K，集中部署→1P1D 为 713.3→516.9 tok/s，首个可见 token 也更晚，准确率报告值都是 82；这里假定 reasoning token 对用户不可见。<br>**[takeaway]** 这个反例约束固定 1P1D，不否定其他不对称分配或不同负载下的 PD。 |
| 2026 | [A Controlled Experimental Evaluation of Configuration and Cache Architecture in LLM Serving Engines](https://arxiv.org/abs/2611.05991) | arXiv 2026 (Nov 4 preprint) | **[problem]** 两个引擎跑同一 Agent DAG，首包延迟差距有多少来自分块预填充？<br>**[gap]** 调度策略、缓存和内存预算口径同时不同，接近饱和时排队还会放大差距。<br>**[approach]** 只调整 vLLM 0.6.3，启用分块并设每轮预算 2,048 token；SGLang 0.4.1 的分块大小保持 2,048 作对照。<br>**[evidence]** [表 5](https://arxiv.org/html/2611.05991#S6.T5) 单 L4、Llama-3.1-8B-Instruct、8,192 token、90% 共享前缀，3 个配对 seed 的 TTFT p50 比（vLLM/SGLang）几何均值 64.1→3.94；[逐轮数据](https://github.com/FaizanAnwar01/llm-serving-config-eval/blob/51bbdfe5ced489d4eaba04e7aceef0ca2e4bc1d0/data/processed/runs.csv#L80-L85)按 §4.5 复算，后者 95% 置信区间 0.42–36.58，p95 比为 6.43（1.83–22.55）。<br>**[takeaway]** 对齐后尾部仍有差异，中位数比的区间却跨 1；这组旧版本实验分不开队列排序、注意力后端和缓存本身的影响。 |
| 2025 | [Towards Efficient Large Multimodal Model Serving](https://arxiv.org/abs/2502.00937) | arXiv 2025 (preprint) | **[problem]** 真实多模态负载的图像条数、分辨率和文本长度分别决定编码、prefill、decode 时间，同一配置难承受阶段不平衡。<br>**[gap]** 只按文本 token 定额或只做 PD disaggregation，可能漏掉图像编码和 cross-attention 的热点。<br>**[approach]** 把生产图像与文本 trace 和模型分段 profiling 对起来，测试按 modality 与 stage 解耦的 ModServe。<br>**[evidence]** [作者全文](https://arxiv.org/html/2502.00937) 图 19：在 InternVL-26B 上，ModServe 相对只拆 prefill/decode 的方案把平均和 P90 TTFT 分别最多改善 2.8× 和 3.2×；比较的是多模态编码与语言阶段的进一步拆分，不是解码 TPOT。<br>**[takeaway]** 对多模态服务要先仿照真实请求组合；不把阶段延迟收益当所有模型的请求 goodput。 |
| 2026 | [VLALagBench: Understanding When and Why VLA Inference Latency Matters](https://arxiv.org/abs/2611.03103) | arXiv 2026 | **[problem]** 机器人执行时 inference 变慢不只减少 action rate：过时观测和停止等待会以不同方式破坏任务。<br>**[gap]** 用推理 Hz 或设备 p99 latency 单独排名，不能保证真实任务或 replay 中的动作成功。<br>**[approach]** 控制人为 latency，按观测陈旧和 pause 两项拟合任务成功曲线，并用未见延迟留出验证。<br>**[evidence]** [全文](https://arxiv.org/html/2611.03103) 表 4 用 0/100/200 ms 校准，在未见的 50/150/250 ms 上预测成功率；π0.5/MolmoAct2 的 RMS 误差为 5.7/7.8 个百分点，前两点是区间内插值，只有 250 ms 超出校准范围。<br>**[takeaway]** 这是任务依赖的延迟容忍度模型，不可用一个固定 Hz 作为通用 VLA 门槛。 |
| 2026 | [Characterizing Vision-Language-Action Models across XPUs: Constraints and Acceleration for On-Robot Deployment](https://proceedings.mlr.press/v306/zhou26e.html) | ICML 2026 | **[problem]** VLA 上机器人后，视觉语言 backbone 与动作 diffusion expert 各有时延、算力和部署约束。<br>**[gap]** 单一 XPU 的 kernel 或模型时延不反映闭环任务成功率，也不能保证优化在移动硬件上可用。<br>**[approach]** 跨 XPU 剖析两个模块，并分别检验 compilation、DP-Cache 与异步并行的延迟/质量权衡。<br>**[evidence]** [ICML 正文](https://proceedings.mlr.press/v306/zhou26e.html) 表 5：π0.5-droid 的实体 Franka 桌面整理（50 次试验），DP-Cache（S=4）使时延从 95 到 74 ms，成功率却从 76% 到 70%；1.28× 指推理速度，不是任务完成率。<br>**[takeaway]** 算子提速需要与真实动作成功率配对，模拟和实机是不同证据。 |

#### 设备和端到端流程的容量成本

##### 设备时间、等待占用和任务成本怎样分摊？

**同题辨析** · Held While Waiting 分离 CPU 忙时和墙钟，AgentSysBench 拆工作流，设备基准测长度与 batch。按整任务占用资源时间归一，保留工具空闲成本。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [Held While Waiting: What LLM Agent Sessions Reserve on Serverless and Agent Runtimes](https://arxiv.org/abs/2611.26480) | arXiv 2026 (preprint) | **[problem]** Agent 等模型输出时，整个隔离实例仍可能保留，活动 CPU 时间与占用容器数脱钩。<br>**[gap]** 仅报 token TPS 或容器 CPU 平均利用率无法解释为什么环境数随会话存活增长。<br>**[approach]** 把进程 CPU 时间与墙钟时间分别计量，在 AgentCore/Lambda 上测运行时开销，再用会话 trace 模拟一会话一环境、及时关闭及共享环境的容量。<br>**[evidence]** [全文](https://arxiv.org/html/2611.26480) Fig. 3：1,000 并发会话模拟中，及时关闭的一会话一环境为 1,008 个实例，64 会话/环境假设下降至 17 个。<br>**[takeaway]** 这里计的是占着没释放的环境，不是忙核数、推理 GPU 或云账单；64 路共享是容量假设，不是已解决租户隔离的实机部署。 |
| 2026 | [From LLM Inference to Agentic Workloads: Characterization and Implications for Serving Systems](https://arxiv.org/abs/2608.15127) | arXiv 2026 (preprint; AgentSysBench) | **[problem]** Agent 请求把推理嵌进模型、工具、网络、规划和序列化的依赖链，模型单步加速未必是最好的系统动作。<br>**[gap]** 只测 LLM tok/s 无法说明组件互相等待和跨节点传输量。<br>**[approach]** 构建十类 AgentSysBench 应用，拆分单会话阶段并对 RAG 部署的组件共置做干预。<br>**[evidence]** [全文](https://arxiv.org/html/2608.15127) Fig. 25(b)：与组件独立部署相比，RAG 的 vector DB/embedding 共置在低/高负载下平均 latency 分别下降 2.8×/4.5×，独立配置测得通信占 67.5%。<br>**[takeaway]** 这是特定编排/拓扑的 workflow 改善，不是模型核加速。 |
| 2024 | [LLM-Inference-Bench: Inference Benchmarking of Large Language Models on AI Accelerators](https://ieeexplore.ieee.org/document/10820566) | SC24-W workshop 2024 | **[problem]** 不同 AI 加速器常需不同 runtime 和并行配置，单一硬件 TOPS 不解释模型推理的速度和容量。<br>**[gap]** 输入/输出长度和 batch 一变，内存、算术及集体通信的主导关系都可能改变。<br>**[approach]** 用统一采样矩阵跨加速器观测长度、batch 和模型规模，再对照硬件特征。<br>**[evidence]** [作者全文](https://arxiv.org/html/2411.00136) 图 18–19 把 8×SN40L（BF16、TP8）和 4×H100/A100（FP16）放在同一吞吐图，batch 1 扫输入/输出长度；卡数、精度与软件栈不同，数字对应整套系统。<br>**[takeaway]** 这是 SC workshop 的系统横向基线，适合复查约束，不是同卡同软件的器件排名。 |
| 2026 | [Architecture-Aware LLM Inference Optimization on AMD Instinct GPUs: A Comprehensive Benchmark and Deployment Study](https://arxiv.org/abs/2603.10031) | arXiv 2026 (preprint) | **[problem]** 同一 MI325X 部署方式在 dense、MLA、MoE 和带图像输入的模型上会落入不同瓶颈。<br>**[gap]** 把文本和图像 token 直接加总排名，或只报单一并发点，会遮住吞吐平台期和尾延迟。<br>**[approach]** 对目标架构测量 backend、KV 与 block 配置，分别扫文本和视觉工作负载的 saturation 曲线。<br>**[evidence]** [全文](https://arxiv.org/html/2603.10031) Table 22：文本 500 输入/100 输出，Llama-3.1-405B 由并发 500 扩至 1,000，15,944→15,319 tok/s 且 p99 11.78→12.28 s。<br>**[takeaway]** 论文的成功指标是 HTTP 200 加合法响应结构，满载仍成功不能证明质量或 SLO；应并列实发 token/s、P99 时延和请求成功定义。 |
| 2026 | [The Cost of Dynamic Reasoning: Demystifying AI Agents and Test-Time Scaling from an AI Infrastructure Perspective](https://2026.hpca-conf.org/details/hpca-2026-main-conference/17/The-Cost-of-Dynamic-Reasoning-Demystifying-AI-Agents-and-Test-Time-Scaling-from-an-A) | HPCA 2026 | **[problem]** 动态推理加入多轮搜索或工具执行后，一次用户任务可包含数十次 LLM 调用，资源与尾延迟随算法变动。<br>**[gap]** ShareGPT 的单调用分布不能解释 agents 的总时长、能耗和效果。<br>**[approach]** 用多种 agent/test-time scaling 策略测调用分布、KV 机会、系统开销及准确率。<br>**[evidence]** [作者全文](https://arxiv.org/html/2506.04301) Table III 的 8B/HotpotQA 对照中，LATS 80 次调用、380.90 s 和 22.76 Wh/query，而 ShareGPT 对照为 4.23 s 和 0.32 Wh/query；不是匹配任务的加速对照。<br>**[takeaway]** 基础设施应按完整任务的质量—成本预算规划，不用单模型 TPS 或跨任务倍数定容量。 |
| 2026 | [Benchmarking and Characterization of Large Language Model Inference on Apple Silicon](https://doi.org/10.1145/3771563) | PACM/POMACS 2025 (SIGMETRICS 2026) | **[problem]** Apple Silicon 的统一内存能容纳大权重，但更小的量化文件是否就会降低每 token 时延？<br>**[gap]** 只比标称位宽或峰值带宽，会混淆驻留能力、反量化开销和实际 Metal kernel。<br>**[approach]** 作者固定 llama.cpp（`d6d2c2ab`），分别计 prefill/decode，用 Apple Instruments 与 Xcode 读 GPU 利用率、缓存与带宽。<br>**[evidence]** [作者预印本《Profiling …: A Quantization Perspective》，图 3、§4.2](https://arxiv.org/pdf/2508.08531v1)：M2 Ultra、Llama 70B、2048 上下文/4096 输出，Q2_K 文件是 IQ1_M（15.59 GB）的 1.58 倍，IQ1_M 的逐 token decode 时延反是 Q2_K 的 1.36 倍。<br>**[takeaway]** 先分开能否全驻留、相同 prompt 下 prefill 和 decode 的实测时间；这个 Metal/量化格式反例不等于所有低位推理变慢。 |
| 2026 | [Characterizing Cloud-Native LLM Inference at ByteDance and Exposing Optimization Challenges and Opportunities for Future AI Accelerators](https://doi.org/10.1109/HPCA68181.2026.11408526) | HPCA 2026 (Industry Track) | [full-text pending] [HPCA Industry Track](https://2026.hpca-conf.org/track/hpca-2026-industry-track)及 [IEEE 记录](https://ieeexplore.ieee.org/document/11408526/)确认 ByteDance 生产推理与多粒度表征；未取得完整实验正文，不外推硬件选型结论。<br>**待核问题** 生产轨迹的模型组合与负载窗口是什么？多粒度测量如何将算子利用率归因到整机瓶颈？ |

#### 怎样验证 agent 的 serving 优化

##### 系统优化 agent 的成绩能否在新流量上复现？

**同题辨析** · RSIBench-Infra 检查交付后的引擎，Infrathon 在相同 GPU 小时下改变连续搜索时长，SWE-Serve 则检验跨模块功能是否可重复交付。与 ServerBench、InferenceBench 比较时先固定验收端。核对是否允许改配置、是否重验正确性、是否复用开发流量。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [SWE-Serve: Benchmarking Agentic Engineering For Production Inference Serving](https://arxiv.org/abs/2609.26777v1) | [ICLR 2027 · Accept](https://openreview.net/forum?id=Q5X79cYBFQ&noteId=dBF3B3zG6N) | **[problem]** 在推理仓接入新特性时，模型、运行时和 API 往往要一起修改。<br>**[gap]** 单核速度和已有服务的吞吐无法检验跨文件功能是否正确，也容易漏掉旧行为退化。<br>**[approach]** 从 SGLang 变更构造 53 题，用空补丁和参考补丁校验隐藏测试，按题加入服务端回归或性能门槛。<br>**[evidence]** [表 2–3](https://arxiv.org/pdf/2609.26777v1#page=7) CPU 或单 H100、mini-SWE-agent，Claude Opus 5 与 GPT-5.6 Sol 平均 pass@1 都为 75%，三次全部通过的任务比例分别为 70% 与 68%。<br>**[takeaway]** 看任务能否稳定交付时要保留三次全过率。通过测试仍需核对接口兼容性，不能据此推断线上吞吐。 |
| 2026 | [Infrathon: Benchmarking Language Agents for Real-World, Long-Horizon AI Infra Optimization](https://arxiv.org/abs/2611.11995v2) | arXiv 2026 (preprint) | **[problem]** 同样的 GPU 小时数，连续调一个系统和独立重启多次可能得出相反的模型排序。<br>**[gap]** 只看最后提交或单核得分，会漏掉跨模块集成所需的连续试错时间。<br>**[approach]** [25 项任务](https://github.com/InfrathonX/Infrathon/tree/d5594fa2b261592c3fa5ce3878d084495c5d608b)区分从头实现与改造基线，独立评测端记录私有测试的历史最佳分数。<br>**[evidence]** [图 8 与附录 C](https://arxiv.org/pdf/2611.11995v2#page=10) 两个模型、六项训练和推理任务等 GPU 时长，四次短跑取最佳相对一次长跑的分数比几何均值，算子为 102.6%，模块为 96.9%，系统为 77.3%。<br>**[takeaway]** 算子长跑为 12 小时，其余为 24 小时。这组消融只覆盖六题，复测时应同时保存最早通过正确性的时间和后续增益。 |
| 2026 | [RSIBench-Infra: Can Agents Optimize Training and Inference Infrastructure at Production Scale?](https://arxiv.org/abs/2611.24395v2) | arXiv 2026 (Nov preprint) | **[problem]** Agent 调优实验常只看玩具系统，难判断能否在真实算力栈交付正确的优化。<br>**[gap]** 微基准或自动评分不覆盖镜像集成、训练/推理质量约束与独立验收。<br>**[approach]** ByteDance Seed 与清华 AIR 等团队固定负载、精度与可运行基线，独立验收候选交付物，另公布[任务及评分](https://rsibench-infra.github.io/)。<br>**[evidence]** [v2 §3.4、表 2](https://arxiv.org/pdf/2611.24395v2#page=7) 16 项推理与 4 项训练，八小时预算内通过验收且严格超过 1.10× 的任务，GPT-6 Astra + Codex 为 16/20，Claude Opus 5.5 + Claude Code 为 8/10。<br>**[takeaway]** 两者覆盖不同；[公开 Lite 版](https://github.com/GenSI-THUAIR/RSIBench-Infra/tree/bb77cf14c9b1e122db8c28256936fdf8ba0f7d2f)只有 5 个单 H200 任务，重跑时按同一子集比较。 |
| 2026 | [ServerBench: How can your coding agents design specialized LLM serving systems?](https://arxiv.org/abs/2611.06841) | arXiv 2026 (Nov 4 preprint) | **[problem]** 给 coding agent 一台机器调优 serving 时，提高并发会增加产出价值，却也可能把更多会话推过 SLO。<br>**[gap]** 只追峰值 tok/s、只定静态并发或只看提交代码，会错过容量与负载的耦合。<br>**[approach]** 用重建文本保留多轮会话的输入长度、共享前缀、并行子分支与轮间等待，后继收到前驱响应才发出；按时延达标的服务价值/GPU 成本评分，与完成多少 token 不同。<br>**[evidence]** [全文 §11.1、表 5](https://arxiv.org/html/2611.06841v1#S11.SS1) 的两个新共同 seed、2×L40、Qwen3.5-9B、16 会话、1800 秒，两版均通过正确性检查，v1→v6 的合格价值分别升 1.35×、1.15×；开发时 20 会话虽有更高毛价值，却仅 64% 合格。<br>**[takeaway]** 要分辨是服务策略还是回放窗口改变结论：固定实现、并发与会话后，300 秒窗口的分数仍可比 1800 秒高，应用足够长的共同 seed 复核。 |
| 2026 | [InferenceBench: A Benchmark for Open-Ended LLM Inference Optimization by AI Agents](https://arxiv.org/abs/2607.20468) | arXiv 2026 | **[problem]** Agent 在有限机器和时间中能查出许多优化点，但最终服务器可能只改少量参数或交付不稳定。<br>**[gap]** 仅相对 naive PyTorch 提速不足以说明 agent 优于调参，正确性和 holdout 也不能省。<br>**[approach]** 每个场景单独给 agent 一张 H100 和两小时，按三对开发与留出种子验收；每种搜索方法对每个引擎也分场景独立跑两小时。<br>**[evidence]** [全文](https://arxiv.org/html/2607.20468) 表 2 单 H100、2 小时限额，以 naive PyTorch 为分母，四场景几何均值为最强 agent 8.08×、默认 vLLM 4.05×、SMAC 调 vLLM 11.53×；同一表的请求吞吐场景却是默认 vLLM 48.69×、该 agent 33.93×。<br>**[takeaway]** 失败种子按 1× 而非剔除；不能把多个独立预算的最好成绩当作一次两小时内自动选引擎的结果。 |
| 2026 | [FleetRSI: Scaling Recursive Self-Improvement for LLM Serving via Agent-GPU Disaggregation](https://arxiv.org/abs/2612.16214v1) | arXiv 2026 (preprint; Dec 11 announcement) | **[problem]** 自动优化完整推理引擎时，长时间的 agent 决策与短时 GPU 实验绑在一起，候选合并和引擎冷启动又会卡住共享集群。<br>**[gap]** 专用卡让等待成为空转，普通裸卡池又不保留已加载权重，串行验证也跟不上并行试验的候选。<br>**[approach]** 将 GPU-free 探索与状态化租约拆开，兼容编辑复用驻留引擎；累积候选前缀并行验证，但按直接前驱逐个验收并取消失败后缀。<br>**[evidence]** [全文 §5.1–5.5](https://arxiv.org/html/2612.16214v1#S5)：64×H20、BF16 Qwen3.8-27B、64 并发固定 1536 入/192 出，128 agent 的系统用 22.3 分钟达到 285 tok/s/GPU，8 个静态 agent 的最快 worker 用 35.2 分钟；同资源的 FIFO 消融在一小时内通过 11 个 trunk 变更，投机前缀验证通过 21 个。<br>**[takeaway]** 等卡数的主对照未等 agent 数，55× 是 40 分钟内从 1 agent/8 卡扩到 128 agents/64 卡的验证次数比（3→165），不是 serving 加速；固定 greedy token 验收和短轨迹也不证明跨工作负载泛化或下一代优化器变强。 |

<a name="performance--efficiency-studies-28"></a>

### Performance & Efficiency Studies (31)

将收益归因到具体机制：改变供给、字节、候选预算，还是完成任务的成本。对照条件不一致不能相互外推。

#### 容量供给、调度与并行通信

##### 供给、调度和并行通信分别限制多少容量？

**同题辨析** · 并行扫描解释 TP、PP 与 DP 的分界，实机链路和完整步回放能揭示同步空洞。若 DP 慢，先数混入 prefill 的步数和补齐后的物理行，再决定是否查通信。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [Scaling Up Large Language Models Serving Systems for Semantic Job Search](https://proceedings.mlsys.org/paper_files/paper/2026/hash/0a4c7cdfc0a4eb1b13bb84a9b6220c37-Abstract-Conference.html) | MLSys 2026 | **[problem]** 招聘相关性模型的生产流量有早晚波峰，固定 ranking depth 要为峰值过度配卡。<br>**[gap]** 微基准的单次推理更快仍不能决定应给每个搜索请求评多少候选。<br>**[approach]** 将动态评分深度纳入 PID 控制，并结合 cache、推理 kernel 与流量整形维持质量和 SLA。<br>**[evidence]** [全文](https://proceedings.mlsys.org/paper_files/paper/2026/file/0a4c7cdfc0a4eb1b13bb84a9b6220c37-Paper-Conference.pdf) §5 的三种收益分开测：峰时少排候选（250→131 个）让每查询 GPU compute 降 48%；15 分钟缓存使在线 p99 降 4.4%；单 H100 流量整形则将每秒评分数由 1,600 提至 2,000。<br>**[takeaway]** 评分的是每次检索的候选，而非每个生成 token；未剪枝模型无法大规模上线，不能把最终在线产品收益视作与原模型的直接 A/B。 |
| 2026 | [Beyond the Buzz: A Pragmatic Take on Inference Disaggregation](https://proceedings.mlsys.org/paper_files/paper/2026/hash/d49cee5f3a79d97d719df255689d83d7-Abstract-Conference.html) | MLSys 2026 | **[problem]** P/D 分离的两个阶段速率需要匹配，固定资源配比碰到不同 SLO 和输入供给会空置或排队。<br>**[gap]** 挑一个弱静态配比作对照会夸大规划效果，KV 带宽与 GPU 使用效率也得进账。<br>**[approach]** 分别 profile prefill/decode，再用 SLA-aware Dynamo Planner 选并行度和 Ctx:Gen 比例。<br>**[evidence]** [MLSys 全文](https://proceedings.mlsys.org/paper_files/paper/2026/file/d49cee5f3a79d97d719df255689d83d7-Paper-Conference.pdf) Fig. 12：H200、R1-Distill-Llama-8B、3K/300、5–45 rps、FTL 200ms/TTL 10ms 下，相较最佳被测静态配置 goodput 和每 GPU goodput 均 2×。<br>**[takeaway]** 8× goodput 的基线是 3:1、双端 TP1，2× 的基线是 1:1、双端 TP1；均非对 colocated 的结果，生成偏重或延迟目标宽松时 colocated 反可占优。 |
| 2026 | [Characterizing Parallelism Strategies in LLM Inference: Fundamental Compute-Communication Trade-offs](https://arxiv.org/abs/2610.05305) | arXiv 2026 (preprint) | **[problem]** TP 将计算分摊到卡上，但 collective 的固定启动和 payload 随 batch、序列和并行度改变权重。<br>**[gap]** 用理论 NVLink 带宽估时会在小批系统性漏掉同步、barrier 与启动成本。<br>**[approach]** 用简化代价项解释执行，再通过 TP 扫描和 profile 区分启动、过渡和带宽主导区间。<br>**[evidence]** [全文](https://arxiv.org/pdf/2610.05305) 图 3–6 在 8×A100 SXM4 / Qwen2.5-32B 上扫 TP：decode 小消息的有效通信带宽最终约 150 GB/s，仅纸面 NVLink 带宽的 25%；高 TP 时 NCCL 可占近 40% TTFT，但矩阵计算节省仍可盖过它。<br>**[takeaway]** TP 取值应由阶段、形状和实测 topology 决定，不是卡越多越快。 |
| 2026 | [Benchmarking LLM Inference on Desktop-Scale NVIDIA Grace Blackwell Clusters](https://arxiv.org/abs/2611.20289) | arXiv 2026 (Nov preprint) | **[problem]** 统一内存桌面节点装得下大型模型，但跨主机通信会改变 TP 与 PP 的收益。<br>**[gap]** 数据中心普遍建议节点内 TP、跨节点 PP，不能直接应用于两台同构 GB10。<br>**[approach]** 直连 200 GbE 的两台 GX10 实测单节点、TP2 与 PP2；双副本由两倍单机结果推导，假设负载完美均衡且无路由开销，未实跑双副本。<br>**[evidence]** [全文](https://arxiv.org/html/2611.20289) §结论：13 个完整 checkpoint 中 TP2 相对单节点的中位峰值吞吐为 1.59×，无额外负载时的中位 ITL 为 0.58×；并发仅测到 64。<br>**[takeaway]** 若模型可单机容纳，C=64 时推算的双副本在 13 个完整 checkpoint 中有 11 个吞吐高于 TP2；这是估算上界，并非证实路由器在线能达到。 |
| 2026 | [Understanding Inference Scaling for LLMs: Bottlenecks, Trade-offs, and Performance Principles](https://doi.org/10.1109/ISCA66397.2026.00084) | ISCA 2026 (Industry Track) | **[problem]** 推理长输出把单请求的 KV 占用与尾延迟抬高，即使 replica 扩展使整机吞吐线性增长。<br>**[gap]** DP 扩出更多总显存但 replica 之间不共享页，吞吐平均值不能显示局部空闲或挤占。<br>**[approach]** 固定负载特征，分开测 DP、TP、PP 的吞吐、KV pressure、带宽与抢占。<br>**[evidence]** [全文](https://arxiv.org/html/2605.19775) §IV-D/Fig. 6：8B 的 DP 由 2→8 GPU，总吞吐约 4×，但各 replica 仍有带宽波动和 KV capacity contention。<br>**[takeaway]** DP 让不同请求同时跑，不能给一个长会话多分一页；要判定容量原因，应对齐各副本的 KV 占用、抢占与输出长度，而不是用聚合吞吐推断 ITL 或尾延迟。 |
| 2026 | [The GPU Needs an Operating System](https://arxiv.org/abs/2611.08720) | arXiv 2026 (Nov 5 preprint; systems position paper with prototype) | **[problem]** 单卡 decode 的 Tensor Core 活跃时间低不代表有等比例可出售的算力，后台任务会争 HBM、cache 和调度。<br>**[gap]** 看 kernel 活跃率或 synthetic 共跑不能代表 off-the-shelf 作业可加入而不伤 foreground。<br>**[approach]** 用 green context 在完整 K2 proxy step 上隔离 SM，比较 synthetic tile 与真实 FP8 GEMM 共跑。<br>**[evidence]** [全文](https://arxiv.org/pdf/2611.08720) 表 1 的 K2 单卡 proxy（61 层，B8/32K）：真实 FP8 GEMM 用后台单独运行速率作分母，得到 0.09 卡等价产出，前台 p50 慢 4.7%；提到 0.13 卡时已慢 9.9%，超出 6% 预算。<br>**[takeaway]** 当前证据是单卡 proxy；跨 rank 尾部与正式 GPU 调度机制仍未验证。 |
| 2026 | [Evaluating Parallelism Strategies in LLM Inference via Performance Modeling and Benchmarking](https://arxiv.org/abs/2612.17570) | arXiv 2026 (v1 preprint) | **[problem]** MoE 同时开 EP 时，注意力用 DP 还是 TP 更快会随设备规模翻转。<br>**[gap]** 只比较 collective 字节会漏掉一组混入 prefill 后其他组为图执行补齐的计算。<br>**[approach]** 从 KV 容量估算同时活跃请求数，区分受容量或需求限制的阶段，再用逐组件时间核对并行布局。<br>**[evidence]** Observation 6、Fig. 8：Alps GH200、vLLM 0.15.1、GPT-OSS-120B、prefill-heavy、并发上限 1024，DP 相对 TP 的专家分组 GEMM 耗时从 4 卡的 2.1× 收窄到 16 卡的 1.1×。<br>**[takeaway]** 1000 个请求能一批进场后补齐压力下降；持续补入新请求时要重看混合步占比，不能照抄 DP 胜出的卡数。 |

#### 压缩、划分与层次化访存

##### 压缩、分片和访存如何改变实际瓶颈？

**同题辨析** · 剪枝要看实际矩阵形状，MoE 要选等激活或等容量对照，分层缓存还要核对页缓存模式。先描述每个基线保持了什么，再解释差值。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2025 | [Rethinking Key-Value Cache Compression Techniques for Large Language Model Serving](https://proceedings.mlsys.org/paper_files/paper/2025/hash/26289c647c6828e862e271ca3c490486-Abstract-Conference.html) | MLSys 2025 | **[problem]** KV 压缩既能减字节、提高容量，又增加量化或剪枝开销，收益随 batch、阶段和 TP 变化。<br>**[gap]** 理论压缩率、单一核或对较弱推理后端的比较不能回答实际系统是否更快。<br>**[approach]** 在带 paged/fused attention 的推理后端，逐项比较压缩方法的 prefill、decode、质量和长度。<br>**[evidence]** [MLSys 全文](https://proceedings.mlsys.org/paper_files/paper/2025/file/26289c647c6828e862e271ca3c490486-Paper-Conference.pdf) Table 3：H2O decode 相对各自 FP16 基线在 TP1 为 1.34×，TP2 降至 0.69×；同表 TP1 prefill 仅 0.58×。<br>**[takeaway]** 即使同一阶段 tok/s 变高，完成请求也未必更快：表 4 只看 ShareGPT 中输出变长的子集，H2O-512 相对 FP16 平均长度 1.55×，不是全部请求。 |
| 2026 | [Beyond FLOPs: Benchmarking Real Inference Acceleration of LLM Pruning under a GEMM-Centric Taxonomy](https://arxiv.org/abs/2606.09080) | arXiv 2026 (preprint) | **[problem]** 剪枝减少名义 FLOPs 不一定让实际 GEMM 少做功，mask 可能不能映射到较小或原生稀疏的 tile。<br>**[gap]** 只以理论 sparsity、单一 phase 或可压缩参数比例排名，会混淆物理形状改变和动态选择。<br>**[approach]** 按 GEMM 的 M/N/K 与静态或动态选择重组 pruning 机制，用同环境测 prefill/decode、PPL 和任务精度。<br>**[evidence]** [全文](https://arxiv.org/pdf/2606.09080) 表 2 强制 50% dynamic NK，平均 prefill/decode 仅 1.05×/1.04×，平均任务准确率差 34.45%；同为 50% 的 static NK 对应 1.77×/1.70×、差 26.10%，不能只按名义 sparsity 排名。<br>**[takeaway]** 有意义的加速基线必须包含实际执行 shape、选择开销、质量和阶段，不能用理论 FLOPs 替代服务结果。 |
| 2026 | [Demystifying the Mixture of Experts Serving Tax](https://proceedings.mlsys.org/paper_files/paper/2026/hash/42a452cbafa9dd64e9ba4aa95cc1ef21-Abstract-Conference.html) | MLSys 2026 | **[problem]** MoE 的 active 参数少并不保证每步低成本，路由把 batch 拆细、增加搬运并可能触达大多数专家权重。<br>**[gap]** 仅和同 active 参数的 dense 模型作 FLOPs 对照，会漏掉专家权重放大、路由辅助核和通信。<br>**[approach]** 设两个不同的 dense 对照：DenseFA 匹配每 token 活跃 FLOPs，DensePA 匹配总参数量；再把 GroupGEMM、重排/路由与跨卡通信按 phase 分解，而不是把两种对照混成一个基线。<br>**[evidence]** [MLSys 全文](https://proceedings.mlsys.org/paper_files/paper/2026/file/42a452cbafa9dd64e9ba4aa95cc1ef21-Paper-Conference.pdf) H200 DeepGEMM 的 Fig. 4 对 Mixtral/Qwen 用均匀 token 测量：prefill MoE GEMM 吞吐受划分影响，decode 行为接近较大的 DensePA FFN。<br>**[takeaway]** Fig. 4 的均匀路由是隔离 GEMM 效率的对照：decode 若一轮几乎读遍所有专家，时间会靠近总参数相当的 DensePA，不是与活跃参数相当的 DenseFA；热点路由与跨卡 SLO 需另测。 |
| 2026 | [Understanding Bottlenecks for Efficiently Serving LLM Inference With KV Offloading](https://arxiv.org/abs/2601.19910) | arXiv 2026 (preprint) | **[problem]** 跨轮或文档问答中的历史 KV 很长而新增 prompt 很短，恢复历史的 PCIe 延迟可能大于省掉的 prefill。<br>**[gap]** 只用 prefix hit rate 或显存容量论证 offload，会漏掉以旧 token 长度为分母的链路负担。<br>**[approach]** 建立缓存与新增 token 比例的 roofline，用 model active FLOPs 与 KV/token bytes 估算临界点。<br>**[evidence]** [全文](https://arxiv.org/html/2601.19910) Fig. 3 的旧新比例中位：ShareGPT 100、NarrativeQA 5,000、FinQA 10,000；Table 2 的 B200/H100 临界差异来自模型化参数。<br>**[takeaway]** 这里的临界点回答“读 KV 何时比计算新增 prompt 更耗时”，不直接回答“复用是否比重算整个历史更慢”；后者要以同一请求的冷 prefill 为对照，再加入排队与重叠。 |
| 2026 | [Characterizing Predictability–Latency Trade-offs of KV-Cache SSD Offloading in LMCache for LLM Serving Systems](https://arxiv.org/abs/2610.21249) | arXiv 2026 (preprint; Oct 15) | **[problem]** 把历史 KV 写到 SSD 后，恢复受 OS 页缓存、文件粒度、存储方式和主机链路影响。<br>**[gap]** 只报 warm 平均值会把页缓存和真实 SSD read 混为一谈，GPU KV 页与磁盘 chunk 大小也可能不同。<br>**[approach]** 对照 LMCache 的 legacy 与 O_DIRECT 设置并拆解 warm cache retrieve 和 partial chunk 放大。<br>**[evidence]** [全文](https://arxiv.org/pdf/2610.21249) 表 II/图 3 的 100 次相同短请求：Set A 的 SSD 写入由 1.62 GB 降至 11.75 MB，但新栈的 99 次 warm 请求每次仍读 11.75 MB，均值 TTFT 由旧日志 27 ms 升至 93.1 ms；同时变更了去重与 I/O 路径。<br>**[takeaway]** 例子展示可预测性与绝对延迟可能相反，不独立归因于 O_DIRECT，也不代表所有 SSD。 |

#### 投机的吞吐、预算与实际接受

##### 投机接受率何时无法预测速度？

**同题辨析** · SPEED-Bench 给出同接受长度不同速度的例子，预算扫描显示负载会改变收益。Qwen4 单卡还揭示生成契约的影响；记录每轮有效提交、验证位置和轮时的联合分布。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [Scaling Up, Speeding Up: A Benchmark of Speculative Decoding for Efficient LLM Test-Time Scaling](https://openreview.net/forum?id=DjOmnwX4wJ) | ICLR 2026 | **[problem]** test-time scaling 既有长推理输出内部的重复，也可能有多轮或多候选之间的重合。<br>**[gap]** 只在单回答的普通推理测 spec，会错过跨轮复用和高温采样下的失配。<br>**[approach]** 在 multi-round thinking、best-of-N 等框架下比较树、模型和历史提案，并按温度报告。<br>**[evidence]** [全文](https://arxiv.org/pdf/2509.04474) 表 3 的贪心多轮 EAGLE-3，从 Qwen3-8B 换到 R1-Distill-Llama-8B，组均 MAT 4.38→2.35、组均加速 2.91×→1.93×；Qwen 的 3.04× 是单项，不是前一组平均。<br>**[takeaway]** 高接受率不是推理框架的性质，draft/target 对齐和是否跨轮重用都会改变排名。 |
| 2026 | [Speculative Decoding: Performance or Illusion?](https://proceedings.mlsys.org/paper_files/paper/2026/hash/554e056fe2b6d9fd27ffcd3367ae1267-Abstract-Conference.html) | MLSys 2026 | **[problem]** 投机解码把内存瓶颈的部分开销换成额外算术，随着并发增加会逼近验证瓶颈。<br>**[gap]** 单 batch、单数据集下的速度或平均接受长度不能表明高负载更快。<br>**[approach]** 对 reasoning 和非 reasoning 任务并排扫 batch、模型、proposal 方法，再将时间分到各阶段。<br>**[evidence]** [全文](https://arxiv.org/html/2601.11580) Fig. 1：Llama3.1-8B/GSM8K 中 EAGLE 相对非投机的吞吐提速随 batch 1→128 从 1.73× 降至 1.21×。<br>**[takeaway]** 表 1 中无投机的平均输出长度本身也随 batch 变动；比较总完成时间时还要报告实际生成 token 数，不能把整段变短一概归因于每步变快。 |
| 2026 | [SPEED-Bench: A Unified and Diverse Benchmark for Speculative Decoding](https://proceedings.mlr.press/v306/abramovich26a.html) | ICML 2026 | **[problem]** 不同文本域、输入长度与负载对 spec 的提案准确率和速度影响不一样。<br>**[gap]** 只从单一 corpus 抽 prompt 或跨引擎直接拼数字，会掩盖 domain 和 backend 条件。<br>**[approach]** 用定性领域集和分桶吞吐集分别量接受长度与端到端收益，标注 engine 和 proposal depth。<br>**[evidence]** [全文](https://raw.githubusercontent.com/mlresearch/v306/main/assets/abramovich26a/abramovich26a.pdf) 正式版表 1（B32、draft length 3、T=0）中，Llama3.3-70B 的 vanilla/EAGLE3 平均 AL 都是 2.44，速度却为 1.60×/1.90×；n-gram 也接受了 token（AL 1.41），仍只有 0.88×。<br>**[takeaway]** 接受长度相同也可有不同执行代价，比较前核对一致的 target 和 engine。 |
| 2026 | [When Does Better Acceptance Pay? A Controlled Study of Speculative Decoding](https://arxiv.org/abs/2610.24993) | arXiv 2026 (preprint; v3 Oct 25) | **[problem]** 更高的接受率可能要更长提案或更贵 verifier，使 speculative decode 的真实吞吐回落。<br>**[gap]** 不同训练数据、温度、graph 与并发条件下比较，会把草稿质量与执行预算混在一起。<br>**[approach]** 匹配目标采样、训练配方及 SGLang 执行，分别扫 proposer、budget 和并发，并定位每步确认 token 的代价。<br>**[evidence]** [全文](https://arxiv.org/html/2610.24993) §6.2/Fig. 5、10：H800/Qwen3-8B，target T=1、greedy draft、并发 64 时 budget 8 的非 AR 提案约 1.43–1.50×，budget 16 只有 0.98–1.10×，均对同条件 target-only。<br>**[takeaway]** 高熵组还有反例：Qwen3-8B、budget 16、target T=1/greedy draft 下，EAGLE-3 比 DFlash 接受得更长（3.67 对 3.19）却更慢（2.05× 对 2.24×）；决定输赢的是每次提交的完整 step 成本。 |
| 2026 | [Qwen4-35B-A3B on One H100: A Deployment-Centric Analysis of a Hybrid Linear/Sparse-Attention Mixture-of-Experts Model](https://arxiv.org/abs/2612.17856) | arXiv 2026 (v1 preprint) | **[problem]** 同一台单卡服务器把并发拉满后，MTP 的吞吐收益能随请求集变号。<br>**[gap]** 只看单用户生成速度，会漏掉验证行挤占满载 batch 的成本。<br>**[approach]** 在各引擎内部开关 MTP，分固定长度续写和会话首轮，另做 vLLM 深度与 KV 格式的单因素对照。<br>**[evidence]** §5.4 Table 3：单 H100 NVL、Qwen4-35B-A3B、vLLM、FP8 权重与索引缓存、NVFP4 KV、并发 64，[三次均值](https://github.com/divakar-yadav/qwen4-h100-serving/blob/090831fc3bf2838afd7a044f12756db5bf522c08/paper/tables/app_throughput.tex#L128-L160)显示开三草稿 MTP 后，1024/256 的吞吐从 3049 降至 2595 tok/s，W-chat 却从 3293 升至 4050 tok/s。<br>**[takeaway]** 后者同时换了接口、思考模式、长度与 EOS 约束；应在相同生成契约下重放，不能只归因于文本或跨引擎排名。 |

#### 能源归因及任务级成功率

##### 如何界定采样窗口与设备能耗边界？

**同题辨析** · TokenPowerBench 对齐多种遥测，LLM-PowerTrace 区分训练和服务。说明采样周期、电源边界、空闲扣除与起止同步，避免将整机和板卡直接相除。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [Beyond Throughput: Performance and Energy Insights of LLM Inference Across AI Accelerators](https://doi.org/10.1109/IPDPS65963.2026.00083) | IPDPS 2026 | [full-text pending] [作者实验仓](https://github.com/SPEAR-UIC/IPDPS26-LLM-Energy)和[作者发表列表](https://lanzhiling.github.io/publications/)可核对论文身份；未取得 IEEE 正文或作者全文，不从代码或摘要补性能倍数。<br>**待核问题** 设备遥测还是整机功耗？是否扣除空闲，并把失败、输入和有效输出用同一口径统计？ |
| 2026 | [Characterizing Performance-Energy Trade-offs of Large Language Models in Multi-Request Workflows](https://doi.org/10.1145/3801489.3806907) | PACM/POMACS 2026 (SIGMETRICS Abstract) | **[problem]** 单个 LLM 调用的能源最优配置未必适用于有依赖的多请求 workflow。<br>**[gap]** 独立请求或单一 token 吞吐基准会漏掉 sequential chain、跨请求 prefix 与 CPU/DRAM 能量。<br>**[approach]** 在单张 A100-40GB 上固定 Llama-2-7B 与 16 个用户，比较四类 workflow 的依赖、batch 和功率限制，用 Zeus 分别计 GPU、CPU、DRAM 能量；不是整机插座读数。<br>**[evidence]** [作者全文](https://arxiv.org/html/2604.09611) Fig. 4：vLLM/A100-40GB 上，search 在 batch 8 的每输出 token 能效约提升 2.6×，链式摘要却随 batch 增加变差。<br>**[takeaway]** 这是依赖和 cache 行为差异，不宜据此给所有 workflow 设置同一 batch 或功率目标。 |
| 2026 | [TokenPowerBench: Benchmarking the Power Consumption of LLM Inference](https://doi.org/10.1609/aaai.v40i38.40535) | AAAI 2026 (Full Paper) | **[problem]** 优化 LLM 的 TPS 不保证每次请求省电，能源取决于计算阶段、格式、batch 和节点拓扑。<br>**[gap]** 只读单张卡的瞬时功率，无法描述 host、跨卡或 prefill/decode 的总能量。<br>**[approach]** 把 GPU 遥测、CPU/DRAM 的 RAPL 和 IPMI/PDU 整机读数分层记录；这些是不同计量边界，不应相加成总能耗。<br>**[evidence]** [全文](https://arxiv.org/pdf/2512.03024) Fig. 6 的 Llama3-405B/H100 集群上，FP8 权重相对 FP16 的每 token 能耗约降 30%；最重负载的 45→32 kJ 是每批能量，不是单个请求。<br>**[takeaway]** 同时给出质量目标与计量边界；这只是当时的模型、格式和部署，不是通用 FP8 节能比例。 |
| 2026 | [LLM-PowerTrace: A Dataset of Time-Resolved GPU Power Traces for AI Compute](https://arxiv.org/abs/2610.38315) | arXiv 2026 (preprint; submitted Oct 28) | **[problem]** 平均功率盖掉请求到达和 batch 切换导致的 power ramp，容量规划与功率控制因此缺真实时序。<br>**[gap]** 单一功率平均值不反映并发、模型、精度或跨卡负载的不均衡。<br>**[approach]** 把 1,788 次微调与 405 次 serving 分开；推理用 DCGM 的板卡功率（字段 155）与累计能量（156），所谓节点功率是参与 GPU 之和，不含主机及制冷。<br>**[evidence]** [全文](https://arxiv.org/html/2610.38315) Tables 9–10：推理功率由 DCGM 每 100 ms 采样；闭环并发扫描限制 in-flight 为 1–256，数据还包含区别于推理的训练配置。<br>**[takeaway]** 这些是功率轨迹而非逐 kernel 能量探针，粒度内事件或同步周期需独立测量。 |

##### 如何把能量分摊到有效输出和任务？

**同题辨析** · 投机以最终提交计量，跨语言对照先把输入分词和输出长度拆开。若任务可判分，再把失败与重试能耗计入每次正确完成的成本，避免短而错的答案显得节能。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [Measuring the Energy Cost of Completing Tasks with Quantized Language-Model Agents](https://arxiv.org/abs/2610.32417) | arXiv 2026 (preprint; Oct 26 announcement) | **[problem]** 低位权重可以降低每个生成 token 的耗电，却可能增加 Agent 重试、输出长度及失败次数。<br>**[gap]** 只量 J/token 不会为无效生成或任务失败记账。<br>**[approach]** 在 29 个可自动判分的任务上配对运行两种模型与精度；每验证完成一项的运行能耗，分子计入全部尝试的 GPU 板卡和 CPU package 能量，含工具、测试和等待，但不含加载与独立验证器。<br>**[evidence]** [全文](https://arxiv.org/pdf/2610.32417) §§3–5/Fig. 4–5：4-bit 相比 8-bit 平均每输出 token 省 6–16%；但在两种口径选档相反且差异有统计支持的任务中，选 token 更省的一档，每验证完成一项反而多耗能 66%（子集中位数）。<br>**[takeaway]** 有工具和可检验输出时，应以成功任务成本而非 token 成本决定部署精度。 |
| 2026 | [Only Accepted Tokens Count: An Energy Accounting of Speculative Decoding Under Latency Targets](https://arxiv.org/abs/2610.40287) | arXiv 2026 (preprint; submitted Oct 29) | **[problem]** 投机解码减少真实输出步数但 draft 和未接受 token 也消耗电能，能效与用户 TBT 会随 batch 改变。<br>**[gap]** 按 forward token 平摊能量或让 AR 用不同延迟门槛，会把错误接受率和批次差算成收益。<br>**[approach]** 以完成一段生成的 NVML 板卡累计能量差除以最终输出 token；删除 draft 的对照估计其贡献，10 Hz 计数器不能直接读出单个 draft/verify 的能量，CPU 上的 n-gram 匹配也没有计入。<br>**[evidence]** [全文](https://arxiv.org/html/2610.40287) Fig. 4/Table 4：25 ms/token 的均值门槛下，10/11 模型在所测配置中用投机降低 18–69% 每 token 能耗，另一个只在投机时达到。<br>**[takeaway]** 这是等均值目标下的配置选择，不是等 batch 或 p99 SLO；板卡计数器不含主机上的 n-gram 匹配成本。 |
| 2026 | [The Language–Energy Divide: Measuring Energy Costs of Multilingual LLM Inference](https://aclanthology.org/2026.emnlp-main.2113/) | EMNLP 2026 Main (October; ACL Anthology) | **[problem]** 多语言 serving 即使选同一模型，同等任务也可能因生成长度、tokenization 与质量而消耗悬殊能量。<br>**[gap]** 只比较英语或每 token 能耗，看不见每个请求有多少输出以及是否有效完成。<br>**[approach]** 在多语言任务中同时记录每输出 token 能耗、请求生成长度、累计能量与准确率。<br>**[evidence]** [全文](https://aclanthology.org/2026.emnlp-main.2113.pdf) Table 1 的 Qwen3-8B/Belebele：英语→南部普什图语，每输出 token 从 0.10→0.84 J，平均输出从 186→4,164 token，准确率 94.6%→40.4%；179× 是整组累计能量比，不是每 token 的倍率。<br>**[takeaway]** 能源评估应按语言和任务控制质量，而不是把累计倍数解释成硬件每 token 慢同样倍数。 |
| 2026 | [Understanding the Energy Cost of Quantized Agents on Shared GPUs](https://arxiv.org/abs/2610.41672) | arXiv 2026 (preprint; Oct 30 submission, Nov 2 listing) | **[problem]** 共享 GPU 上的量化会同时改变吞吐、上下文驻留量、请求排队和完成的正确性。<br>**[gap]** 只以 J/token 或峰值 tok/s 选位宽和并发会漏掉长尾作业及失败成本。<br>**[approach]** 在 A100 用成对的多任务负载控制 admission/cache，计累计能量、p90 服务时间与验证成功数。<br>**[evidence]** [全文](https://arxiv.org/pdf/2610.41672) 表 2 的 Devstral/A100 80GB，每档同为 96 次尝试：W8A8 N=4 验证通过 48 次、89.2 kJ/完成、p90 858 s；W4A16 N=16 仅 37 次、130.0 kJ/完成、p90 1,802 s，低于 44 次门槛且超时限 1,800 s。<br>**[takeaway]** 这里的 p90 从 admission 到结束（含 watchdog 清理），不含在门外排队；在该组合观测到达标，并不等于证明 W8A8 比 BF16 显著省电。 |
| 2026 | [The Language Energy Tax: Tokenization, Prompt Language, and Inference Cost in Multilingual LLMs](https://arxiv.org/abs/2612.18774) | arXiv 2026 (v1 preprint) | **[problem]** 只换指令模板语言，保留原文、问题及参考答案，输入分词和生成长度仍同时变化。<br>**[gap]** 把输入与输出合并计价，会把更长的生成误判为语言本身耗电。<br>**[approach]** 在本地固定解码条件，逐样本积分 NVML 板卡功率，按模型分别拟合输入、输出 token 数，再加非母语指示变量。<br>**[evidence]** 实验 4：单 A100、七个模型、Belebele 每条件 500 题，[分解表](https://github.com/borisruf/language-energy-tax/blob/7c7e446984bbfcdf7db8d1608174d6639fc6a50b/results/local/energy_decomposition.csv)显示短提示下两类 token 数解释模型内 92.6%–98.9% 的能耗方差，非母语变量最多再增加 0.061 个百分点。<br>**[takeaway]** [Table 4](https://arxiv.org/html/2612.18774v1#Sx6.T4) 中 Llama-3.1-8B 指令从英语改成中文，输入 203.79→215.79、输出 8.09→7.15，板卡能耗降 38.29→33.48 J，字面 F1 也降 0.433→0.356；比较每题成本还要看质量。 |

#### 端侧与异构加速器的有效算力

##### 端侧与异构设备的标称算力能兑现多少？

**同题辨析** · 移动 SoC 的算子回退、端侧小矩阵发射与 VLA 视觉链都可能压低有效利用率。分别测阶段和数据转换，保持模型格式及温度可比。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [Performance Characterization and Optimization of LLM Inference on Tenstorrent AI Accelerators](https://doi.org/10.1007/978-3-032-35251-4_32) | Euro-Par 2026 (Springer LNCS imprint 2027) | [full-text pending] [Springer 正式条目](https://link.springer.com/chapter/10.1007/978-3-032-35251-4_32)与[高丽大学机构记录](https://pure.korea.ac.kr/en/publications/performance-characterization-and-optimization-of-llm-inference-on/)可核实身份；[实验室页面](https://csarch.korea.ac.kr/publication/npu_analysis_europar26/)的摘要与 PDF 实际是另一篇 SparsePIM，不能据此判断 Chip-Pipe 的设计与收益。<br>**待核问题** 先以 Springer 正文核对 Chip-Pipe 的阶段边界、设备与参考实现，再判断是通信还是计算收益。 |
| 2026 | [When NPUs Are Not Always Faster: A Stage-Level Analysis of Mobile LLM Inference](https://arxiv.org/abs/2605.27435) | arXiv 2026 (preprint) | **[problem]** 移动端把整图迁到 NPU 时，不支持算子会回退，轻算子也可能被调用和格式转换成本主导。<br>**[gap]** 只看 NPU 微基准不会暴露 fallback、跨 backend 同步与更长执行时间。<br>**[approach]** 在同一移动 SoC 将 prefill/decode 拆到 op、调用与调度，再测系统电池消耗。<br>**[evidence]** [全文](https://arxiv.org/html/2605.27435) §IV-E：Snapdragon 8 Gen 3 的 Llama-3.2-3B 全 offload 相对 CPU-only 在约 321/641/1,281 token 输入时电池消耗增 22%/32%/51%。<br>**[takeaway]** 同一 Snapdragon 8 Gen 3 上，CPU 的 prefill 快 1.27–1.62×，轻算子的 NPU 调用耗时可为活跃计算的 8–22×；应按阶段分派，而非把整图卸载的电池结果外推到所有 NPU。 |
| 2026 | [Evaluating the Applicability of LLM Inference Optimizations on Apple Silicon](https://arxiv.org/abs/2610.31479) | arXiv 2026 (preprint; submitted Oct 22) | **[problem]** Apple 统一内存上的 low-bit 和 small-M 路径不能照搬 CUDA 的优化排序。<br>**[gap]** 只测较少读权重或算术利用率，无法推断 speculative decode 一轮的依赖执行和前端边界成本。<br>**[approach]** 分别测量 MLX/GGUF 格式、依赖链带宽、launch 和小 M 实际时间，再把自定义小 M 路径接到投机。<br>**[evidence]** [全文](https://arxiv.org/pdf/2610.31479) Table 4：Qwen3-8B 4-bit + 0.6B 4-bit draft、k=7、生成 256 token 时，stock spec 为 51.9 tok/s、自定义核为 59.0 tok/s，普通 decode 52.4 tok/s，取两次中位。<br>**[takeaway]** k=8 时 verifier 的 M=9 已越过自定义路径，两种投机实现都降到 45.1 tok/s：表内 1.00× 表示自定义对 stock 持平，对普通 decode 却只有约 0.86×。 |
| 2026 | [How Far Are We From On-Device VLM Inference? A Measurement Study on Edge NPUs](https://arxiv.org/abs/2610.40039) | arXiv 2026 (preprint; submitted Oct 29) | **[problem]** 移动 NPU 矩阵单元很强时，VLM 的 softmax、预处理等非矩阵任务仍可能拖住 pipeline。<br>**[gap]** 提高峰值矩阵 TOPS 或单测 GEMM 不会发现 HMX 等待 HVX 的依赖气泡。<br>**[approach]** 横向量测三个边缘平台，在 Hexagon 上分解 FlashAttention 的非矩阵路径与异步调度。<br>**[evidence]** [全文](https://arxiv.org/html/2610.40039) Fig. 8：Hexagon v79 文本 prefill 在 1,024 tokens 时 softmax 占 1.87/2.76 ms，3,072 时比例约 71.0%。<br>**[takeaway]** 用硬件单元归因：Hexagon v79 上 HVX 的 softmax 延误 HMX 矩阵流水；换到带查表 softmax 的 RKNPU，瓶颈需重新量测，不能据此推出整机 decode 都受 softmax 限制。 |
| 2026 | [Where Is VLA Inference Time Spent? Bottlenecks and Optimization Interactions Across GPUs](https://arxiv.org/abs/2611.06710) | arXiv 2026 (preprint, Nov 4) | **[problem]** 同一 VLA 优化在不同硬件和阶段上可能由 CPU launch、带宽或算术限制，甚至反向。<br>**[gap]** 对未融合 attention 的比较夸大某些 pruning 增益，因为选择器本身改变了可用 kernel。<br>**[approach]** 对七个 VLA 跨四类 GPU 分段测量，并为图、编译、pruning 和 quant 设匹配 baseline。<br>**[evidence]** [全文](https://arxiv.org/pdf/2611.06710) 表 5 的 OpenVLA-OFT/H100 NVL、eager、第三层去除 75% 视觉 token：未剪枝时 fused/unfused 为 41.8/50.7 ms；FastV 用 unfused 打分需 33.2 ms，保留 fused 路径打分为 30.6 ms；引言的 21.4%/6.9% 是另一档 50% 剪枝。<br>**[takeaway]** 阶段级基线要反映实际默认路径；这些 latency 并不等价于机器人成功率。 |

<a name="profiling--diagnosis-7"></a>

### Profiling & Diagnosis (8)

追踪对象先定粒度，再量 instrumentation 的扰动与误差，最后才做瓶颈归因。

#### 剥离启动冷暖、软件栈及硬件变量

##### 怎样隔离冷启动、硬件与软件栈差异？

**同题辨析** · 冷启动研究分解初始化，跨集群对照需对齐版本、功率和精度。PressureCache 的[逐请求记录](https://github.com/srinisvas/pressure-cache-public/blob/13929e673334897198fea611bd1bf610479ab60a/src/pressure_cache/workload.py#L208-L219)把客户端排队和服务时延分开。先固定到达、成功样本与统计窗口做 A/A；不能从包含排队的 p99 减去排队 p99 来还原服务 p99。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [Breaking the Ice: Analyzing Cold Start Latency in vLLM](https://proceedings.mlsys.org/paper_files/paper/2026/hash/29416b66c2149872b9d1415a3fd2c5e0-Abstract-Conference.html) | MLSys 2026 (formal; [profiler, datasets and scripts](https://github.com/upb-cn/vllm-startup-profiler)) | **[problem]** serverless 或自动扩容触发 vLLM 冷启动时，权重、编译和 graph capture 各阶段的冷暖状态不同。<br>**[gap]** 总启动秒数或仅换更强 GPU 不能定位 CPU-bound 初始化、磁盘和缓存项。<br>**[approach]** 把启动拆成六阶段并结合 CPU/GPU、加载介质和编译缓存做单因子对照。<br>**[evidence]** [全文](https://proceedings.mlsys.org/paper_files/paper/2026/file/29416b66c2149872b9d1415a3fd2c5e0-Paper-Conference.pdf) Fig. 14–15 将两个阶段分开：四模型中 Tensorizer 的权重加载约为 Safetensors 用时的 53–60%；关闭编译缓存后，图文件写入耗时从 3–6 s 增至 11–21 s。<br>**[takeaway]** 图文件大小与写入时间相关（Fig. 15，r=0.95），不是与总启动时间等价；换更快的权重加载器也不减少图捕获或在线 decode 时间。 |
| 2026 | [Matching Workloads to Blackwell: Power-Resolved Benchmarking of NVIDIA B200 and B300 across HPC and AI Workloads](https://arxiv.org/abs/2610.41919) | [PMBS 2026（SC26 workshop）](https://sc26.supercomputing.org/proceedings/workshops/workshop_pages/ws_pmbss103.html) | **[problem]** 更高显存和 TDP 的 GPU 不保证各 workload 更快，软件差异也可冒充硬件差异。<br>**[gap]** 只报吞吐或单集群峰值不能区分空闲、CPU supply、精度 kernel 和 HBM 边界。<br>**[approach]** 跨两个集群把功率、吞吐、版本和精度一起量测，并明确 rank 0 板级功率边界。<br>**[evidence]** [全文](https://arxiv.org/pdf/2610.41919) §III-B/IV-C 的 Lenovo TP8、Llama3-8B BF16 吞吐为 B200 24.2K、B300 20.9K tok/s；两套 B300 集群的同模型 TTFT 又相差 2.1×，软件栈与集群一起变化。<br>**[takeaway]** 核对每个计数器：CV 的板级功率仅以 20 Hz 采样 rank 0，不能拿节点总吞吐直接除以它；LLM 的 VRAM_Util≈0.87 是 vLLM 预留比例，不是实测占用率。 |
| 2026 | [Understanding the Effectiveness and Limitations of Resource-Aware Routing in LLM Serving](https://arxiv.org/abs/2612.13943) | arXiv 2026 (v1 preprint) | **[problem]** 比较多副本路由策略时，同样的流量重跑也会得到不同尾延迟。<br>**[gap]** 单次 A/B 把调度和缓存演化的波动误计成路由收益。<br>**[approach]** 同一随机种子下运行三种 token 感知路由，[压力门关闭](https://github.com/srinisvas/pressure-cache-public/blob/13929e673334897198fea611bd1bf610479ab60a/src/pressure_cache/token_aware_reference.py#L77-L94)时三者成本函数相同，可用来估计复跑波动。<br>**[evidence]** §5.4 Table 11、Fig. 4：两个各占一张 A100 的 vLLM 实例，同质资源下取与争用实验对应的时段，Qwen2.5-7B 与 Mistral-7B 的请求级 p95 服务时延合并组内标准差为 42 和 212 ms，占均值 3.6% 和 12.5%。<br>**[takeaway]** 按种子匹配后再比较，§4.6 从派发计到完成，而[默认汇总](https://github.com/srinisvas/pressure-cache-public/blob/13929e673334897198fea611bd1bf610479ab60a/src/pressure_cache/workload.py#L372-L410)的 `p95_e2e_ms` 只统计成功请求，从到达算起，包含客户端排队。 |

#### 线上关联请求、host 与设备 trace

##### 如何低扰动关联请求、主机和设备事件？

**同题辨析** · ProfInfer 与 StriaTrace 给出不同采集配置扰动。关联 XProf 或 LMTracer 的事件时核对时钟域和请求标识，避免跨流时间直接相加。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [ProfInfer: An eBPF-based Fine-Grained LLM Inference Profiler](https://proceedings.mlsys.org/paper_files/paper/2026/hash/03dbc11a22e79cd38bea53cf518c2371-Abstract-Conference.html) | MLSys 2026 | **[problem]** llama.cpp 的 token 延迟异常需要同时还原算子图与硬件计数，改模型代码或输出静态图都不够。<br>**[gap]** 普通采样器看到函数却缺 token/张量上下文，侵入式 instrumentation 又会改变测量。<br>**[approach]** 用 eBPF 在不重编译引擎时将 token、算子图和计数器接起来，提供可按层关闭的采集。<br>**[evidence]** [全文](https://proceedings.mlsys.org/paper_files/paper/2026/file/03dbc11a22e79cd38bea53cf518c2371-Paper-Conference.pdf) MLSys 正式版 §5.1：BCC 配置下 decode 速度下降 1.63–3.67%，libbpf 最低 1.19%，仅收集 token/graph 约 0.1%；[arXiv v2](https://arxiv.org/pdf/2601.20755v2) 同节对应数为 2.8–4.0% 与 1.7%。<br>**[takeaway]** 这里的百分比是 decode 速度损失，不是 CPU 占用；需要硬件计数器时再打开，并记录采集配置及论文版本。 |
| 2026 | [StriaTrace: Efficient Tracing and Diagnosis for Online LLM Inference (Operational Systems)](https://www.usenix.org/conference/osdi26/presentation/wu-haonan) | OSDI 2026 | **[problem]** 线上 vLLM 的偶发尾延迟可能来自排队、host stall 或 device contention，传统高成本 trace 难长期开。<br>**[gap]** 只看 kernel 时长不能解释请求延迟，重 profiler 又会制造同一种异常。<br>**[approach]** 把关键 host 位点、GPU span 和请求归并成统一 trace，并用低开销在线监测发现异常窗口。<br>**[evidence]** [全文](https://www.usenix.org/system/files/osdi26-wu-haonan.pdf) Fig. 9：8×H20-3e 节点的 host-only 模式在所有测试并发上 median、p99 TPOT 扰动都低于 1%；打开 GPU 采集后，并发 8→256 时下降的是 median TPOT 扰动（5.2%→0.6%）。<br>**[takeaway]** 高并发摊薄了采集开销，不能据此给低并发请求或 p99 报 0.6%；先用 host 时间线圈定异常，再用同负载 GPU trace 定位。 |
| 2026 | [XProf: An Open, Scalable, and Extensible Profiling System for the Modern ML Stack](https://proceedings.mlsys.org/paper_files/paper/2026/hash/280776fda5970060e6a5efcfd43e5d2d-Abstract-Conference.html) | MLSys 2026 | **[problem]** 异构 JAX/PyTorch/TPU/GPU workload 的事件和时间边界不兼容，直接输出过大 trace 也难分析。<br>**[gap]** 单后端时间轴不便比较 operator 层语义与设备事件，工具本身也可能加剧 host 开销。<br>**[approach]** XProf 用 TraceMe 标注 host 上下文，汇合设备活动并按概览、视图与少量关键指标分层。<br>**[evidence]** [全文](https://proceedings.mlsys.org/paper_files/paper/2026/file/280776fda5970060e6a5efcfd43e5d2d-Paper-Conference.pdf) §6.1/Figs. 4–5：Gemini 2.5 的 trace 采集期，TPU 平台 prefill/decode 的 host CPU overhead 均低于 0.3%，H100 约 2.3%，而 H100 上 Gemma3-27B 低于 0.15%；均不含最后的序列化。<br>**[takeaway]** 相同 profiler 的 host 扰动随 workload 和回调密度改变；比较用户侧 p99 仍需开关采集的同负载对照，不能把 CPU 百分比当请求变慢比例。 |
| 2026 | [LMTracer: Fine-Grained and Real-Time Performance Profiling for Production LLM Systems](https://doi.org/10.1145/3830418.3843871) | SOSP 2026 | **[problem]** 在生产 LLM 中，CPU 提交是异步的，复用同一 GPU graph 的多次请求又共享图结构，单看 CPU 时间戳无法划出每次执行的算子区间。<br>**[gap]** 逐算子同步会改变流水线，而整图级时间戳看不到图内部首先拉长的阶段。<br>**[approach]** 在目标区间边界嵌入可合并的轻量探针，把设备时间戳写入交替使用的 shadow buffer，用异步 doorbell 通知 host 读取。<br>**[evidence]** [SOSP 作者全文](https://www.thucloud.com/zhenhua/papers/%5BSOSP%2726%5D%20LMTracer.pdf) Fig. 11 的 GPT-OSS-120B 在中档 GPU 上平均 TTFT 从 52.7 增至 56.1 ms；Fig. 14 去掉 doorbell 后，Qwen3-32B 推理与 DeepSeek-V3 SFT 的吞吐损失分别达 16.2% 和 18.2%。<br>**[takeaway]** 探针本身有成本；生产案例的延迟下降 21.2%、吞吐增长 24.5% 是用它找到问题并修复后的结果，不是开启 profiler 的直接收益。 |

#### Agent 工作流的端到端归因

##### 怎样追踪跨工具调用的完整等待？

**同题辨析** · ProMCP 的定制客户端只测串行工具调用，适合拆初始化、规划、传输与结果注入；黑盒客户端只能从对话日志重建。要诊断并行工具等待，需另采父子 span 与汇合时刻，不能把各阶段耗时直接相加。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [ProMCP: Profiling Token Flows and Latency Costs in Model Context Protocol–Based LLM Agents](https://aclanthology.org/2026.findings-acl.1967/) | ACL Findings 2026 (NOT ACL Main) | **[problem]** MCP Agent 的网络、工具结果、大 schema 和规划都可能成为端到端时延主导，模型 TPS 不能定位这些开销。<br>**[gap]** 只看模型耗时和 prompt 平均值不能解释客户端、拓扑和工具链路的改变。<br>**[approach]** 按六个管线阶段拆 Host/Client/Server token、latency 与质量，在可控任务和部署组合里报告。<br>**[evidence]** [全文](https://aclanthology.org/2026.findings-acl.1967.pdf) Table 2 的同一 L-Cust/Mistral 客户端在 MCP-Bench 与 MCP-Universe 上的总延迟分别是 1.28 s 和 73.53 s；论文的另一组客户端对比显示，直接注入含 headers/metadata 的原始 JSON 会使后续上下文膨胀。<br>**[takeaway]** [附录 Table 3](https://aclanthology.org/2026.findings-acl.1967.pdf#page=11) 的定制客户端采用有界串行执行；要隔离 MCP 开销，固定任务、模型及工具返回，不能用两套任务的时长差或黑盒客户端的重建时延估计 GPU 开销。 |

<a name="models--simulators-17"></a>

<a name="models--simulators-18"></a>

### Models & Simulators (20)

先定义预测对象：算子时延、请求级时序、最优策略排序或稳定性边界，不同对象需要不同实测控制。

**校准不是复现机制。** 以 BLIS 论文版为例，[命令实现](https://github.com/inference-sim/inference-sim/blob/cc395403467a8556b36794e6610b599c8e74b2da/cmd/calibrate.go#L273-L297)只将实测命中率与模拟器的总命中率相比，没给模拟指标文件就跳过此项；假设两次运行各 100 次查询、都命中 80 次，一次全在 GPU，另一次全在 host，同样的 80% 不能解释恢复延迟。按[作者的分层校准说明](https://github.com/inference-sim/inference-sim/blob/cc395403467a8556b36794e6610b599c8e74b2da/docs/guide/kv-offload-calibration.md)分别构造 GPU hit、CPU hit、storage hit、full miss；保留每路径的 TTFT、设备服务时间和排队时间，再用未参与拟合的负载复查。

#### 如何把设备和算子映射为执行时间

##### 设备与算子模型怎样预测执行时间？

**同题辨析** · LLMCompass 搜索映射，LLMServingSim 联接服务与硬件，Charon 用算子图，GTSim 细到 tile。以想改变的参数决定所需粒度，再验模拟开销。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2024 | [LLMCompass: Enabling Efficient Hardware Design for Large Language Model Inference](https://ieeexplore.ieee.org/abstract/document/10609604) | ISCA 2024 | **[problem]** 在 TPU/GPU 设计尚未可用时，推理硬件探索又需要跨多种 tile/互联映射估算 latency。<br>**[gap]** 只用峰值算力和带宽的 roofline 难解释实际 operator shape 与映射差。<br>**[approach]** LLMCompass 分开描述硬件、算子、映射和互联，并搜索不同 tile 执行策略。<br>**[evidence]** [作者全文](https://arxiv.org/html/2312.03134) §III-C/Fig. 5：A100、MI210、TPUv3 的测试中，平均算子误差 10.4%；阶段均值 4.1% 背后，prefill 为 0.69%、decode 达 7.5%。<br>**[takeaway]** 适合比较架构设计点，不应直接拿其误差填运行时 queue/SLO 的可信区间。 |
| 2024 | [LLMServingSim: A HW/SW Co-Simulation Infrastructure for LLM Inference Serving at Scale](https://doi.org/10.1109/IISWC63097.2024.00012) | IISWC 2024 | **[problem]** 硬件模拟器可以精细计算算子，却很难负担请求级队列或长时间并发生产服务。<br>**[gap]** 只做模型单次前向无法看到 continuous batching、并行策略或 KV 资源政策。<br>**[approach]** 将 serving 层与可复用的计算、内存和互联后端联立，并缓存相同算子形状结果。<br>**[evidence]** [作者全文](https://arxiv.org/html/2408.05499) §VI/Fig. 6–7：将 128×128、1 GHz 的模拟 NPU 配到近似 RTX 3090，对照 TP1/4 的真实 vLLM 吞吐，报告平均误差约 14.7%；另一组 8.88% 是与 NeuPIMs 模拟器的几何平均误差。<br>**[takeaway]** 能追踪批次不等于还原 GPU kernel：作者将高负载生成吞吐的偏差部分归因于模型里没有 FlashAttention；模拟耗时也不能当成服务加速。 |
| 2026 | [Charon: A Unified and Fine-Grained Simulator for Large-Scale LLM Training and Inference](https://proceedings.mlsys.org/paper_files/paper/2026/hash/dbc8ce0fdfcd55172d73fb05dbae07fc-Abstract-Conference.html) | MLSys 2026 | **[problem]** 模型的训练和推理执行图都涉及 launch、依赖与 collective overlap，简单串行成本相加会失真。<br>**[gap]** 只看端到端误差可能掩盖偏差在 operator 层相互抵消。<br>**[approach]** 用 op DAG 连接计算和带宽约束的通信后端，分别对照框架 trace 与关键路径。<br>**[evidence]** [MLSys 全文](https://proceedings.mlsys.org/paper_files/paper/2026/file/dbc8ce0fdfcd55172d73fb05dbae07fc-Paper-Conference.pdf) Table 2(b)：Qwen3-8B、Hopper TP1 的 prefill attention 实测 3,923 μs、预测 3,906 μs，但 decode 同项 58.206 对 72.1 μs。<br>**[takeaway]** 同一张表里 decode attention 高估约 24%，prefill 却不到 1%；基线亦经修补和重校准，万卡 3.74% 对应训练时间，不是未校准推理尾延迟。 |
| 2026 | [GPU-Tile-Sim: A Tile-Centric GPU Simulation Framework for LLM Hardware-Software Co-Design](https://arxiv.org/abs/2607.11262) | MICRO 2026 | **[problem]** GPU 算子现代 tile 流水重叠搬运、MMA 和向量算术，仅总 FLOPs 和总字节预测不准。<br>**[gap]** 纯分析模型看不到 tile 依赖和 pipeline 并行，逐条指令仿真则很慢。<br>**[approach]** GTSim 构建 tile graph，在不同设备路径推进计算和访存事件。<br>**[evidence]** [全文](https://arxiv.org/html/2607.11262) §6.3/Fig. 10(b)：H100、Llama-3-8B、batch 1–8、KV 1K–8K 的 16 个“decode”形状，原文固定 query length 128，报告平均 MAPE 7.06%、最差 8.87%。<br>**[takeaway]** 比较的是这些形状的硬件执行周期，不是普通自回归 q=1 的单 token 延迟；先对齐 query 与 KV 长度，再用 tile 模型分析流水和搬运。 |

#### 重现 scheduler、到达与分层缓存

##### 模拟器能否重现排队、缓存和动态吞吐？

**同题辨析** · BLIS、Vidur 与 TokenSim 侧重服务过程，LLMServingSim 2.0 还给出时序误差。静态无排队准确不保证在突发和缓存驱逐下仍保留策略排序。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [Simulate Before You Scale: High-Fidelity LLM Inference Planning Without GPUs (BLIS)](https://arxiv.org/abs/2610.14255) | ACM SIGMETRICS 2027 accepted / arXiv 2026 (DOI:10.1145/3857382; final proceedings pending) | **[problem]** 上线前 sweep 模型、硬件与调度策略需要大量 GPU 时间，简单 roofline 又漏掉框架排队机制。<br>**[gap]** 静态算子时间、旧版无 chunked prefill 的调度器，与当前 vLLM V1 的 TTFT 不是一套合同。<br>**[approach]** BLIS 以离散事件重现调度与 KV 生命周期，再用 H100 数据校准算子物理模型。<br>**[evidence]** [全文](https://arxiv.org/html/2610.14255) §4.2/Fig. 4：只在 H100 拟合系数，通用负载的 E2E MAPE 中位数在 H100/A100/L40S 为 5.5%/15.7%/13.3%；L40S 上 AIConfigurator 的 E2E 更准（11.5%），BLIS 的 TTFT 更准。<br>**[takeaway]** 不能只看一个模拟器横榜，先按 scheduler 版本、覆盖的架构和指标选择。 |
| 2024 | [Vidur: A Large-Scale Simulation Framework for LLM Inference](https://proceedings.mlsys.org/paper_files/paper/2024/hash/b74a8de47d2b3c928360e0a011f48351-Abstract-Conference.html) | MLSys 2024 | **[problem]** 扫真实部署的模型、并行度和流量组合成本高，单请求 profile 不能回放引擎的调度与排队。<br>**[gap]** 单独拟合算子或平均 QPS 会漏掉流程中真实的动态 batch 和尾延迟。<br>**[approach]** 用 hardware-profiled operator 加离散事件模拟，生成支持 TTFT/TBT 成本约束的部署前沿。<br>**[evidence]** [MLSys 全文](https://proceedings.mlsys.org/paper_files/paper/2024/file/b74a8de47d2b3c928360e0a011f48351-Paper-Conference.pdf) §7.2/Fig. 3–4：四模型、三数据集，静态 P95 最多误差 3.33% 时剔除了排队；动态负载改为含排队的 E2E/输出 token 数，测在各部署容量的 85%，多数场景低于 5%。<br>**[takeaway]** 临界负载附近，极小的服务速率误差就能使实机继续排队、模拟器却不积压（或相反）；静态 P95 不能给线上 p95 TTFT 背书。 |
| 2025 | [TokenSim: Enabling Hardware and Software Exploration for Large Language Model Inference Systems](https://arxiv.org/abs/2503.08415) | [APPT 2025](https://link.springer.com/chapter/10.1007/978-981-95-1021-4_19) | **[problem]** 在不反复租 GPU 的情况下想比较调度和 P/D 配比，又要保留每步 KV 压力与资源行为。<br>**[gap]** 把请求建模为固定吞吐 server 不显示实际 block/page 级分配以及 worker 相互等待。<br>**[approach]** 用 SimPy 建模全局/本地调度、block-level cache 与 profile 驱动的设备/网络服务。<br>**[evidence]** [全文](https://arxiv.org/html/2503.08415) 图 4 的单 A100、vLLM 0.6.2、LLaMA2-7B、2,000 条 ShareGPT，在所扫 QPS 下吞吐/P99 请求延迟的几何平均误差分别 0.109%/0.254%。<br>**[takeaway]** 分离式是另一项验证：图 7 的两张 A100 先实测互联带宽，再用 64-token 输入、8 QPS 对照 DistServe；这样有意压低内存调度差异，不能沿用单卡的 0.254%。 |
| 2026 | [LLMServingSim 2.0: A Unified Simulator for Heterogeneous and Disaggregated LLM Serving Infrastructure](https://arxiv.org/abs/2602.23036) | [ISPASS 2026](https://doi.org/10.1109/ISPASS69572.2026.00012) | **[problem]** 异构服务的耗时会受 cache tier、跨实例交换和 power state 一起支配，旧版模拟只覆盖一部分。<br>**[gap]** 仅用全程均值校准可能看不见随请求到达的吞吐波动和 cache 更新。<br>**[approach]** LLMServingSim 2.0 加入异构设备、分层缓存和分离式服务，并同时重放内存、功率与服务序列。<br>**[evidence]** [全文](https://arxiv.org/html/2602.23036) §VII-A/Fig. 5：不同 serving 模式下，A6000/H100 的时序吞吐平均误差分别为 5.14%/3.29%；0.99%/1.54% 则分别是这两款 GPU 汇总吞吐和延迟后的误差，不是一对吞吐/延迟数值。<br>**[takeaway]** 后续 RTX PRO 6000 [作者样例](https://github.com/casys-kaist/LLMServingSim/blob/d6f3a690a763fe5eaa01948f2b9bd72fa5db14e5/bench/examples/RTXPRO6000/DeepSeek-V3.2-Exp-16L64E/validation/summary.txt)的平均 TTFT 低估 16%、平均 TPOT 高估 2.8%；[配置](https://github.com/casys-kaist/LLMServingSim/blob/d6f3a690a763fe5eaa01948f2b9bd72fa5db14e5/bench/examples/RTXPRO6000/DeepSeek-V3.2-Exp-16L64E/vllm/meta.json)是 vLLM 0.28、TP1、300 请求、dummy 权重的 16 层 64 专家变体，并非全尺寸 DeepSeek 验证。 |
| 2026 | [Compositional Performance Modeling of LLM Inference Clusters with Hierarchical KV Caching](https://arxiv.org/abs/2610.15366) | arXiv 2026 (preprint) | **[problem]** 分层 KV 和 P/D 分离模型的尾延迟随 cache hit、host restore 和网络变化，组合效应不能靠一条平均 op curve。<br>**[gap]** 只做同一拓扑的拟合，难验证主机 cache 和负载搬到另一配比后还能用。<br>**[approach]** 分开校准 compute 与 transfer，再嵌进 prefix-aware 事件模拟，重放分组文档和 coding 会话。<br>**[evidence]** [全文](https://arxiv.org/html/2610.15366) Table II/Fig. 4：RDMA L20Z、SGLang/Qwen3-8B/32B 在 1P1D 与 3P1D 的平均 E2E MAPE 为文档 QA 1.34%、coding 6.36%；decode-side host/prefix 与 L3 关闭。<br>**[takeaway]** 扩容保留 prefill/transfer 的拟合，但 KV 池变大后重新校准了 decode；Table IV 的 coding E2E 6.36% 对 15.21% 用的是修过容量预留、才能跑完十组 coding 的 LLMServingSim，并非原版横比。 |

#### 选择硬件拓扑、分离粒度和 offload policy

##### 如何预测拓扑、分离或卸载的收益边界？

**同题辨析** · AIC++ 和 AIConfigurator 组合算子代价，COPE 需要专家激活，InferaSim 用少量锚点校准，MIST 分开估计分块预填充与 KV 取回。Refit 把预测接到硬件投资决策，除了查留出拓扑的时延误差，还要看误差会不会反转采购顺序。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [MIST: A Co-Design Framework for Heterogeneous, Multi-Stage LLM Inference](https://sc26.supercomputing.org/proceedings/papers/paper_pages/pap744.html) | SC26 | **[problem]** 含检索、前缀复用和异构设备的服务中，选卡和选存储层都会改变尾延迟。<br>**[gap]** 逐算子估时误差可能跨层累积，全程误差又容易被长解码摊薄。<br>**[approach]** [MIST](https://github.com/MIST-Simulator/MIST/tree/67c82f51c826fae2a412ba2e486e1e36c149f551) 用离散事件串起集群、阶段执行和 KV 取回，按硬件、模型与阶段校准估计器。<br>**[evidence]** [作者全文 §IV-C 图 4](https://minlanyu.seas.harvard.edu/writeup/sc26.pdf#page=7) 对照 5 req/s 的 ShareGPT 实测，含 Llama-3-70B 在 8×H100 等配置，聚合部署端到端平均误差低于 2%；分阶段验证中分块预填充与 KV 取回的平均绝对误差分别为 3.2% 和 5.7%。<br>**[takeaway]** 比较缓存或分块策略时，应在各自阶段单独校准并检查配置排序，避免总时延掩盖局部偏差。 |
| 2026 | [How Far Can Disaggregation Go? A Design-Space Exploration of Attention-FFN Disaggregation for Efficient MoE LLM Serving](https://arxiv.org/abs/2605.28302) | arXiv 2026 (preprint) | **[problem]** Attention 和 FFN 拆开后多一条每层 activation 路径，理论各自高效不保证在线满足 TTFT/TPOT。<br>**[gap]** 只扫 P/D 比例或只计 FLOPs，会漏掉非线性 microbatch 成本、A/F placement 与交换。<br>**[approach]** AIC++ 用 kernel cost 库组合 attention、dispatch、FFN、combine 的关键路径并搜索部署。<br>**[evidence]** [全文](https://arxiv.org/html/2605.28302) Fig. 2 是 128×B200/TensorRT-LLM/DeepSeek-V3.2 的模拟配置搜索：在给定 50/100/150 ms TTFT 与 15 ms TPOT 上限，仅若干 AFD 方案找到可行点。<br>**[takeaway]** 同为“128 张 B200”，图 5 放宽布局搜索后多数面板反而是 chunked-prefill 聚合副本吞吐最高；成本来自测得的后端开销加 AstraSim 互联，附录 vLLM 原型验证执行路径，不是这批集群吞吐的实测。 |
| 2026 | [AIConfigurator: Lightning-Fast Configuration Optimization for Multi-Framework LLM Serving](https://arxiv.org/abs/2601.06288) | arXiv 2026 (preprint; open-source) | **[problem]** 手工穷举服务 engine 的 TP/PP/EP 与分离式拓扑又慢又贵。<br>**[gap]** 只依赖厂商峰值或单次 bench 的预测难比较跨框架行为及真实 TTFT。<br>**[approach]** AIConfigurator 构建 operator profile 数据库，在模型与拓扑约束下预测并搜索配置。<br>**[evidence]** [全文](https://arxiv.org/html/2601.06288) Fig. 6：H100 SXM、TensorRT-LLM/vLLM 聚合服务，TPOT 总体 MAPE 7.8%；TTFT 图剔除超过 1,000 ms 的点，三组报告的 TTFT MAPE 是 16.9–22.1%。<br>**[takeaway]** 这张图可缩小并行配置的候选范围，不能证明秒级排队的 TTFT 或尾部 SLO 预测可靠；应保留超过阈值的实测请求，再对候选做负载扫描。 |
| 2026 | [COPE: Composable Performance Emulation for Mixture-of-Experts Offloading Policies](https://arxiv.org/abs/2610.33404) | arXiv 2026 (preprint; Oct 26 announcement) | **[problem]** CPU/GPU MoE offload 的执行成本由 expert locality 与并发传输决定，单算子代价忽略调度级交互。<br>**[gap]** 即使预测绝对 TPOT 较准，也未必挑对最佳 policy，排序与误差需要分别检验。<br>**[approach]** COPE 从专家激活轨迹组装 residency 与 CPU/GPU 路径，用可并发的执行片段实测代价而不是逐算子相加，并分别检验数值误差与候选排名。<br>**[evidence]** [全文](https://arxiv.org/html/2610.33404) Table 5：RTX5090 的 Qwen3 Q8 条件，COPE 和 atomic baseline 都选对 15/15 个 winner，COPE MAPE 更低（13.34% vs 19.60%），但 top-three slots 30/45 对 45/45。<br>**[takeaway]** 三档显存预留各用 5 个 prompt、每次比较 9 个候选；同表 DeepSeek-Chat 是相反的反例：top-three 45/45 仍只挑对 12/15 个第一，选“前三”与直接部署首选应分别验收。 |
| 2026 | [ROCm InferaSim: Cut LLM Serving Trial Costs and Deploy the Best Configuration](https://arxiv.org/abs/2611.04032) | arXiv 2026 (Nov 2 preprint) | **[problem]** 大范围 ROCm serving 部署试跑要不断加载模型，简单把小 TP 的 step 时间按卡数除不能承受跨组通信。<br>**[gap]** 只按理论卡宽外推漏掉 EP/TP collective、pipeline 和节点 hop。<br>**[approach]** InferaSim 用少量真实 anchor，分离组内算术与 RCCL、跨节点通信成本再外推。<br>**[evidence]** [全文](https://arxiv.org/html/2611.04032) §3.1.2 的 DeepSeek-V4-Pro 在 MI355X、batch 1–64 从 TP4 到 TP8 预测 decode step：简单除二中位误差 44.1%，保留固定成本的 anchor 模型 0.9%；这不是请求延迟。<br>**[takeaway]** 真正选型应按前沿验收：§5.8 在 25 张有实测的图上，206 个真实 Pareto 点有 170 个也在预测前沿；只部署模拟器筛中的配置会漏掉其余 36 个。 |
| 2026 | [When Does Disaggregation Pay? Simulating Prefill--Decode--Attention--FFN Specialization for Agentic LLM Inference](https://arxiv.org/abs/2608.03741) | arXiv 2026 | **[problem]** Agent 的长 prefill 与较短输出改变四阶段的供给需求，固定分离粒度有时加通信却不能填满各组。<br>**[gap]** 混用 GPU 实测、NPU 设计空间和同功率效率会掩盖瓶颈转换。<br>**[approach]** HeteroPanacea 分开模拟 P/D/A/F 资源，比较固定功率预算下的配比和输入/输出比例。<br>**[evidence]** [全文](https://arxiv.org/html/2608.03741) §VI-B/Fig. 5：输出固定 1,000 tokens、按功耗限制搜索的合成 NPU 上，四路 PDAF 对不拆分的跨模型平均吞吐比随输入/输出长度比 1→10→1000 为 0.48×→2.10×→1.27×。<br>**[takeaway]** 长输入并非越长越适合细分：decode 池可能闲置；§IV 在 B200 测算子与通信，§VI-C 按 AWS 实例参数和每小时预算另做整机模拟，两者都不是对这条 crossover 的集群实测。 |
| 2026 | [Refit: Model- and Workload-Driven Reconfiguration of Cross-Vendor Clusters for Cost-Efficient LLM Serving](https://arxiv.org/abs/2612.15982) | arXiv 2026 (v1 preprint) | **[problem]** 同一笔集群改造预算，加速卡和网络升级带来的服务成本收益会随流量改变。<br>**[gap]** 按峰值算力采购会漏掉 P/D 之间的 KV 搬运，直接相加单实例吞吐又忽略排队。<br>**[approach]** 用实例实测校准模拟器，在 p90 TTFT 和 TPOT 约束下联合搜索部署与硬件改造，按全寿命成本折算可服务 token。<br>**[evidence]** Fig. 14：Cluster 1 的 8×A100、8×MI250、10 Gbps TCP，Llama-3.3-70B 跑 Copilot Coding Agent 流量，相对已优化部署，模拟只升级链路的成本效率提高 30%，只换芯片提高 4%。<br>**[takeaway]** 这是校准后的改造预测，不是购置后的实测；迁移到新集群先验证链路争用和负载分布。 |
| 2026 | [Beyond the Homogeneity Wall: A System-Level Perspective on Emerging Accelerators for Heterogeneous Agent Serving Clusters](https://arxiv.org/abs/2612.15798v1) | arXiv 2026 (preprint) | **[problem]** 从设备规格比较 Agent fleet，容易正确预测算子却低估 P/D 队列或多轮负载的长尾。<br>**[gap]** 单机 roofline 不追踪互连、缓存状态与请求闭环，按代际计算峰值给设备排序不够。<br>**[approach]** QuettaSim 用核/collective 测量校准硬件模型，按多轮 trace 联合模拟调度、缓存、互连和部署策略。<br>**[evidence]** [App. B Table 8](https://arxiv.org/pdf/2612.15798v1#page=24) 的单节点主套件 80 个配置，校准后 TTFT/TPOT MAPE 18.9%/20.6%（普通 roofline 62.0%/61.6%）；96×RTX PRO 6000、NVFP4 Qwen3.8-2.4T、2P2D/192 sessions 处的 TTFT p50 仍从实测 2,860 ms 低估到 1,702 ms。<br>**[takeaway]** 能筛设备与配置不等于可做延迟承诺；异构新架构的收益面由模拟得到，保留未参与校准的拓扑及队列压力作验证。 |

#### 用理论刻画容量、输出不确定性与跨区排队

##### 怎样给不确定负载下的容量和排队设界？

**同题辨析** · 排队模型看累计 KV 占用，跨区模型还加入碳强度和电力开销，停止分布给预测误差下限。三类结果对应不同可观测信息。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [A Queueing-Theoretic Framework for Stability Analysis of LLM Inference with KV Cache Memory Constraints](https://proceedings.mlr.press/v306/nie26a.html) | ICML 2026 | **[problem]** 接近饱和时，KV 寿命增长和显存限制能让 arrival 低于算术极限仍出现无界队列。<br>**[gap]** 普通只按算力或固定每请求 service time 的排队模型缺少 token 逐步积累的占用。<br>**[approach]** 用每请求生命周期的累积 KV 时间建模 work-conserving batching，并导出稳定与不稳定边界。<br>**[evidence]** [ICML 全文](https://raw.githubusercontent.com/mlresearch/v306/main/assets/nie26a/nie26a.pdf) Thm. 4.1–4.2：λ>μ 时任意策略均过载，λ<μ(1−δ) 时所给 work-conserving 策略稳定，δ 是最大请求总长度/容量；§5.3 的 8 个 A100 独立副本、轮询、1:1 输入/输出分布，实测/估计为 26.710/25.808 请求每秒。<br>**[takeaway]** 两阈值之间并未判定，稳定也不是 p99 保证；8 GPU 试验不是 TP8 或 P/D 拆分，且 μ 中的典型 batch 时长要按该负载校准。 |
| 2026 | [Dissecting the Carbon-SLO Tension in Geo-Distributed LLM Serving](https://arxiv.org/abs/2610.14571) | arXiv 2026 (preprint; submitted Oct 10; [authors' simulation code](https://github.com/topcuburak/carbon-slo-at-geoscale)) | **[problem]** 跨区路由去更清洁电网时可能造成局部排队，碳减排与请求 SLO 不能分别贪心。<br>**[gap]** 同一时刻的能耗与平均服务能力无法阻止多个 scheduler 作相同的负载决定。<br>**[approach]** 用实测 GPU step/power 校准模型，把碳强度、PUE 和多实例流量放进跨区回放。<br>**[evidence]** [全文](https://arxiv.org/html/2610.14571) Fig. 6(c) 对 Llama3.1-8B 的模型决策：scheduler 数翻倍时碳节省相近，SLO 违约率约 10.3%→19.4%。<br>**[takeaway]** 端到端实机验证仅覆盖单节点 A100/Llama-3.1-8B，重放时锁定到达、路由及实际输出长度；临近饱和 TTFT 误差仍有 28.5%，多轮前缀亲和性与跨区实际碳减排都不在这次验证内。 |
| 2026 | [On the Fundamental Limits of Prefill-Based Decoding Length Prediction](https://arxiv.org/abs/2610.40541) | arXiv 2026 (preprint; Oct 29; author code linked in paper) | **[problem]** 随机解码时同一 prompt 可产生不同输出长度，prefill 结束时未必存在精确的长度标签。<br>**[gap]** 只给每 prompt 一个实测长度并训练回归器，会把随机方差误认为可学习偏差。<br>**[approach]** 从停止分布推导预测误差下限，再对单 prompt 多次采样检查长度方差与模型预测。<br>**[evidence]** [全文](https://arxiv.org/html/2610.40541) Fig. 3–4：Qwen3-32B/ShareGPT，300 prompt 各 200 次解码；MAE 与长度标准差的拟合斜率 0.774，接近正态假设下理论值 0.798。<br>**[takeaway]** 0.798σ 是条件正态模型的最优 MAE，不是所有 prompt 的硬界；且式 (9) 只推出“超出此基准的 MAE ≤ 到 oracle 均值的误差”，不能像 §5.3 那样把 38.6 tokens 反称为后者上界。 |

### Correctness & Reliability (15)

先写出本次验收的参照物：与重算相比，答案还对吗、同一个候选还会被选中吗？与相同 seed 和固定执行路径相比，浮点值或 token 是否逐位相同？缓存生命周期与服务恢复另看资源合同和按时完成的会话，不用平均准确率替代。

#### 缓存语义改变之后，质量与决策还一致吗

##### 缓存改变后怎样验证决策保持一致？

**同题辨析** · 淘汰规则、输入顺序与缓存残留都能改变输出。逐例比较全重算和复用，并做顺序扰动，分离任务本身不稳定与缓存引入的偏移。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [KV-Repurpose: A Testbed for Evaluating Non-Prefix KV-Cache Reuse](https://arxiv.org/abs/2610.13060) | arXiv 2026 (preprint) | **[problem]** 重排或拼接上下文时，exact-prefix cache 无法复用已见文档，读取非前缀 KV 又会丢掉跨段依赖。<br>**[gap]** 只报命中率不检查 QA 和长文恢复，会掩盖位置与跨文档信息变化。<br>**[approach]** 改造 vLLM，按文档段独立查找缓存；K 以 RoPE 旋转前的形式保存，复用时按新位置旋转，但不重算该段与新前文的注意力。<br>**[evidence]** [全文](https://arxiv.org/pdf/2610.13060) 图 3 的 30 GB 缓存下，非前缀 token 命中率 63.9%，两个前缀对照为 3.3%/16.2%；另看同一模型的表 1，QASPER F1 为 0.42 对 0.42，而 2WikiMultihopQA 相对重算从 0.80 降到 0.50。<br>**[takeaway]** [作者的统计口径](https://github.com/taiga333/eval-kv-repurpose/blob/93cd392f8e0aed55518a36139e41282c0ff89940/benchmark/README.md#L23-L26)是外部缓存命中 token 除以查询 token；它不会告诉你省掉的跨段计算是否改错了答案。 |
| 2026 | [Semantic Integrity Matters: Benchmarking and Preserving High-Density Reasoning in KV Cache Compression](https://proceedings.mlr.press/v306/liu26dz.html) | ICML 2026 | **[problem]** 高密度推理提示和长生成依赖少数关键中间状态，压 KV 时平均质量分数可能掩盖严重退化。<br>**[gap]** 仅在短工具或长检索上测试，无法衡量 CoT/ICL 收益与 long-generation eviction 的耦合。<br>**[approach]** ShotKV 在 prefill 用平均注意力给完整示例排序，按预算保留的示例之后不再改动；decode 单独按 token 的重要性动态裁剪新生 KV。<br>**[evidence]** [会议全文](https://raw.githubusercontent.com/mlresearch/v306/main/assets/liu26dz/liu26dz.pdf) 表 2 的 LG-GSM8K，保留预算 40% 时 ShotKV/StreamingLLM/FullKV 为 47.33/39.50/46.00，降至 25% 时 ShotKV 只剩 26.83；表 3 换成非 ICL 的 HotpotQA，10% 预算又以 43.60 略低于 PyramidKV 的 43.80。<br>**[takeaway]** 压缩验证需包含高推理密度与长输出，单个超过 FullKV 的结果不是普遍质量提升。 |
| 2026 | [The Pitfalls of KV Cache Compression](https://aclanthology.org/2026.acl-long.1926/) | ACL 2026 | **[problem]** 压缩 KV 时选择性删除 token 会改变指令保留与安全信息边界，不只是降低整体准确率。<br>**[gap]** 常见抽取式长上下文准确度无法发现哪个指令被裁剪以及促进了错误信息保留。<br>**[approach]** 用 directive、leakage 两类质量维度对照 eviction 方案，同时改变 whitelist 和公平保留策略。<br>**[evidence]** [ACL 全文](https://aclanthology.org/2026.acl-long.1926.pdf) Table 1：在压缩比 0.4–0.7 平均、等权组合分数下，Llama3 的 StreamingLLM 加 fair eviction 提升 0.2201±0.0620，SnapKV 则为 0.0468±0.0124。<br>**[takeaway]** 压缩器回归应分报任务表现、指令遵循与泄漏指标；这些改进还依赖能先识别相关文本段，合成分数不等于安全率。 |
| 2026 | [When KV Cache Reuse Fails in Multi-Agent Systems: Cross-Candidate Interaction is Crucial for LLM Judges](https://aclanthology.org/2026.acl-long.327/) | ACL 2026 (Long Paper) | **[problem]** LLM judge 的不同候选彼此参与比较；候选换序或把各段 KV 独立复用会改变跨候选注意力。<br>**[gap]** 只看局部片段相同不能保证比较上下文相同，cache hit 也不表示输出判断在换序后保持不变。<br>**[approach]** 固定候选集合与呈现顺序，以 dense prefill 选中的候选 ID 为参考计算 JCR；另改变排序或屏蔽跨候选注意力，看任务准确率与改判是否同步。<br>**[evidence]** [全文](https://aclanthology.org/2026.acl-long.327.pdf) 表 2 的 progressive refinement 屏蔽消融：不打乱候选时，JCR 从 100% 降到 28.76%，任务准确率 45.09%→43.79%；打乱时 JCR 也只剩 32.03%，准确率却从 44.44% 微升到 45.10%。<br>**[takeaway]** 复核 JCR 要看[作者的比较脚本](https://github.com/dbsxfz/kv_reuse_fails/blob/3282e2aeed76aa7955621d0643c0c174ab84a127/experiments/compare_judge_agreement.py#L74-L128)：按任务比被选候选 ID，缺失匹配另计，并区分全部配对与两边 ID 均有效的分母。 |

#### 从数值变化到输出漂移与确定性

##### 如何定位数值漂移并检验批不变性？

**同题辨析** · Hawkeye 和算术探针追到指令行为，DriftBench 观察跨栈输出，LLM-42 与 DFIP 通过重验或专用路径控制漂移。按首个分歧位置归因。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [Deterministic Inference across Tensor Parallel Sizes That Eliminates Training-Inference Mismatch](https://proceedings.mlr.press/v306/zhang26ag.html) | ICML 2026 | **[problem]** 同模型 changing batch 与 TP 规模会改变浮点 reduction 顺序，使 rollout 或 replay 偏离。<br>**[gap]** 仅做 batch-invariant operators 不能消除跨 TP 的结果差异。<br>**[approach]** 保留 batch-invariant operators（BIO），再用树形 MatMul 和 AllReduce 固定跨 shard 的累加顺序，使分块变化不改最终求和顺序。<br>**[evidence]** [会议全文](https://raw.githubusercontent.com/mlresearch/v306/main/assets/zhang26ag/zhang26ag.pdf) 表 1–2 的 Qwen3-8B/AIME24，跨 12 种 batch×TP 配置每题平均有 BF16 12、仅 BIO 7.87、BIO+TBIK 1 个不同输出，后者最大概率差为零；图 7 的另一组 Qwen3-8B、4×H20、batch 64 测试中，端到端延迟比原 BF16 高 22–63%。<br>**[takeaway]** 保证的契约依赖受支持算子与拓扑，不能外推到未覆盖的 quant/backend 或所有训练不一致。 |
| 2026 | [DriftBench: Measuring and Predicting Infrastructure Drift in LLM Serving Systems](https://openreview.net/forum?id=Xfzzp6grRP) | MLSys 2026 | **[problem]** serving 中换 engine、GPU 或精度后，即使相同 checkpoint 也可能在不同任务上发生输出漂移。<br>**[gap]** 只用一种任务 canary 或只测运行时性能，会把其它类型的输出变化漏掉。<br>**[approach]** 构建跨基础设施与任务类型的 paired 评估，并验证针对观测到的环境变化的风险预测。<br>**[evidence]** [全文](https://proceedings.mlsys.org/paper_files/paper/2026/file/ea0b5818ae9255ee1fb1e3b4442d2ffe-Paper-Conference.pdf) 表 3 的 105 套配置×4 类任务（420 项），数学、策略判断和代码的平均 flip rate 分别为 16.74%、7.97%、0.09%；聊天另算语义距离阈值的 SDR，不能并入同一分母。<br>**[takeaway]** flip 同时计入对→错和错→对，两者可能让总体准确率不变；升级时应按任务保留成对输出，不能把 flip 较高读作准确率同比下跌。 |
| 2026 | [Hawkeye: Reproducing GPU-Level Non-Determinism](https://mlsys.org/virtual/2026/poster/3606) | MLSys 2026 | **[problem]** 由算术格式和 reduction 差异造成的 GPU 输出变化，妨碍跨设备定位静默数值偏差。<br>**[gap]** 通常 CPU 高精 reference 是近似数学真值，无法判断 GPU 舍入轨迹哪里偏离。<br>**[approach]** 从已知算术行为构造软件 oracle，复验多个 GPU 架构与精度的矩阵乘法。<br>**[evidence]** [会议全文](https://proceedings.mlsys.org/paper_files/paper/2026/file/e217c271a57c365a246b0ad39e668ba8-Paper-Conference.pdf) §8 用直接调用 MMA 的 GPU kernel 作对照，在所测架构和精度（含 FP8 E4M3）上，10 万组随机 16×16 矩阵乘均与 CPU 模拟逐位相同；表 1 的时间是模拟开销，不是推理加速。<br>**[takeaway]** 此处的参照物是指定硬件指令的舍入结果，不是数学真值；把复现延展到整模型还需知道库实际选了哪条执行路径。 |
| 2026 | [Bit-Accurate Modeling of GPU Matrix Multiply-Accumulate Units: Demystifying Numerical Discrepancy and Accuracy](https://arxiv.org/abs/2511.10909) | MICRO 2026 | **[problem]** 不同 MMA/MFMA 指令对舍入、次正规数和累加精度处理不同，同一 dtype 标签不能保证 bit-exact。<br>**[gap]** 数学高精参考与 GPU 硬件输出出现差异时，无法定位是格式、累加还是归约路径改变。<br>**[approach]** 用 CLFP 的受控算术探针从输出归纳各指令的行为，给验证器提供 bit-accurate 模型与参数。<br>**[evidence]** [全文](https://arxiv.org/pdf/2511.10909) 在 Volta 至 RTX Blackwell 的七代 NVIDIA 与 CDNA1–3 三代 AMD 上，表 III 按指令列出不同的归约/舍入模型；表 I 给出的典型建模成本为每指令 2–12 小时，仍含人工修订。<br>**[takeaway]** 当相同 dtype 的 GEMM 出现偏差，先区分指令实现、累加顺序和外层库；拟合硬件位模式不是证明该硬件更接近实数结果。 |
| 2026 | [LLM-42: Enabling Determinism in LLM Inference with Verified Speculation](https://www.microsoft.com/en-us/research/publication/llm-42-enabling-determinism-in-llm-inference-with-verified-speculation/) | SOSP 2026 | **[problem]** 低延迟 fast path 要依靠高效 batching，但动态组批改变 reduction 次序，与要求按同 seed 得同输出的客户端冲突。<br>**[gap]** 全量 deterministic kernel 路径会让只需部分确定性的混合负载也付出代价。<br>**[approach]** 同一模型先按普通动态 batch 乐观解码，再以固定形状重验 token 序列并在分歧处回滚；非贪心采样还要固定每请求的随机数生成规则。<br>**[evidence]** [全文](https://arxiv.org/pdf/2601.17768) 表 4 固定每组 8 请求、窗口 64 token，各 4,096 请求全开确定性：ArXiv 有 3,351 次回滚、重算 10.97% 的 token；ShareGPT 只有 96 次、0.32%，次数不等于受影响请求数。<br>**[takeaway]** 验证的是指定参考路径的输出，而非 draft/target 的分布等价；该原型不支持跨轮/跨请求共享前缀 KV，混合请求的验证也会占用普通请求的执行时间。 |
| 2026 | [DFIP: Decision-Focused Inference Path for System One Models](https://arxiv.org/abs/2610.36804) | arXiv 2026 (preprint; submitted Oct 27; [author reproduction repo](https://github.com/superagent-ai/dfip)) | **[problem]** 短 Boolean/类别任务往往只需一个决策，完整文本生成路径的重复 launch 和不必要输出昂贵。<br>**[gap]** 对弱 eager baseline 的提速不能证明专用决策路径胜过成熟 compiled runtime。<br>**[approach]** 显式选决策 token 的专用路径、优化 replay 并用回退保持输出行为，对 strengthened baselines 做隔离。<br>**[evidence]** [全文](https://arxiv.org/pdf/2610.36804) 表 2–3 短 Boolean 常驻：Decider 比加强后的原生路径快 2.47×，Liquid 对已发布的编译路径仅 1.01×（95% 区间 0.97–1.09）；表 6 另测 Clef 的 1,112 个类别选择全相同，但最大概率差为 0.0129。<br>**[takeaway]** 比较专用决策路径要分开看类别、置信度和阈值决策；[作者逐条结果](https://github.com/superagent-ai/dfip/blob/7b168e45ef34a8a8542400e789161caf66efb0c8/benchmarks/results/strengthened/clef-readout-audit-round-0.json)里 Clef 在 0.10、0.25 阈值各有一次越界，因此类别一致不代表下游决策不变，也不是任务准确率。 |

#### 防御性回归、运行时合同和异常恢复

##### 运行时异常与恢复怎样做回归验证？

**同题辨析** · 历史缺陷统计给常见症状，Ekka 对齐中间激活，M2K 查调用约束，KVGuard 追页归属。回归验收须覆盖异常之后的下一次请求。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [A First Look at Bugs in LLM Inference Engines](https://doi.org/10.1145/3788873) | ACM TOSEM 2026 | **[problem]** 推理引擎的问题会在安装、转换、运行乃至服务负载变化时表现成不同症状。<br>**[gap]** 只统计 crash 或固定版本的 smoke test 会看不见错输出、性能下降和资源累积。<br>**[approach]** 对多个主流推理引擎的已修复记录分阶段标注症状、根因与维护成本。<br>**[evidence]** [期刊全文](https://chenzhenpeng18.github.io/papers/TOSEM26-LLMInference.pdf) 五个引擎共 929 条历史记录：表 3 中 setup 的 136 个症状有 132 个是 crash；表 4 的 158（21.3%）则属于 inference/serving 的算法实现根因标签，一条记录可有多个标签。<br>**[takeaway]** 从历史样本构建阶段分开的回归套件；所选项目的 issue 占比不是未来故障发生率。 |
| 2026 | [Ekka: Automated Diagnosis of Silent Errors in LLM Inference](https://proceedings.mlr.press/v306/gu26q.html) | ICML 2026 | **[problem]** 推理框架常不崩溃却返回偏差，跨两个实现的张量命名和格式不一致让 root cause 难定位。<br>**[gap]** 只比较 final logits 或假定可按相同层名对应，不足以发现最早出现异常的组件。<br>**[approach]** 以近似等价实现为参考，映射组件、对齐中间激活，再将差异约束到嫌疑点。<br>**[evidence]** [会议全文](https://raw.githubusercontent.com/mlresearch/v306/main/assets/gu26q/gu26q.pdf) §5.1–5.2 的 17 个已知静默错误中，每次最多提名 3 个组件，单次正确归因率 80%，五次内 88%；表 3 的 0.84–0.88 则来自另一个 9 例子集的阈值实验。<br>**[takeaway]** pass@1 指一次诊断的候选集包含真实组件，不是“排第一”、修复成功或覆盖全部线上错误。 |
| 2026 | [M2K: Making the Model-Kernel Interface Explicit for Reliable CUDA Kernel Verification](https://arxiv.org/abs/2603.24595) | SOSP 2026 (conference title M2K; early preprint Model2Kernel) | **[problem]** 高性能 CUDA kernel 在真实模型里的张量形状、stride 和 launch 约束跨越 Python、C++ 与设备边界。<br>**[gap]** 脱离 caller 给 verifier 随机 shape，容易遗漏真实路径或保留大量误报。<br>**[approach]** M2K 从 caller 抽取模型到 kernel 的输入合同，并在明确约束内做防御性静态验证。<br>**[evidence]** [全文](https://arxiv.org/pdf/2603.24595) 表 6 同一组 20 个已知缺陷，M2K 的 cuKLEE 后端在实际 vLLM kernel 上识别 15 个，换成简化程序则为 19 个；两列不能互称真实程序覆盖率。<br>**[takeaway]** CI 应连同验证结果保存调用方约束与可覆盖范围；简化程序上的成功不证明原系统安全。 |
| 2026 | [Inside the Trap: A Renewal Law for Prefix-Cache Collapse in LLM Agent Serving](https://arxiv.org/abs/2611.08902) | arXiv 2026 (submitted Nov 6) | **[problem]** Agent 流量中的 cache hit 是随活跃会话改变的内生变量，突发后队列和 KV 反复重算可能长期拖住服务。<br>**[gap]** 用固定 hit ratio 或稳态平均 throughput 解释不了短扰动后的恢复与滞后。<br>**[approach]** 把 cache 状态、会话人口和服务时间写入 renewal model，再用配对重放及客户端 admission 做防御性诊断。<br>**[evidence]** [全文](https://arxiv.org/pdf/2611.08902) 表 1：SGLang 原生池的配对试验中，六次受限组均恢复，六次未受扰对照均稳定；换 Llama 的低负载试验仅 1/3 达到预登记判据，因此机制并非恒成立。<br>**[takeaway]** 分开记录“避免进入退化状态”和“已经退化后恢复”；零命中或短时吞吐高低，都不能单独证明系统已失稳或已恢复。 |
| 2026 | [KVGuard: A KV Cache Safety Checker for LLM Serving Systems](https://arxiv.org/abs/2611.06138) | arXiv 2026 (preprint, Nov 4) | **[problem]** paged KV 元数据需要经 scheduler、cache、worker 和 connector 维持 ownership、初始化和生命周期的一致。<br>**[gap]** 普通设备内存检查只理解物理分配，不理解多请求共享 cache slot 的语义。<br>**[approach]** KVGuard 用 shadow metadata 绑定请求、页和访问状态，作为维护者的调试或 CI sanitizer。<br>**[evidence]** [全文](https://arxiv.org/pdf/2611.06138) 图 6、表 4 的 H100/vLLM：Llama-3.2-1B 的 host+GPU shadow 约为 KV 容量的 0.11%，但 2→24 req/s 时中位 TPOT 为原来的 1.83→3.67 倍；Qwen2.5-14B 对应占比 0.05%、TPOT 为 1.01–1.04 倍。<br>**[takeaway]** 适合作为防御性回归或按需诊断；上线前要以实际模型、负载和 backend 重测开销。 |

### Kernel Benchmarks (10)

先验证 shape、dtype、数值分布和正确性，再按明确的编译与计时边界比较软件基线或硬件下界。

#### 什么算一次真实的算子加速

##### 通过正确性后还有多少内核真正快于强基线？

**同题辨析** · KernelBench 提供分级任务，FlashInfer-Bench 强调实际接口，Verified 提高正确性门槛。报告总题数、正确题数、快题数与尝试预算，避免只看幸存样本。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [SOL-ExecBench: Speed-of-Light Benchmarking for Real-World GPU Kernels Against Hardware Limits](https://arxiv.org/abs/2603.19173) | [NeurIPS 2026（Evaluations & Datasets Track）](https://neurips.cc/virtual/2026/poster/139395) | **[problem]** 生成 CUDA kernel 只要击败过时软件 baseline 就会得高分，即使离实际设备限速很远。<br>**[gap]** 用 PyTorch eager 全部当参照既不稳，也不区分算术、带宽和数据布局障碍。<br>**[approach]** 从真实模型子图建立工作量与硬件上下界、逐形状报告 SOL 分数并验证数值。<br>**[evidence]** [全文](https://arxiv.org/pdf/2603.19173) §6 的 235 个题目上，优化基线的题间 SOL Score 中位数为 0.732；该评分把匹配 scoring baseline 定为 0.5，达到解析硬件下界定为 1。<br>**[takeaway]** 0.732 不是达到 73.2% 峰值 FLOPS：内核可能受带宽限制，硬件下界也不是现有实现的实测时间；比较需固定题目形状分布和设备。 |
| 2025 | [KernelBench: Can LLMs Write Efficient GPU Kernels?](https://proceedings.mlr.press/v267/ouyang25a.html) | ICML 2025 | **[problem]** 生成出的 GPU kernel 可能不编译、不正确或比语义等价的库函数更慢，三者不能合成一个正确率。<br>**[gap]** 只检查输出或只统计跑得过的样本会夸大代码生成的可用性。<br>**[approach]** 按单算子、多算子融合和模型子图等难度分层，以 fast@p 同时计正确性与速度并测 feedback。<br>**[evidence]** [全文](https://raw.githubusercontent.com/mlresearch/v267/main/assets/ouyang25a/ouyang25a.pdf) ICML Table 1：L40S 上 DeepSeek-R1 单次生成，Level 1/2/3 的 fast₁ 相对 PyTorch Eager 为 12/36/2%，换成默认 torch.compile 却是 38/37/2%。<br>**[takeaway]** fast₁ 要求正确且跑得比具名基线快；简单算子上编译后的运行开销可能使它成为更容易击败的基线，不能只报过线题数。 |
| 2026 | [FlashInfer-Bench: Building the Virtuous Cycle for AI-driven LLM Systems](https://proceedings.mlsys.org/paper_files/paper/2026/hash/37e44c4b5321605735be9761f9b758fc-Abstract-Conference.html) | MLSys 2026 | **[problem]** 生产推理 kernel 需要应付 ragged、paged KV 和专家路由，成功优化 GEMM 不能保证其它路径可靠。<br>**[gap]** 只以简单 eager baseline 或 toy shapes 打榜无法看出成熟 FlashInfer backend 的差距。<br>**[approach]** 从真实推理 workload 收集 operator shape/schema，统一验证和派发，分 operator 做同条件 A/B。<br>**[evidence]** [全文](https://proceedings.mlsys.org/paper_files/paper/2026/file/37e44c4b5321605735be9761f9b758fc-Paper-Conference.pdf) MLSys Table 2：GPT-o3 在 GQA paged 上相对 FlashInfer 的峰值/平均分别为 6.1×/2.4×，同一生成方换成 GQA ragged 就是 0.53×/0.38×。<br>**[takeaway]** 页式和变长布局改变结果方向；峰值是单一输入，平均对应测试输入集，均不是接入模型后的吞吐或服务 goodput。 |
| 2026 | [Are LLM-Generated GPU Kernels Production-Ready? A Trace-Driven Benchmark and Optimization Agent (Atrex-Bench)](https://arxiv.org/abs/2607.14541) | arXiv 2026 (preprint) | **[problem]** 生产 trace 的稀有 shape、语义和 dtype 容易使 toy kernel benchmark 的高分失效。<br>**[gap]** 对 torch.compile 加速并不自动优于已投产实现，能运行也可能是框架 fallback 而非目标 DSL。<br>**[approach]** 从实际 kernel 轨迹提取 operation/shape，区分编译、正确、DSL adoption 和相对两个 baseline 的速度。<br>**[evidence]** [全文](https://arxiv.org/pdf/2607.14541) Table 4：30 个 trace-derived 算子的 XPU-A 实验中，GPT-5.5 编译率 100%、正确率 91.1%，相对 torch.compile 的中位速度比为 3.06×，相对部署中的生产 kernel 却只有 0.85×。<br>**[takeaway]** 71.6% 是设备执行时间花在 FlyDSL 的比例，不是通过率；判断是否值得替换，应看现网算子基线和算子真实耗时权重，而非数赢过几个题目。 |
| 2026 | [KernelBench-Verified: Do LLM-Generated Kernels Actually Beat PyTorch?](https://arxiv.org/abs/2607.16241) | arXiv 2026 | **[problem]** 给生成的 GPU kernel 换一套正确性测试，为什么平均加速比也会变？<br>**[gap]** 单一输入分布可能放过错误实现，只对通过题求均值又会隐藏被筛掉的慢题。<br>**[approach]** 以 TF32 PyTorch 计时，四种分布验正确性，每题取五次中最快的正确解；[评分脚本](https://github.com/facebookresearch/kernel_bench_verified/blob/3fdf6fec7372a4d0cb682635f00e7bdcbc55d50e/scripts/generate_leaderboard.py#L356-L362)从 250 题剔除 Level 2 恒零题 23、80、83。<br>**[evidence]** H200 上 GPT-5.5 按[表 1](https://arxiv.org/pdf/2607.16241#page=6)三级重算，正确 243/247（98.4%），快题 131/247（53.0%），[表 3](https://arxiv.org/pdf/2607.16241#page=13)正确题几何平均仅 0.88×。<br>**[takeaway]** [表 6](https://arxiv.org/pdf/2607.16241#page=21)把 Level 1 容差从 10⁻³ 收紧到 10⁻⁴，正确题从 99 降至 83，均值反从 0.90× 升到 1.25×；先在两次都通过的题上配对，别把样本变化当成加速。 |

#### 从新 ISA、DSL 与端侧前提验证泛化

##### 新 ISA、DSL 和端侧后端如何检验泛化？

**同题辨析** · KernelCraft 观察新硬件，TritonGym 改 DSL 条件，AscendKernelGen 看静动态形状，EdgeKernelBench 跨后端。编译通过、数值通过、超过手调分别计分。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [KernelCraft: Benchmarking for Agentic Close-to-Metal Kernel Generation on Emerging Hardware](https://proceedings.mlr.press/v306/nie26c.html) | ICML 2026 | **[problem]** 新 ISA/加速器的内存与执行指令不像 CUDA，Agent 容易在组合 kernel 与工具链处卡住。<br>**[gap]** 只给熟悉 GPU 的高层 API 测试，无法知道 Agent 是否学会真实硬件约束。<br>**[approach]** 在 PLENA、AMD NPU、Coral NPU 及 CPU 上给 ISA/工具接口和分级变体，限预算验证可执行输出。<br>**[evidence]** [全文](https://raw.githubusercontent.com/mlresearch/v306/main/assets/nie26c/nie26c.pdf) ICML Table 5：GPT-5.2 在 PLENA、AMD NPU、Coral NPU 通过 56/100、19/110、35/75 个变体；同一 Softmax 题的五个变体分别过 5、0、4 个。<br>**[takeaway]** 各 ISA/工具链支持的题目不同，分母并不相等；应在共有算子与形状上比较，不能从总通过率推断哪块硬件算得更快。 |
| 2026 | [TritonGym: A Benchmark for Agentic LLM Workflows in Triton GPU Code Generation](https://proceedings.mlr.press/v306/guan26d.html) | ICML 2026 | **[problem]** Triton agent 的比较容易混入不同的工具、验证脚本和反馈预算。<br>**[gap]** one-shot 代码生成并不测接收正确性、profiling 后如何迭代；PyTorch 与专家 Triton 参照也需分开。<br>**[approach]** 提供同一组函数调用和任务规范，按标准集、OOD、DSL 扩展报告编译/正确性与相对 oracle 的时延。<br>**[evidence]** [全文](https://raw.githubusercontent.com/mlresearch/v306/main/assets/guan26d/guan26d.pdf) ICML Table 1：跨任务 one-shot 的平均 Pass@1/Perf@1 为 32.8%/0.292，AlphaEvolve 流程为 42.3%/0.346；后者在交付候选前已用多轮搜索反馈。<br>**[takeaway]** Perf@K 取 K 个候选中最快正确解的「参考时长/候选时长」，全错记零；总均值不等于成功子集的平均速度，比较生成策略还要同时报搜索预算。 |
| 2026 | [AscendKernelGen: LLM-Driven Kernel Generation for NPUs](https://aclanthology.org/2026.findings-acl.1533/) | ACL Findings 2026 (NOT ACL Main) | **[problem]** 低层 Ascend kernel 不仅要编译，还要正确处理 tiling、存储与动态 shape 后才有速度。<br>**[gap]** 用通用代码模型或只给编译反馈不够保证数值正确，也可能看不见复杂算子的吞吐。<br>**[approach]** NPUKernelBench 分难度和静/动态 shape；SFT/RL 组合把正确与工程反馈纳入生成评估。<br>**[evidence]** [全文](https://aclanthology.org/2026.findings-acl.1533.pdf) Findings Table 2：在 Qwen3-32B 经 SFT+RL、相同 pass@10 预算下，Level 2 的编译/执行通过率为 95.49%/64.28%，Level 3 则为 61.12%/1.67%。<br>**[takeaway]** Level 2 对厂商基线报 1.86×，但 Level 3 对应栏为 0.00×；高编译率尚未跨过执行门槛，不是复杂 Ascend 算子已普遍超过库实现。 |
| 2026 | [EdgeKernelBench: Unified LLM-Driven Kernel Generation for Edge Backends](https://arxiv.org/abs/2610.24648) | arXiv 2026 (preprint; Oct 17; [benchmark/source](https://github.com/pillor9/EdgeKernelBench)) | **[problem]** 边缘 CPU、CUDA、OpenCL 设备的编译和并行约束不同，高层语义相同不表示后端都能生成有效 kernel。<br>**[gap]** 只与一个 untuned reference 比，会把 TVM 搜索能力或者设备差异错归 Agent。<br>**[approach]** 用相同语义任务跨三个 backend，固定一轮生成并对 tuned TVM、MNN、TensorRT 分别报表。<br>**[evidence]** [全文](https://arxiv.org/pdf/2610.24648) Table 1 相对 tuned TVM 的最高 Fast@1 从 L1 的 51.0%（GPT-5.6-sol/CUDA）变为 L2 的 16.2%（Gemini-3.7-Flash/OpenCL）、L3 的 4.0%（CUDA），且各后端可运行题集不同。<br>**[takeaway]** 这是一组按层级选出的最佳值，并非同一模型、设备一路退化的受控曲线；跨架构泛化应在共同可运行的任务上分别报编译、正确和加速。 |

#### 通信正确性与性能必须在同一拓扑验收

##### 通信怎样在同一拓扑同时验收正确性与性能？

**同题辨析** · CommBench 需要全部参与者共同通过。固定 rank、消息大小与互连，分开报告正确率和正确子集上的耗时，质量加权分数不能换算成服务吞吐。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [CommBench: Can LLMs Write Correct and Efficient GPU Communication Code?](https://arxiv.org/abs/2608.04450) | arXiv 2026 (preprint) | **[problem]** GPU collective 和设备端并发代码可能语法正确但同步、资源或性能不达标。<br>**[gap]** token 级代码质量或同一 NCCL 常规题不能覆盖 specialised library 和跨 rank 语义。<br>**[approach]** 统一多种 GPU 通信任务的参考、可执行正确性和质量加权指标，单独报告重试成本。<br>**[evidence]** [全文](https://arxiv.org/pdf/2608.04450) Table 2 的 101 个任务中，GPT-5.5 的 PASS 为 57.4%，正确且达到任务参考性能至少 95% 的 PASS+Good 为 30.7%；只对通过任务取几何均值，速度比是 0.813×。<br>**[takeaway]** 0.813× 不能代表全部题目的集群吞吐；通信策略要同时固定 rank 数、拓扑和消息尺寸，分别看正确通过率与同配置实测性能。 |
