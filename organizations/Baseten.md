# Baseten

从 [Truss 构建样例](https://github.com/basetenlabs/truss/blob/0963bc8bac90a2af43101cc7029c4165b5a4219c/README.md#L89-L119)拆开三个变量。构建卡数决定量化阶段能否装下模型，服务配置决定副本内如何切分，路由实验再改变请求落在哪个副本。复现时先锁住前两项，再用相同的到达序列比较随机、只看负载和兼顾前缀三组。

[← Organizations](README.md) · [路由对照](global-engineering.md#改了权重为什么选路不变) · [专题对照](../topics/distributed-serving/industry.md)

## First-party stack

| Artifact | Distinct system contribution | Evidence boundary |
|---|---|---|
| [Truss build example](https://github.com/basetenlabs/truss/blob/0963bc8bac90a2af43101cc7029c4165b5a4219c/README.md#L89-L119) | Qwen2.5-3B-Instruct: FP8 weights, an 8,192-token limit, two build GPUs, then TP1 on one L4. The [configuration](https://github.com/basetenlabs/truss/blob/0963bc8bac90a2af43101cc7029c4165b5a4219c/truss/base/trt_llm_config.py#L75-L97) distinguishes `fp8` (16-bit KV) from `fp8_kv`. | Build-time GPU memory is a quantization constraint, not a two-GPU serving requirement. This is a recipe, not a speed or quality measurement. |
| [Batched speculation in TensorRT-LLM](https://www.baseten.co/blog/how-we-built-production-ready-speculative-decoding-with-tensorrt-llm/) | The original integration had two bottlenecks: submitting target-verification requests one at a time prevented batching; charging already-cached prefix tokens against chunked-prefill budgets kept batches small even after submissions were grouped. | Historical design, not a current runtime defect. The [Truss validator](https://github.com/basetenlabs/truss/blob/0963bc8bac90a2af43101cc7029c4165b5a4219c/truss/base/trt_llm_config.py#L378-L412) now rejects the old external-draft build mode and points to lookahead or the v2 stack. The [current stack overview](https://www.baseten.co/resources/guide/the-baseten-inference-stack/) describes the hosted service, not an open implementation of its traffic policy. |
| [Inference Engineering Book](https://www.baseten.co/inference-engineering/book/04-software/inference-engines) (2026) | Compares vLLM, SGLang and TensorRT-LLM for workload-dependent deployment engineering. | Educational resource, **not** a new benchmark or technical paper for canonical admission. |

## Where does the next operation stall?

| Bottleneck | First-party implementation | Discriminating observation |
|---|---|---|
| CPU encoding before prefill | [Kimi K3 typed segments](https://www.baseten.co/blog/making-kimi-k3-tokenization-18x-faster-for-million-token-agentic-workloads/): keep the special-token permission on each segment and move chunking, BPE and ordered token-array assembly behind one Rust call. | The same special-token literal must produce different IDs in user text and structural markup. The 54-segment benchmark starts **after** rendering, with 52 pinned vCPUs and internally parallel encoding versus single-threaded public tiktoken. The separate 9.233 ms figure at 1M tokens is for a plain **K2.7** string, not K3 chat TTFT. |
| GPU dependency or host launch gap? | [DeepSeek V4.1 Flash 1017](https://www.baseten.co/blog/how-to-make-flash-models-even-faster-optimizing-deepseek-v41-flash-1017-fast/): programmatic dependent launch lets the mHC projection prefetch fixed weights while the preceding fused all-reduce finishes. In SGLang **prefill**, breakable CUDA graphs group submissions. | Prefetch can overlap, but the projection must still wait for its residual. Look for an earlier independent kernel prologue in the first case and fewer CPU submissions in the second. Neither observation alone establishes a service-level gain. |

## What did Dynamo change?

In [Baseten’s Qwen3 Coder 480B A35B stress test](https://www.baseten.co/blog/how-baseten-achieved-2x-faster-inference-with-nvidia-dynamo/), four replicas served prompts averaging about 50K tokens and outputs averaging 1K. Combining prefix overlap with GPU load reduced mean TTFT by 50% and mean TPOT by 34% versus **random placement**. The article reports an 89% hit rate. It leaves open the gain over a load-aware baseline. Compare [Ray’s session-hash control](Anyscale.md#who-chooses-decode-after-prefill) before attributing the full difference to KV locality.

The [operator’s stack description](https://www.baseten.co/blog/nvidia-dynamo-day-baseten-inference-stack/) separately names TensorRT-LLM for KV offload. Dynamo routing in this experiment establishes neither a particular offload tier nor that the replicas ran split P/D.

## How many policies can share a rollout worker?

[Base Labs’ December multi-LoRA study, Table 2 and Fig. 12](https://labs.baseten.co/articles/running-multi-lora-rl-inference-at-scale) gives a capacity example for GLM-5.3-Flash across eight GPUs. Preallocating 16 rank-64 adapter slots reserves about 29 GB per GPU even when idle. Including runtime buffers, available KV falls from 96 to 65 GB per GPU. The stated ceiling for concurrent 25,000-token rollouts falls from 230 to 156. Those are capacity limits, with no implied completion rate.

A request can wait for an adapter even with free KV blocks. Draining a resident policy lets active turns finish, while mid-turn eviction brings a waiting policy forward at the cost of copying weights and losing KV. Figure 14 also shows why recency can mislead. A superseded checkpoint can leave newer, unusable blocks in memory while LRU evicts an older prefix from a paused tool call. Compare wait by policy and repeated prefill after tool calls. [Historical LoRAX](Predibase.md#historical-runtime-one-base-model-many-adapters) exposes a different decision about which waiting adapter can enter.

## Engineering focus

For a serving comparison, record the *deployed* GPU count, weight and KV formats, request concurrency, admitted tokens and actual verification batch size. A faster speculator cannot recover verifier batches that never form.

**Status:** public Truss source and first-party engineering docs; unverified numerical advertising omitted.
