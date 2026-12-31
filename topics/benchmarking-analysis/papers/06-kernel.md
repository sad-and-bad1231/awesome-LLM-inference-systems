# 评测与系统分析 · Kernel Benchmarks

[← 专题入口](../../benchmarking-analysis.md) · [工业实现](../industry.md) · [组织与固定平台](../platform.md) · [研究问题与论文](README.md) · [问题速查](README.md#问题速查) · [上一册](05-correctness.md)

<a name="kernel-benchmarks-10"></a>

### Kernel Benchmarks (11)

先验证 shape、dtype、数值分布和正确性，再按明确的编译与计时边界比较软件基线或硬件下界。

#### 什么算一次真实的算子加速

##### 通过正确性后还有多少内核真正快于强基线？

**同题辨析** · [KernelBench-Verified 表 6](https://arxiv.org/pdf/2607.16241#page=21) 将容差从 10⁻³ 收紧到 10⁻⁴，GPT-5.5 的 Level 1 通过率从 99% 降至 83%，通过题加速比的几何平均却从 0.90 升到 1.25，部分归约题被筛掉。对照 FlashInfer-Bench，先比共同通过的形状，再让失败项回退，按实际调用耗时加权并重测整模。对共同通过的形状，再按 [Lightspeed 的同核对照](../../kernels-compilers/papers/06-automation-1.md#如何把设备瓶颈与测量环境分离)检查计时器会不会把相同实现判出胜负。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [SOL-ExecBench: Speed-of-Light Benchmarking for Real-World GPU Kernels Against Hardware Limits](https://arxiv.org/abs/2603.19173) | [NeurIPS 2026（Evaluations & Datasets Track）](https://neurips.cc/virtual/2026/poster/139395) | **[problem]** 生成 CUDA kernel 只要击败过时软件 baseline 就会得高分，即使离实际设备限速很远。<br>**[gap]** 用 PyTorch eager 全部当参照既不稳，也不区分算术、带宽和数据布局障碍。<br>**[approach]** 从真实模型子图建立工作量与硬件上下界、逐形状报告 SOL 分数并验证数值。<br>**[evidence]** [全文](https://arxiv.org/pdf/2603.19173) §6 在 B200 上测 235 个题目，含前向与反向任务，优化基线的题间 SOL Score 中位数为 0.732；该评分把匹配 scoring baseline 定为 0.5，达到解析硬件下界定为 1。<br>**[takeaway]** 0.732 不是达到 73.2% 峰值 FLOPS：内核可能受带宽限制，硬件下界也不是现有实现的实测时间；比较需固定题目形状分布和设备。 |
| 2025 | [KernelBench: Can LLMs Write Efficient GPU Kernels?](https://proceedings.mlr.press/v267/ouyang25a.html) | ICML 2025 | **[problem]** 生成出的 GPU kernel 可能不编译、不正确或比语义等价的库函数更慢，三者不能合成一个正确率。<br>**[gap]** 只检查输出或只统计跑得过的样本会夸大代码生成的可用性。<br>**[approach]** 按单算子、多算子融合和模型子图等难度分层，以 fast@p 同时计正确性与速度并测 feedback。<br>**[evidence]** [全文](https://raw.githubusercontent.com/mlresearch/v267/main/assets/ouyang25a/ouyang25a.pdf) ICML Table 1：L40S 上 DeepSeek-R1 单次生成，Level 1/2/3 的 fast₁ 相对 PyTorch Eager 为 12/36/2%，换成默认 torch.compile 却是 38/37/2%。<br>**[takeaway]** fast₁ 要求正确且跑得比具名基线快；简单算子上编译后的运行开销可能使它成为更容易击败的基线，不能只报过线题数。 |
| 2026 | [FlashInfer-Bench: Building the Virtuous Cycle for AI-driven LLM Systems](https://proceedings.mlsys.org/paper_files/paper/2026/hash/37e44c4b5321605735be9761f9b758fc-Abstract-Conference.html) | MLSys 2026 | **[problem]** 生产推理 kernel 需要应付 ragged、paged KV 和专家路由，成功优化 GEMM 不能保证其它路径可靠。<br>**[gap]** 只以简单 eager baseline 或 toy shapes 打榜无法看出成熟 FlashInfer backend 的差距。<br>**[approach]** 从真实推理 workload 收集 operator shape/schema，统一验证和派发，分 operator 做同条件 A/B。<br>**[evidence]** [全文](https://proceedings.mlsys.org/paper_files/paper/2026/file/37e44c4b5321605735be9761f9b758fc-Paper-Conference.pdf) MLSys Table 2：B200 上按反馈循环选最佳提交，GPT-o3 在 GQA paged prefill 上相对 FlashInfer 的峰值/平均分别为 6.1×/2.4×，同一生成方换成 GQA ragged 就是 0.53×/0.38×。<br>**[takeaway]** 页式和变长布局改变结果方向。峰值是单一输入，平均对应测试输入集。论文版没有测多卡通信与接入后的服务 goodput。 |
| 2026 | [Are LLM-Generated GPU Kernels Production-Ready? A Trace-Driven Benchmark and Optimization Agent (Atrex-Bench)](https://arxiv.org/abs/2607.14541) | arXiv 2026 (preprint) | **[problem]** 生产 trace 的稀有 shape、语义和 dtype 容易使 toy kernel benchmark 的高分失效。<br>**[gap]** 对 torch.compile 加速并不自动优于已投产实现，能运行也可能是框架 fallback 而非目标 DSL。<br>**[approach]** 从实际 kernel 轨迹提取 operation/shape，区分编译、正确、DSL adoption 和相对两个 baseline 的速度。<br>**[evidence]** [全文](https://arxiv.org/pdf/2607.14541) Table 4：在 未公开具体型号的 XPU-A 上测 30 个算子的 440 个单元，先在算子内汇总 shape，再按算子等权。GPT-5.5 用 Codex 生成 FlyDSL，编译率 100%、正确率 91.1%，相对 torch.compile 的中位速度比为 3.06×，相对部署中的生产 kernel 却只有 0.85×。<br>**[takeaway]** 71.6% 是设备执行时间花在 FlyDSL 的比例，不是通过率；判断是否值得替换，应看现网算子基线和算子真实耗时权重，而非数赢过几个题目。 |
| 2026 | [KernelBench-Verified: Do LLM-Generated Kernels Actually Beat PyTorch?](https://arxiv.org/abs/2607.16241) | arXiv 2026 | **[problem]** 给生成的 GPU kernel 换一套正确性测试，为什么平均加速比也会变？<br>**[gap]** 单一输入分布可能放过错误实现，只对通过题求均值又会隐藏被筛掉的慢题。<br>**[approach]** 以 TF32 PyTorch 计时，四种分布验正确性，每题取五次中最快的正确解；[评分脚本](https://github.com/facebookresearch/kernel_bench_verified/blob/3fdf6fec7372a4d0cb682635f00e7bdcbc55d50e/scripts/generate_leaderboard.py#L356-L362)从 250 题剔除 Level 2 恒零题 23、80、83。<br>**[evidence]** H200 上 GPT-5.5 按[表 1](https://arxiv.org/pdf/2607.16241#page=6)三级重算，正确 243/247（98.4%），快题 131/247（53.0%），[表 3](https://arxiv.org/pdf/2607.16241#page=13)正确题几何平均仅 0.88×。<br>**[takeaway]** [表 6](https://arxiv.org/pdf/2607.16241#page=21)把 Level 1 容差从 10⁻³ 收紧到 10⁻⁴，正确题从 99 降至 83，均值反从 0.90× 升到 1.25×；先在两次都通过的题上配对，别把样本变化当成加速。 |
| 2026 | [How Much of a Real Workload Can LLM-Generated GPU Kernels Actually Reach?](https://arxiv.org/abs/2609.21058v1) | arXiv 2026 (preprint) | **[problem]** 即使生成的单算子更快，部署模型有多少执行时间真能由这些算子缩短？<br>**[gap]** 按题平均给每个算子相同权重，忽略了已由 cuBLAS 和 FlashAttention 覆盖的大头。<br>**[approach]** 对 KernelBench L1 的 Triton 解单独复核数值与耗时，再把实际 CUDA 剖面按 kernel 名称划分为已优化、可替换和其他类别。<br>**[evidence]** [作者稿 v1 §§2–4、6，表 3](https://arxiv.org/pdf/2609.21058v1#page=5) 在两张 A100 80GB、BF16 环境中，从 60 题剔除 4 道正确性判据失效的题。GPT-5.6 的 22/56 道独立复测快过 eager、Inductor 及预录 Inductor 计时中最快者，1.235× 是这 22 道的中位数。<br>**[takeaway]** 另测推理剖面，DeepSeek-R1-Distill-Llama-70B 与 Qwen2.5-Coder-14B 按名称归为可替换的时间仅占 8.9% 和 16.8%。1.32% 与 2.49% 是按胜率和加速比外推的节省，未验证实际派发。 |

#### 从新 ISA、DSL 与端侧前提验证泛化

##### 新 ISA、DSL 和端侧后端如何检验泛化？

**同题辨析** · KernelCraft 结合实机和仿真，TritonGym 改生成预算，EdgeKernelBench 跨后端。[AscendKernelGen 表 2](https://aclanthology.org/2026.findings-acl.1533.pdf#page=8) 的 Qwen3-32B 经 SFT 和 RL 后，Level 3 的编译通过率为 61.12%，执行通过率仅 1.67%（十次尝试内通过）。固定尝试次数，分开统计编译失败、数值失败和慢于厂商核的形状。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [KernelCraft: Benchmarking for Agentic Close-to-Metal Kernel Generation on Emerging Hardware](https://proceedings.mlr.press/v306/nie26c.html) | ICML 2026 | **[problem]** 新 ISA/加速器的内存与执行指令不像 CUDA，Agent 容易在组合 kernel 与工具链处卡住。<br>**[gap]** 只给熟悉 GPU 的高层 API 测试，无法知道 Agent 是否学会真实硬件约束。<br>**[approach]** 在 PLENA、AMD NPU、Coral NPU 及 CPU 上给 ISA/工具接口和分级变体，限预算验证可执行输出。<br>**[evidence]** [全文](https://raw.githubusercontent.com/mlresearch/v306/main/assets/nie26c/nie26c.pdf) ICML 表 5 与附录 C.1，GPT-5.2 在 PLENA 事务级模拟器、AMD Strix NPU 实机和 Coral NPU RTL 仿真中分别通过 56/100、19/110、35/75 个变体；同一 Softmax 题的五个变体分别过 5、0、4 个。<br>**[takeaway]** 各 ISA/工具链支持的题目不同，分母并不相等；应在共有算子与形状上比较，不能从总通过率推断哪块硬件算得更快。 |
| 2026 | [TritonGym: A Benchmark for Agentic LLM Workflows in Triton GPU Code Generation](https://proceedings.mlr.press/v306/guan26d.html) | ICML 2026 | **[problem]** Triton agent 的比较容易混入不同的工具、验证脚本和反馈预算。<br>**[gap]** one-shot 代码生成并不测接收正确性、profiling 后如何迭代；PyTorch 与专家 Triton 参照也需分开。<br>**[approach]** 提供同一组函数调用和任务规范，按标准集、OOD、DSL 扩展报告编译/正确性与相对 oracle 的时延。<br>**[evidence]** [全文](https://raw.githubusercontent.com/mlresearch/v306/main/assets/guan26d/guan26d.pdf) ICML Table 1：H100 上跨任务 one-shot 的平均 Pass@1/Perf@1 为 32.8%/0.292，AlphaEvolve 流程为 42.3%/0.346；后者在交付候选前已用多轮搜索反馈。<br>**[takeaway]** Perf@K 取 K 个候选中最快正确解的「参考时长/候选时长」，全错记零；总均值不等于成功子集的平均速度，比较生成策略还要同时报搜索预算。 |
| 2026 | [AscendKernelGen: LLM-Driven Kernel Generation for NPUs](https://aclanthology.org/2026.findings-acl.1533/) | ACL Findings 2026 (NOT ACL Main) | **[problem]** 低层 Ascend kernel 不仅要编译，还要正确处理 tiling、存储与动态 shape 后才有速度。<br>**[gap]** 用通用代码模型或只给编译反馈不够保证数值正确，也可能看不见复杂算子的吞吐。<br>**[approach]** NPUKernelBench 分难度和静/动态 shape；SFT/RL 组合把正确与工程反馈纳入生成评估。<br>**[evidence]** [全文](https://aclanthology.org/2026.findings-acl.1533.pdf) Findings Table 2：在 Qwen3-32B 经 SFT+RL、相同 pass@10 预算下，Level 2 的编译/执行通过率为 95.49%/64.28%，Level 3 则为 61.12%/1.67%。<br>**[takeaway]** Level 2 对厂商基线报 1.86×，但 Level 3 对应栏为 0.00×；高编译率尚未跨过执行门槛，不是复杂 Ascend 算子已普遍超过库实现。 |
| 2026 | [EdgeKernelBench: Unified LLM-Driven Kernel Generation for Edge Backends](https://arxiv.org/abs/2610.24648) | [ICLR 2027 · Accept](https://openreview.net/forum?id=ANZI83pUJW&noteId=aiqMeSQa1h) · [benchmark/source](https://github.com/pillor9/EdgeKernelBench) · Oct 17 稿 | **[problem]** 边缘 CPU、CUDA、OpenCL 设备的编译和并行约束不同，高层语义相同不表示后端都能生成有效 kernel。<br>**[gap]** 只与一个 untuned reference 比，会把 TVM 搜索能力或者设备差异错归 Agent。<br>**[approach]** 用相同语义任务跨三个 backend，固定一轮生成并对 tuned TVM、MNN、TensorRT 分别报表。<br>**[evidence]** [全文](https://arxiv.org/pdf/2610.24648) Table 1 用 Jetson AGX Orin 跑 CUDA、Mali-G610 跑 OpenCL，相对 tuned TVM 的最高 Fast@1 从 L1 的 51.0%（GPT-5.6-sol/CUDA）变为 L2 的 16.2%（Gemini-3.7-Flash/OpenCL）、L3 的 4.0%（CUDA），且各后端可运行题集不同。<br>**[takeaway]** 这是一组按层级选出的最佳值，并非同一模型、设备一路退化的受控曲线；跨架构泛化应在共同可运行的任务上分别报编译、正确和加速。 |

#### 通信正确性与性能必须在同一拓扑验收

##### 通信怎样在同一拓扑同时验收正确性与性能？

**同题辨析** · 通信核跑不快，先分清卡在接口、同步还是带宽。[CommBench 案例 2–3](https://arxiv.org/pdf/2608.04450#page=6) 中，无算法提示的 MSCCL++ AllToAll 题所有模型都未通过编译，不能据此判断通信算法优劣。补齐头文件和接口签名后，先查所有 rank 能否完成且结果正确，再固定拓扑与消息尺寸，比较达到参考性能 95% 的题目比例。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [CommBench: Can LLMs Write Correct and Efficient GPU Communication Code?](https://arxiv.org/abs/2608.04450) | arXiv 2026 (preprint) | **[problem]** GPU collective 和设备端并发代码可能语法正确但同步、资源或性能不达标。<br>**[gap]** token 级代码质量或同一 NCCL 常规题不能覆盖 specialised library 和跨 rank 语义。<br>**[approach]** 统一多种 GPU 通信任务的参考、可执行正确性和质量加权指标，单独报告重试成本。<br>**[evidence]** [全文](https://arxiv.org/pdf/2608.04450) §3.1、表 2 在 B300 / NVLink、GH200 / InfiniBand 和 MI325X / XGMI、RoCE 上共测 101 题，GPT-5.5 的 PASS 为 57.4%，正确且达到任务参考性能至少 95% 的 PASS+Good 为 30.7%；只对通过任务取几何均值，速度比是 0.813×。<br>**[takeaway]** 0.813× 不能代表全部题目的集群吞吐；通信策略要同时固定 rank 数、拓扑和消息尺寸，分别看正确通过率与同配置实测性能。 |
