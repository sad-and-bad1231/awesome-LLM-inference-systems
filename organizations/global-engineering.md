# 海外推理工程对照

[组织档案](README.md) · [上游项目](../communities/README.md) · [固定实验平台](../topics/README.md#固定实验平台) · [中国推理工程索引](china-engineering.md) · [推理工程社区地图](../communities/engineering-map.md)

[首 token 慢，查路由与交付](#路由与交付) · [长上下文出错，查窗口](#注意力窗口) · [批量变了，查执行形状](#执行形状与数值) · [接受率对不上，查计数](#投机解码计数)

**14 个对照中，10 个可回查档案。** Cohere、Character.AI、Snowflake 和 Thinking Machines Lab 只在本页短列。固定基线为 vLLM `v0.32.0` 和 vLLM-Ascend `v0.32.0rc1`。先确认执行分支，再对齐工作量和计数单位。文中性能数据来自原报告，未做设备复测。

## 路由与交付

### 改了权重，为什么选路不变

[NVIDIA](NVIDIA.md#从路由放行到读回校验) 的 [2026 年 4 月示例](https://developer.nvidia.com/blog/full-stack-optimizations-for-agentic-inference-with-nvidia-dynamo/)对超过 8,192 个 token 的请求传入 `overlap_score_weight=2.0`。到 [Dynamo 1.8.0](https://github.com/ai-dynamo/dynamo/releases/tag/v1.8.0)，兼容层把这个[正权重映射为 `prefill_load_scale`](https://github.com/ai-dynamo/dynamo/blob/v1.8.0/lib/router/kv-router/src/scheduling/config.rs#L2426-L2452)。[内置默认策略](https://github.com/ai-dynamo/dynamo/blob/v1.8.0/lib/router/plugins/builtin/src/default.rs#L30-L49)忽略请求级评分参数，但允许[逐请求调整负载统计](https://github.com/ai-dynamo/dynamo/blob/v1.8.0/docs/fern/pages/developer-guide/knowledge-base/modular-components/router/router-examples.md#L119-L141)。若别处已完成预填充，选解码节点时可设 `track_prefill_tokens=False`，扣除这部分工作。

两项上游测试构造了相同的候选节点。0 号节点预计匹配 10 个前缀块，解码负载为 8 个活跃块。1 号节点两项均为零。

- [只改请求参数](https://github.com/ai-dynamo/dynamo/blob/v1.8.0/lib/router/plugins/builtin/tests/default_policy.rs#L774-L806)，把 `overlap_score_credit` 设为 0、`router_temperature` 设为 10，测试断言默认策略连续 32 次都选 0 号。
- [修改策略参数](https://github.com/ai-dynamo/dynamo/blob/v1.8.0/lib/router/plugins/builtin/tests/default_policy.rs#L26-L69)，把 `overlap_score_credit` 从 2 改成 0，选择从 0 号转到 1 号。做对照时，先记录[各实例池使用的策略](https://github.com/ai-dynamo/dynamo/blob/v1.8.0/docs/fern/pages/developer-guide/knowledge-base/modular-components/router/configuration-and-tuning.md#L156-L176)，再比排队时间与实际未命中的输入长度。

[Baseten 的四副本压测](Baseten.md#what-did-dynamo-change)报告平均首 token 延迟较随机分发下降 50%。[原报告](https://www.baseten.co/blog/how-baseten-achieved-2x-faster-inference-with-nvidia-dynamo/)缺少只按负载分发的对照。补做实验时可固定请求到达顺序，加入这一组，再分开量排队时间和预填充时间。

### 观察缓存时怎样避免改变淘汰顺序

[Google](Google.md#tpu-上一次命中要走哪条数据路径) 的 [TPU Sync](https://github.com/google/tpu-sync/blob/76ead22751c07b9f31ebd969436ca666a102044f/README.md#L4-L12) 要看从哪一层调用。[Torch 接口](https://github.com/google/tpu-sync/blob/76ead22751c07b9f31ebd969436ca666a102044f/tpu_sync/api/torch/kv_cache_store.py#L249-L292)默认固定本机命中的块。查完再释放也会改变最近使用顺序。[C++ 的 `LookupOptions`](https://github.com/google/tpu-sync/blob/76ead22751c07b9f31ebd969436ca666a102044f/tpu_sync/kv_cache_offload/kv_cache_store_backend.h#L98-L124) 默认不固定且允许全局查询，但[便捷重载的声明](https://github.com/google/tpu-sync/blob/v0.1.1/tpu_sync/kv_cache_offload/kv_cache_store.h#L271-L279)与[实现](https://github.com/google/tpu-sync/blob/v0.1.1/tpu_sync/kv_cache_offload/kv_cache_store.cc#L1032-L1044)默认固定，且关闭全局查询。只观察本机 DRAM 时，Torch 端用 `pin_found=False`、`enable_global=False`、`host_resident_only=True`。仅关全局目录[仍可能查二级存储](https://github.com/google/tpu-sync/blob/76ead22751c07b9f31ebd969436ca666a102044f/tpu_sync/kv_cache_offload/kv_cache_store.cc#L1040-L1072)。

**先查版本。** 上述 12-28 主线和 [v0.1.1 标签](https://github.com/google/tpu-sync/blob/v0.1.1/lkg.version) 的 [`lkg.version`](https://github.com/google/tpu-sync/blob/76ead22751c07b9f31ebd969436ca666a102044f/lkg.version) 指向旧版 TPU Raiden。[旧版 Torch `lookup`](https://github.com/google/tpu-sync/blob/110ebcef084232816c9e30d3ce2ee27f47062055/tpu_raiden/api/torch/kv_cache_store.py#L68-L86) 只收 `block_hashes`，无法传入上述三个开关。

### 收到回执能证明什么

[Cloudflare](Cloudflare.md#交接失败后会话还在吗) 的 [Infire 参考引擎](https://github.com/cloudflareresearch/infire/blob/eab00796fc483c44d02a6d22a938896f872643e2/README.md#L3-L7)把提示词 KV 和[首个输出 token 的 ID](https://github.com/cloudflareresearch/infire/blob/eab00796fc483c44d02a6d22a938896f872643e2/docs/disagg-pd.md#L49-L57) 交给解码端。若回执的 token 数与已准备的会话不符，解码端会[放回会话并报错](https://github.com/cloudflareresearch/infire/blob/eab00796fc483c44d02a6d22a938896f872643e2/infire-server/src/disaggregated/kv_transfer.rs#L387-L413)。若输出预算只有 1，解码端会[发出首 token 后直接返回](https://github.com/cloudflareresearch/infire/blob/eab00796fc483c44d02a6d22a938896f872643e2/infire-server/src/disaggregated/kv_transfer.rs#L422-L442)，无需再跑前向。

同样把输出预算设为 1，换到 vLLM-Ascend 示例代理，客户端读的是[解码端的流](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/examples/disaggregated_prefill_v1/load_balance_proxy_server_example.py#L1161-L1177)。当 [vLLM 调度器异步收齐远端 KV](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L3155-L3173)、整个提示词命中且无需额外窗口重放时，它会将已算长度减一，重算末个输入位置以生成首 token。区分这两条路径，要追踪客户端收到的首 token 由谁采样，以及解码端第一次前向读的是什么。

[Fireworks AI 的 FireAttention 报告](https://fireworks.ai/research/privacy-by-design-fireworks-approach-to-the-dangers-of-context-corruption)补充了另一项检查。即使长度相同，前缀、位置或层也可能错配。对照[两种错页实验](Fireworks-AI.md#did-the-receiver-get-the-intended-state)，区分身份检查和内容检查。报告未附生产内核源码。

回到[分离式服务实验](../topics/distributed-serving/platform.md#固定平台实验)，按请求记录路由器预测的命中块数、实际恢复的块数、客户端收到首 token 的时刻和请求结束时刻。按 [SAGE 的时限分析](https://workbench.sage.org.ai/#/topics/slo-inference-execution)逐条判断请求是否同时满足首 token、最大 token 间隔和整条回答的时限。

## 注意力窗口

**当前 token 算在窗口里吗？** 对同一局部层，先确定位置 `p` 能读到的最早历史位置。下表取足够长的纯文本、因果注意力，只比较 [vLLM FlashAttention](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/attention/backends/flash_attn.py#L1077-L1083) 和 [SGLang 1.0.1](https://github.com/sgl-project/sglang/releases/tag/v1.0.1) 的 [FlashAttention 解码窗口](https://github.com/sgl-project/sglang/blob/v1.0.1/python/sglang/srt/layers/attention/flashattention_backend.py#L2836-L2857)。二元组表示向左、向右各看多远。

| 公开模型 | vLLM 传给后端的窗口长度 | SGLang 模型层的左跨度 | 两边构造的窗口 |
|---|---|---|---|
| [OpenAI](OpenAI.md) [gpt-oss](https://openai.com/index/introducing-gpt-oss/)，局部层与全局层交替 | [局部层保留配置值](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/model_executor/models/gpt_oss.py#L173-L188)，取[参考默认值 128](https://github.com/openai/gpt-oss/blob/277020131d524f06bed5f66b694a92ed7f6e5224/gpt_oss/torch/model.py#L17-L25) | [先减一](https://github.com/sgl-project/sglang/blob/v1.0.1/python/sglang/srt/models/gpt_oss.py#L119-L122) | `(127, 0)`，含当前共 128 个位置 |
| [Cohere Command A 03-2025 模型卡](https://huggingface.co/CohereLabs/c4ai-command-a-03-2025)，三层带 RoPE 的局部注意力接一层无位置编码的全局注意力 | [Cohere2](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/docs/models/supported_models.md#L383) 的[局部层加一](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/model_executor/models/commandr.py#L234-L254)，4,096 变成 4,097 | [直接使用 4,096](https://github.com/sgl-project/sglang/blob/v1.0.1/python/sglang/srt/models/commandr.py#L204-L220) | `(4096, 0)`，最左为 `p − 4096` |

**相差一个位置，可能提前释放一页。** 以 Command A 的局部层为例，假设 vLLM 使用 `SlidingWindowManager`，每页 16 个 token，`extra_retained_tokens=0`。已提交 `p` 个 token 时，[可跳过的前缀长度](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/single_type_kv_cache_manager.py#L1154-L1170)为 `max(0, p − 4096)`，[按整页向下取整](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/single_type_kv_cache_manager.py#L686-L710)。`p=4111` 时首个 KV 页的最后一个位置仍在窗口内，`p=4112` 才能移除这一页。在 CPU 上用模拟页表调用这两段函数，可移除页数依次为 0 和 1。若漏了模型层的加一，两次都会得到 1。

**再查归一化。** gpt-oss 的 [PyTorch 参考实现](https://github.com/openai/gpt-oss/blob/277020131d524f06bed5f66b694a92ed7f6e5224/gpt_oss/torch/model.py#L153-L173)为每个头的注意力分数追加一个可学习值，计算 softmax 后丢掉最后一列权重再乘 V。这个 sink 会改变分母，无需增设历史 KV 页。可用[常量输入核对数值](OpenAI.md#用常量输入核对-gpt-oss-注意力)。NVIDIA [TensorRT-LLM 1.4.0rc8 候选版](https://github.com/NVIDIA/TensorRT-LLM/releases/tag/v1.4.0rc8)的 [gpt-oss 适配器](https://github.com/NVIDIA/TensorRT-LLM/blob/v1.4.0rc8/tensorrt_llm/_torch/models/modeling_gpt_oss.py#L91-L103)遇到非 `TRTLLM` 注意力后端直接报错。以上代码不能说明托管 API 采用何种引擎。

**在 910B2 上怎么核对？** 若[插件](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/platform.py#L306-L328)选中 `AscendAttentionBackend`，[滑窗层走融合注意力](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/attention_v1.py#L1298-L1305)。非图捕获路径中，[带 sink 的分支](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/attention_v1.py#L951-L976)向 `npu_fused_infer_attention_score_v2` 传 `learnable_sink`，而[无 sink 的因果滑窗](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/attention_v1.py#L993-L1010)传 `pre_tokens` 和 `sparse_mode=4`。两路都传入滑窗长度，仍须按实际安装的 CANN 版本核对左边界。插件[兼容表列出 CANN 9.2.1](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/community/versioning_policy.md#L20-L26)。固定同一层的 Q、K，令未遮挡位置得分相等，分别扰动窗口最左位置和左侧相邻位置的 V。预期只有前者影响该层输出。仅凭 GPU 参数不能确认 NPU 数值相同。

**容量另算。** [Character.AI 2024 年报告图 1](https://blog.character.ai/optimizing-ai-inference-at-character-ai-2/) 中，每六层有一层全局注意力，多个全局层还共享 KV。估算显存应按独立存储的 KV 份数计。图中只画部分层，不能数图中的曲线推算全模型共享比例。

## 执行形状与数值

### 多命中一页，哪一维反而变大

[Amazon Web Services](AWS.md#trainium-上什么时候退回完整预填充) 的 Trainium2 和 Trainium3 可用 [vLLM Neuron v0.32.0.1.4.0](https://github.com/vllm-project/vllm-neuron/releases/tag/v0.32.0.1.4.0)。[兼容表](https://github.com/vllm-project/vllm-neuron/blob/v0.32.0.1.4.0/README.md#L136-L142)指定 vLLM 0.32.0 和 Neuron SDK 2.34.1。按[分段预填充示例](https://github.com/vllm-project/vllm-neuron/blob/v0.32.0.1.4.0/docs/design/vllm/prefix-caching.md#L268-L301)显式配置三档查询长度和三档 KV 分段长度。[编译目标](https://github.com/vllm-project/vllm-neuron/blob/v0.32.0.1.4.0/vllm_neuron/vllm/worker/neuron_worker.py#L2717-L2748)有九对，运行时还要看[启动的执行器](https://github.com/vllm-project/vllm-neuron/blob/v0.32.0.1.4.0/vllm_neuron/vllm/worker/neuron_worker.py#L891-L908)。

**CPU 小实验**　在上述标签的 vllm-neuron 仓库根目录运行。只加载[选桶函数](https://github.com/vllm-project/vllm-neuron/blob/v0.32.0.1.4.0/vllm_neuron/utils/bucket_utils.py#L600-L692)，需要 Python 3.10 或更高版本。设单条提示词 2,688 个 token，页长 128，DP 与 DCP 均为 1，本步处理全部未命中后缀。

```sh
python3 -B - <<'PY'
from runpy import run_path
ops = run_path("vllm_neuron/utils/bucket_utils.py")
bucket = ops["get_bucket_for_count"]
segment = ops["pick_kv_segment_size"]
for hit in (2048, 2176):
    q = bucket(2688 - hit, [512, 1024, 2048])
    kv = segment(hit, [1024, 2048, 4096])
    print(hit, q, kv)
PY
```

- **V1 模型执行器的选段规则**　上述 CPU 示例输出 `2048 1024 2048` 和 `2176 512 4096`，依次为命中量、填充后的查询长度和 KV 段长。后缀从 640 缩到 512，历史长度却跨过 2,048。选段先最小化段数，再减少尾部浪费，因此选一个长度 4,096 的段，放弃两个长度 2,048 的段。[V1 调用点](https://github.com/vllm-project/vllm-neuron/blob/v0.32.0.1.4.0/vllm_neuron/vllm/worker/neuron_model_runner.py#L5574-L5591)还要求查询桶长度是 128 的倍数，否则段长为 0，走完整预填充。
- **V2 模型执行器的差异**　[初始化时取首档](https://github.com/vllm-project/vllm-neuron/blob/v0.32.0.1.4.0/vllm_neuron/vllm/worker/neuron_model_runner_v2.py#L719-L726)，[该预填充分支](https://github.com/vllm-project/vllm-neuron/blob/v0.32.0.1.4.0/vllm_neuron/vllm/worker/neuron_model_runner_v2.py#L6801-L6819)沿用它。相同的 KV 桶列表在两次请求中都取 1,024。以上长度描述编译形状，不能当作实读字节或时延。对照[固定平台的前缀实验](../topics/kv-cache-memory/platform.md#固定平台实验)时，另记实际少算的 token。

### 同一批请求会触发哪条路径

| 工程入口 | 判断条件 | 容易漏掉的对照 |
|---|---|---|
| [AMD](AMD.md#从批内行数定位-qkv-投影分块) · [ATOM #4396](https://github.com/ROCm/ATOM/pull/4396)，2026-12-14 合入 | GLM-5.3 在 8 × MI355X、TP8、MTP 草稿长度为 3 时，两个请求可形成 8 行。若采用 128 × 128 分块 FP8、每个 wave 处理一个头且索引在内核外，[QKV 投影选择器](https://github.com/ROCm/ATOM/blob/9b009e926bfecf43809239d4d57cac5051c17670/atom/models/glm52/mono/kernels/layout.py#L303-L322)对恰好 8 行的输入选 8。增至 10 行时选 6。 | 继续读[格式分支](https://github.com/ROCm/ATOM/blob/9b009e926bfecf43809239d4d57cac5051c17670/atom/models/glm52/mono/kernels/kernel.py#L292-L301)与[最终行数](https://github.com/ROCm/ATOM/blob/9b009e926bfecf43809239d4d57cac5051c17670/atom/models/glm52/mono/kernels/kernel.py#L388-L400)。换权重格式后的两步返回值见档案。PR 的 AgentX 回放固定接受长度为 2.94，并发 2 时相邻 token 间隔的 P90 从 3.99 降至 3.81 ms。PR 还改变了索引器的量化，收益无法单独归因于分块。 |
| Snowflake · [Arctic Inference](https://www.snowflake.com/en/blog/engineering/arctic-inference-shift-parallelism/)，[v0.3.0](https://github.com/snowflakedb/ArcticInference/releases/tag/v0.3.0) | [插件](https://github.com/snowflakedb/ArcticInference/blob/v0.3.0/arctic_inference/vllm/plugin.py#L27-L55)默认关闭。设置 `ARCTIC_INFERENCE_ENABLED=1` 并保留检查时，要求 CUDA 和[精确匹配 vLLM 0.26.0](https://github.com/snowflakedb/ArcticInference/blob/v0.3.0/arctic_inference/utils.py#L16-L34)，版本不符时入口抛出 `RuntimeError`，与工具函数注释中的静默跳过不同。 | [Shift Parallelism](https://github.com/snowflakedb/ArcticInference/blob/v0.3.0/arctic_inference/vllm/model_runner.py#L641-L666) 需已启用 Ulysses 且加载了 `shift_model`。每步调度 token 总数不超过阈值时走张量并行，超过时走原来的序列并行路径。比较阈值两侧时固定请求数。此快照与本仓基线版本不匹配。 |

**同一请求单跑和混批，结果相同吗？** [Thinking Machines Lab](https://thinkingmachines.ai/blog/defeating-nondeterminism-in-llm-inference/) 的[最小对照](https://github.com/thinking-machines-lab/batch_invariant_ops/blob/f22b1fbe534b1fe045080f44a970a441caaf3c4f/README.md#L41-L55)比较单行矩阵乘与整批乘完取首行。其 [vLLM 演示](https://github.com/thinking-machines-lab/batch_invariant_ops/blob/f22b1fbe534b1fe045080f44a970a441caaf3c4f/deterministic_vllm_inference.py#L1-L27)依赖的 [#24583](https://github.com/vllm-project/vllm/pull/24583) 已关闭未合入。vLLM 0.32.0 的[硬件支持表](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/docs/features/batch_invariance.md#L18-L24)未列 Ascend。在 Ascend 插件的[非图捕获、无 sink、无滑窗的因果分支](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/attention_v1.py#L1011-L1032)中，开启 `VLLM_BATCH_INVARIANT` 会把混合批的预填充和解码拆开。保持贪心采样，比较该请求单独运行与混批时的逐步 logits 和算子调用次数。仅凭该分支无法保证整个模型的输出逐位相同。

## 投机解码计数

**三个草稿 token 只接受第一个，到底拒绝了几次？** 设普通文本生成采用贪心验证。草稿模型提出 `A B C`，目标模型在第二处选出 `X`，本轮返回 `A X`。没有结束符、停止串、语法过滤或抢占。从三套实现中提取计数片段，在 CPU 上用模拟输入逐一核对接受 0 到 3 个草稿 token 的情形，未运行完整引擎。

| 看哪里 | 本轮会记什么 | 计数单位 |
|---|---|---|
| [Meta](Meta.md#投机验证后哪些状态要回退) · [ExecuTorch 1.7.0](https://github.com/pytorch/executorch/releases/tag/v1.7.0) 的 Muse Glimmer CUDA DFlash 批处理 | [锚点和草稿](https://github.com/pytorch/executorch/blob/v1.7.0/examples/models/muse-glimmer/runtime/cuda_dflash_executor.cpp#L1410-L1420)共 4 个逻辑验证位置。[返回序列](https://github.com/pytorch/executorch/blob/v1.7.0/examples/models/muse-glimmer/runtime/cuda_dflash_executor.cpp#L38-L53)含 1 个已接受的草稿 token 和 1 个纠正 token。[计数器](https://github.com/pytorch/executorch/blob/v1.7.0/examples/models/muse-glimmer/runtime/cuda_dflash_executor.cpp#L1452-L1473)给 `rejected` 加 **1**。 | 没有全收的轮次。纠正 token 留给下一步消费。 |
| [Microsoft](Microsoft.md#用验证日志区分匹配和提交) · [ONNX Runtime GenAI 0.20.0](https://github.com/microsoft/onnxruntime-genai/releases/tag/v0.20.0) 的 Engine 贪心路径 | [逐位比对](https://github.com/microsoft/onnxruntime-genai/blob/v0.20.0/src/engine/scheduled_requests.cpp#L588-L614)到 `B` 为止。`accepted=1`，[`evaluated=2`](https://github.com/microsoft/onnxruntime-genai/blob/v0.20.0/src/engine/request.cpp#L777-L786)，包括首个不匹配位置。 | 提交时计入的候选数。对照组让 `A` [触发停止串](https://github.com/microsoft/onnxruntime-genai/blob/v0.20.0/src/engine/request.cpp#L729-L775)，此时 `evaluated=1`，即使上游已比对到 `B`。 |
| vLLM 0.32.0 调度器 | 从返回的两个 token 中[扣除目标模型采样的一个](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L150-L159)，得 1 个已接受的草稿 token。[未接受的草稿数](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L2110-L2135)为 **2**，包括首个分歧之后的 `C`。 | 被舍弃的草稿槽位，用于回退计算进度。 |

想对齐不同版本的第 3 位接受率，可接着读[解码工业页的日志分母](../topics/decoding-acceleration/industry.md#what-the-serving-code-actually-controls)。

复核[固定平台的投机实验](../topics/decoding-acceleration/platform.md#固定平台实验)时，按请求和步同时记录提案数、实际验证行数、提交量和累计用时。若三个草稿 token 全收，Meta 的拒绝计数增量变为 0，Microsoft 检查 3 个候选，vLLM 回退 0 个槽位。

## 取材范围

2027-01-01（北京时间）查阅 [AI Infra Atlas](https://infra.tokendancehub.com/)。同一企业可有多张工业界卡片，归并口径见[中国工程索引](china-engineering.md)。这里按具体问题筛选，跨表出现的 NVIDIA 只计一次。

11 个对照可核对实现或示例。Cohere 的模型定义来自模型卡，窗口代码归 vLLM 和 SGLang 上游。Baseten 的路由实验、Fireworks 的校验机制与 Character.AI 的跨层共享仅按报告解读。其他公开项目见各自档案。
