# Ant Group

Inference-relevant work from **Ant Group and its credited collaborators**. Ant also develops foundation models, but this page prioritizes executable low-level performance mechanisms over model marketing.

[← Organizations](README.md)

## First-party / jointly maintained inference mechanisms

| Source | Technical contribution | Provenance and performance boundary |
|---|---|---|
| [Humming: Fast, Flexible Kernels for Quantized Inference](https://vllm.ai/blog/2026-10-21-humming) · [code](https://github.com/vllm-project/humming) (Oct 2026) | Unified typed quantization layout + on-demand JIT kernels for dense GEMM and MoE GEMM; selects tile/pipeline execution for weight/activation precisions and hardware shapes. | **Joint Ant Group × vLLM Community** project, not exclusively Ant-owned vLLM. Integrated in the **CUDA** lane from vLLM 0.29.0; no automatic Ascend 910B2 support. |
| [Humming performance methodology](https://vllm.ai/blog/2026-10-21-humming) | Compares quantized kernel families and includes an end-to-end Qwen/DeepSeek deployment example. | The report's DeepSeek-V4.1 Flash W4A8 vs Marlin W4A16 comparison **changes activation precision**, so is not a precision-identical algorithm A/B; all numbers are author-reported. |
| [Ant model research portfolio](https://www.antgroup.com/technology/new-tech-Technology-Antfocuses-Tabcomnent-detail/20241028001) | Ling/Ring/Ming model families and sparse/MoE/long-reasoning execution demands. | Model ownership and training results are separate from an inspectable online serving algorithm; do not assign community projects to the model team without source attribution. |

**[Ling-3.2-flash](https://huggingface.co/inclusionAI/Ling-3.2-flash)** keeps the hybrid 63 KDA / 9 gated MLA layout and adds native image/video inputs. Its card ships MTP weights but leaves speculation off by default; the 1M SGLang recipe extends a 262,144-token setting via 4× YaRN. The same-generation [Ling-3.2-air](https://huggingface.co/inclusionAI/Ling-3.2-air) has 35 KDA / 7 gated MLA layers; its 256K recipes explicitly configure SGLang NEXTN or vLLM MTP3. Record both the context extension and actual draft configuration before comparing these variants.

**[Ling-3.1-flash](https://huggingface.co/inclusionAI/Ling-3.1-flash)** is a downloadable 560B MoE with 25B active, 1M context, 63 KDA layers and 9 gated MLA layers. The card's H200 SGLang recipe uses NEXTN, while its vLLM example couples prefix caching, `--mamba-cache-mode align` and three MTP draft tokens. These are separate runtime recipes, not an Ascend compatibility claim or a default-setting comparison.

<a name="why-it-matters"></a>

## How many kernels does a tuning table actually need?

[Humming's resolver](https://github.com/vllm-project/humming/blob/e91d87f00da025106ca02ef2c357311b8ca6089a/humming/kernel/humming.py#L777-L826) caches a dispatch table by layer, compute and tuning configurations **and device index**. Within a table, it removes `num_sms` before deduplicating kernel specifications and puts the SM budget back in each interval's launch record. Two ranges differing only in SM budget can therefore share a kernel ID. Count distinct compiled specifications separately from the number of batch-size intervals or first-request latency.

## When does splitting prefill across one GPU pay?

Ant's [cuLA](https://github.com/inclusionAI/cuLA/blob/43b2a45d53d5f6d82d85ea7007da41544457b6ea/README.md#L165-L175) reports its Hopper intracard context-parallel result on **28 long-sequence configurations where splitting engaged**. The [SM90 KDA dispatch](https://github.com/inclusionAI/cuLA/blob/43b2a45d53d5f6d82d85ea7007da41544457b6ea/cula/kda/flashkda.py#L118-L154) keeps the serial kernel for a trivial plan. With `use_intracard_cp="auto"`, the [planner](https://github.com/inclusionAI/cuLA/blob/43b2a45d53d5f6d82d85ea7007da41544457b6ea/cula/ops/kda/sm90/cp/plan.py#L88-L145) charges a default 3× factor for extra work. Hold total work at 1,024 tiles on 132 SMs with 16 heads:

- Eight 128-tile sequences already fill eight parallel slots. The planner keeps them serial within each sequence.
- One 896-tile sequence plus sixteen 8-tile sequences leaves a long tail. It splits the long one seven ways: the modeled cost falls from 896 to 3 × 128 tiles. These are planner units, not measured microseconds.

## Does faster draft training imply faster inference?

[ASpec](https://github.com/inclusionAI/ASpec/blob/309c27666bafb1d88c8d938e1d0f0c3a32773bec/README.md#L101-L125) overlaps target feature generation with draft **training**. Its [separate DSpark evaluation](https://github.com/inclusionAI/ASpec/blob/309c27666bafb1d88c8d938e1d0f0c3a32773bec/docs/benchmarks/dspark-alignment.md#L181-L218) uses Qwen3-8B, SGLang 0.5.21, TP1, greedy decoding, 256 prompts × three repeats. TorchSpec and ASpec THD exports emit the same 181,497 tokens in 49,512 vs 48,447 verifier calls. That is **3.666 vs 3.746 tokens per call**, including the bonus token, not a wall-time comparison.

Check the denominator per request. The [evaluator](https://github.com/inclusionAI/ASpec/blob/309c27666bafb1d88c8d938e1d0f0c3a32773bec/aspec/commands/evaluate_draft.py#L99-L109) rejects a nonpositive *aggregate* verifier count but reads a missing `spec_verify_ct` as zero. With two synthetic 16-token outputs and four calls each, dropping just one counter doubles the reported length from 4 to 8. This tests the aggregator, not the completeness of the team's published records.
