# Quantization & Compression

[← Topics](README.md) · [← Home](../README.md)

**同一份低比特权重在什么地方被重排，最终执行哪种乘法？**

| 阅读层 | 量化与压缩 |
|---|---|
| [工业实现](quantization-compression/industry.md) | 沿上游源码找入口、选择条件与回退，再核对企业公开的实现。 |
| [组织与固定平台](quantization-compression/platform.md) | 先对齐输入、精度和输出误差，再分开记录转换成本、实际算子和容量。 |
| [研究问题与论文](quantization-compression/papers/README.md) | 沿 6 个分册查同题对照、原始证据与外推边界。 |

[固定平台实验](quantization-compression/platform.md#固定平台实验) · [同题对照](quantization-compression/papers/README.md#同题对照) · [问题速查](quantization-compression/papers/README.md#问题速查) · [上游](quantization-compression/industry.md#open-source-ecosystem) · [企业实践](quantization-compression/industry.md#industry-practice--engineering-developments)

## 旧链接索引

原有书签可从这里转到对应原文。

**工业实现**

- <a name="overview--principles"></a>[Overview & principles](quantization-compression/industry.md#overview--principles)
- <a name="quantization-diagnosis"></a>[Quantization diagnosis](quantization-compression/industry.md#quantization-diagnosis)
- <a name="open-source-ecosystem"></a>[Open-source ecosystem](quantization-compression/industry.md#open-source-ecosystem)
- <a name="上游与跨平台资料"></a>[上游与跨平台资料](quantization-compression/industry.md#上游与跨平台资料)
- <a name="ascend先分清旧版兼容与当前拒绝路径"></a><a name="ascend-量化路径与硬件限制"></a>[Ascend 量化路径与硬件限制](quantization-compression/industry.md#ascend-量化路径与硬件限制)
- <a name="gpu-与-kv记录实际读写路径不只抄格式表"></a>[GPU 与 KV：记录实际读写路径，不只抄格式表](quantization-compression/industry.md#gpu-与-kv记录实际读写路径不只抄格式表)
- <a name="同一份低比特权重在哪一步变了"></a>[同一份低比特权重，在哪一步变了？](quantization-compression/industry.md#同一份低比特权重在哪一步变了)
- <a name="industry-practice--engineering-developments"></a>[Industry practice & engineering developments](quantization-compression/industry.md#industry-practice--engineering-developments)

**组织与固定平台**

- <a name="固定平台实验"></a>[固定平台实验](quantization-compression/platform.md#固定平台实验)
- <a name="组织资源--公开-mod"></a>[组织资源 · 公开 MOD](quantization-compression/platform.md#组织资源--公开-mod)

**研究问题与论文**

- <a name="research-directions-6"></a>[Research directions (6)](quantization-compression/papers/README.md#research-directions-6)
- <a name="同题对照"></a>[同题对照](quantization-compression/papers/README.md#同题对照)
- <a name="问题速查"></a>[问题速查](quantization-compression/papers/README.md#问题速查)
- <a name="papers-53"></a><a name="papers-61"></a><a name="papers-74"></a>[Papers (74)](quantization-compression/papers/README.md#papers-74)
- <a name="foundations"></a>[Foundations](quantization-compression/papers/README.md#foundations)

**Weight-Only & Rotation**

- <a name="weight-only--rotation-12"></a><a name="weight-only--rotation-15"></a>[Weight-Only & Rotation (15)](quantization-compression/papers/01-weight-only.md#weight-only--rotation-15)
- <a name="以低开销校准控制权重误差"></a>[以低开销校准控制权重误差](quantization-compression/papers/01-weight-only.md#以低开销校准控制权重误差)
- <a name="如何用少量校准样本降低权重误差"></a>[如何用少量校准样本降低权重误差？](quantization-compression/papers/01-weight-only.md#如何用少量校准样本降低权重误差)
- <a name="低平均位宽下保住长尾与可执行性"></a>[低平均位宽下保住长尾与可执行性](quantization-compression/papers/01-weight-only.md#低平均位宽下保住长尾与可执行性)
- <a name="极低平均位宽下如何保护异常权重"></a>[极低平均位宽下如何保护异常权重？](quantization-compression/papers/01-weight-only.md#极低平均位宽下如何保护异常权重)
- <a name="权重残差要从哪里取何时取"></a>[权重残差要从哪里取、何时取？](quantization-compression/papers/01-weight-only.md#权重残差要从哪里取何时取)
- <a name="换坐标或拆子空间再量化-wakv"></a>[换坐标或拆子空间，再量化 W/A/KV](quantization-compression/papers/01-weight-only.md#换坐标或拆子空间再量化-wakv)
- <a name="怎样旋转或分解通道来控制联合误差"></a>[怎样旋转或分解通道来控制联合误差？](quantization-compression/papers/01-weight-only.md#怎样旋转或分解通道来控制联合误差)

**Weight-Activation & Hardware Formats**

- <a name="weight-activation--hardware-formats-14"></a><a name="weight-activation--hardware-formats-16"></a><a name="weight-activation--hardware-formats-20"></a>[Weight-Activation & Hardware Formats (20)](quantization-compression/papers/02-activation.md#weight-activation--hardware-formats-20)
- <a name="激活异常值拖垮低精度主路径"></a>[激活异常值拖垮低精度主路径](quantization-compression/papers/02-activation.md#激活异常值拖垮低精度主路径)
- <a name="离群激活该保留高精迁移还是拆分"></a>[离群激活该保留高精、迁移还是拆分？](quantization-compression/papers/02-activation.md#离群激活该保留高精迁移还是拆分)
- <a name="共享尺度编码与硬件支持不匹配"></a>[共享尺度、编码与硬件支持不匹配](quantization-compression/papers/02-activation.md#共享尺度编码与硬件支持不匹配)
- <a name="共享尺度与非标准编码怎样适配硬件"></a>[共享尺度与非标准编码怎样适配硬件？](quantization-compression/papers/02-activation.md#共享尺度与非标准编码怎样适配硬件)
- <a name="低位编码如何还原为乘法操作数"></a>[低位编码如何还原为乘法操作数？](quantization-compression/papers/02-activation.md#低位编码如何还原为乘法操作数)
- <a name="稀疏乘法何时胜过低位稠密乘法"></a>[稀疏乘法何时胜过低位稠密乘法？](quantization-compression/papers/02-activation.md#稀疏乘法何时胜过低位稠密乘法)
- <a name="位翻转后应怎样保护共享尺度"></a>[位翻转后应怎样保护共享尺度？](quantization-compression/papers/02-activation.md#位翻转后应怎样保护共享尺度)
- <a name="误差补偿与阶段专用算术的成本"></a>[误差补偿与阶段专用算术的成本](quantization-compression/papers/02-activation.md#误差补偿与阶段专用算术的成本)
- <a name="残差补偿或阶段专用精度要额外花多少计算"></a>[残差补偿或阶段专用精度要额外花多少计算？](quantization-compression/papers/02-activation.md#残差补偿或阶段专用精度要额外花多少计算)

**Mixed Precision & Bit Allocation**

- <a name="mixed-precision--bit-allocation-8"></a><a name="mixed-precision--bit-allocation-12"></a>[Mixed Precision & Bit Allocation (12)](quantization-compression/papers/03-mixed-precision.md#mixed-precision--bit-allocation-12)
- <a name="任意位宽如何映射到真的有利的算术路径"></a>[任意位宽如何映射到真的有利的算术路径](quantization-compression/papers/03-mixed-precision.md#任意位宽如何映射到真的有利的算术路径)
- <a name="任意位宽如何转成硬件能执行的乘法"></a>[任意位宽如何转成硬件能执行的乘法？](quantization-compression/papers/03-mixed-precision.md#任意位宽如何转成硬件能执行的乘法)
- <a name="用实时预算决定哪些权重值得保留精度"></a>[用实时预算决定哪些权重值得保留精度](quantization-compression/papers/03-mixed-precision.md#用实时预算决定哪些权重值得保留精度)
- <a name="运行时如何把额外位宽分给重要权重"></a>[运行时如何把额外位宽分给重要权重？](quantization-compression/papers/03-mixed-precision.md#运行时如何把额外位宽分给重要权重)
- <a name="在不同存储层和上下文按需购买精度"></a>[在不同存储层和上下文按需购买精度](quantization-compression/papers/03-mixed-precision.md#在不同存储层和上下文按需购买精度)
- <a name="怎样按层级带宽和上下文动态取精度"></a>[怎样按层级带宽和上下文动态取精度？](quantization-compression/papers/03-mixed-precision.md#怎样按层级带宽和上下文动态取精度)
- <a name="突发负载下应合并缓存池还是降低精度"></a>[突发负载下应合并缓存池还是降低精度？](quantization-compression/papers/03-mixed-precision.md#突发负载下应合并缓存池还是降低精度)

**KV Cache Quantization**

- <a name="kv-cache-quantization-9"></a><a name="kv-cache-quantization-11"></a><a name="kv-cache-quantization-17"></a>[KV Cache Quantization (17)](quantization-compression/papers/04-kv.md#kv-cache-quantization-17)
- <a name="让低位历史-kv-的容量收益真正落到执行"></a>[让低位历史 KV 的容量收益真正落到执行](quantization-compression/papers/04-kv.md#让低位历史-kv-的容量收益真正落到执行)
- <a name="kv-容量下降能否减少每步读取时间"></a>[KV 容量下降能否减少每步读取时间？](quantization-compression/papers/04-kv.md#kv-容量下降能否减少每步读取时间)
- <a name="在访问时才决定实际读取多少位"></a>[在访问时才决定实际读取多少位](quantization-compression/papers/04-kv.md#在访问时才决定实际读取多少位)
- <a name="访问时能否只取一部分-bit"></a>[访问时能否只取一部分 bit？](quantization-compression/papers/04-kv.md#访问时能否只取一部分-bit)
- <a name="针对生成任务的误差传播和长程质量"></a>[针对生成任务的误差传播和长程质量](quantization-compression/papers/04-kv.md#针对生成任务的误差传播和长程质量)
- <a name="哪些-kv-通道或层值得保留高精度"></a>[哪些 KV 通道或层值得保留高精度？](quantization-compression/papers/04-kv.md#哪些-kv-通道或层值得保留高精度)
- <a name="怎样量化长程生成中的质量累积损失"></a>[怎样量化长程生成中的质量累积损失？](quantization-compression/papers/04-kv.md#怎样量化长程生成中的质量累积损失)

**Recurrent State Quantization**

- <a name="recurrent-state-quantization-4"></a>[Recurrent State Quantization (4)](quantization-compression/papers/05-state.md#recurrent-state-quantization-4)
- <a name="减少重复舍入分离高精缓冲与压缩状态"></a>[减少重复舍入，分离高精缓冲与压缩状态](quantization-compression/papers/05-state.md#减少重复舍入分离高精缓冲与压缩状态)
- <a name="如何减少循环状态反复舍入"></a>[如何减少循环状态反复舍入？](quantization-compression/papers/05-state.md#如何减少循环状态反复舍入)
- <a name="按时间及通道的残留误差分配精度"></a>[按时间及通道的残留误差分配精度](quantization-compression/papers/05-state.md#按时间及通道的残留误差分配精度)
- <a name="哪些通道或时间点应保留更高精度"></a>[哪些通道或时间点应保留更高精度？](quantization-compression/papers/05-state.md#哪些通道或时间点应保留更高精度)

**Lossless & Delta Compression**

- <a name="lossless--delta-compression-6"></a>[Lossless & Delta Compression (6)](quantization-compression/papers/06-lossless.md#lossless--delta-compression-6)
- <a name="同一基座托管多个全量微调版本"></a>[同一基座托管多个全量微调版本](quantization-compression/papers/06-lossless.md#同一基座托管多个全量微调版本)
- <a name="同一基座怎样同时服务多个全量微调版本"></a>[同一基座怎样同时服务多个全量微调版本？](quantization-compression/papers/06-lossless.md#同一基座怎样同时服务多个全量微调版本)
- <a name="保持权重-bit-pattern解决压缩后怎么喂算子"></a>[保持权重 bit pattern，解决压缩后怎么喂算子](quantization-compression/papers/06-lossless.md#保持权重-bit-pattern解决压缩后怎么喂算子)
- <a name="无损解码吞吐能否跟上推理算子"></a>[无损解码吞吐能否跟上推理算子？](quantization-compression/papers/06-lossless.md#无损解码吞吐能否跟上推理算子)
- <a name="隐藏权重搬运或解压开销而非改变数学精度"></a>[隐藏权重搬运或解压开销，而非改变数学精度](quantization-compression/papers/06-lossless.md#隐藏权重搬运或解压开销而非改变数学精度)
- <a name="权重搬运或解压能否退出关键路径"></a>[权重搬运或解压能否退出关键路径？](quantization-compression/papers/06-lossless.md#权重搬运或解压能否退出关键路径)
