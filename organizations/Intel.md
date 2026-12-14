# Intel

**Inference runtimes and CPU/GPU/NPU execution tools** for local and edge deployments.

[← Organizations](../README.md#organizations)

| Project | Role | Official source |
|---|---|---|
| **OpenVINO** | Inference runtime, compilation and hardware backends for Intel devices. | [GitHub](https://github.com/openvinotoolkit/openvino) |
| **OpenVINO GenAI** | LLM/VLM generation API, continuous batching, prompt/KV caching and speculative decoding on top of OpenVINO. | [GitHub](https://github.com/openvinotoolkit/openvino.genai) |
| **IPEX-LLM (archived)** | Historical low-bit inference on Intel devices. Intel no longer accepts patches and identifies known security issues; this is not a maintained deployment path. | [Intel archive notice](https://github.com/intel/ipex-llm/blob/de6bce27133ab250f13fd5d549c197519ce16d30/README.md#L1-L4) |
| **Neural Compressor** | Quantization/compression tooling to reduce model execution cost. | [GitHub](https://github.com/intel/neural-compressor) |

## Does an INT4 checkpoint imply an INT4 draft and KV path?

The [OpenVINO Qwen4-35B-A3B package](https://huggingface.co/OpenVINO/Qwen4-35B-A3B-int4-ov/blob/78cfc0cd7567ba7bb1d5b8823bb7de06d1ecde15/README.md) uses asymmetric INT4 groups of 128 for language and MTP weights, but symmetric INT8 for text and n-gram embeddings and vision. Its CPU MTP example explicitly constructs a draft model and asks for one assistant token. The ordinary image example does neither. The card specifies a December 2 or later **2027.0 nightly**, not the stable release below. Neither weight compression nor MTP files specify the runtime KV dtype.

## How often should a hybrid model checkpoint state?

With prefix caching off, OpenVINO GenAI keeps recurrent state per live sequence; with it on, the runtime checkpoints that state at intervals so a later request can resume. [OpenVINO GenAI 2026.5.1.0](https://github.com/openvinotoolkit/openvino.genai/blob/bda821b6f4fb26872878624fcf503cf1d0e1317e/site/docs/concepts/optimization-techniques/hybrid-attention-models-cache.md#L36-L66) spaces checkpoints according to their byte cost relative to KV blocks unless an interval is configured. Larger intervals save memory but give coarser reuse. In [merged PR #4050](https://github.com/openvinotoolkit/openvino.genai/pull/4050), the contributor tested Qwen3.5-9B INT8 on a Ryzen CPU and Intel Arc Pro B70: 28k/55k-token prompts that silently yielded no output at the old default produced the requested 80 tokens, matching the no-cache run. This fixes admission, not decode speed.

The [interval selector](https://github.com/openvinotoolkit/openvino.genai/blob/bda821b6f4fb26872878624fcf503cf1d0e1317e/src/cpp/src/continuous_batching/cache/cache_orchestrator.hpp#L943-L967) takes the ceiling of recurrent-state bytes divided by KV-block bytes and clamps it to 8–256. The [upstream case](https://github.com/openvinotoolkit/openvino.genai/blob/bda821b6f4fb26872878624fcf503cf1d0e1317e/tests/cpp/cache_orchestrator_hybrid.cpp#L349-L376) uses 51 MiB versus 512 KiB: one checkpoint every **102 KV blocks**, not 102 tokens. At 16 tokens per block that is 1,632 tokens. A matching KV prefix between two checkpoints can still require replay from the previous state. An [explicit multiplier](https://github.com/openvinotoolkit/openvino.genai/blob/bda821b6f4fb26872878624fcf503cf1d0e1317e/src/cpp/src/continuous_batching/cache/cache_orchestrator.hpp#L1118-L1147) bypasses the adaptive choice.
