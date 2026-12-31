# 算子与编译 · GEMM & Low-Bit Kernels

[← 专题入口](../../kernels-compilers.md) · [工业实现](../industry.md) · [组织与固定平台](../platform.md) · [研究问题与论文](README.md) · [问题速查](README.md#问题速查) · [上一册](01-attention-2.md) · [下一册](03-dsl.md)

<a name="gemm--low-bit-kernels-13"></a>

### GEMM & Low-Bit Kernels (17)

矩阵计算、量化 GEMM 和硬件原生低比特执行。

#### Accelerator GEMM dispatch and fused tile pipelines

##### 矩阵形状改变后怎样选量化 GEMM 与流水？

**同题辨析** · MARLIN 与 LiquidGEMM 把解包藏进流水，QFactory 搜索合法变换，TensorBridge 把带微尺度的 FP4 送入 FP8 指令。先扫矩阵行数 M 找到两核耗时的交点，再用相同批量分布做分组和交替回放。两者切换次数不同，能检验 FlashServe 预备下一内核的收益。若交点随权重副本数移动，可按 [Blackwell 的逐层重放对照](../../benchmarking-analysis/papers/02-efficiency-1.md#压缩分片和访存如何改变实际瓶颈)检查两种精度各自能复用多少数据。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [TensorBridge: Bridging Microscaled FP4 Weights to FP8 Tensor Cores for LLM Serving](https://arxiv.org/abs/2612.39491v1) | [SIGOPS ATC 2026](https://doi.org/10.1145/3828523.3857032) | **[problem]** Hopper 能执行 FP8 矩阵乘，却没有原生 NVFP4 块缩放指令。<br>**[gap]** 把权重展开到高精度会增加读量，逐元素还原微尺度又可能堵住矩阵乘流水。<br>**[approach]** [TensorBridge](https://github.com/CLab-HKUST-GZ/atc26-tensorbridge/tree/c76da71fc17b5672bbd99ece6f15f8ab8bf3710f) 在寄存器中用移位加法近似合并 FP4 权重和微尺度，直接为 FP8 WGMMA 供数。<br>**[evidence]** [图 13](https://arxiv.org/pdf/2612.39491v1#page=13) H100、vLLM 0.20.2、ShareGPT 在线请求，四个模型的峰值吞吐为 NVFP4A16 Marlin 的 1.82–2.18×，与 W4A8 的差距在 2.6%–6.5%。<br>**[takeaway]** 与 Marlin 比较时激活位宽也改变了。[表 3](https://arxiv.org/pdf/2612.39491v1#page=11) 固定 NVFP4A8 后近似转换与精确路径的困惑度相差不超过 0.07，逐形状计时见[图 11](https://arxiv.org/pdf/2612.39491v1#page=12)。 |
| 2025 | [LiquidGEMM: Hardware-Efficient W4A8 GEMM Kernel for High-Performance LLM Serving](https://doi.org/10.1145/3712285.3759852) | SC 2025 | **[problem]** W4A8 权重少搬一半字节，却可能被低位转换与整数 GEMM 数据流拖慢。<br>**[gap]** 只换 Tensor Core precision 不会解决寄存器解包、共享内存搬运和 pipeline 空洞。<br>**[approach]** Load warpgroup 把 INT4 权重分块送入共享内存；各 Compute warpgroup 在寄存器内恢复 INT8，直接发整数 MMA，通过流水隐藏转换，不是原生 INT4×INT8 乘。<br>**[evidence]** 表 1 的 H800/80 GB 峰值生成吞吐：Llama2-70B 为 3,695 tok/s（B184），TRT-W4A16 为 2,266（B128）；Llama3-8B/Mistral-7B 对最强 TRT 路径反而仅 0.99×/0.98×。<br>**[takeaway]** 量化是否加速要用实际 batch/shape、精度与执行路径一起判断。 [全文](https://arxiv.org/pdf/2509.01229) |
| 2025 | [MARLIN: Mixed-Precision Auto-Regressive Parallel Inference on Large Language Models](https://doi.org/10.1145/3710848.3710871) | PPoPP 2025 | **[problem]** 4-bit 权重减少访存，但批量稍大时解包、反量化和分块不均会吞掉收益。<br>**[gap]** 早期权重量化核只在很小 M 有明显收益，没有很好利用批量增加后的权重复用。<br>**[approach]** MARLIN 离线重排权重与 scale，异步搬运并在寄存器解包，以条带分割维持 FP16 Tensor Core 流水。<br>**[evidence]** 单 RTX A6000、Llama-2-7B、固定 64 输入和 64 输出 token 的服务模拟中，相对 FP16 vLLM 的 TPOT 改善约 2.8×；A10 的 3.9× 是另一组大矩阵单算子（[图 1、15](https://spcl.inf.ethz.ch/Publications/.pdf/2025_marlin.pdf)）。<br>**[takeaway]** 固定 QPS 下的 TPOT 与固定 M 的 GEMM 各回答不同问题；存储是 INT4，寄存器中解包后仍用 FP16 Tensor Core。 |
| 2025 | [QFactory: Accelerating Quantized Large Language Model Serving with Qtile Graphs](https://www.usenix.org/conference/atc25/presentation/zhang-qihao) | USENIX ATC 2025 | **[problem]** 低位 LLM 的不同格式需要在不同 tile 上组合 scale、zero point 和反量化。<br>**[gap]** 给每个配置手写 CUDA kernel 难覆盖众多 bitwidth、shape 和平台。<br>**[approach]** QFactory 用 Qtile 图表达分块量化的合法变换，搜索并选择可执行 kernel。<br>**[evidence]** H100 图 6 在 M=1 的九组形状对 BitBLAS，W8/W4/W2 平均 1.17×/1.52×/1.66×；图 11 的 W2 整模对 BitBLAS 是 1.23×，不含 11008 维不满足打包对齐的 Llama2-7B。<br>**[takeaway]** 量化 compiler 需同时看可表示格式、搜索代价和真实 serving。 [全文](https://www.usenix.org/system/files/atc25-zhang-qihao.pdf) |
| 2026 | [FlashServe: Adaptive Kernel Provision for Quantized LLM Serving](https://doi.org/10.1109/2575-8411.2026.00078) | ICDCS 2026 | **全文待核。**<br>**[problem]** 连续组批会改变每步的矩阵行数，同一量化模型何时值得换核？<br>**[gap]** 固定内核错过更快的形状区间，每步只取最快的内核又忽略了切换成本。<br>**[approach]** FlashServe 联合估计推理和切换耗时，提前准备下一次切换，用当前内核的执行时间掩盖部分准备开销。<br>**[evidence]** [ICDCS 日程](https://icdcs.icdcs2026.org/main-technical-sessions)将副题写作 Dynamic GEMM Kernel Provision。[EPFL 书目与摘要](https://infoscience.epfl.ch/entities/publication/7309972e-4d14-4d79-80dc-3abce7dae15d)列出的八位作者相同，正式题名用 Adaptive Kernel Provision（第 763–773 页）。摘要只给出相对静态量化基线的推理延迟降幅。<br>**[takeaway]** 应记录连续停留在新区间的步数。停留太短时，换核成本可能超过这些步省下的时间。<br>**待核问题** 摘要所报 9.0%–13.6% 降幅分别对应哪种硬件、模型、静态内核和到达流？切换频率、额外显存及 p99 如何变化？ |

##### 如何减少大矩阵乘法量并控制额外搬运？

**同题辨析** · NeuronMLP 用低秩分解换掉部分乘法，SUBCUBIC-LLM 用块加减换乘法。前者先固定分解秩，后者先固定递归深度，逐项加入融合、缓存，再核算质量和小批回退。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2025 | [NeuronMLP: Efficient LLM Inference via Singular Value Decomposition Compression and Tiling on AWS Trainium](https://arxiv.org/abs/2510.25977) | arXiv 2025 (preprint, revised 2026) | **[problem]** Trainium 上推理 MLP 矩阵乘的片上数据流和显式内存布局会限制吞吐。<br>**[gap]** 仅靠默认 AWS matmul 或直接做低秩分解，可能把成本转成额外的片上搬运。<br>**[approach]** NeuronMLP（v1 名为 NeuronMM）让 NKI 分块连续执行两个低秩乘法，避免中间张量写回 HBM 并直接生成下游需要的转置布局。<br>**[evidence]** v4 图 5、表 2 在 EC2 trn1.2xlarge 上扫 M=1K–32K，权重 8192×16384、SVD 秩 4096，直接 NKI XW、分解后 NKI XUV 和融合路径平均分别用 57.89、37.47、27.63 ms。<br>**[takeaway]** 对直接乘的 2.09× 含近似降秩，同秩比较的 1.35× 才隔离流水与布局改写，另需验低秩模型质量。 [全文](https://arxiv.org/pdf/2510.25977v4) |
| 2026 | [Faster Inference and Training of Large Language Models using Strassen-like Matrix Multiplication Algorithms](https://arxiv.org/abs/2612.40290v1) | arXiv 2026 (preprint) | **[problem]** 大批 MLP 的矩阵乘由算力主导，能否用额外加法换掉一部分乘法？<br>**[gap]** Strassen–Winograd 的块和增加搬运、缓存占用与舍入误差，小矩阵甚至比常规 GEMM 慢。<br>**[approach]** SUBCUBIC-LLM 按形状选递归层数，小批回到常规乘法。将求和与量化融合，把预计算权重块和放入可由 KV 回收的 GPU 缓存。<br>**[evidence]** [§7 与表 3](https://arxiv.org/pdf/2612.40290v1#page=9) 用 H200 TP2 运行 Qwen3.5-27B W8A8。[表 4](https://arxiv.org/pdf/2612.40290v1#page=10) 中 ShareGPT 连续组批 128 时，相对 vLLM 0.34.0，P90 TTFT 降 20%，P90 TBT 降 10%。<br>**[takeaway]** [表 5](https://arxiv.org/pdf/2612.40290v1#page=11) 同模型温度为零时，LiveCodeBench5 从 72.61% 降到 71.14%。应分别核查速度、块和占用与数值变化，不能将 prefill 收益套到小批 decode。 |

#### Codebooks, nonuniform formats and table lookup

<a name="非均匀码本能否绕开逐元素解码"></a>

##### 查表与分区特化怎样摊薄低位权重的解码成本？

**同题辨析** · CodeGEMM 预计算激活与码本贡献，T-MAC 分解位平面，Vec-LUT 跨 token 组织表，VQ-LLM 优化码本缓存与布局。QIGen 的非均匀性来自分区大小和位宽。分别记录每张表能查多少次、每个特化内核能调用多少次，才能比较建表与编译的摊销。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2025 | [CodeGEMM: A Codebook-Centric Approach to Efficient GEMM in Quantized LLMs](https://neurips.cc/virtual/2025/poster/118305) | NeurIPS 2025 | **[problem]** 向量码本格式的 weight-only GEMM 会为每个元素查表并重构权重。<br>**[gap]** 存少位元不等于少访存，码本 miss 及重构也耗时。<br>**[approach]** CodeGEMM 先算 activation 与码本的贡献，再按压缩索引组合，避免重复权重重构。<br>**[evidence]** A100 80 GB / Hugging Face 实现上，图 5 的 2-bit Llama3.1-8B/70B 分别达 1.83×/8.93×；70B 的对手为 AQLM 1×16，65,536 项码本放不进共享内存，并非普遍的 2-bit 优势。<br>**[takeaway]** 码本空间、表重用与输出 tile 共同决定收益。 [全文](https://arxiv.org/pdf/2512.17970) |
| 2025 | [T-MAC: CPU Renaissance via Table Lookup for Low-Bit LLM Deployment on Edge](https://doi.org/10.1145/3689031.3696099) | EuroSys 2025 | **[problem]** 边缘 CPU 没有高吞吐低位乘加，传统低位模型需要先转换回宽位。<br>**[gap]** 只降低存储位宽会把每次层调用的开销移到解包和反量化。<br>**[approach]** T-MAC 把低位点积变成小表查询，并用位平面分解与向量化控制查表开销。<br>**[evidence]** 表 4 的 M2 Ultra 单核 Llama2-7B W4：llama.cpp/T-MAC/再开 fast aggregation 为 5.65/7.34/8.97 tok/s；前两项 WikiText2 PPL 同为 5.96，最快项退至 6.38。<br>**[takeaway]** 优势来自针对 CPU 指令的查表映射，不可外推至所有 Tensor Core 路径。 [全文](https://arxiv.org/pdf/2407.00088) |
| 2025 | [VQ-LLM: High-performance Code Generation for Vector Quantization Augmented LLM Inference](https://doi.org/10.1109/HPCA61900.2025.00112) | HPCA 2025 | **[problem]** 向量量化索引可压缩权重，却导致 GPU 上码本随机访问与 bank conflict。<br>**[gap]** 直接调用常规 GEMM 必须先恢复大矩阵，通用 sparse library 也不理解码本。<br>**[approach]** VQ-LLM 生成带 codebook cache、bank-aware layout 与调度的 VQ 计算 kernel。<br>**[evidence]** RTX 4090 24GB 上，图 13 中生成的 VQ 算子相对未优化实现平均延迟降低 46.13%；同样 4-bit 时图 16 的 VQ attention-decode 延迟是 AWQ/QoQ 元素量化对照的 1.01×，而 GEMV/GEMM 为 0.88×/0.96×，并非每个算子都赢。<br>**[takeaway]** 低比特格式应评估查表 locality，而非只报压缩率。 [全文](https://arxiv.org/pdf/2503.02236) |
| 2026 | [QIGen: A Kernel Generator for Inference on Nonuniformly Quantized Large Language Models](https://2026.cgo.org/details/cgo-2026-papers/7/QIGen-A-Kernel-Generator-for-Inference-on-Nonuniformly-Quantized-Large-Language-Mode) | CGO 2026 | **全文待核。**<br>**[problem]** CPU 解码读权重受带宽限制，分区大小与位宽都可变时，怎样高效执行矩阵向量乘？<br>**[gap]** 统一位宽的解包路径难以覆盖不等长混合分区。[2023 工坊稿算法 1–2](https://arxiv.org/pdf/2307.03738v1#page=3)和[算法 3](https://arxiv.org/pdf/2307.03738v1#page=4)示范 AVX2 4-bit 路径，不能据此推断 CGO 版的非均匀实验。<br>**[approach]** QIGen 联合选择存储格式和分区专用内核，[作者实现](https://github.com/tpegolotti/QIGen/blob/c59a3b6b5d9767e61ad78af2a5b98bf52ebeef03/README.md)用 LLVM ORC 生成代码，要求 AVX-512 VNNI。<br>**[evidence]** [示例源码](https://github.com/tpegolotti/QIGen/blob/c59a3b6b5d9767e61ad78af2a5b98bf52ebeef03/example.py#L11-L43)只在传入 `--parameters-path` 时给 `params` 赋值，随后用随机权重、组长 32、统一 2-bit、batch 1 比较最大绝对误差。<br>**[takeaway]** [调优脚本](https://github.com/tpegolotti/QIGen/blob/c59a3b6b5d9767e61ad78af2a5b98bf52ebeef03/autotune.py#L19-L61)遍历组长与位宽，每个矩阵内只用一种组合。[计时段](https://github.com/tpegolotti/QIGen/blob/c59a3b6b5d9767e61ad78af2a5b98bf52ebeef03/autotune.py#L86-L102)在构造和校验后连续调用 100 次 forward，未计首次构造，不能代替混合位宽的端到端测试。<br>**待核问题** [CGO 定稿](https://doi.org/10.1109/CGO68049.2026.11395231)摘要中均匀量化下 GEMV 最高 1.3×、GEMM 最高 3.4× 的 CPU、形状和基线各是什么？换成非均匀权重后还能保留多少？ |
| 2026 | [Vec-LUT: Vector Table Lookup for Parallel Ultra-Low-Bit LLM Inference on Edge Devices](https://doi.org/10.1145/3745756.3809200) | MobiSys 2026 | **[problem]** 低位 CPU 查表在多 token 并行时会为每个 token 建表并重复读权重。<br>**[gap]** 原有单 token LUT 的数据布局不适合 GEMM 的 token 并行。<br>**[approach]** Vec-LUT 跨 token 组织统一的 vector LUT 与连续布局，并为三值权重设计无损压紧。<br>**[evidence]** 图 10 的 x86、Arm CPU 上，跨模型与提示长度取平均，单线程 prefill 的 I2（2 bpw）对 T-MAC INT_N 为 1.1–2.6×，I1（1.60 bpw）对 bitnet.cpp TL2 为 1.9–2.4×。<br>**[takeaway]** 单条 decode 可能更适合 scalar LUT，切换要计入重排或保留两份布局的代价，三值无损打包也不保证量化模型无损。 [全文](https://arxiv.org/pdf/2512.06443) |

#### Edge integer pipelines and sparse weight execution

<a name="整数和稀疏权重路径分别受什么执行限制"></a>

##### 如何去掉整数 attention 中的浮点转换？

**同题辨析** · Arm 上的 Quant-Only 仍为 softmax 进出浮点域。IntAttention 表 1 中 Qwen3-1.7B 换整数近似后，WikiText 困惑度降低，六项任务均分却从 55.12% 变为 55.02%。应在相同任务质量门槛下核对省下的转换时间与能耗。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [IntAttention: A Fully Integer Attention Pipeline for Efficient Edge Inference](https://proceedings.mlsys.org/paper_files/paper/2026/hash/ea5ffdf7da91256ecd2770f9fd2dade9-Abstract-Conference.html) | MLSys 2026 (formal; [code/Artifact Evaluation](https://github.com/WanliZhong/IntAttention)) | **[problem]** 边缘 INT8 attention 常将 softmax 和中间量搬回浮点，限制节能。<br>**[gap]** 只量化 QK/PV 没去掉 softmax 和量化边界的转换。<br>**[approach]** IntAttention 用 IndexSoftmax 查表与整数域 scale 管理构成完整近似流水。<br>**[evidence]** 表 7 的 RK3588S2 上，attention 对 FP16 快 2.1–3.7×、对 Quant-Only 快 1.6–2.0×，图 8 的每次 attention 能耗为 FP16 的 39.18%。<br>**[takeaway]** 表 1 的 Qwen3-1.7B 上，FP16、Quant-Only、整数流水的困惑度分别为 23.013、32.945、27.751，减少转换仍须检验近似误差。 [全文](https://proceedings.mlsys.org/paper_files/paper/2026/file/ea5ffdf7da91256ecd2770f9fd2dade9-Paper-Conference.pdf) |

##### 少量请求如何高效读取剪枝权重？

**同题辨析** · GeneralSparse 按非零结构选分块，SpInfer 用 bitmap 组织中低稀疏度，SparseDecoding 同时改变校准轨迹和 N:M 布局。先固定掩码和 M 隔离 SpMM，再允许重剪并比较生成质量与整步时间。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2025 | [GeneralSparse: Bridging the Gap in SpMM for Pruned Large Language Model Inference on GPUs](https://www.usenix.org/conference/atc25/presentation/wang-yaoyu) | USENIX ATC 2025 | **[problem]** 剪枝后 LLM 权重的非零数量和位置在块间不均，SpMM 不好平衡。<br>**[gap]** 通用 cuSPARSE 或固定格式忽略 LLM 的非零结构和小 N。<br>**[approach]** GeneralSparse 根据矩阵结构搜索分块和匹配的 GPU 执行映射。<br>**[evidence]** 图 19 在 V100、B=8 的剪枝权重 SpMM 对 cuSPARSE/Flash-LLM 平均为 16.08×/1.28×；独立 FasterTransformer 模型实验固定 64 入、512 出，层间使用 70%/90% 稀疏，不共享同一个算子倍率。<br>**[takeaway]** 这是 [GEMM/SpMM](#gemm--low-bit-kernels-17) 的权重稀疏，不筛选历史 token；引擎中替换的是线性层，应对照同剪枝结构、同精度的 matmul。 [全文](https://www.usenix.org/system/files/atc25-wang-yaoyu.pdf) |
| 2025 | [SpInfer: Leveraging Low-Level Sparsity for Efficient Large Language Model Inference on GPUs](https://doi.org/10.1145/3689031.3717481) | EuroSys 2025 | **[problem]** 中低比例非结构化剪枝还留下较多非零值，小 N 推理时解码和访存可淹没收益。<br>**[gap]** CSR 需要额外索引访存，结构化 sparse Tensor Core 又限制剪枝图式。<br>**[approach]** SpInfer 用 Tensor Core 对齐 bitmap，在 shared memory 解码并异步流水加载。<br>**[evidence]** 图 10 对 40%–70% 剪枝的 LLM 权重做 SpMM，相对 cuBLAS Tensor Core，RTX 4090 平均 1.79×、A6000 平均 1.51×。<br>**[takeaway]** bitmap 编码的是被剪枝的权重，不是运行时 QK mask；与 [低位或稀疏 GEMM](#gemm--low-bit-kernels-17) 对照时固定非零率和矩阵形状。 [全文](https://cse.hkust.edu.hk/~weiwa/papers/eurosys25-fall-spinfer.pdf) |
| 2026 | [SparseDecoding: Decoding-Aware Pruning for Accurate and Efficient LLM Inference](https://arxiv.org/abs/2610.12327) | arXiv 2026 (preprint; Oct 8) | **[problem]** 基于高并行 prefill 校准的稀疏剪枝不贴合小 M decode，长输出也可能掉质量。<br>**[gap]** 2:4 的既有 kernel 在作者 decode shape 反而仅为 dense 的 0.85–0.87×。<br>**[approach]** SparseDecoding 用生成轨迹校准剪枝并为小 M 调优 N:M SpMV。<br>**[evidence]** 表 3 在 GPT-Fast/A100、上下文 512、50 次预热再测 50 次：Llama3.3-70B 的 dense/2:4/16:32 为 21.67/30.17/32.13 tok/s，后两者同留 50% 权重但速率不同。<br>**[takeaway]** 用真实 autoregressive 轨迹检查剪枝，不能用 prefill 稀疏倍率替代。 [全文](https://arxiv.org/pdf/2610.12327) |

##### prefill 动态激活稀疏能否摊平选值与打包？

**同题辨析** · 剪枝权重能预先编码，动态激活则要逐 token 选择。固定通道重排和掩码，先比较稠密带掩码与稀疏执行，再换成未剪枝稠密参考检查全模型质量。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [S-GAP: Saliency-Stratified Group Alignment via Permutations for Efficient LLM Prefill with N:M Activation Sparsity](https://arxiv.org/abs/2612.42805v1) | arXiv 2026 (preprint) | **[problem]** prefill 要让每四个激活只保留两个，原始相邻通道里可能同时挤着多个重要值。<br>**[gap]** 非结构化筛选避开局部冲突，却不能直接交给硬件的 2:4 路径。<br>**[approach]** S-GAP 离线按显著性重排通道及相应权重，输出投影限制在合法的头布局内，在线逐 token 选择、打包并执行稀疏 GEMM。<br>**[evidence]** [表 10](https://arxiv.org/pdf/2612.42805v1#page=7) 的 RTX 4090、BF16 Qwen2.5-7B-Instruct、ARC-E 与 WinoGrande、batch 16–64，计入选择和打包的模型前向为 dense 的 1.42–1.58×，不含离线打包。<br>**[takeaway]** [表 3](https://arxiv.org/pdf/2612.42805v1#page=6) 同模型 WikiText2 PPL 从原始 2:4 的 11.51 改善到 10.22，仍高于稠密的 7.38。布局重排可保留稠密函数，在线删值改变了函数。 |
