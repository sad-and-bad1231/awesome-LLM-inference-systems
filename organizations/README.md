# Organizations

The **2026-12-30** review links model releases, inference systems and hardware to public evidence for each organization. Check the release tag before applying a change from a development branch. For hosted models, use the provider’s catalog to confirm current endpoint IDs.

[← Home](../README.md) · [98 source repositories](../communities/README.md#open-source-systems--grouped-by-execution-boundary) · [Research labs](../communities/README.md#research-source-directory--stable-roles)

按机制读 [企业与上游的八组对照](../topics/README.md#同一问题企业和上游分别改了哪一层)。例如从 [DeepSeek](DeepSeek.md)、[NVIDIA](NVIDIA.md)、[华为](Huawei.md) 或 [字节跳动](ByteDance.md) 的公开资料出发，再查 [KV 命中与交付](../topics/kv-cache-memory/industry.md)和[分布式状态交接](../topics/distributed-serving/industry.md)。[组织公开项目](../topics/README.md#vllm-hust-公开项目)另列可动手的实现。

[中国推理工程索引](china-engineering.md)按执行问题精选 39 家团队。[海外推理工程对照](global-engineering.md)覆盖 14 家公司，其中 10 家已有档案。两个索引与下方 49 份企业档案分开统计。对照实验可查[全球实验室与开源团队](../communities/research-labs.md)。

## How organizations are selected

These **49 China/US profiles** cover model designs that change inference cost, runtime and accelerator implementations, and deployment reports with identifiable workloads. Hosted features describe behavior visible to callers. The [community index](../communities/README.md) lists shared projects under their upstream maintainers.

Use code and released artifacts to check execution paths, engineering reports for workload conditions, and service documentation for compatibility. The [November 5 audit](../reviews/ORG_LAB_OSS_SWEEP_20261105.md) records the original selection criteria.

## China

| Organization | Public work |
|---|---|
| [DeepSeek](DeepSeek.md) | V4.1 Flash 1214 on Ascend · DeepInfer host synchronization · E/P/D and 3FS KV · [execution libraries](DeepSeek.md#execution-and-communication-libraries) |
| [Tencent](Tencent.md) | Hy4.1-flash / DFly2.1 · hosted Hy3 migration · DSpine2 draft lengths in SGLang |
| [Alibaba Group / Qwen](Qwen-Alibaba.md) | Qwen4 backend matrix · [RTP-LLM reports and historical code](Qwen-Alibaba.md#rtp-llm--reports-and-historical-code) · [Tair KVCache](Qwen-Alibaba.md#tair-kvcache--open-source-global-cache-management-and-simulation) 主线合入 #640，v10 合入 #620，#617 关闭未合入 · FlashKV |
| [Huawei / Ascend](Huawei.md) | CANNBot-DSL 0.8.5 · [vLLM-Ascend](Huawei.md#november-10-2026--community-vllm-ascend-release-boundary) v0.30.0.post2 stable / v0.35.0rc1 candidate · 910B2 and 950 |
| [StepFun](StepFun.md) | Step 5 API · Preview NVFP4 exclusions · 950DT P/D page ownership |
| [MiniMax](MiniMax.md) | M4 · MFlashKV host API and endpoint ABI 7 · H3 video and image serving |
| [Moonshot AI / Kimi](Moonshot-Kimi.md) | Kimi Code K3.2 Flash IDs · 950DT Mooncake P/D transfer and decode preemption |
| [Zhipu AI / GLM](Zhipu-GLM.md) | GLM-5.4 looped layers and cross-loop KV dependencies · GLM-5.3-Flash EPD |
| [Xiaomi / MiMo](Xiaomi.md) | MiMo V2.6 Pro / Flash API revisions · Pro-MOPD target and draft windows |
| [ByteDance / Seed](ByteDance.md) | Seed 2.2 Turbo · Ark prefix reads and session writes · Triton-distributed on Ascend |
| [Baidu / Paddle](Baidu.md) | ERNIE 5.5 Preview · FastDeploy P/D · HALOps sparse MLA rollback and block boundaries |
| [Meituan / LongCat](Meituan.md) | LongCat-2.5 W4A4 tensor formats · Atlas A2 deployment · KV page ownership |
| [Xiaohongshu / Rednote](Xiaohongshu.md) | HYPIC development continues in Nebula · RedRSI-Serve v1.2 baseline · Relax rollouts |
| [Ant Group](Ant-Group.md) | Ling-3.3-flash · Humming recompilation · cuLA on SM8x · LLaDA3.0-Live |
| [Kuaishou / Kwai](Kuaishou.md) | Keye-VL 2.0 on the Hopper SGLang fork · sparse KV slots · Vanchin cache updates |
| [JD.com / JD Cloud](JDCloud.md) | xLLM v0.13.0 · standalone xLLM Service archived · host-page reuse · H3 jobs |
| [iFLYTEK / Spark](iFLYTEK.md) | Spark X2.6 endpoints · reasoning and output token accounting · speech cost disclosure |
| [Moore Threads](MooreThreads.md) | vllm-musa on Core v0.32.0 · Qwen4 prefill · GLM-5.3 DFlash2 on S5000 · MAGI-2 |
| [Cambricon / MLU](Cambricon.md) | vLLM-MLU plugin registration · DeepSeek V4 expert partitioning · torch_mlu and CNToolkit |

## United States

Use the profiles to distinguish public accelerator/compiler paths, serving and fleet policies, and reproducible workloads. Published API behavior does not identify a provider’s internal engine.

| Organization | Primary focus |
|---|---|
| [NVIDIA](NVIDIA.md) | Rubin on EC2 · provisional MLPerf Endpoints results · TensorRT-LLM 1.4.0rc8 · Dynamo 1.8 dispatch |
| [Google](Google.md) | Gemini Helium · vLLM-TorchTPU 0.34.0 · TPU Sync and Raiden KV restores |
| [Microsoft](Microsoft.md) | Maia 200 in Microsoft Copilot · Maia 300 roadmap · ORT GenAI draft verification |
| [AMD](AMD.md) | ROCm image pins · AITER kernels · MoRI-IO transfers and UMBP prefix restores |
| [OpenAI](OpenAI.md) | GPT-6.3 Astra · GPT-Live-1.2 video · Etched optimization experiments · gpt-oss |
| [Anthropic](Anthropic.md) | Claude Opus / Sonnet 5.6 streaming · prompt caching · multi-chip serving disclosure |
| [Meta](Meta.md) | Muse Glimmer DFlash2 batching in 1.7.0 · Cap-and-Track dispatch · KernelEvolve |
| [AWS](AWS.md) | Rufus on Trn1 · native vLLM Neuron and NxDI · SGLang-Neuron 0.2.0 on Trn3 |
| [Apple](Apple.md) | Metal 4 Neural Accelerators · MLX 0.33.0 kernel selection · MLX LM speculative cache rewind |
| [Intel](Intel.md) | OpenVINO GenAI 2026.5.1.0 · hybrid cache verification · XPU MLA fallback and NPU placement |
| [Together AI](Together-AI.md) | Together Compiler (TKCC) · partial-model screening · persistent engines and routing |
| [Asari AI](Asari-AI.md) | vLLM optimization · Fast mode queue priority · robotics feedback tests |
| [Cerebras](Cerebras.md) | Gimlet GB300 prefill / CS-3 decode · Inkling 2 KV capacity · CS-4 and Nexus |
| [Modal](Modal.md) | Rubin die-local MoE · SGLang and DeepGEMM proposals still open · FA4 paged attention |
| [Fireworks AI](Fireworks-AI.md) | FireAttention transfer checks · document KV reuse and partial recomputation study |
| [Groq](Groq.md) | LPU dataflow · GPT-OSS prefix reuse · cached-token credits and burst limits |
| [Anyscale / Ray Serve](Anyscale.md) | Ray Serve P/D router after 2.61.0 · KV-aware placement · decode selection after prefill |
| [Baseten](Baseten.md) | Truss · Dynamo routing experiment · multi-LoRA rollout capacity |
| [Databricks](Databricks.md) | Dicer model-unit routing · FP8 correction · replica health checks |
| [Red Hat / llm-d](Red-Hat.md) | llm-d and CurveBender · deferred decode selection · reverse KV sharing across turns |
| [Cloudflare / Workers AI](Cloudflare.md) | Workers AI caching · TEPD tokenization and vision-encoder reuse · Infire |
| [Predibase / LoRAX](Predibase.md) | LoRAX v0.12.1 public fork · original repository returned 404 · adapter admission order |
| [CoreWeave](CoreWeave.md) | CKS Dynamo manifests · Tensorizer · rollout KV across live policy updates |
| [Modular](Modular.md) | MAX 26.8 · Mach eligibility and Python fallback · scheduler timing |
| [Hugging Face](Hugging-Face.md) | Transformers 5.27.1 admission and generation limits · Endpoints autoscaling · archived TGI |
| [Inferact](Inferact.md) | Kimi K3.1 Pro on TPU v7 · remote KV placement · AgentX throughput and acceptance assumptions |
| [RadixArk](RadixArk.md) | Miles v0.2.1 rollout precision and KV namespaces · SGLang DFlash2 |
| [Tenstorrent](Tenstorrent.md) | QuietBox 2 batching · Server v0.29.0 model images · TT-LLK migration to TT-Metal |
| [IBM](IBM.md) | Spyre / SendNN 2.6.3 · CurveBender · vLLM KV snapshots on main, absent from v0.36.0 |
| [BentoML](BentoML.md) | Service workers and adaptive batching · historical BentoVLLM P/D connector · overload responses |

## Historical source notes and model release reconciliation

The live directory above is the stable **49-profile navigation** (19 China / 30 US), not a model-release feed. Dated company additions, version crosswalks, source corrections, first-party launch receipts and old catalog reconciliation are kept in [Organizations source chronology](SOURCE_CHRONOLOGY.md), with dated corrections where a prior expectation changed; the [Baidu primary-source audit](../reviews/BAIDU_PRIMARY_SOURCE_AUDIT_20261111.md), [Alibaba primary-source audit](../reviews/ALIBABA_PRIMARY_SOURCE_AUDIT_20261112.md) and [MiniMax/ByteDance source audit](../reviews/MINIMAX_BYTEDANCE_PRIMARY_SOURCE_AUDIT_20261113.md) and [Kimi/Zhipu source audit](../reviews/KIMI_ZHIPU_PRIMARY_SOURCE_AUDIT_20261113.md) document the recent company maps. New product/API/model names should be verified against original vendor sources before being described as current. The [November 5 source audit](../reviews/ORG_LAB_OSS_SWEEP_20261105.md) records inclusion boundaries.

**Editorial boundary.** Organization pages represent verifiable first-party releases or research directly attributable to a team. Coauthored work belongs in topical paper lists unless an institution explicitly presents its own system. An API feature is not proof of an undisclosed serving implementation.
