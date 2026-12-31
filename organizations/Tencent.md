# Tencent

[← Organizations](README.md) · [← Home](../README.md) · [共享缓存失败](china-engineering.md#路由与状态交接) · [专题对照](../topics/kv-cache-memory/industry.md)

## 前缀树命中后还有多少块能用

**腾讯 KsanaLLM。** [0.9.3 回归用例](https://github.com/Tencent/KsanaLLM/blob/0.9.3/csrc/cache_manager/prefix_cache_manager_test.cpp#L997-L1033)先用 128 个 token 填满 8 块，再用 120 个 token 探测出 7 个共享块。驱逐编号 5、6 的滑窗块后，原 128 个 token 只剩 5 块可共享，另需 3 块。[同版实现](https://github.com/Tencent/KsanaLLM/blob/0.9.3/csrc/cache_manager/prefix_cache_manager.cpp#L364-L401)在需要对齐且未开编码器重放时截断，[后续主线实现](https://github.com/Tencent/KsanaLLM/blob/d4084e26ae6cdd091f80caa358b18ac079a42e39/csrc/cache_manager/prefix_cache_manager.cpp#L378-L414)还会检查 `keep_all_fa_blocks`。

**腾讯云 TACO 与社区。** [FlexKV 的分层写入测试](https://github.com/taco-project/FlexKV/blob/4cb1ba656aad8031e16dc7d1c8d9dede7104cb4e/tests/test_transfer_failure_propagation.py#L424-L454)模拟设备到 CPU 已完成、接着写 SSD 失败。CPU 索引仍有块，SSD 索引和暂存占用都归零。复查失败时同时读任务状态和各层可用块数。这个用例不要求将 FlexKV 接到上面的 KsanaLLM。

**推测解码。** 看 [DSpine 的目标与草稿配对](#how-many-tokens-does-a-dspine2-draft-propose)和[实际验证口径](global-engineering.md#投机解码计数)。AngelSpec 提供训练工具，托管接口没有公开每轮使用的草稿器。

<a name="official-model-family-coverage-updated-2026-11-20"></a>

## Official model-family coverage

**First-party model list:** [Tencent HY model center](https://llm.hunyuan.tencent.com/), [Tencent Hunyuan portal](https://hunyuan.tencent.com/) and [cloud migration notices](https://cloud.tencent.com/document/product/1729/131925). Use the provider's notices to distinguish IDs already retired from the separate Dec 30 TokenHub migration below.

| Official family | Execution / model context | Primary source |
|---|---|---|
| **Hy4.1-flash (December 2026)** | The [42-layer model](https://huggingface.co/tencent/Hy4.1-flash/blob/e08355106a4203e212bc512c809912a28d2509ff/README.md#L69-L86) includes a 0.85B DFly2.1 drafter. Its layers reuse target sparse KV and up to 2,048 selected positions. The model card adds one last-layer hidden state to the P/D handoff. | [Weights and draft contract](https://huggingface.co/tencent/Hy4.1-flash/blob/e08355106a4203e212bc512c809912a28d2509ff/README.md#L287-L293) · [AngelSpec training and export](https://github.com/Tencent/AngelSpec/pull/27) |
| **Hy4-flash (November 2026, distinct open-weight model)** | Official [architecture/code](https://github.com/Tencent-Hunyuan/Hy4-flash) describes about **220B total including ~64B Engram**, **12B active/token** (rounded), 1M context and text/image inputs. 42-layer backbone (12 sparse + 30 SWA), LatentMoE with 16/512 routed experts plus shared expert, and a built-in **0.85B DFly2 5-layer drafter** reusing the target KV/index. Public model weights/deployment guide do not establish independent performance on Ascend 910B2. | [Official Hy4-flash code and model card](https://github.com/Tencent-Hunyuan/Hy4-flash) |
| **Hy4 (Nov 4 API announcement; Nov 20 open-weights/source evidence)** | [Official Hy4 artifact](https://github.com/Tencent-Hunyuan/Hy4) now independently documents a **770B-total / 49B-active language backbone, 78 layers, 1M context, Gated DSA + cross-layer IndexCache, iHC, 3.3B five-layer DFly2 drafter**, plus **Hy4 / Hy4-FP8 / base downloadable weights**, system card, and separate vLLM/SGLang recipes. These are **verified final-model source disclosures**, not specifications inferred from Preview. Open-source deployment examples do **not** establish Ascend 910B2 parity. | [Official final-model code + weights](https://github.com/Tencent-Hunyuan/Hy4) · [Nov 4 announcement](https://www.tencent.com/tencent-launches-hy4-joining-the-ranks-of-the-worlds-leading-open-source-ai-models/) |
| **Hy4-preview (2026-08-28)** | 770B total / 49B active MoE, 1M context; Gated DeepSeek Sparse Attention with cross-layer IndexCache, iHC residual pathway and a native MTP layer. These specifications belong to the **Preview artifact only**; the repo itself describes the architecture as inspired by DeepSeek and GLM. | [Official Preview repository](https://github.com/Tencent-Hunyuan/Hy4-preview) |
| Hy3 / Hy3-preview | Predecessor model family: 295B/21B MoE, 256K context and a native 3.8B MTP layer; official deployment guidance covers vLLM and SGLang. | [Hy3](https://github.com/Tencent-Hunyuan/Hy3) · [official model center](https://llm.hunyuan.tencent.com/) |
| Hy-MT2-30B-A3B / Hy-MT2-7B / Hy-MT2-1.8B | Multilingual translation; one MoE variant and smaller dense deployments | [Tencent HY model center](https://llm.hunyuan.tencent.com/) |
| HY-1.8B-2Bit | Quantized edge/local deployment exemplar; not a general Hy3 checkpoint | [Tencent HY model center](https://llm.hunyuan.tencent.com/) |
| Hunyuan-A13B / Hunyuan-Large / HY 2.0 | Earlier MoE and model-family heritage, separate from current live access | [A13B code](https://github.com/Tencent-Hunyuan/Hunyuan-A13B) · [cloud product doc](https://cloud.tencent.com/document/product/1729/104753) |
| HY Vision 2.0 / HY-ASR 3.0 Preview | Vision-language understanding and speech recognition, distinct prefill/modal pipelines | [Official Hunyuan portal](https://hunyuan.tencent.com/) |
| HY Image3.5 Preview / HY-Video 1.5 / HY-3D 3.1 | Image/video/3D generation; adjacent to rather than identical to text autoregressive serving | [Official model portal](https://hunyuan.tencent.com/) · [TokenHub migration](https://cloud.tencent.com/announce/detail/2405) |
| Legacy Hunyuan T1/Turbo/TurboS/standard/role/translation | Historical API families **retired/replaced in 2026**; do not present their IDs as current | [Formal deprecation matrix](https://cloud.tencent.com/document/product/1729/131925) |

**Official naming rule:** HY model *portfolio* is not the same as legacy Tencent Cloud API model IDs; cite both and record retirement/TokenHub migration when recommending implementations.

**Multimodal retriever.** Tencent's [WeMM-Embedding-Omni-9B](https://huggingface.co/tencent/WeMM-Embedding-Omni-9B) includes BF16, FP8 and GGUF artifacts and handles video with an audio track. The output is a retrieval embedding, not a chat completion.

**Hosted migration.** [Tencent Cloud's notice](https://cloud.tencent.com/announce/detail/2602) sets Dec 30 at 00:00 UTC+8 as the start of automatic migration for eligible `hy3` callers to **`hy4-flash`**. Record the resolved model when replaying traffic. The notice neither names Hy4.1 as the destination nor confirms completion for any account.

**Where does DFly run?** The community plugin's [v0.35.0rc1 Hy4 guide](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc1/docs/source/tutorials/models/HY4-Flash.md#L9-L13), [rc2 Hy4 guide](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/docs/source/tutorials/models/HY4-Flash.md#L5-L13) and [Hy4.1 main guide](https://github.com/vllm-project/vllm-ascend/blob/3f890258a62f558a234ab4d8b8c9bd4c1223eb41/docs/source/tutorials/models/HY4.1-Flash.md#L9-L21) each qualify only 950DT. Only the last guide covers Hy4.1. It [pairs](https://github.com/vllm-project/vllm-ascend/blob/3f890258a62f558a234ab4d8b8c9bd4c1223eb41/docs/source/tutorials/models/HY4.1-Flash.md#L42-L47) W4A4 with BF16 Engram on Prefill and W4A8 with INT8 Engram on Decode. Both use FP8 KV. Only [Decode requests five speculative tokens](https://github.com/vllm-project/vllm-ascend/blob/3f890258a62f558a234ab4d8b8c9bd4c1223eb41/docs/source/tutorials/models/HY4.1-Flash.md#L384-L389). The [DFly2.1 training example](https://github.com/Tencent/AngelSpec/blob/a82c5bd89cdff9f984692b93e90fb1ebf5777af5/README.md#L76-L80) needs its own pinned vLLM build.

## Selected first-party model, runtime and inference-tooling sources

| Public work | Inference relevance | Primary source |
|---|---|---|
| **Hunyuan-A13B** | Efficient MoE model architecture with a low active-parameter footprint; inference-related architecture, not a serving scheduler. | [Official source](https://github.com/Tencent-Hunyuan/Hunyuan-A13B) |
| **Hy3** (2026) | 295B MoE / 21B activated, GQA, expert routing and native MTP head. Public vLLM/SGLang deployment guidance informs real serving compatibility; quality ranking is not a systems measurement. | [Official repository](https://github.com/Tencent-Hunyuan/Hy3) |
| **Hy4-flash / DFly2** (Nov 2026) | Hybrid MLA sparse/Sliding Window layout + Engram lookup; 5-layer DFly2 built-in speculation reuses target cache/index, and project documents vLLM/SGLang integration paths. **Do not transfer these parameter counts, runtime results or layer ratios to Hy4 final/Preview.** | [Official model/deployment repository](https://github.com/Tencent-Hunyuan/Hy4-flash) |
| **Hy4 (final; Nov 20 downloadable artifact checkpoint)** | **770B/49B MoE; 78 layers, Gated DSA/IndexCache/iHC** and a 3.3B DFly2 drafter. The [official README](https://github.com/Tencent-Hunyuan/Hy4) describes **KV Share + Index Share (Top-2048)** from corresponding target DSA layers, plus native vLLM/SGLang FP8 deployment recipes, a separate fine-tuning guide and system card. **Model checkpoint released ≠ independent serving benchmark or proved Ascend compatibility.** | [Official Hy4 repository / open weights](https://github.com/Tencent-Hunyuan/Hy4) · [model documentation](https://cloud.tencent.com/document/product/1823/132252) |
| **Hy4-preview** (2026) | 770B MoE / 49B activated; **Gated DeepSeek Sparse Attention** with cross-layer **IndexCache** reuse, iHC residual branches and an MTP head. Interesting for indexer reuse, sparsity, KV layout and expert placement; **preview model**, not independent engine/kernel evidence. | [Official repository](https://github.com/Tencent-Hunyuan/Hy4-preview) |
| **Hunyuan-Large** | Technical report and code for Tencent's large MoE model; inspect model architecture and sparse expert execution. | [Official source](https://github.com/Tencent-Hunyuan/Tencent-Hunyuan-Large) |
| **AngelSlim** | Model compression toolkit spanning PTQ/QAT, quantization-aware distillation and deployment tooling; it integrates AngelSpec as a submodule. It is not a serving engine. | [Official repository](https://github.com/Tencent/AngelSlim) |
| **AngelSpec** (2026) | Torch-native **speculative-drafter training** framework for MTP and block-parallel methods (DFly, DFlash, DFlare, Eagle3, DSpark, etc.). Training and target-model inference are disaggregated; Mooncake transfers hidden states over RDMA. This is drafter training infrastructure, not an inference runtime. | [Repository](https://github.com/Tencent/AngelSpec) · [Technical report](https://arxiv.org/abs/2607.25852) |
| **KsanaLLM** | Tencent's open-source LLM serving engine: prefix caching, multiple decoding modes and an optional Mooncake-backed global KV-cache connector. Its current public README documents Ascend **910B2C / CANN 8.0RC2**; treat this as that repository's documented legacy NPU path, not proof of Hy4 production deployment or CANN 9.x compatibility. | [Official repository](https://github.com/Tencent/KsanaLLM) |
| **Angel** | Tencent's distributed ML systems toolkit; useful background but broader than LLM inference. | [Official source](https://github.com/Tencent/Angel) |

### How many tokens does a DSpine2 draft propose?

The [Tencent plugin](https://github.com/Tencent/DSpine/blob/da98bf5396d4305a3b2c456ae23630db2edabd47/README.md#L23-L28) targets SGLang 1.0.0. Two published names end in `-b8`, but their launch arguments and state requirements differ.

| Target | Draft tokens excluding the anchor | Launch contract |
|---|---|---|
| [Qwen4-35B-A3B](https://huggingface.co/tencent/Qwen4-35B-A3B-DSpine2-b8/blob/a548885901d0483d8ccf015593de2b10b2169a0d/README.md#L37-L41) | Seven, with sparse KV reads and recurrent GDN state | The [plugin example](https://github.com/Tencent/DSpine/blob/da98bf5396d4305a3b2c456ae23630db2edabd47/README.md#L131-L148) uses `DSPINE2`, eight slots and TP1. Pin the FP8 target in the [draft metadata](https://huggingface.co/tencent/Qwen4-35B-A3B-DSpine2-b8/blob/a548885901d0483d8ccf015593de2b10b2169a0d/config.json#L1-L9). The [card example](https://huggingface.co/tencent/Qwen4-35B-A3B-DSpine2-b8/blob/a548885901d0483d8ccf015593de2b10b2169a0d/README.md#L53-L62) omits the target's `-FP8` and the drafter's `-b8` suffixes. |
| [DeepSeek-V4.1-Flash-1214](https://huggingface.co/tencent/DeepSeek-V4.1-Flash-1214-DSpine2-b8/blob/d5ccbc3d21a242c2a2f09daaf7a39c59e5f3fae9/README.md#L34-L38) | Eight, with sparse MLA reads and a local window | The [command](https://huggingface.co/tencent/DeepSeek-V4.1-Flash-1214-DSpine2-b8/blob/d5ccbc3d21a242c2a2f09daaf7a39c59e5f3fae9/README.md#L51-L64) uses `DSPINE`, [nine verification slots](https://huggingface.co/tencent/DeepSeek-V4.1-Flash-1214-DSpine2-b8/blob/d5ccbc3d21a242c2a2f09daaf7a39c59e5f3fae9/config.json#L147-L166) and TP8/EP8. |

The [GLM-5.3-Flash listing](https://github.com/Tencent/DSpine/blob/da98bf5396d4305a3b2c456ae23630db2edabd47/README.md#L43-L45) links a `-b8` draft while the [command](https://github.com/Tencent/DSpine/blob/da98bf5396d4305a3b2c456ae23630db2edabd47/README.md#L171-L181) omits that suffix. Public weight access for that pair remains unverified. None of these recipes identifies the drafter behind a hosted endpoint.

### FlashTopK: when does a sparse indexer have to score densely?

[FlashTopK](https://github.com/Tencent-Hunyuan/FlashTopK/blob/fe59a167d81198c431c44f3f4390501a4ad19b52/README.md#support) fuses scoring and selection for token-level sparse attention (32 × 128 indexers, FP8/BF16). It samples a threshold **without accepting an approximate answer**. The [selector](https://github.com/Tencent-Hunyuan/FlashTopK/blob/fe59a167d81198c431c44f3f4390501a4ad19b52/flashtopk/topk.py#L368-L446) can bypass sampling altogether for short KV when pruning is off and the score table fits its limits. Otherwise, track candidate overflow and underfill per query chunk:

- **1–64 bad rows:** gather those queries and rescore their windows densely. **65 or more:** rescore the entire chunk in tiles. [Device triage](https://github.com/Tencent-Hunyuan/FlashTopK/blob/fe59a167d81198c431c44f3f4390501a4ad19b52/flashtopk/kernels/triage.py#L66-L116) uses a [64-row limit](https://github.com/Tencent-Hunyuan/FlashTopK/blob/fe59a167d81198c431c44f3f4390501a4ad19b52/flashtopk/kernels/selection.py#L85); [recovery](https://github.com/Tencent-Hunyuan/FlashTopK/blob/fe59a167d81198c431c44f3f4390501a4ad19b52/flashtopk/recovery.py#L1-L15) runs without a host decision. A run with the same total number of bad rows can cost more if they cluster in one chunk.
- The [authors' benchmark](https://github.com/Tencent-Hunyuan/FlashTopK/blob/fe59a167d81198c431c44f3f4390501a4ad19b52/docs/performance.md#setup) compares full causal prefill at K=2,048 against dense scoring + FlashInfer selection, including trained and untrained GLM-5.1 indexer inputs. These are selector timings, not Hy4 serving throughput. [Contiguous keys and one window per row](https://github.com/Tencent-Hunyuan/FlashTopK/blob/fe59a167d81198c431c44f3f4390501a4ad19b52/README.md#roadmap) exclude direct use on a paged decode cache.

[FlashTopK #16](https://github.com/Tencent-Hunyuan/FlashTopK/pull/16) added a different path after [v0.1.1](https://github.com/Tencent-Hunyuan/FlashTopK/releases/tag/v0.1.1). For [four-head QSA](https://github.com/Tencent-Hunyuan/FlashTopK/blob/4a1d2c1d2230592be0eba5d6c1a7b68a951a6c50/docs/api.md#L23-L35) on [SM90/SM100](https://github.com/Tencent-Hunyuan/FlashTopK/blob/4a1d2c1d2230592be0eba5d6c1a7b68a951a6c50/docs/api.md#L102-L107), the [selector scans all keys](https://github.com/Tencent-Hunyuan/FlashTopK/blob/4a1d2c1d2230592be0eba5d6c1a7b68a951a6c50/flashtopk/topk.py#L5-L19) with adaptive pruning disabled. Keep that workload separate from the 32-head pruning experiment.

## Product and organization context

[TokenHub](https://cloud.tencent.com/product/tokenhub) exposes model access. [Tencent AI strategy dialogue](https://www.tencent.com/tencent-cloud-debuts-productivity-agent-suite-creating-a-new-gateway-to-ai-for-users-and-enterprises/) · [Tencent Cloud ecosystem update](https://www.tencent.com/zh-cn/tencent-cloud-accelerates-international-growth-advances-enterprise-ai-and-expands-global-partnerships/) describe applications and adoption. Neither identifies the engine used by those products.

## Recursive self-improvement — separate the two public claims

[Hy4-preview](https://www.tencent.com/tencent-releases-and-open-sources-tencent-hy4-preview/) 报告算子融合与通信调整后端到端吞吐提高 31.8%。文中缺少按上下文长度和并发分组的完整复现条件。

[Hy4 正式发布](https://www.tencent.com/tencent-launches-hy4-joining-the-ranks-of-the-worlds-leading-open-source-ai-models/)中的 Hyra 2.0 优化针对预训练基础设施，不能用来验证上述推理结果。
