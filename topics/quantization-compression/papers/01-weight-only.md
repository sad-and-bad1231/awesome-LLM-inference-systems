# 量化与压缩 · Weight-Only & Rotation

[← 专题入口](../../quantization-compression.md) · [工业实现](../industry.md) · [组织与固定平台](../platform.md) · [研究问题与论文](README.md) · [问题速查](README.md#问题速查) · [下一册](02-activation.md)

<a name="weight-only--rotation-12"></a>

### Weight-Only & Rotation (15)

#### 以低开销校准控制权重误差

同为 PTQ，GPTQ 校正层输出误差，AWQ 找高影响通道，OmniQuant 拟合裁剪与等价变换。

##### 如何用少量校准样本降低权重误差？

**同题辨析** · GPTQ 校正已量化列对其余列的误差，AWQ 调整显著通道尺度，OmniQuant 学裁剪与等价变换。先固定分组、校准样本与打包内核比较 PPL，再仅替换内核看时延。OmniQuant 的 LLaMA weight-only 只用裁剪，不能据此检验等价变换。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2023 | [GPTQ: Accurate Post-Training Quantization for Generative Pre-trained Transformers](https://arxiv.org/abs/2210.17323) | ICLR 2023 | **[problem]** 大模型 FP16 权重无法放进一张卡，batch 1 生成又常由读权重而非算术量决定。<br>**[gap]** 逐元素 RTN 不考虑输出误差的二阶关联，直接采用早期逐权重求解在百亿以上代价太高。<br>**[approach]** GPTQ 用近似 Hessian、Cholesky 和块化更新压缩权重，并在混精度 matvec 中按需解码。<br>**[evidence]** [§5 表 5–6](https://arxiv.org/pdf/2210.17323v2#page=8) 的 OPT-175B 无分组 3-bit、FP16 在 WikiText-2 的 PPL 为 8.68、8.34，B=1 生成 128 token 时分别用 1、5 张 A100-80GB，平均 71、230 ms/token。<br>**[takeaway]** 这是模型装卡与内存带宽的系统收益，卡数不同，也不是原生 INT3 activation 算术。 |
| 2024 | [AWQ: Activation-aware Weight Quantization for On-Device LLM Compression and Acceleration](https://proceedings.mlsys.org/paper_files/paper/2024/hash/42a452cbafa9dd64e9ba4aa95cc1ef21-Abstract-Conference.html) | MLSys 2024 | **[problem]** 端侧 W4 权重量化若损伤高影响力通道，节省显存会以任务质量换取。<br>**[gap]** 把显著权重留 FP16 会形成混合存储格式并妨碍紧凑 kernel，显著性也不能只看权重幅度。<br>**[approach]** AWQ 用 calibration activation 判断关键通道并求等价 scale，TinyChat 用 packed W4 及融合解量化落地。<br>**[evidence]** [图 9a 及正文](https://proceedings.mlsys.org/paper_files/paper/2024/file/42a452cbafa9dd64e9ba4aa95cc1ef21-Paper-Conference.pdf#page=10) 的 RTX 4090、Llama-2-7B、B=1、4 入 200 出，HF FP16 经融合从 52 升到 62 tok/s，TinyChat W4 在融合后基线上再提速 3.1×。<br>**[takeaway]** 跨模型对 HF 的最高 3.9× 包含引擎差异，比较同为 4-bit 的实现可看图 10 的 Jetson Orin。 |
| 2024 | [OmniQuant: Omnidirectionally Calibrated Quantization for Large Language Models](https://openreview.net/forum?id=8Wuvhh0LYW) | ICLR 2024 | **[problem]** W2 或 W4A4 中极值与少数敏感层会让固定 clipping、scale 和 shift 产生的网络误差放大。<br>**[gap]** AWQ/GPTQ 的权重方案不直接校正 activation，固定等价变换也不能按量化误差自适应。<br>**[approach]** OmniQuant 逐 block 冻结模型主权重，拟合 learnable weight clipping 和等价变换，按路径将变换吸收到相邻参数。<br>**[evidence]** [§4.1、表 1](https://proceedings.iclr.cc/paper_files/paper/2024/file/c6483c8a68083af3383f91ee0dc6db95-Paper-Conference.pdf#page=7) 的 W2 方案在单 A100 校准 40 轮，LLaMA-1-7B W2A16 g128 的 WikiText-2 PPL 为 9.72，对 GPTQ 的 44.01；FP16 为 5.68。<br>**[takeaway]** 校准收益与部署算子分开看；此处 LLaMA 只学 clipping，OPT 的 weight-only 才同时学两种变换（表 A3）。 |

#### 低平均位宽下保住长尾与可执行性

码本、混合分数位宽、固定稀疏残差和按输入动态补偿，花的是不同的元数据、显存与传输预算。

##### 极低平均位宽下如何保护异常权重？

**同题辨析** · AQLM 叠加向量码本，DuetQ 联合优化标量码本与索引，Q-Palette 考虑层融合。另存异常权重时还要均衡稀疏行。SqueezeLLM 表 C.1 在 A6000 上固定 0.45% 残差，改为每线程处理 10 个非零值，LLaMA-7B 才从慢于 FP16 转为更快。等字节对照须计入索引和负载偏斜。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2024 | [Extreme Compression of Large Language Models via Additive Quantization](https://proceedings.mlr.press/v235/egiazarian24a.html) | ICML 2024 | **[problem]** 压到接近 2 bit/权重时，独立量化标量很难同时保住大小、方向和输出质量。<br>**[gap]** 小码本只表示少数格点，普通 GPTQ/SpQR 在此极低位宽区质量明显退化。<br>**[approach]** AQLM 把权重组重构为多码本向量之和，用 beam search 更新离散索引、交替优化码本，并校准 transformer block 输出。<br>**[evidence]** [ICML 表 1、4](https://raw.githubusercontent.com/mlresearch/v235/main/assets/egiazarian24a/egiazarian24a.pdf#page=7)：Llama 2-7B、2.02 bits/param 的 WikiText-2 PPL，AQLM 对 QuIP# 是 6.59 对 8.22；两者均经端到端微调后变成 6.14 对 6.19，FP16 为 5.12。<br>**[takeaway]** 表 4 的五任务均分反而是 58.27 对 58.48，须对齐微调与任务指标，再另外计码本查表和合成时间。 |
| 2024 | [SqueezeLLM: Dense-and-Sparse Quantization](https://proceedings.mlr.press/v235/kim24f.html) | ICML 2024 | **[problem]** batch 1 的生成需要大量读取权重，少比特能省带宽，但共享均匀格点难覆盖长尾敏感值。<br>**[gap]** 均匀分组或 activation-order 置换可能同时牺牲低位宽质量和访存合并效率。<br>**[approach]** SqueezeLLM 用基于敏感度的非均匀密集查表，外加稀疏 FP16 路径处理少量极值和敏感权重。<br>**[evidence]** [ICML 表 3、C.1](https://raw.githubusercontent.com/mlresearch/v235/main/assets/kim24f/kim24f.pdf#page=14)：A6000/LLaMA-7B 生成 128 token，3.24-bit、0.45% FP16 残差的 balanced sparse kernel 用 1.7 s，标准稀疏核同样保留 0.45% 却需 3.9 s，比 FP16 的 3.2 s 更慢。<br>**[takeaway]** 同一附录的纯稠密版本只用 1.5 s，加入残差后是否仍快取决于稀疏行的负载均衡。 |
| 2025 | [Q-Palette: Fractional-Bit Quantizers Toward Optimal Bit Allocation for Efficient LLM Deployment](https://openreview.net/forum?id=l4F50jpiVH) | NeurIPS 2025 | **[problem]** 给定严格显存或时延预算时，只允许整数 N bits 或统一量化配方会错过更好的质量点。<br>**[gap]** 混合整数精度也不保证 layer fusion 后更快，因为不同编码与查表并行性不同。<br>**[approach]** Q-Palette 组成分数 bit 的标量/向量/格点量化器族，把选择量化器与 layer fusion 放进同一个资源约束优化。<br>**[evidence]** [表 4](https://proceedings.neurips.cc/paper_files/paper/2025/file/10df8641edc837ca49360d5fb1d182f0-Paper-Conference.pdf#page=9) 的 RTX 4090、Llama 2-7B、2 bit，MSQ-Mem 对 QTIP 的 WikiText-2 PPL 为 6.47 对 6.84，B=1 吞吐 272 对 209 tok/s，B=8 为 1684 对 386 tok/s。<br>**[takeaway]** QTIP 只支持单批单样本，B=8 由重复调用模拟；图 4 的免校准比较另用 Llama 3.1-8B。 |
| 2026 | [DuetQ: Jointly Optimizing Codebooks and Assignments for Low-Bit Post-Training Quantization](https://arxiv.org/abs/2612.41241v1) | arXiv 2026 (v1 preprint) | **[problem]** 每个输出通道只留四个重建值时，码本选得好也可能因权重分配错误而放大层输出误差。<br>**[gap]** 先定格点再逐值舍入会限制可选分配，非均匀码本也需要同预算对照。<br>**[approach]** DuetQ 用 ADMM 分开层输出重建与量化投影，非均匀分支用一维聚类的动态规划联合更新码本和索引。<br>**[evidence]** [表 1](https://arxiv.org/pdf/2612.41241v1#page=6) 的 Mistral-7B-v0.3 W2A16 按通道打包均为 2.136 GiB，DuetQ-N 对 GuidedQuant + LNQ 的 WikiText-2 PPL 为 8.615 对 9.447，六任务均分 65.20% 对 62.56%。<br>**[takeaway]** FP16 的 PPL 为 5.352，容量按每通道另计 8 B 码本估算，作者把 CUDA 内核列为后续工作。 |

##### 权重残差要从哪里取、何时取？

**同题辨析** · DecDEC 按激活取通道，AquaPIC 预取下一块的低秩补偿，QUESO 按本轮 token 数限制 SSD 读取。按 AquaPIC 表 3 的 RTX 4060、QuIP#、rank 64 三档 TPOT 相减，常驻补偿比不补多 1.32 ms，再改为主存预取多 0.92 ms。即使传输完全隐藏，补算仍在，需按相同质量比较。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2025 | [DecDEC: A Systems Approach to Advancing Low-Bit LLM Quantization](https://www.usenix.org/conference/osdi25/presentation/park-yeonhong) | OSDI 2025 | **[problem]** 端侧 GPU 只能常驻低位宽模型时，质量损失常由少量随 token 变化的通道误差主导。<br>**[gap]** 静态保留离群值无法按输入改变补偿对象，把全部残差留 GPU 又浪费显存。<br>**[approach]** DecDEC 把压缩残差留 CPU，按当前激活选择需要恢复的通道，流水融合选择、PCIe 传输及残差计算。<br>**[evidence]** [§5.3 图 17、表 3](https://www.usenix.org/system/files/osdi25-park-yeonhong.pdf#page=13) 的 RTX 4090、AWQ 3-bit Llama-3-8B-Instruct 生成 1024 token，2.5% 延时预算对应相对不补偿的同一基座实际 TPOT +1.3%，质量另取 PPL 曲线。<br>**[takeaway]** 这是小开销换质量，不是比同一 3-bit base 更快；预算与剩余带宽、基线 GEMV 都耦合。 |
| 2026 | [AquaPIC: Boosting On-Device LLM Quantization via Prefetching Input-Wise Compensation](https://arxiv.org/abs/2612.36316v1) | arXiv 2026 (v1 preprint) | **[problem]** 本地 2-bit 解码的误差随输入变化，给所有输入共用一个低秩补偿器会损失精度。<br>**[gap]** 分簇补偿需要更多参数，等下一块收到输入后才从主存或 SSD 取回又会阻塞解码。<br>**[approach]** AquaPIC 按输出误差聚类，用当前块的残差预测下一块分区，提前取回对应的低位低秩补偿器。<br>**[evidence]** [表 2–3](https://arxiv.org/pdf/2612.36316v1#page=8) 的 Llama-3.1-8B-Instruct、2-bit QuIP# 加 rank 64 修正后 WikiText-2 PPL 从 13.45 降到 10.29，RTX 4060 解码 4096 token 时无补偿、常驻单组、主存预取分别为 40.11、41.43、42.35 ms/token。<br>**[takeaway]** 表 3 的 2.22% 开销相对常驻补偿，整套方案相对无补偿约多 5.6%，迁到统一内存还要单测 SSD。 |
| 2026 | [QUESO: Storage-Assisted Quantization Error Compensation for On-Device LLM Inference](https://arxiv.org/abs/2612.44512v1) | arXiv 2026 (v1 preprint) | **[problem]** 统一内存的端侧设备要给多 token 前向补回权重误差，却没有多余 DRAM 常驻残差。<br>**[gap]** DecDEC 依赖独显到主存的独立通路，验证树或扩散块又会改变一次前向可掩盖的 I/O。<br>**[approach]** QUESO 按单次处理的 token 数测算存储与 GEMM 带宽余量，逐层分配残差位宽，从 SSD 流水预取。<br>**[evidence]** [表 I](https://arxiv.org/pdf/2612.44512v1#page=5) 在 Jetson Orin NX 25 W、Llama-3.1-8B-Instruct、EAGLE-3、SpinQuant 3-bit 下，补偿使 GSM8K 从 58.2% 升至 72.5%，吞吐从 7.48 变为 7.46 tok/s。<br>**[takeaway]** 表 II 的 Fast-dLLM v2 是另一种执行路径，比较吞吐要同时看每轮提交数，表 I 的 Qwen3-8B 4-bit 在 GSM8K 还掉了 1 个百分点。 |

#### 换坐标或拆子空间，再量化 W/A/KV

这里保留旋转与分解的交叉读法；其中有同时量化激活/KV 的论文，不是全部 weight-only。重点对照在线变换、scale 布局和是否有真实低比特 kernel。

##### 怎样旋转或分解通道来控制联合误差？

**同题辨析** · QuaRot 把能折叠的旋转写回权重，SpinQuant 学习旋转，GyRot 将旋转与分组对齐，MR-GPTQ 适配微缩放网格，TwinQuant 另走低秩分支。固定 W/A/KV、分组与模型，分别计一次性变换、在线变换和分支合并，再看整步时延。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2024 | [QuaRot: Outlier-Free 4-Bit Inference in Rotated LLMs](https://proceedings.neurips.cc/paper_files/paper/2024/hash/b5b939436789f76f08b9d0da5e81af7c-Abstract-Conference.html) | NeurIPS 2024 | **[problem]** 直接对 residual、attention 和 KV 取统一低比特网格时，离群值会把多数正常值挤进粗格点。<br>**[gap]** 仅缩放权重不能消掉 activation/KV 离群，保留一批高精度离群通道又破坏规整 W4A4。<br>**[approach]** QuaRot 将等价 Hadamard 旋转融入线性权重，在必要位置做在线变换，并以 CUTLASS/FlashInfer 处理 W/A/KV。<br>**[evidence]** [§5.2 图 4](https://proceedings.neurips.cc/paper_files/paper/2024/file/b5b939436789f76f08b9d0da5e81af7c-Paper-Conference.pdf#page=8) 的 RTX 3090、2048 输入、B=1/4/16/64 单 transformer block，Llama2-7B Prefill 为 1.97–2.16×，70B block 最高 3.33× 对 FP16。<br>**[takeaway]** 单 block 与整模型速度不同，decode 的峰值显存收益也不是输出速率；残差和规范化并非全 INT4。 |
| 2025 | [SpinQuant: LLM Quantization with Learned Rotations](https://proceedings.iclr.cc/paper_files/paper/2025/hash/e5b1c0d4866f72393c522c8a00eed4eb-Abstract-Conference.html) | ICLR 2025 | **[problem]** 同样是正交变换，不同旋转把 activation 尾部分散到不同通道，导致 W4A4KV4 质量方差很大。<br>**[gap]** 随机 Hadamard 不针对模型的量化损失选底，更多在线变换还增加推理成本。<br>**[approach]** SpinQuant 冻结主权重，以 Cayley 优化学习等价正交旋转，可折入权重的折入，其余按精度配置使用在线 Hadamard。<br>**[evidence]** [ICLR 表 1](https://proceedings.iclr.cc/paper_files/paper/2025/file/e5b1c0d4866f72393c522c8a00eed4eb-Paper-Conference.pdf#page=7) 的 Llama2-7B/13B/70B W4A4KV4 版本，八项 zero-shot 平均分距各自 FP 对照 2.9/1.4/1.7 个百分点。<br>**[takeaway]** 等价性只在量化前；[表 6](https://proceedings.iclr.cc/paper_files/paper/2025/file/e5b1c0d4866f72393c522c8a00eed4eb-Paper-Conference.pdf#page=10) 另测 M1 Pro CPU、Llama-3-8B W4A8，加入在线 Hadamard 后从 58.88 增至 63.90 ms/token，不可套到 W4A4。 |
| 2026 | [Bridging the Gap Between Promise and Performance for Microscaling FP4 Quantization](https://proceedings.iclr.cc/paper_files/paper/2026/hash/b87bb4f6346d727b265088235e5bc389-Abstract-Conference.html) | ICLR 2026 | **[problem]** MXFP4 和 NVFP4 的 group-scale 精度不同，已有旋转在小组和固定 scale 格式里未必压得住误差。<br>**[gap]** 常规 Hadamard/动态 activation-order 可能在微缩放格式下增大误差或引入运行时列重排。<br>**[approach]** MR-GPTQ 用分组微旋转和重设计 GPTQ 来适配量化网格，QuTLASS 将激活在线变换与低比特 kernel 配合。<br>**[evidence]** [ICLR 图 6](https://proceedings.iclr.cc/paper_files/paper/2026/file/b87bb4f6346d727b265088235e5bc389-Paper-Conference.pdf#page=10) 的单 B200、vLLM、Llama 3.3-70B、32 入 128 出中，MXFP4 对 BF16 在扫 batch 的端到端峰值 2.2×。<br>**[takeaway]** 附录 F 指出小 batch 相对 BF16/FP8 改善很少，RTX 5090 上其他模型与引擎的结果另算。 |
| 2026 | [GyRot: Leveraging Hidden Synergy between Rotation and Fine-grained Group Quantization for Low-bit LLM Inference](https://2026.hpca-conf.org/details/hpca-2026-main-conference/38/GyRot-Leveraging-Hidden-Synergy-between-Rotation-and-Fine-grained-Group-Quantization) | HPCA 2026 | **[problem]** 细分组同时跑旋转与 W4A4 时，旋转范围、量化组和 scale/zero-point 的算术不匹配，会增加误差或频繁转浮点。<br>**[gap]** 通用全局旋转忽略组局部范围，常见 GPU 路径仍把反量化和累加交给浮点辅助核。<br>**[approach]** GyRot 以 CoRFiG/HAP 对齐旋转和细粒度组分布，重写非对称反量化以支持整数 scale/zero-point。<br>**[evidence]** [§VI 表 II](https://arxiv.org/pdf/2607.27694v1#page=10) 的 LLaMA-3-8B 六项 zero-shot，GyRot-INT W4A4KV4 得 72.98%，同位宽 SpinQuant 为 69.90%、QuaRot 为 66.96%、FP 为 74.19%。<br>**[takeaway]** 模型质量结果和 28 nm RTL 综合/模拟是两类证据，不能把 PPA 写成商用 GPU 实测速度。 |
| 2026 | [TwinQuant: Learnable Subspace Decomposition for 4-Bit LLM Quantization](https://proceedings.mlr.press/v306/wang26el.html) | ICML 2026 | **[problem]** W4A4 中低秩部分与残差的误差会相互影响，分开调校或分开执行都可能拖慢实际推理。<br>**[gap]** 固定 SVD 拆解没有按量化网格联合优化两个部分，两条路径的中间结果还可能写回显存。<br>**[approach]** TwinQuant 学习量化友好的子空间，结合低秩和残差双路径，在共享内存中重新量化中间值并共用 epilogue。<br>**[evidence]** [ICML Fig. 5](https://raw.githubusercontent.com/mlresearch/v306/main/assets/wang26el/wang26el.pdf#page=8) 的 LLaMA3-8B、1024 入/256 出，相对 TensorRT-LLM FP16 在 RTX4090 最高 1.8×、L20 最高 1.73×，相对 SVDQuant（rank=128）最高 1.07×。<br>**[takeaway]** 收益包含学习分解及融合新 kernel，不是同精度替换；只验证所测 dense 模型和两类 GPU。 |
