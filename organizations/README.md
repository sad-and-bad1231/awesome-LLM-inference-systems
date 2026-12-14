# Organizations

Source-linked maps of **first-party model families plus inference infrastructure**. The **2026-12-14** sweep rechecked all 49 profiles against first-party materials. Each profile keeps releases and architectural claims scoped to the evidence: released weights and executable code, hosted API behavior, or a public design disclosure. This is **not** a byte-for-byte mirror of ever-changing API snapshot IDs, thousands of checkpoint quantizations, or other vendors' hosted models. Read the linked provider catalog when exact live endpoints matter.

[← Home](../README.md) · [Research labs & open source](../communities/README.md)

## How organizations are selected

These **49 China/US profiles** are an engineering-source map, **not** a company ranking or exhaustive global coverage. An organization is useful here when its first-party evidence reveals a relevant part of the inference execution stack: **(1)** a model architectural decision that changes inference cost, **(2)** an inspectable runtime/kernel/compiler/transport implementation, **(3)** production engineering with identifiable mechanisms and constraints, or **(4)** an accelerator/backend design. A source-only service or API is explicitly labeled; it does not establish ownership of undocumented kernels, schedulers, or benchmark results.

**Reading priority:** follow source code/implementation and published system artifacts first; read engineering reports for workload and deployment context; use model catalogs and service pages for compatibility and requirements. Community-owned or co-developed projects remain attributed to their actual maintainers. Profiles vary in evidence depth deliberately; a short page should not be padded with unsupported architecture claims. See the [research/open-source map](../communities/README.md) for projects that cross company boundaries, and the [source audits](../reviews/ORG_LAB_OSS_SWEEP_20261105.md) for provenance.

## China

