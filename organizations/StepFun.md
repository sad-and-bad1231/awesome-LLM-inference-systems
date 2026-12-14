# StepFun

StepFun's public model-system co-design and generation architectures.

[← Organizations](README.md) · [← Home](../README.md)

<a name="official-model-family-coverage-updated-2026-11-04"></a>

## Official model-family coverage

StepFun [released Step 5 on Dec 1](https://www.stepfun.com/news/step-5), continuing the Preview architecture. Separate that **hosted release** from the [downloadable Preview weights](https://huggingface.co/collections/stepfun-ai/step-5-preview) and the deployment examples tied to them.

The [Step 5 release](https://www.stepfun.com/step-5/) discusses **Step 5 Pro** as a base under post-training at disclosure. Treat its announced evaluations as distinct from Step 5 API availability.

| Official family / listed model | Workload and systems relevance | Primary source |
|---|---|---|
| Step 5 | API release. Fewer generated tokens on a task can shorten it even at unchanged per-token latency. The reported token savings are not a kernel benchmark. | [Model release](https://www.stepfun.com/step-5) |
| Step 5 Preview | 600B MoE / 27B active; 92 Transformer blocks, 1M-token text/vision context, interleaved Gated Sliding Window Attention + Sparse GQA; official FP8/BF16/NVFP4 checkpoints are available. These are the Preview checkpoints. | [Architecture report](https://platform.stepfun.com/blog/inside-step-5-preview) · [official weights](https://huggingface.co/collections/stepfun-ai/step-5-preview) |
| Step 3.7 Flash | Production Agent/omni-oriented fast model; decoding and modality scheduling needs | [Official code](https://github.com/stepfun-ai/Step-3.7-Flash) |
| Step 3.5 Flash | Efficient Flash model family; distinguish release from 3.7 | [Official code](https://github.com/stepfun-ai/Step-3.5-Flash) |
| Step3 | MFA + Attention–FFN Disaggregation first-party systems work | [Official code/report](https://github.com/stepfun-ai/Step3) |
| StepAudio 3 Realtime | Bidirectional real-time audio streaming | [Official portfolio](https://platform.stepfun.com/) |
| StepAudio 3 TTS | Speech synthesis | [Official portfolio](https://platform.stepfun.com/) |
| StepAudio 3 Gen | Audio generation | [Official portfolio](https://platform.stepfun.com/) |
| StepAudio 3 Music | Music generation | [Official portfolio](https://platform.stepfun.com/) |
| StepAudio 3 ASR | Speech recognition | [Official portfolio](https://platform.stepfun.com/) |
| Step Image Edit 2 / StepAudio 2.5 TTS | Older specialized image editing and speech models; distinct from the Step 5 release | [StepFun platform](https://platform.stepfun.com/) |

## Selected first-party architecture and execution sources

| Public work | Inference relevance | Primary source |
|---|---|---|
| **Step 5 Preview (2026-10-15 architecture report)** | Narrow/deep 92-layer MoE with 3:1 Gated SWA vs sparse full-attention interleaving; Sparse GQA uses an indexer with block-wise token merging to reduce long-context selection cost. The scheduling and MTP results in the report concern agent rollouts, not a measured speedup of the serving recipes below. | [First-party architecture report](https://platform.stepfun.com/blog/inside-step-5-preview) · [weights and model card](https://huggingface.co/stepfun-ai/Step-5-Preview) |
| **Step3: model-system co-design** | MFA attention and Attention–FFN Disaggregation (AFD) for decoding efficiency; official repository contains its systems report. | [Official source](https://github.com/stepfun-ai/Step3) |
| **Step-3.5-Flash** | Efficiency-oriented model release; check official deployment notes rather than inferring a proprietary serving runtime. | [Official source](https://github.com/stepfun-ai/Step-3.5-Flash) |
| **Step-3.7-Flash** | Official agentic, efficiency-oriented model implementation and references. | [Official source](https://github.com/stepfun-ai/Step-3.7-Flash) |

## Step 5 Preview: sharing index work without sharing future tokens

- **Across history.** In [Sparse GQA](https://platform.stepfun.com/blog/inside-step-5-preview), sharing one selector across GQA groups hurt quality and parallelism. Instead, StepFun merges eight adjacent historical positions into each index representation and keeps selection per KV group. During prefill it groups overlapping selections across neighboring queries to give the GPU larger pieces of work. The index block is not an allocator page: the [B300 SGLang example](https://github.com/stepfun-ai/Step-5-Preview/blob/d2da53fbabb701723fdf20371bff959ddbebfd20/README.md#L420-L441) uses page size 64.
- **Across speculative rows.** In [Ascend dispatch](https://github.com/vllm-project/vllm-ascend/blob/86e5d7adc9ba54365cc85911362d20ca76275571/vllm_ascend/models/step5/sparse_attention.py#L925-L970), a decode query length above one takes a separate verifier path. For K=3 and 100 prior tokens, the [four right-aligned queries](https://github.com/vllm-project/vllm-ascend/blob/86e5d7adc9ba54365cc85911362d20ca76275571/vllm_ascend/models/step5/sparse_attention.py#L786-L837) end at positions 100, 101, 102 and 103. The indexer excludes each row's current region from top-k; block-sparse attention adds it back with a causal cutoff. Giving every row access through 103 would leak future proposals into the verifier.
- **Deployment.** The [Ascend guide](https://github.com/vllm-project/vllm-ascend/blob/86e5d7adc9ba54365cc85911362d20ca76275571/docs/source/tutorials/models/Step-5-Preview.md#L12-L64) validates W8A8-MXFP8 on 950DT, two nodes colocated or six for P/D. This is a separate backend and checkpoint from the [FP8/BF16 GPU recipes](https://github.com/stepfun-ai/Step-5-Preview/blob/d2da53fbabb701723fdf20371bff959ddbebfd20/README.md#L85-L104).
