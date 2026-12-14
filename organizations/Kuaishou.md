# Kuaishou / Kwai

Distinct public evidence for **multimodal model execution requirements** and **a commercial inference service surface**. The team's hosted portfolio is not evidence that it invented all underlying model-server kernels.

[← Organizations](README.md)

## Verified public signals

| Official source | Inference concern | Evidence boundary |
|---|---|---|
| [Keye-VL 2.0](https://github.com/Kwai-Keye/Keye) (2026 model source) | 30B-class / 3B-active visual-language MoE with DSA-style sparse attention and a published 256K long-video context target; specialized encoding, indexer and KV workload. | **Model architecture and release**, not a newly disclosed Kuaishou production serving engine. Distinguish Keye-owned checkpoints from third-party models hosted by StreamLake. |
| [StreamLake Vanchin model deployment](https://www.streamlake.com/document/WANQING/mf6l61u2aijzj4m3ly8) (service docs) | Dedicated online model deployments, resource isolation, elastic scaling and endpoint management. | An **API/product contract**, not source for the internal scheduler, model placement or GPU kernels. |
| [Vanchin explicit context cache](https://streamlake.com/document/WANQING/mkxypaeruepm2t9mp78) | `create` returns an ID (default TTL 600 s); `prefix` reads it, while `append` **replaces the prefix under that ID**. Use separate IDs for independent conversation branches. | The example creates 195 prompt tokens, then reports 194 cached tokens. This is not a documented last-token recompute rule. The service recommends appending >64 tokens and does not guarantee success below 64. |
| [Vanchin release notes](https://www.streamlake.com/document/WANQING/mdptalisb06i7ai3zdd) (2026) | Publishes cache-hit counters and prompt/completion token observability in inference endpoints. | Monitoring capability is not an independent throughput result or unique cache algorithm. |

<a name="research-reading-angle"></a>

**Kling 4.0** is a separate hosted video generation line. The [Oct 15 launch](https://ir.kuaishou.com/news-releases/news-release-details/kling-ai-officially-launches-next-generation-kling-40-raising) reports up to 30 seconds of output in one generation. Output clip length measures neither wall-clock latency nor first-frame delivery.

## Does top-2,048 remove the dense attention work?

**Not in the reference path.** The checkpoint's [AutoModel mapping and indexer config](https://huggingface.co/Kwai-Keye/Keye-VL-2.0-30B-A3B/blob/ff14eaa3f0f7bdff8b1ec9d99615907eff215514/config.json#L7-L57) select a [mask implementation](https://huggingface.co/Kwai-Keye/Keye-VL-2.0-30B-A3B/blob/ff14eaa3f0f7bdff8b1ec9d99615907eff215514/modeling_keye_topk_mask_30ba3b.py#L429-L505) that forms full QK scores, then adds the top-k mask. Selecting fewer positions does not shrink that matrix.

**Trace the [H800 deployment](https://huggingface.co/Kwai-Keye/Keye-VL-2.0-30B-A3B/blob/ff14eaa3f0f7bdff8b1ec9d99615907eff215514/README.md#L73-L119) separately.** The [Keye SGLang fork](https://github.com/Kwai-Keye/sglang/blob/750ca35632a69a99e02761532da6810e102b92c8/python/sglang/srt/server_args.py#L2309-L2337) auto-selects `keye_sa` for unset backends under its Hopper/CUDA gate and sets 64-token pages. [Prefill](https://github.com/Kwai-Keye/sglang/blob/750ca35632a69a99e02761532da6810e102b92c8/python/sglang/srt/layers/attention/keye_sa_backend.py#L666-L701) deduplicates selected blocks and passes a query mask to a sparse kernel. [Decode](https://github.com/Kwai-Keye/sglang/blob/750ca35632a69a99e02761532da6810e102b92c8/python/sglang/srt/layers/attention/keye_sa_backend.py#L713-L760) instead presents selected token slots as the FlashAttention page table. The one-token view is not a one-token allocation policy. [HiCache](https://github.com/Kwai-Keye/sglang/blob/750ca35632a69a99e02761532da6810e102b92c8/python/sglang/srt/server_args.py#L3226-L3234) forces direct I/O with this decode backend to handle the indexer buffer. These are fork behaviors, not claims about Vanchin internals.
