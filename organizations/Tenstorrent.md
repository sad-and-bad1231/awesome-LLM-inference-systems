# Tenstorrent

[← Organizations](README.md)

An accelerator vendor with a substantial open **programming model, kernel/runtime stack and multi-chip LLM execution documentation**; useful as a non-CUDA architectural comparison.

| Source | Implementation scope | Critical limitation |
|---|---|---|
| [TT-Metal / TT-NN](https://github.com/tenstorrent/tt-metal) | Low-level TT-Metalium kernels, TT-NN tensor operations, multi-chip device programming and model integration. | Specific Tenstorrent chip generation and firmware determine supported kernel paths. |
| [LLM bring-up guide](https://github.com/tenstorrent/tt-metal/blob/998067391c2c7bd6da4f524d0189d607648ebc1d/tech_reports/LLMs/llms.md#L1463-L1471) · [Llama-3 70B Galaxy implementation](https://github.com/tenstorrent/tt-metal/blob/998067391c2c7bd6da4f524d0189d607648ebc1d/models/demos/llama3_70b_galaxy/tt/generator.py#L1120-L1150) | Metal Trace replays device commands against fixed buffers. Decode is a natural fit, **not the only fit**: this Galaxy prefill path keys a trace by sequence length, batch size, and zero vs nonzero prefix start; at batch 1 it pads the page tables to fixed shapes. | Replay still fills device inputs; a trace hit is neither a prefix-cache hit nor a latency measurement. |
| [TT-LLK archive/migration](https://github.com/tenstorrent/tt-llk) | Previous low-level-kernel repo, now **frozen**, moved to `tt-metal/tt_metal/tt-llk`. | Do **not** recommend the old TT-LLK repository as the active development branch. |

**What did the client time?** Tenstorrent's [serving harness comparison](https://github.com/tenstorrent/tt-inference-server/blob/b39ac4217380cee05ba68b324d43cfed8b0bb64a/docs/benchmarking_tools.md#L64-L80) reports Gemma-3-4B-IT on N300, 128 input/128 requested output tokens, concurrency 1: vLLM's chat client recorded 73 ms TTFT, AIPerf 93 ms on the same server. The former can stop on an empty assistant-role chunk; the latter waits for content, reasoning or tool-call text. For comparisons use the [fixed-workload protocol](https://github.com/tenstorrent/tt-inference-server/blob/b39ac4217380cee05ba68b324d43cfed8b0bb64a/reference_config/benchmarking/README.md#L140-L151): exact output length, warmup and first nonempty content. The discrepancy is not an accelerator speedup.
