# Ant Group

**形状相同，耗时差在哪里？** [cuLA 的 SM80 变长预填充表](https://github.com/inclusionAI/cuLA/blob/822bea730a303967b9f21e77a1ea98ebcf5478fe/BENCHMARK_KDA_SM80.md#L27-L36)中，10 条序列、总长 4,096 时，均匀和偏斜输入相对 FLA 的加速比分别为 1.30 与 1.15。记录总长之外还要保留长度分布。这里是 KDA 前向，不能套用下文 Hopper 卡内并行或另一条 Lightning Attention 解码路径的结果。

[← Organizations](README.md) · [SM80 反例](china-engineering.md#算子与异构执行) · [专题对照](../topics/kernels-compilers/industry.md)

## First-party / jointly maintained inference mechanisms

| Source | Technical contribution | Provenance and performance boundary |
|---|---|---|
| [Humming: Fast, Flexible Kernels for Quantized Inference](https://vllm.ai/blog/2026-10-21-humming) · [code](https://github.com/vllm-project/humming) (Oct 2026) | Unified typed quantization layout + on-demand JIT kernels for dense GEMM and MoE GEMM; selects tile/pipeline execution for weight/activation precisions and hardware shapes. | **Joint Ant Group × vLLM Community** project, not exclusively Ant-owned vLLM. Integrated in the **CUDA** lane from vLLM 0.29.0; no automatic Ascend 910B2 support. |
| [Humming performance methodology](https://vllm.ai/blog/2026-10-21-humming) | Compares quantized kernel families and includes an end-to-end Qwen/DeepSeek deployment example. | The report's DeepSeek-V4.1 Flash W4A8 vs Marlin W4A16 comparison **changes activation precision**, so is not a precision-identical algorithm A/B; all numbers are author-reported. |
| [Ant model research portfolio](https://www.antgroup.com/technology/new-tech-Technology-Antfocuses-Tabcomnent-detail/20241028001) | Ling/Ring/Ming model families and sparse/MoE/long-reasoning execution demands. | Model ownership and training results are separate from an inspectable online serving algorithm; do not assign community projects to the model team without source attribution. |

**[Ling-3.3-flash](https://www.antgroup.com/en/news-media/press-releases/1798263000000)** keeps 560B total and 25B active parameters but the [released layer inventory](https://huggingface.co/inclusionAI/Ling-3.3-flash/blob/074dfaeb977591ddd9a86e813f3426e76ac070cc/README.md#L55-L61) now lists 63 KDA and nine CSA layers. Its [separate BF16 DSpark drafter](https://huggingface.co/inclusionAI/Ling-3.3-flash-dspark/blob/75169994ab632375fed7c84011b090390ab04abc/README.md#L19-L29) reads hidden states from the last three CSA layers. The [SGLang example](https://huggingface.co/inclusionAI/Ling-3.3-flash/blob/074dfaeb977591ddd9a86e813f3426e76ac070cc/README.md#L110-L129) specifies a block size of four and a draft budget of five. Compare actual accepted tokens and time per round. The card's sampled acceptance lengths do not establish a serving speedup.

**[Ling-3.2-flash](https://huggingface.co/inclusionAI/Ling-3.2-flash)** keeps the hybrid 63 KDA / 9 gated MLA layout and adds native image/video inputs. Its card ships MTP weights but leaves speculation off by default; the 1M SGLang recipe extends a 262,144-token setting via 4× YaRN. The same-generation [Ling-3.2-air](https://huggingface.co/inclusionAI/Ling-3.2-air) has 35 KDA / 7 gated MLA layers; its 256K recipes explicitly configure SGLang NEXTN or vLLM MTP3. Record both the context extension and actual draft configuration before comparing these variants.

**[Ling-3.1-flash](https://huggingface.co/inclusionAI/Ling-3.1-flash)** is a downloadable 560B MoE with 25B active, 1M context, 63 KDA layers and 9 gated MLA layers. The card's H200 SGLang recipe uses NEXTN, while its vLLM example couples prefix caching, `--mamba-cache-mode align` and three MTP draft tokens. These are separate runtime recipes, not an Ascend compatibility claim or a default-setting comparison.

<a name="why-it-matters"></a>

## How many kernels does a tuning table actually need?

[Humming's resolver](https://github.com/vllm-project/humming/blob/e91d87f00da025106ca02ef2c357311b8ca6089a/humming/kernel/humming.py#L777-L826) caches a dispatch table by layer, compute and tuning configurations **and device index**. Within a table, it removes `num_sms` before deduplicating kernel specifications and puts the SM budget back in each interval's launch record. Two ranges differing only in SM budget can therefore share a kernel ID. Count distinct compiled specifications separately from the number of batch-size intervals or first-request latency.

**Can the loaded kernel differ from the compiled one?** After [v0.1.22](https://github.com/vllm-project/humming/releases/tag/v0.1.22), [Humming #317](https://github.com/vllm-project/humming/pull/317) aligned MMA formats in both machine code and the driver's [recompilation metadata](https://github.com/vllm-project/humming/blob/2c3631b780f7ae76fccf8f615a392963a483c0dc/humming/csrc/patch_cubin.cpp#L306-L359). Under forced recompilation on GB10 the contributor reports nine failing numerical cases before the change and nine passing afterward. This tests format preservation, independently of throughput.

## When does splitting prefill across one GPU pay?

Ant's [cuLA](https://github.com/inclusionAI/cuLA/blob/43b2a45d53d5f6d82d85ea7007da41544457b6ea/README.md#L165-L175) reports its Hopper intracard context-parallel result on **28 long-sequence configurations where splitting engaged**. The [SM90 KDA dispatch](https://github.com/inclusionAI/cuLA/blob/43b2a45d53d5f6d82d85ea7007da41544457b6ea/cula/kda/flashkda.py#L118-L154) keeps the serial kernel for a trivial plan. With `use_intracard_cp="auto"`, the [planner](https://github.com/inclusionAI/cuLA/blob/43b2a45d53d5f6d82d85ea7007da41544457b6ea/cula/ops/kda/sm90/cp/plan.py#L88-L145) charges a default 3× factor for extra work. Hold total work at 1,024 tiles on 132 SMs with 16 heads:

- Eight 128-tile sequences already fill eight parallel slots. The planner keeps them serial within each sequence.
- One 896-tile sequence plus sixteen 8-tile sequences leaves a long tail. It splits the long one seven ways: the modeled cost falls from 896 to 3 × 128 tiles. These are planner units, not measured microseconds.

**Separate Lightning Attention path.** [cuLA v0.3.1](https://github.com/inclusionAI/cuLA/releases/tag/v0.3.1) includes SM80 prefill. [Later decode support](https://github.com/inclusionAI/cuLA/pull/149) selects the [dedicated kernel](https://github.com/inclusionAI/cuLA/blob/3f345b0e0d55f228bdac51d74ad8a381340ee4e5/cula/ops/lightning/decode.py#L694-L704) for compact BF16 inputs on SM8x. Non-contiguous views and FP32 retain the shared path. This dispatch does not extend the Hopper KDA result above.

## Does faster draft training imply faster inference?

[ASpec](https://github.com/inclusionAI/ASpec/blob/309c27666bafb1d88c8d938e1d0f0c3a32773bec/README.md#L101-L125) overlaps target feature generation with draft **training**. Its [separate DSpark evaluation](https://github.com/inclusionAI/ASpec/blob/309c27666bafb1d88c8d938e1d0f0c3a32773bec/docs/benchmarks/dspark-alignment.md#L181-L218) uses Qwen3-8B, SGLang 0.5.21, TP1, greedy decoding, 256 prompts × three repeats. TorchSpec and ASpec THD exports emit the same 181,497 tokens in 49,512 vs 48,447 verifier calls. That is **3.666 vs 3.746 tokens per call**, including the bonus token, not a wall-time comparison.

Check the denominator per request. The [evaluator](https://github.com/inclusionAI/ASpec/blob/309c27666bafb1d88c8d938e1d0f0c3a32773bec/aspec/commands/evaluate_draft.py#L99-L109) rejects a nonpositive *aggregate* verifier count but reads a missing `spec_verify_ct` as zero. With two synthetic 16-token outputs and four calls each, dropping just one counter doubles the reported length from 4 to 8. This synthetic example exercises the aggregator. The completeness of the published records remains unverified.

**A different kind of speculation.** In [LLaDA3.0-Live](https://huggingface.co/inclusionAI/LLaDA3.0-Live/blob/b7a2ee167b7ef057a8708a5daf357c5baaa76d3f/README.md#L47-L56) the Thinker drafts by block diffusion and verifies autoregressively on the same backbone. The reported 2.63 tokens per forward describe text progress. The Talker's approximately 10 ms to first frame starts at synthesis, after input arrives in 400 ms audio chunks. Neither measures user speech to audible reply.
