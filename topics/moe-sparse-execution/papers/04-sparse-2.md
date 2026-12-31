# MoE 与稀疏执行 · Sparse Attention & Conditional Compute · 2/2

[← 专题入口](../../moe-sparse-execution.md) · [工业实现](../industry.md) · [组织与固定平台](../platform.md) · [研究问题与论文](README.md) · [问题速查](README.md#问题速查) · [上一册](04-sparse-1.md)

#### Compress expert weights before inference

PuzzleMoE 合并权重并让内核直接读取打包后的表示；它不是同一 checkpoint 上逐 token 少选若干通道。对照[量化与压缩](../../quantization-compression.md)核对权重误差和解包成本。

##### 专家权重如何在推理前压缩？

**同题辨析** · PuzzleMoE 合并权重，[ULMoE](../../quantization-compression/papers/03-mixed-precision.md#任意位宽如何转成硬件能执行的乘法) 改专家尺度编码。[PuzzleMoE 表 10](https://raw.githubusercontent.com/mlresearch/v306/main/assets/zhao26ay/zhao26ay.pdf#page=18) 在 Mixtral-8×7B、50% 稀疏度下，每组合并的专家从 2 个增至 3 个，Wiki 困惑度从 4.36 升至 5.22。计入掩码和指数编码，固定实际驻留字节，再按专家热度查质量与解码耗时。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [PuzzleMoE: Efficient Compression of Large Mixture-of-Experts Models via Fine-Grained Expert Merging and Bit-packed Inference](https://proceedings.mlr.press/v306/zhao26ay.html) | ICML 2026 | **[problem]** MoE 权重占用和读带宽过大，而按整专家合并可能损失过多专长。<br>**[gap]** 细粒度合并比整专家合并更灵活，但若合并掩码和解包代价大就无法转化为 Decode 吞吐。<br>**[approach]** 双掩码共享冗余权重、保留特化元素，用指数字段重编码及专门 decode GEMM 直接消费 bit-packed 权重。<br>**[evidence]** [图 6、10 与附录 A.2](https://arxiv.org/html/2511.04805) 的 8×RTX5090、Mixtral-8×7B、50% 压缩，四组定长输入输出对照中，端到端吞吐相对未压缩模型最高 1.80×，输入和批量增大后收益收窄。<br>**[takeaway]** [Table 3、Fig. 6、附录 A.2](https://raw.githubusercontent.com/mlresearch/v306/main/assets/zhao26ay/zhao26ay.pdf) 中 Mixtral 50% 压缩的 1.80× 峰值来自短 prompt（16 入/128 出）；Qwen3-MoE 的另一组 25% 压缩的 AIME25 分数为 61.5，未压缩模型为 72.9，不能给前一配置充作质量证据。 |

<a id="skip-whole-layers-or-prune-input-tokens-before-upper-layers"></a>

#### Skip layers while maintaining serving state

##### 跳过层以后如何维护服务状态？

**同题辨析** · [vSkipper 算法 1](https://arxiv.org/html/2609.37062#S3.SS1) 的 Project-Only 行不读本层历史，仍写自己的 K/V 供后续 token 使用，并用轻量投影替代 MLP。与下节 TokenGate 不同，省掉一次读并不释放一个缓存位置。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [vSkipper: Translating Dynamic Layer Skipping into LLM Serving Gains](https://arxiv.org/abs/2609.37062) | arXiv 2026-09 (preprint) | **[problem]** token 按层跳过减少 FLOPs，却会把连续批打散，令小 GEMM 和动态 CUDA Graph 开销抵消收益。<br>**[gap]** 原始 FlexiDepth 没给 serving runtime 稳定的形状，轻载时即使跳层也可能仍要流过同样的权重。<br>**[approach]** [vSkipper](https://github.com/AKafakA/sglang-vskipper/tree/f4cd2e61bda47c3b47abe2ade5fae1b979a82910) 用 token 分组、固定形状图和保留 KV 的 projection-only 路径接入 SGLang，按可节约的工作量决定是否启用。<br>**[evidence]** [表 2、4](https://arxiv.org/html/2609.37062#S4.T2) 在单 A100 80GB 上跑 Llama-3-8B，GSM8K 泊松到达率 12.35 req/s（0.95×Q*），用 `ignore_eos` 逐请求固定输出长度。六组配对对比上游 SGLang，平均 E2E 低 36.8%，整批完工时间仅短 1.4%；CoQA 的饱和吞吐无明确改善。<br>**[takeaway]** [附录 G 表 11](https://arxiv.org/html/2609.37062#A7.T11) 同负载改为自然停止，基座 + SGLang 换成 FlexiDepth + vSkipper 后，平均输出 116→330 token，平均 E2E 22.4→38.2 s；这是单次整栈对照，不能归因于运行时退化。 |

#### Prune tokens before the upper layers

##### 哪些 token 不再需要进入高层？

**同题辨析** · [TokenGate 实验](https://arxiv.org/html/2610.26754#A3) 关闭了事后裁剪低层 KV 的选项，只有门控之后的层缩短序列；SieveServe 在 ViT 之后、LLM prefill 之前裁剪，各 LLM 层共享同一长度。比较缓存占用要逐层数 KV 项，不能直接比删减率。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [TokenGate: Adapting LLMs for Fast and Memory-Efficient Prefill with Learned Token Pruning](https://arxiv.org/abs/2610.26754) | arXiv 2026 (preprint) | **[problem]** 长上下文中部分输入 token 在高层继续消耗 Attention、FFN 和 KV，即使对任务贡献有限。<br>**[gap]** 推理时用固定阈值或训练无关的重要性筛选，可能在不同任务和模型中误删关键输入。<br>**[approach]** 训练带 LoRA 的中间层门控，并用 token-gated attention 让重要性得到梯度；推理在上层停止被删 token 的计算和 KV 建立。<br>**[evidence]** [附录 D.3 表 3](https://arxiv.org/html/2610.26754#A4.SS3) 中，单 A100、B=1、Qwen3-1.7B 在 16K NIAH 上较任务微调的全上下文对照 TTFT 加速 11.3×，峰值 prefill 显存为对照的 1/3.42。32K–128K 是同任务长度外推。<br>**[takeaway]** 这是训练过的剪枝，不是给已有 checkpoint 换内核；单请求 NIAH 不能证明在线批处理或复杂长文同样受益。 |
| 2026 | [SieveServe: Adaptive Visual Token Pruning for Reliable and Efficient Multimodal LLM Inference](https://aclanthology.org/2026.emnlp-main.648/) | EMNLP 2026 Main (ACL Anthology, October) | **[problem]** 高分辨率视觉请求抬高 ViT/Prefill 成本并堵塞在线队列。<br>**[gap]** LLM 中途删 token 会让层间 block table 不一致，只在 Decode 删 KV 又不减 Prefill。<br>**[approach]** 综合 query 难度与图像信息密度控制裁剪；[图 8](https://aclanthology.org/2026.emnlp-main.648.pdf#page=8) 中，消除固定 HoloV 在 WildVision 2 QPS 下 62 次 OOM 回退的是 4K 上限，DIG 另管误删风险。<br>**[evidence]** [§4.3 图 6](https://aclanthology.org/2026.emnlp-main.648.pdf#page=6) 以基线 TTFT 的 1.0× 为 SLO，4×A100、DP4，泊松到达率扫 2–32 QPS，WildVision / ShareGPT-4o 的最大可持续吞吐为原 vLLM 的 2.7× / 2.2×；[表 2](https://aclanthology.org/2026.emnlp-main.648.pdf#page=5) 在单 A100 另验 Qwen2.5-VL-7B 与 InternVL3-8B，八项任务的准确率保留 ≥95%。<br>**[takeaway]** [图 7](https://aclanthology.org/2026.emnlp-main.648.pdf#page=8) 中 WildVision 从 6 升至 16 QPS，E2E 加速从 1.3× 增至 4.6×，含排队缓解，不是单请求 kernel 收益。 |

*Full-text pending entries are not used to support comparative speed claims.*
