# Quantization & Compression

[← Topics](README.md) · [← Home](../README.md)

[固定平台实验](#固定平台实验) · [同题对照](#同题对照) · [问题速查](#问题速查) · [上游](#open-source-ecosystem) · [企业实践](#industry-practice--engineering-developments)

## Overview & principles

不要把 `W4`、`FP8 checkpoint` 或 `--kv-cache-dtype` 当作执行路径。读一条量化方案至少要区分 **磁盘表示 → load 后常驻表示 → kernel 输入和累加/输出精度 → 每次转换的位置**。例如：W8A16 可以保留压缩权重，却不做 8-bit activation GEMM；低比特 KV 可以扩大容量，却需要读回后才能以 BF16 计算。四条资源线（权重、activation、KV、递推 state）的误差与热点各不相同。

验证收益时先查实际 backend、dtype/layout/scale、workspace 与设备支持，再在同模型/精度目标、上下文、batch/到达率和 SLO 下比较：**匹配负载**看 latency 和转换成本，**最大可运行负载**看容量或 goodput；不能拿扩大 batch 后的峰值当等 batch 的 kernel 加速。2026-12-11 核对的主线为 vLLM `a405005`、vLLM-Ascend `65278fb`、SGLang `17f7565`；下文另标旧版、论文实测与硬件代际。

### Quantization diagnosis

先按**最先失约的指标**定位，再选表示。相同的“4 bit”可能是在省读权重的时间、省 KV 页，或用更低精度换更大的并发；这三个结果不能互相代替。

| 现场观察 | 能区分原因的对照 | 优先读什么 |
|---|---|---|
| **模型装得下，单请求 decode 仍慢。** | 相同 batch 和上下文，先固定 GEMM 的 M/N/K，比较常驻权重、读取字节和 unpack/scale 时间，再把同一个核放回 decode step。若 kernel 胜、TPOT 不动，看 attention/通信在步内的占比。 | [Weight-Only](#weight-only--rotation-12) 的 GPTQ 是跨卡数装载对照；SqueezeLLM 则能区分稠密权重和高精度残差的付费点。 |
| **低位算术只在大 batch 赢，或一启用就掉分。** | 不只扫 batch：对同一层记录实际 token 行数 M；MoE 另记每 expert 的 M。保持权重不变，分开测 activation quant、变换/残差、GEMM；用同一百分比的高精度 outlier 同时报质量和延迟。 | [W/A 与硬件格式](#weight-activation--hardware-formats-16)：SmoothQuant 转移尺度；RoMeo 把部分 token 切到 INT8。后者的 SGLang prefill 在同一张卡上随 batch 从负收益翻正。 |
| **长上下文不再 OOM，但每条请求没变快。** | 固定上下文、active batch，看 attention 实际读多少页；再固定显存，放开 admission，看能多接多少请求。两组都记 prefill 写入/转换、decode 历史读取、TTFT/ITL 和满足 SLO 的请求数。 | [KV 量化](#kv-cache-quantization-11)：SAW-INT4 区分单请求和系统 TPS；JanusQuant 在 prefill 读全精度 KV，decode 才用混精 attention；BitDecoding 的 sparse MLA 限定读集，容量下降不等于读量同比下降。 |
| **平均位宽相同，某些 expert 或生成后段掉质量。** | 冻结 token 序列做逐层对照：静态分配对动态预算，拆开 router 选择是否变化与 expert 输出误差；递推模型另用 BF16 + 同样的更新缓冲，对比逐步/分段重编码，看误差随生成长度的变化。 | [Mixed precision](#mixed-precision--bit-allocation-12) 的 PagedWeight 花显存保任务分数；[Recurrent state](#recurrent-state-quantization-4) 的 PACE 把更新重排与 INT4 的贡献拆开。 |
| **要求 bit-identical，又受 CPU→设备带宽或多模型容量限制。** | 先定义“无损”相对哪个 checkpoint，逐块比对解码字节。其后把同驻留量的未压缩 offload、压缩传输+解码、可装下时的常驻基线分开；记录链路字节和未被计算掩盖的解压时间。 | [Lossless & Delta](#lossless--delta-compression-6)：ENEC 针对权重搬运，MINE 重建已量化权重，DeltaZip 允许有损 delta，三者的等价对象不同。 |

**算一页，先别算“加速倍数”。** 以普通 GQA 的一个本地 attention 层为例：每 token 有 8 个本地 KV heads、head dim 128，K/V 合计 2,048 个值，BF16 payload 为 4,096 B。假设 K/V 各自沿 head dim 每 64 个 INT4 值共用一个 FP16 scale 和一个 FP16 zero，则需 1,024 B 数据 + 32 × 4 B 元数据 = 1,152 B/token，理想容量比是 **3.56×，不是 4×**。这是手算示例，不是某个引擎的格式；实际再加页尾、对齐、残留高精度窗口和临时 workspace。若 attention 只读固定 top-k，历史可存得更多不意味着每步少读同样比例；若 prefill 要整页展开，常驻容量和峰值分配也不同。

## Open-source ecosystem

### 固定平台实验

[固定实验平台](README.md#固定实验平台) · vLLM `v0.32.0` + vLLM-Ascend `v0.32.0rc1`

**W8A8 到底是哪种乘法？** [ModelSlim](https://gitcode.com/Ascend/msmodelslim) 看 [逐层描述](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/developer_guide/Design_Documents/quantization.md#L29-L46)：同一模型的 `in_proj_qkvz` 可为 `W8A8_DYNAMIC`，router 和 norm 仍为 `FLOAT`。[LLM Compressor](https://github.com/vllm-project/llm-compressor) 则看 [compressed-tensors 分派](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/quantization/configs/compressed_tensors_config.py#L366-L382)，[无需指定 `--quantization ascend`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/user_guide/feature_guide/quantization.md#L187)。

**同名算子不证明同种精度。** [W8A8_DYNAMIC](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/quantization/methods/w8a8/w8a8_dynamic.py#L60-L134) 用逐输出通道的 INT8 权重和逐 token 的 INT8 激活。普通输入现场做 `npu_dynamic_quant`，二维输入可提前量化成 `PreparedLinearInput`，由 `apply` 复用数据与尺度。[W8A8FP8_DYNAMIC](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/quantization/methods/w8a8/w8a8fp8_dynamic.py#L33-L74) 将两者换成 E4M3，仍调用父类的 `npu_quant_matmul`。因此要核对输入和权重 dtype，不能据算子名认定 A2 能跑 FP8。

**怎么测？** 与 BF16 对照时固定请求、质量约束和 M/N/K，把提前量化的暴露时间计回投影。装载转换和扩大 batch 后的容量收益分开报。

### 上游与跨平台资料

以下项目、PR、版本矩阵及 main 源码各有自己的适用范围。实验以本页上方的固定组合为准。

<a name="ascend先分清旧版兼容与当前拒绝路径"></a>

### Ascend 量化路径与硬件限制

- **主线多了一种预量化输入。** [后续 W8A8_DYNAMIC](https://github.com/vllm-project/vllm-ascend/blob/65278fbc5d0254edca06301638577800bd054eef/vllm_ascend/quantization/methods/w8a8/w8a8_dynamic.py#L116-L158) 除了固定版的两条路径，还可消费融合算子生成的 `QuantizedActivation`。[配套 vLLM](https://github.com/vllm-project/vllm/blob/9d86a6a39254f81fc16a0d45b6c1c4c6162f9d27/vllm/model_executor/layers/fusion/quant_activation.py#L82-L105) 在其他分支需要原始输入时不向生产者暴露量化能力；若已传入量化对象但 key 与 `kInt8DynamicTokenSym` 不符，会触发断言，不会静默重新量化。
- **A2 配方不是单变量实验。** [Qwen3.8-27B 的 SIT 配置](https://github.com/vllm-project/vllm-ascend/blob/65278fbc5d0254edca06301638577800bd054eef/tests/SIT/cases/models/configs/Qwen/Qwen3.8-27B-w8a8-A2.yaml#L13-L42) 同时启用 TP2、前缀缓存、MTP（3 个投机 token） 和 FULL_DECODE_ONLY，不能用作只改精度的对照。
- **沿固定平台核对通用 block-FP8 Linear。** [格式检查](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/quantization/configs/fp8_config.py#L45-L59)要求块尺度和动态激活，另查[跳过层与方法选择](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/quantization/configs/fp8_config.py#L81-L100)。[Linear 构造](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/quantization/methods/w8a8/fp8_block.py#L177-L182)只在 `is_950()` 创建 MXFP8 方法。[装载后处理](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/quantization/methods/w8a8/fp8_block.py#L199-L239)中，吸收入注意力的投影会提前返回，未启用 MXFP8 或分组维度不合适时保留模型 dtype。[实际调用](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/quantization/methods/w8a8/fp8_block.py#L250-L259)可走 `unquantized_gemm`。在 A2 上，checkpoint 名称含 FP8 不能证明原生 FP8 乘法。具体模型能否加载还受其他层和配置限制。
- **后续主线对通用 FP8 的限制，单独阅读。** 当前主线 [`fp8_config.py`](https://github.com/vllm-project/vllm-ascend/blob/65278fbc5d0254edca06301638577800bd054eef/vllm_ascend/quantization/configs/fp8_config.py)会先检查 FP8 matmul 能力：**A2/A3、Atlas 300I DUO 不再沿这条通用 checkpoint 路径静默展开，启动即拒绝**。改选 BF16 release 或目标设备支持的量化 checkpoint。该拒绝行为不能倒推到固定平台。此快照的[上游验证 pin](https://github.com/vllm-project/vllm-ascend/blob/65278fbc5d0254edca06301638577800bd054eef/.github/vllm-main-verified.commit)是 `9d86a6a`，与本节另外核对的 GPU 主线不是一对。
- **950PR/950DT 的两条执行方式。** [主线指南](https://github.com/vllm-project/vllm-ascend/blob/65278fbc5d0254edca06301638577800bd054eef/docs/source/user_guide/feature_guide/quantization.md)及 [`fp8_block.py`](https://github.com/vllm-project/vllm-ascend/blob/65278fbc5d0254edca06301638577800bd054eef/vllm_ascend/quantization/methods/w8a8/fp8_block.py)：默认 `mxfp8` 把 FP8 checkpoint tile 解量化后重编为每 32 值一份 E8M0 scale；显式 `native` 保留 E4M3 与每 128×128 tile 的 FP32 scale，走 G-B matmul / grouped matmul。后者要求 TP shard 与 fused projection 内部边界满足 tile 约束，且不支持 dynamic EPLB 或 fused MC2/MegaMoE 专家路径；检查 [方案单测](https://github.com/vllm-project/vllm-ascend/blob/65278fbc5d0254edca06301638577800bd054eef/tests/ut/quantization/methods/w8a8/test_fp8_block.py)，并留意 attention 吸收的 `kv_b_proj` 等单层例外。拒绝、重新量化和原样保留是三种行为。
- **CANN 是另一个契约。** [CANN `WeightQuantBatchMatmulV2` 源码说明](https://gitcode.com/cann/ops-nn/blob/master/matmul/weight_quant_batch_matmul_v2/README.md)和 [CANN 9.1 fused weight-only 接口](https://www.hiascend.com/document/detail/en/CANNCommunityEdition/910/API/aolapi/context/ops-transformer/aclnnWeightQuantMatmulAllReduceAddRmsNorm.md)列出 packing、transpose、group/scale 以及 A2 通信域等限制；后者 **是特定融合算子**，不能用它的 INT4 接口推导其他算子也接受同一种 layout，更不等于 FP4×FP4。先按目标型号与安装版本核对 operator API。

### GPU 与 KV：记录实际读写路径，不只抄格式表

- **混合页回收：不清掉 V scale 和恢复 V scale 是两件事。** [SAGE 的分页布局问题](https://workbench.sage.org.ai/#/topics/kv-quantization?view=analysis&problem=paged-layout)在 [Ascend #18485](https://github.com/vllm-project/vllm-ascend/pull/18485) 有个反例：V2 的 C8 MXFP8 路径[清掉 K、V 和动态 K scale](https://github.com/vllm-project/vllm-ascend/blob/fe686bc79a81bcc2cbcff5b1717b07ed67a66404/tests/ut/worker/test_attn_utils_v2.py#L871-L932)，跳过静态 V scale。但若同一物理页曾交给 Mamba 整页改写，跳过清零也保不住原值。[页重分配](https://github.com/vllm-project/vllm-ascend/blob/fe686bc79a81bcc2cbcff5b1717b07ed67a66404/vllm_ascend/worker/v2/utils.py#L109-L147)还要从该层的 scale 重新填满页内所有 kernel block。[回归测试](https://github.com/vllm-project/vllm-ascend/blob/fe686bc79a81bcc2cbcff5b1717b07ed67a66404/tests/ut/worker/test_model_runner_v2.py#L1803-L1826)先污染整页再核对恢复顺序和字节；只测首次分配会漏掉这个错误。

- **vLLM 加载和 dispatch。** [`fp8.py`](https://github.com/vllm-project/vllm/blob/a4050053a9d21a1cc4f53c57da65ed018fb0e600/vllm/model_executor/layers/quantization/fp8.py)中的 `Fp8Config` 服务 serialized FP8；BF16/FP16 在 load-time 量化走独立的 [online method](https://github.com/vllm-project/vllm/blob/a4050053a9d21a1cc4f53c57da65ed018fb0e600/docs/features/quantization/online.md)，例如 `fp8_per_block`（权重 128×128、激活 1×128 的 FP32 scale）与 `mxfp8`（1×32 E8M0）。[硬件/fallback 矩阵](https://docs.vllm.ai/en/stable/features/quantization/)把 W8A8→W8A16、W4A4→W4A16 与 native kernels 分开；在线 MXFP4 的 linear 和 MoE 也可能用不同 activation 格式。报结果时附上真正选中的 backend。
- **同一数值方案也能走完全不同的物理路径。** [GPU FP8 linear 的 `apply`](https://github.com/vllm-project/vllm/blob/a4050053a9d21a1cc4f53c57da65ed018fb0e600/vllm/model_executor/layers/quantization/fp8.py#L434-L477)在 batch-invariant 模式会区分 block 与非 block 量化；后者若选中的 scaled-MM 不满足该模式，就在 forward 中展开 BF16 权重并调用 linear，并非所有 FP8 都展开。反过来，[LUT-B MoE 的装载分支](https://github.com/vllm-project/vllm/blob/a4050053a9d21a1cc4f53c57da65ed018fb0e600/vllm/model_executor/layers/quantization/online/lut_b.py#L52-L100)在受支持的 SM107 和对齐 shard 上把 3-bit 索引、码本和 scale 打成 native tile；[emulation](https://github.com/vllm-project/vllm/blob/a4050053a9d21a1cc4f53c57da65ed018fb0e600/vllm/model_executor/layers/fused_moe/experts/lut_b_moe.py#L4-L10)在 **load 时**展开权重，在 **每次 GEMM 前**对 activation 做 MXFP8 量化再解量化。后者有助查质量，不能拿它预测原生路径的显存与速度。
- **KV 不是权重格式的别名。** [SGLang 量化 KV 文档](https://github.com/sgl-project/sglang/blob/17f75650225b8be206dac66ca6f628fb5ba25f7a/docs/docs/advanced_features/quantized_kv_cache.mdx)与 [dtype dispatch](https://github.com/sgl-project/sglang/blob/17f75650225b8be206dac66ca6f628fb5ba25f7a/python/sglang/srt/mem_cache/kv_cache_dtype.py)展示：SM100 的 NVFP4 可原样供 prefill，另一个 prefill 路径先解为 FP8 workspace、decode 仍读 packed FP4；A2 的 INT8 特例面向兼容 DSA，512-rank latent + BF16 RoPE 和 FP32 scales 为 656 B/层/token（BF16 为 1152 B），并非所有 A2 模型的 KV dtype。主 KV、indexer KV 和 spec draft KV 各自检查兼容性；不能把 indexer INT8 与 HiCache 支持混到主 KV 路径。
- **少量化几层，为什么反而更快？** [KV 量化的服务收益](https://workbench.sage.org.ai/#/topics/kv-quantization?view=analysis&problem=serving-benefit)取决于省下多少历史读取。滑窗层只读有限历史，量化开销却仍在。[vLLM 图 3、表 3 和表 5](https://vllm.ai/blog/2026-04-22-fp8-kvcache)中，H100、gpt-oss-20b、v0.19.1 单并发下，全层 FP8 和滑窗层保留 BF16 的方案相对 BF16 的 ITL 拟合交点分别为 22,109 和 7,659 个输入 token。另一组并发 8、150 请求、约 20k 输入/2k 输出下，BF16、全 FP8、滑窗保留 BF16 依次为 831.6、853.0、871.8 output tok/s，TTFT 中位数却是 468.9、451.7、456.4 ms。吞吐最高的方案并非首字最快；换窗口、头维或后端，要重测交点。
- **一个有实测边界的容量例子。** [vLLM #60321](https://github.com/vllm-project/vllm/pull/60321)合入 ROCm AITER rope-free sparse MLA 的 `mxfp4_mla` 读写：每 512-wide latent 为 256 B E2M1 + 16 B E8M0，相对 BF16 的 1024 B 是 3.76× 理论 token 容量比。该 PR 的 Triton attention 解到 BF16 再 dot；MI355X/GLM-5.3-Flash TP4 的一次匹配 A/B 分别 322.5/323.9 output tok/s，**不声称服务加速**；与后续原生 MFMA 算子进度另分。
- **格式对照。** [TensorRT 11.5](https://docs.nvidia.com/deeplearning/tensorrt/11.5.0/inference-library/quantized-types-schemes.html)与 [cuDNN Block Scaling](https://docs.nvidia.com/deeplearning/cudnn/latest/operations/BlockScaling.html)把 INT4 weight-only、E2M1 NVFP4（16 元素块、E4M3 block scale，另有外层 scale）和 MXFP8（32 元素块、E8M0）区分开；[NVIDIA Model Optimizer](https://github.com/NVIDIA/Model-Optimizer/blob/356b061dd30b18bba1c6d18463f39821b87ca097/README.md)是导出/优化入口，不是宣称某个下游 kernel 命中的证据。 即使都写 W4A8，TensorRT-LLM 的 [CUTLASS AWQ 专家实现](https://github.com/NVIDIA/TensorRT-LLM/blob/c0eebde25ed96671d7a08e46d4eaf8239bd3911e/tensorrt_llm/_torch/moe/fused_moe/cutlass/w4a8_awq.py#L27-L49)用 group-scaled INT4 权重与 **FP8** 激活，该实现只声明 SM89/90；不是上文昇腾普通 Linear 的 **INT8** 激活，也不是整个引擎的硬件矩阵。

### 同一份低比特权重，在哪一步变了？

**先区分装载误差、热更新失效和执行分流。** 下面三个上游案例分别比较字节、参数存储和实际 kernel；任何一项都不能由 checkpoint 文件名推断。

- **装载：合并 QKV 一定要重定标吗？** SGLang 的 [FP8 装载点](https://github.com/sgl-project/sglang/blob/68aa558e6e57f93a3cc73d1332d3cee48f73d28f/python/sglang/srt/layers/quantization/fp8.py#L1445-L1467)调用[统一 scale 的函数](https://github.com/sgl-project/sglang/blob/68aa558e6e57f93a3cc73d1332d3cee48f73d28f/python/sglang/srt/layers/quantization/utils.py#L205-L234)。未融合且各 shard 尺度不同时，按逻辑宽度展开再用最大尺度量化；单尺度或各尺度**完全相等**则原样返回，已融合 checkpoint 另有哨兵分支。[#54703](https://github.com/sgl-project/sglang/pull/54703) 的 [CPU 反例](https://github.com/sgl-project/sglang/blob/68aa558e6e57f93a3cc73d1332d3cee48f73d28f/test/registered/unit/layers/quantization/test_requantize_with_max_scale.py#L100-L118)：E4M3 最小正值 `2⁻⁹` 乘 `10⁻⁵` 小于 FP16 最小正次正规数的一半，绕行 FP16 就归零。先比拼接前后的码字和尺度，再查 GEMM；这是装载保真，不是推理提速。
- **换权：新权重到了，旧图读到了吗？** vLLM-Ascend 的 [Native FP8 Linear](https://github.com/vllm-project/vllm-ascend/blob/86e5d7adc9ba54365cc85911362d20ca76275571/vllm_ascend/quantization/methods/w8a8/fp8_block.py#L611-L632)同时交换权重和 scale 的块轴，让 checkpoint 名 `weight_scale_inv` 与 kernel 名 `weight_scale` 指向同一参数。[重载测试](https://github.com/vllm-project/vllm-ascend/blob/86e5d7adc9ba54365cc85911362d20ca76275571/tests/ut/quantization/methods/w8a8/test_fp8_block.py#L759-L794)刻意改动两者，检查地址、别名和旧视图读到的值。验证时用非方阵，比较重载后 eager、已捕获图和冷启动新权重；地址没变但内容没更新也应判错。[#24937](https://github.com/vllm-project/vllm-ascend/pull/24937) 的 950DT 单层验证不覆盖所有 MXFP8 路径，[worker 的权重丢弃路径](https://github.com/vllm-project/vllm-ascend/blob/86e5d7adc9ba54365cc85911362d20ca76275571/vllm_ascend/worker/worker.py#L476-L498)仍拒绝 NZ 模式。
- **执行：相邻的 M 可能不是同一个 kernel。** 已选 vLLM 的 TRT-LLM/CUTLASS block-FP8 路径时，[SM103 计划表](https://github.com/vllm-project/vllm/blob/562b8b37a009ec6062cb0de38ff5856af980c5cd/vllm/model_executor/kernels/linear/cute_dsl/skinny_fp8_block_gemm.py#L291-L346)对 `(N,K)=(2048,2048)` 只列 M=2、4；batch-invariant 禁用该计划。若 scale 布局满足[二次分派](https://github.com/vllm-project/vllm/blob/562b8b37a009ec6062cb0de38ff5856af980c5cd/vllm/model_executor/kernels/linear/fp8/flashinfer.py#L398-L425)，M=2 命中 skinny，M=3 则走 TRT-LLM。记录图填充后的 M，别用客户端并发代替。[#70205](https://github.com/vllm-project/vllm/pull/70205) 在 B300、Qwen3.6-35B-A3B-FP8、TP1、随机 512/512 的八轮对照中，C=2 的中位 TPOT 降 8.5%，C=8 只降 0.2%（A/A 波动 ±0.8%）；作者说明端到端测量早于最后一次 TP2 计划删项。

## 组织资源 · 公开 MOD

| 改变的对象 | 公开项目 | 验证边界 |
| --- | --- | --- |
| 权重与模型结构 | [Ascend Quant Toolkit](https://github.com/vLLM-HUST/vllm-ascend-quant-hust/tree/3f1eb6aa4cae9251e337c87b908dcdc6fc9b0c8d)、[SliceGPT](https://github.com/vLLM-HUST/vllm-hust-slicegpt/tree/dcdb60954a7b43da6b357e005428bb9dc2711412) | 分开低位制品、分片校验与旋转裁剪。加载后检查真实算术类型、质量及设备内存。 |
| 递归状态 | [GDN State Codec](https://github.com/vLLM-HUST/gdn-state-codec/tree/be812c6c6acf0cb628c41be8e4a6941fc84107a5) | 复核编解码、跨步误差与首字开销。已测 TP2 eager AgentX 工况没有稳定收益。 |
| 历史 KV | [KVCompress](https://github.com/vLLM-HUST/vllm-ascend-kvcompress-hust/tree/d6de5765fd992b5a130519d2086d12c4afca7885)、[PyramidKV](https://github.com/vLLM-HUST/vllm-ascend-pyramidkv-hust/tree/ea713133e92e8507b86c97212a18bdd9c8c917ed) | 状态筛选与低位读写分开评估，容量变化不能推断低位算子已经命中。 |
| KV 存储精度 | [Quantized KV Cache](https://vllm-hust.sage.org.ai/plugins.html#quantized-kv-cache-migration)、[Adaptive Quantized KV](https://vllm-hust.sage.org.ai/plugins.html#ascend-adaptive-quantized-kv) | 动态 per-channel INT8 与状态筛选不同。已有 Qwen2.5-14B 单卡功能回归；R10 的 Qwen3.5 几何单层试验张量容量约减半，但分页解码慢约 21–23%，冻结 CLI 未启用整模路径。自适应量化目前仅打包与发现。 |

## Industry practice & engineering developments

**DeepSeek Ascend（公开代码、上游集成、硬件证据分别读）。** [DeepGEMM-Ascend](https://github.com/deepseek-ai/DeepGEMM-Ascend/blob/fd5d22d85e17d6b47bab5587a53cde4a7c3c7cf7/README.md)在当前源码要求 CANN 9.3.0，表中的冷 L2 测量却是 950DT/CANN 9.20，不是 910B2 或整机吞吐。[TileKernels](https://github.com/deepseek-ai/TileKernels/blob/370fc7fcc09a6f7ea04679ee65c9a9f3b50f4a18/README.md)的 casting/dequant 和 SwiGLU+quant 是生产低比特操作数的入口；[DeepEP-Ascend](https://github.com/deepseek-ai/DeepEP-Ascend)的 FP8 dispatch / BF16 combine 是通信表示，不等于后接 FP4 GEMM。 [vLLM-Ascend #24148](https://github.com/vllm-project/vllm-ascend/pull/24148)已把 V4.1 的 opt-in MegaMHC→MegaGate→MegaMoE 集成进 `ae91cdc`：符合条件时 MegaMHC 写入对称 buffer 的 MXFP8 activation + packed scale，标准 MXFP8 quant + copy 为备选。该 PR 报 46 项 CPU 检查，多卡 A5 性能和精度仍待验证；依赖另行交付的 DeepGEMM wheel。不要与通用 block-FP8 checkpoint 的 `native` 专家分支混用。

**DeepSeek V4.1 Flash：文件里逐专家存，运行时按本地槽布局。** DeepInfer 的 [HF 层覆盖判断](https://github.com/deepseek-ai/DeepInfer/blob/5393484725695547dbe5e84f28688ea5b11ea762/deepinfer/hugging_face/weights.py#L117-L149)核对整层专家编号、数量及每个专家的 w1/w3/w2 与配套尺度；[实际装载](https://github.com/deepseek-ai/DeepInfer/blob/5393484725695547dbe5e84f28688ea5b11ea762/deepinfer/hugging_face/weights.py#L281-L325)才按本地专家 ID 逐个拼接 `[w1; w3]` 和独立的 w2。INT8 容器每字节装两个 E2M1；行主序 E8M0 字节按后端整数类型重解释，复制进列主序尺度区，不再经过通用 FP8 量化。核对迁移前后结果时，先把本地槽反查回逻辑专家、恢复尺度和两半投影的次序；直接对两个 rank 的原始存储做哈希，可能只测出了布局差异。

**FlashMLA 字节 ABI。** [DeepSeek V4.1 的 FlashMLA sparse decode](https://github.com/deepseek-ai/FlashMLA/blob/98cea9223f942d0dac14e19a7151da860207d169/README.md#fp8--fp4-kv-cache-format)用 528 B（含量化 RoPE 的 512 B E4M3 + 16 B E8M0）主缓存，288 B FP4 只能作 `extra_k_cache`（256 B E2M1 + 32 B E4M3 scale）。它与 ROCm #60321 的 272 B NoPE 记录即使都叫 4-bit 也不能互换。9 月 10 日先发布 V4.1 kernel；9 月 30 日 Ascend sparse 增量改变 packing 并移除 Hopper 和旧模型支持，旧布局查 [legacy revision](https://github.com/deepseek-ai/FlashMLA/tree/ba89a3466e9470ad08ab39738d4e7bb66989e1e7)。也不要把 V4.0 教程里保留 BF16 RoPE 的另一套布局看成这里的 ABI。

**MiniMax M4（生产设计披露）。** [M4 技术报告 §2.4.2](https://github.com/MiniMax-AI/MiniMax-M4/blob/d9eb072eccf724f68ad96c53d0a57cd887d4843c/docs/MiniMax_M4_Technical_Report.pdf)与 [Forge V2](https://www.minimax.io/blog/forge-v2)：1M-context mid-training 开始 QAT，routed experts 和 MSA2 indexer Q/K 用块 FP4，attention/shared experts/MSA2 main 用 FP8，反向用解量化 BF16。论文/博客另报告 rollout 同步时低学习率更新落在半个 FP4 bin 内、由高精度 SFT master initialization 或 stochastic rounding 改善；它说明训练—rollout—服务精度的系统接口，不是通用 PTQ 质量结果或 Ascend kernel 复现。

**NVIDIA：KV 在卡上、在盘上，以及在算子里，分别用什么？** [TensorRT-LLM 的 DSA KV 契约](https://github.com/NVIDIA/TensorRT-LLM/blob/c0eebde25ed96671d7a08e46d4eaf8239bd3911e/docs/source/features/quantization.md#nvfp4-kv-cache-layout-of-dsa-models)区分仅在 Host/Disk 压缩与 GPU 上的 active NVFP4。对于 512 NoPE + 64 RoPE，`fp8rope` 每 token 每层为 352 B（256 B E2M1 + 64 B E4M3 RoPE + 32 B scale）；符合条件的 generation 直接读取，context 仍把选中的 token 展开为 FP8。即使直接读 packed 页，[该 PrimTS loader](https://github.com/NVIDIA/TensorRT-LLM/blob/c0eebde25ed96671d7a08e46d4eaf8239bd3911e/tensorrt_llm/_torch/attention/backends/prims_ts/kernels/mla_decode/helpers/nvfp4_kv.py#L3-L21)最后消费的也是 FP8 MMA tile，不是 FP4 attention 算术。[PR #22666](https://github.com/NVIDIA/TensorRT-LLM/pull/22666)给出 PD 分机反例：相同 GPU、软件和 dtype，resident worker 与 sparse-offload worker 的 `auto` 仍可能选不同布局；测试显式统一到 `residual`，并非产品新增了自动转码。读卡时先问双方页布局、scale 和 residual 设置能否互读，再算节省多少容量。

**Cloudflare：同负载测步速，再测容量。** [H200/Kimi K2.6 第一方 SGLang 对照](https://blog.cloudflare.com/smaller-faster-safer-models/)在并发 32 的 BF16/FP8 KV 分别为 1,558/1,489 tok/s，只有 FP8 达到并发 64、2,192 tok/s。峰值收益不能归为固定并发的算子提速。

## Foundations

| Paper | Venue | Representative affiliations | Why it matters |
|---|---|---|---|
| [QServe: W4A8KV4 Quantization and System Co-design for Efficient LLM Serving](https://proceedings.mlsys.org/paper_files/paper/2025/hash/fbe2b2f74a2ece8070d8fb073717bda6-Abstract-Conference.html) | MLSys 2025 | MIT Han Lab · collaborators | **[problem]** decode 同时读权重和 KV，两者都低位化后解量化可能变成 GPU 瓶颈。<br>**[gap]** 朴素 W4A4/低位 KV 会把时间移到低吞吐 CUDA cores，少读字节不等于更快。<br>**[approach]** QoQ 逐级量化和重排以降低 INT4→INT8 成本，SmoothAttention 缓解 KV4 误差，系统走 W4A8KV4。<br>**[evidence]** [MLSys 正式稿 Table 5、Fig. 18](https://proceedings.mlsys.org/paper_files/paper/2025/file/fbe2b2f74a2ece8070d8fb073717bda6-Paper-Conference.pdf)：按 Table 5 全部八个模型列，L40S 上各自最大 batch 的生成吞吐为最快 TensorRT-LLM 配置的 1.39–3.47×；Llama-2-7B（1,024 入/512 出）的 1.88× 来自同 batch 的约 1.45× 与扩大 batch 的约 1.30×。<br>**[takeaway]** 正式稿 Table 1 的朴素 KV4 相对 KV8 在 L40S 快 1.7×、在 A100 反慢约 1.1–1.2×；需分别检查算子、匹配 batch 和容量上限。 |

## Research directions (6)

论文按主要改动的位置只收一次；遇到跨层问题，先走 [症状诊断](#quantization-diagnosis)，再回到下方对应的五句卡。

| Direction | Papers | What to work on |
|---|---:|---|
| [Weight-Only & Rotation](#weight-only--rotation-15) | 15 | 权重读带宽或装卡受限：先对齐码本、索引和异常值的总预算，再看在线补偿能否赶在下一层使用前到达。 |
| [Weight-Activation & Hardware Formats](#weight-activation--hardware-formats-20) | 20 | 在当前形状上，异常值修正、scale 和类型转换会不会吃掉低位矩阵乘的收益？ |
| [Mixed Precision & Bit Allocation](#mixed-precision--bit-allocation-12) | 12 | 显存或时延预算给定时，精度应留给哪层、哪个 expert、哪些 token，切换本身要付多少？ |
| [KV Cache Quantization](#kv-cache-quantization-17) | 17 | 拆开历史 KV 的写入成本、页容量、每个 decode step 的实际读集与长程质量。 |
| [Recurrent State Quantization](#recurrent-state-quantization-4) | 4 | 同一状态将被读回并更新，何时量化、哪些通道保真，才不会让误差随步数累积？ |
| [Lossless & Delta Compression](#lossless--delta-compression-6) | 6 | 区分精确重建、跨模型近似 delta；确认省下的是常驻容量、存储链路流量还是服务时间。 |
| **Total** | **74** | |

## 同题对照

沿 checkpoint、加载后布局、算子输入、累加、输出五处查 dtype。有效位宽还要加尺度、零点、残差与对齐。固定质量看速度，固定显存看可承载并发，两次对照分别回答算术与容量收益。

**前沿问题 · 当前这一步省下的 bit 会否在后续步骤被误差或恢复成本抵消？** [KeyWi](#访问时能否只取一部分-bit) 用局部注意力误差决定是否取回原件，[Downshift](#突发负载下应合并缓存池还是降低精度) 可延迟提交并回验 INT8 输出，[循环状态](#如何减少循环状态反复舍入) 却可能已覆盖旧值。给定同一内存上限，分别计入主机备份、高精缓冲与未提交 token，比较首次输出分歧、回传字节和 P99 可见输出间隔。仍待验证的是在持续负载下能否同时保住质量与尾延迟。

**从上游到企业实现**

| [上游决策点（独立快照）](#上游与跨平台资料) | [企业公开证据与适用边界](#industry-practice--engineering-developments) |
|---|---|
| [量化配置](https://github.com/vllm-project/vllm-ascend/blob/65278fbc5d0254edca06301638577800bd054eef/docs/source/developer_guide/Design_Documents/quantization.md)可以逐层不同。[投影入口](https://github.com/vllm-project/vllm-ascend/blob/65278fbc5d0254edca06301638577800bd054eef/vllm_ascend/quantization/methods/w8a8/w8a8_dynamic.py#L71-L153)对普通输入现场量化，也能复用兼容输入和尺度。先看是否多了一次量化。 | [DeepSeek 路径与设备边界](#industry-practice--engineering-developments)：同一 FFN 层比较直接写对称 buffer 与标准量化后复制，分别记录 activation/scale 的写入次数和专家乘法类型；通信 dtype 不回答这两个问题。 |

**重点问题** · 点击论文简称进入对应小组。中栏数字沿用作者实验，右栏的[验证范围](README.md#验证范围)针对[固定平台](#固定平台实验)，均为实验建议。

| 小问题与论文 | 已经验证到哪一步 | 结论边界与固定平台验证 |
|---|---|---|
| **W4/W3 是校准好还是装卡少？**<br>[GPTQ](#如何用少量校准样本降低权重误差) · [AWQ](#如何用少量校准样本降低权重误差) | GPTQ 校正二阶误差，OPT-175B B1 的 71 对 230 ms/token 同时从五张 A100 变为一张。AWQ 的 Llama-2-7B 在 RTX 4090、4 入 200 出时，光是融合 FP16 算子就从 52 升至 62 tok/s，W4 在此基础上再提速 3.1×。 | 先在同一打包内核比较量化误差，再固定 checkpoint 比引擎。两篇的系统图无法直接给校准法排名。<br>**额外条件** · 需要同模型、相同分组与打包方式的可加载权重及相同算子。若三位路径要先展开到高精，则只能比较部署成本，不能直接比较三位乘法。 |
| **旋转把异常值摊平后还差什么？**<br>[QuaRot](#怎样旋转或分解通道来控制联合误差) · [SpinQuant](#怎样旋转或分解通道来控制联合误差) | QuaRot 在 RTX 3090、2048 输入的 Llama2-7B 单 block prefill 为 1.97–2.16×。SpinQuant 学习旋转，W4A4KV4 的 7B/13B/70B 八任务均分仍距浮点 2.9/1.4/1.7 个百分点。 | 分开记录能离线吸收入权重的变换与在线旋转。先查整模型误差，再查在线变换能否融合。<br>**额外条件** · 分别导出等价折叠、显式在线旋转的两份模型，先验浮点等价，再比较低位误差。记录新增算子和形状，避免将离线折叠也计入每步成本。 |
| **激活离群值应旁路还是迁移？**<br>[GPT3.int8()](#离群激活该保留高精迁移还是拆分) · [SmoothQuant](#离群激活该保留高精迁移还是拆分) | 混合旁路让 BLOOM-176B 在 3 张 A100 上以 247 ms/token 解码，8 张卡的 BF16 为 239 ms/token（B=1）。SmoothQuant 则在单 A100 上将 OPT-30B、512 token 的 context 时延从 186 降到 119 ms。 | 旁路要看高精列比例，迁移要看校准分布漂移。prefill 的矩阵收益不能代替小批 decode。<br>**代理实验** · 对同一动态 W8A8 层，按输入类型抽样激活幅值与每 token 尺度，配对 BF16 输出误差。定位离群切片后仍需单独实现旁路或迁移。 |
| **混合精度是为了快还是为了装得下？**<br>[MixLLM](#任意位宽如何转成硬件能执行的乘法) · [PagedWeight](#运行时如何把额外位宽分给重要权重) | MixLLM 在 H100 上测 4096→4096 单层，W4A8 对朴素、重排 W4A16 的平均加速分别为 1.81×、1.39×。PagedWeight 把 Qwen1.5-MoE-A2.7B 的进程预留显存峰值从 35.25 降到 9.86 GB，三个 LongBench 任务均分同为 17.0%，但检索从 15.5% 升至 17.5%，NarrativeQA 从 11.9% 降至 10.0%。 | 先换更强的打包基线，再查单项质量；单层倍率和任务均分都可能掩盖代价。<br>**本版观测** · 对可加载的精度方案，分别记装载完成后的常驻字节与首轮峰值、可分配块数。在同一 batch 已无提速时，再报告等显存的容量收益。 |
| **KV 位宽能线性预测速度吗？**<br>[KV-Kashin](#kv-容量下降能否减少每步读取时间) · [PN-Mix](#哪些-kv-通道或层值得保留高精度) | 同为 Qwen3-8B，KV-Kashin 在 H200、B=16、32K 入 512 出时相对 BF16 降低 TPOT 却拉长冷 TTFT。PN-Mix 在 A100-40GB、141 入 32K 出时 B=1 慢于 FP16，B=32 才显示容量优势。 | 两组实验不能横排名次。按 [SAGE 的 KV 量化分析](https://workbench.sage.org.ai/#/topics/kv-quantization)分开测等批与等显存，另列 prefill 写入成本。<br>**代理实验** · 用实测页大小和每步访问页数估算整页读取的字节数，另外记录反量化和选页时间。若只看到总块数变化，仍缺带宽证据。 |
| **循环状态能像静态权重一样逐步量化吗？**<br>[LeapQuant](#如何减少循环状态反复舍入) · [PACE](#如何减少循环状态反复舍入) | LeapQuant 的 Qwen3.5-9B 消融显示逐步舍入会累积，AIME 2026 从 FP32 的 87.9 降到 BF16 的 72.1。PACE 在 H100 PCIe、Qwen3.5-4B、512 上下文，周期 INT4 相对逐步 BF16 的 TPOT 在 B=1 高 1.4%，B=128 低 18.6%；仅加缓冲已贡献大部分降幅。 | 保留 BF16 加缓冲这一对照，按生成长度画误差。先弄清少写几次的贡献，再判断低位收益。<br>**额外条件** · 需要可切换更新精度与写回周期。先在相同 token 序列上逐步比较状态，再开放生成，区分舍入累积和生成分叉。 |
| **多版本差分与无损压缩能互换吗？**<br>[DeltaZip](#同一基座怎样同时服务多个全量微调版本) · [ZipServ](#无损解码吞吐能否跟上推理算子) | DeltaZip 共享基座压缩差分，13B 在指定到达分布下的吞吐为 vLLM-SCB 的 2–12×。ZipServ 解压原权重，4090/L40S 三组端到端平均为 vLLM 的 1.22×，单算子并非总胜。 | 前者依赖版本分布和允许的误差，后者要验 bit pattern 与解压供给。单模型无版本复用时应另算。<br>**额外条件** · 需多版本到达轨迹、共享基座和可执行解码器。对无损方案先逐层验权重字节，对有损差分验任务质量，再量切换冷启动。 |

### 问题速查

括号为论文数。每篇只在一个小问题下完整收录，跨问题对照沿用同一条目。

- **Weight-Only & Rotation** · [如何用少量校准样本降低权重误差？](#如何用少量校准样本降低权重误差)（3） · [极低平均位宽下如何保护异常权重？](#极低平均位宽下如何保护异常权重)（4） · [权重残差要从哪里取、何时取？](#权重残差要从哪里取何时取)（3） · [怎样旋转或分解通道来控制联合误差？](#怎样旋转或分解通道来控制联合误差)（5）
- **Weight-Activation & Hardware Formats** · [离群激活该保留高精、迁移还是拆分？](#离群激活该保留高精迁移还是拆分)（5） · [共享尺度与非标准编码怎样适配硬件？](#共享尺度与非标准编码怎样适配硬件)（5） · [低位编码如何还原为乘法操作数？](#低位编码如何还原为乘法操作数)（4） · [稀疏乘法何时胜过低位稠密乘法？](#稀疏乘法何时胜过低位稠密乘法)（1） · [位翻转后应怎样保护共享尺度？](#位翻转后应怎样保护共享尺度)（1） · [残差补偿或阶段专用精度要额外花多少计算？](#残差补偿或阶段专用精度要额外花多少计算)（4）
- **Mixed Precision & Bit Allocation** · [任意位宽如何转成硬件能执行的乘法？](#任意位宽如何转成硬件能执行的乘法)（5） · [运行时如何把额外位宽分给重要权重？](#运行时如何把额外位宽分给重要权重)（3） · [怎样按层级带宽和上下文动态取精度？](#怎样按层级带宽和上下文动态取精度)（2） · [突发负载下应合并缓存池还是降低精度？](#突发负载下应合并缓存池还是降低精度)（2）
- **KV Cache Quantization** · [KV 容量下降能否减少每步读取时间？](#kv-容量下降能否减少每步读取时间)（7） · [访问时能否只取一部分 bit？](#访问时能否只取一部分-bit)（3） · [哪些 KV 通道或层值得保留高精度？](#哪些-kv-通道或层值得保留高精度)（3） · [怎样量化长程生成中的质量累积损失？](#怎样量化长程生成中的质量累积损失)（4）
- **Recurrent State Quantization** · [如何减少循环状态反复舍入？](#如何减少循环状态反复舍入)（2） · [哪些通道或时间点应保留更高精度？](#哪些通道或时间点应保留更高精度)（2）
- **Lossless & Delta Compression** · [同一基座怎样同时服务多个全量微调版本？](#同一基座怎样同时服务多个全量微调版本)（1） · [无损解码吞吐能否跟上推理算子？](#无损解码吞吐能否跟上推理算子)（3） · [权重搬运或解压能否退出关键路径？](#权重搬运或解压能否退出关键路径)（2）

<a name="papers-53"></a>

<a name="papers-61"></a>

## Papers (74)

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

**同题辨析** · AQLM 把多个向量码本相加，DuetQ 联合优化标量码本与索引，SqueezeLLM 另存稀疏异常，Q-Palette 还把层融合纳入选择。对齐实际字节、微调预算和解码内核，区分重建质量与读带宽。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2024 | [Extreme Compression of Large Language Models via Additive Quantization](https://proceedings.mlr.press/v235/egiazarian24a.html) | ICML 2024 | **[problem]** 压到接近 2 bit/权重时，独立量化标量很难同时保住大小、方向和输出质量。<br>**[gap]** 小码本只表示少数格点，普通 GPTQ/SpQR 在此极低位宽区质量明显退化。<br>**[approach]** AQLM 把权重组重构为多码本向量之和，用 beam search 更新离散索引、交替优化码本，并校准 transformer block 输出。<br>**[evidence]** [ICML 表 1、4](https://raw.githubusercontent.com/mlresearch/v235/main/assets/egiazarian24a/egiazarian24a.pdf#page=7)：Llama 2-7B、2.02 bits/param 的 WikiText-2 PPL，AQLM 对 QuIP# 是 6.59 对 8.22；两者均经端到端微调后变成 6.14 对 6.19，FP16 为 5.12。<br>**[takeaway]** 表 4 的五任务均分反而是 58.27 对 58.48，须对齐微调与任务指标，再另外计码本查表和合成时间。 |
| 2024 | [SqueezeLLM: Dense-and-Sparse Quantization](https://proceedings.mlr.press/v235/kim24f.html) | ICML 2024 | **[problem]** batch 1 的生成需要大量读取权重，少比特能省带宽，但共享均匀格点难覆盖长尾敏感值。<br>**[gap]** 均匀分组或 activation-order 置换可能同时牺牲低位宽质量和访存合并效率。<br>**[approach]** SqueezeLLM 用基于敏感度的非均匀密集查表，外加稀疏 FP16 路径处理少量极值和敏感权重。<br>**[evidence]** [ICML 表 3、C.1](https://raw.githubusercontent.com/mlresearch/v235/main/assets/kim24f/kim24f.pdf#page=14)：A6000/LLaMA-7B 生成 128 token，3.24-bit、0.45% FP16 残差的 balanced sparse kernel 用 1.7 s，标准稀疏核同样保留 0.45% 却需 3.9 s，比 FP16 的 3.2 s 更慢。<br>**[takeaway]** 同一附录的纯稠密版本只用 1.5 s，加入残差后是否仍快取决于稀疏行的负载均衡。 |
| 2025 | [Q-Palette: Fractional-Bit Quantizers Toward Optimal Bit Allocation for Efficient LLM Deployment](https://openreview.net/forum?id=l4F50jpiVH) | NeurIPS 2025 | **[problem]** 给定严格显存或时延预算时，只允许整数 N bits 或统一量化配方会错过更好的质量点。<br>**[gap]** 混合整数精度也不保证 layer fusion 后更快，因为不同编码与查表并行性不同。<br>**[approach]** Q-Palette 组成分数 bit 的标量/向量/格点量化器族，把选择量化器与 layer fusion 放进同一个资源约束优化。<br>**[evidence]** [表 4](https://proceedings.neurips.cc/paper_files/paper/2025/file/10df8641edc837ca49360d5fb1d182f0-Paper-Conference.pdf#page=9) 的 RTX 4090、Llama 2-7B、2 bit，MSQ-Mem 对 QTIP 的 WikiText-2 PPL 为 6.47 对 6.84，B=1 吞吐 272 对 209 tok/s，B=8 为 1684 对 386 tok/s。<br>**[takeaway]** QTIP 只支持单批单样本，B=8 由重复调用模拟；图 4 的免校准比较另用 Llama 3.1-8B。 |
| 2026 | [DuetQ: Jointly Optimizing Codebooks and Assignments for Low-Bit Post-Training Quantization](https://arxiv.org/abs/2612.41241v1) | arXiv 2026 (v1 preprint) | **[problem]** 每个输出通道只留四个重建值时，码本选得好也可能因权重分配错误而放大层输出误差。<br>**[gap]** 先定格点再逐值舍入会限制可选分配，非均匀码本也需要同预算对照。<br>**[approach]** DuetQ 用 ADMM 分开层输出重建与量化投影，非均匀分支用一维聚类的动态规划联合更新码本和索引。<br>**[evidence]** [表 1](https://arxiv.org/pdf/2612.41241v1#page=6) 的 Mistral-7B-v0.3 W2A16 按通道打包均为 2.136 GiB，DuetQ-N 对 GuidedQuant + LNQ 的 WikiText-2 PPL 为 8.615 对 9.447，六任务均分 65.20% 对 62.56%。<br>**[takeaway]** FP16 的 PPL 为 5.352，容量按每通道另计 8 B 码本估算，作者把 CUDA 内核列为后续工作。 |

##### 权重残差要从哪里取、何时取？

**同题辨析** · DecDEC 随激活从主存取显著通道，AquaPIC 预测下一块需要哪组低秩补偿，QUESO 按本轮 token 数给 SSD 读取定预算。用无补偿、常驻补偿、按需预取三组分开测补算和等待，再比较相同质量下是否仍省设备内存。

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

<a name="weight-activation--hardware-formats-14"></a>

<a name="weight-activation--hardware-formats-16"></a>

### Weight-Activation & Hardware Formats (20)

先看低精度主路径在哪失效：少数通道或 token 拖累误差、块尺度不能匹配数据分布，还是补偿与阶段切换吃掉收益。

#### 激活异常值拖垮低精度主路径

##### 离群激活该保留高精、迁移还是拆分？

**同题辨析** · 混合精度保留异常列，SmoothQuant 将难度迁到权重，RoMeo 把剩余异常集中到行。记录稀有长提示下高精路径实际比例。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2022 | [GPT3.int8(): 8-bit Matrix Multiplication for Transformers at Scale](https://papers.neurips.cc/paper_files/paper/2022/hash/c3ba4962c05c49636d4c6206a97e9c8a-Abstract-Conference.html) | NeurIPS 2022 | **[problem]** 大模型在规模升高后冒出集中于少数特征维的 activation outliers，朴素 INT8 投影容易失真。<br>**[gap]** 单纯把所有通道缩到同一量化范围，会让普通数值失去分辨率。<br>**[approach]** 用 vector-wise scaling 处理主体，把异常特征列拆出以 FP16 做独立乘法，再合并两路结果。<br>**[evidence]** [NeurIPS 图 1](https://papers.neurips.cc/paper_files/paper/2022/file/c3ba4962c05c49636d4c6206a97e9c8a-Paper-Conference.pdf#page=2) 中 LLM.int8() 在 OPT 至 175B 的四任务零样本均值贴近 FP16，另见[正式补充材料表 6](https://papers.neurips.cc/paper_files/paper/2022/file/c3ba4962c05c49636d4c6206a97e9c8a-Supplemental-Conference.pdf#page=3)，BLOOM-176B 在 8 张 A100-80GB、B=1 下 INT8 与 BF16 分别为 253 与 239 ms/token。<br>**[takeaway]** 该 INT8 模型缩到 3 张卡仍能跑出 247 ms/token，节省卡数和降低单请求时延要分开看。 |
| 2023 | [SmoothQuant: Accurate and Efficient Post-Training Quantization for Large Language Models](https://proceedings.mlr.press/v202/xiao23c.html) | ICML 2023 | **[problem]** 大型 OPT 激活通道的极端值使高效的 W8A8 per-tensor 路径难以保住精度。<br>**[gap]** LLM.int8 的 FP16 异常分支保住精度，却要单独计算并增加执行开销。<br>**[approach]** 沿输入通道做等价重缩放，把激活量化难度挪向可离线处理的权重，再执行 INT8 GEMM。<br>**[evidence]** [图 9](https://proceedings.mlr.press/v202/xiao23c/xiao23c.pdf#page=8) 的单张 A100-80GB、FasterTransformer、OPT-30B、512 token context，FP16 与 SmoothQuant-O3 分别为 186 与 119 ms。<br>**[takeaway]** 这证明了可用的低精度算术路径；context 的单次前向结果不能拿来代替在线服务 ITL。 |
| 2024 | [Atom: Low-Bit Quantization for Efficient and Accurate LLM Serving](https://proceedings.mlsys.org/paper_files/paper/2024/hash/5edb57c05c81d04beb716ef1d542fe9e-Abstract-Conference.html) | MLSys 2024 | **[problem]** 面向大批吞吐压低 W/A 与 KV 位宽时，权重流量和激活计算都会下降，但普通 W4A4 容易让质量退化。<br>**[gap]** W4A16 节省权重搬运但仍以高精度计算，统一粒度 W4A4 则易被异常通道拖累。<br>**[approach]** 把少量异常通道重排后以更高精度处理，其余用按组动态量化，搭配低比特 KV 和 GPU GEMM。<br>**[evidence]** [全文 §5.3.2、图 10](https://proceedings.mlsys.org/paper_files/paper/2024/file/5edb57c05c81d04beb716ef1d542fe9e-Paper-Conference.pdf#page=9)：24 GB RTX 4090、Punica、按 ShareGPT 长度构造的负载，在固定显存下相对 W8A8 吞吐最高 2.5×，包含扩大 batch 的收益；B=8–256 扫描中实线为测量，超容量点复用较小 batch 的 KV 模拟（虚线）。<br>**[takeaway]** 另看表 3 的 Llama-7B，叠加 GPTQ 后再量化 KV 到 INT4，WikiText-2 PPL 从 6.04 回升到 6.16。 |
| 2025 | [COMET: Towards Practical W4A4KV4 LLMs Serving](https://doi.org/10.1145/3676641.3716252) | ASPLOS 2025 | **[problem]** 同一层把普通通道做 INT4、少量异常通道做 INT8 时，较慢分支会拖垮同一个低精度 GEMM 的利用率。<br>**[gap]** W4A16 不消除高精度算术成本，直接混跑两种 tile 也会受到 barrier 和 SM 负载不均影响。<br>**[approach]** W4Ax 为不同精度 tile 重映射 SM，并用流水转换及去固定绑定提高两路利用率，另外对 KV 走低比特路径。<br>**[evidence]** [图 10](https://arxiv.org/pdf/2410.12168v1#page=11) 的 A100-80GB、B=16–256 消融中，LLaMA-3-8B/70B 的朴素 W4Ax GEMM 只达 W4A8 的 1.31×/1.18×，重映射并解除固定绑定后为 1.71×/1.67×。<br>**[takeaway]** 同为 W4 的格式名不解释性能，应读实际混精分块与同步；该消融是 GEMM，不是服务速度。 |
| 2026 | [RoMeo: Mitigating Dual-dimensional Outliers with Rotated Mixed Precision Quantization](https://doi.org/10.1145/3774934.3786419) | PPoPP 2026 (Main Conference) | **[problem]** 4-bit activation 的异常值既可能集中在少量通道，也可能集中在少量 token；只保护通道会漏掉第二种误差。<br>**[gap]** QuaRot 压低通道异常值后，残留的 token 异常仍影响质量，而在线抽取异常 token 会破坏规则的矩阵乘。<br>**[approach]** RoMeo 旋转输入，把剩余异常集中到 token 维；所有行做 INT4，少量异常行另算 INT8 并覆盖结果，以冗余计算换连续布局。<br>**[evidence]** 正文 Table 4：单 RTX 4090、Qwen3-8B TP1、128-token 输入，SGLang 离线 prefill 吞吐对 BF16 在 batch 8 为 0.51×、batch 64 为 1.90×。<br>**[takeaway]** 能保精度的 outlier 路也有调度成本；这里的翻转是 prefill，不是 decode ITL，单层图另见 Fig. 7 与[作者实现](https://github.com/thu-pacman/RoMeo)。 |

#### 共享尺度、编码与硬件支持不匹配

##### 共享尺度与非标准编码怎样适配硬件？

**同题辨析** · ScaleSearch 搜索合法尺度，MacroFit 改变共享范围，MX+ 借最大项的指数位扩展尾数。Grid Games 的 SFP4 与 MXpand 都借用尺度位，前者在 E2M1 乘法后补偏移，后者在乘法前展开到 FP6。要在相同矩阵形状下把补算、展开和装载分别计时。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [MacroFit: Hardware-Efficient Macro Scaling for MXFP4 Quantization](https://arxiv.org/abs/2612.40738v1) | arXiv 2026 (preprint) | **[problem]** MXFP4 的块尺度只能取二的幂，额外的细粒度缩放又需要在点积中途反复重标定。<br>**[gap]** 逐块最小化权重误差会忽略各组误差在同一输出上相互抵消或叠加。<br>**[approach]** MacroFit 按点积误差为每个输出行离线选择 16 个候选因子之一，在 GEMM 尾部只缩放一次。<br>**[evidence]** [表 2](https://arxiv.org/pdf/2612.40738v1#page=6) MI355X、vLLM、Qwen3-8B W4A4、并发 128、8K 输入与 1K 输出，MXFP4 RTN、逐行和每 128 元素缩放分别为 1853.2、1845.0、1741.4 tok/s。<br>**[takeaway]** 逐行吞吐仍低于 RTN 0.44%，[表 1](https://arxiv.org/pdf/2612.40738v1#page=5) 的模拟量化显示逐行改为每 128 列，WikiText-2 PPL 从 13.31 降至 13.19。 |
| 2025 | [MX+: Pushing the Limits of Microscaling Formats for Efficient Large Language Model Serving](https://doi.org/10.1145/3725843.3756118) | MICRO 2025 | **[problem]** FP4 microscaling 让同块少数大值挤占大量普通值的有效尾数，直接格式转换误差明显。<br>**[gap]** 为整个块加位耗掉带宽，而把个别项丢回高精度标量核又可能抵消低位收益。<br>**[approach]** MX+ 用块内绝对值最大项的指数位扩展尾数，每块另存 8 bit 位置索引，并设计识别该项和修正点积的硬件（图 7、9）。<br>**[evidence]** [表 7](https://jungi-lee.github.io/assets/pdf/micro25-mx_plus.pdf#page=11) 的 Llama-3.1-8B 直接转换，MXFP4+、Atom INT4+INT8 和 BF16 的 WikiText-2 PPL 分别为 7.22、7.43 和 6.27。<br>**[takeaway]** [§5.1](https://jungi-lee.github.io/assets/pdf/micro25-mx_plus.pdf#page=6) 在 RTX 5090 上用 CUDA core 补算会比只用 MX 块的矩阵乘慢逾 5 倍，改造硬件的估计另计。 |
| 2026 | [Search Your Block Floating Point Scales!](https://proceedings.mlsys.org/paper_files/paper/2026/hash/633b0e871a48d542280c3ad03928e60d-Abstract-Conference.html) | MLSys 2026 | **[problem]** 块浮点 shared scale 的离散指数既决定裁剪也决定低幅值的可分辨率，absmax 并不保证模型误差小。<br>**[gap]** 最近于绝对最大值的标度只保护极端值，忽略了相邻合法指数可能使块内误差更低。<br>**[approach]** ScaleSearch 在合法候选中按误差选尺度；完整的 ScaleSearchAttention 另做去相关变换、幅值压缩和混精 KV。<br>**[evidence]** [表 3](https://proceedings.mlsys.org/paper_files/paper/2026/file/633b0e871a48d542280c3ad03928e60d-Paper-Conference.pdf#page=10) 在 Llama-3.1-70B 上模拟 FP4 attention，WikiText-2 PPL 从 3.4000 降到 3.3441（仅加搜索），整套方案才到 2.6348（约降 22%）。<br>**[takeaway]** [图 9](https://proceedings.mlsys.org/paper_files/paper/2026/file/633b0e871a48d542280c3ad03928e60d-Paper-Conference.pdf#page=11) 的 SageAttention3 加搜索在 32K causal 核最高保留 97.5% 吞吐，同页表 6 的独立 FP32→NVFP4 量化时间却增至 1.27–1.74 倍。 |
| 2026 | [Grid Games: The Power of Multiple Grids for Quantizing Large Language Models](https://neurips.cc/virtual/2026/poster/153337) | NeurIPS 2026 (Poster) | **[problem]** 同一个 4-bit 数值网格难以拟合中心偏移不同的小块。<br>**[gap]** 换尺度只改变间距，自由学习的多套网格又不能直接交给 NVFP4 Tensor Core。<br>**[approach]** 逐块选网格，SFP4 用尺度字节的两位选原 E2M1 或正负平移版本，主乘法后按激活组和补回偏移。<br>**[evidence]** [作者稿表 3、10](https://arxiv.org/pdf/2605.12327v1#page=19) 中 Qwen3-8B、W4A4、g16 九任务均分从 NVFP4 的 72.77% 升到 SFP4 的 73.05%。另测 RTX 5090、M=4096、N=K=5120，含激活量化的 NVFP4 用 0.2068 ms，SFP4 用 0.3199 ms。<br>**[takeaway]** 额外开销 54.7% 来自未完全融合的实现。[量化脚本](https://github.com/IST-DASLab/GridGames/blob/6384327d466f2f60bc01d5f9974bc102a6868a1d/scripts/grid_games.sh#L22-L36)能配置候选网格，不能据此推断服务吞吐。 |
| 2026 | [Extracting a Bit More from Microscaling Formats](https://arxiv.org/abs/2612.45276v1) | arXiv 2026 (v1 preprint) | **[problem]** MXFP4 的 16 个数值限制了重建精度，直接存 MXFP6 又多读权重。<br>**[gap]** 统一用更宽的格式会放弃四位存储的容量优势，逐块展开到更高精度也有成本。<br>**[approach]** MXpand(4,6) 借尺度的 1 bit 在两套 E2M3 码本中选择，解码时在 tile 内展开四位索引，大矩阵可先展开到 workspace 再做 MXFP6 GEMM。<br>**[evidence]** [图 5 及 §5.1](https://arxiv.org/pdf/2612.45276v1#page=8) 单 MI355X、SGLang v0.5.21、Llama 3.1 70B、1024 入 1024 出，同并发下输出吞吐为 MXFP6 的 1.01–1.04 倍、MXFP4 的 0.87–0.91 倍。<br>**[takeaway]** 相对 MXFP6 的 TTFT 还增至 1.02–1.22 倍，先确认设备有相应 FP6 算术，再计展开和工作区。 |

##### 低位编码如何还原为乘法操作数？

**同题辨析** · Quantix 以三位索引还原 FP16（全文待核），Chiral 按组选择重建格点，TWLA 把三值打包，eTorch-QNN 将块尺度移到激活侧。记录索引、尺度与对齐后的字节，再看查表、解包和乘法是否同核完成。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [High-Throughput Non-Uniformly Quantized 3-bit LLM Inference](https://doi.org/10.1145/3774934.3786423) | PPoPP 2026 | [full-text pending] Quantix 的 3 bit 是非均匀**权重索引**，不是 INT3×INT3。[CUDA 内核](https://github.com/yuang-chen/Quantix-PPoPP26/blob/742268af54eb02ef72d9ebee182276645048bb2f/quantix/csrc/include/core/compute_mma_fp3.cuh#L97-L132)分开读取 1-bit 与 2-bit 位段，查表还原 FP16 后做 MMA。[PyTorch 入口](https://github.com/yuang-chen/Quantix-PPoPP26/blob/742268af54eb02ef72d9ebee182276645048bb2f/quantix/csrc/fpx_linear.cu#L370-L416)注释把 `_scales` 写成每输出通道一个值，但 [3-bit 核](https://github.com/yuang-chen/Quantix-PPoPP26/blob/742268af54eb02ef72d9ebee182276645048bb2f/quantix/csrc/include/kernel/gemm_3bit_reg.cuh#L9-L30)按[每行 8 个 FP16 中心值](https://github.com/yuang-chen/Quantix-PPoPP26/blob/742268af54eb02ef72d9ebee182276645048bb2f/quantix/csrc/include/kernel/gemm_3bit_reg.cuh#L124-L131)读取；只算索引和码本，输入宽度 K 时每权重占 `3 + 128/K` bit。[PPoPP 摘要](https://ppopp26.sigplan.org/details/PPoPP-2026-papers/13/High-Throughput-Non-Uniformly-Quantized-3-bit-LLM-Inference)中 L40 的核级对照是 FP16 cuBLAS，端到端对照另为量化系统，不能把两种倍率连乘。<br>**待核问题** [启动器](https://github.com/yuang-chen/Quantix-PPoPP26/blob/742268af54eb02ef72d9ebee182276645048bb2f/quantix/csrc/fpx_linear.cu#L161-L216)只对激活行数 N 分桶，要求输出宽度 M、输入宽度 K 分别按 256、64 对齐；论文的端到端对照如何处理不对齐层、是否计入转换成本？ |
| 2026 | [Chiral: A 3.5-Bit Mirrored-Coset Format and Microarchitecture for Low-Bit LLM Inference](https://arxiv.org/abs/2612.42837v1) | arXiv 2026 (v1 preprint) | **[problem]** 小批解码想把权重压到 4 bit 以下，普通三位标量只有八个重建值。<br>**[gap]** 扩大码本可保质量，但逐权重增加索引位或查表会增加访存与解包成本。<br>**[approach]** Chiral-3.5 每 8 个权重共选一行镜像码本，每 32 个三位索引再加 1 B 选择信息和 1 B 尺度，合计 14 B。<br>**[evidence]** [表 VI](https://arxiv.org/pdf/2612.42837v1#page=12) 的 RTX 4090、Qwen2.5-7B、L=1024、在线分块 A8，Chiral 对 IQ3-S 在 B=1 为 154.79 对 143.95 tok/s，B=4 为 515.74 对 516.43 tok/s。<br>**[takeaway]** B=4 已无吞吐优势，RTX 5090 同表还混用中位与高分位时延，另列的 28 nm 单元估计不能替代 GPU 测量。 |
| 2026 | [TWLA: Achieving Ternary Weights and Low-Bit Activations for LLMs via Post-Training Quantization](https://proceedings.mlr.press/v306/zhao26bi.html) | ICML 2026 | **[problem]** ternary 权重加低位激活会复合误差，单独调好 W1.58 还不够让 W1.58A4 可用。<br>**[gap]** 直接用普通低位激活标度处理异质通道，或只对权重做轮换，通常难兼顾两侧失真。<br>**[approach]** 用 E2M-ATQ 拟合三值权重，配合 Kronecker 旋转，按相邻层的误差相互作用分配激活位宽，A4 是平均预算，权重打包时每 5 个三值共用 1 B。<br>**[evidence]** [§4.4 图 3b](https://raw.githubusercontent.com/mlresearch/v306/main/assets/zhao26bi/zhao26bi.pdf#page=9) 报告 RTX A6000、llama.cpp、LLaMA2-13B、B=4、128 入 256 出，TWLA 为 86.35 tok/s，FP16 与 QuaRot W2A4 为 23.70 与 66.42。<br>**[takeaway]** 作者公开的 [PPL/QA 脚本](https://github.com/Kishon-zzx/TWLA/blob/805cbb9887c66fb894f88935e2bcfd5399f384a5/run_twla.py#L609-L634) 用[激活伪量化](https://github.com/Kishon-zzx/TWLA/blob/805cbb9887c66fb894f88935e2bcfd5399f384a5/quantize/quantizer.py#L97-L122)后还原浮点值，不能复现该吞吐；需另核对 llama.cpp 版本、打包格式和实际算子。 |
| 2026 | [eTorch-QNN: An Open and Extendable Low-Bit LLM Deployment Framework with ExecuTorch and QNN on Qualcomm NPUs](https://arxiv.org/abs/2612.40642v1) | arXiv 2026 (v1 preprint) | **[problem]** 在 Qualcomm NPU 上执行分块 FP8 Linear，尺度读取和部分和写回可能抵消少搬权重的收益。<br>**[gap]** 直接逐块重标定输出会打断累加，W4 查表路径也不能直接消费 E4M3 权重。<br>**[approach]** eTorch-QNN 离线为 HMX 打包 E4M3 和尺度，双缓冲搬入 TCM，由 HVX 缩放激活，HMX 跨输入维累加，输入输出仍为 FP16。<br>**[evidence]** [图 4、表 3](https://arxiv.org/pdf/2612.40642v1#page=11) 的 SA8797、Qwen3.5-0.8B、CL512、五套图文任务各 20 条，文本 Linear 从原生 QNN FP16 换成 FP8 后均速 26.42→28.18 tok/s，端到端均时 17.12→15.83 s。<br>**[takeaway]** 百例均分 65%→66% 只差一题，不能据此主张质量提升，表 2 的 W4A16 多进程吞吐另算。 |

##### 稀疏乘法何时胜过低位稠密乘法？

**同题辨析** · 在相同设备和最低可用稠密精度下，先固定权重比较稀疏与稠密布局，再计入重训预算与任务损失。硬件稀疏模式改变时需重做质量对照。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [Is 2:4 Sparsity Still Worth It? Semi-Structured Sparsity versus Quantization in LLM Inference](https://arxiv.org/abs/2610.28947) | arXiv 2026 (preprint; Oct 22 announcement) | **[problem]** 硬件已支持低比特 dense 时，2:4 是否仍值取决于稀疏索引、可执行格式与训练后的真实质量。<br>**[gap]** 只把非零值计入位宽会高估稀疏；在 NVFP4 上实际支持的配对掩码也比独立选元素更受限。<br>**[approach]** 将索引计入存储并按硬件最低算术精度对照，再用 retraining 与 dense/sparse 同权重试验隔离收益。<br>**[evidence]** [§6 表 5](https://arxiv.org/pdf/2610.28947v1#page=9) 单 H100、vLLM、64 条 2048-token 提示，dense Llama-3.1-8B 与重训的 2:4 Sparse-Llama 在 FP8 下 prefill 为 58.9 与 74.6 千 tok/s，BF16 下为 41.4 与 40.7 千 tok/s，GSM8K 差异均不显著。<br>**[takeaway]** FP8 下的收益在 BF16 下消失，Blackwell 稀疏 FP4 又要求成对 4:8，作者在给定重训预算内未恢复质量。 |

##### 位翻转后应怎样保护共享尺度？

**同题辨析** · 分别翻转权重位和尺度位。把分组大小与尺度格式分开消融，并单列掩码及元数据的保护成本，才能判断容错来自哪一项。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [FR-FP4: Designing a Fault-Resilient FP4 Quantization for LLMs](https://arxiv.org/abs/2612.15379) | arXiv 2026 (v2 preprint) | **[problem]** FP4 权重发生位翻转时，共享尺度使各行承受的数值风险不同。<br>**[gap]** 所有行统一缩小分组会增加元数据，统一大组又让异常行缺少保护。<br>**[approach]** 假设分组元数据受保护，普通行每 64 个值共享 E4M3 尺度，离群行缩至 16 个值并换用 FP16 尺度。<br>**[evidence]** [表 1](https://arxiv.org/pdf/2612.15379v2#page=6) 的 Llama-3.1-8B 对 3% 权重注入位翻转，10 次试验中 WikiText-2 PPL 相对各自无故障基线的倍率为统一 E4M3 的 15.98±1.07 对 FR-FP4 的 4.64±0.56。<br>**[takeaway]** 分组和尺度精度同时改变，不能单独归功于 FP16；注入比例也不是设备故障率。 |

#### 误差补偿与阶段专用算术的成本

##### 残差补偿或阶段专用精度要额外花多少计算？

**同题辨析** · MiLo 分配专家补偿预算，BiLoCo 把二值修正并入乘法尾部，ResServe 可改变 prefill 补偿比例。三者先固定同一补偿档比较质量和时延。分阶段权重另需计入加载与交接，用短提示检验加载成本能否摊薄。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2025 | [MiLo: Efficient Quantized MoE Inference with Mixture of Low-Rank Compensators](https://proceedings.mlsys.org/paper_files/paper/2025/hash/9032e5c9ec394ce768a2fa9bdc56af6c-Abstract-Conference.html) | MLSys 2025 | **[problem]** MoE 异构 expert 的量化误差不均一，统一 W3 对部分 expert 的损伤过大。<br>**[gap]** 统一 rank 纠错会浪费预算，通用 W4A16 后端也不会自动执行带 INT3 残差的权重。<br>**[approach]** 对各 expert 分配不同低秩补偿预算，把补偿器本身也做低位宽，并融合反量化与 GEMM。<br>**[evidence]** [§4.3.1 表 7](https://proceedings.mlsys.org/paper_files/paper/2025/file/9032e5c9ec394ce768a2fa9bdc56af6c-Paper-Conference.pdf#page=10) 的 A100-40GB、Mixtral-8×7B，B=32 时 MiLo INT3 g64 与 MARLIN INT4 的端到端延迟比为 0.113/0.145≈0.78，B=1 与 GPTQ3bit 持平（原表未标时间单位）。<br>**[takeaway]** 这里 MARLIN 另算非对称零点，GPTQ3bit 只支持 B=1，不能将比值完全归因于补偿器或位宽。 |
| 2026 | [Disaggregated Quantization: Specializing LLM Prefill and Decode](https://arxiv.org/abs/2609.26333) | [ICLR 2027 · Accept](https://openreview.net/forum?id=pBIUl16cPA&noteId=R1S7tfxZYp) | **[problem]** 长 prompt 的 prefill 算力重而逐 token decode 的权重读流量重，统一权重精度无法同时擅长两阶段。<br>**[gap]** 只选 decoder 友好的极低位权重不利用 prefill 算术，统一较高位又增加 decode 搬运。<br>**[approach]** 提供不同阶段的量化工件，高效 NVFP4 prefiller 对接低位 weight-only decoder，并对齐阶段间状态。<br>**[evidence]** [图 1 及正文](https://arxiv.org/pdf/2609.26333v1#page=9) 的 DGX Spark、llama.cpp、Qwen3.8-27B、8K 提示，保留 IQ1_S decode，从 SSD 调入 NVFP4 做 prefill，TTFT 从全程 IQ1_S 的 12.27 s 降到 6.90 s。<br>**[takeaway]** 4K–32K 的加速为 1.38–1.78×，更短提示下 SSD 加载反使首 token 变慢，另需检查两套权重的 KV 兼容性。 |
| 2026 | [BiLoCo: Binary Low-Rank Corrections for Post-Training Quantization](https://arxiv.org/abs/2610.32243) | [NeurIPS 2026 · Poster](https://neurips.cc/virtual/2026/poster/149418) · Oct 23 稿 | **[problem]** FP4 权重 GEMM 的误差需要残差补偿，但增加全精度低秩矩阵会吞掉显存和额外访存。<br>**[gap]** 低秩补偿在既定存储预算中常只能选低 rank；独立重计算又把优势消耗在 kernel 启动与流量。<br>**[approach]** 用二值低秩修正，把加减式补偿融合到 FP4 GEMM epilogue，换取更高可负担 rank。<br>**[evidence]** [表 5](https://arxiv.org/pdf/2610.32243v1#page=9) 的 B300、K=N=5120、M=1 下，rank 16–512 单次内核为 6.17–6.49 µs，比同轮 padded FP4 GEMM 多 6–11%。<br>**[takeaway]** M=16、rank 512 时延迟已达基线的 3.04 倍，表 2 同预算质量与单核成本需分别比较。 |
| 2026 | [ResServe: Accurate and Efficient FP4 LLM Inference with Residue Compensation](https://arxiv.org/abs/2611.08713) | arXiv 2026 (Nov 5 preprint) | **[problem]** W4A4 追求吞吐时会累积低位误差，统一回退 W4A8 又让不同阶段和请求不必要地支付成本。<br>**[gap]** 只用一个量化档无法在 TTFT、质量与 decode 带宽之间针对性分配预算。<br>**[approach]** M-Ext 与 ResAttn 将残差并入可选执行路径，对 prefill 激活选择性使用；基础 FP4 路径仍可单独运行。<br>**[evidence]** [表 1](https://arxiv.org/pdf/2611.08713v1#page=9) 的 B200、vLLM、Qwen3-8B、8192 入 256 出、Poisson 1 req/s，NVFP4 W4A4 到 ResServe（prefill ratio=0）的请求延迟从 840.48 增至 868.76 ms。<br>**[takeaway]** [表 7、9](https://arxiv.org/pdf/2611.08713v1#page=23) 同一 NVFP4 配比的 LCB Hard350 pass@1 从 24.29% 升至 35.14%，改为 0.25 时延迟另为 881.35 ms。 |

<a name="mixed-precision--bit-allocation-8"></a>

### Mixed Precision & Bit Allocation (12)

区别位宽映射、运行时选档、跨存储层按需恢复：三者的成本分别落在算术、切换和读路径。

#### 任意位宽如何映射到真的有利的算术路径

##### 任意位宽如何转成硬件能执行的乘法？

**同题辨析** · Kameleo 从串行累加截取候选，ADAngel 按形状派发，MixLLM 重排高精列，DartMoQP 合并同位宽微专家，ULMoE 让 64 个专家权重的尺度元数据共用一个 32 位字。把名义位宽换算成实际读量与启动次数。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [ULMoE: Algorithm-System Co-design for Efficient Ultra-Low-Bit MoE Compression and Serving](https://openreview.net/forum?id=wcQVK7UR0H) | [ICLR 2027 · Accept](https://openreview.net/forum?id=wcQVK7UR0H&noteId=hc63X2rNzy) | **[problem]** 稀疏路由使每个专家收到的行数较少，权重读取在较大服务批量下仍限制分组矩阵乘。<br>**[gap]** 超低位表示如果需要不规则查表或额外解码，容量下降未必能转成吞吐。<br>**[approach]** ULMoE 为专家分组矩阵乘设计两级整数尺度，每 64 个权重的元数据合并成对齐的 32 位字，连同权重平均 2.5 bit。<br>**[evidence]** [匿名稿 图 9](https://huggingface.co/datasets/ngocquanofficial/iclr2027-submissions/resolve/063d1e8e2404221fee796fbeb90058763265818e/pdfs/w/wcQVK7UR0H.pdf#page=18) 双 RTX PRO 6000、Qwen3-235B TP2、输入 122–130、输出 1024，离线 batch 128 时 GPTQ-Int4 与 ULMoE 分别为 1901 和 2376 tok/s。<br>**[takeaway]** Int4 到 B=209 为 2379 tok/s，ULMoE 到 B=256 为 3156 tok/s；等批的 1.25×、各自容量上限与在线 30 tok/s/user 的包络比 1.93× 口径不同。 |
| 2026 | [Kameleo: In-Situ Activation-Precision Selection for Bit-Serial LLM Accelerators](https://arxiv.org/abs/2611.25971) | arXiv 2026 (Nov preprint) | **[problem]** bit-serial GEMM 的时间随激活尾数位数上升，但各层可接受的截断幅度不同。<br>**[gap]** 固定每层位宽的离线配置不能直接利用当前输入在执行时暴露的误差信号。<br>**[approach]** 同一次 bit-serial 累加沿途采集多个截断候选，用完整累加值作对照选择后续使用的尾数长度。<br>**[evidence]** [图 2b](https://arxiv.org/pdf/2611.25971v1#page=3) 在 WikiText-2 上扫容差 0.15–0.6，Llama2-13B、Llama3.1-8B、Qwen2.5-7B 和 Yi1.5-34B 的 prefill MXU 周期相对 W4A16 缩短 1.91–2.83 倍。<br>**[takeaway]** 四模型的 PPL 增幅均不超过 1% 只验证到容差 0.32，不能将上端倍率当等质量点，周期来自解析计数及 RTL 仿真。 |
| 2026 | [ADAngel: Accelerating Arbitrary-Precision Quantized LLMs with Adaptive Computing Mapping](https://www.usenix.org/conference/osdi26/presentation/liu-yao) | OSDI 2026 | **[problem]** 任意 W/A 位宽无法直接映射到固定形状的 Tensor Core，最优拆法随矩阵 M 改变。<br>**[gap]** 总向上补到 INT8 浪费算术，逐 bitplane 执行又让中间值与 launch 开销放大。<br>**[approach]** 离线在目标设备上测量候选实现，运行时按矩阵形状查派发表，在 bitwise、分解与填充等算术路径中选择。<br>**[evidence]** [§6.4 图 12–13](https://www.usenix.org/system/files/osdi26-liu-yao.pdf#page=13) 的 A100-80GB、Llama-3-8B，对 QServe W4A8KV4 报告 TTFT 加速 2.12×、TPS 提高至 1.72 倍，分别扫 B=1/4 下的提示长度与 64/512 token 提示下的批量。<br>**[takeaway]** 两个指标来自不同扫描，Jetson AGX Orin 未能运行 QServe，不能沿用 A100 的对照。 |
| 2026 | [MixLLM: LLM Quantization with Global Mixed-precision between Output-features and Highly-efficient System Design](https://proceedings.mlsys.org/paper_files/paper/2026/hash/a66caa1703fe34705a4368c3014c1966-Abstract-Conference.html) | MLSys 2026 | **[problem]** 按输出 feature 灵敏度分配比特可比统一 W4 更保质，却容易生成难执行的混精形状。<br>**[gap]** 散落的高精度元素若靠稀疏 kernel 补算，会牺牲 Tensor Core 利用率。<br>**[approach]** 全模型联合选高精输出通道，先重排成连续分区，分区共用 A8 输入，用融合 GPU kernel 处理不同权重位宽。<br>**[evidence]** [MLSys §§4.1、4.3](https://proceedings.mlsys.org/paper_files/paper/2026/file/a66caa1703fe34705a4368c3014c1966-Paper-Conference.pdf#page=8) 报告单 A100、vLLM、B2、1000 入/1000 出下 W4.4A8 输出吞吐为 FP16 的 1.41×，但模型清单写 Mistral 7B v0.3，测速段写 Mixtral-7B。<br>**[takeaway]** [作者基准脚本补丁](https://github.com/microsoft/MixLLM/blob/00263510f9760d3a1d958a388e0e7c25961a7d59/vllm_v0.9.0_patch/0003-add-more-benchmark-results.patch#L20-L71) 测的是 Qwen2.5-7B，且只给 10% INT8 权重组加 `--enforce-eager`；复测要对齐执行模式，不能把 1.41× 归给 MoE。 |
| 2026 | [DartMoQP: A Unified Framework for Mixed-Precision Quantization and Pruning of Mixture-of-Experts Models](https://arxiv.org/abs/2612.18252) | arXiv 2026 (v1 preprint) | **[problem]** MoE 权重只剩一两位预算时，剪掉部分神经元和给保留部分多分一位要共同决策。<br>**[gap]** 先剪后量化会锁死分配，任意混排又会把一次专家计算拆成许多小核。<br>**[approach]** 把剪枝作为 0 bit 候选，按重建损失做动态规划，排序后把同位宽的微专家合并成连续块再执行。<br>**[evidence]** [附录 A.2](https://arxiv.org/pdf/2612.18252v1#page=13) 的单张 32 GB 消费卡、Qwen3-30B-A3B、B=1，1 和 2 bpw 原型最佳生成速度分别为 14.2 与 13.2 tok/s，仍低于统一 FP8 的 16.5 tok/s。<br>**[takeaway]** 对照[作者另测的整模开销](https://github.com/zzningxp/DartMoQ/blob/91d0f499b8014b1b571fb37cbfb44c9f501d9321/roadmaps/inference_bench_1031.md#L27-L36)，名义 1/2 bpw 含元数据和未量化部分后为 1.695/2.626，不宜按权重位宽线性推算速度。 |

#### 用实时预算决定哪些权重值得保留精度

##### 运行时如何把额外位宽分给重要权重？

**同题辨析** · PagedWeight 决定为 KV 释放哪些权重页。另两篇出自同组：[Context-Aware §8](https://arxiv.org/html/2610.15640v3#S8) 与 [Price of Precision A10.5](https://arxiv.org/html/2610.15629v3#A10.SS5) 的流式换权峰值 3.23→2.35 GB 只算一份证据。前者看何时切档、能否升回去，后者看换核后是否还该用低位。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [PagedWeight: Efficient MoE LLM Serving with Dynamic Quality-Aware Weight Quantization](https://arxiv.org/abs/2607.16184) | arXiv 2026 (preprint) | **[problem]** MoE 中请求、token 与被路由 expert 对低位误差的敏感度不同，统一 bit 预算会浪费显存或损伤质量。<br>**[gap]** 静态混精即使选对了敏感专家，也不能随 KV 压力回收或补回权重页。<br>**[approach]** 按请求的 KV 块占比汇总路由与 prompt 信号，结合离线灵敏度，优先移出每释放一字节预计损失最小的专家位平面，恢复时先回迁再提高位宽。<br>**[evidence]** [表 2–4](https://arxiv.org/pdf/2607.16184v1#page=9) 中 Qwen1.5-MoE-A2.7B 在 RTX 6000 Ada 上的 LongBench 三项均分，9.86 GB 时为 17.0% 对 APL-3bit 的 12.2%（9.40 GB），约 15 GB 时为 16.8% 对 APL-6bit 的 17.0%。<br>**[takeaway]** 长度 2048、B4、同占 12.28 GB 时，394.8 对 404.1 tok/s 比的是统一量化；要隔离动态迁页，另看关闭迁页的静态混精消融（C4 困惑度 10.06→10.33）。 |
| 2026 | [Context-Aware Precision Scheduling for Small Language Models](https://arxiv.org/abs/2610.15640) | arXiv 2026 (preprint; Oct 11) | **[problem]** context 拉长后 attention 与 KV 时间侵蚀 decode deadline，短 prompt 上选出的静态权重档可能失效。<br>**[gap]** 按模型字节估时会忽略格式不同所走的 kernel，而永久采用最终低位档会提前损失质量。<br>**[approach]** 按上下文长度预排逐组权重切换，沿用 KV；[流式预取](https://arxiv.org/html/2610.15640v3#A6.T1)能重新载入高精度副本，只在原地降位则无法恢复已丢的信息。<br>**[evidence]** [表 A3.4](https://arxiv.org/pdf/2610.15640v3#page=17) 的 Radeon 780M、Llama-3.2-1B、两段留出文本、16K 上下文、77 ms 目标，动态方案与固定 Q8 的单步 P99 为 72.86/85.18 ms，KL 为 0.00574/0，达标率为 99.7%/83.1%。<br>**[takeaway]** 同一 16K 实验把最终低位组合从第一步用到底，p99 还能降至 70.66 ms，但 KL 升至 0.03785；动态换档买的是质量与 deadline 的折中，不是全局最快。 |
| 2026 | [The Price of Precision: A Calibrated Cost Model for Mixed-Precision LLM Serving](https://arxiv.org/abs/2610.15629) | arXiv 2026 (preprint; submitted Oct 11) | **[problem]** 跨后端用平均位宽直接预测 TTFT 或 TPOT 会漏掉 attention、固定开销和格式对应的 kernel。<br>**[gap]** 相同字节数的配置不保证相同延迟，某些更低位路径在 prefill 甚至更慢。<br>**[approach]** 从少量实测拟合分阶段、分组且随 context 变化的代价，加入预算求解后再运行混精配置。<br>**[evidence]** [表 A7.2](https://arxiv.org/pdf/2610.15629v3#page=29) 的 MI355X、Qwen3-4B、B=8，块缩放 FP8 对 BF16 的 decode 时延比从默认 vLLM Triton 的 2.22 降到调优 AITER Triton split-K 的 0.81，后者 prefill 仍为 1.21。<br>**[takeaway]** 换核要重估时间，均值也不保尾部：[表 A10.1](https://arxiv.org/html/2610.15629v3#A10.T1) 的 Radeon 780M、Llama-3.2-1B 上，校准与按字节估时的方案各测 4,608 步，均值 38.4/39.4 ms、KL 0.0066/0.0101，超过 60 ms 却有 13/7 步。 |

#### 在不同存储层和上下文按需购买精度

##### 怎样按层级带宽和上下文动态取精度？

**同题辨析** · StrataFlux 让细化位留在慢层，Coffee 在 GEMM 与 KV 读路径上选择精度。先固定可运行批次与读取比例，再提高上下文长度，看节省的读取时间能否覆盖恢复与判定成本。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [StrataFlux: Memory-Hierarchy-Native Low-Bit LLM Inference](https://arxiv.org/abs/2611.08363) | arXiv 2026 (Nov 5 preprint) | **[problem]** 单一低位 resident 权重或 KV 在容量紧张时可装下模型，但最敏感的请求遇到难例会掉质量。<br>**[gap]** 把全部高精度副本也常驻显存会丢掉可服务容量；同步搬运全部修正同样会破坏 decode。<br>**[approach]** 显存保留低位主体，把细化位放在更低存储层，只选择少量权重或 KV 并异步恢复。<br>**[evidence]** [表 A39](https://arxiv.org/pdf/2611.08363v1#page=34) 的 PG-19 128K、KVQuant 2-bit + 1% outliers，按两 token 一组取回 1/128 的细化数据、K/V 各补 4 bit，Llama-3.1-8B-Instruct 的 PPL 从 11.71 降至 10.46，Qwen3-8B 从 14.40 降至 13.07。<br>**[takeaway]** 应同时复测 fetch fraction、链路和 PPL；离线质量对照不是无限并发服务吞吐。 |
| 2026 | [Elastic Precision: Software-Hardware Co-Design of a Mixed-Precision Architecture for Long-Context LLM Inference](https://arxiv.org/abs/2611.00915) | arXiv 2026 | **[problem]** 长上下文 decode 读 KV 的代价占比上升，统一低位又会在重要 token 和乘法中放大误差。<br>**[gap]** 固定精度不会随着上下文和访问分布改变；短上下文额外元数据还可能挤掉可用 batch。<br>**[approach]** Coffee 将逐 GEMM 精度选择与 KV 混精读取及低重要性 V 跳读共同设计到专用数据通路。<br>**[evidence]** [表 3](https://arxiv.org/pdf/2611.00915v1#page=10) 的 PG-19、Llama-3.1-8B、114K 入 5K 出，288 颗加速器的建模吞吐为 Coffee 17960 tok/s（B=119）对 PLENA 7030 tok/s（B=147）。<br>**[takeaway]** 两者取各自最大可用批次，1.4K 入 0.2K 出、同为 B=4096 时能效反为 140.07 对 146.81 tok/J，4 张 B200 的实测是另一组。 |

##### 突发负载下应合并缓存池还是降低精度？

**同题辨析** · 某种格式频繁逐出而其他池空闲时，先用 Allotrope 的合池消融检查静态分区。总容量或步时仍超限时，再看 Downshift 降位与回验，观测抢占率、未提交输出和 SLO 达标率。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [Downshift: Workload-Adaptive LLM Serving with Dynamic KV Precision](https://arxiv.org/abs/2612.18060) | arXiv 2026 (v2 preprint) | **[problem]** 突发期间请求入场后仍会增长，KV 池可能在解码中途耗尽。<br>**[gap]** 仅在准入时限流预知不了增长，固定低精度又让轻载请求也承担质量损失。<br>**[approach]** 把嵌套 INT8 的低位独立成块，按缺页或步时压力释放到 INT4/K4V2，同一图通过逐页描述符读混合精度。<br>**[evidence]** [表 2b](https://arxiv.org/pdf/2612.18060v2#page=11) 的单 RTX PRO 6000、Qwen3-8B、Azure Code 中档负载、KV 池限至 70%，在内存控制上加时延控制，TTFT≤2 s 且平均 TPOT≤100 ms 的请求占比从 65.2% 升到 89.2%，抢占 483→199。<br>**[takeaway]** 此消融只检验何时降位，若需逐 token 匹配 INT8 还要按 §3.5 缓发并回验，持续过载时可能没有空闲算力。 |
| 2026 | [Unifying Mixed-Precision KV Cache Policies for LLM Serving with Allotrope](https://arxiv.org/abs/2612.14202) | arXiv 2026 (v1 preprint) | **[problem]** 多轮服务把同一模型的历史分成不同格式，各格式的容量需求随会话变化。<br>**[gap]** 按格式均分内存会一池满而另一池空，每步全量还原还会抵消压缩收益。<br>**[approach]** 虚拟页表把异构页映射到共享 slab，按查询量选择融合读取或还原后调用原生 attention，再合并分段结果。<br>**[evidence]** [§7.5 图 13a](https://arxiv.org/pdf/2612.14202v1#page=12) 的 RTX PRO 6000、Qwen3-32B-FP8、18 会话，在组合 attention 上加共享池，TriAxialKV 命中率从 40.4% 升到 93.8%、吞吐 3.17×，DiffKV 从 32.3% 升到 39.5%、吞吐 1.12×。<br>**[takeaway]** TriAxialKV 的 2-bit 页占缓存的 79.2% 却只分到约三分之一容量，DiffKV 合池后工作集仍溢出，先区分分区浪费与总容量不足。 |

<a name="kv-cache-quantization-9"></a>

<a name="kv-cache-quantization-11"></a>

### KV Cache Quantization (17)

区分压缩驻留字节、每步实际读流量、低位 attention 算术与容量改变后的排队。视频和扩散模型单独比较。

#### 让低位历史 KV 的容量收益真正落到执行

##### KV 容量下降能否减少每步读取时间？

**同题辨析** · Oaken 评估专用硬件，JanusQuant 处理运行时异常，BitDecoding-FP4 只读稀疏 MLA 选出的历史。对照 SAW-INT4、BiTonic、SealKV 和 KV-Kashin 时先固定读集、页池与 batch，再拆开写入、转换和 attention。早期按轴与旋转位置的选择见 [KIVI、KVQuant](kv-cache-memory.md#位宽怎样随通道位置或用途变化)。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2025 | [Oaken: Fast and Efficient LLM Serving with Online-Offline Hybrid KV Cache Quantization](https://doi.org/10.1145/3695053.3731019) | ISCA 2025 | **[problem]** 高并发解码的历史 KV 容量和带宽都吃紧，离线固定异常值范围又难贴合当前 KV。<br>**[gap]** 在线逐细粒度 KV 分类开销高，而把所有 channel 一律降到同位宽会损伤准确性。<br>**[approach]** 离线校准阈值，在线把 KV 分到内、中、外三组，内外用 5 bit、中间用 4 bit，定制 attention 数据通路直接读取稠密数据和稀疏例外。<br>**[evidence]** [ISCA §4.5、Fig. 11](https://jongse-park.github.io/files/paper/2025-isca-oaken.pdf#page=11) 的 Llama 2、OPT、Mistral 和 Mixtral 六模型，1K 入、1K 出、B=256，Oaken-LPDDR ASIC 模拟吞吐平均为 A100 上 vLLM 的 1.79×、QServe 的 1.58×。<br>**[takeaway]** 不要把定制 ASIC 的结果当同 GPU 换一个 KV dtype 就能达到的收益。 |
| 2026 | [JanusQuant: Accurate and Efficient 2-bit KV Cache Quantization for Long-Context Inference](https://doi.org/10.1145/3774934.3786428) | PPoPP 2026 | **[problem]** 长上下文 decode 想把历史 KV 压到 2 bit，但跨请求变化的异常值和近期 token 的舍入误差会伤害生成。<br>**[gap]** KIVI 类近期 FP16 缓存若反复拼接整块张量，就会引入复制；量化值若先完整展开再算 attention，又增加中间流量。<br>**[approach]** RtSmooth 在运行时平滑异常值，校准筛小 absmax 候选通道；环形缓冲保留近期高精度块，融合 attention 一次处理近期和旧的 2-bit 历史。<br>**[evidence]** 正文 §4.2–4.3、Table 2/Fig. 13：Llama2-7B-32K 的 LongBench 八项均分 47.72（FP16 48.18）；另一组单 A100-40GB、同输出长度的 Vicuna-7B/13B 工作负载总 GPU 时间对 FA2 分别加速 1.52×/1.70×。<br>**[takeaway]** prefill 仍用原精度 KV，优势主要在 decode；Fig. 12 虚线含 OOM 外推，不宜拿峰值当逐点实测，[作者实现](https://github.com/sunchengyu1111/JanusQuant)可核对。 |
| 2026 | [SAW-INT4: System-Aware 4-Bit KV-Cache Quantization for Real-World LLM Serving](https://arxiv.org/abs/2604.19157) | arXiv 2026 (preprint) | **[problem]** 线上短输入与长输入对 KV 压力不同，压缩率一样并不意味着整机吞吐都提升。<br>**[gap]** 复杂 quant/dequant 即使提高压缩率，也可能在不缺显存、带宽的曲线左侧输给 BF16。<br>**[approach]** [作者的 SGLang 分支](https://github.com/togethercomputer/saw-int4/blob/e51bfa7291d52cd14b86e4c6ded6c002d0444ff0/README.md#introduction)把分块 Hadamard 旋转与逐 token 的 INT4 KV 写入融合，可在同一实现对照 BF16、裸 INT4 与带旋转 INT4。<br>**[evidence]** [附录 D、Fig. 5–6](https://arxiv.org/pdf/2604.19157v1#page=22) 单 H100-80GB、Qwen3-8B，平均 16,384 入、1,024 出、并发 64，BF16 换裸 INT4 后活跃请求 decode TPS 较低，但平均 TTFT 从逾 44 s 降至约 19 s，系统 TPS 高 41.4%。平均 256 入、并发 32 时 BF16 系统 TPS 仍高约 3%。<br>**[takeaway]** 服务曲线必须设质量门槛：同模型 Table 3 的五任务均分是 BF16 70.84、裸 INT4 0.00、K/V 均做 BDR-128 后 69.97；附录服务曲线的 BDR 是 **只转 K**，不能把两个配置拼成一个质量—速度点。 |
| 2026 | [BitDecoding-FP4: Native FP4 KV Cache Decoding via Algorithm-System Co-Design](https://arxiv.org/abs/2611.09825) | arXiv 2026 (Nov 6 preprint) | **[problem]** 超长上下文解码读完整历史 KV 时受带宽限制，存成 FP4 后先展开到高精度仍会占据关键路径。<br>**[gap]** 朴素 NVFP4 产生异常值与舍入误差，传统解量化再计算也没有用到原生 FP4 attention 算术。<br>**[approach]** 把 Q 拆为两份 FP4 表示主值和残差，调整概率的缩放防止下溢，为 K 做平滑、旋转和尺度搜索，原生 FP4 attention 还单独适配 sparse MLA。<br>**[evidence]** [§5、Table 2](https://arxiv.org/pdf/2611.09825v1#page=8) 的 B300 评估中，Hy4-preview 770B 用 FP8 权重，KV 从 BF16 换至 BitDecoding-NVFP4，1M 缓存 90.46→34.41 GiB，MRCR 67.96→67.84。<br>**[takeaway]** 这里的 sparse MLA 每步只读 2,048 个位置，作者未报告时延加速。表 1 的 256K dense attention TPOT 不能代替这一测量。 |
| 2026 | [BiTonic: Unlocking NVFP4 KV Cache for Long-Context LLM Decoding on FP8 Tensor Cores](https://arxiv.org/abs/2612.13790) | arXiv 2026 (v1 preprint) | **[problem]** Hopper 上 NVFP4 KV 少读了字节，却需在 attention 前还原成可计算的操作数。<br>**[gap]** 通用解量化与重排会占掉节省的带宽，单比 BF16 还混入可驻留容量差异。<br>**[approach]** 平滑数值范围，写页时排好布局，在寄存器内重建 K，让加载与 V 解量化、FP8 计算跨 warpgroup 流水。<br>**[evidence]** [Fig. 6](https://arxiv.org/pdf/2612.13790v1#page=5) 的 H100、vLLM、2048 入 6144 出、B=256，计入 prefill 与 KV 写入后，输出吞吐为同用 NVFP4 KV 的 FlashInfer FA2 的 1.36–1.53×。Qwen3-30B-A3B 用 TP2，Qwen3-8B/14B 和 Llama-3.1-8B 用 TP1。<br>**[takeaway]** 匹配驻留格式才能看执行差异，不能把相对 BF16 的峰值全归于计算，也不是原生 FP4 MMA。 |
| 2026 | [KV-Kashin: Codebook-Free Two-Bit KV-Cache Compression](https://arxiv.org/abs/2612.44913v1) | arXiv 2026 (v1 preprint) | **[problem]** 两位 K 的长距离检索容易失真，向量量化又会把查表引入每步 decode。<br>**[gap]** 只按白噪声假设选旋转无法覆盖实际的注意力误差方向，单看最大批吞吐还会掩盖编码开销。<br>**[approach]** KV-Kashin 以两组符号向量和增益表示 K，按 query 加权细化符号，逐头拟合变换，读取时直接算分。<br>**[evidence]** [表 2](https://arxiv.org/pdf/2612.44913v1#page=8) 单 H200、SGLang、Qwen3-8B、关闭 radix cache、B=16、32K 入 512 出，BF16→KV-Kashin 的 TPOT 从 58.14 降到 47.02 ms，冷 TTFT 却从 11.89 增至 15.02 s。<br>**[takeaway]** 同表 6.91 倍容量是池内 token 数之比，32K RULER-13 得分 90.39 对 BF16 的 91.84，热前缀还需单测。 |
| 2026 | [SealKV: Accurate Low-Bit KV Compression for Faster LLM Inference](https://arxiv.org/abs/2612.02036v1) | arXiv 2026 (v1 preprint) | **[problem]** 长上下文 KV 逐 token 增长，既要在线编码，也要让每步读取足够快。<br>**[gap]** 每次追加都重编会拖慢 decode，单靠旋转也消不掉相邻 token 共享的通道偏移。<br>**[approach]** 保留 BF16 起始和近期窗口，中段满块后才减通道均值、用短窗口 trellis code 编码一次，attention 在寄存器里还原 K/V。<br>**[evidence]** [表 3、14](https://arxiv.org/pdf/2612.02036v1#page=19) 的 Qwen3-8B、64K，K2V2 的 RULER 五项均分 85.6%，BF16 为 86.5%。单 H100 上用两次生成时间差隔离 512 步，K2V2 对 vLLM BF16 在 B=1/4 的 decode 吞吐为 0.93×/1.51×。<br>**[takeaway]** 各自取峰值才到 3.44×，其中包含压缩后增加的并行序列。短输出还要计入封块的 prefill 开销。 |

#### 在访问时才决定实际读取多少位

##### 访问时能否只取一部分 bit？

**同题辨析** · ReadKV 按 query 选位平面，LoopKV 还可跨循环引用，KeyWi 在误差上界太宽时从主机取回原件。把位平面、引用展开、判定和回传分开计时，避免把恢复流量的降幅当作请求加速。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [Read What Matters: Query-Adaptive Quantization for KV Caches (ReadKV)](https://arxiv.org/abs/2610.11245) | arXiv 2026 (preprint; Oct 8) | **[problem]** 不同 query 需要的 K/V 重建精度不同，驻留位宽不必等于每步读入位宽。<br>**[gap]** 固定宽度设计在敏感读取上易失真，同时在不敏感读取也支付全部流量。<br>**[approach]** 用可渐进恢复的位平面，根据 query 只读必要部分并选择性载入更细量化级。<br>**[evidence]** [全文 Tables 2、11–12](https://arxiv.org/pdf/2610.11245v1)：灵活 reader 的 (8,4) 在六模型 C4 上距 Dense PPL 不足 0.7%，逻辑读量约 1/4、驻留约 1/2；另测受限 reader，A10G / Qwen2.5-7B 第 0 层 / warm 8K / batch 1 的 graph 延迟为 0.105 ms，TurboQuant K4/V4 为 0.154，BF16 为 0.051。<br>**[takeaway]** GPU 计时版把读预算平分给 K/V，表 12 的流量则另在 eager 模式测量，warm (8,4) 读写合计 9.71 MiB，略高于 TurboQuant 的 9.38 MiB。不能将灵活版的质量和受限版的时延拼成一个服务点。 |
| 2026 | [LoopKV: Loop-Aware KV Cache Compression for Serving Looped Transformers](https://arxiv.org/abs/2611.04137) | arXiv 2026 (preprint, Nov 3) | **[problem]** 循环 Transformer 的不同 loop 会放大 KV 足迹，但不是每个 loop/layer 都需独立完整历史。<br>**[gap]** 对整机套统一位宽不能利用 loop 间相容性，分类型 kernel 还会制造过多次 launch。<br>**[approach]** 离线给每个 loop/layer 选存储或引用其他 loop 的计划，在线按 attention 分数补读 V 低位面，最终融合内核并 capture 整步。<br>**[evidence]** [表 6 及附录](https://arxiv.org/pdf/2611.04137v1#page=18) 在 RTX PRO 6000 上测 Ouro-1.4B，memory-optimized plan 加 V 精度选择后仍存 155 KiB/token，逻辑读量 220→189 KiB/token。8K、B=48 的峰值 decode 从 535.1 提至 561.6 tok/s。<br>**[takeaway]** 同作业配对测量中 B=1 的加速比仅 0.98×。循环间可复用是前提，单请求还需单独核算位面选择与启动开销。 |
| 2026 | [Loose Bounds Move Bytes: Certifying Quantized KV Cache Reads](https://arxiv.org/abs/2612.31856v1) | arXiv 2026 (v1 preprint) | **[problem]** 保留 CPU 原始 KV 时，误差上界过松会让本可直接使用的量化读回退到主机取数。<br>**[gap]** 分带范数忽略残差方向，同一局部注意力总变差阈值下容易多取 K/V。<br>**[approach]** KeyWi 存储沿 prefill 查询方向的有符号投影，分别界定舍入与遗漏分量的误差，按共享 KV 头决定是否回取。<br>**[evidence]** [表 1](https://arxiv.org/pdf/2612.31856v1#page=6) 单 A800、B=1、Llama-3.1-8B-Instruct、8-bit KV、阈值 0.05，150 条 LongBench/RULER 请求中，相对 16 带范数法每请求回传从 27.79 降至 5.09 GB，均时仅从 8.701 降至 8.484 s。<br>**[takeaway]** HotpotQA 子集反而从 1.318 增至 1.403 s，证明只约束实数算术下单次注意力的局部误差，仍需主机保留原件。 |

#### 针对生成任务的误差传播和长程质量

##### 哪些 KV 通道或层值得保留高精度？

**同题辨析** · PN-Mix 用当前提示选 RoPE 通道对，KeepL0 只保护首层 K，KVSteer 检查不同层组升降位对 MoE 路由的共同影响。固定每 token 的实占字节，依次比较层内误差、路由变化和长生成任务分数。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [PN-Mix: Pair-Norm Guided Mixed-Precision Key Cache Quantization for Efficient Long-Output LLM Inference](https://aclanthology.org/2026.emnlp-main.1265/) | EMNLP 2026 Main | **[problem]** 长生成要在很少的高精位预算下保住对注意力最敏感的 K 通道。<br>**[gap]** Kitty 按 K 幅值选通道，未显式计入 Q 与 RoPE 通道对的共同影响。<br>**[approach]** PN-Mix 在 prefill 汇总 Q、K 通道对的范数，按两者乘积分配高低位，后续页沿用该选择。<br>**[evidence]** [§6.4 表 5](https://aclanthology.org/2026.emnlp-main.1265.pdf#page=9) 单 A100-40GB、Qwen3-8B、141 入 32K 出、B=1，FP16、Kitty 和 PN-Mix (1) 的 decode 分别为 1299、2121、2036 s，B=32 时仅 PN-Mix 能装下（37.12 GB）。<br>**[takeaway]** 效率实验使用 K3/1、V2，表 2 的推理与代码任务对照保留 V16，不能将其分数直接标给这个速度点。 |
| 2026 | [Locating the Errors That Matter in a Quantized KV Cache](https://arxiv.org/abs/2612.38796v1) | arXiv 2026 (v1 preprint) | **[problem]** Qwen2.5 的全 FP8 KV 能腾出页，却在部分任务上大幅掉分。<br>**[gap]** 按缓存整体重建误差选位宽，无法分辨是哪个层的 K 或 V 改变了注意力。<br>**[approach]** 作者逐层干预并固定尺度检验 K 的偏移效应，KeepL0 只将首层 K 保留为 BF16。<br>**[evidence]** [表 13、15](https://arxiv.org/pdf/2612.38796v1#page=10) 的 RTX PRO 5000 或 6000 Blackwell、vLLM 0.11、Qwen2.5-7B、8 GiB 池，FP8→KeepL0 令 GSM8K 从 4/100 恢复到 85/100，可存 token 从 299568 降到 294320。<br>**[takeaway]** 4096 入、128 出、B=8 两者同为 209.2 tok/s，换模型应重新定位敏感层，百题结果也不能证明优于 BF16。 |
| 2026 | [KVSteer: Configuration-Aware Mixed-Precision KV Cache Allocation for Sparse MoE Models](https://arxiv.org/abs/2612.40477v1) | arXiv 2026 (v1 preprint) | **[problem]** MoE 中提高某组 KV 的位宽会改变下游专家选择，收益还受其他组精度影响。<br>**[gap]** 按局部重建误差或独立升位收益排序，可能错判一次等预算交换的净收益。<br>**[approach]** KVSteer 在实际路由下评估组间精度互换，复用未改变的前缀，利用部分样本给出的损失下界提前排除候选。<br>**[evidence]** [表 2](https://arxiv.org/pdf/2612.40477v1#page=7) 的 Qwen3-30B-A3B-Instruct-2507-FP8 在 12 组中选 3 组 Q8、其余 Q4，四任务均分 67.86% 对 KVTuner 的 66.21%，RULER 却为 88.45% 对 92.85%。<br>**[takeaway]** 表 3 的 4.93→1.49 小时只计搜索中的前向计算，缺少同负载服务时延和可复用的硬件测量条件。 |

##### 怎样量化长程生成中的质量累积损失？

**同题辨析** · [长视频](../frontiers/README.md#real-time-multimodal--interactive-inference)看相同帧数下的漂移，[扩散语言模型](../frontiers/README.md#beyond-autoregressive-inference)看同显存下每轮去噪能容纳多少并行序列。Trans-KV 写入时还不知道未来问题，须另测远距引用命中和连续生成质量。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [Quant VideoGen: Auto-Regressive Long Video Generation via 2-Bit KV-Cache Quantization](https://proceedings.mlr.press/v306/xi26f.html) | ICML 2026 (PMLR 306; MIT Han Lab) | **[problem]** 自回归长视频 diffusion 的完整视频历史非常大，截断 KV 会损失长程画面一致性。<br>**[gap]** 把普通 LM 的逐 channel/token 量化直接搬到视频，会忽略空间和时间上成组的冗余及重复压缩漂移。<br>**[approach]** 先按语义聚类与质心平滑，再用渐进残差量化；流式 chunk 只压缩一次。<br>**[evidence]** [ICML 附录 A 表 2](https://raw.githubusercontent.com/mlresearch/v306/main/assets/xi26f/xi26f.pdf#page=12) 的 Self-Forcing 生成 1,400 帧时，VBench Image Quality 为 BF16 65.87%、INT2 KIVI 35.85%、INT2 QVG 67.28%。<br>**[takeaway]** 表 6 另测量化相关开销，H100 为 0.74 s/43 s，RTX 5090 为 1.34 s/72 s。它们没有给出上述长视频的端到端加速比。 |
| 2026 | [SampKV: Saliency-Aware Mixed-Precision KV Cache for Efficient Diffusion Language Model Inference](https://aclanthology.org/2026.emnlp-main.1968/) | EMNLP 2026 Main (ACL Anthology, October) | **[problem]** 扩散语言模型的迭代去噪对部分已缓存位置特别敏感，均匀 2-bit 可能破坏推理质量。<br>**[gap]** 普通 BF16 dual-cache 浪费显存，统一低位 cache 又不保护关键 token。<br>**[approach]** 按当前 block 的 query 对前缀做一次显著性 probe，再将少量关键位置提升到高精 overlay；刷新时逐层压缩，普通去噪步用融合 attention 读 overlay 和 2-bit 主体。<br>**[evidence]** [ACL Fig. 1、6](https://aclanthology.org/2026.emnlp-main.1968.pdf) 单 A100-80GB PCIe、LLaDA-8B-Instruct、1024 入 256 出，约 34 GiB 峰值下，BF16 Fast-dLLM dual-cache、融合 KIVI 2-bit、SampKV（K=16）分别为 64.9、119.6、133.5 tok/s。<br>**[takeaway]** 2.06× 来自同峰值显存约束下各自能跑的 batch。固定 batch 比算子，或将显著性预算调到 32 看质量时，都需要另一组对照。 |
| 2026 | [Beyond: Better-than-Full-Precision KV Caches via Learnable Non-Uniform Quantization as Implicit Regularization](https://aclanthology.org/2026.emnlp-main.526/) | EMNLP 2026 Main ([source](https://github.com/wsxhjnb1/Beyond-KV-Cache)) | **[problem]** KV 量化可能以低局部重建误差换来更差的最终 token 分布，固定 codebook 无法针对模型优化。<br>**[gap]** 逐元素重建目标只关心张量误差，不直接反映自回归模型语言建模损失。<br>**[approach]** 冻结模型权重，只训练共享的非均匀量化器，使硬离散化直接服从语言模型目标。<br>**[evidence]** [ACL 表 3](https://aclanthology.org/2026.emnlp-main.526.pdf#page=8) 用两张 B300 训练量化器。Qwen3-30B-A3B-Instruct-2507 在 The Pile 的 PPL 从 B4/G32 初始化的 5.54 降至 4.94，native 为 5.31。<br>**[takeaway]** 附录 E 表 7 在 Llama-3.1-8B 上改用同一 NLL 训练不压缩的连续 adapter，PPL 5.3406 也低于 Beyond 的 5.3837。两者训练 token 数不同，不能把改善单独归因于离散化。 |
| 2026 | [Trans-KV: Geometry-Decoupled Dual-Regime Streaming Quantization for Heterogeneous Long-Context KV Caches](https://arxiv.org/abs/2612.16389) | arXiv 2026 (v1 preprint) | **[problem]** 长文档先入缓存、未来问题未知时，压缩必须保住尚未被查询的段落。<br>**[gap]** 同位宽旋转在两种 Gemma-4 模型上对 attention 重建误差的影响方向相反。<br>**[approach]** 按块内 K/V 共线性筛表示，用前缀查询与探针给 K 通道、V 位置分配位宽，保留全部全局位置。<br>**[evidence]** [表 2、6](https://arxiv.org/pdf/2612.16389v1#page=13) 的 Gemma-4-E4B-it 每头每 token 384 B，144 个留出上下文各量化一块 256 token，attention 输出 NMSE 几何均值比等预算 KIVI-2 低 64.8%。A100-40GB、128K、B=1、16 步未融合 PyTorch 的 TPOT 中位数却为 321.75 ms，BF16 为 100.44 ms。<br>**[takeaway]** 不能把 16K 内的任务质量外推到 128K，两个模型还同时改变了投影共享和路由，不能只归因于 MoE。 |

**实测对照 · [SealKV](#kv-容量下降能否减少每步读取时间) 的长提示要生成多久才回本？** [表 17–18](https://arxiv.org/pdf/2612.02036v1#page=21) 另在单 H200 上测 Qwen3-8B。64K 输入时 K4V4 的单请求 TTFT 从 BF16 的 3.56 s 增至 4.53 s，128K 时增幅为 24%。计入 prefill 后，16K/64K 提示、生成 1K 的三种配置峰值吞吐为 vLLM BF16 的 1.01–1.11×。固定 64K 提示和 K4V4，生成 1K 与 16K 的倍率分别为 1.11× 和 2.22×。

### Recurrent State Quantization (4)

这不是逐 token KV：状态会被下一次递推再读取，误差可能跨更新累积。

#### 减少重复舍入，分离高精缓冲与压缩状态

##### 如何减少循环状态反复舍入？

**同题辨析** · LeapQuant 的按窗消融分开了舍入频率和误差补偿，PACE 则比较同带缓冲的 BF16 和 INT4。平均 TPOT 会掩盖周期刷新尖峰，仍需在多个请求同时刷新和错峰刷新时分别报告 P99、缓冲字节和长生成得分。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [LeapQuant: Efficient Linear Attention with Accurate Recurrent State Quantization](https://arxiv.org/abs/2609.38166) | [ICLR 2027 · Accept](https://openreview.net/forum?id=9a4dEL5xo8&noteId=Tl2gxmbFMw) | **[problem]** 递推 linear attention 每步更新同一份状态，INT8 每步舍入可让长推理迅速失真。<br>**[gap]** 直接降低持久状态位宽没有隔离累积误差，单一 global scale 也被高能方向垄断。<br>**[approach]** 窗口边界才压缩状态，同时用高精补偿 token 和缓冲的真实更新重建窗口状态。<br>**[evidence]** [全文 Table 2](https://arxiv.org/pdf/2609.38166v3)：Qwen3.5-9B 的 AIME 2026 / LiveCodeBench v6，逐步 FP32 为 87.9 / 64.1，BF16 为 72.1 / 49.6，直接逐步 INT8 仅 7.1 / 9.2；仅改为按窗量化即回到 82.4 / 60.6，加上补偿及平滑后回到 87.9 / 64.1。<br>**[takeaway]** [表 3](https://arxiv.org/pdf/2609.38166v3#page=10) 固定四个补偿 token，窗口从 16 增至 32，AIME 仍为 87.9，LCB 64.1→64.2。每步多读更新缓冲，B=256 时相对逐步 FP32 的 state kernel 加速从 2.52× 降至 2.20×。 |
| 2026 | [PACE: Periodic and Channel-Aligned Encoding of Four-Bit Recurrent States](https://arxiv.org/abs/2610.29545) | arXiv 2026 (preprint; Oct 22 announcement) | **[problem]** delta 更新反复把当前状态当成下步输入，短间隔舍入会让局部误差持续注入。<br>**[gap]** 按每步均匀 INT4 缺少精确更新缓冲，随意混合 value channel 也会扩大组内尺度差。<br>**[approach]** 用 decode buffer 保存若干真实 token 更新，按周期重编码状态，并按 value channel 对齐量化分组。<br>**[evidence]** [Fig. 6](https://arxiv.org/pdf/2610.29545v1#page=11) 的 H100 PCIe、Qwen3.5-4B、512 上下文，周期 8 的 INT4 状态配 INT8 缓冲，相对逐步 BF16 的 TPOT 在 B=1 高 1.4%，从 B=16 起更低，到 B=128 低 18.6%。<br>**[takeaway]** 附录 F 以替换算子前后的 TPOT 差估计状态更新时间。表 6 计入缓冲后，逐步 BF16、带缓冲 BF16、周期 INT4 实占分别为 16.00、17.32、5.32 bits/state value。 |

#### 按时间及通道的残留误差分配精度

##### 哪些通道或时间点应保留更高精度？

**同题辨析** · 约 6 bit 时，挑对高精通道就够了吗？[STEPQuant 附录 G](https://arxiv.org/pdf/2609.38169v2#page=31) 在自建的 DAMP 对照中固定 FP16 通道和 Hadamard 变换，其余通道从 INT8 改成 INT4，Qwen3.8-27B 平均位宽 9.88→6.38，七项均分 80.88→33.93。这里的预处理描述与 DAMP 原文不同，33.93 只属于该低位变体。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [STEPQuant: When and Where Errors Matter in Delta-Rule Recurrent State Quantization](https://arxiv.org/abs/2609.38169) | [ICLR 2027 · Accept](https://openreview.net/forum?id=OoetS6pSkM&noteId=MNhhas7vmu) | **[problem]** delta-rule 状态被连续使用时，舍入误差的后续影响随生成位置及状态结构变化。<br>**[gap]** 统一位宽和只看瞬时误差都无法反映哪些误差在长生成中继续传播。<br>**[approach]** 按误差幅度和记忆寿命分配精度、留少量 FP16 pivots，再用 key 行对输出的影响联合拟合行/列 scale；长期保存状态与每步读出误差分开处理。<br>**[evidence]** [表 1](https://arxiv.org/pdf/2609.38169v2#page=7)：Qwen3.8-27B / Kimi-Linear-48B-A3B 的七项长生成均分，nominal 6-bit 为 80.59 / 61.47（实际平均 6.36 / 6.30 bits），uniform INT6 为 45.04 / 45.70，FP32 为 80.60 / 61.52。<br>**[takeaway]** [附录 F.2、F.5 和表 F14](https://arxiv.org/pdf/2609.38169v2#page=31) 的 4×A800、TP4、BF16 权重、128 入 1024 出，Qwen 的 6-bit 对 FP32 状态，B32 到 B512 的 decode 吞吐增益从 4.32% 增至 20.53%（6040→7280 tok/s）。仅计运行态，包含写回与步间空隙，不含 prefill 和最终交付。 |
| 2026 | [DAMP: Decay-Aware Mixed-Precision Recurrent-State Quantization](https://arxiv.org/abs/2608.27513) | arXiv 2026 (preprint) | **[problem]** 有些 GDN/KDA key channel 的量化误差被快速忘掉，有些会穿过更多次递推。<br>**[gap]** 只按瞬时幅度挑高精通道忽略了不同通道的衰减，等预算下可能保错位置。<br>**[approach]** 结合误差与衰减，每头选 16 个 key 通道存 FP16，其余用 INT8；[原文表 1](https://arxiv.org/pdf/2608.27513v2#page=7) 的 SR 指沿 value 维缩放和重排，含尺度与零点约 9.9 bit/值。<br>**[evidence]** [表 3、附录 E](https://arxiv.org/pdf/2608.27513v2#page=9) 在 SGLang、Kimi-K3、256 个四轮 WildChat 对话、固定 state + KV 显存下，FP32→DAMP 令前缀 token 命中率 47.20%→65.29%，平均 TTFT 38.427→30.464 s，BF16 为 35.646 s。<br>**[takeaway]** 多轮 TTFT 包含复用收益。[图 4](https://arxiv.org/pdf/2608.27513v2#page=8) 单轮 ShareGPT-V3、Kimi-K3、TP8、B256、256 入 64 出，整模 TPOT 较 FP32 降 7.3%。原文未给出 GPU 型号。 |

### Lossless & Delta Compression (6)

无损是对特定输入 checkpoint 的承诺；重建已量化权重不等于恢复原始 BF16。这里另保留共享基座的有损差分服务。

#### 同一基座托管多个全量微调版本

##### 同一基座怎样同时服务多个全量微调版本？

**同题辨析** · DeltaZip 的条件是多个完整微调版本共享一个基座。按版本热度和切换频率测每个新增版本的边际显存、重构时间和任务得分。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2025 | [DeltaZip: Efficient Serving of Multiple Full-Model-Tuned LLMs](https://doi.org/10.1145/3689031.3717468) | EuroSys 2025 | **[problem]** 多种 full fine-tuned 模型同时服务时，各自驻留整套权重使换模和显存成为瓶颈。<br>**[gap]** LoRA 不是同一批 full-tuned checkpoint，逐模型装载又浪费相同基座。<br>**[approach]** 共享基座，用低位和稀疏编码压缩各 FMT 差值，同批计算多个版本。<br>**[evidence]** [EuroSys §6.1、Fig. 11](https://anakli.inf.ethz.ch/papers/deltazip.pdf#page=11) 的 4×A800、TP4、Llama 2 13B 系列、4-bit 且 50% 稀疏的 delta，Poisson 到达率 0.5/1.0 配 Azure、uniform 或 Zipf-1.5 时，吞吐为支持换模和同模型组批的 vLLM-SCB 的 2–12×。<br>**[takeaway]** 均匀高负载下冷门版本频繁换入，收益收窄。共享基座上的有损 delta 要另验各微调任务得分。 |

#### 保持权重 bit pattern，解决压缩后怎么喂算子

##### 无损解码吞吐能否跟上推理算子？

**同题辨析** · 同样逐位恢复，ZipServ 有批量 fused GEMM，MINE 只实现 B1 融合 GEMV；两者在 prefill 都有物化路径。先固定形状和输入 checkpoint，再分别验首次物化字节、逐步吞吐及扩大 batch 后的容量，三者不能互相代替。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [Approaching Shannon Bound with Lossless LLM Weight Compression](https://doi.org/10.1109/ISCA66397.2026.00024) | ISCA 2026 | **[problem]** 浮点权重分布存在可压缩冗余，但 GPU 热路径先完全解压又写读一次 HBM。<br>**[gap]** 通用熵码不适合 GPU 按 tile 并行；独立解码会吃掉传输收益。<br>**[approach]** 按 GEMM tile 做 ANS 熵编码，把并行解码流水融合进 GEMM，避免物化完整权重。<br>**[evidence]** [表 II](https://arxiv.org/pdf/2606.15789v1#page=9) 的 4×A100、SGLang EP、Mixtral-176B、1024 上下文，未压缩→无损压缩后权重 261.9→163.7 GB，最大 batch 20→95，吞吐 241→391 tok/s。<br>**[takeaway]** 同一表的中位 TPOT 从 110 增至 170 ms。更大的可驻留 batch 提高整机吞吐，单请求节奏反而变慢。 |
| 2026 | [ZipServ: Fast and Memory-Efficient LLM Inference with Hardware-Aware Lossless Compression](https://doi.org/10.1145/3779212.3790250) | ASPLOS 2026 | **[problem]** BF16 权重在 GPU decode 中占带宽，但未对齐的压缩流会把省下的流量换成分支与随机访存。<br>**[gap]** 通用压缩块不适配 Tensor Core 操作数和 decode 合并访存。<br>**[approach]** 把常见指数编码为按 tile 排列的 bitmap：decode 把权重直接重建到 Tensor Core 片段并做 GEMM；prefill 则先解压到显存再走高吞吐 GEMM，并非全程融合。<br>**[evidence]** [Fig. 16](https://arxiv.org/pdf/2603.17435v1#page=12) 对照 vLLM，在 RTX 4090 上跑 Llama-3.1-8B，2/4 张 L40S 分别跑 Mistral-24B 和 Llama-3.1-70B。B=8/32、输出 128–2048 token，平均端到端输出吞吐为 1.22×。<br>**[takeaway]** Fig. 18 的 A100/H800 上 ZipGEMM 有时慢于 cuBLAS。先比较目标形状下的解码成本与带宽节省，再考虑用更多空闲显存扩大 batch。 |
| 2026 | [MINE: Entropy-coded Memory-efficient Inference for Large Language Models](https://arxiv.org/abs/2611.09424) | arXiv 2026 (preprint, Nov 6) | **[problem]** 量化权重分布仍可能偏斜，名义位宽低不等于接近熵界，也不保证小批性能。<br>**[gap]** 单一 codec 在不同 GPU 或 checkpoint 上难兼顾解码、压缩率和已有 kernel。<br>**[approach]** 将 dtANS-LLM 集成到 vLLM，按 GPU、checkpoint、显存预算选 codec/kernel，不划算时回退。<br>**[evidence]** [图 3](https://arxiv.org/pdf/2611.09424v2#page=10) 的 Llama 3.1 8B Instruct、EntQuant 2.1-bit、B1，RTX 4060 Ti/5090 的稳态 decode 从同 checkpoint 最快基线 Humming 的 32.4/163.5 提至 81.6/242.5 tok/s，实占 2.24/3.43 bit。<br>**[takeaway]** 无损仅针对给定 checkpoint。融合仅支持 B1，更大形状先解压再 GEMM，另测 BF16 权重、RTX 5090、4096-token prefill 为 12,860 tok/s，低于 vLLM 的 13,650。 |

#### 隐藏权重搬运或解压开销，而非改变数学精度

##### 权重搬运或解压能否退出关键路径？

**同题辨析** · ENEC 只变换指数并保留其他位，LILo 面向 CPU 片上加速器且全文待核。分别检查减少的内存流量与占用的计算资源。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [ENEC: A Lossless AI Model Compression Method Enabling Fast Inference on Ascend NPUs](https://arxiv.org/abs/2604.03298) | ISCA 2026 | **[problem]** CPU offload 推理中逐层搬权重的 CPU→NPU 流量可压过计算，同时不容许有损权重。<br>**[gap]** 通用 codec 吞吐低，串行解压又与实际计算争关键路径。<br>**[approach]** 直接存符号和尾数，仅对指数做可逆整数变换和分层 bit packing；在 Ascend 上逐层解压，把下一层解压与当前层前向重叠。<br>**[evidence]** [Fig. 10](https://arxiv.org/pdf/2604.03298v2#page=11) 在单 Ascend 910B2、Transformers 上预热 10 次、测 50 次，Falcon-40B 相对未压缩 CPU offload 的最大 TTFT、TPOT 加速分别为 6.3×、4.9×，相对 HANS 为 1.8×、1.7×。<br>**[takeaway]** 基线是部分 CPU offload：例如 Falcon、batch 4 的若干层权重搬运占近 80% 执行时间；6.3× 是这种条件下的最大 TTFT 改善，不是全驻留或在线吞吐。 |
| 2026 | [LILo: Harnessing the On-chip Accelerators in Intel CPUs for Compressed LLM Inference Acceleration](https://doi.org/10.1109/HPCA68181.2026.11408577) | HPCA 2026 | [full-text pending] LILo 在内存不足的 Xeon 上**无损压缩**权重，用 IAA、AVX 与 AMX 协作，让按需解压与推理并行，少从存储取权重；不是降低乘法位宽（[HPCA 作者摘要](https://2026.hpca-conf.org/details/hpca-2026-main-conference/54/LILo-Harnessing-the-On-chip-Accelerators-in-Intel-CPUs-for-Compressed-LLM-Inference-)）。作者复现 Fig. 11 的 Llama 路径先[截取 405B 的 21 层](https://github.com/ece-fast-lab/HPCA-2026-LILo/blob/b74a10c6c6256a632805e68277e4cdbca5bc4902/scripts/step_0_env_setup/crop_llama.py#L21-L54)，把测得的计算时间乘六，再按容量缺口、存储带宽和输出长度[估计存储项](https://github.com/ece-fast-lab/HPCA-2026-LILo/blob/b74a10c6c6256a632805e68277e4cdbca5bc4902/fig_gen/generate_figures.py#L172-L222)。该曲线不是每个容量点对完整模型的端到端实测。<br>**待核问题** 哪些点来自完整模型墙钟实测，哪些来自 21 层外推？存储与计算能重叠多少？ |
