# 推理工程社区地图

[社区目录](README.md) · [企业档案](../organizations/README.md) · [海外推理工程对照](../organizations/global-engineering.md) · [固定实验平台](../topics/README.md#固定实验平台) · [问题索引](../topics/README.md) · [全球实验室与开源团队](research-labs.md) · [中国推理工程索引](../organizations/china-engineering.md)

[前缀命中](#同样的前缀为什么命中数不同) · [结构化输出](#结构化输出) · [框架与调度](#框架与调度) · [智能体与工具](#智能体与工具) · [共享缓存与传输](#共享缓存与传输) · [编译与集合通信](#编译与集合通信) · [压测与计分](#压测与计分) · [扩散推理](#扩散推理) · [CPU 复核](#cpu-复核)

**把请求分成四步。** 先看本轮有哪些 token 需要计算，再看[谁入批](#框架与调度)、[谁选核](README.md#从引擎追到-cann)、[哪些输出真能交给用户](#压测与计分)。各项目按自己的标签或提交读取。查发布状态回[上游目录](README.md#open-source-systems--grouped-by-execution-boundary)，找可回放的输入去[实验室页](research-labs.md#用公开数据复算)。

## 同样的前缀为什么命中数不同

**先对齐本地命中，再看数据从哪里来。** 下面分别改变输入长度、读取上限和缓存来源。三个例子独立，不能将计数相加。

| 场景 | 只改什么 | 预期与检查点 |
|---|---|---|
| vLLM 0.32.0 + Ascend 0.32.0rc1 | 按[固定平台脚本](../topics/README.md#先在一张卡上校准前缀命中)预热，单组全注意力、块长 128、同盐、前缀驻留。输入 512 → 513。 | [留最后一个位置算 logits](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/kv_cache_manager.py#L289-L299)，按整块读，本地上限从 384 变成 512。若两次都为零，先查缓存盐、实际页长和读开关。这里是源码推导。 |
| vLLM 主线 `c2f61f1e` | 保持 513，开启提示词打分，设 `prompt_logprob_start=300`。比较[默认跳过读取和显式允许读取](https://github.com/vllm-project/vllm/blob/c2f61f1e9894f2917ce34b7e5154afa421394a7b/tests/v1/core/test_prefix_caching.py#L4003-L4026)。 | **CPU 检查**模拟请求参数，实得[请求上限](https://github.com/vllm-project/vllm/blob/c2f61f1e9894f2917ce34b7e5154afa421394a7b/vllm/v1/request.py#L382-L407)为 0 和 300。按 128 对齐，后者最多复用 256。[本地查找](https://github.com/vllm-project/vllm/blob/c2f61f1e9894f2917ce34b7e5154afa421394a7b/vllm/v1/core/kv_cache_manager.py#L500-L517)受限时，[外部匹配量按零处理](https://github.com/vllm-project/vllm/blob/c2f61f1e9894f2917ce34b7e5154afa421394a7b/vllm/v1/core/sched/scheduler.py#L1319-L1331)。这里指请求自带 `prefix_cache_hit_limit` 非空，不能由本地缺块推断。 |
| SGLang 1.0.1 HiCache | 以首块预填的 512 个已缓存 token 为例。主存命中 256，只回填 128。存储层读取长度也为 128。 | [主存只认已回填部分](https://github.com/sgl-project/sglang/blob/v1.0.1/python/sglang/srt/managers/req.py#L897-L901)，[首次分块才拆来源](https://github.com/sgl-project/sglang/blob/v1.0.1/python/sglang/srt/managers/schedule_batch.py#L1085-L1102)。把存储命中起点从 320 移到 448，会有 64 个 token 超出前缀。看下面的 CPU 复算。 |

**CPU 复算。** 在 [SGLang 1.0.1](https://github.com/sgl-project/sglang/blob/v1.0.1/python/sglang/srt/managers/schedule_batch.py#L124-L158) 仓库根目录，用 Python 3.10+ 单独读出 `split_cached_prefix_by_tier`。输入是合成的 token 区间，结果依次为设备、主存和存储层的归属数量。

```sh
{
  echo 'from typing import Optional'
  sed -n '124,158p' python/sglang/srt/managers/schedule_batch.py
  cat <<'PY'
for start in [None, 320, 448, 512]:
    counts = split_cached_prefix_by_tier(512, min(256, 128), 128, start)
    assert min(counts) >= 0 and sum(counts) == 512
    print(start, counts)
PY
} | python3 -
```

实得 `None → (384, 0, 128)`、`320 → (320, 64, 128)`、`448 → (384, 64, 64)`、`512 → (384, 128, 0)`。已知起点时，先把存储区间裁到前缀内，再扣掉它与主存回填段的重合部分。起点未知时按另一条分支估算。总命中相同，仍需另查[传输完成和等待时间](#共享缓存与传输)。

## 结构化输出

**候选 token 被拒绝后，下一行掩码属于谁？** [用两条乱序请求先算行号](#cpu-复核)，再定位偏移。在 [vLLM 0.32.0 与 vLLM-Ascend 0.32.0rc1](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/community/versioning_policy.md#L20-L26) 上按以下顺序查。插件为候选版，配套 CANN 9.2.1。

1. **选后端。** [服务配置](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/docs/features/structured_outputs.md#L34-L40)默认 `auto`。[Ascend 补丁](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/patch/platform/patch_structured_output.py#L114-L133)会拒绝同一引擎混用后端，例如[先 XGrammar 后 Guidance](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/tests/ut/patch/platform/test_patch_structured_output.py#L174-L198)。固定版依赖 [XGrammar 0.2.8](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/requirements/common.txt#L26-L30)，其 [`accept_token` 推进状态，填掩码只读状态](https://github.com/mlc-ai/xgrammar/blob/v0.2.8/python/xgrammar/matcher.py#L281-L339)。
2. **验证草稿。** [普通 step](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/core.py#L657-L683) 异步提交模型执行，随后取掩码，再等待执行结果。[启用批队列](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/core.py#L220-L243)且需要等上一批结果时，走[延迟采样](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/core.py#L792-L810)。XGrammar 后端的 [`validate_tokens`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/structured_output/backend_xgrammar.py#L214-L242) 返回合法前缀并回滚匹配状态，调度器[用 `-1` 补齐占位](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L2586-L2604)。对照 [SGLang 1.0.1](https://github.com/sgl-project/sglang/blob/v1.0.1/python/sglang/srt/constrained/xgrammar_backend.py#L133-L156) 的 `try_accept_tokens`，整段成功会保留状态，中途失败才回滚本次已接受部分。
3. **定位实际行。** [Ascend 选择 runner](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/mrv2_utils.py#L99-L132) 时，显式设置的 `VLLM_USE_V2_MODEL_RUNNER` 优先。此版普通文本默认 V2，[采样前](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/model_runner.py#L1620-L1633)用[请求序号和位置编码](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/structured_outputs.py#L12-L35)。[Triton 可用](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/patch/worker/__init__.py#L18-L28) 时插件[替换内核](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/patch/worker/patch_triton.py#L146-L153)，[NPU 用累计行数还原偏移](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/triton/v2/apply_grammar_bitmask.py#L55-L81)，跳过已裁掉的位置。`ngram` 等默认转 V1，有掩码时[把 logits 转为 CPU FP32 再搬回](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v1/model_runner.py#L2921-L2931)。比较两种方案要同步记录 runner、实际行数和搬运时间。
4. **提交结果。** [回写时语法仍拒绝](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L2186-L2197)会终止请求，状态为 `FINISHED_ERROR`。[分块预填阶段不取此掩码](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L2003-L2024)。排查错位先对照[无效位置测试](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/tests/e2e/nightly/single_node/ops/singlecard_ops/triton/test_apply_grammar_bitmask_triton.py#L59-L76)，排查延迟再查[主机处理开销](../topics/runtime-scheduling/papers/01-batching-2.md#分词约束和主机处理何时进入关键路径)。

## 框架与调度

| 要查什么 | 从哪里读 | 容易漏掉的条件 |
|---|---|---|
| Decode 优先，已入批的 Prefill 还分得到预算吗？ | [ONNX Runtime GenAI 0.20.0](https://github.com/microsoft/onnxruntime-genai/releases/tag/v0.20.0) 先[规划缓存、确定入选集合](https://github.com/microsoft/onnxruntime-genai/blob/v0.20.0/src/engine/scheduler.cpp#L330-L346)，再[给每个入选请求分一个 token](https://github.com/microsoft/onnxruntime-genai/blob/v0.20.0/src/engine/decode_first_scheduler_policy.cpp#L34-L69)。余量先给 Decode 草稿，再给 Prefill。 | [预算测试](https://github.com/microsoft/onnxruntime-genai/blob/v0.20.0/test/cpp/engine/decode_first_scheduler_policy_tests.cpp#L51-L72)只覆盖入选之后。尚未分到缓存的等待请求没有这个保底。 |
| 为什么请求数没变，模型并行方式却变了？ | [Snowflake 报告图 3](https://www.snowflake.com/en/blog/engineering/arctic-inference-shift-parallelism/)比较 Llama 3.3 70B 在 8 张 H200 上的取舍。ArcticInference 0.3.0 的 [Shift 文档](https://github.com/snowflakedb/ArcticInference/blob/v0.3.0/docs/shift-parallel.rst#L16-L23)写默认 256，[参数](https://github.com/snowflakedb/ArcticInference/blob/v0.3.0/arctic_inference/vllm/args.py#L59-L65)和[配置](https://github.com/snowflakedb/ArcticInference/blob/v0.3.0/arctic_inference/vllm/config.py#L30-L41)均为 512。启用 Shift 需 Ulysses 并行度大于 1。[分支看本步调度 token 总数](https://github.com/snowflakedb/ArcticInference/blob/v0.3.0/arctic_inference/vllm/model_runner.py#L641-L666)，不超过阈值才选[纯 TP 副本](https://github.com/snowflakedb/ArcticInference/blob/v0.3.0/arctic_inference/vllm/model_runner.py#L1759-L1770)。 | 记录实际阈值和[实际运行的模型](https://github.com/snowflakedb/ArcticInference/blob/v0.3.0/arctic_inference/vllm/model_runner.py#L685-L701)。[显式启用插件](https://github.com/snowflakedb/ArcticInference/blob/v0.3.0/arctic_inference/vllm/plugin.py#L27-L55)默认检查 CUDA 与 [vLLM 0.26.0](https://github.com/snowflakedb/ArcticInference/blob/v0.3.0/arctic_inference/utils.py#L22-L34)，并关闭 V2。旧报告和固定平台版本不同。 |
| 换了模型实现，谁还管排队和 KV？ | [Mirage MPK 的 GLM-5.3 示例](https://github.com/mirage-project/mirage/blob/12b0502caffe35a97fbb54616843bc1b644a7aff/demo/glm53_model/sglang_glm53/glm53_static.py#L1-L25)把静态内核接入 SGLang，仍沿用原调度、Prefill 和 KV 池。[仅就绪且不带输入嵌入的 Decode](https://github.com/mirage-project/mirage/blob/12b0502caffe35a97fbb54616843bc1b644a7aff/demo/glm53_model/sglang_glm53/glm53_static.py#L83-L105)在行数不超过 `T` 时走静态实现，其余交回原模型。 | `mpk` 分支 `12b0502c` 的示例要求 TP8、每卡 148 个 SM 并另存一份权重。比较延迟时同时看剩余 KV 容量。 |

**只加一个草稿，谁失去预算？** [ONNX Runtime GenAI 主线 `154cf240`](https://github.com/microsoft/onnxruntime-genai/blob/154cf2404424fb69ab4bb8369ecd5e94b77a7969/src/engine/decode_first_scheduler_policy.cpp#L53-L89)还处理已提交多个 token、模型尚未读完的 Decode。若有同伴正在验证草稿，这种请求只能读一个 token。否则可按[上次获得额外服务的先后](https://github.com/microsoft/onnxruntime-genai/blob/154cf2404424fb69ab4bb8369ecd5e94b77a7969/src/engine/decode_first_scheduler_policy.h#L15-L24)和 Prefill 竞争余量。[上游测试](https://github.com/microsoft/onnxruntime-genai/blob/154cf2404424fb69ab4bb8369ecd5e94b77a7969/test/cpp/engine/decode_first_scheduler_policy_tests.cpp#L81-L114)分开验证这两种情况。

## 智能体与工具

一轮模型输出、一次工具执行、整个任务各有结束条件。先看[路由与会话准入](README.md#谁接下一轮请求)，再沿下面三处检查任务为什么还没结束。

| 观察位置 | 工程入口 | 可做的对照 |
|---|---|---|
| 谁执行工具 | [vLLM Agentic API 0.11.0](https://github.com/vllm-project/agentic-api/blob/v0.11.0/README.md#L230-L240) 的非流式 `/v1/messages` [循环](https://github.com/vllm-project/agentic-api/blob/v0.11.0/crates/agentic-server-core/src/executor/messages_loop.rs#L188-L233)会把网关工具的结果送回模型。遇到[客户端工具](https://github.com/vllm-project/agentic-api/blob/v0.11.0/crates/agentic-server-core/src/executor/messages_loop.rs#L243-L264)则把控制权交还调用方。 | 固定同一工具定义，分别数客户端交互和上游模型轮数。达到轮数上限会报错。按[发布说明](https://github.com/vllm-project/agentic-api/releases/tag/v0.11.0)区分打包 CLI 的 HTTP 后端和从源码构建的直连模式。 |
| 哪里重排等待队列 | [openJiuwen AgentInfer 0.3.0](https://github.com/openJiuwen-ai/agent-infer/blob/0.3.0/docs/zh/how-to/mori-program-scheduling.md#L3-L11) 默认 Progress-TTL，显式选择 MORI 才走这里。[就绪请求](https://github.com/openJiuwen-ai/agent-infer/blob/0.3.0/agentinfer/agentcache/mori/scheduler.py#L491-L502)按设备前缀排序，重复冷前缀靠后。[超过 128 条时](https://github.com/openJiuwen-ai/agent-infer/blob/0.3.0/agentinfer/agentcache/mori/scheduler.py#L161-L190)直接保留原顺序。 | [页长 64 的测试](https://github.com/openJiuwen-ai/agent-infer/blob/0.3.0/tests/agentcache/mori/test_scheduler.py#L275-L283)里，前 32 个 token 相同的第二个冷请求被排到另一冷请求之后。[主线启动说明](https://github.com/openJiuwen-ai/agent-infer/blob/452ad3ff09de31d802054e1bd2ed8005f5f07422/docs/zh/how-to/mori-program-scheduling.md#L3-L11)要求 vLLM 0.31.0 的对应 ABI、单 DP rank、单个稠密全注意力组、纯文本、无推测解码。缺接口时[测试会跳过](https://github.com/openJiuwen-ai/agent-infer/blob/452ad3ff09de31d802054e1bd2ed8005f5f07422/tests/agentcache/mori/test_scheduler.py#L10-L13)。 |
| 怎样控制工具并发和子任务数 | [Kubernetes SIGs inference-perf 0.7.1](https://github.com/kubernetes-sigs/inference-perf/blob/v0.7.1/docs/synthetic_agentic.md#L89-L105) 分开控制工具延迟和用户思考时间。生成器分别抽样[每步并行工具数](https://github.com/kubernetes-sigs/inference-perf/blob/v0.7.1/inference_perf/datagen/synthetic_agentic/synthetic_agentic_datagen.py#L1525-L1536)和[每次派生的子智能体数](https://github.com/kubernetes-sigs/inference-perf/blob/v0.7.1/inference_perf/datagen/synthetic_agentic/synthetic_agentic_datagen.py#L1788-L1800)。 | [上游用例](https://github.com/kubernetes-sigs/inference-perf/blob/v0.7.1/tests/required/datagen/test_synthetic_agentic.py#L738-L763)把两者设为 3 和 2，一次派生只产生两个 `dispatch_agent`。合成调用图能验证负载形状，工具是否真实完成要另记。 |

**两个容易看错的开关。** 对 vLLM Agentic API 的 [HTTP 主线](https://github.com/vllm-project/agentic-api/blob/47eb98ccb9e5ec131c93cd55de635e4fdfb6d5d6/ARCHITECTURE.md#L1067-L1072)，`upstream_json_timeout_seconds` 默认为 0。非零值给[一轮 JSON 请求的发送、响应头和正文共用一个期限](https://github.com/vllm-project/agentic-api/blob/47eb98ccb9e5ec131c93cd55de635e4fdfb6d5d6/crates/agentic-server-core/src/executor/inference/http/mod.rs#L213-L235)，跨轮任务仍须另计总时长。对 AgentInfer 的 [MORI 主线](https://github.com/openJiuwen-ai/agent-infer/blob/452ad3ff09de31d802054e1bd2ed8005f5f07422/agentinfer/agentcache/mori/engine/scheduler.py#L151-L180)，[排序上限为 128](https://github.com/openJiuwen-ai/agent-infer/blob/452ad3ff09de31d802054e1bd2ed8005f5f07422/agentinfer/agentcache/mori/engine/scheduler.py#L35-L36)。**CPU 检查**模拟全冷、页长 64、每条输入 32 个 token，只有前两条相同。128 条时第 2 条移到末尾，129 条时整队保持原序。这里只测排序，未执行 vLLM 调度。

## 共享缓存与传输

**写入确认 → 定位副本 → 读到目标缓冲区 → [Attention 可读](../topics/kv-cache-memory/industry.md#start-here-follow-one-request)**。下面是各环节的独立例子，各自使用自己的引擎和协议。

| 失败点 | 源码和测试 | 复查时记什么 |
|---|---|---|
| 确认写入时传错掩码 | [阿里云 Tair KVCache `457e2906`](https://github.com/alibaba/tair-kvcache/blob/457e2906d4dd2de6a59652551369b5820c076031/README.md#L17-L23) 先预留、后确认。[校验未通过](https://github.com/alibaba/tair-kvcache/blob/457e2906d4dd2de6a59652551369b5820c076031/src/master/manager/write_location_manager.cc#L184-L207)会在删除会话前返回。[用例](https://github.com/alibaba/tair-kvcache/blob/457e2906d4dd2de6a59652551369b5820c076031/src/master/manager/test/write_location_manager_test.cc#L75-L100)先报长度不符，再用同一会话提交部分成功掩码。 | 分开记录保留的会话、确认的块和读取结果。此处公开的是元数据管理，另见[托管服务边界](../organizations/Qwen-Alibaba.md)。 |
| 匹配后源节点离开 | 腾讯云 TACO 与社区的 [FlexKV 分布式复用](https://github.com/taco-project/FlexKV/blob/4cb1ba656aad8031e16dc7d1c8d9dede7104cb4e/docs/dist_reuse/README_zh.md#L1-L7)以 Redis 管元数据，Mooncake 搬数据。`4cb1ba65` 中[找不到源元数据](https://github.com/taco-project/FlexKV/blob/4cb1ba656aad8031e16dc7d1c8d9dede7104cb4e/flexkv/transfer/workers/peer.py#L559-L567)会让[整次操作失败](https://github.com/taco-project/FlexKV/blob/4cb1ba656aad8031e16dc7d1c8d9dede7104cb4e/flexkv/transfer/workers/peer.py#L324-L339)。 | [双源模拟测试](https://github.com/taco-project/FlexKV/blob/4cb1ba656aad8031e16dc7d1c8d9dede7104cb4e/tests/test_peer_source_node_gone.py#L93-L108)从两个节点各取两块，删除一个来源。主存和 SSD 两条路径都返回失败，主存用例还断言没有发起读取。复查上层是否重试或重算，不能把旧索引命中计成交付。 |
| 异步提交后仍在等待 | [UCCL P2P `0f3c86c5`](https://github.com/uccl-project/uccl/blob/0f3c86c564909a29b43c947208b5de4cb519bfd3/p2p/README.md#L149-L164) 的[微基准](https://github.com/uccl-project/uccl/blob/0f3c86c564909a29b43c947208b5de4cb519bfd3/p2p/benchmarks/benchmark_uccl.py#L167-L233)按读写方向和分段数选 API，异步路径轮询完成后才开始下一次。 | [2025 年双机 MI300X 报告](https://uccl-project.github.io/posts/kv-transfer-engine/)中，每端用一张卡和近端网卡，单向传输中 RCCL 在 256 KB、1 MB 落后于 UCCL P2P，超过 10 MB 后追平或反超。Mooncake 当时用主存，增加提交线程可跑满链路。比较时固定介质、消息大小和在途数。 |
| 仿真里命中多却没少传 | [llm-d inference-sim 1.1.0](https://github.com/llm-d/llm-d-inference-sim/blob/v1.1.0/docs/latency-simulation.md#L44-L60) 的 [per-token 计算器](https://github.com/llm-d/llm-d-inference-sim/blob/v1.1.0/pkg/simulator/latencies.go#L213-L223)在本地 Prefill 中扣掉缓存 token，远程 Prefill 分支却按全部提示 token 模拟传输。 | 固定负载和噪声，输入 1024、命中 768，参与计时的长度分别是 256、1024。[主线的队列路径](https://github.com/llm-d/llm-d-inference-sim/blob/ca42870cfe0e0098335f6c809f4dec2f8bce1380/pkg/simulator/simulator.go#L509-L520)还要先过[远端预填、租约和长度检查](https://github.com/llm-d/llm-d-inference-sim/blob/ca42870cfe0e0098335f6c809f4dec2f8bce1380/pkg/endpoint/request.go#L219-L233)。验证只传缺失后缀要看[真实传输路径](README.md#kv-命中之后谁负责交付)。 |

**怎么定位慢在何处。** 先在[路由器](README.md#谁接下一轮请求)记下选中的副本和探测响应。再查 Tair 的写入确认或 FlexKV 的实际源，最后按传输 ID 找完成和消费。对 vLLM 的本机卸载，[主线回归测试](https://github.com/vllm-project/vllm/blob/c2f61f1e9894f2917ce34b7e5154afa421394a7b/tests/v1/kv_offload/cpu/test_worker.py#L387-L420)写完后关闭存储处理器，清零 GPU 数据，再从同一批主存行装回并核对。整个 worker 关闭后才释放这些行。这个测试需要设备，本页仅核对断言。

## 编译与集合通信

| 工程问题 | 入口 | 判读 |
|---|---|---|
| 为什么 Attention 前还有广播？ | [IREE 3.15.0 融合 pass](https://github.com/iree-org/iree/blob/v3.15.0/compiler/src/iree/compiler/DispatchCreation/Passes.td#L102-L115) 合成生产者与消费者的[索引映射](https://github.com/iree-org/iree/blob/v3.15.0/compiler/src/iree/compiler/DispatchCreation/ElementwiseOpFusion.cpp#L52-L103)。若某个关键维度组在合成后完全消失，[拒绝此次融合](https://github.com/iree-org/iree/blob/v3.15.0/compiler/src/iree/compiler/DispatchCreation/ElementwiseOpFusion.cpp#L263-L275)。 | 对读[两个 MLIR 用例](https://github.com/iree-org/iree/blob/v3.15.0/compiler/src/iree/compiler/DispatchCreation/test/elementwise_op_fusion.mlir#L260-L327)。V 的广播会抹掉 N 维时，输出仍应有 `linalg.generic`。再沿[后端选择](../topics/kernels-compilers/industry.md#trace-the-dispatch-before-optimizing-a-kernel)查实际调用。 |
| AllGather 与 GEMM 写在一起就重叠了吗？ | [字节跳动 Triton-distributed](https://github.com/ByteDance-Seed/Triton-distributed/blob/5faca681ba50fd6ac5fc7e99db6b885cdd0add2b/README.md#L31-L34) 的 Ascend 构建走 `triton-v3.4`。在该分支 `63de69e4` 的[示例](https://github.com/ByteDance-Seed/Triton-distributed/blob/63de69e48dde17f32b0ee80ba83901c6950404cd/tutorials/ascend/01-ascend-allgather-gemm.py#L98-L161)中，写完对端缓冲区要过 `barrier_all` 才进入该轮矩阵乘。 | [参考实现与容差检查](https://github.com/ByteDance-Seed/Triton-distributed/blob/63de69e48dde17f32b0ee80ba83901c6950404cd/tutorials/ascend/01-ascend-allgather-gemm.py#L284-L311)验证数值。要证明重叠，需找跨块通信与计算同时发生的时间段。默认 3.7 插件不含这条 Ascend 构建路径。 |
| 同一个 AllReduce 能横向比较哪一列？ | [NVIDIA nccl-tests `2aba2b06`](https://github.com/NVIDIA/nccl-tests/blob/2aba2b06a8a90ef2d2c57daf5672c37889182b9c/doc/PERFORMANCE.md#L57-L63) 的 [busbw](https://github.com/NVIDIA/nccl-tests/blob/2aba2b06a8a90ef2d2c57daf5672c37889182b9c/src/all_reduce.cu#L59-L65) 由 `algbw × 2(n−1)/n` 折算，`n` 是 rank 数。[huawei-csl/pytorch-hccl-tests `7d8a4e9e`](https://github.com/huawei-csl/pytorch-hccl-tests/blob/7d8a4e9e1dcd36a2b6c67e8fd7a2482a37e91468/README.md#L1-L7) 的 [CSV](https://github.com/huawei-csl/pytorch-hccl-tests/blob/7d8a4e9e1dcd36a2b6c67e8fd7a2482a37e91468/pytorch_hccl_tests/osu/collectives/osu_allreduce.py#L41-L67)按字节列消息量，耗时先除迭代数，再[跨 rank 求均值](https://github.com/huawei-csl/pytorch-hccl-tests/blob/7d8a4e9e1dcd36a2b6c67e8fd7a2482a37e91468/pytorch_hccl_tests/osu/osu_util_mpi.py#L20-L27)。 | 对齐数据类型、每个 rank 的字节数、拓扑和预热。折算带宽不等于网卡计数器读数，平均延迟也看不出最慢 rank。 |

## 压测与计分

| 要回答的问题 | 怎样判定 | 不能省略的检查 |
|---|---|---|
| 每秒有多少条请求同时达标？ | [NVIDIA AIPerf 0.15.0](https://github.com/ai-dynamo/aiperf/blob/v0.15.0/docs/tutorials/goodput.md#L7-L20) 逐请求[检查全部 SLO](https://github.com/ai-dynamo/aiperf/blob/v0.15.0/src/aiperf/metrics/types/good_request_count_metric.py#L68-L97)，缺一项即失败。[未配置 SLO 时](https://github.com/ai-dynamo/aiperf/blob/v0.15.0/src/aiperf/metrics/types/good_request_count_metric.py#L65-L76)该计数器给 0，不能解释为全体请求超时。达标请求数[除以观测时长](https://github.com/ai-dynamo/aiperf/blob/v0.15.0/src/aiperf/metrics/types/goodput_metric.py#L27-L36)。 | [有限回放](https://github.com/ai-dynamo/aiperf/blob/v0.15.0/src/aiperf/timing/strategies/agentic_replay.py#L1584-L1603)还要等子任务、在途请求和队列清空。请求 goodput 之外，单列根任务完成数与耗时。 |
| 通过两条分位线等于同一批请求都达标吗？ | [MLCommons LoadGen `a2d775df`](https://github.com/mlcommons/inference/blob/a2d775dfc1a7a770f89ad32a179c4f7645e1f7e8/loadgen/test_settings.h#L267-L273) 的 Server 模式开启 `use_token_latencies` 后[分别排序](https://github.com/mlcommons/inference/blob/a2d775dfc1a7a770f89ad32a179c4f7645e1f7e8/loadgen/results.cc#L105-L126)首 token 延迟与每输出 token 耗时，再[分别核阈值](https://github.com/mlcommons/inference/blob/a2d775dfc1a7a770f89ad32a179c4f7645e1f7e8/loadgen/results.cc#L346-L373)。 | 两个慢请求集合可能不相交。要与上一行比较，保留请求 ID 并[重算联合分布](../topics/benchmarking-analysis/industry.md#请求都达标了吗先还原联合分布再选择分母)。 |
| 内核通过正确性却没有有效计时怎么办？ | [KernelBench `423217d9`](https://github.com/ScalingIntelligence/KernelBench/blob/423217d9fda91e0c2d67e4a43bf62f96f6d104f1/README.md#L46-L51) 的[计时异常](https://github.com/ScalingIntelligence/KernelBench/blob/423217d9fda91e0c2d67e4a43bf62f96f6d104f1/src/kernelbench/eval.py#L630-L642)可能留下 [`runtime=-1`](https://github.com/ScalingIntelligence/KernelBench/blob/423217d9fda91e0c2d67e4a43bf62f96f6d104f1/src/kernelbench/eval.py#L109-L120)。[分析脚本](https://github.com/ScalingIntelligence/KernelBench/blob/423217d9fda91e0c2d67e4a43bf62f96f6d104f1/scripts/benchmark_eval_analysis.py#L171-L207)跳过没有基线的题目，却直接收进这个值。 | 保留缺基线、计时失败和错误答案的数量。分开报告[正确题几何均值与 fast_p](https://github.com/ScalingIntelligence/KernelBench/blob/423217d9fda91e0c2d67e4a43bf62f96f6d104f1/src/kernelbench/score.py#L3-L36)，以及 [KernelBench-Verified `3fdf6fec` 的全题回退函数](https://github.com/facebookresearch/kernel_bench_verified/blob/3fdf6fec7372a4d0cb682635f00e7bdcbc55d50e/src/score.py#L34-L46)。后者给无效或不快的解计 1，解读时另看[榜单的正确题指标](https://github.com/facebookresearch/kernel_bench_verified/blob/3fdf6fec7372a4d0cb682635f00e7bdcbc55d50e/README.md#L31-L35)。 |

要量化过滤对峰值的影响，复算[同一份 BurstGPT 的两个分母](research-labs.md#过滤失败以后峰值还是同一秒吗)。先检查送入压测器的到达序列，再解释服务器的排队时间。

## 扩散推理

| 要查的变量 | 工程入口与反例 |
|---|---|
| 跨步复用什么 | [Diffusers 0.44.0 的 MagCache](https://github.com/huggingface/diffusers/blob/v0.44.0/docs/source/en/optimization/cache.md#L145-L155) 依赖模型和调度器的校准值。[校准时不跳步](https://github.com/huggingface/diffusers/blob/v0.44.0/src/diffusers/hooks/mag_cache.py#L195-L233)，推理时要有上一步残差，累计误差和连续跳过步数也都得在限内。切换检查点后先复核校准曲线。 |
| 换去噪模型后能否沿用 | [Google MaxDiffusion `be8f92e9`](https://github.com/AI-Hypercomputer/maxdiffusion/blob/be8f92e9757fc6b084801bf32dedd594ed884abb/README.md#L732-L741) 在 Wan 2.2 文生视频中以 `flow_shift=12` 校准。[高噪声切到低噪声](https://github.com/AI-Hypercomputer/maxdiffusion/blob/be8f92e9757fc6b084801bf32dedd594ed884abb/src/maxdiffusion/pipelines/wan/wan_pipeline_2_2.py#L432-L451)会清掉残差并强制重算。[两段 guidance scale 均须大于 1](https://github.com/AI-Hypercomputer/maxdiffusion/blob/be8f92e9757fc6b084801bf32dedd594ed884abb/src/maxdiffusion/pipelines/wan/wan_pipeline_2_2.py#L180-L188)。作者在 A14B、720×1280、81 帧下跳过 40 步中的 18 步，对稠密基线的 SSIM 为 0.72。原表硬件仅标 `7x`，SSIM 衡量和基线的差异，感知质量仍需另验。 |
| 补齐的 token 会不会参加注意力 | [xDiT 0.8.0 的 USP](https://github.com/xdit-project/xDiT/blob/0.8.0/docs/methods/usp.md#L1-L16) 中，给出 `valid_kv_len`、非因果、未打包 K/V 且后端不自行去尾时，[Ring 分支](https://github.com/xdit-project/xDiT/blob/0.8.0/xfuser/model_executor/layers/usp.py#L897-L932)保留等长通信，按[每轮分片来源裁掉尾部](https://github.com/xdit-project/xDiT/blob/0.8.0/xfuser/model_executor/layers/usp.py#L421-L449)。若末片全是填充则报错。对照[未补齐参考结果](https://github.com/xdit-project/xDiT/blob/0.8.0/tests/integration/cpu/model_executor/layers/test_usp_sequence_parallel_pad.py#L285-L329)。 |
| Ascend 实际调用哪个算子 | [Cache-DiT 1.5.14 的 A2 指南](https://github.com/vipshop/cache-dit/blob/v1.5.14/docs/user_guide/ASCEND_NPU.md#L37-L45) 列 CANN 8.3.RC2、torch-npu 2.8.0。[`_native_npu` 与 `_npu_fia`](https://github.com/vipshop/cache-dit/blob/v1.5.14/src/cache_dit/attention/backends/npu.py#L39-L138) 在无上下文并行时分别调用 `npu_fusion_attention` 和 `npu_fused_infer_attention_score`，配置上下文并行后转入公共实现。[FLUX.1-dev 报告](https://github.com/vipshop/cache-dit/blob/v1.5.14/docs/benchmark/ASCEND_NPU.md#L3-L14)同时变动卡数与并行方式，不能把全程差值归给一个算子。 |

**仅有报告的对照。** [fal 于 2026-07-09 披露的 Ideogram v4](https://blog.fal.ai/serving-sub-second-ideogram-v4-without-quality-loss/) 把单次前向、引导分支数和去噪步数分开优化。直接使用 FP4 时出现画质退化，团队另做量化感知蒸馏。该文未提供完整线上实现、调度和排队记录。

## CPU 复核

下列结果仅覆盖主机函数与合成输入，未加载模型，未运行 GPU 或 NPU。复核时在各自链接的版本上操作。

**1. 请求顺序变了，掩码会写到下一条请求吗？** 在 vLLM 0.32.0 源码根目录用 Python 3.10+ 和 NumPy 提取[纯映射函数](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/structured_outputs.py#L12-L35)。两条请求按 A、B 排列，掩码按 B、A 到达。A 有 2 个草稿，B 有 1 个，另各有一个额外采样位置。设步幅为 3，裁剪后 A、B 分别保留 1、2 行 logits。

```sh
{
  sed -n '3p;12,35p' vllm/v1/worker/gpu/structured_outputs.py
  cat <<'PY'
offset = np.array([0, 1, 3])
packed = _build_grammar_mapping(["A","B"], ["B","A"], offset,
                                np.array([2,1]), 1, 3)
rows = []
for key in packed:
    i, pos = divmod(key, 3)
    rows.append(int(offset[i] + pos) if pos < offset[i+1] - offset[i] else None)
print(packed, rows)
assert packed == [3,4,0,1,2] and rows == [1,2,0,None,None]
PY
} | python3 -
```

实得编码 `[3, 4, 0, 1, 2]`，按[设备索引公式](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/triton/v2/apply_grammar_bitmask.py#L55-L65)在 CPU 推算出 `[1, 2, 0, None, None]`。最后两项必须跳过，否则 A 的无效位置会覆盖 B 的行。这里没有执行设备内核。

**2. 增加预算先帮到谁？** 在 [ONNX Runtime GenAI 0.20.0](https://github.com/microsoft/onnxruntime-genai/blob/v0.20.0/test/cpp/engine/decode_first_scheduler_policy_tests.cpp#L51-L62) 源码根目录，用 g++ 14.2、C++20 直接编译策略文件，复用上游测试输入并补两个边界。

```sh
out=$(mktemp -d)
g++ -std=c++20 src/engine/decode_first_scheduler_policy.cpp -x c++ - -o "$out/budget" <<'CPP'
#include "src/engine/decode_first_scheduler_policy.h"
#include <array>
#include <iostream>
#include <stdexcept>
using namespace Generators;
int main() {
  using C = DecodeFirstBudgetCandidate;
  const std::array selected{C{false,1,{},3}, C{false,1,{},2}, C{true,8,{}}};
  for (size_t budget : {2, 5, 8, 9}) {
    try {
      auto rows = AllocateDecodeFirstTokenBudget(selected, budget);
      std::cout << budget << " -> " << rows[0] << "," << rows[1] << "," << rows[2] << "\n";
    } catch (const std::invalid_argument& e) {
      std::cout << budget << " -> " << e.what() << "\n";
    }
  }
}
CPP
"$out/budget"
```

前两条 Decode 各要 3、2 个额外 token，末条 Prefill 待处理 8 个。实得预算 5 → `3,1,1`，8 → `4,3,1`，9 → `4,3,2`。预算 2 小于入选请求数，函数抛出 `invalid_argument`。真实引擎还会[先限制入选数](https://github.com/microsoft/onnxruntime-genai/blob/v0.20.0/src/engine/scheduler.cpp#L341-L346)。

在 [`154cf240` 主线](https://github.com/microsoft/onnxruntime-genai/blob/154cf2404424fb69ab4bb8369ecd5e94b77a7969/src/engine/decode_first_scheduler_policy.cpp#L77-L106)重新编译，以上四种结果不变。将 `main` 里 `using C` 之后到末尾右花括号之前的内容替换为下段，先令 `extra=0`，再令 `extra=1`。这组使用新结构的第五列，不能套用旧版头文件。

```cpp
size_t extra = 0;
const std::array selected{C{false,1,{},extra}, C{false,4,{},0,1}, C{true,8,{},0,2}};
auto rows = AllocateDecodeFirstTokenBudget(selected, 6);
std::cout << rows[0] << "," << rows[1] << "," << rows[2] << "\n";
```

预算同为 6，实得 `1,4,1` 与 `2,1,3`。第一条多验证一个草稿，让第二条暂时失去三个追赶位置，反而给第三条 Prefill 多分了两个位置。

**3. 检查评分分母。** 将 [KernelBench](https://github.com/ScalingIntelligence/KernelBench/blob/423217d9fda91e0c2d67e4a43bf62f96f6d104f1/src/kernelbench/score.py#L1-L36) 和 [KernelBench-Verified](https://github.com/facebookresearch/kernel_bench_verified/blob/3fdf6fec7372a4d0cb682635f00e7bdcbc55d50e/src/score.py#L1-L46) 的 `score.py` 原文件分别另存为 `kernelbench_score.py` 和 `verified_score.py`。在同一目录用 NumPy 2.3.5 跑四道合成题。

```sh
python3 - <<'PY'
import numpy as np
from kernelbench_score import geometric_mean_speed_ratio_correct_only as correct, fastp
from verified_score import geometric_mean_speedup_all_problems as fallback

for actual in [[5., 20., 1., 10.], [5., -1., 1., 10.]]:
    args = (np.array([True, True, False, True]), np.full(4, 10.), np.array(actual), 4)
    print(fastp(*args, 1.), correct(*args), fallback(*args))
PY
```

第一组实得 `fast_1=0.25`、正确题几何均值 1.0、全题回退几何均值约 1.189。把第二项 20 改为计时失败值 `-1`，正确题几何均值变为 `NaN`，另两项不变。仅凭汇总分数会漏掉这次失败。

## 来源与范围

2027-01-01（北京时间）查阅 [AI Infra Atlas](https://infra.tokendancehub.com/) 的团队列表与研究方向图谱。推理与服务方向当时有 278 张团队卡片。沿 [ArcticInference](https://infra.tokendancehub.com/?team=ind-snowflake-arctic-infra)、[IREE](https://infra.tokendancehub.com/?team=ind-iree-amd-compiler)、[KernelBench](https://infra.tokendancehub.com/?team=scaling-intelligence-stanford) 等线索回查上游，并沿依赖、测试及已有档案补查相关工具。卡片有交叉归属，不作为维护状态、生产部署或性能证据。

精选 26 个仓库。与原目录的 98 个上游仓库按地址比对，22 个为新增入口，vLLM、vLLM-Ascend、SGLang 和 FlexKV 四项补充原项目的执行细节。复查 26 个项目的默认分支提交，20 个在 2026 年 12 月更新，其余 6 个保留具体版本和测试价值。提交时间包括文档、测试和 CI 变化。

按上游仓库去重，原[五组目录](README.md#open-source-systems--grouped-by-execution-boundary)负责项目状态。这里补充可定位的执行分支、失败用例和计分差异。报告只说明作者公开的环境与结果，未复测其中的性能。
