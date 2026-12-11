# Intel

**Inference runtimes and CPU/GPU/NPU execution tools** for local and edge deployments.

[← Organizations](../README.md#organizations)

| Project | Role | Official source |
|---|---|---|
| **OpenVINO** | Inference runtime, compilation and hardware backends for Intel devices. | [GitHub](https://github.com/openvinotoolkit/openvino) |
| **OpenVINO GenAI** | LLM/VLM generation API, continuous batching, prompt/KV caching and speculative decoding on top of OpenVINO. | [GitHub](https://github.com/openvinotoolkit/openvino.genai) |
| **IPEX-LLM (archived)** | Historical low-bit inference on Intel devices. Intel no longer accepts patches and identifies known security issues; this is not a maintained deployment path. | [Intel archive notice](https://github.com/intel/ipex-llm/blob/de6bce27133ab250f13fd5d549c197519ce16d30/README.md#L1-L4) |
| **Neural Compressor** | Quantization/compression tooling to reduce model execution cost. | [GitHub](https://github.com/intel/neural-compressor) |

**Why a prefix cache can make a hybrid model fit *less* context.** With prefix caching off, OpenVINO GenAI keeps recurrent state per live sequence; with it on, the runtime checkpoints that state at intervals so a later request can resume. [OpenVINO GenAI 2026.5.1.0](https://github.com/openvinotoolkit/openvino.genai/blob/bda821b6f4fb26872878624fcf503cf1d0e1317e/site/docs/concepts/optimization-techniques/hybrid-attention-models-cache.md#L36-L66) spaces checkpoints according to their byte cost relative to KV blocks unless an interval is configured. Larger intervals save memory but give coarser reuse. In [merged PR #4050](https://github.com/openvinotoolkit/openvino.genai/pull/4050), the contributor tested Qwen3.5-9B INT8 on a Ryzen CPU and Intel Arc Pro B70: 28k/55k-token prompts that silently yielded no output at the old default produced the requested 80 tokens, matching the no-cache run. This fixes admission, not decode speed.
