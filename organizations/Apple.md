# Apple

**Local/on-device model inference** on Apple hardware, with emphasis on transparent execution frameworks.

[← Organizations](../README.md#organizations)

## Official Apple Foundation Models crosswalk (2026-10-24)

Apple's [June 2026 third-generation AFM technical introduction](https://machinelearning.apple.com/research/introducing-third-generation-of-apple-foundation-models) explicitly names **five** first-party model roles.

| AFM 3 model | Where it runs / systems scope | First-party evidence |
|---|---|---|
| **AFM 3 Core** | On-device ~3B dense foundation model | [Apple ML Research](https://machinelearning.apple.com/research/introducing-third-generation-of-apple-foundation-models) |
| **AFM 3 Core Advanced** | On-device ~20B sparse multimodal model with ~1–4B active parameters, constrained execution | [Apple ML Research](https://machinelearning.apple.com/research/introducing-third-generation-of-apple-foundation-models) |
| **AFM 3 Cloud** | Private Cloud Compute server-side workhorse | [Apple ML Research](https://machinelearning.apple.com/research/introducing-third-generation-of-apple-foundation-models) |
| **ADM 3 Cloud (Image)** | Private Cloud Compute image generation / editing (not autoregressive text LLM) | [Apple ML Research](https://machinelearning.apple.com/research/introducing-third-generation-of-apple-foundation-models) |
| **AFM 3 Cloud Pro** | Complex reasoning/tool-use server model; first-party architecture details limited | [Apple ML Research](https://machinelearning.apple.com/research/introducing-third-generation-of-apple-foundation-models) |

**Why not swap experts every token?** In [AFM 3 Core Advanced, Fig. 1](https://machinelearning.apple.com/research/introducing-third-generation-of-apple-foundation-models), the full model lives on NAND. A dense selector chooses routed experts during prompt processing, keeps shared weights active and revisits the selection periodically during generation. The active budget is chosen for the use case. Compare initial weight loading, steps that refresh experts and ordinary decode steps separately: equal active parameter counts can hide very different NAND traffic.

These are publicly described **product models**, not evidence of downloadable complete weights, and not proof that MLX/ExecuTorch/Core ML reproduce Apple production PCC paths.

## Selected first-party architecture and execution sources

| Project | Role | Official source |
|---|---|---|
| **MLX** | The [public array semantics](https://github.com/ml-explore/mlx/blob/245dac1470d9179e0de202fb14455556cbe539b4/README.md#L17-L39) share storage between CPU and GPU on one host; they do not turn several Macs into remotely addressable unified memory. Lazy construction also requires an [evaluation boundary](https://github.com/ml-explore/mlx/blob/245dac1470d9179e0de202fb14455556cbe539b4/docs/src/usage/lazy_evaluation.rst#L65-L85) for meaningful timing. | [MLX](https://github.com/ml-explore/mlx) |
| **MLX LM** | [`make_prompt_cache`](https://github.com/ml-explore/mlx-lm/blob/ab9fe474e9e2bb5ce876c519ff576d0d71f06bde/mlx_lm/models/cache.py#L15-L41) uses the model's own `make_cache` first. Only the default path maps `--max-kv-size` to a rotating cache (first four tokens plus retained recent history); the [rotating implementation](https://github.com/ml-explore/mlx-lm/blob/ab9fe474e9e2bb5ce876c519ff576d0d71f06bde/mlx_lm/models/cache.py#L542-L556) explicitly does not implement conversion to a quantized KV cache. A memory cap and KV quantization are not automatically composable. | [Pinned generator: conversion at `quantized_kv_start`](https://github.com/ml-explore/mlx-lm/blob/ab9fe474e9e2bb5ce876c519ff576d0d71f06bde/mlx_lm/generate.py#L316-L324) · [working-set check](https://github.com/ml-explore/mlx-lm/blob/ab9fe474e9e2bb5ce876c519ff576d0d71f06bde/mlx_lm/generate.py#L249-L283) |
| **MLX Swift LM** | Swift ecosystem implementations of on-device LLM/VLM generation. | [GitHub](https://github.com/ml-explore/mlx-swift-lm) |
| **Core ML Tools** | Conversion and optimization of neural networks for Apple's on-device inference runtime. | [GitHub](https://github.com/apple/coremltools) |

**When adding a second Mac helps prefill but not decode.** Apple's [Mac Studio measurements, Figs. 6–9](https://machinelearning.apple.com/research/mlx-distributed-inference) compare two M5 Ultra machines over Thunderbolt 5 RDMA (`jaccl` in MLX 0.30.1+, macOS 26.2+) with a single M5 Ultra for models fitting one machine. At 65,536 input tokens, splitting prefill into 8,192-token chunks lets successive stages overlap (up to ~1.8× prefill); a single sequence's next decode token still depends on all layers, so pipeline decode speed stays near the single-host result. For Muse Spark Open, which did not fit one machine, the comparison baseline is **two-machine pipeline**; two-machine tensor parallelism even lost to pipeline prefill at 65,536 tokens. The [MLX LM benchmark](https://github.com/ml-explore/mlx-lm/blob/ab9fe474e9e2bb5ce876c519ff576d0d71f06bde/mlx_lm/benchmark.py#L116-L158) warms up, uses generated token IDs and reports prompt TPS, generation TPS and peak memory; it is not a client-arrival or SLO benchmark. Compare equal precision, context, batch, and link configuration; keep package size, peak live memory, and modified-context accuracy separate.

### Why does the draft cache rewind one token less?

In [MLX LM’s two-model generator](https://github.com/ml-explore/mlx-lm/blob/ba37bdb78c9990b248a22a3b9994eb30722ace08/mlx_lm/generate.py#L608-L674), the target processes all proposals together. The draft model has generated its final proposal but has not consumed it. With four proposals and one accepted, rewind three target positions but only two draft positions. With all four accepted, trim neither and feed the last proposal back to the drafter with the new target token.

Check the [target cache before entering](https://github.com/ml-explore/mlx-lm/blob/ba37bdb78c9990b248a22a3b9994eb30722ace08/mlx_lm/generate.py#L546-L557): every layer must support trimming. A [rotating cache at its limit](https://github.com/ml-explore/mlx-lm/blob/ba37bdb78c9990b248a22a3b9994eb30722ace08/mlx_lm/models/cache.py#L544-L555) reports false. An ordinary generation run at the desired window size is not a speculative rollback test.

**Boundary.** These public libraries and measured MLX paths do not establish how Apple Intelligence or Private Cloud Compute serves its product models.
