# Quantization & Compression

[← Topics](README.md) · [← Home](../README.md)

## Overview & principles

Quantization reduces representation and transfer cost, but gains depend on hardware formats, dequantization, numerical error, and the availability of executable low-bit kernels. Separate weight, activation, KV and recurrent-state precision.

## Open-source ecosystem

- **Ascend checkpoint → runtime → operator:** [msModelSlim](https://gitcode.com/Ascend/msmodelslim) handles offline calibration and export; vLLM-Ascend documents [deployment (v0.30.0)](https://docs.vllm.ai/projects/ascend/en/v0.30.0/user_guide/feature_guide/quantization.html) and [runtime method dispatch](https://docs.vllm.ai/projects/ascend/en/latest/developer_guide/Design_Documents/quantization.html); [CANN weight-quantized matmul](https://gitcode.com/cann/ops-nn/blob/master/matmul/weight_quant_batch_matmul_v2/README.md) specifies chip, packing, and group-scale constraints. In the v0.30.0 blockwise-FP8 checkpoint path, 950PR/950DT use native FP8 matmul after MXFP8 regrouping; on other supported Ascend targets the loader dequantizes at load and the documented matmul path is BF16. Checkpoint compatibility does not establish native FP8 execution or an identical resident weight footprint on 910B2.
- **GPU comparison:** Cross-check [vLLM's hardware and fallback matrix](https://docs.vllm.ai/en/latest/features/quantization/), [NVIDIA Model Optimizer](https://github.com/NVIDIA/Model-Optimizer), and [TensorRT quantized formats](https://docs.nvidia.com/deeplearning/tensorrt/latest/inference-library/quantized-types-schemes.html). Distinguish native weight-and-activation arithmetic from weight-only paths; compressed weights can be retained even if the requested activation format falls back. [SGLang quantized KV](https://docs.sglang.io/docs/advanced_features/quantized_kv_cache) is a separate attention-backend contract.

## Industry practice & engineering developments

**MiniMax M4 (Dec 2026; first-party report, §2.4.2).** [System map](../organizations/MiniMax.md#minimax-m4--modelsystemhardware-co-design-2026-12-04): FP4 routed experts/indexer QK and FP8 attention/shared-expert projections with quantization-aware training from 1M-context mid-training through RL. Match forward, rollout and inference arithmetic; reconstruct quantized operands for backward. Hardware format and kernel support must be verified separately.

**DeepSeek Ascend:** [DeepGEMM-Ascend](https://github.com/deepseek-ai/DeepGEMM-Ascend) provides BF16/FP8/FP4 GEMM, [TileKernels](https://github.com/deepseek-ai/TileKernels/tree/main/tile_kernels/quant) supplies casting/dequantization and fused SwiGLU+quantization, [FlashMLA](https://github.com/deepseek-ai/FlashMLA) handles FP8/FP4 KV layout, and [DeepEP-Ascend](https://github.com/deepseek-ai/DeepEP-Ascend) supports FP8 dispatch/BF16 combine. Follow scale layouts and conversion costs across producer and consumer. The published Ascend paths target the 950 family, with component-specific requirements for [DeepGEMM-Ascend](https://github.com/deepseek-ai/DeepGEMM-Ascend#requirements) and [FlashMLA](https://github.com/deepseek-ai/FlashMLA#requirements). FlashMLA's September 30 update changed FP8/FP4 KV packing and dropped Hopper and older model support; see the [upstream legacy revision](https://github.com/deepseek-ai/FlashMLA/tree/ba89a3466e9470ad08ab39738d4e7bb66989e1e7) for the earlier layout. [Stack overview](../organizations/DeepSeek.md#ascend-full-stack-refresh-2026-11-26--28).

Use [NVIDIA](../organizations/NVIDIA.md), [DeepSeek](../organizations/DeepSeek.md) and [Huawei](../organizations/Huawei.md) to connect numerical formats with deployed accelerator and kernel support.

## Foundations

| Paper | Venue | Representative affiliations | Why it matters |
|---|---|---|---|
| [QServe: W4A8KV4 Quantization and System Co-design for Efficient LLM Serving](https://proceedings.mlsys.org/paper_files/paper/2025/hash/fbe2b2f74a2ece8070d8fb073717bda6-Abstract-Conference.html) | MLSys 2025 | MIT Han Lab · collaborators | QoQ 渐进量化与权重重排降低 W4A8 GEMM 的反量化开销；SmoothAttention 缓解 KV4 精度下降。 |

## Research directions (6)

Engineering directions organize the research literature by primary mechanism; related work may cross topic boundaries.

| Direction | Papers | What to work on |
|---|---:|---|
| [Weight-Only & Rotation](#weight-only--rotation-12) | 12 | GPTQ/AWQ、Codebook 与旋转变换后的权重量化。 |
| [Weight-Activation & Hardware Formats](#weight-activation--hardware-formats-14) | 14 | W/A 量化、Outlier、FP8/FP4/MX 等格式与硬件映射。 |
| [Mixed Precision & Bit Allocation](#mixed-precision--bit-allocation-8) | 8 | 不同 Layer/Channel/专家分配 Bitwidth 与误差预算。 |
| [KV Cache Quantization](#kv-cache-quantization-9) | 9 | KV 独立低比特表示和解量化执行；不重复收录到 KV 主类。 |
| [Recurrent State Quantization](#recurrent-state-quantization-4) | 4 | 线性 Attention/递推模型的持久状态量化，关注误差累积、状态访存与 Serving 内存。 |
| [Lossless & Delta Compression](#lossless--delta-compression-6) | 6 | 无损熵编码、权重流式解压与多模型 Delta。 |
| **Total** | **53** | |

## Papers (53)

### Weight-Only & Rotation (12)

GPTQ/AWQ、Codebook 与旋转变换后的权重量化。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2023 | [GPTQ: Accurate Post-Training Quantization for Generative Pre-trained Transformers](https://arxiv.org/abs/2210.17323) | ICLR 2023 | 近似二阶权重逐块量化并设计 GPU 权重量化执行路径，降低大模型显存占用。（KEEP_FOUNDATIONAL） |
| 2024 | [AWQ: Activation-aware Weight Quantization for On-Device LLM Compression and Acceleration](https://proceedings.mlsys.org/paper_files/paper/2024/hash/42a452cbafa9dd64e9ba4aa95cc1ef21-Abstract-Conference.html) | MLSys 2024 | 依据激活选择重要通道并优化权重缩放，配合设备侧低比特推理执行框架。（KEEP_FOUNDATIONAL） |
| 2024 | [Extreme Compression of Large Language Models via Additive Quantization](https://proceedings.mlr.press/v235/egiazarian24a.html) | ICML 2024 | 多 Codebook Additive Quantization 和快速 GPU/CPU 生成路径，覆盖极低位宽模型部署。 |
| 2024 | [OmniQuant: Omnidirectionally Calibrated Quantization for Large Language Models](https://openreview.net/forum?id=8Wuvhh0LYW) | ICLR 2024 | Block-wise Outlier Suppression 与等价变换学习，支持可部署的 W/A 低比特推理。 |
| 2024 | [QuaRot: Outlier-Free 4-Bit Inference in Rotated LLMs](https://proceedings.neurips.cc/paper_files/paper/2024/hash/b5b939436789f76f08b9d0da5e81af7c-Abstract-Conference.html) | NeurIPS 2024 | Hadamard Rotation 去除 Quantization Outliers，结合端到端 INT4 执行实现 W/A/KV 量化。 |
| 2024 | [SqueezeLLM: Dense-and-Sparse Quantization](https://proceedings.mlr.press/v235/kim24f.html) | ICML 2024 | 非均匀稠密低比特表示与 Outlier 稀疏补偿结合，优化生成执行的精度/速度。 |
| 2025 | [DecDEC: A Systems Approach to Advancing Low-Bit LLM Quantization](https://www.usenix.org/conference/osdi25/presentation/park-yeonhong) | OSDI 2025 | 将量化残差置于 CPU，仅按动态显著通道回传，在低比特质量、显存与延迟间做运行时权衡。 |
| 2025 | [Q-Palette: Fractional-Bit Quantizers Toward Optimal Bit Allocation for Efficient LLM Deployment](https://openreview.net/forum?id=l4F50jpiVH) | NeurIPS 2025 | 推导高斯化权重在给定比特预算下的信息论最优比特分配，给出从格栅编码量化到向量、标量量化的分数比特量化器族与配套 CUDA 内核，并联合优化量化器选择与层融合决策。 |
| 2025 | [SpinQuant: LLM Quantization with Learned Rotations](https://proceedings.iclr.cc/paper_files/paper/2025/hash/e5b1c0d4866f72393c522c8a00eed4eb-Abstract-Conference.html) | ICLR 2025 | 学习等价旋转降低量化 Outlier，兼顾 Weight、Activation 和 KV Cache 精度。 |
| 2026 | [Bridging the Gap Between Promise and Performance for Microscaling FP4 Quantization](https://proceedings.iclr.cc/paper_files/paper/2026/hash/b87bb4f6346d727b265088235e5bc389-Abstract-Conference.html) | ICLR 2026 | 针对 NVFP4 小分组使离群抑制失效、MXFP4 二次幂缩放误差偏大的问题，提出旋转融合进权重的 GPTQ 变体并对激活在线旋转，配高性能 GPU 内核；B200 上层内 3.6 倍、端到端 2.2 倍加速。 |
| 2026 | [GyRot: Leveraging Hidden Synergy between Rotation and Fine-grained Group Quantization for Low-bit LLM Inference](https://2026.hpca-conf.org/details/hpca-2026-main-conference/38/GyRot-Leveraging-Hidden-Synergy-between-Rotation-and-Fine-grained-Group-Quantization) | HPCA 2026 | 旋转与细粒度分组量化协同，结合低位宽 GEMM 执行。 |
| 2026 | [TwinQuant: Learnable Subspace Decomposition for 4-Bit LLM Quantization](https://proceedings.mlr.press/v306/wang26el.html) | ICML 2026 | 联合低秩/残差分解与量化友好子空间学习，Fuse 两分量的 GEMM/Epilogue 避免中间 HBM 物化；作者 Llama3/Qwen3 真实推理评测 Near-FP16 Quality + **相对 FP16 最多 1.8× E2E Speedup**。**需要量化子空间拟合/改变权重表示**，不等于同精度 BF16 Kernel 改进。（KEEP_STRICT; REAL_HARDWARE_AUTHOR_REPORTED; MODEL_CHANGED） |

### Weight-Activation & Hardware Formats (14)

W/A 量化、Outlier、FP8/FP4/MX 等格式与硬件映射。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2022 | [GPT3.int8(): 8-bit Matrix Multiplication for Transformers at Scale](https://papers.neurips.cc/paper_files/paper/2022/hash/c3ba4962c05c49636d4c6206a97e9c8a-Abstract-Conference.html) | NeurIPS 2022 | LLM.int8 混合精度分解把异常值维度保留 FP16，其余低位宽 GEMM 实际执行。（KEEP_FOUNDATIONAL） |
| 2023 | [SmoothQuant: Accurate and Efficient Post-Training Quantization for Large Language Models](https://proceedings.mlr.press/v202/xiao23c.html) | ICML 2023 | 利用数学等价变换将 Activation Outlier 量化难度迁移到权重，实现可执行的 W8A8 GEMM。（KEEP_FOUNDATIONAL） |
| 2024 | [Atom: Low-Bit Quantization for Efficient and Accurate LLM Serving](https://proceedings.mlsys.org/paper_files/paper/2024/hash/5edb57c05c81d04beb716ef1d542fe9e-Abstract-Conference.html) | MLSys 2024 | W4A4 混合精度、细粒度量化与 INT4 算子共同设计，报告 Serving SLO 下的端到端吞吐。 |
| 2025 | [COMET: Towards Practical W4A4KV4 LLMs Serving](https://doi.org/10.1145/3676641.3716252) | ASPLOS 2025 | 联合设计 W4A4KV4 量化、Outlier 处理与低比特 GPU 执行路径，实现端到端 LLM Serving。 |
| 2025 | [MiLo: Efficient Quantized MoE Inference with Mixture of Low-Rank Compensators](https://proceedings.mlsys.org/paper_files/paper/2025/hash/9032e5c9ec394ce768a2fa9bdc56af6c-Abstract-Conference.html) | MLSys 2025 | 结合低秩补偿、混合位宽和 Tensor Core 友好 INT3 MoE GEMM。 |
| 2025 | [MX+: Pushing the Limits of Microscaling Formats for Efficient Large Language Model Serving](https://doi.org/10.1145/3725843.3756118) | MICRO 2025 | 通过 Microscaling Block 中的异常值编码扩展 Mantissa，改善 MXFP4 的精度与格式开销权衡，并评估 GPU 低精度推理的软件执行和硬件映射；非纯精度 Benchmark。 |
| 2026 | [High-Throughput Non-Uniformly Quantized 3-bit LLM Inference](https://doi.org/10.1145/3774934.3786423) | PPoPP 2026 | Quantix 将非均匀 3-bit 量化的硬件对齐 Bit Shuffle 与 Dequant-Multiply Fusion 映射到 L40 GPU CUDA/TensorCores，报告实际 Kernel 与端到端低精度推理吞吐。 |
| 2026 | [Search Your Block Floating Point Scales!](https://proceedings.mlsys.org/paper_files/paper/2026/hash/633b0e871a48d542280c3ad03928e60d-Abstract-Conference.html) | MLSys 2026 | 优化 BFP Scale 并通过 FP4 Attention Kernel 验证低精度执行。 |
| 2026 | [TWLA: Achieving Ternary Weights and Low-Bit Activations for LLMs via Post-Training Quantization](https://openreview.net/forum?id=s1WSLFmnr8) | ICML 2026 | 用欧氏初始化到流形重定位的非对称三值量化器，加 Kronecker 结构正交旋转把权重整形成三峰分布并抑制激活离群，再以层间二阶交互代价做激活混合位宽分配，在 W1.58A4 下保持精度。 （APPROXIMATE_QUALITY_CHECKED；W1.58A4 与原精度模型须做质量-延迟同条件比较，非逐 Token 完全一致。） |
| 2026 | [Disaggregated Quantization: Specializing LLM Prefill and Decode](https://arxiv.org/abs/2609.26333) | arXiv 2026 (preprint) | 将 Prefill 与 Decode 的**权重量化/算术格式**解耦：另训 NVFP4 Prefiller，与 GGUF 低比特 Decoder 配合；ODP 从 SSD 流式加载 Prefill 权重。作者在 DGX Spark / llama.cpp 的 Qwen3.8-27B 8K Prompt 报告相对 weight-only TTFT 1.78×，vLLM 评估主要用于质量/精度，**不是同一条 vLLM Online-Serving 加速结果**。公开 [研究代码](https://github.com/IST-DASLab/disaggregated-quantization)；额外模型训练、短输入加载开销、架构限制必须保留。(KEEP_STRICT; REAL_GPU_AUTHOR_REPORTED; REQUIRES_FINETUNING; MODEL_CHANGED) |
| 2026 | [RoMeo: Mitigating Dual-dimensional Outliers with Rotated Mixed Precision Quantization](https://doi.org/10.1145/3774934.3786419) | PPoPP 2026 (Main Conference) | 通过 Rotation 把 Channel Outlier 迁移到 Token 方向，设计动态 Token Outlier 检测与 Sparse Mixed-precision Kernel 支持 4-bit 加速；[作者 Artifact](https://github.com/thu-pacman/RoMeo) 给出 RTX4090/H100、Qwen3、Batch/Shape Kernel/Layer 和 Accuracy 复现脚本。PPoPP 作者报告相对 FP16 最高 2.10× E2E、相对 QuaRot/MixQ 精度提升最多 5.17%；**量化改变权重/激活数值，非无损输出**。（KEEP_STRICT; ARTIFACT_PUBLIC; REAL_H100_4090; MODEL_PRECISION_CHANGED） |
| 2026 | [Is 2:4 Sparsity Still Worth It? Semi-Structured Sparsity versus Quantization in LLM Inference](https://arxiv.org/abs/2610.28947) | arXiv 2026 (preprint; Oct 22 announcement) | 同 Bit Budget/硬件 Tensor-Core Tier 下检验 2:4 Sparsity 与降 Bit 的收益；三代 GPU Kernel，H100 FP8 **重训练** 2:4 模型在 vLLM Prefill 报告 +27% 吞吐但 Blackwell FP4 质量未恢复。质量、训练成本和 Prefill-only 限制不可省略。（KEEP_STRICT；REQUIRES_RETRAINING；NOT_REPRODUCED） |
| 2026 | [BiLoCo: Binary Low-Rank Corrections for Post-Training Quantization](https://arxiv.org/abs/2610.32243) | arXiv 2026 (preprint; submitted Oct 23) | 以 Binary Sign 低秩残差纠正 FP4 PTQ 的量化误差：CUDA Core Add/Sub 与 Tensor Core FP4 GEMM 在单 Kernel Epilogue 并行，替代 SVDQuant 的高精度低秩乘法。作者在 B300 4B–72B LLM 与 Rank≤512、B1 报告相对纯 FP4 Kernel **额外延迟≤11%**（B≤8/Rank128 ≤20%），在匹配 Memory Budget 的 SVDQuant 质量相近或更好。**QUANTIZED_MODEL / KERNEL_OVERHEAD_NOT_FULL_SERVING_GAIN / NOT_REPRODUCED**。（KEEP_STRICT） |
| 2026 | [ResServe: Accurate and Efficient FP4 LLM Inference with Residue Compensation](https://arxiv.org/abs/2611.08713) | arXiv 2026 (Nov 5 preprint) | 用 **FP4 Base + FP4 Residue** 的 M-Ext GEMM 及 **ResAttn** 在 On-chip 恢复部分量化误差，Prefill 则按层选择补偿比例；基于 **vLLM0.26/FlashInfer/TensorRT Model Optimizer、NVIDIA B200、Qwen3-8B/32B 8K Input+256 Decode** 报告低负载 HTTP TTFT/TPOT/E2E 和编程质量。**相对同格式 W4A4，ResServe 仍有最高约3.4% E2E 开销；相对 W4A8 可快 22.4–53.3%；不等于原 BF16 输出等价**。作者报告所有实验局限于所测 B200/模型/格式。[Source](https://arxiv.org/html/2611.08713v1)。**REAL_GPU / APPROXIMATE_QUALITY_CHECKED / SAME_FORMAT_OVERHEAD / NOT_REPRODUCED**。（KEEP_STRICT） |

### Mixed Precision & Bit Allocation (8)

不同 Layer/Channel/专家分配 Bitwidth 与误差预算。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [Kameleo: In-Situ Activation-Precision Selection for Bit-Serial LLM Accelerators](https://arxiv.org/abs/2611.25971) | arXiv 2026 (Nov preprint) | 利用 Bit-serial PE 部分和近似质量信号在线选择 GEMM Activation Precision；四 LLM/七数据集在约 1% PPL Budget 下作者模拟 MXU Prefill Cycles 减少 2.11–2.34×、合成面积 +3.7%；无真实芯片端到端 Serving。（KEEP_PREPRINT_EXPLORE; PRIMARY_MANUSCRIPT_CHECKED; AUTHOR_REPORTED; NOT_REPRODUCED） |
| 2026 | [ADAngel: Accelerating Arbitrary-Precision Quantized LLMs with Adaptive Computing Mapping](https://www.usenix.org/conference/osdi26/presentation/liu-yao) | OSDI 2026 | 面向不对称精度 GEMM 构建 DPR 计算族和轻量 Runtime Dispatch，依据形状与位宽选择 Kernel。 |
| 2026 | [MixLLM: LLM Quantization with Global Mixed-precision between Output-features and Highly-efficient System Design](https://proceedings.mlsys.org/paper_files/paper/2026/hash/a66caa1703fe34705a4368c3014c1966-Abstract-Conference.html) | MLSys 2026 | 跨层按输出特征重要性分配量化位宽，设计反量化与 GEMM 重叠流水。 |
| 2026 | [PagedWeight: Efficient MoE LLM Serving with Dynamic Quality-Aware Weight Quantization](https://arxiv.org/abs/2607.16184) | arXiv 2026 (preprint) | 根据在线 KV 容量压力调节 MoE Expert Weights 的精度，将模型质量、显存与 Batch 吞吐联合优化；真实 MoE Serving 工作负载报告 GPU 内存与端到端性能。 **复审证据：**[arXiv](https://arxiv.org/abs/2607.16184)：KV Pressure 驱动动态 Expert Weight Quantization；作者报告 FP16-equivalent Accuracy 条件下最多 72% Memory Saving / 1.94× Throughput。MODEL_CHANGED/QUALITY_TRADEOFF。 （KEEP_SOURCE_VERIFIED; AUTHOR_REPORTED; NOT_INDEPENDENTLY_REPRODUCED） |
| 2026 | [Context-Aware Precision Scheduling for Small Language Models](https://arxiv.org/abs/2610.15640) | arXiv 2026 (preprint; Oct 11) | 以实测 Tensor Precision Cost 与上下文长度/KV 负担校准混合权重精度策略，修改 llama.cpp 在不丢弃 Session KV 的前提下切换已预置的多精度 Weight Bank；笔记本 GPU 上相对 Byte-aware Policy 报告 16K 情况更低 KL、长 Context Deadline 更稳定。**EXTRA_WEIGHT_BANK_MEMORY（作者约 2.072GiB） / MODEL_QUALITY_TRADEOFF / SLM_EDGE_ONLY**，不代表 910B2 通用 Prefill/Decode 加速。（KEEP_ADJACENT；EXECUTED_RUNTIME；NOT_REPRODUCED） |
| 2026 | [The Price of Precision: A Calibrated Cost Model for Mixed-Precision LLM Serving](https://arxiv.org/abs/2610.15629) | arXiv 2026 (preprint; submitted Oct 11) | 不再以平均 Bitwidth/Weight Bytes 代理 Latency，而是校准 Hardware/Stack 的 **Compute、Weight-load 与 KV-access** 主瓶颈，按 Prefill/Decode、Batch/Context 工作点预测执行成本，并结合 Per-tensor Accuracy Sensitivity 用 DP 选精度方案；作者在三类硬件比较预测/分配方法。**COST_MODEL_AND_ALLOCATOR / MODEL_QUANTIZATION_CHANGES_QUALITY / HARDWARE_CALIBRATION_REQUIRED / NO_UNIVERSAL_SPEEDUP**；不同于只按 Byte Budget 分位宽。（KEEP_STRICT；NOT_REPRODUCED） |
| 2026 | [StrataFlux: Memory-Hierarchy-Native Low-Bit LLM Inference](https://arxiv.org/abs/2611.08363) | arXiv 2026 (Nov 5 preprint) | **GPU-resident 2/3-bit Base Weights/KV + Host RAM/SSD 的选择性 Refinement Residual Bitstream**，将低精度 Decode 与按 Token/Block 传输的误差修正异步重叠，联合 Runtime Calibration 与 Cache Tiering。作者在 **RTX5090** 对 **Llama3.1-8B** 报 2-bit Weight-only WikiText2 PPL **9.46→8.40** 且原 Base 95.4% Tokens/s；在 **Qwen3-8B AIME avg@8** 的 Weight+KV 2-bit 设置报告 Accuracy **11.0→47.1%**。另 **128K PG-19 Teacher-forced 最后256 Token** 的 Llama3.1-8B 3-bit Weight/2-bit KV 下报告 PPL10.80、102 tok/s、GPU7.3GB，对比 vLLM AWQ4/FP8 KV 的 PPL11.03、106.8tok/s、14.3GB。**三个结果来自不同配置，不能拼成同一 Quality/Throughput/Memory 三赢；额外 CPU RAM/SSD 不是零总内存，128K 不是完整 Online Serving，质量仍非原 BF16 等价**。**REAL_GPU / SOURCE_PDF_METHODS / AUTHOR_REPORTED / NOT_REPRODUCED**。（KEEP_STRICT） |
| 2026 | [Elastic Precision: Software-Hardware Co-Design of a Mixed-Precision Architecture for Long-Context LLM Inference](https://arxiv.org/abs/2611.00915) | arXiv 2026 | **Coffee** 对每个 GEMM 子数组依据 **两侧输入统计及 Error Proxy** 选混合精度，软硬协同 Nested Storage/Adaptive Array，并按 Attention 重要度压缩 KV Read。作者 **SystemVerilog/Synopsys + ASAP7 1GHz 合成**与 **vLLM0.31 四×B200** 参考测量联合模型：对重实现的 PLENA **模型预测**最高吞吐 **2.55×**，对 B200 **模拟/校准推演**最高 **4.96×**；**不是制造 Coffee 芯片实测，跨系统带宽/乘法器归一化和质量预算须保留**。**KEEP_PREPRINT_EXPLORE / SYNTHESIS_PLUS_PERF_SIM / NOT_REAL_COFFEE_CHIP / NOT_REPRODUCED**。 |

### KV Cache Quantization (9)

KV 独立低比特表示和解量化执行；不重复收录到 KV 主类。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2025 | [Oaken: Fast and Efficient LLM Serving with Online-Offline Hybrid KV Cache Quantization](https://doi.org/10.1145/3695053.3731019) | ISCA 2025 | 离线确定 KV Outlier Threshold，在线低成本量化并协同 KV MMU/硬件引擎，减少长 Batch Attention 带宽。（KEEP_ADJACENT） |
| 2026 | [JanusQuant: Accurate and Efficient 2-bit KV Cache Quantization for Long-Context Inference](https://doi.org/10.1145/3774934.3786428) | PPoPP 2026 | RtSmooth 运行时平滑离群值，配合 Fast Absmax、Recent-token 分层表示和 Mixed-precision Attention Kernel；报告 KV 质量、显存与端到端 Decode 吞吐对照。（KEEP_ADJACENT） |
| 2026 | [SAW-INT4: System-Aware 4-Bit KV-Cache Quantization for Real-World LLM Serving](https://arxiv.org/abs/2604.19157) | arXiv 2026 (preprint) | 将 Token-wise INT4 与 Block-diagonal Hadamard Rotation 融合至 Paged KV 的 Quantization/Attention Kernel，公开 SGLang 运行与复现脚本；质量近 BF16 同时保持 Plain INT4 Serving Throughput。（KEEP_ADJACENT） |
| 2026 | [Read What Matters: Query-Adaptive Quantization for KV Caches (ReadKV)](https://arxiv.org/abs/2610.11245) | arXiv 2026 (preprint; Oct 8) | ReadKV 用 **Progressive KV Code** 分离已存 Bit Depth 与每 Query 的读取预算：Query 引导 Key-channel Prefix，再按 Attention 分配 Value-token Refinement，带校准失真和错误界。六模型 Quality 与 A10G **8K Context/B1/Single-layer** Kernel 测试彼此独立；同一测量边界下 **ReadKV 0.093ms vs TurboQuant 0.154ms（快约 39%），但 Dense BF16 仅 0.051ms，仍更快**，不能宣称超过 Dense 或完整 Serving。**APPROXIMATE_KV / PHYSICAL_DRAM_PROFILE / NOT_FULL_MODEL_E2E / AUTHOR_REPORTED / NOT_REPRODUCED**。（KEEP_ADJACENT） |
| 2026 | [Quant VideoGen: Auto-Regressive Long Video Generation via 2-Bit KV-Cache Quantization](https://proceedings.mlr.press/v306/xi26f.html) | ICML 2026 (PMLR 306; MIT Han Lab) | 针对 AR Video Diffusion 的时空 KV 相似性做 Semantic-aware Smoothing 与 Progressive Residual 2-bit 量化；作者在 LongCat-Video/HY-WorldPlay/Self-Forcing、H100/RTX4090 报告 KV Memory 最高降低 7.0×、End-to-end Latency **额外开销＜4%**，以更大 Context 增强长视频质量。**VIDEO_DIFFUSION_ADJACENT / LOSSY_KV / NOT_TEXT_LLM / NOT_SERVING_SPEEDUP**。（KEEP_ADJACENT；NOT_REPRODUCED） |
| 2026 | [SampKV: Saliency-Aware Mixed-Precision KV Cache for Efficient Diffusion Language Model Inference](https://aclanthology.org/2026.emnlp-main.1968/) | EMNLP 2026 Main (ACL Anthology, October) | dLLM Bidirectional Attention 的完整 BF16 KV 过大；大部分历史状态保留 2-bit、少量 Attention-salient Tokens 提高精度，**Triton Kernel 直接消费 Packed Mixed-precision Cache**，避免全精度中间物化；作者在 LLaDA/Dream 上相同负载最高 Peak Memory −54%，或相同 Peak Memory 预算吞吐最高 +2.06×，任务质量近似保持。**DISTINCT_COMPARISON_BUDGETS / QUANTIZED_MODEL_STATE / DIFFUSION_ONLY / NOT_REPRODUCED**。（KEEP_STRICT） |
| 2026 | [Beyond: Better-than-Full-Precision KV Caches via Learnable Non-Uniform Quantization as Implicit Regularization](https://aclanthology.org/2026.emnlp-main.526/) | EMNLP 2026 Main ([source](https://github.com/wsxhjnb1/Beyond-KV-Cache)) | 不再仅最小化 KV 重建误差，而是冻结 LLM Backbone、学习基于 Next-token NLL 的非均匀量化 Levels/Thresholds，并令 Training/Inference 使用同一 Hard Quantizer；4-bit Codes+Scale 相当于 5 effective bits/KV scalar（相对 BF16 3.2× 压缩）。作者 B300 Packed-cache Kernel 最高比 FA4 快 1.50×，所测 **vLLM E2E Throughput 最高 1.17×**；**LEARNED_QUANTIZER / MODEL_OUTPUT_QUALITY_CHANGED / KERNEL_VS_SERVING_SEPARATE / NOT_REPRODUCED**。（KEEP_STRICT） |
| 2026 | [BitDecoding-FP4: Native FP4 KV Cache Decoding via Algorithm-System Co-Design](https://arxiv.org/abs/2611.09825) | arXiv 2026 (Nov 6 preprint) | Dual-residual FP4 Query、Underflow-aware Probability Scaling、Outlier-aware K Quantization + Transposed Softmax/Stacked MMA，使 NVFP4/MXFP4 Paged KV 直接参与 Decode；作者 **B300、Qwen3-4B/30B-A3B、64K–128K** 实测相对 BF16 KV Peak Serving Throughput 2.4–3.0×，质量接近但**非逐位等价**。[Code](https://github.com/OpenBitSys/BitDecoding-FP4)。**REAL_GPU / APPROXIMATE_QUALITY_CHECKED / NOT_REPRODUCED**。（KEEP_STRICT） |
| 2026 | [LoopKV: Loop-Aware KV Cache Compression for Serving Looped Transformers](https://arxiv.org/abs/2611.04137) | arXiv 2026 (preprint, Nov 3) | 对每个 Recurrent-depth **Loop×Layer Cell** 校准 KL Damage，选择 4-bit/2-bit/跨 Loop KV 指针共享，并通过 Attention-adaptive Value Bitplane Reads + Fused Kernel/Whole-step CUDA Graph 控制 Decode Launch。作者 **Ouro1.4B/2.6B/Dory、vLLM0.26、RTX PRO6000** 测质量、峰值吞吐和特定 SLO Goodput：在 16K/特定 AIME Trace 报告 LoopKV-M 相对 KIVI-4 **1.7–2.2× Goodput**（多个 seed）；**特定 Looped Model 与近似质量变化，不适于普通 Transformer KV**。**REAL_GPU / MODEL_SPECIFIC / NOT_REPRODUCED**。（KEEP_STRICT） |

### Recurrent State Quantization (4)

线性 Attention / Hybrid LLM 的持久 Recurrent State 低比特表示；关注递推误差、状态读写流量与并发 Serving 内存，不等同于 KV Cache Quantization。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [LeapQuant: Efficient Linear Attention with Accurate Recurrent State Quantization](https://arxiv.org/abs/2609.38166) | arXiv 2026 (preprint) | 对 Gated DeltaNet/Kimi Delta Attention 等递推状态采用窗口级量化，并用高精度 Compensator Tokens 与 Residual Smoothing 控制误差累积和离群值；作者在 NVIDIA B200、RTX PRO 6000、RTX 5090 报告 Kernel 加速 2.05–3.70×、端到端输出吞吐提升 1.23–1.65×，状态存储流量约降低 3.4×、特定模型端到端内存减少 41–56%。未找到作者公开完整复现代码；结果为作者报告，非独立复现。（KEEP_STRICT; PREPRINT; REAL_GPU; APPROXIMATE_QUALITY_CHECKED） |

| 2026 | [STEPQuant: When and Where Errors Matter in Delta-Rule Recurrent State Quantization](https://arxiv.org/abs/2609.38169) | arXiv 2026 (preprint) | 按时间误差持续性和空间 Key-row/Value-column 敏感度分配精度，采用 packed state 与异步写回；与 LeapQuant 的窗口级量化/补偿 Token 属于不同误差预算策略。作者报告 nominal 6-bit 状态接近 FP32 质量、状态压缩超过 5×、总 serving memory 最高减少 68.7%。公开 [STEPQuant source, SGLang integration, tests and reproduction scripts](https://github.com/Dreamer-Toby/STEPQuant)；结果未独立复现。（KEEP_STRICT; PREPRINT; PUBLIC_CODE; AUTHOR_REPORTED） |
| 2026 | [DAMP: Decay-Aware Mixed-Precision Recurrent-State Quantization](https://arxiv.org/abs/2608.27513) | arXiv 2026 (preprint) | 离线结合量化误差能量与 learned decay 对误差的保留程度识别高风险 Key channels，将其保留 FP16、其余状态使用 INT8，并融合状态更新。作者报告状态存储减少 69.1%、更新 Kernel 最高 2.59×、full-model TPOT 最高降低 19.0%。未找到作者维护的公开代码；论文披露校准、Kernel 与 serving 评测细节，性能仍为作者报告。（KEEP_STRICT; PREPRINT; NO_PUBLIC_CODE_FOUND; AUTHOR_REPORTED） |
| 2026 | [PACE: Periodic and Channel-Aligned Encoding of Four-Bit Recurrent States](https://arxiv.org/abs/2610.29545) | arXiv 2026 (preprint; Oct 22 announcement) | Gated Delta State 每 N Tokens 而非逐 Token 量化，Channel-aligned Scale + Head-wise 4/8-bit，Buffer 计入 Memory；四个 4B–35B Hybrid 模型及 Triton Decode 测试，相较 DAMP/Q-Mamba 有质量-容量优势，非原模型精确等价；仅报告指定缓冲/Decode 配置。（KEEP_STRICT；QUALITY_TRADEOFF；NOT_REPRODUCED） |

### Lossless & Delta Compression (6)

无损熵编码、权重流式解压与多模型 Delta。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2025 | [DeltaZip: Efficient Serving of Multiple Full-Model-Tuned LLMs](https://doi.org/10.1145/3689031.3717468) | EuroSys 2025 | 使用权重 Delta 编码与服务端加载/切换设计支撑多个全量微调模型。 |
| 2026 | [Approaching Shannon Bound with Lossless LLM Weight Compression](https://doi.org/10.1109/ISCA66397.2026.00024) | ISCA 2026 | 面向推理 GEMM Tile 的熵编码与在线无损解码，实测 Serving。 |
| 2026 | [ENEC: A Lossless AI Model Compression Method Enabling Fast Inference on Ascend NPUs](https://arxiv.org/abs/2604.03298) | ISCA 2026 | 用块式定长编码、向量化整数变换与逐层流水解压逐位恢复权重。作者在 [单卡 910B2 Transformers 测试](https://arxiv.org/html/2604.03298v1#S6.SS3) 中，相对未压缩且部分权重卸载至 CPU 的基线，报告 Falcon-40B 的 TTFT、TPOT 分别最高改善 6.3×、4.9×；该对照不涵盖全驻留权重或在线 Serving 吞吐。 |
| 2026 | [LILo: Harnessing the On-chip Accelerators in Intel CPUs for Compressed LLM Inference Acceleration](https://doi.org/10.1109/HPCA68181.2026.11408577) | HPCA 2026 | Intel IAA 无损权重解压与 AMX/AVX 推理计算重叠，并按 MoE 特征选择性压缩以减少超大模型存储卸载；作者公开了 Xeon IAA 实验 Artifact，复现依赖特定 CPU。 |
| 2026 | [ZipServ: Fast and Memory-Efficient LLM Inference with Hardware-Aware Lossless Compression](https://doi.org/10.1145/3779212.3790250) | ASPLOS 2026 | 压缩态权重和 Tensor Core 友好解码协同，减少无损权重 I/O。 |
| 2026 | [MINE: Entropy-coded Memory-efficient Inference for Large Language Models](https://arxiv.org/abs/2611.09424) | arXiv 2026 (preprint, Nov 6) | **dtANS-LLM** 让 Entropy-coded Weight 在 GPU 上 Fused Decode+MatVec，通过 per-tensor Auto-tune 平衡额外 Decode Compute 与 HBM Bytes；以 vLLM 插件集成。作者 **Llama3.1-8B-Instruct、RTX4060Ti/5090、单流 B=1** 测多个 Checkpoint/Format，基于 **2.1-bit EntQuant checkpoint** 报告相对最快指定基线 2.52×/1.48×；**Lossless 仅指对已量化权重的熵编码无损，不表示从 BF16 模型整体无损；Prefill 非目标**。**REAL_GPU / SINGLE_STREAM / MODEL_ALREADY_QUANTIZED / NOT_REPRODUCED**。（KEEP_STRICT） |

*Paper links, venue, and mechanism notes are preserved from the prior curation. Inline HOLD/KEEP labels are review notes, not G0–G5 acceptance verdicts. Reported speedups are not independently reproduced.*
