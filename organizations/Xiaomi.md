# Xiaomi

**异宽 KV 写对了吗？** 从 [Pro-MOPD 的头维度](https://huggingface.co/XiaomiMiMo/MiMo-V2.6-Pro-MOPD/blob/e94b6b4e3b4fb80f7093c87a4c4e26b093dfc66a/config.json#L368-L374)到社区 [vLLM 写回测试](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/tests/models/test_mimo_v2_attention_backend.py#L172-L205)，沿着一次写入查。测试把六个 token 写到非连续槽位，含最后的 31 号槽。参考张量将 K 放在行首，V 紧随其后，并对比整个缓冲区。这样还能发现跨行错写。此检查针对公开实现，托管 UltraSpeed 的内核未由模型卡披露。

[← Organizations](README.md) · [← Home](../README.md) · [模型和后端](china-engineering.md#模型与推测解码) · [专题对照](../topics/kv-cache-memory/industry.md)

<a name="official-modelapi-family-coverage-2026-10-24"></a>

## Official model/API family coverage

**Authoritative listing:** [MiMo models API page](https://mimo.mi.com/docs/zh-CN/quick-start/summary/model) and [official release chronology](https://mimo.mi.com/docs/zh-CN/updates/model). The model-list API example contains older versions; deprecations override stale examples.

| Official model / API-ID grouping | State and inference significance | Primary source |
|---|---|---|
| `mimo-v2.6-pro` | Current flagship multimodal/long-context reasoning, 1M context | [Official models](https://mimo.mi.com/docs/en-US/quick-start/model) |
| `mimo-v2.6-flash` | Current cost/throughput-oriented generation tier | [Official models](https://mimo.mi.com/docs/en-US/quick-start/model) |
| `mimo-v2.6-pro-ultraspeed` | Current special high-speed API tier; not an independent published attention architecture | [Official models](https://mimo.mi.com/docs/en-US/quick-start/model) |
| `mimo-v2.5` / `mimo-v2.5-pro` | **Retired from API 2026-10-21**; historical 1M multimodal / trillion-class MoE | [Official deprecation note](https://mimo.mi.com/docs/zh-CN/quick-start/summary/model) |
| `mimo-v2.5-asr` | Speech recognition, different streaming serving path | [Official releases](https://mimo.mi.com/docs/en-US/updates/model) |
| `mimo-v2.5-tts` / `-voiceclone` / `-voicedesign` | TTS and speech customization API variants; not text-LLM model architectures | [Official model list API example](https://mimo.mi.com/docs/zh-CN/api/model/list-models) |
| MiMo-V2-Flash | Historical hybrid sliding-window/global attention + MTP, explicitly kept for architecture lineage | [Source](https://github.com/XiaomiMiMo/MiMo-V2-Flash) |

**Availability:** the [V2.6 announcement](https://mimo.mi.com/docs/en-US/updates/model) lists an UltraSpeed tier. The V2.5 engineering reports describe an earlier deployment; retiring those API IDs did not withdraw the open checkpoints.

## Selected first-party architecture and execution sources

| Public work | Inference relevance | Primary source |
|---|---|---|
| **MiMo-V2-Flash** | Hybrid sliding-window/global attention and MTP for reduced KV footprint and accelerated decoding; official deployment recipes. | [Official source](https://github.com/XiaomiMiMo/MiMo-V2-Flash) |
| **MiMo-V2.5-Pro** | Hybrid prefix cache: the full-attention prefix and its usable SWA tail can have different lifetimes. | [Production design, §§1–2](https://mimo.mi.com/docs/en-US/news/latest/updqate) · [target configuration](https://huggingface.co/XiaomiMiMo/MiMo-V2.5-Pro-FP4-DFlash/blob/6ab344a65f07b6335ae25d0856df89cdce96c095/config.json) |
| **V2.5-Pro-UltraSpeed × TileRT** | Expert-only MXFP4 and a parallel masked drafter on a persistent GPU pipeline. | [MiMo disclosure](https://mimo.mi.com/docs/en-US/news/latest/1000tps) · [TileRT engineering note](https://www.tilert.ai/blog/breaking-1000-tps-zh.html) · [drafter configuration](https://huggingface.co/XiaomiMiMo/MiMo-V2.5-Pro-FP4-DFlash/blob/6ab344a65f07b6335ae25d0856df89cdce96c095/dflash/config.json) |

### What does the V2.6 checkpoint enable?

**An unchanged ID can hide a checkpoint change.** Xiaomi's [tool-call analysis](https://mimo.xiaomi.com/blog/mimo-v2-6-tool-call-repetition) links the MOPD weights and dates the Pro and Flash API update to Sep 25 at 06:00 UTC+8. Both service IDs stayed the same. Record the revision before comparing tool-call counts, since fewer repeated calls shorten a task even at constant decoding speed.

The [V2.6-Flash-MOPD card, §§3–4](https://huggingface.co/XiaomiMiMo/MiMo-V2.6-Flash-MOPD/blob/2479e2d0029eca9a34cc7e7f55a121925f81908e/README.md) describes 39 windowed and nine global layers. Its five-layer DFlash-style drafter predicts seven future tokens. Yet the SGLang example selects EAGLE with three steps and a four-token draft budget; the vLLM command sets no speculative configuration. Distinguish the checkpoint's prediction horizon, the engine's configured budget and the tokens actually committed.

**What changes on Pro?** [V2.6-Pro-MOPD](https://huggingface.co/XiaomiMiMo/MiMo-V2.6-Pro-MOPD/blob/e94b6b4e3b4fb80f7093c87a4c4e26b093dfc66a/README.md#L120-L130) has 60 local and ten global layers. Its [target window](https://huggingface.co/XiaomiMiMo/MiMo-V2.6-Pro-MOPD/blob/e94b6b4e3b4fb80f7093c87a4c4e26b093dfc66a/config.json#L368-L374) spans 128 positions, while the draft window spans 1,024. The [Pro SGLang command](https://huggingface.co/XiaomiMiMo/MiMo-V2.6-Pro-MOPD/blob/e94b6b4e3b4fb80f7093c87a4c4e26b093dfc66a/README.md#L159-L179) sets page size 64 and `--swa-full-tokens-ratio 0.3`. Keep those settings fixed when measuring prefix reuse. The [weight metadata](https://huggingface.co/XiaomiMiMo/MiMo-V2.6-Pro-MOPD/blob/e94b6b4e3b4fb80f7093c87a4c4e26b093dfc66a/config.json#L351-L357) also pairs `quant_method: fp8` with `store_dtype: mxfp4`. Check the loaded kernel and cache dtype separately before estimating working memory. This recipe cannot identify the hosted UltraSpeed backend.

### Why can a matching prefix still require prefill?

V2.5-Pro has 10 full-attention layers and 60 sliding-window layers (W=128). Keeping every layer's KV for the lifetime of a shared radix node wastes the window savings. MiMo keeps separate physical pools, maps full indices to SWA slots, checks **both** pools at admission and transfers only valid SWA entries. A node can survive after its SWA slots are reclaimed. For a long prefix, walk back to a boundary whose last 128 slots are valid; a token match alone can point to overwritten data. Compare *safe reused tokens at fixed bytes*, not just the radix match rate.

### Why does the draft use a different window?

The V2.5-Pro-FP4-DFlash checkpoint's five-layer drafter taps target layers 0, 15, 31, 47 and 69. Its own SWA window is **1,024**, not the target's 128. It predicts a masked block in parallel and caps block size at eight to limit verification work. Xiaomi reports mean acceptance length 6.30 for coding, lower acceptance in general conversation. The headline 1,000+ output tokens/s on an eight-GPU node combines the draft, mixed precision and TileRT's persistent, warp-specialized execution. It does not isolate DFlash's gain or establish the same implementation for V2.6.
