# Cambricon / MLU

[← Organizations](README.md)

Cambricon publishes both a PyTorch backend and a **vLLM platform plugin**. The plugin is the better place to check which serving features compose; the older PyTorch release matrix alone cannot answer that.

| Source | System engineering | Boundary |
|---|---|---|
| [vllm-mlu · v0.11.2-dev](https://github.com/Cambricon/vllm-mlu/blob/dc984838c63aef3de46bbadedd82d9848a19c5d2/README.md#L3-L58) | Install the matching vLLM core with an empty device target, then load Cambricon's plugin. [Backend selection](https://github.com/Cambricon/vllm-mlu/blob/dc984838c63aef3de46bbadedd82d9848a19c5d2/vllm_mlu/platforms/mlu.py#L77-L95) sends MLA to FlashMLA and other attention to MLUFlashAttention. | The README specifies MLU370 or newer and a vendor SDK. Its DeepSeek-V4 announcement does not validate every model, cache and graph combination. |
| [torch_mlu](https://github.com/Cambricon/torch_mlu) | MLU PyTorch extension, backend registration and dependence on CNToolkit/CNNL/CNCL/BANGC OPS. | Repository's visible default/release branch documentation includes older PyTorch/CNToolkit pairs; **not proof of current vLLM model support or CANN compatibility**. |
| [Mooncake multi-backend transport](https://github.com/kvcache-ai/Mooncake) | Community KV transport/store releases list Cambricon support among many hardware targets. | **Third-party community interoperability**, not a Cambricon-owned Mooncake implementation or independently verified performance. |

**Can MLA keep both chunked prefill and prefix caching?** Read the [configuration rewrite](https://github.com/Cambricon/vllm-mlu/blob/dc984838c63aef3de46bbadedd82d9848a19c5d2/vllm_mlu/platforms/mlu.py#L148-L225) after the feature list. With MLA, switching off `VLLM_V1_USE_FULL_GRAPH` disables chunking; enabling DeepSeek MCC disables **both** chunking and prefix caching, even with full graphs. The scheduler class is selected *before* those rewrites. Its name alone cannot tell you whether the request was chunked. This can even prevent startup: with chunking disabled, the [next guard](https://github.com/Cambricon/vllm-mlu/blob/dc984838c63aef3de46bbadedd82d9848a19c5d2/vllm_mlu/platforms/mlu.py#L228-L244) rejects `max_num_batched_tokens < max_model_len` outside benchmark mode.
