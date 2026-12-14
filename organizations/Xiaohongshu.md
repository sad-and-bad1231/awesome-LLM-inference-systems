# Xiaohongshu / Rednote AI Infrastructure

The public [RAI Studio](https://github.com/redai-studio) organization identifies itself as Xiaohongshu's AI Infra team. Its work spans model serving, caching, training–rollout coordination and heterogeneous accelerator deployment; **model ownership is not a prerequisite for systems relevance**.

[← Organizations](README.md)

**Model preview.** [dots3-note-prev](https://huggingface.co/dots-studio/dots3-note-prev) is a downloadable 280B/16B-active multimodal checkpoint with up to 512K context. It accepts text, images, audio and video and generates text. The card's FP8 single-node eight-GPU recipe is an example deployment, not evidence that HYPIC is enabled on the hosted service.

## First-party software and research

| Source | Mechanism | Evidence boundary |
|---|---|---|
| [HYPIC](https://github.com/redai-studio/HYPIC) · [ATC 2026](https://doi.org/10.1145/3828523.3857127) · [preprint](https://arxiv.org/abs/2607.01299) | **Position-independent segment caching** for hybrid linear/full-attention models: cache transition operators for recurrent state composition; recompute a seam window for full attention; parallelize cold segments. Implemented on **SGLang v0.5.14** with benchmark/replay examples. | Authors report TTFT/QPS improvements on selected hybrid models and workloads; cached state composition is **approximate where recomputation is bounded** and requires a quality oracle. The HYPIC fork is not automatically upstream SGLang support. |
| [Relax](https://github.com/redai-studio/Relax) (released software) | Asynchronous multimodal post-training stack using Ray Serve, SGLang rollout workers and a streaming transfer queue; separates training and inference resources. | **RL rollout** infrastructure, **not** evidence of production online serving Goodput or a new inference kernel. |
| [RAI Studio infrastructure map](https://github.com/redai-studio) (first-party team statement) | **Red Token Hub** model-serving layer describes model onboarding, request routing, KV reuse, reliability and scaling; other layers include model-production and accelerator-management infrastructure. | A public organizational architecture statement, **not** an open codebase or separately benchmarked routing implementation. |
| [PIPO research implementation](https://github.com/redai-studio/PIPO) | Architectural experiment in latent multi-token prediction, relevant to future generation/decode workloads. | Model/architecture research; no production serving advantage inferred. |

<a name="research-reading-angle"></a>

## Does a 16-token hit save 16 token evaluations?

In HYPIC's `transition_rope_recompute` mode, take one 16-token **middle** segment hit between two misses. [Matching](https://github.com/redai-studio/HYPIC/blob/4a91d3e3a77ba73d6e061a1470faa6702e780384/python/sglang/srt/pic/picache.py#L267-L321) logs all 16 hit tokens, but returns only eight reusable slots at the default seam width. [The units change at one](https://github.com/redai-studio/HYPIC/blob/4a91d3e3a77ba73d6e061a1470faa6702e780384/python/sglang/srt/pic/__init__.py#L8-L18): `PIC_SEAM_SINK=1` means 100% of the 15 eligible tokens, leaving **one** slot; `2` means two tokens, leaving **14**. The first segment skips this seam and the final segment is excluded from lookup. Compare returned slots and recomputed positions, not just the match log.

## Can a cancelled cache transfer release its pages?

[Nebula](https://github.com/redai-studio/Nebula/blob/d9aead7bf69f509fa7171986b0e79fed3ca1ee52/requirements/versions.json) separates *which state can be reused* from *which worker may write it*. Its SGLang v0.5.22 and Dynamo v1.6.0 forks are distinct from the original HYPIC release. The [algorithm matrix](https://github.com/redai-studio/Nebula/blob/d9aead7bf69f509fa7171986b0e79fed3ca1ee52/docs/algorithms.md#L7-L24) lists six backends, but the distributed examples exercise HYPIC, with page size one and chunked prefill off.

A [NIXL regression test](https://github.com/redai-studio/Nebula/blob/d9aead7bf69f509fa7171986b0e79fed3ca1ee52/tests/integrations/sglang/test_nixl_lifecycle.py#L192-L216) marks the room failed while one staging operation is outstanding. The sender still polls as **Transferring**; only after drain does it report **Failed**. On the [destination](https://github.com/redai-studio/Nebula/blob/d9aead7bf69f509fa7171986b0e79fed3ca1ee52/python/nebula/integrations/sglang/transfer/scatter_xfer.py#L655-L685), a quarantined slot cannot be reclaimed by timeout alone. A late write can release the slot without injecting stale state into a locally recomputed segment. Request cancellation, DMA completion and eligibility for reuse are three separate events.

## Can a published optimization be applied to its stated base?

[RedRSI-Serve](https://github.com/redai-studio/RedRSI-Serve/blob/eafd577b723b805f5c689dfb97bda9e0fc1a62fd/engines/README.md) separates policy refresh, code/graph replacement and cached restart. The [16×950DT Qwen-VL report](https://github.com/redai-studio/RedRSI-Serve/blob/eafd577b723b805f5c689dfb97bda9e0fc1a62fd/engines/releases/vllm-ascend-16xAscend950DT-Qwen-VL/README.md#L5-L13) compares 9.60 QPS with **0.50 at bring-up** (19.2×) or **3.20 after expert tuning** (3×). Neither ratio measures hot-swap overhead.

For the **separate 16×910C DS-V4.1** bundle, the [installer](https://github.com/redai-studio/RedRSI-Serve/blob/eafd577b723b805f5c689dfb97bda9e0fc1a62fd/engines/releases/vllm-ascend-16xAscend910C-DS-V4.1/install_engine.sh#L58-L66) targets [vLLM-Ascend v0.8.5rc1](https://github.com/vllm-project/vllm-ascend/tree/ec27af346ae812f4bd29565d3eb46f0dfc653ba9). A clean `git apply --recount --check` of the published [patch](https://github.com/redai-studio/RedRSI-Serve/blob/eafd577b723b805f5c689dfb97bda9e0fc1a62fd/engines/releases/vllm-ascend-16xAscend910C-DS-V4.1/engine.patch) fails: neither `vllm/v1/core/sched/output.py` nor `vllm_ascend/ops/fused_moe/token_dispatcher.py` exists in that checkout. The patch adds a routing-buffer helper but no call to it. Treat those edits as ideas pending a matching base and call site, not a runnable reproduction on that tag.
