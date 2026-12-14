# Baseten

An inference infrastructure company with a useful public **deployment artifact**, plus kernel/engine selection guidance. This is a practical software operational layer, not a publicly complete proprietary decoder source release.

[← Organizations](README.md)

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

## Engineering focus

For a serving comparison, record the *deployed* GPU count, weight and KV formats, request concurrency, admitted tokens and actual verification batch size. A faster speculator cannot recover verifier batches that never form.

**Status:** public Truss source and first-party engineering docs; unverified numerical advertising omitted.
