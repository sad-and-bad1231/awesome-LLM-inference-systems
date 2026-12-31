# Organizations

**2027-01-01（北京时间）工程复核。** 先从问题找项目，再用发布标签或提交号核对运行条件。模型目录保留各条目的原核对日期，托管接口请按厂商目录确认可用版本。

[← Home](../README.md) · [98 source repositories](../communities/README.md#open-source-systems--grouped-by-execution-boundary) · [Research labs](../communities/README.md#research-source-directory--stable-roles)

**从问题进源码。** 等待首个 token 时，沿[分离式服务](../topics/distributed-serving/industry.md)查路由和交接。命中仍要重算时，沿[缓存](../topics/kv-cache-memory/industry.md)查窗口与状态。草稿接受率对不上时，比较[三种计数方法](global-engineering.md#投机解码计数)。另见[八组工业对照](../topics/README.md#同一问题企业和上游分别改了哪一层)和[组织公开项目](../topics/README.md#vllm-hust-公开项目)。

**49 份档案包括中国 19 份、美国 30 份。** 两份索引从工程问题切入，与档案有重叠。只短列的项目直接链接代码、文档或报告，不另建企业档案。

| 从哪里读 | 工程入口 | 对应下方档案 | 仅在索引短列 |
|---|---:|---:|---:|
| [中国推理工程索引](china-engineering.md) · 调度、状态交接、设备适配 | 39 | 19 | 20 |
| [海外推理工程对照](global-engineering.md) · 路由、窗口、执行形状 | 14 | 10 | 4 |

Atlas 的团队卡片用于发现线索，同一机构可有多张。设备插件、联合项目和厂商自研实现按各自来源标注。对照实验见[全球实验室与开源团队](../communities/research-labs.md)。

## How organizations are selected

These **49 China/US profiles** cover model designs that change inference cost, runtime and accelerator implementations, and deployment reports with identifiable workloads. Hosted features describe behavior visible to callers. The [community index](../communities/README.md) lists shared projects under their upstream maintainers.

Use code and released artifacts to check execution paths, engineering reports for workload conditions, and service documentation for compatibility. The [November 5 audit](../reviews/ORG_LAB_OSS_SWEEP_20261105.md) records the original selection criteria.

## China

| Organization | Public work |
|---|---|
| [DeepSeek](DeepSeek.md) | [DeepInfer 抢占与草稿计数](DeepSeek.md#从离线请求看抢占与草稿计数) · V4.1 Flash 1214 与 1017 · 线上 E/P/D 和 3FS · [执行库](DeepSeek.md#execution-and-communication-libraries) |
| [Tencent](Tencent.md) | [KsanaLLM 滑窗截断与 FlexKV 部分写入](Tencent.md#前缀树命中后还有多少块能用) · Hy4.1 Flash / DFly2.1 · DSpine2 |
| [Alibaba Group / Qwen](Qwen-Alibaba.md) | [Tair KVCM 拒绝请求与 MNN 前缀复用](Qwen-Alibaba.md#一次复用要查哪一层) · [分支与实验](Qwen-Alibaba.md#tair-kvcache--open-source-global-cache-management-and-simulation) · [RTP-LLM 历史代码](Qwen-Alibaba.md#rtp-llm--reports-and-historical-code) · Qwen4 / FlashKV |
| [Huawei / Ascend](Huawei.md) | [MindIE Motor 选实例](Huawei.md#先查实例选择再查设备执行) · [社区插件配套表](Huawei.md#november-10-2026--community-vllm-ascend-release-boundary) · v0.30.0.post2 稳定版、v0.35.0rc2 候选版 · 910B2 / 950 |
| [StepFun](StepFun.md) | Step 5 API · Preview NVFP4 exclusions · 950DT P/D page ownership |
| [MiniMax](MiniMax.md) | [MFlashKV 读回、同步和异常清理](MiniMax.md#从一个磁盘块追到使用它的算子) · M4 稀疏注意力报告 · 端点 ABI 7 |
| [Moonshot AI / Kimi](Moonshot-Kimi.md) | [Mooncake Rust 客户端超时](Moonshot-Kimi.md#先分清传输超时和计算状态) · 950DT 上的 P/D 传输和解码抢占 |
| [Zhipu AI / GLM](Zhipu-GLM.md) | [GLM-5.4 跨循环存储与预取](Zhipu-GLM.md#共享地址能否保住第一轮的状态) · GLM-5.3-Flash EPD |
| [Xiaomi / MiMo](Xiaomi.md) | MiMo V2.6 Pro / Flash API revisions · Pro-MOPD target and draft windows |
| [ByteDance / Seed](ByteDance.md) | [Seed 的 FlashComm 分块与火山引擎的缓存服务](ByteDance.md#分开核对通信库和火山引擎服务) · Triton-distributed · 方舟用量字段 |
| [Baidu / Paddle](Baidu.md) | [FastDeploy 两次资源等待](Baidu.md#区分两次资源等待与算子耗时) · ERNIE 5.5 Preview · HALOps 稀疏 MLA |
| [Meituan / LongCat](Meituan.md) | [LongCat 的全局页号与本地页号](Meituan.md#从全局页号算出本地页号) · W4A4 格式 · Atlas A2 部署 |
| [Xiaohongshu / Rednote](Xiaohongshu.md) | [Nebula 的超时重算与槽位释放](Xiaohongshu.md#同一个片段已命中为何还不能释放) · HYPIC · RedRSI-Serve v1.2 |
| [Ant Group](Ant-Group.md) | Ling-3.3-flash · Humming recompilation · cuLA on SM8x · LLaDA3.0-Live |
| [Kuaishou / Kwai](Kuaishou.md) | Keye-VL 2.0 on the Hopper SGLang fork · sparse KV slots · Vanchin cache updates |
| [JD.com / JD Cloud](JDCloud.md) | xLLM v0.13.0 · standalone xLLM Service archived · host-page reuse · H3 jobs |
| [iFLYTEK / Spark](iFLYTEK.md) | Spark X2.6 endpoints · reasoning and output token accounting · speech cost disclosure |
| [Moore Threads](MooreThreads.md) | vllm-musa v0.28.0 与主线的 Core 提交 · Qwen4 预填充 · S5000 上的 DFlash2 |
| [Cambricon / MLU](Cambricon.md) | [MLA 的索引和量化开销](Cambricon.md#按字节核算一页稀疏缓存) · vLLM-MLU 平台注册 · torch_mlu 与 CNToolkit |

## United States

Use the profiles to distinguish public accelerator/compiler paths, serving and fleet policies, and reproducible workloads. Published API behavior does not identify a provider’s internal engine.

| Organization | Primary focus |
|---|---|
| [NVIDIA](NVIDIA.md) | [Dynamo 1.8.0 放行与 NIXL 1.6.0 读回](NVIDIA.md#从路由放行到读回校验) · TensorRT-LLM 1.4.0rc8 · Rubin 报告 |
| [Google](Google.md) | [TPU Sync v0.1.1 状态分流](Google.md#tpu-上一次命中要走哪条数据路径) · TorchTPU 0.34.0 · Raiden |
| [Microsoft](Microsoft.md) | [ORT GenAI 0.20.0 的验证日志](Microsoft.md#用验证日志区分匹配和提交) · Maia 200 的 Copilot 工作负载 |
| [AMD](AMD.md) | [ATOM v0.1.13 分块选择](AMD.md#从批内行数定位-qkv-投影分块) · ROCm / AITER · MoRI-IO 与 UMBP |
| [OpenAI](OpenAI.md) | [gpt-oss 注意力数值检查](OpenAI.md#用常量输入核对-gpt-oss-注意力) · Etched 优化实验 · 托管 API |
| [Anthropic](Anthropic.md) | Claude Opus / Sonnet 5.6 streaming · prompt caching · multi-chip serving disclosure |
| [Meta](Meta.md) | [ExecuTorch 1.7.0 的 DFlash 批处理和回退](Meta.md#投机验证后哪些状态要回退) · Cap-and-Track · KernelEvolve |
| [AWS](AWS.md) | [Trainium 分段预填充](AWS.md#trainium-上什么时候退回完整预填充) · vLLM Neuron 与 NxDI · SGLang-Neuron |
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
| [Cloudflare / Workers AI](Cloudflare.md) | [Infire 回执与会话恢复](Cloudflare.md#交接失败后会话还在吗) · Workers AI 缓存与视觉编码复用 |
| [Predibase / LoRAX](Predibase.md) | LoRAX v0.12.1 public fork · original repository returned 404 · adapter admission order |
| [CoreWeave](CoreWeave.md) | CKS Dynamo manifests · Tensorizer · rollout KV across live policy updates |
| [Modular](Modular.md) | MAX 26.8 · Mach eligibility and Python fallback · scheduler timing |
| [Hugging Face](Hugging-Face.md) | Transformers 5.27.1 admission and generation limits · Endpoints autoscaling · archived TGI |
| [Inferact](Inferact.md) | Kimi K3.1 Pro on TPU v7 · remote KV placement · AgentX throughput and acceptance assumptions |
| [RadixArk](RadixArk.md) | Miles v0.2.1 rollout precision and KV namespaces · SGLang DFlash2 |
| [Tenstorrent](Tenstorrent.md) | QuietBox 2 batching · Server v0.29.0 model images · TT-LLK migration to TT-Metal |
| [IBM](IBM.md) | Spyre / SendNN 2.6.3 · CurveBender · vLLM KV snapshots on main, absent from v0.36.0 |
| [BentoML](BentoML.md) | [自适应批处理超时](BentoML.md#超时发生在服务排队还是引擎执行) · 服务进程 · BentoVLLM 历史连接器 |

## Historical source notes and model release reconciliation

The live directory above is the stable **49-profile navigation** (19 China / 30 US), not a model-release feed. Dated company additions, version crosswalks, source corrections, first-party launch receipts and old catalog reconciliation are kept in [Organizations source chronology](SOURCE_CHRONOLOGY.md), with dated corrections where a prior expectation changed; the [Baidu primary-source audit](../reviews/BAIDU_PRIMARY_SOURCE_AUDIT_20261111.md), [Alibaba primary-source audit](../reviews/ALIBABA_PRIMARY_SOURCE_AUDIT_20261112.md) and [MiniMax/ByteDance source audit](../reviews/MINIMAX_BYTEDANCE_PRIMARY_SOURCE_AUDIT_20261113.md) and [Kimi/Zhipu source audit](../reviews/KIMI_ZHIPU_PRIMARY_SOURCE_AUDIT_20261113.md) document the recent company maps. New product/API/model names should be verified against original vendor sources before being described as current. The [November 5 source audit](../reviews/ORG_LAB_OSS_SWEEP_20261105.md) records inclusion boundaries.

**Editorial boundary.** Organization pages represent verifiable first-party releases or research directly attributable to a team. Coauthored work belongs in topical paper lists unless an institution explicitly presents its own system. An API feature is not proof of an undisclosed serving implementation.
