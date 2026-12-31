# Technical Topics

[← 首页](../README.md) · [研究前沿](../frontiers/README.md) · [企业档案](../organizations/README.md) · [上游与研究组](../communities/README.md) · [离线阅读](../CURATION.md#离线同题比较)

**从执行问题进入。** 工业实现页沿 vLLM、vLLM-Ascend 查源码选择、回退和企业对照。组织与平台页给出公开项目、[固定版本](#固定实验平台)和可验证的假设。论文页按机制分册，保留同题对照、问题速查与证据限制。每篇论文只有一个完整条目。

**查工程对照。** 远端命中后请求仍在等，先看[中国团队的路由与状态交接](../organizations/china-engineering.md#路由与状态交接)，再用[全球实验室的回放与诊断工具](../communities/research-labs.md#回放与诊断)检查时间戳和模拟假设。不同引擎的接受率难以对齐时，对照[投机解码计数](../organizations/global-engineering.md#投机解码计数)。核对请求是否同时达标时，查[社区地图的压测与计分](../communities/engineering-map.md#压测与计分)。实验记录沿用[固定平台](#固定实验平台)的版本与指标口径。

The research inventory contains **1181 source-curated papers across 44 engineering directions and 267 questions**, plus 31 historical foundations and 4 topic-specific surveys relocated from the homepage. Counts of older review batches are historical.

| 专题 | 论文 | 方向 | 执行问题与阅读层 |
|---|---:|---:|---|
| [算子与编译](kernels-compilers.md) | 160 | 6 | 请求走到哪个 attention 后端，为什么没有命中融合路径？ [核对真实调度](kernels-compilers/industry.md#trace-the-dispatch-before-optimizing-a-kernel)<br>[工业实现](kernels-compilers/industry.md) · [组织与平台](kernels-compilers/platform.md) · [研究问题](kernels-compilers/papers/README.md) |
| [KV 与上下文](kv-cache-memory.md) | 206 | 6 | 前缀明明命中，为什么还不能交给 attention？ [追踪一个请求](kv-cache-memory/industry.md#start-here-follow-one-request)<br>[工业实现](kv-cache-memory/industry.md) · [组织与平台](kv-cache-memory/platform.md) · [研究问题](kv-cache-memory/papers/README.md) |
| [解码加速](decoding-acceleration.md) | 140 | 5 | 一轮提议、验证、提交，哪一步吃掉了收益？ [定位每轮瓶颈](decoding-acceleration/papers/README.md#find-the-paper-by-the-failing-part-of-the-round)<br>[工业实现](decoding-acceleration/industry.md) · [组织与平台](decoding-acceleration/platform.md) · [研究问题](decoding-acceleration/papers/README.md) |
| [量化与压缩](quantization-compression.md) | 74 | 6 | 低比特权重减少了访存，实际乘法变了吗？ [核查量化路径](quantization-compression/industry.md#quantization-diagnosis)<br>[工业实现](quantization-compression/industry.md) · [组织与平台](quantization-compression/platform.md) · [研究问题](quantization-compression/papers/README.md) |
| [MoE 与稀疏执行](moe-sparse-execution.md) | 112 | 4 | 最慢的 rank 卡在路由、交换、专家计算还是历史状态选择？ [诊断慢层](moe-sparse-execution/industry.md#diagnose-a-slow-moe-layer)<br>[工业实现](moe-sparse-execution/industry.md) · [组织与平台](moe-sparse-execution/platform.md) · [研究问题](moe-sparse-execution/papers/README.md) |
| [运行时与调度](runtime-scheduling.md) | 190 | 6 | 一个批次里的等待来自排队、预算还是执行形状？ [追踪一个批次](runtime-scheduling/industry.md#source-lab-follow-a-batch-not-just-the-token-budget)<br>[工业实现](runtime-scheduling/industry.md) · [组织与平台](runtime-scheduling/platform.md) · [研究问题](runtime-scheduling/papers/README.md) |
| [分布式与分离式服务](distributed-serving.md) | 165 | 5 | 谁持有状态，谁承担阶段交接的等待？ [定位关键阶段](distributed-serving/industry.md#locate-the-bottleneck-before-choosing-a-parallelism-strategy)<br>[工业实现](distributed-serving/industry.md) · [组织与平台](distributed-serving/platform.md) · [研究问题](distributed-serving/papers/README.md) |
| [评测与系统分析](benchmarking-analysis.md) | 134 | 6 | 压测复现了目标流量吗？哪个延迟指标能说明用户体验？ [划定测量边界](benchmarking-analysis/industry.md#overview--principles)<br>[工业实现](benchmarking-analysis/industry.md) · [组织与平台](benchmarking-analysis/platform.md) · [研究问题](benchmarking-analysis/papers/README.md) |
| **Total** | **1181** | **44** | |

[先看一条跨专题路径](#同一段前缀换了副本还能省下什么) · [前沿工业实现](../frontiers/industry.md) · [前沿回放与实验](../frontiers/platform.md) · [前沿问题](../frontiers/papers/README.md)

## SAGE 剖析入口

[专题目录](https://workbench.sage.org.ai/#/topics)用于追机制、找反例，[负载分析](https://workbench.sage.org.ai/workloads/index.html)用于检查观测单位、数据覆盖和 benchmark 是否代表目标场景。先从对应专题进原论文和源码，再更新 Awesome 的判读与对照；不把分析摘要当成新的原始实验。

| Awesome 问题入口 | SAGE 对应剖析 |
|---|---|
| [Decode](decoding-acceleration.md) | [推测解码](https://workbench.sage.org.ai/#/topics/speculative-decoding) |
| [KV](kv-cache-memory.md) | [KV 复用](https://workbench.sage.org.ai/#/topics/kv-reuse)、[驱逐](https://workbench.sage.org.ai/#/topics/kv-eviction)、[稀疏 KV](https://workbench.sage.org.ai/#/topics/sparse-kv) |
| [量化](quantization-compression.md) | [KV Cache 量化](https://workbench.sage.org.ai/#/topics/kv-quantization)，不代替权重与激活量化的独立证据 |
| [Runtime](runtime-scheduling.md) | [ACLGraph](https://workbench.sage.org.ai/#/topics/aclgraph)、[面向 SLO 的执行](https://workbench.sage.org.ai/#/topics/slo-inference-execution) |
| [Kernel](kernels-compilers.md) | [算子优化](https://workbench.sage.org.ai/#/topics/operator-optimization)、[流水线优化](https://workbench.sage.org.ai/#/topics/pipeline-reordering) |
| [MoE](moe-sparse-execution.md) | [分布式并行](https://workbench.sage.org.ai/#/topics/distributed-parallel-optimization)中的专家计算与通信，另核专家路由与容量 |
| [分布式](distributed-serving.md) | [分布式并行](https://workbench.sage.org.ai/#/topics/distributed-parallel-optimization)、[控制面](https://workbench.sage.org.ai/#/topics/distributed-inference-control-plane)、[P/D 分离](https://workbench.sage.org.ai/#/topics/pd-disaggregation) |
| [Benchmark 与系统分析](benchmarking-analysis.md) | [推理优化定位](https://workbench.sage.org.ai/#/topics/inference-diagnosis)、[SLO 请求回放](https://workbench.sage.org.ai/#/topics/slo-inference-execution)、[负载分析](https://workbench.sage.org.ai/workloads/index.html) |
| [前沿](../frontiers/README.md) | [推理引擎自进化](https://workbench.sage.org.ai/#/topics/rsi) |

### 三层怎么对照

1. **上游资源**解释特定版本怎样执行：官方文档、源码、调用与回退。一个 PR 合并不代表固定实验平台已装上。
2. **组织资源**覆盖 [IntelliStream](https://github.com/intellistream) 和 vLLM-HUST 的公开实现、实验与孵化课题。先看方法与宿主条件，再核对实际触发和负结果。
3. **研究问题**用对应专题的「同题对照／问题速查」检验机制与证据；没有同负载消融时保留为假设，不把 MOD 的局部或历史结果当上游基线。

### vLLM-HUST 公开项目

按问题读各专题的「组织资源」。先从[官网目录](https://vllm-hust.sage.org.ai/plugins.html)或 [SAGE 项目卡](https://workbench.sage.org.ai/#/group-mods)查适配、生命周期和证据，再沿可公开访问的[组织仓库](https://github.com/orgs/vLLM-HUST/repositories)核查代码；私有实现只链接正式公开卡片或报告。表内也收研究原型、负结果和评测工具。安装、路径触发和端到端收益分别核对。

| 入口 | 公开资源 |
| --- | --- |
| 运行基座 | [vLLM](https://github.com/vLLM-HUST/vllm-hust)、[vLLM Ascend](https://github.com/vLLM-HUST/vllm-ascend-hust)、[SGLang](https://github.com/vLLM-HUST/sglang-hust)、[Production Stack](https://github.com/vLLM-HUST/production-stack-hust)、[Triton Ascend](https://github.com/vLLM-HUST/triton-ascend-hust)、[vLLM Metal](https://github.com/vLLM-HUST/vllm-metal-hust) |
| 扩展接入 | [Extension Manager](https://vllm-hust.sage.org.ai/plugins.html#vllm-hust-extension-manager)、[扩展模板](https://github.com/vLLM-HUST/extension-template)、[MOD 模板](https://github.com/vLLM-HUST/vllm-hust-mod-template)、[补丁模板](https://github.com/vLLM-HUST/patch-plugin-template)、[Ascend 环境管理](https://github.com/vLLM-HUST/ascend-runtime-manager) |
| 实验与协作 | [负载与评测](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks)、[组织文档](https://github.com/vLLM-HUST/vllm-hust-docs)、[开发入口](https://github.com/vLLM-HUST/vllm-hust-dev-hub)、[工作台](https://github.com/vLLM-HUST/vllm-hust-workstation)、[推理引擎导读](https://github.com/vLLM-HUST/intro-to-llm-inference-engines) |

多轮 Agent 可以沿 [程序准入](runtime-scheduling/platform.md#组织资源--公开-mod) → [副本与交接](distributed-serving/platform.md#组织资源--公开-mod) → [前缀恢复](kv-cache-memory/platform.md#组织资源--公开-mod) → [任务回放](benchmarking-analysis/platform.md#组织资源--公开-mod) 串读。

## 固定实验平台

**[vLLM `v0.32.0`](https://github.com/vllm-project/vllm/tree/5df63a7203cdb9328d824a27b682e77c7b9928be) + [vLLM-Ascend `v0.32.0rc1`](https://github.com/vllm-project/vllm-ascend/tree/24487f4f48ee99cf45d86d1c504e645549b8c1ef)** 是八个专题共用的源码基线，插件为候选版。硬件基准是 [Ascend 910B2（A2）](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/device/hardware.py#L25-L58)。950 走 A5 的设备分支。论文、企业和公开 MOD 的结果保留原环境。

[官方兼容矩阵](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/community/versioning_policy.md#L20-L26)列出 Python 3.10–3.12、CANN 9.2.1、PyTorch 2.10.0、torch_npu 2.10.0.post7、Triton Ascend 3.6.0.post2 和 Mooncake 0.3.14.rc1。后两项按实际路径记录。[发布说明](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/user_guide/release_notes.md#L3-L12)按模型、精度和设备列出部署范围。MiniMax-M3.1-Flash 只列 A3 和 950DT，不能从草稿选核分支推断 A2 能部署整模。

**更换软件版本时怎么比？** 在同一批 910B2 上另记两仓提交、镜像和驱动，先重跑原生对照。Ascend [主线快照的 CI 对照标签](https://github.com/vllm-project/vllm-ascend/blob/3f890258a62f558a234ab4d8b8c9bd4c1223eb41/.github/vllm-release-tag.commit)指向 Core `v0.36.0`，[主线任务另锁提交](https://github.com/vllm-project/vllm-ascend/blob/3f890258a62f558a234ab4d8b8c9bd4c1223eb41/.github/workflows/scripts/resolve_vllm_refs.py#L84-L88)。同一快照的[发布矩阵](https://github.com/vllm-project/vllm-ascend/blob/3f890258a62f558a234ab4d8b8c9bd4c1223eb41/docs/source/community/versioning_policy.md#L20-L28)列到 `v0.35.0rc1`。复查时也要锁定压测客户端版本。

| 专题与固定版本入口 | 要验证的假设 |
|---|---|
| [算子与编译](kernels-compilers/platform.md#固定平台实验) | 图档位相同，实际执行的 attention 分支相同吗？ |
| [KV 与上下文](kv-cache-memory/platform.md#固定平台实验) | 前缀命中后，哪个时刻才有可读的状态？ |
| [解码加速](decoding-acceleration/platform.md#固定平台实验) | 每轮多提交的 token 能否抵消验证成本？ |
| [量化与压缩](quantization-compression/platform.md#固定平台实验) | 换权重格式后，linear 里真正执行哪种乘法？ |
| [MoE 与稀疏执行](moe-sparse-execution/platform.md#固定平台实验) | 慢在专家分布，还是当前通信路径的开销？ |
| [运行时与调度](runtime-scheduling/platform.md#固定平台实验) | 调度 token 数相同，为什么设备时间仍不同？ |
| [分布式与分离式服务](distributed-serving/platform.md#固定平台实验) | 相同设备预算下，阶段隔离能否覆盖交接等待？ |
| [评测与系统分析](benchmarking-analysis/platform.md#固定平台实验) | 客户端排队改变了哪个达标指标？ |

### 验证范围

61 组重点对照的末栏都给出一个验证方法。标签说明**该方法能检验什么**，不表示已跑完实验，也不表示框架直接实现了论文。

- **本版观测（20 组）**　用固定版已支持的路径、日志或插桩回答局部问题。先确认模型、设备、开关和实际命中次数。若从未触发，记录拦截条件和实际路径。
- **代理实验（18 组）**　改输入、回放轨迹或计算界限，检验一个必要条件。例如给热副本逐步加压，找前缀收益何时消失。在线路由器能否选对还需另测。
- **额外条件（23 组）**　列明缺少的权重、算子、硬件、遥测或外部系统。区分启动拒绝、执行中回退与触发后无收益，缺测项留空。

### 一次对照要留下什么

1. **实验条件**　锁定两仓提交、实际软件包和补丁、模型与 tokenizer 修订、精度、设备拓扑、并行轴、图模式、runner、到达轨迹和缓存冷热。两组只改一个因素，分别预热，交错重复。`bench serve` 的[就绪检查和预热](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L843-L919)若开启都会使用首条输入，测冷前缀时设 `--ready-check-timeout-sec 0 --num-warmups 0`，另用不共享前缀的请求预热。
2. **执行证据**　先取无采集稳态窗口，再用同条件 trace 按请求、尝试、步和 rank 核对调度、算子、通信与回退。未指定 `VLLM_USE_V2_MODEL_RUNNER` 时，普通文本基线默认走 V2，[`ngram` 或独立 `draft_model`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/mrv2_utils.py#L68-L132) 默认走 V1。若图模式或 runner 也变了，报告组合效应。跨机先核对钟差，重叠区间只计一次。
3. **判断依据**　逐请求核对完成、质量和各项 SLO。拒绝、漏发、失败、未完成分列，重试最多计一次达标，成本全计。开环按计划请求数算联合达标率，闭环另按启动的会话追踪中断和未触发的后续轮次。达标吞吐用联合达标请求数除以观测秒数，写明截止与排空规则。另报延迟分布、输出量和轮间波动，分开比较固定工作量与扩容收益。

**流式请求何时算成功？** `/v1/completions` 分记计划到达、客户端创建任务、请求函数起点、首次非空 `choices` 和首次可见文字。[`queue_times`](benchmarking-analysis/platform.md#固定平台实验) 只覆盖创建任务前打点到请求函数起点。[0.32 客户端](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/lib/endpoint_request_func.py#L224-L289)在 HTTP 200 下先收到 `choices`、再收到 `error` 并正常结束时，仍会计成功。[0.36 客户端](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/vllm/benchmarks/lib/endpoint_request_func.py#L275-L319)收到此错误会计失败。两版都要另查结束原因与 `[DONE]`，可设 `return_token_ids=true` 核对实际交付的 ID。

**引擎从何时计时？** 保留统计并启用 `--enable-per-request-metrics`，单提示、`n=1` 的流式请求设 `stream_options.include_usage=true`，读取[末次 usage 分片的 `metrics`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/openai/completion/serving.py#L458-L488)。`queue_time_ms` 从入队到首次调度，[`time_to_first_token_ms`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/generate/base/serving.py#L60-L82) 从首次调度到首批输出。设备耗时另看 trace。0.32 客户端需另存原始事件，0.36 开 `--save-result --save-detailed` 后的[服务端明细](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/vllm/benchmarks/lib/endpoint_request_func.py#L114-L129)用秒，缺测不可填零。

### 先在一张卡上校准前缀命中

准备好 Qwen3-0.6B 权重，把下段保存为脚本，在装好固定版软件的单张 910B2 上串行运行。只测单个全注意力组的自动前缀缓存（APC），关闭投机和外部连接器。最后一次只换缓存盐。

```python
from vllm import LLM, SamplingParams, TokensPrompt

if __name__ == "__main__":
    llm = LLM(model="Qwen/Qwen3-0.6B", max_model_len=2048,
              enable_prefix_caching=True, enforce_eager=True)
    b = llm.llm_engine.vllm_config.cache_config.block_size
    size = 4 * b
    params = SamplingParams(temperature=0, max_tokens=1)
    for n, salt in [(size, "a"), (size, "a"), (size + 1, "a"), (size + 1, "b")]:
        prompt = TokensPrompt(prompt_token_ids=[42] * n, cache_salt=salt)
        out = llm.generate([prompt], params, use_tqdm=False)[0]
        print(b, n, out.num_cached_tokens, out.outputs[0].token_ids)
```

按源码推导，普通 Qwen3 开启 APC 或分块预填充时，Ascend [把块长设为 128](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/utils.py#L1453-L1473)。[单组匹配粒度](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/kv_cache_utils.py#L824-L846)也随之改变。[本地查找](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/kv_cache_manager.py#L289-L300)给 logits 留一个位置。全部前缀驻留时，长为 `n` 的输入至多命中 `(n - 1) // b * b` 个 token。若从空缓存开始且无驱逐，四次应为 **0、384、512、0**。末次[换盐](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/kv_cache_utils.py#L642-L657)后同输入仍须核对输出。迁移 [KV 专题](kv-cache-memory/platform.md#固定平台实验)的整页对照时，页长从 16 变成 128，输入要从 64→65 换成 512→513，原来的两个输入都不够一页。

## 阅读与对照入口

<a name="按问题找论文"></a>

论文的问题分类、代表工作和同题对照只在各专题内维护，从页首专题表进入。下方只保留跨专题的工程判读，不另建论文问题目录。

### 跨专题的六个判断

下表用假设值解释判断方法，带出处的对照保留原实验条件。不同论文的峰值不相乘，也不据此推断企业采用了某篇论文。

| 现场现象 | 先看什么，再看什么 | 何时需要改变判断 |
|---|---|---|
| 前缀命中增加，首字却变慢 | [KV 修补和恢复](kv-cache-memory/papers/README.md#同题对照) → [路由与前端](runtime-scheduling/papers/README.md#同题对照) → [评测时钟](benchmarking-analysis/papers/README.md#同题对照) | 命中省 40 ms，额外排队 25 ms、未被覆盖的读回 20 ms，则仍慢 5 ms。先查状态有效性，再比可用时间。若从请求函数起点算更快，从计划到达算却更慢，检查客户端积压。 |
| 接受长度变高，服务吞吐下降 | [树与预算](decoding-acceleration/papers/README.md#同题对照) → [专家交换](moe-sparse-execution/papers/README.md#同题对照) → [有效输出](benchmarking-analysis/papers/README.md#同题对照) | 同一请求平均每轮提交 3→4 token、轮时 12→18 ms，解码速率反而从 250 降到约 222 tok/s。这个比值不是服务吞吐。先按相同验证树比较图填充，再按相同验证行核对专家交换；最后在相同到达流与 SLO 下复核达标请求数。[单 H100 NVL 的 Qwen4 A/B](benchmarking-analysis/papers/02-efficiency-1.md#投机接受率何时无法预测速度)便出现同一并发下吞吐收益变号；负载的接口、思考模式、输出约束也变了，不能从中挑一个当作原因。 |
| 显存省了一半，逐步时延不变 | [表示与计算](quantization-compression/papers/README.md#同题对照) → [解包与融合](kernels-compilers/papers/README.md#同题对照) → [每步活跃页](kv-cache-memory/papers/README.md#同题对照) | 先固定 batch，记录实际读字节与转换时间。若只有扩大 batch 后吞吐才升，结论落在容量。若稀疏读的活跃页已封顶，继续压冷页通常不会等比降低 TPOT。 |
| P/D 拆开后首字快，第二个 token 卡住 | [状态交接](distributed-serving/papers/README.md#同题对照) → [阶段分配](runtime-scheduling/papers/README.md#同题对照) → [联合达标](benchmarking-analysis/papers/README.md#同题对照) | 若 P 先向用户出字，查末页就绪和 D 首步。若按固定版示例只转发 D 的流，首次交接已在客户端 TTFT 内，后续停顿另查 D 端等待、步时与分片。100 条请求首字和间隔各 95 条达标，交集可低至 90 条。 |
| 工具调用变多，GPU 利用率下跌 | [程序依赖](runtime-scheduling/papers/README.md#问题速查) → [等待时保留状态](kv-cache-memory/papers/README.md#问题速查) → [工作流归因](benchmarking-analysis/papers/README.md#问题速查) | 按会话分开外部阻塞、可提前执行和已就绪排队。两个并行工具各耗 3 秒和 5 秒，若无额外依赖，汇合等待为 5 秒。优化较短分支可能毫无收益。 |
| 自动生成的算子跑分快，引擎没有收益 | [算子替换](kernels-compilers/papers/README.md#同题对照) → [正确性门槛](benchmarking-analysis/papers/README.md#同题对照) → [运行时形状](runtime-scheduling/papers/README.md#问题速查) | 先核对实际 dispatch、隐藏形状、批不变性、回退和整步占比。单核占原时长 20%，即使快 4 倍，其余不变，整步最多约 1.18 倍。 |

### 同一段前缀换了副本，还能省下什么？

1. **先分开本地命中与外部恢复。** 按[单卡卸载实验](kv-cache-memory/platform.md#固定平台实验)另配 [`OffloadingConnector`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/tests/e2e/pull_request/one_card/test_cpu_offloading.py#L153-L193)，每个 chunk 一页。两组各预热四页，确认写回后重放 512 token，本地最多命中三页。省略 `kv_transfer_params.max_load_tokens` 时若成功恢复末页，仍须算最后一个位置。置零仍可写回，预期补算 128 个位置。逐请求核对 H2D 字节、补算量和首字。
2. **再查请求去了哪里。** [SWE 闭环](https://github.com/vLLM-HUST/swe-prefix-reuse/blob/ef43ced21e870e2faa1122f89f831ddf39443bf6/src/swe_prefix_reuse/runner.py#L121-L157)把各组自己的输出 ID 带入续轮。先[冻结历史和到达时刻](runtime-scheduling/papers/README.md#同题对照)隔离路由，再用闭环查输入分叉与续轮到达，解题质量另测。[客户端](https://github.com/vLLM-HUST/swe-prefix-reuse/blob/ef43ced21e870e2faa1122f89f831ddf39443bf6/src/swe_prefix_reuse/client.py#L84-L103)发送的 `X-Correlation-ID` 不会触发 Ascend 示例代理的会话亲和。两个预填充实例（P）都开 APC。每个会话固定 `cache_salt` 和 [`X-Session-Id`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/examples/disaggregated_prefill_v1/load_balance_proxy_server_example.py#L1079-L1086)，分别关闭、开启 `--enable-prefill-affinity`，记录 P 是否改选。[代理重建请求头](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/examples/disaggregated_prefill_v1/load_balance_proxy_server_example.py#L848-L870)，不透传 `X-data-parallel-rank`，[解码端（D）另按负载选址](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/examples/disaggregated_prefill_v1/load_balance_proxy_server_example.py#L991-L1025)。
3. **最后查 D 真正拿到了什么。** P 和 D 都开 `--enable-prompt-tokens-details`。[固定版代理](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/examples/disaggregated_prefill_v1/load_balance_proxy_server_example.py#L1179-L1219)可把 P 的 `cached_tokens` 写进 D 的响应，[P 缺数时填 0](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/examples/disaggregated_prefill_v1/load_balance_proxy_server_example.py#L172-L189)，事件拆包或合包也可能原样透传。[分离部署](distributed-serving/platform.md#固定平台实验)分端记录本地命中、所需页、实传载荷与实际写入。按 rank 追到最后所需页可读、D 获调度和首次输出。单列失败和重算。

**代理会转发错误吗？** 可在 CPU 上给示例代理回放三个独立的 SSE 分片。首个 `choices` 之后，若第二片只有 `error`，代理会[访问空的 `choices[0]`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/examples/disaggregated_prefill_v1/load_balance_proxy_server_example.py#L1199-L1208)，[记录异常并结束流](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/examples/disaggregated_prefill_v1/load_balance_proxy_server_example.py#L1255-L1271)。第三片 `[DONE]` 到不了客户端。此时两个版本都可能计成功。另测 ID 列表作 `prompt` 时的 [`recomputed` 重试](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/examples/disaggregated_prefill_v1/load_balance_proxy_server_example.py#L1220-L1242)，列表与文本相加会在重新选址前报错。

**如何复算实际传输量？** 在 [RIDE PPD 仓库根目录](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/68dc3957cbc341092abdc85c31b4284d6e7f8f2f/ride-ppd/README.md#L5-L16)运行 `python3.11 -B ride-ppd/reproduce.py --dest ./ppd-tables`。[ShareGPT 回放](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/68dc3957cbc341092abdc85c31b4284d6e7f8f2f/results/2026-12-28-ride-ppd/README.md#L71-L77)用四张 910B2、Qwen2.5-14B-Instruct BF16、2P2D 和共享限速 1 Gbit/s 的单机 TCP。

在输出的 `by_request.csv` 按 `session,turn` 配对[整段 PD 与只传缺失的 PD](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/68dc3957cbc341092abdc85c31b4284d6e7f8f2f/results/2026-12-28-ride-ppd/README.md#L35-L47)（`stable1r000`、`cutshare000`）。452 对请求的 `D_hit`、`D_work` 和 `written_bytes` 逐条相同。按[每个位置 196608 字节](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/68dc3957cbc341092abdc85c31b4284d6e7f8f2f/ride-ppd/ride_ppd/common.py#L10-L31)计算，整段多发了 D 已命中的 269824 个位置和每条请求由 D 自算的末位置。[载荷](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/68dc3957cbc341092abdc85c31b4284d6e7f8f2f/ride-ppd/details.py#L12-L39)列 `bytes` 的总差为 `(269824 + 452) × 196608 = 53138423808` 字节。该对照[要求历史整块仍在](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/68dc3957cbc341092abdc85c31b4284d6e7f8f2f/results/2026-12-28-ride-ppd/traffic.md#L58-L68)，未测驱逐后补发。

**路由相同，后续输入还相同吗？** 同一归档的 [Static 与 Dynamic](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/68dc3957cbc341092abdc85c31b4284d6e7f8f2f/results/2026-12-28-ride-ppd/tables/heldout_match.csv) 在 352 次续轮都选 D。按上述键配对 `results/2026-12-28-ride-ppd/raw/out/` 下 `stable1r001` 和 `stable1r002` 的 `requests.jsonl.gz`，比较[输入和输出 ID 摘要](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/68dc3957cbc341092abdc85c31b4284d6e7f8f2f/ride-ppd/ride_ppd/client.py#L96-L103)。452 对中，`prompt` 和 `seed` 都相同的只有 153 对，其中 94 对 `answer` 不同。其余 299 对输入已分叉。温度 0.8 下固定生成长度仍需检查历史，不能把输出差异归给路由。回放使用[当时的开发版本](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/68dc3957cbc341092abdc85c31b4284d6e7f8f2f/ride-ppd/SNAPSHOTS.md#L1-L11)。

### 同一问题，企业和上游分别改了哪一层

从左侧进入论文对照，点机构名称查看仓内档案及其第一方出处。这里比较公开处理方式，未据相似机制推断合作关系或生产采用。

| 工程问题 | 一条公开路径 | 另一条公开路径 | 不能跳过的验证 |
|---|---|---|---|
| [算子由谁选中](kernels-compilers/papers/README.md#同题对照) | [AMD](../organizations/AMD.md) 的 ATOM 以 AITER 为基础，编译集成决定可生成哪些核。 | [xLLM](../organizations/JDCloud.md) 的 H3 RainFusion 在 910B2 先验网格、步数与重排容量；仅打开稀疏开关仍可能走 dense。 | 固定真实 shape 和后端，记录编译结果、实际命中率及整段投影时间。库里有实现并不证明服务走到了它。 |
| [缓存命中能观察到什么](kv-cache-memory/papers/README.md#同题对照) | [Anthropic](../organizations/Anthropic.md) 分开报写入与读取，批内并发请求未必赶得上复用。 | [OpenAI](../organizations/OpenAI.md) 用已计入的 cached tokens 观察前缀复用，新增后缀仍有成本。 | [Claude Messages](https://platform.claude.com/docs/en/build-with-claude/prompt-caching#tracking-cache-performance) 的输入总量是未缓存、写入、读取三项之和；[OpenAI Responses](https://developers.openai.com/api/docs/guides/prompt-caching) 的 `input_tokens` 已含缓存读写；支持 `prompt_cache_options` 的模型将 30 分钟升级到 12 小时的 token 计为写，不计入 `cached_tokens`。计费读比下降不等于更多 KV 重算，也不能定位物理驻留。 |
| [投机加速在哪一层成立](decoding-acceleration/papers/README.md#同题对照) | [Google](../organizations/Google.md) 的经典工作给出保持目标分布的草拟和验证方法。 | [MiniMax M4](../organizations/MiniMax.md) 用 rollout 实际起草锚点训练草稿（[技术报告 Fig. 27](https://github.com/MiniMax-AI/MiniMax-M4/blob/d9eb072eccf724f68ad96c53d0a57cd887d4843c/docs/MiniMax_M4_Technical_Report.pdf) 比的是 RL 中的接受长度，含 bonus token）；[DeepSeek 的 DeepInfer](../organizations/DeepSeek.md) 则在 [Ascend 设备端](https://github.com/deepseek-ai/DeepInfer/blob/68f0edbe7f273b2465303b014a5b763b0d3643df/deepinfer/model_executor/layers/tilelang_ops/asc/schedule_mtp_varlen.py#L48-L106) 按累乘置信度分配验证预算。两者是不同的系统与杠杆。 | 分布保证、连续接受长度、每轮耗时分别核查。算法证明无法代替指定负载的线上吞吐。 |
| [低位权重如何变成执行](quantization-compression/papers/README.md#同题对照) | [腾讯](../organizations/Tencent.md) 的 AngelSlim 提供 PTQ、QAT、蒸馏与部署工具。 | [华为](../organizations/Huawei.md) 相关的 ModelSlim 导出、vLLM-Ascend 装载和 CANN 算子各有支持边界。 | 对照相同层的导出表示、加载后的权重布局及实际乘法类型。工具能导出不代表设备原生执行。 |
| [专家通信算到哪里结束](moe-sparse-execution/papers/README.md#同题对照) | [DeepSeek](../organizations/DeepSeek.md) 公开了不同互连上的 DeepEP 实现，dispatch 与 combine 有明确的缓冲区接口。 | [MiniMax M4](../organizations/MiniMax.md) 让多个 attention rank 的微批进入固定宽度的专家组并用 INT8 combine；[技术报告 §3.3.3、Fig. 12](https://github.com/MiniMax-AI/MiniMax-M4/blob/d9eb072eccf724f68ad96c53d0a57cd887d4843c/docs/MiniMax_M4_Technical_Report.pdf) 的 EP16/EP32 交叉点是归一化模型，不是实测。 | 统一每 rank 的远端字节、聚合等待和收尾时间。更快的裸传输可能需要更长的等批时间。 |
| [请求应该发到哪一台](runtime-scheduling/papers/README.md#同题对照) | [百度](../organizations/Baidu.md) FastDeploy 将路由、引擎内资源分配和缓存传输拆到不同组件。 | [阿里](../organizations/Qwen-Alibaba.md#rtp-llm--reports-and-historical-code) RTP-LLM 原仓库在 12 月 30 日返回 404，路由与状态管理见[作者报告](https://arxiv.org/abs/2611.00967)。BladeLLM 与 PAI-EAS 分属引擎和托管层。 | 同一托管产品可以承载不同引擎。要记录运行版本、实例选择、准入和复制完成时刻。 |
| [分离后如何交付状态](distributed-serving/papers/README.md#同题对照) | [Cloudflare 的 Infire](../organizations/Cloudflare.md) 用 Mooncake Transfer Engine 在 P、D 的不同 TP/PP 布局间搬 KV；[Mooncake](../organizations/Moonshot-Kimi.md) 的对象存储是另一个接口。 | [华为](../organizations/Huawei.md) xDeepServe 披露解码侧容量检查、接收完成和预填侧释放顺序。 | 比较相同所有权生命周期。共享存储的命中和一次活跃请求交接不能合并统计，MoE 激活走另一条路径。 |
| [怎样选下一组集群配置](benchmarking-analysis/papers/README.md#同题对照) | [字节跳动](../organizations/ByteDance.md) 相关的 Charon 以算子依赖和通信模拟候选方案。 | [NVIDIA](../organizations/NVIDIA.md) 的 Dynamo、TensorRT-LLM 与配套性能工具分别涉及调度、引擎和估计。 | 固定未参与校准的到达流和硬件实际版本，比较推荐排序和真实联合达标率。模拟误差不能替代部署验收。 |

### 证据怎么读

- **能直接比较**的首选是同一论文、同一测试床里只改变一项机制的消融。跨论文若模型、精度、输入与生成长度、并发、硬件、基线或统计窗口不同，只比较机制与适用条件。结果均沿用原条目的来源，未独立复现实验。
- **研究、上游与生产各回答一层问题。** 论文支持指定条件下的实验或推导。代码支持某版本存在一条实现路径，还要查设备、模型、开关和回退。企业报告仅支持披露过的环境。服务 API、离线测试和生产流量不可互相替代。
- **记录形式与全文状态分开看。** 1181 篇有五段记录，0 篇为简述。参见[12 月 12 日对照核验](../reviews/QUESTION_COMPARISONS_20261212.md)，该批统计是历史记录。当前仍有 33 篇全文待核或待重核。五段齐全仅表示记录结构完整。摘要、演示与制品能支持的结论和仍待查证的问题，见各条记录。[上次全文审核](../reviews/EIGHT_TOPIC_EVIDENCE_REVIEW_20261211.md)列出 32 篇，含 DepCache 和 FlashGen。此后另标记 [DiffSpec](decoding-acceleration/papers/04-serving-1.md#硬件专家集合视觉历史与输出进度如何改变验证预算)，已核对会议摘要和作者演示，正文的精度、批量与计时范围待核。其摘要、制品和旧定位可供追查，暂不据其做性能排名。
- **算子、缓存与解码。** [算子与编译](kernels-compilers/papers/README.md#papers-160)、[KV 缓存](kv-cache-memory/papers/README.md#papers-206)和[解码加速](decoding-acceleration/papers/README.md#papers-140)合计 506 篇均有五段记录。本次据公开制品、摘要或作者演示补全算子 5 篇、缓存 1 篇的记录，三个专题仍分别有 6、3、1 篇全文待核。InstAttention 另有可读前身稿，定稿的结论需单独查证。
- **调度与分布式服务。** [运行时与调度](runtime-scheduling/papers/README.md#papers-190)和[分布式服务](distributed-serving/papers/README.md#papers-165)各有 7 篇全文待核或待重核。后者原有的 7 篇简述已依据可查摘要、会议资料或作者制品补成五段，每条都列出仍需查证的问题。此次未新增可读全文。
- **量化、稀疏执行与评测。** [量化](quantization-compression/papers/README.md#papers-74)、[MoE](moe-sparse-execution/papers/README.md#papers-112) 和[评测](benchmarking-analysis/papers/README.md#papers-134)分别有 4、3、2 篇全文待核或待重核。Quantix、LILo、EuroMLSys 工作负载选择研究和 HPCA 云原生推理研究依据公开摘要或制品补齐五段，四篇均保留待核标记。Diff-MoE、MoE-APEX 和 oFFN 仍待核实定稿。[RoMeo](quantization-compression/papers/02-activation.md#离群激活该保留高精迁移还是拆分) 和 [JanusQuant](quantization-compression/papers/04-kv.md#kv-容量下降能否减少每步读取时间) 已核对公开脚本，尚未重新取得论文全文。
- **基准测试的补核范围。** [IPDPS 跨加速器能耗研究](benchmarking-analysis/papers/02-efficiency-2.md#如何界定采样窗口与设备能耗边界)与 [Euro-Par 的 Tenstorrent 研究](benchmarking-analysis/papers/02-efficiency-2.md#端侧与异构设备的标称算力能兑现多少)已取得原文，从简述补齐五段。[LMTracer](benchmarking-analysis/papers/03-profiling.md#如何低扰动关联请求主机和设备事件) 已据 [SOSP 作者稿 §7](https://weiliu.pro/files/sosp26_lmtracer.pdf#page=11) 复核采集开销和优化消融。[修复瓶颈后的生产观测](https://weiliu.pro/files/sosp26_lmtracer.pdf#page=13)另列。该文此前未计入全文待核数。

[离线比较器生成方式](../CURATION.md#离线同题比较) · [企业档案](../organizations/README.md) · [98 个上游仓库](../communities/README.md#open-source-systems--grouped-by-execution-boundary)

**ICLR 2027 版本说明。** ICLR 条目的年份保留所读稿件年份，会议栏的 Accept 链接指向该文的 OpenReview 决定。核对时以 forum ID 关联[公开存档的主席决定](https://huggingface.co/datasets/ngocquanofficial/iclr2027-submissions/blob/063d1e8e2404221fee796fbeb90058763265818e/data/decisions.csv.gz)与[投稿记录](https://huggingface.co/datasets/ngocquanofficial/iclr2027-submissions/blob/063d1e8e2404221fee796fbeb90058763265818e/data/papers_full.csv.gz)，只标主会明确录用的条目。实验数字仍来自各行标明的稿件。

## Classification boundaries

The **primary engineering mechanism** determines the one canonical home; workload labels (Agent, multimodal, reasoning, long-context), accelerator vendor, venue, and application domain are cross-cutting attributes rather than extra categories. For borderline studies, use the main technical contribution, not keyword frequency:

| Boundary | Choose the first when… | Choose the second when… |
|---|---|---|
| **KV Cache** vs **Quantization** | The principal problem is cache residency, reuse, eviction, tiering or transfer, even if compression is used. | The principal result is a low-bit representation, error control or executable quantization scheme, including KV precision. |
| **Quantization & Compression** vs **MoE & Sparse Execution** | The change primarily reduces bytes per expert or changes numerical representation/arithmetic. | The change primarily decides which expert executes, where its weights reside, or whether its dispatch/combine is on the critical path. |
| **MoE & Sparse Execution** vs **Distributed Serving** | The bottleneck comes from expert demand skew, physical expert assignment, or routing-specific exchange. | The bottleneck comes from the rank/phase layout, fabric, or handoff contract even without conditional routing. |
| **Kernels & Compilers** vs **MoE & Sparse Execution** | The novelty lies in operator implementation, tiling, code generation or launch/fusion. | The novelty lies in conditional computation, expert placement, sparse execution policy or expert communication. |
| **Runtime & Scheduling** vs **Distributed Serving** | The system decides request ordering, batching, routing, fairness or SLO policy. | The system changes the physical execution layout, parallelism, transport, disaggregation or fleet lifecycle. |
| **Decoding Acceleration** vs **Runtime & Scheduling** | The work changes draft generation, verification, acceptance or non-autoregressive decoding. | The work schedules existing decoding methods dynamically among requests and resources. |
| **Benchmarking & Analysis** vs **optimization categories** | The primary contribution is a workload, measurement method, correctness oracle, analytical model or diagnosis. | The primary contribution is an optimization mechanism evaluated using those tools. |

Hybrid systems may span multiple rows; keep **one full paper entry** under the dominant mechanism and refer to it in prose elsewhere when useful. Do not duplicate bibliography rows to make a category look fuller.

**Execution graphs:** [capture/replay and host–device coordination](runtime-scheduling/industry.md#execution-graphs-and-hostdevice-coordination) is a dedicated engineering route under Runtime. Compiler transformations and fusion stay under Kernels & Compilers; keep one canonical paper home.

## How to use this index

Read a topic in three passes:
1. **Mechanism:** start with the question above and its execution path; identify what work or state changes and where it is on the critical path.
2. **Implementation:** follow the upstream docs and a pinned source path before reading an applicable industry case. Separate source availability, release support, device results and production disclosure.
3. **Evidence:** open the problem group that matches your bottleneck, then check the paper's baseline, workload, hardware, metric and limits. Treat results as author-reported unless independently reproduced.

For a local investigation, pin the **working** engine/backend pair, device, topology and workload before comparing papers with the trace. A newer main can explain a different path, but cannot establish what the installed build ran. When a change affects admission or numerical quality, use a fixed-work comparison to isolate its mechanism and a separate capacity/SLO comparison to price the system gain.

**Cross-topic example.** Suppose a low-bit MoE path shortens expert GEMMs but raises P99 ITL after P/D disaggregation. Start with [quantization](quantization-compression/industry.md#quantization-diagnosis): replay the same routed rows and compare the exposed conversion and grouped-GEMM path, not isolated GEMM time. Then use [MoE](moe-sparse-execution/industry.md#diagnose-a-slow-moe-layer) to check whether the slowest rank is held back by real or padded work, or by the destination traffic matrix. Use [Distributed](distributed-serving/industry.md#locate-the-bottleneck-before-choosing-a-parallelism-strategy) to separate waiting for usable KV from waiting to be scheduled. Split the first post-handoff gap from steady-state ITL; a one-time KV transfer cannot by itself explain a recurring per-step stall. [Ascend’s synthetic routing counterexample](moe-sparse-execution/industry.md#热点能否解释慢层先做受控路由再恢复真实分布) shows why equal global skew and row count do not fix the per-rank traffic: changing only the source-rank split changes integer assignment.

When editing a topic, preserve the canonical paper home and existing heading anchors. Put stable mechanics and runnable source entry points in the topic; keep dated audits and access-gap receipts in [reviews](../reviews/README.md). Check catalog structure with the process in [CURATION.md](../CURATION.md); a passing catalog check does not prove scientific claims.

[Review receipts and historical inventory](../reviews/README.md).
