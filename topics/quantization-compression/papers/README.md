# 量化与压缩 · 研究问题与论文

[← 专题入口](../../quantization-compression.md) · [工业实现](../industry.md) · [组织与固定平台](../platform.md)

[同题对照](#同题对照) · [问题速查](#问题速查) · [分册目录](#papers-74)

## Research directions (6)

从 [症状诊断](../industry.md#quantization-diagnosis) 选瓶颈。以长提示为例，压缩 KV 能装下更多请求，但首字可能更慢。先在相同批量和任务质量下核对读写与转换时间，再放开批量看达标吞吐。每篇按主要改动的位置只收一次。

| Direction | Papers | What to work on |
|---|---:|---|
| [Weight-Only & Rotation](01-weight-only.md#weight-only--rotation-15) | 15 | 权重读带宽或装卡受限：先对齐码本、索引和异常值的总预算，再看在线补偿能否赶在下一层使用前到达。 |
| [Weight-Activation & Hardware Formats](02-activation.md#weight-activation--hardware-formats-20) | 20 | 在当前形状上，异常值修正、scale 和类型转换会不会吃掉低位矩阵乘的收益？ |
| [Mixed Precision & Bit Allocation](03-mixed-precision.md#mixed-precision--bit-allocation-12) | 12 | 显存或时延预算给定时，精度应留给哪层、哪个 expert、哪些 token，切换本身要付多少？ |
| [KV Cache Quantization](04-kv.md#kv-cache-quantization-17) | 17 | 拆开历史 KV 的写入成本、页容量、每个 decode step 的实际读集与长程质量。 |
| [Recurrent State Quantization](05-state.md#recurrent-state-quantization-4) | 4 | 同一状态将被读回并更新，何时量化、哪些通道保真，才不会让误差随步数累积？ |
| [Lossless & Delta Compression](06-lossless.md#lossless--delta-compression-6) | 6 | 区分精确重建、跨模型近似 delta；确认省下的是常驻容量、存储链路流量还是服务时间。 |
| **Total** | **74** | |

## 同题对照

沿 checkpoint、加载后布局、算子输入、累加、输出五处查 dtype。有效位宽还要加尺度、零点、残差与对齐。固定质量看速度，固定显存看可承载并发，两次对照分别回答算术与容量收益。

**前沿问题 · 当前这一步省下的 bit 会否在后续步骤被误差或恢复成本抵消？** [KeyWi](04-kv.md#访问时能否只取一部分-bit) 用局部注意力误差决定是否取回原件，[Downshift](03-mixed-precision.md#突发负载下应合并缓存池还是降低精度) 可延迟提交并回验 INT8 输出，[循环状态](05-state.md#如何减少循环状态反复舍入) 却可能已覆盖旧值。给定同一内存上限，分别计入主机备份、高精缓冲与未提交 token，比较首次输出分歧、回传字节和 P99 可见输出间隔。仍待验证的是在持续负载下能否同时保住质量与尾延迟。

**从上游到企业实现**

| [上游决策点（独立快照）](../industry.md#上游与跨平台资料) | [企业公开证据与适用边界](../industry.md#industry-practice--engineering-developments) |
|---|---|
| [量化配置](https://github.com/vllm-project/vllm-ascend/blob/65278fbc5d0254edca06301638577800bd054eef/docs/source/developer_guide/Design_Documents/quantization.md)可以逐层不同。[投影入口](https://github.com/vllm-project/vllm-ascend/blob/65278fbc5d0254edca06301638577800bd054eef/vllm_ascend/quantization/methods/w8a8/w8a8_dynamic.py#L71-L153)对普通输入现场量化，也能复用兼容输入和尺度。先看是否多了一次量化。 | [DeepSeek 路径与设备边界](../industry.md#industry-practice--engineering-developments)：同一 FFN 层比较直接写对称 buffer 与标准量化后复制，分别记录 activation/scale 的写入次数和专家乘法类型；通信 dtype 不回答这两个问题。 |

**重点问题** · 点击论文简称进入对应小组。中栏数字沿用作者实验，右栏的[验证范围](../../README.md#验证范围)针对[固定平台](../platform.md#固定平台实验)，均为实验建议。

| 小问题与论文 | 已经验证到哪一步 | 结论边界与固定平台验证 |
|---|---|---|
| **W4/W3 是校准好还是装卡少？**<br>[GPTQ](01-weight-only.md#如何用少量校准样本降低权重误差) · [AWQ](01-weight-only.md#如何用少量校准样本降低权重误差) | GPTQ 校正二阶误差，OPT-175B B1 的 71 对 230 ms/token 同时从五张 A100 变为一张。AWQ 的 Llama-2-7B 在 RTX 4090、4 入 200 出时，光是融合 FP16 算子就从 52 升至 62 tok/s，W4 在此基础上再提速 3.1×。 | 先在同一打包内核比较量化误差，再固定 checkpoint 比引擎。两篇的系统图无法直接给校准法排名。<br>**额外条件** · 需要同模型、相同分组与打包方式的可加载权重及相同算子。若三位路径要先展开到高精，则只能比较部署成本，不能直接比较三位乘法。 |
| **旋转把异常值摊平后还差什么？**<br>[QuaRot](01-weight-only.md#怎样旋转或分解通道来控制联合误差) · [SpinQuant](01-weight-only.md#怎样旋转或分解通道来控制联合误差) | QuaRot 在 RTX 3090、2048 输入的 Llama2-7B 单 block prefill 为 1.97–2.16×。SpinQuant 学习旋转，W4A4KV4 的 7B/13B/70B 八任务均分仍距浮点 2.9/1.4/1.7 个百分点。 | 分开记录能离线吸收入权重的变换与在线旋转。先查整模型误差，再查在线变换能否融合。<br>**额外条件** · 分别导出等价折叠、显式在线旋转的两份模型，先验浮点等价，再比较低位误差。记录新增算子和形状，避免将离线折叠也计入每步成本。 |
| **激活离群值应旁路还是迁移？**<br>[GPT3.int8()](02-activation.md#离群激活该保留高精迁移还是拆分) · [SmoothQuant](02-activation.md#离群激活该保留高精迁移还是拆分) | 混合旁路让 BLOOM-176B 在 3 张 A100 上以 247 ms/token 解码，8 张卡的 BF16 为 239 ms/token（B=1）。SmoothQuant 则在单 A100 上将 OPT-30B、512 token 的 context 时延从 186 降到 119 ms。 | 旁路要看高精列比例，迁移要看校准分布漂移。prefill 的矩阵收益不能代替小批 decode。<br>**代理实验** · 对同一动态 W8A8 层，按输入类型抽样激活幅值与每 token 尺度，配对 BF16 输出误差。定位离群切片后仍需单独实现旁路或迁移。 |
| **混合精度是为了快还是为了装得下？**<br>[MixLLM](03-mixed-precision.md#任意位宽如何转成硬件能执行的乘法) · [PagedWeight](03-mixed-precision.md#运行时如何把额外位宽分给重要权重) | MixLLM 在 H100 上测 4096→4096 单层，W4A8 对朴素、重排 W4A16 的平均加速分别为 1.81×、1.39×。PagedWeight 把 Qwen1.5-MoE-A2.7B 的进程预留显存峰值从 35.25 降到 9.86 GB，三个 LongBench 任务均分同为 17.0%，但检索从 15.5% 升至 17.5%，NarrativeQA 从 11.9% 降至 10.0%。 | 先换更强的打包基线，再查单项质量；单层倍率和任务均分都可能掩盖代价。<br>**本版观测** · 对可加载的精度方案，分别记装载完成后的常驻字节与首轮峰值、可分配块数。在同一 batch 已无提速时，再报告等显存的容量收益。 |
| **KV 位宽能线性预测速度吗？**<br>[KV-Kashin](04-kv.md#kv-容量下降能否减少每步读取时间) · [PN-Mix](04-kv.md#哪些-kv-通道或层值得保留高精度) | 同为 Qwen3-8B，KV-Kashin 在 H200、B=16、32K 入 512 出时相对 BF16 降低 TPOT 却拉长冷 TTFT。PN-Mix 在 A100-40GB、141 入 32K 出时 B=1 慢于 FP16，B=32 才显示容量优势。 | 两组实验不能横排名次。按 [SAGE 的 KV 量化分析](https://workbench.sage.org.ai/#/topics/kv-quantization)分开测等批与等显存，另列 prefill 写入成本。<br>**代理实验** · 按物理页大小和实际访问页数估算逻辑载荷，分开报填充与有效槽。若反量化或选页融合在算子内，只报可分辨的整段耗时。没有硬件读量就不推断带宽收益。 |
| **循环状态能像静态权重一样逐步量化吗？**<br>[LeapQuant](05-state.md#如何减少循环状态反复舍入) · [PACE](05-state.md#如何减少循环状态反复舍入) | LeapQuant 的 Qwen3.5-9B 消融显示逐步舍入会累积，AIME 2026 从 FP32 的 87.9 降到 BF16 的 72.1。PACE 在 H100 PCIe、Qwen3.5-4B、512 上下文，周期 INT4 相对逐步 BF16 的 TPOT 在 B=1 高 1.4%，B=128 低 18.6%；仅加缓冲已贡献大部分降幅。 | 保留 BF16 加缓冲这一对照，按生成长度画误差。先弄清少写几次的贡献，再判断低位收益。<br>**额外条件** · 需要可切换更新精度与写回周期。先在相同 token 序列上逐步比较状态，再开放生成，区分舍入累积和生成分叉。 |
| **多版本差分与无损压缩能互换吗？**<br>[DeltaZip](06-lossless.md#同一基座怎样同时服务多个全量微调版本) · [ZipServ](06-lossless.md#无损解码吞吐能否跟上推理算子) | DeltaZip 共享基座压缩差分，13B 在指定到达分布下的吞吐为 vLLM-SCB 的 2–12×。ZipServ 解压原权重，4090/L40S 三组端到端平均为 vLLM 的 1.22×，单算子并非总胜。 | 前者依赖版本分布和允许的误差，后者要验 bit pattern 与解压供给。单模型无版本复用时应另算。<br>**额外条件** · 需多版本到达轨迹、共享基座和可执行解码器。对无损方案先逐层验权重字节，对有损差分验任务质量，再量切换冷启动。 |

### 问题速查

括号为论文数。每篇只在一个小问题下完整收录，跨问题对照沿用同一条目。

- **Weight-Only & Rotation** · [如何用少量校准样本降低权重误差？](01-weight-only.md#如何用少量校准样本降低权重误差)（3） · [极低平均位宽下如何保护异常权重？](01-weight-only.md#极低平均位宽下如何保护异常权重)（4） · [权重残差要从哪里取、何时取？](01-weight-only.md#权重残差要从哪里取何时取)（3） · [怎样旋转或分解通道来控制联合误差？](01-weight-only.md#怎样旋转或分解通道来控制联合误差)（5）
- **Weight-Activation & Hardware Formats** · [离群激活该保留高精、迁移还是拆分？](02-activation.md#离群激活该保留高精迁移还是拆分)（5） · [共享尺度与非标准编码怎样适配硬件？](02-activation.md#共享尺度与非标准编码怎样适配硬件)（5） · [低位编码如何还原为乘法操作数？](02-activation.md#低位编码如何还原为乘法操作数)（4） · [稀疏乘法何时胜过低位稠密乘法？](02-activation.md#稀疏乘法何时胜过低位稠密乘法)（1） · [位翻转后应怎样保护共享尺度？](02-activation.md#位翻转后应怎样保护共享尺度)（1） · [残差补偿或阶段专用精度要额外花多少计算？](02-activation.md#残差补偿或阶段专用精度要额外花多少计算)（4）
- **Mixed Precision & Bit Allocation** · [任意位宽如何转成硬件能执行的乘法？](03-mixed-precision.md#任意位宽如何转成硬件能执行的乘法)（5） · [运行时如何把额外位宽分给重要权重？](03-mixed-precision.md#运行时如何把额外位宽分给重要权重)（3） · [怎样按层级带宽和上下文动态取精度？](03-mixed-precision.md#怎样按层级带宽和上下文动态取精度)（2） · [突发负载下应合并缓存池还是降低精度？](03-mixed-precision.md#突发负载下应合并缓存池还是降低精度)（2）
- **KV Cache Quantization** · [KV 容量下降能否减少每步读取时间？](04-kv.md#kv-容量下降能否减少每步读取时间)（7） · [访问时能否只取一部分 bit？](04-kv.md#访问时能否只取一部分-bit)（3） · [哪些 KV 通道或层值得保留高精度？](04-kv.md#哪些-kv-通道或层值得保留高精度)（3） · [怎样量化长程生成中的质量累积损失？](04-kv.md#怎样量化长程生成中的质量累积损失)（4）
- **Recurrent State Quantization** · [如何减少循环状态反复舍入？](05-state.md#如何减少循环状态反复舍入)（2） · [哪些通道或时间点应保留更高精度？](05-state.md#哪些通道或时间点应保留更高精度)（2）
- **Lossless & Delta Compression** · [同一基座怎样同时服务多个全量微调版本？](06-lossless.md#同一基座怎样同时服务多个全量微调版本)（1） · [无损解码吞吐能否跟上推理算子？](06-lossless.md#无损解码吞吐能否跟上推理算子)（3） · [权重搬运或解压能否退出关键路径？](06-lossless.md#权重搬运或解压能否退出关键路径)（2）

<a name="papers-53"></a>

<a name="papers-61"></a>

## Papers (74)

- [Weight-Only & Rotation](01-weight-only.md)（15 篇）
- [Weight-Activation & Hardware Formats](02-activation.md)（20 篇）
- [Mixed Precision & Bit Allocation](03-mixed-precision.md)（12 篇）
- [KV Cache Quantization](04-kv.md)（17 篇）
- [Recurrent State Quantization](05-state.md)（4 篇）
- [Lossless & Delta Compression](06-lossless.md)（6 篇）

## Foundations

| Paper | Venue | Representative affiliations | Why it matters |
|---|---|---|---|
| [QServe: W4A8KV4 Quantization and System Co-design for Efficient LLM Serving](https://proceedings.mlsys.org/paper_files/paper/2025/hash/fbe2b2f74a2ece8070d8fb073717bda6-Abstract-Conference.html) | MLSys 2025 | MIT Han Lab · collaborators | **[problem]** decode 同时读权重和 KV，两者都低位化后解量化可能变成 GPU 瓶颈。<br>**[gap]** 朴素 W4A4/低位 KV 会把时间移到低吞吐 CUDA cores，少读字节不等于更快。<br>**[approach]** QoQ 逐级量化和重排以降低 INT4→INT8 成本，SmoothAttention 缓解 KV4 误差，系统走 W4A8KV4。<br>**[evidence]** [MLSys 正式稿 Table 5、Fig. 18](https://proceedings.mlsys.org/paper_files/paper/2025/file/fbe2b2f74a2ece8070d8fb073717bda6-Paper-Conference.pdf)：按 Table 5 全部八个模型列，L40S 上各自最大 batch 的生成吞吐为最快 TensorRT-LLM 配置的 1.39–3.47×；Llama-2-7B（1,024 入/512 出）的 1.88× 来自同 batch 的约 1.45× 与扩大 batch 的约 1.30×。<br>**[takeaway]** 正式稿 Table 1 的朴素 KV4 相对 KV8 在 L40S 快 1.7×、在 A100 反慢约 1.1–1.2×；需分别检查算子、匹配 batch 和容量上限。 |