| Organization | Public work |
|---|---|
| [DeepSeek](DeepSeek.md) | V4.1-Flash-1214 · DeepInfer offline engine / speculative ring state · disclosed E/P/D + 3FS KV · [execution libraries](DeepSeek.md#execution-and-communication-libraries) |
| [Tencent](Tencent.md) | Hy4-flash / DFly2 · exact SM100 FlashTopK refinement · WorkBuddy and AngelSlim/AngelSpec |
| [Alibaba Group / Qwen](Qwen-Alibaba.md) | Qwen4-35B-A3B open weights / QSA · hosted Qwen4-Max · RTP-LLM, BladeLLM, Tair, FlashKV |
| [Huawei / Ascend](Huawei.md) | CANN / ops-transformer / CATLASS · TorchNPU · MindIE · community vLLM-Ascend ([release and compatibility example](Huawei.md#november-10-2026--community-vllm-ascend-release-boundary)) |
| [StepFun](StepFun.md) | Step 5 hosted API / Step 5 Preview open weights · Gated SWA / Sparse GQA · Step3 MFA and Attention–FFN split |
| [MiniMax](MiniMax.md) | M4 / MFlashKV slot and data readiness · Fast MegaEngine vs public MSA paths · H3 video/image · Forge |
| [Moonshot AI / Kimi](Moonshot-Kimi.md) | K3.1 Pro · MoBA/KDA/AttnRes · Mooncake/MoonEP/FlashKDA · Kimi Code and Hosted Agents |
| [Zhipu AI / GLM](Zhipu-GLM.md) | GLM-5.4 cross-loop KV design disclosure · GLM-5.3-Flash EPD · IndexCache and slime |
| [Xiaomi / MiMo](Xiaomi.md) | MiMo V2.6 hosted tiers · hybrid dual KV pools · V2.6-Flash-MOPD · TileRT DFlash and FP4 configuration |
| [ByteDance / Seed](ByteDance.md) | Seed2.1 / Seedance / SeedRealtime · FlashComm and Volcano Ark · MegaScale-Omni / VeOmni / Charon |
| [Baidu / Paddle](Baidu.md) | ERNIE 5.5 Preview weights / DSpark · FastDeploy P/D and KV/EP · FlashMask-4 / HALOps · DCore |
| [Meituan / LongCat](Meituan.md) | LongCat-2.5 sparse and hybrid KV paths · W4A4 / numerical consistency · AudioDiT2 |
| [Xiaohongshu / Rednote](Xiaohongshu.md) | ATC HYPIC · Nebula and RedRSI-Serve artifact boundaries · Relax training/rollout |
| [Ant Group](Ant-Group.md) | Humming quantized dense/MoE kernels · cuLA recurrent operators · ASpec measurement contract |
| [Kuaishou / Kwai](Kuaishou.md) | Keye-VL2 sparse execution on the dedicated SGLang backend · StreamLake Vanchin prefix cache |
| [JD.com / JD Cloud](JDCloud.md) | xLLM (merged service/engine tree) · CAR · MiniMax-H3 Ref2VA RainFusion on Ascend · JoyMaaS API |
| [iFLYTEK / Spark](iFLYTEK.md) | Spark X2.6 disclosed four-tier KV · SSE/cache accounting · service API, not open kernel implementation |
| [Moore Threads](MooreThreads.md) | MUSA vLLM backend · S5000 small-M MoE kernel · tensor tooling |
| [Cambricon / MLU](Cambricon.md) | vLLM-MLU plugin and supported model/engine pairs · torch_mlu / CNToolkit / CNNL / CNCL |

## United States

Use the profiles to distinguish public accelerator/compiler paths, serving and fleet policies, and reproducible workloads. Published API behavior does not identify a provider’s internal engine.

| Organization | Primary focus |
|---|---|
| [NVIDIA](NVIDIA.md) | TensorRT-LLM · Dynamo / NIXL · Nemotron SoloSpec adapter families |
| [Google](Google.md) | Gemini 4 hosted families · TorchTPU multi-slice PP for vLLM · TPU Sync / XLA Serving Engine |
| [Microsoft](Microsoft.md) | Aion / MAI Code 2 · ORT GenAI DFlash 2 · DeepSpeed, Splitwise and vAttention |
| [AMD](AMD.md) | ROCm / AITER · ATOM fused decode & ATOMesh · MORI EP/KV · InferaSim |
| [OpenAI](OpenAI.md) | GPT-6.3 Astra · Responses video reads / persistent reasoning · gpt-oss · Triton |
| [Anthropic](Anthropic.md) | Fable/Mythos API · async tools / cache lookback · no inferred internal runtime |
| [Meta](Meta.md) | Muse Ember 1.1 hosted / Glimmer with DFlash · ASEA / Cap-and-Track · Llama · KernelEvolve |
| [AWS](AWS.md) | Ergo weights / Bedrock · Neuron CPU KV / Sonic · SGLang-Neuron / DJL Serving · Bedrock |
| [Apple](Apple.md) | MLX · local/on-device inference |
| [Intel](Intel.md) | OpenVINO GenAI · Qwen4 nightly and hybrid compatibility · runtime/cache tooling |
| [Together AI](Together-AI.md) | **Together Compiler** · persistent-engine agent optimization · polymorphic serving |
| [Asari AI](Asari-AI.md) | **Whole-stack agent optimization** · vLLM profiling/verification/experience reuse |
| [Cerebras](Cerebras.md) | **CS-4 / Nexus** · wafer-scale inference and rack-scale co-design |
| [Modal](Modal.md) | **FlashAttention-4 decode optimization** · SGLang speculative inference · deployment |
| [Fireworks AI](Fireworks-AI.md) | V4.1 Ultra-fast KV packing · disaggregated inference / routing · FireOptimizer |
| [Groq](Groq.md) | **LPU / deterministic dataflow** · on-chip SRAM · latency-oriented hardware/runtime |
| [Anyscale / Ray Serve](Anyscale.md) | **[CODE + ARCHITECTURE]** LLMServer / replica routing · P/D and DP-attention deployment patterns |
| [Baseten](Baseten.md) | Truss · Kimi K3 tokenization · DeepSeek V4.1 Flash launch overlap |
| [Databricks](Databricks.md) | Dicer model-unit routing · Kimi K3 weight distribution · FP8 correction service |
| [Red Hat / llm-d](Red-Hat.md) | Community llm-d · Kimi K3.1 Pro routing via GB300 KV events versus TPU history |
| [Cloudflare / Workers AI](Cloudflare.md) | Infire reference engine · Kimi K2.7 Code P/D handoff · SGLang KV isolation |
| [Predibase / LoRAX](Predibase.md) | **[HISTORICAL CODE]** Archived LoRAX · per-adapter KV and batch admission |
| [CoreWeave](CoreWeave.md) | Tensorizer · Kimi K3 replica placement · Dynamo/vLLM deployment |
| [Modular](Modular.md) | **[COMPILER + SERVER CODE]** MAX graph compiler/runtime · Mojo kernels · OpenAI-compatible model server |
| [Hugging Face](Hugging-Face.md) | **[CODE + ARCHIVE]** Transformers continuous batching · Optimum · archived TGI |
| [Inferact](Inferact.md) | vLLM TorchTPU · Kimi K3 megakernel · K3.1 Pro DSpark with Red Hat AI |
| [RadixArk](RadixArk.md) | Qwen4 and Kimi K3.1 Pro DFlash2 · SGLang TPU · Miles rollout KV |
| [Tenstorrent](Tenstorrent.md) | **[KERNEL + HARDWARE]** TT-Metal / TT-NN · low-level kernel / multi-chip LLM programming |
| [IBM](IBM.md) | Granite chat and speech · Spyre scheduling · llm-d · BLIS simulation |
| [BentoML](BentoML.md) | **[DEPLOYMENT CODE]** BentoVLLM launcher · service worker/replica scaling · model lifecycle |

## Historical source notes and model release reconciliation

The live directory above is the stable **49-profile navigation** (19 China / 30 US), not a model-release feed. Dated company additions, version crosswalks, source corrections, first-party launch receipts and old catalog reconciliation are kept in [Organizations source chronology](SOURCE_CHRONOLOGY.md), with dated corrections where a prior expectation changed; the [Baidu primary-source audit](../reviews/BAIDU_PRIMARY_SOURCE_AUDIT_20261111.md), [Alibaba primary-source audit](../reviews/ALIBABA_PRIMARY_SOURCE_AUDIT_20261112.md) and [MiniMax/ByteDance source audit](../reviews/MINIMAX_BYTEDANCE_PRIMARY_SOURCE_AUDIT_20261113.md) and [Kimi/Zhipu source audit](../reviews/KIMI_ZHIPU_PRIMARY_SOURCE_AUDIT_20261113.md) document the recent company maps. New product/API/model names should be verified against original vendor sources before being described as current. The [November 5 source audit](../reviews/ORG_LAB_OSS_SWEEP_20261105.md) records inclusion boundaries.

**Editorial boundary.** Organization pages represent verifiable first-party releases or research directly attributable to a team. Coauthored work belongs in topical paper lists unless an institution explicitly presents its own system. An API feature is not proof of an undisclosed serving implementation.
