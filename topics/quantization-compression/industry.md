# 量化与压缩 · 工业实现

[← 专题入口](../quantization-compression.md) · [组织与固定平台](platform.md) · [研究问题与论文](papers/README.md)

**同一份低比特权重在什么地方被重排，最终执行哪种乘法？**

假设在 910B2 上检查一次 QKV 投影。权重文件有三份矩阵，worker 里只看到一份 `[2048,768]`。怎么知道 K 的尺度没有用到 Q 上？即使乘法正确，下一步 attention 读的是刚算出的 K，还是从 INT8 页还原的 K？

沿 [vLLM 层名和权重装载](#从层名追到实际乘法) → [Ascend 的 W8A8 与 INT8 KV](#ascend-量化路径与硬件限制) → [递推状态](#递推状态在哪一端变成八位) 读。手边有服务就做[单层核对](platform.md#追踪乘法)，只有 Python 就[复算 200 题](platform.md#复算服务结果)。

[固定平台实验](platform.md#固定平台实验) · [CUDA 选核与 KV 读取](#gpu-与-kv记录实际读写路径不只抄格式表) · [校准分片与合并顺序](#一份-w4a8-配方能说明哪些层的精度) · [定位表](#quantization-diagnosis) · [企业实现](#industry-practice--engineering-developments) · [按问题查论文](papers/README.md#问题速查)

## Overview & principles

先给同一层列出四项数据，分别是文件中的码字与尺度、装载后的常驻张量、算子输入和算子输出。**重排**改变字节位置，**重编码**可能引入新的舍入。W8A16 可能在乘法里还原权重，KV 也可能临时展开成 BF16。要证明设备执行了低位乘法，需核对激活、权重、累加和输出精度，以及对应的设备任务。

对称 INT8、每个输入行和每个输出通道各用一个尺度时，`Y[m,n] ≈ sX[m] × sW[n] × Σk(qX[m,k] × qW[n,k]) + bias[n]`。若沿 K 分组，尺度乘积随组变化，必须对齐每组的部分和。先确认文件中保存的是编码乘数还是解码乘数，再跟踪转置、打包和 TP 分片怎样同步改变尺度轴。KV 还要核对页表和读写方，递推状态还要核对同一行被重编码了几次。

<details>
<summary>怎么算每页容量，为什么标称 4 bit 只能换来约 3.56 倍载荷容量</summary>

不要把 `W4`、`FP8 checkpoint` 或 `--kv-cache-dtype` 当作执行路径。读一条量化方案至少要区分 **磁盘表示 → load 后常驻表示 → kernel 输入和累加/输出精度 → 每次转换的位置**。例如：W8A16 可以保留压缩权重，却不做 8-bit activation GEMM；低比特 KV 可以扩大容量，却需要读回后才能以 BF16 计算。四条资源线（权重、activation、KV、递推 state）的误差与热点各不相同。

**算一页，先别算“加速倍数”。** 以普通 GQA 的一个本地 attention 层为例：每 token 有 8 个本地 KV heads、head dim 128，K/V 合计 2,048 个值，BF16 payload 为 4,096 B。假设 K/V 各自沿 head dim 每 64 个 INT4 值共用一个 FP16 scale 和一个 FP16 zero，则需 1,024 B 数据 + 32 × 4 B 元数据 = 1,152 B/token，理想容量比是 **3.56×，不是 4×**。这是手算示例，不是某个引擎的格式；实际再加页尾、对齐、残留高精度窗口和临时 workspace。若 attention 只读固定 top-k，历史可存得更多不意味着每步少读同样比例；若 prefill 要整页展开，常驻容量和峰值分配也不同。

验证收益时先查实际 backend、dtype/layout/scale、workspace 与设备支持，再在同模型/精度目标、上下文、batch/到达率和 SLO 下比较：**匹配负载**看 latency 和转换成本，**最大可运行负载**看容量或 goodput；不能拿扩大 batch 后的峰值当等 batch 的 kernel 加速。2026-12-11 核对的主线为 vLLM `a405005`、vLLM-Ascend `65278fb`、SGLang `17f7565`；下文另标旧版、论文实测与硬件代际。

</details>

## Open-source ecosystem

### 上游与跨平台资料

**版本与读法。** 固定版采用[仓库实验组合](../README.md#固定实验平台)的 vLLM `v0.32.0` 与 vLLM-Ascend `v0.32.0rc1`。以下按 2026-12-31 可见的源码对照，设备数字均来自标注的原报告或 PR。CPU 检查仅验证 Python 分支、形状与算术。

<details>
<summary>核对版本配对 · 固定 0.32、候选 0.35、CUDA 主线与 CI 提交</summary>

**版本怎么读？** 12 月末分开核对 [vLLM v0.36.0](https://github.com/vllm-project/vllm/releases/tag/v0.36.0)、[SGLang v1.0.1](https://github.com/sgl-project/sglang/releases/tag/v1.0.1) 的发布标签，以及 [vLLM-Ascend v0.35.0rc1](https://github.com/vllm-project/vllm-ascend/releases/tag/v0.35.0rc1) 和 [TensorRT-LLM v1.4.0rc8](https://github.com/NVIDIA/TensorRT-LLM/releases/tag/v1.4.0rc8) 的候选标签。下文标明另查的主线提交和未合入提案。复现实验仍用上方的固定组合。

- **候选版更新。** [Ascend v0.35.0rc2](https://github.com/vllm-project/vllm-ascend/releases/tag/v0.35.0rc2)仍对齐 Core `v0.35.0`。[发布说明](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/docs/source/user_guide/release_notes.md#L3-L24)要求区分 CANN 9.3.0 的 12 月 22 日基础镜像与 12 月 17 日 ops-transformer 构建。仅记 CANN 大版本无法复核算子组合。
- **主线快照。** [vLLM `051b29b`](https://github.com/vllm-project/vllm/commit/051b29b9ed79ed25ddad64805c4afecc90df9502)、[Ascend `51133d9`](https://github.com/vllm-project/vllm-ascend/commit/51133d998eea2dbfb16d14cadbcc75c7df652dd5) 和 [SGLang `59d352c`](https://github.com/sgl-project/sglang/commit/59d352c8f45f7dbe1ce26663219679e6038f7486) 分别读。插件 [CI 标签](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/.github/vllm-release-tag.commit)是 `v0.36.0`，[已验证的 Core 提交](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/.github/vllm-main-verified.commit)为 `49130c5`。下文的旧提交用于定位行为变化，不表示任意两份快照可搭配。

</details>

### 从层名追到实际乘法

**跟一份 K 权重和它的尺度。** 固定版普通 Llama GQA，设隐藏宽度 K=2,048，Q 头 16、KV 头 2，头维 128，张量并行 TP=4，观察 rank 3。下面的尺寸用于核对切片，和[单卡运行示例](platform.md#启动最小对照)分开。

1. **先确定层是否量化。** 记录 `prefix`，从 checkpoint 的 `quantization_config` 查到插件为本层选出的具体方法。ModelSlim 的 Q/K/V 常规分片必须齐全且类型一致。若全是 `FLOAT`，应在这里停止寻找 INT8 乘法。
2. **再看装载。** Llama 把 [三份投影映射到 qkv_proj](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/model_executor/models/llama.py#L347-L357)，[给张量附上 q、k、v 分片标记](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/model_executor/models/utils.py#L147-L164)。[Ascend 每个 rank 分到](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/linear.py#L215-L231) 4 个 Q 头和 1 个 KV 头。[权重加载器](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/model_executor/layers/linear.py#L1265-L1307)按 rank 切 Q，按 `rank // 2` 切 K/V。rank 2 与 3 读同一个 KV 头。
3. **最后跟一次转置。** 动态 INT8 权重和逐输出通道的尺度都沿[第 0 维装入](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/quantization/method_adapters.py#L106-L134)。局部矩阵先是 `[768,2048]`，装载后转成 `[2048,768]`。从 0 起数，源 K 的第 128 行现在是矩阵第 512 列，仍配本地第 512 项尺度。偏一列，shape 检查也能通过。

<details>
<summary>核对 rank 3 的三个区间 · 用 NumPy 重放固定版分片加载</summary>

以下区间从 0 开始，末位不含。假定源文件按 Q/K/V 分开，未预分片，使用普通逐通道参数和 `weight_loader`。

| 源投影 | 读取本投影的行 | 本地装载行 → 转置后列及尺度下标 |
|---|---|---|
| Q | [1536,2048) | [0,512) |
| K | [128,256) | [512,640) |
| V | [128,256) | [640,768) |

在 [LlamaModel.load_weights](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/model_executor/models/llama.py#L459-L461) 和 [QKVParallelLinear.load_weights](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/model_executor/layers/linear.py#L1326-L1341) 之间追 `shard_id`，再看[插件覆盖](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/utils.py#L872-L877)和[绑定的加载器](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/linear.py#L449-L461)。按维度切分时，Q/K/V 的目标偏移不同，源偏移也不相同。先拼整层再按四等份切会破坏头的对应关系。若是打包权重或块尺度，还要把行号换成容器或块号。

在固定版 vLLM 根目录执行。仅取原类的[分片标记检查](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/model_executor/layers/linear.py#L1080-L1086)与[参数加载器](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/model_executor/layers/linear.py#L1198-L1324)，用 NumPy 实现两个张量操作。把逐通道尺度的位置换成行号，Q、K、V 分别加 0、10,000、20,000，便于看出源分片。这里不读取制品，也不执行 NZ 转换或前向。

```bash
python3 -B - <<'PY'
from __future__ import annotations
import ast
from pathlib import Path
from types import SimpleNamespace as NS
import numpy as np

p = Path("vllm/model_executor/layers/linear.py")
cls = next(n for n in ast.parse(p.read_text()).body if getattr(n, "name", "") == "QKVParallelLinear")
methods = [n for n in cls.body if getattr(n, "name", "") in {"validate_shard_id", "weight_loader"}]
exec(compile(ast.Module(methods, []), str(p), "exec"))

class BlockQuantScaleParameter: pass
class Slice:
    def __init__(self, a):
        self.a, self.shape = a, a.shape
    def narrow(self, axis, start, size):
        assert axis == 0
        return Slice(self.a[start:start+size])
    def copy_(self, other):
        self.a[:] = other.a

for r in range(4):
    layer = NS(tp_rank=r, num_heads=4, num_kv_heads=1, head_size=128,
               v_head_size=128, num_kv_head_replicas=2)
    layer.validate_shard_id = lambda key: validate_shard_id(layer, key)
    dst = NS(output_dim=0, data=Slice(np.full((768, 1), -1)))
    for i, (key, n) in enumerate(zip("qkv", (2048, 256, 256))):
        weight_loader(layer, dst, Slice((10000*i + np.arange(n))[:, None]), key)
    kv = (r // 2) * 128 + np.arange(128)
    expected = np.r_[r*512 + np.arange(512), 10000+kv, 20000+kv]
    np.testing.assert_array_equal(dst.data.a[:, 0], expected)
    print(r, dst.data.a[[0, 511, 512, 639, 640, 767], 0])
PY
```

CPU 复核四个 rank 的 K/V 源起点依次为 0、0、128、128。rank 3 应打印 `1536 2047 10128 10255 20128 20255`。检查真实模型时，按同样位置比对源文件的 K 尺度和 worker 的 `weight_scale[512:640]`，再抽查权重对应列。

</details>

<details>
<summary>源码断点 · 配置冲突、跳过层、装载后处理与覆盖的 forward</summary>

**固定版先查三个位置。** 以普通列并行投影为例，记下 `prefix`、TP rank、逻辑输出宽度列表和分片后的 `(N,K)`。这些信息决定去哪里查跳过规则、尺度形状与分片对齐。

1. **解析量化方法。** [`ModelConfig._verify_quantization`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/config/model.py#L1415-L1457)按顺序检查 checkpoint 方法的 override，最终仍与用户参数冲突会报错。[`VllmConfig._get_quantization_config`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/config/vllm.py#L886-L918)用 [`get_quant_config`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/model_executor/model_loader/weight_utils.py#L192-L210)构造配置，检查平台能力与激活 dtype，再调用 `maybe_update_config`。这里的 dtype 是模型侧输入约束，不能代替 GEMM 内部精度。
2. **给层选方法。** [`LinearBase`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/model_executor/layers/linear.py#L284-L293)调用 [`resolve_quant_method`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/model_executor/layers/quantization/base_config.py#L306-L348)，先取 checkpoint 方法，在线目标命中后才可能重选。已量化的 `RoutedExperts` 在此版拒绝重编码。Linear 需要原方法能解量化，见[支持的源格式与 MiniMax-M3 示例](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/docs/features/quantization/online.md#L104-L123)。[AscendLinearBase](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/linear.py#L169-L175)在该版直接问插件配置。排查时同时打印 `type(layer.quant_method)` 和它包装的具体实现。
3. **跟踪同一参数跨过装载边界。** 用 [`process_weights_after_loading`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/model_executor/model_loader/utils.py#L164-L184)前后的 dtype、shape、stride、存储地址、尺度和首个逻辑块做对照。进入 [`ColumnParallelLinear.forward`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/model_executor/layers/linear.py#L603-L620) 后，`quant_method.apply` 完成局部投影，必要时才 all-gather 输出。[Ascend 的覆盖入口](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/linear.py#L482-L489)优先走 `custom_op.apply`，`custom_op` 为空才回父类。单看父类断点会漏掉融合路径。

</details>

<details>
<summary>主线差异 · 在线重编码专家，修复整模块跳过与视觉塔误命中</summary>

**主线如何重编码专家？** `051b29b` 的 [`resolve_quant_method`](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/layers/quantization/base_config.py#L344-L398)先解析在线目标，只在命中时让 checkpoint 方法跳过计算后端选择，未命中的量化层仍须通过平台检查。对[支持的源格式](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/docs/features/quantization/online.md#L204-L222)，例如动态激活的 FP8 MoE，[`set_requantization_source`](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/layers/quantization/base_config.py#L421-L438)把原方法交给在线方法，先解量化再重编码。例如[只把匹配的 NVFP4 专家转为在线 MXFP4](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/docs/features/quantization/online.md#L233-L240)可用 `--quantization-config '{"targets":{"*mlp.experts*":"mxfp4"}}'`。另看 Linear，若源方法调用 FP8 选核器，在跳过后端选择时会拿到 [`FakeFp8LinearKernel`](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/kernels/linear/__init__.py#L714-L718)，查运行后端应看最终的目标方法。比较重编码前后的权重值和装载峰值，不能把结果归于只换激活。

**先排除量化范围错误。** 主线 [#70395](https://github.com/vllm-project/vllm/pull/70395)针对以 `--config-format hf` 读 Ministral-3 等模型时的整模块跳过问题。[`Fp8Config`](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/layers/quantization/fp8.py#L172-L236)为模块名补带点形式做映射，再按点分隔的祖先名或已有单层、融合分片规则匹配。[回归样例](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/tests/quantization/test_fp8.py#L1196-L1237)中 `vision_tower.transformer.layers.0.attention.qkv_proj` 应保留高精，`vision_tower_extra.linear` 不能跟着被跳过。比较文本和图文输入时，先取首层投影和视觉 embedding 的有限值比例、范数与逐项误差。

</details>

<a name="ascend先分清旧版兼容与当前拒绝路径"></a>

### Ascend 量化路径与硬件限制

#### W8A8 从逐层描述到 CANN

**跟一层 `W8A8_DYNAMIC`。** 固定版用 ModelSlim 导出的权重时，[指定 `--quantization ascend`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/user_guide/feature_guide/quantization.md#L185-L187)。[`AscendModelSlimConfig`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/quantization/configs/modelslim_config.py#L525-L541)允许 HF 配置只标格式。若逐参数描述尚空，[`maybe_update_config`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/quantization/configs/modelslim_config.py#L1031-L1055)才读 `quant_model_description.json`，合入元数据并提取 KV 配方。LLM Compressor 导出的 compressed-tensors 走另一套分派。

**检查乘法的四个输入。** 前述 rank 上，二维浮点激活 `[M,2048]` 按行变为 INT8，产生 M 个尺度。[实际乘法](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/quantization/methods/w8a8/w8a8_dynamic.py#L111-L143)读这对张量和 INT8 权重 `[2048,768]`、`weight_scale[768]`，输出 `[M,768]`，恢复输入 dtype。装载后另存的 `weight_scale_fp32` 没有作为这次调用的权重尺度传入。看见预量化输入，就把上游生成它的时间也算进投影。

**对照同一份通用 block-FP8 checkpoint。** 910B2 属于 A2。固定版普通 Linear 可先展开到模型精度，再调用非量化 GEMM。升级到 [v0.35.0rc2](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/vllm_ascend/quantization/configs/fp8_config.py#L166-L183)，未跳过的量化层要通过硬件能力检查，A2/A3 在此拒绝。950PR/950DT 默认转为 MXFP8，显式 `native` 才有机会直接用原块尺度。先核对[分片、末块和专家限制](platform.md#同一块-fp8-权重如何落地)。

<details>
<summary>从 ModelSlim 走到 CANN · 查注册表、预量化输入、NZ 格式和主机 API</summary>

- **选择与分配。** 对普通合并投影，[`get_quant_type_for_layer`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/quantization/configs/modelslim_config.py#L403-L439)拒绝把残缺的常规分片和融合别名拼起来，分片类型冲突也报错。`FLOAT` 经 [`get_quant_method`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/quantization/configs/modelslim_config.py#L821-L837)走非量化 Linear。有类型则按 [`(quant_type, layer_type)` 查注册表](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/quantization/configs/modelslim_config.py#L457-L474)，查不到抛 `NotImplementedError`。沿[列并行层](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/linear.py#L424-L456)进入 [`AscendLinearMethod`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/quantization/method_adapters.py#L74-L101)，`layer.quant_method.quant_method` 才是具体 scheme。
- **布局与调用。** [`AscendW8A8DynamicLinearMethod`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/quantization/methods/w8a8/w8a8_dynamic.py#L80-L143)先分配 INT8 `W[N,K]` 与逐输出通道 `weight_scale[N,1]`，装载后转为逻辑 `[K,N]`、尺度拉平。[`maybe_trans_nz`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/utils.py#L350-L404)检查设备策略、`weight_nz_mode` 及单例维度，融合预处理接管时这一步不会在这里执行。[适配器的 `apply`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/quantization/method_adapters.py#L209-L224)把输入转交 scheme。二维输入可在 `prepare_input_for_overlap` 先生成 `PreparedLinearInput`，普通输入则现场量化。两路都把逐 token 尺度和权重尺度分别送给 `npu_quant_matmul`，输出恢复输入指定的 dtype。
- **先查安装包。** [固定组合](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/community/versioning_policy.md#L24-L26)是 CANN 9.2.1、torch_npu [`2.10.0.post7`](https://github.com/Ascend/pytorch/blob/9b4e4ed2bc586783352d28bb8321efd5ffc3e73b/version.txt)。先读取安装包 `torch_npu/version.py` 的 `git_version`，再查该提交的 `third_party/op-plugin`。以 [CPython 3.11、aarch64 的 PyPI wheel](../kernels-compilers/platform.md#910b2--从-cann-调用到-ascend-c-分块) 为例，构建提交 [`3363ea5`](https://github.com/Ascend/pytorch/tree/3363ea59d49f3e08cfd8d4a1f532b756ccda0682/third_party) 锁定 [op-plugin `79a4271`](https://github.com/Ascend/op-plugin/blob/79a42714ebf7662b5a3f7361f2b86ebb3dc4a1e3/op_plugin/ops/opapi/QuantMatmulKernelNpuOpApi.cpp#L335-L366)。同版本源码 `9b4e4ed` 的 [op-plugin 子模块](https://api.github.com/repos/Ascend/pytorch/contents/third_party/op-plugin?ref=9b4e4ed2bc586783352d28bb8321efd5ffc3e73b) 为 `99398cf`。两份 op-plugin 中的 `op_plugin_functions.yaml` 和下文动态量化、量化矩阵乘、纯权重矩阵乘的三个 C++ 适配文件逐字节相同。此结论只覆盖这四个文件。
- **穿过 torch_npu。** 默认[逐 token、`dst_type_max=0`](https://github.com/Ascend/op-plugin/blob/99398cfb12724baaf18731d0c6a5833daecb59e7/op_plugin/config/op_plugin_functions.yaml#L6169)时，[`npu_dynamic_quant`](https://github.com/Ascend/op-plugin/blob/99398cfb12724baaf18731d0c6a5833daecb59e7/op_plugin/ops/opapi/DynamicQuantKernelNpuOpApi.cpp#L87-L107)选 V2，[缺 V2 时兼容旧接口](https://github.com/Ascend/op-plugin/blob/99398cfb12724baaf18731d0c6a5833daecb59e7/op_plugin/ops/opapi/DynamicQuantKernelNpuOpApi.cpp#L159-L169)。对于带 `pertoken_scale` 的 INT8×INT8，[跳过 `trans_quant_param`](https://github.com/Ascend/op-plugin/blob/99398cfb12724baaf18731d0c6a5833daecb59e7/op_plugin/ops/opapi/QuantMatmulKernelNpuOpApi.cpp#L297-L299)，检查[权重的物理存储描述](https://github.com/Ascend/op-plugin/blob/99398cfb12724baaf18731d0c6a5833daecb59e7/op_plugin/ops/opapi/QuantMatmulKernelNpuOpApi.cpp#L73-L77)，[NZ 走 `aclnnQuantMatmulWeightNz`，其余走 `aclnnQuantMatmulV5`](https://github.com/Ascend/op-plugin/blob/99398cfb12724baaf18731d0c6a5833daecb59e7/op_plugin/ops/opapi/QuantMatmulKernelNpuOpApi.cpp#L335-L366)。所需符号缺失会[直接报错](https://github.com/Ascend/op-plugin/blob/99398cfb12724baaf18731d0c6a5833daecb59e7/op_plugin/ops/opapi/QuantMatmulKernelNpuOpApi.cpp#L147-L161)。查 [msprof 时间线和算子明细](https://www.hiascend.com/doc_center/source/en/mindstudio/830/TITools/Profiling/atlasprofiling_16_0037.html)时分开记录主机 API、设备任务和实际布局，别把 API 名当成设备核名。

**主线多了一个生产者。** [`51133d9` 的 `apply`](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/quantization/methods/w8a8/w8a8_dynamic.py#L116-L158)可直接取融合激活的 `data / scale / orig_dtype`。在投影前找不到独立的 `npu_dynamic_quant` 时，回查上一层交出的对象和量化键，再计算生产者与消费者的合计耗时。通用 FP8 checkpoint 另看[硬件门槛](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/quantization/configs/fp8_config.py#L24-L48)与[两种 `fp8_mode`](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/docs/source/user_guide/feature_guide/quantization.md#L105-L135)，尤其要区分 A2 上固定版的展开和新版的拒绝。

</details>

<details>
<summary>追溯预量化输入、通用 FP8、950 权重与专家路径，以及 W4A4 变慢的消融</summary>

- **`65278fb` 多了一种预量化输入。** [后续 W8A8_DYNAMIC](https://github.com/vllm-project/vllm-ascend/blob/65278fbc5d0254edca06301638577800bd054eef/vllm_ascend/quantization/methods/w8a8/w8a8_dynamic.py#L116-L158) 除了固定版的两条路径，还可消费融合算子生成的 `QuantizedActivation`。[配套 vLLM](https://github.com/vllm-project/vllm/blob/9d86a6a39254f81fc16a0d45b6c1c4c6162f9d27/vllm/model_executor/layers/fusion/quant_activation.py#L82-L105) 在其他分支需要原始输入时不向生产者暴露量化能力；若已传入量化对象但 key 与 `kInt8DynamicTokenSym` 不符，会触发断言，不会静默重新量化。
- **A2 配方不是单变量实验。** [Qwen3.8-27B 的 SIT 配置](https://github.com/vllm-project/vllm-ascend/blob/65278fbc5d0254edca06301638577800bd054eef/tests/SIT/cases/models/configs/Qwen/Qwen3.8-27B-w8a8-A2.yaml#L13-L42) 同时启用 TP2、前缀缓存、MTP（3 个投机 token） 和 FULL_DECODE_ONLY，不能用作只改精度的对照。
- **沿固定平台核对通用 block-FP8 Linear。** [格式检查](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/quantization/configs/fp8_config.py#L45-L59)要求块尺度和动态激活，另查[跳过层与方法选择](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/quantization/configs/fp8_config.py#L81-L100)。[Linear 构造](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/quantization/methods/w8a8/fp8_block.py#L177-L182)只在 `is_950()` 创建 MXFP8 方法。[装载后处理](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/quantization/methods/w8a8/fp8_block.py#L199-L239)中，吸收入注意力的投影会提前返回，未启用 MXFP8 或分组维度不合适时保留模型 dtype。[实际调用](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/quantization/methods/w8a8/fp8_block.py#L250-L259)可走 `unquantized_gemm`。在 A2 上，checkpoint 名称含 FP8 不能证明原生 FP8 乘法。具体模型能否加载还受其他层和配置限制。
- **后续版本在哪一步拒绝通用 FP8？** `65278fb` 的 [`fp8_config.py`](https://github.com/vllm-project/vllm-ascend/blob/65278fbc5d0254edca06301638577800bd054eef/vllm_ascend/quantization/configs/fp8_config.py)先查 FP8 matmul 能力。**A2/A3、Atlas 300I DUO 在这条通用 checkpoint 路径上启动即拒绝**。改选 BF16 release 或目标设备支持的量化 checkpoint。[v0.35.0rc1 的硬件检查](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc1/vllm_ascend/quantization/configs/fp8_config.py#L24-L38)也会拒绝，不能倒推到固定平台。`65278fb` 的[上游验证 pin](https://github.com/vllm-project/vllm-ascend/blob/65278fbc5d0254edca06301638577800bd054eef/.github/vllm-main-verified.commit)是 `9d86a6a`，与本节另外核对的 GPU 主线不是一对。
- **950PR/950DT 的两条执行方式。** [`65278fb` 指南](https://github.com/vllm-project/vllm-ascend/blob/65278fbc5d0254edca06301638577800bd054eef/docs/source/user_guide/feature_guide/quantization.md)及 [`fp8_block.py`](https://github.com/vllm-project/vllm-ascend/blob/65278fbc5d0254edca06301638577800bd054eef/vllm_ascend/quantization/methods/w8a8/fp8_block.py)：默认 `mxfp8` 把 FP8 checkpoint tile 解量化后重编为每 32 值一份 E8M0 scale；显式 `native` 保留 E4M3 与每 128×128 tile 的 FP32 scale，走 G-B matmul / grouped matmul。后者要求 TP shard 与 fused projection 内部边界满足 tile 约束，且不支持 dynamic EPLB 或 fused MC2/MegaMoE 专家路径；检查 [方案单测](https://github.com/vllm-project/vllm-ascend/blob/65278fbc5d0254edca06301638577800bd054eef/tests/ut/quantization/methods/w8a8/test_fp8_block.py)，并留意 attention 吸收的 `kv_b_proj` 等单层例外。拒绝、重新量化和原样保留是三种行为。
- **用 ModelSlim 做纯权重量化时，W8 和 W4 有何差别？** [v0.35.0rc1 的模型表](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc1/docs/source/user_guide/release_notes.md#L12-L15)逐项区分 A2/A3 与 950DT 的 W/A、主 KV 和 indexer。12 月 29 日合入的 [#19817](https://github.com/vllm-project/vllm-ascend/pull/19817) 另在 950 接入 `W8A16_FP8`。[Linear](https://github.com/vllm-project/vllm-ascend/blob/875c159f784d94a39d9099d87dd6c55503e77370/vllm_ascend/quantization/methods/wna16/w8a16_fp8.py#L34-L90) 的 E4M3 权重按输出通道缩放，输入保留 BF16/FP16，`npu_weight_quant_batchmatmul` 经 `antiquant_scale` 解量化。[专家分支](https://github.com/vllm-project/vllm-ascend/blob/875c159f784d94a39d9099d87dd6c55503e77370/vllm_ascend/quantization/methods/wna16/w8a16_fp8.py#L119-L130)拒绝 CANN MegaMoe。[W4A16_MXFP4 Linear](https://github.com/vllm-project/vllm-ascend/blob/875c159f784d94a39d9099d87dd6c55503e77370/vllm_ascend/quantization/methods/wna16/w4a16_mxfp4.py#L116-L145) 在 TP 切开 32 值组时对输入和打包权重补零，恢复全局组边界。PR 早期实测 Qwen3-30B-A3B 单 950DT、TP1、随机 512 入/2,048 出、并发上限 96，BF16、W8A16、W4A16 分别为 3,688、4,723、4,913 output tok/s。W4 用 `051dbe1`，复用同机前两组数据。MMLU-Redux 上，W8 和 W4 分别答对 2,512 和 2,462 题（共 3,000 题）。同栈 BF16 分数与最终修订版硬件复测仍缺。
- **同一份 W4A4，多一个 token 会换舍入规则吗？** [#27498](https://github.com/vllm-project/vllm-ascend/pull/27498) 在 950 上发现 Qwen4-35B-A3B 的 prefill 从 255 增到 256 token，AllGather 路由会改用 `MAX_EXPONENT`。12 月 29 日合入的 [ModelSlim 特例](https://github.com/vllm-project/vllm-ascend/blob/78fcdc2522c8c191601d6249fa0fc09745be4cab/vllm_ascend/models/qwen4_exp/modelslim_moe.py#L26-L74)要求 BF16、SiLU、组长 32 和实际 expert TP=1。以 TP1、无 EP 为例，BF16 或 MXFP4 KV 均可触发。[符合条件的 AllGather](https://github.com/vllm-project/vllm-ascend/blob/78fcdc2522c8c191601d6249fa0fc09745be4cab/vllm_ascend/models/qwen4_exp/modelslim_moe.py#L86-L114) 在 top-k 展开前逐 token 打包，用 [FP4_CEIL 与 round](https://github.com/vllm-project/vllm-ascend/blob/78fcdc2522c8c191601d6249fa0fc09745be4cab/vllm_ascend/models/qwen4_exp/mxfp4.py#L11-L31)，标准 MoE 拆开 GMM1 与激活，MegaMoE 仍自行量化。PR 的单 950DT、W4A4C4、eager、并发 1、2,048 入/33 出消融中，保留相同 query 打包后，加入专家改动使五条请求的中位解码耗时从 109.03 升至 111.53 ms/token。该实验用补丁 `fb4513e`。组峰值 1.75 时，CANN 和 ModelSlim FA3 的尺度仍分别为 0.25 和 0.5。
- **CANN 是另一个契约。** [CANN `WeightQuantBatchMatmulV2` 源码说明](https://gitcode.com/cann/ops-nn/blob/master/matmul/weight_quant_batch_matmul_v2/README.md)和 [CANN 9.1 fused weight-only 接口](https://www.hiascend.com/document/detail/en/CANNCommunityEdition/910/API/aolapi/context/ops-transformer/aclnnWeightQuantMatmulAllReduceAddRmsNorm.md)列出 packing、transpose、group/scale 以及 A2 通信域等限制；后者 **是特定融合算子**，不能用它的 INT4 接口推导其他算子也接受同一种 layout，更不等于 FP4×FP4。先按目标型号与安装版本核对 operator API。

**纯权重算子怎样还原 K 和 N？** 上面 GitCode 的旧说明本轮未能重新打开。可独立查固定组合下的 [`npu_weight_quant_batchmatmul`](https://github.com/Ascend/op-plugin/blob/99398cfb12724baaf18731d0c6a5833daecb59e7/op_plugin/config/op_plugin_functions.yaml#L7062)。[适配层](https://github.com/Ascend/op-plugin/blob/99398cfb12724baaf18731d0c6a5833daecb59e7/op_plugin/ops/opapi/WeightQuantBatchMatmulV2KernelNpuOpApi.cpp#L54-L83)把 INT32 或 FP32 载体按 8 个四位值还原，UINT8 还须通过 `weight_dtype` 指定四位类型才按 2 个值还原。转置视图放大 K，否则放大 N。[非零反量化组长](https://github.com/Ascend/op-plugin/blob/99398cfb12724baaf18731d0c6a5833daecb59e7/op_plugin/ops/opapi/WeightQuantBatchMatmulV2KernelNpuOpApi.cpp#L99-L106)要小于还原后的 K 且为 32 的倍数。[950 及以上的 NZ 路径](https://github.com/Ascend/op-plugin/blob/99398cfb12724baaf18731d0c6a5833daecb59e7/op_plugin/ops/opapi/WeightQuantBatchMatmulV2KernelNpuOpApi.cpp#L121-L153)优先查 `aclnnWeightQuantBatchMatmulNz`，缺符号不会改走 V2。这里核到的是主机侧形状检查和调用顺序。

</details>

#### INT8 KV 从写页到第一次读取

**固定版的静态 C8。** 同机普通 GQA、无 KV transfer 时，[`create_weights`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/quantization/methods/kv_cache/kv_c8.py#L119-L138)会替换层的实现类。[`AscendC8AttentionBackendImpl.forward`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/attention_v1.py#L1414-L1446)先写量化页。非图捕获时，[`DecodeOnly`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/attention_v1.py#L1593-L1625) 要求块长为 32 的倍数，把 INT8 页和反量化尺度交给 BNSD FIA。`ChunkedPrefill` 另检查[整个 prefill 子批](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/attention_v1.py#L1684-L1717)。有原始浮点 K/V 且全是首段才直接使用它们。混入一条续段会让这个子批一起展开历史，其他首段也会读到经过量化的 K/V。排查同一提示在混批后变动时，先冻结该提示的 token，比较这一层的输入和输出。图捕获先转 `full_graph_fia`。具体 offset 反例和计数方法见[固定平台实验](platform.md#固定平台实验)。

**切换到 QFA 后再算一次。** A2/A3 另有动态 Q/K、静态 V 的 INT8 路径。D=128 时，每个 token、每个本地 KV 头要存 128 B K、4 B K 反量化尺度和 128 B V。还要查 V 的校准值、物理页跨度与实际读取路径。旧版静态 C8 的首段判断不能直接搬来。

<details>
<summary>版本对照 · 旧 C8、QFA 的声明和设备检查、A3 容量报告</summary>

**同为 `--kv-cache-dtype int8`，换版后仍走上面的 FIA 吗？** [vLLM v0.36.0](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/vllm/v1/kv_cache_interface.py#L116-L128) 优先查询注册的 handler，Ascend 的 [int8](https://github.com/vllm-project/vllm-ascend/blob/3f890258a62f558a234ab4d8b8c9bd4c1223eb41/vllm_ascend/core/kv_cache_dtype_handlers.py#L48-L58) 返回 `CUSTOM`，与内置 `int8_per_token_head` 分开。Ascend [v0.35.0rc1](https://github.com/vllm-project/vllm-ascend/blob/4ec488863837a0b4562a6217c302c3fa96652d9f/docs/source/user_guide/release_notes.md#L3-L5) 对齐 vLLM v0.35.0，main `3f89025`（[验证 pin](https://github.com/vllm-project/vllm-ascend/blob/3f890258a62f558a234ab4d8b8c9bd4c1223eb41/.github/vllm-main-verified.commit) 为 `15ed2a4`）另作源码对照。

- **看权重和后端。** `v0.35.0rc1` 已按 [dtype 和权重声明](https://github.com/vllm-project/vllm-ascend/blob/4ec488863837a0b4562a6217c302c3fa96652d9f/vllm_ascend/utils.py#L1792-L1808) 选择 [AscendQFA3Int8Impl](https://github.com/vllm-project/vllm-ascend/blob/4ec488863837a0b4562a6217c302c3fa96652d9f/vllm_ascend/attention/attention_v1.py#L135-L145)。[Qwen3.8-27B 指南](https://github.com/vllm-project/vllm-ascend/blob/3f890258a62f558a234ab4d8b8c9bd4c1223eb41/docs/source/tutorials/models/Qwen3.8-27B.md#L33-L45)中，A2/A3 的 `w8a8c8` 声明 `QK_INT8_DYNAMIC_V_INT8`。[主线](https://github.com/vllm-project/vllm-ascend/blob/3f890258a62f558a234ab4d8b8c9bd4c1223eb41/vllm_ascend/quantization/methods/kv_cache/kv_c8.py#L118-L142)仍能选旧的静态 C8，但已告警弃用。指定 `int8` 却缺少这两种配方时，普通 GQA [拒绝启动](https://github.com/vllm-project/vllm-ascend/blob/3f890258a62f558a234ab4d8b8c9bd4c1223eb41/vllm_ascend/attention/attention_v1.py#L639-L655)。
- **算一遍页内字节。** QFA [按 token、head 量化 K](https://github.com/vllm-project/vllm-ascend/blob/3f890258a62f558a234ab4d8b8c9bd4c1223eb41/vllm_ascend/attention/attention_int8_gqa.py#L317-L345)，V 用[按头校准的 FP32 scale](https://github.com/vllm-project/vllm-ascend/blob/3f890258a62f558a234ab4d8b8c9bd4c1223eb41/vllm_ascend/quantization/methods/kv_cache/kv_c8.py#L208-L232)，初始化为 1，需查 `fa_v.scale` 是否真实装载。[Q 也动态量化](https://github.com/vllm-project/vllm-ascend/blob/3f890258a62f558a234ab4d8b8c9bd4c1223eb41/vllm_ascend/attention/attention_int8_gqa.py#L401-L446)，prefill、decode 都交给 `quant_flash_attn`。若 K/V 头维同为 128，每层每个本地 KV head 每 token，BF16 为 512 B，[INT8 页内](https://github.com/vllm-project/vllm-ascend/blob/3f890258a62f558a234ab4d8b8c9bd4c1223eb41/vllm_ascend/attention/attention_int8_gqa.py#L67-L97)为 256 B 加 4 B 的 K descale，共 260 B（约 51%）。[950PR/950DT 的 MXFP8](https://github.com/vllm-project/vllm-ascend/blob/3f890258a62f558a234ab4d8b8c9bd4c1223eb41/vllm_ascend/quantization/methods/kv_cache/mxfp_c8.py#L63-L84) 则是 [256 + 8 = 264 B](https://github.com/vllm-project/vllm-ascend/blob/3f890258a62f558a234ab4d8b8c9bd4c1223eb41/vllm_ascend/attention/attention_c8_mxfp.py#L189-L220)，含两组 E8M0 scale。两者均未计页对齐、页外参数和递归状态。
- **910B2 能核到哪一步？** [A2 硬件表](https://github.com/vllm-project/vllm-ascend/blob/4ec488863837a0b4562a6217c302c3fa96652d9f/vllm_ascend/device/hardware_profile.py#L451-L473)已列出 QFA INT8，[构造时](https://github.com/vllm-project/vllm-ascend/blob/3f890258a62f558a234ab4d8b8c9bd4c1223eb41/vllm_ascend/attention/attention_int8_gqa.py#L148-L171)拒绝 PCP 和跳层量化。须核对 [V6 分页元数据](https://github.com/vllm-project/vllm-ascend/blob/3f890258a62f558a234ab4d8b8c9bd4c1223eb41/vllm_ascend/attention/attention_int8_gqa.py#L250-L272)与实际算子。[A2 示例](https://github.com/vllm-project/vllm-ascend/blob/3f890258a62f558a234ab4d8b8c9bd4c1223eb41/docs/source/tutorials/models/Qwen3.8-27B.md#L368-L409)还开了 TP2、MTP3 和图回放。[#21570](https://github.com/vllm-project/vllm-ascend/pull/21570) 在 **A3** 上报告 BF16 → INT8 为 8,799 → 17,459 块，与约减半的页内字节相符。摘要中的“四分之一”与页公式不符。910B2 上这条路径的速度和质量仍需同机配对。

</details>

<details>
<summary>从校准值到写页 · 主线 PCP 先收集再量化，A3 两组质量方向相反</summary>

**12 月 31 日的变化只落在相应实现。** [`v0.35.0rc2`](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/vllm_ascend/attention/attention_int8_gqa.py#L203-L214)仍拒绝 PCP。到了 `51133d9`，普通 GQA 由 [`int8` 和权重声明共同判断](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/utils.py#L1885-L1901)，[`get_impl_cls`](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/attention/attention_v1.py#L144-L153)选择 `AscendQFA3Int8Impl`。仍须[设备支持且未跳层](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/attention/attention_int8_gqa.py#L149-L166)。缺少校准键时 `fa_v.scale` [可能保持全 1](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/quantization/configs/modelslim_config.py#L1014-L1019)，选到了 QFA 也应检查各 TP 分片的[实装尺度](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/quantization/methods/kv_cache/kv_c8.py#L181-L205)。[加载测试](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/tests/ut/attention/test_qfa_impl_guards.py#L224-L233)用 FP32 的 0.1 检测中途是否经过 BF16。一旦舍入为 0.10009765625，最终转回 FP32 也无法恢复。

- **先验页，再查通信。** [`qfa_int8_cache_spec`](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/attention/attention_int8_gqa.py#L68-L109)按 `K / K_descale / V` 布局预算。8 个本地 KV 头、D=128、128 token 一页，内容为 `8 × 128 × (2 × 128 + 4) = 266,240 B`。本地头数和每头的 32 字节片段数都必须是 2 的幂。CPU 检查只改 D 为 96 或只改头数为 6，均在规划阶段抛错，尚未进入设备执行。
- **先收集，后量化。** [#28922](https://github.com/vllm-project/vllm-ascend/pull/28922) 保留本地 Q，[`reshape_and_cache`](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/attention/attention_int8_gqa.py#L311-L354)先按复制或分片 decode 的行数收集 K/V、对齐 slot，再量化并分别写三段。[本地没有 query 的 rank](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/attention/attention_int8_gqa.py#L411-L453)仍要参与分区写入，KV 共享读方则跳过写入。用[模拟双 rank 的测试](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/tests/ut/attention/test_qfa_impl_guards.py#L49-L103)核对 K descale 与 K、V 是否落到同一页同一偏移。网络上传输的 K/V 不能按落页后的 INT8 字节估算。
- **质量边界。** 上述 PR 的早期 A3 验证用 Qwen3-8B W8A8C8、TP2、并发 16、关闭前缀缓存，GSM8K 前 512 题。PCP 1→2 同时把设备从两张换到四张，eager 无投机答对 481→484 题，EAGLE3 提议 3 个 token 且 `FULL_DECODE_ONLY` 时为 481→478。两组没有吞吐对照，也未覆盖 910B2。

**A5 的混合精度 MLA 为什么出现两个模式号？** [Ascend #25511](https://github.com/vllm-project/vllm-ascend/pull/25511) 已合入。DeepSeek V4.1 的 ORI 与 CMP 行分别为 544 B 与 320 B。[元数据规划](https://github.com/vllm-project/vllm-ascend/blob/2c8fca8ac2717f0630267c520c4e5bd87156deb3/vllm_ascend/attention/dsa_v41.py#L1964-L1984)使用 `quant_mode=1`，同时给出稀疏索引宽度和批大小。将 1 原样传给编译版计算接口，会按 608 B 检查 544 B 的 ORI 行。[适配层](https://github.com/vllm-project/vllm-ascend/blob/2c8fca8ac2717f0630267c520c4e5bd87156deb3/vllm_ascend/ops/packaged_attention.py#L626-L659)因此把 1 转成[分派值 4](https://github.com/vllm-project/vllm-ascend/blob/2c8fca8ac2717f0630267c520c4e5bd87156deb3/vllm_ascend/ops/packaged_attention.py#L21)，选 CANN 随包的混合 FP8/FP4 `op_dsl` 路径。核查 trace 时需分开记录规划参数和计算参数。按该 PR 的运行要求，CANN weekly 需同时提供 mode 4 计算分派和能接收稀疏索引宽度提示的配套 metadata 算子。这里仅核对 A5 源码，固定组合能否运行仍待验证。

</details>

<details>
<summary>PCP 读码练习、混合页回收与静态 C8 的弃用边界</summary>

在 `51133d9` 的单测环境可用 `python -m pytest -q tests/ut/attention/test_qfa_impl_guards.py -k "pcp or cache_spec or v_cache_scale"` 选取上述用例。先预测模拟双 rank 下散写函数收到的槽号。每个 rank 三行（含填充）、一行 decode，复制模式应见 `[1,2,0,132,0]`，分片模式应见 `[1,2,0,131,132,0]`。0 是填充行归入的空块。这里给出上游用例的期望，本轮只单独执行了页规格函数。

- **混合页回收：不清掉 V scale 和恢复 V scale 是两件事。** [SAGE 的分页布局问题](https://workbench.sage.org.ai/#/topics/kv-quantization?view=analysis&problem=paged-layout)在 [Ascend #18485](https://github.com/vllm-project/vllm-ascend/pull/18485) 有个反例：V2 的 C8 MXFP8 路径[清掉 K、V 和动态 K scale](https://github.com/vllm-project/vllm-ascend/blob/fe686bc79a81bcc2cbcff5b1717b07ed67a66404/tests/ut/worker/test_attn_utils_v2.py#L871-L932)，跳过静态 V scale。但若同一物理页曾交给 Mamba 整页改写，跳过清零也保不住原值。[页重分配](https://github.com/vllm-project/vllm-ascend/blob/fe686bc79a81bcc2cbcff5b1717b07ed67a66404/vllm_ascend/worker/v2/utils.py#L109-L147)还要从该层的 scale 重新填满页内所有 kernel block。[回归测试](https://github.com/vllm-project/vllm-ascend/blob/fe686bc79a81bcc2cbcff5b1717b07ed67a66404/tests/ut/worker/test_model_runner_v2.py#L1803-L1826)先污染整页再核对恢复顺序和字节；只测首次分配会漏掉这个错误。
- **C8 的弃用范围。** [Ascend #28214](https://github.com/vllm-project/vllm-ascend/pull/28214) 给 [GQA INT8 伪量化](https://github.com/vllm-project/vllm-ascend/blob/3f890258a62f558a234ab4d8b8c9bd4c1223eb41/vllm_ascend/quantization/methods/kv_cache/kv_c8.py#L117-L125)和[旧 MLA INT8 路径](https://github.com/vllm-project/vllm-ascend/blob/3f890258a62f558a234ab4d8b8c9bd4c1223eb41/vllm_ascend/quantization/methods/kv_cache/kv_c8.py#L33-L45)加了警告，代码仍可运行。前者建议迁往 A8C8 QFA，后者不涉及 FP8 QuantFlashMLA。
- **一行写了几次？** [Ascend #27885](https://github.com/vllm-project/vllm-ascend/pull/27885) 合入前，PCP AllGather 后一次调用向同一位置写两份相同的 K/V 字节。[新路径](https://github.com/vllm-project/vllm-ascend/blob/34fe57ce7e40e034bb33fff6b97002a12c2b4ece/vllm_ascend/attention/sfa_v1.py#L2008-L2024)把 K、RoPE 和尺度当作一行写回，INT8 视图保留 FP8 位模式，indexer 另算。GLM-5.3 W4A8C8、8×950DT、PCP8/EP8、TP1、eager 下，`78db716` 与 `8ae6666` 各取一个 16,384 token 预填步，层 0 的 656 B 行写回耗时在八个 rank 上平均为 31.840 和 20.054 µs。另测并发 1、64K/128K 入、1 出，三种前缀命中与长度组合的 req/s 变化均小于 1%。

</details>

### GPU 与 KV：记录实际读写路径，不只抄格式表

#### 同一层的 M 从 31 变到 32 时换了什么

**在 SM90 上，先确认已选中 FlashInfer / DeepGEMM 动态 block-FP8 Linear，再看这张表。** M 是本步真正进入乘法的行数，31 行补到 32 行就按 32 算。输入仍是 BF16，两个分支共享装载后的权重。

| 进入上述动态实现的实际行数 M | 追到的调用 | 应在 trace 中查什么 |
|---|---|---|
| M < 32，未开批次不变模式 | FlashInfer swapAB，收 BF16，在内部转 FP8 | 主线先调用 `input.contiguous()`，检查切片是否引入复制。找不到独立量化核也可能做了量化。 |
| M ≥ 32，或 `VLLM_BATCH_INVARIANT=1` | `per_token_group_quant_fp8` → `fp8_gemm_nt` | 激活尺度按列主序组织，记下 UE8M0 开关、量化与乘法合计耗时。 |

<details>
<summary>先核对选核资格 · 设备、形状、环境变量和未使用的激活尺度</summary>

1. **创建参数。** 固定版 [`Fp8Config.get_quant_method`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/model_executor/layers/quantization/fp8.py#L177-L207)区分跳过层、Linear、专家和 KV。普通序列化 block-FP8 Linear 在 [`create_weights`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/model_executor/layers/quantization/fp8.py#L292-L354)分别注册 `weight` 与 `weight_scale_inv`，把权重和激活的 `QuantKey`、分片形状及输入输出 dtype 传给 `init_fp8_linear_kernel`。逐张量路径则用 `weight_scale`。[装载后](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/model_executor/layers/quantization/fp8.py#L385-L416)还可能为合并矩阵重新统一尺度。
2. **选择候选。** [固定版](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/model_executor/kernels/linear/__init__.py#L730-L764)和[主线](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/kernels/linear/__init__.py#L717-L750)按激活的分组方式进入块量化候选。主线对 [CUDA 候选表](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/kernels/linear/__init__.py#L429-L440)先查 [`linear_backend_per_quant` 中的 `fp8_block_w8a8`](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/kernels/linear/__init__.py#L312-L324)，再看全局设置。[筛选列表为空](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/kernels/linear/__init__.py#L341-L373)会告警并恢复默认候选。列表非空却[全部被禁用或不满足条件](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/kernels/linear/__init__.py#L594-L614)时，[最终抛错](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/kernels/linear/__init__.py#L679-L701)。开了 `--linear-backend` 仍要看 `type(layer.quant_method.fp8_linear)`。选核日志由固定版的 `info_once` 变成主线的 `debug_once`，均无法逐步证明走了哪条分支。
3. **查实际乘法。** 以 [`FlashInferFp8DeepGemmDynamicBlockLinearKernel`](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/kernels/linear/fp8/flashinfer.py#L156-L202)为例，[两个子实现必须同时支持](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/kernels/linear/fp8/block_base.py#L188-L225)。检查 [SM90、FlashInfer 符号与 `VLLM_BLOCKSCALE_FP8_GEMM_FLASHINFER`](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/utils/flashinfer.py#L1445-L1493)，BF16 输入输出、E4M3FN 权重、N 为 64 的倍数、K 为 128 的倍数仅是部分要求。还要查 [1×128 激活分组和 DeepGEMM 模型过滤](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/kernels/linear/fp8/deep_gemm.py#L62-L93)。两路共用装载后权重。普通 BF16 输入经 [`apply_weights`](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/kernels/linear/fp8/block_base.py#L102-L156)展成二维。这个类设 `apply_input_quant=False`，交给 `apply_block_scaled_mm` 的 `As` 甚至可以是未初始化的占位张量。真正的激活量化在表中两条子路径里。

**更早的失败点。** 对固定版 [`validate_fp8_block_shape`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/model_executor/layers/quantization/utils/fp8_utils.py#L1296-L1344)做 CPU 检查，K=4096、块 128×128、默认未豁免形状校验。合并矩阵的本地输出宽度 `[128,64]` 在 TP1 通过，颠倒成 `[64,128]` 报错。TP2 且总输出宽度为本地的两倍时两种都报错。只对未按输出维分片的合并矩阵，检查才放过最后一个分段。通过这里仍须核对后端限制。

</details>

<details>
<summary>复制运行 · 用 Python 重放 31 和 32 行，检查批次不变模式和连续化</summary>

**可复核的边界。** 将 [固定版](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/model_executor/kernels/linear/scaled_mm/flashinfer.py#L262-L313)与[主线](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/kernels/linear/fp8/flashinfer.py#L274-L326)的分派函数单独取出，用同形状对象、普通条件选择和记录调用名的替身做 CPU 检查。M=31、32 依次走表中第一、二行。开启批次不变后都走第二行。这个检查只覆盖已选中该实现之后的控制流。图填充若把 31 行补到 32 行，应按 32 核对。另一类 [SM100/103 的 TRT-LLM 与 CUTLASS 选择](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/kernels/linear/fp8/flashinfer.py#L404-L432)先看 skinny 计划，再查 `M×N`、K 对齐、尺度 stride 和连续性，不能套用 32 行阈值。

在上面两份 vLLM 源码的根目录分别运行。只对本地已核对的原函数做测试，将 `torch.cond` 换成普通条件调用。主线小矩阵分支比固定版多见一次 `contiguous`，已连续时可以复用存储。这里没有编译计算图或执行 GPU 算术。

```bash
python3 -B - <<'PY'
from __future__ import annotations
import ast
from pathlib import Path
from types import SimpleNamespace as NS

base = Path("vllm/model_executor/kernels/linear")
p = next(f for f in (base/"fp8/flashinfer.py", base/"scaled_mm/flashinfer.py")
         if f.is_file() and "_dynamic_flashinfer_deepgemm_blockscale_gemm_impl" in f.read_text())
name = "_dynamic_flashinfer_deepgemm_blockscale_gemm_impl"
node = next(n for n in ast.parse(p.read_text()).body if getattr(n, "name", "") == name)
events = []
torch = NS(bfloat16="bf16", empty=lambda *a, **k: None,
           cond=lambda flag, yes, no, args: (yes if flag else no)(*args))
envs = NS()
def flashinfer_fp8_blockscale_gemm(**kw):
    events.append("swapAB")
def per_token_group_quant_fp8(x, **kw):
    assert kw["group_size"] == 128 and kw["column_major_scales"]
    events.append("quant")
    return x, None
def fp8_gemm_nt(*args, **kw):
    events.append("NT")
exec(compile(ast.Module([node], []), str(p), "exec"))
for invariant in (False, True):
    envs.VLLM_BATCH_INVARIANT = invariant
    for m in (31, 32):
        events.clear()
        x = NS(shape=(m, 4096), device="cpu")
        x.contiguous = lambda: events.append("contiguous") or x
        globals()[name](x, NS(shape=(2048, 4096)), None, 128, False)
        print(invariant, m, events)
PY
```

实机诊断用相同权重、相同前 31 行和同一个追加行，先分别跑 31、32，再以带步幅的列切片复测。核对前 31 行误差、复制字节、量化与乘法总时间。若禁用这个类或图把两组都填到 32，先重查实际路径。

</details>

<details>
<summary>序列化与在线量化、批次不变、SGLang 与 AMD 提案的适用范围</summary>

- **vLLM 加载和 dispatch。** [`fp8.py`](https://github.com/vllm-project/vllm/blob/a4050053a9d21a1cc4f53c57da65ed018fb0e600/vllm/model_executor/layers/quantization/fp8.py)中的 `Fp8Config` 服务 serialized FP8；BF16/FP16 在 load-time 量化走独立的 [online method](https://github.com/vllm-project/vllm/blob/a4050053a9d21a1cc4f53c57da65ed018fb0e600/docs/features/quantization/online.md)，例如 `fp8_per_block`（权重 128×128、激活 1×128 的 FP32 scale）与 `mxfp8`（1×32 E8M0）。[硬件/fallback 矩阵](https://docs.vllm.ai/en/stable/features/quantization/)把 W8A8→W8A16、W4A4→W4A16 与 native kernels 分开；在线 MXFP4 的 linear 和 MoE 也可能用不同 activation 格式。报结果时附上真正选中的 backend。
- **在线转换覆盖哪些层？** [SGLang v1.0.1 的 `nvfp4_online`](https://github.com/sgl-project/sglang/blob/v1.0.1/docs/docs/advanced_features/quantization.mdx#L904-L917) 在 dense 模型装载时转换 BF16/FP16 Linear。分片 N、K 须为 32 的倍数，否则[保留原精度](https://github.com/sgl-project/sglang/blob/v1.0.1/python/sglang/srt/layers/quantization/nvfp4_online.py#L227-L265)。逐 token 的激活尺度需要 FlashInfer CuTe DSL，显式选不兼容的 GEMM 会报错。FP8 checkpoint 可重编码符合条件的专家，dense Linear 仍用 FP8。[#34302](https://github.com/sgl-project/sglang/pull/34302) 的 Qwen3.6-27B 单 B300、B=1、解码 1,024 token 三次均值从 BF16 的 99.99 升至 182.57 tok/s。另在每组四卡 DP4 的 AIME26 thinking 下，avg@8 为 94.58% → 94.17%，生成量从 787 万增至 874 万 token，总耗时从 33.4 降至 25.5 分钟。
- **同一数值方案也能走完全不同的物理路径。** [GPU FP8 linear 的 `apply`](https://github.com/vllm-project/vllm/blob/a4050053a9d21a1cc4f53c57da65ed018fb0e600/vllm/model_executor/layers/quantization/fp8.py#L434-L477)在 batch-invariant 模式会区分 block 与非 block 量化；后者若选中的 scaled-MM 不满足该模式，就在 forward 中展开 BF16 权重并调用 linear，并非所有 FP8 都展开。反过来，[LUT-B MoE 的装载分支](https://github.com/vllm-project/vllm/blob/a4050053a9d21a1cc4f53c57da65ed018fb0e600/vllm/model_executor/layers/quantization/online/lut_b.py#L52-L100)在受支持的 SM107 和对齐 shard 上把 3-bit 索引、码本和 scale 打成 native tile；[emulation](https://github.com/vllm-project/vllm/blob/a4050053a9d21a1cc4f53c57da65ed018fb0e600/vllm/model_executor/layers/fused_moe/experts/lut_b_moe.py#L4-L10)在 **load 时**展开权重，在 **每次 GEMM 前**对 activation 做 MXFP8 量化再解量化。后者有助查质量，不能拿它预测原生路径的显存与速度。
- **批次不变的承诺跟哪个版本走？** FlashInfer 的 `bmm_fp8(backend="auto", batch_invariant=True)` 在 [v0.7.8](https://github.com/flashinfer-ai/flashinfer/blob/v0.7.8/flashinfer/gemm/batch_invariant/api.py#L91-L98) 限 SM100/103/107。[#11036](https://github.com/flashinfer-ai/flashinfer/pull/11036) 曾用 cuDNN Frontend 1.36 扩到 SM90，12 月 29 日 [#11312](https://github.com/flashinfer-ai/flashinfer/pull/11312) 已撤回。[主线入口](https://github.com/flashinfer-ai/flashinfer/blob/491a31d6c92cc078626a60852821960d500ffd2f/flashinfer/gemm/batch_invariant/api.py#L572-L592)仍查设备，不能据一条已合入的 PR 判定 Hopper 可用。

**长提示就会换精度吗？** [vLLM 草案 #78856](https://github.com/vllm-project/vllm/pull/78856) 为单张 MI355X 上的 Muse-Glimmer-1.5-30B-NVFP4 目标 MLP 提供可选路径，需装有 `hipcc`、TP1 且[显式选择 AITER](https://github.com/vllm-project/vllm/blob/f292fff6a8c697e2e864451969d28319b8188ab5/docs/models/supported_models.md#L879-L893)。[分派看本步矩阵行数](https://github.com/vllm-project/vllm/blob/f292fff6a8c697e2e864451969d28319b8188ab5/vllm/models/muse_glimmer/amd/nvfp4.py#L480-L493)，达到 [3,072 行](https://github.com/vllm-project/vllm/blob/f292fff6a8c697e2e864451969d28319b8188ab5/vllm/models/muse_glimmer/amd/nvfp4.py#L368-L396)且有打包的 scale、未处于编译中时，才把权重临时转成 MXFP8，激活也从 FP4 改为 MXFP8。同一步里的解码行也会换精度。作者单独对照 MLP 下投影的两条路径。计入转换后，耗时中位数在 2,048 行从 0.541 升至 1.270 ms，在 3,072 行从 0.807 降至 0.639 ms。默认路径计时未含激活的 FP4 舍入，换精度也会改变输出。

截至北京时间 2027-01-01 04:17，#78856 仍为草案，标记 `needs-rebase`。

</details>

#### KV 的读集、解码位置与混合精度

先固定 active batch，对比相同的页号、有效 token 和注意力掩码。分别查写入的编码、读取后有没有临时浮点副本、QK 与 PV 各用了几次尺度。下列两个滑窗实测的基线和卡型不同。

在 SGLang 的 A2 DSA 例子里，主缓存能用 INT8，[草稿模型若读不了打包记录](https://github.com/sgl-project/sglang/blob/17f75650225b8be206dac66ca6f628fb5ba25f7a/python/sglang/srt/mem_cache/kv_cache_dtype.py#L190-L227)，就另用模型计算精度，dtype 标记改回 `auto`。同时记目标、索引和草稿三份分配，再找谁把码字还原成浮点。

<details>
<summary>H100、B200 · 滑窗层读量、质量和 FP8 尺度被乘两次的回归</summary>

- **少量化几层，为什么反而更快？** [KV 量化的服务收益](https://workbench.sage.org.ai/#/topics/kv-quantization?view=analysis&problem=serving-benefit)取决于省下多少历史读取。滑窗层只读有限历史，量化开销却仍在。[vLLM 图 3、表 3 和表 5](https://vllm.ai/blog/2026-04-22-fp8-kvcache)中，H100、gpt-oss-20b、v0.19.1 单并发下，全层 FP8 和滑窗层保留 BF16 的方案相对 BF16 的 ITL 拟合交点分别为 22,109 和 7,659 个输入 token。另一组并发 8、150 请求、约 20k 输入/2k 输出下，BF16、全 FP8、滑窗保留 BF16 依次为 831.6、853.0、871.8 output tok/s，TTFT 中位数却是 468.9、451.7、456.4 ms。吞吐最高的方案并非首字最快；换窗口、头维或后端，要重测交点。
- **同样是滑窗，保留 FP8 还是 BF16？** [vLLM v0.36.0](https://github.com/vllm-project/vllm/blob/v0.36.0/docs/features/quantization/quantized_kvcache.md#L72-L92) 的 `--kv-cache-dtype nvfp4_swa_fp8` 在 SM100 FlashInfer TRT-LLM 路径给全注意力层用 NVFP4、滑窗层用 FP8。[层号跳过规则](https://github.com/vllm-project/vllm/blob/v0.36.0/vllm/model_executor/layers/attention/attention.py#L333-L356)仍优先，不能再指定跳过整类滑窗。[#69031](https://github.com/vllm-project/vllm/pull/69031) 的 North-Mini-Code-1.0-fp8（13 层全注意力、36 层滑窗），单 B200、24,576 入/4,096 出、禁前缀缓存、并发上限 128、640 条请求下，滑窗用 BF16、FP8、NVFP4 的 TPOT 中位数依次为 28.2、25.5、24.2 ms/token。另测 RULER 131K，混合方案得 65.2，高于全 NVFP4 的 63.7，低于全 BF16 的 68.5。
- **FP8 页读对了吗？** [vLLM #69049](https://github.com/vllm-project/vllm/pull/69049) 于 12 月 21 日合入主线，未进入 v0.36.0。[v0.36.0 标签](https://github.com/vllm-project/vllm/blob/v0.36.0/vllm/v1/attention/backends/flashinfer.py#L3051-L3094)的 FlashInfer TRT-LLM prefill 对 BF16 Q、FP8 KV 仍在展开时乘 K/V scale，又把[含尺度的系数](https://github.com/vllm-project/vllm/blob/v0.36.0/vllm/v1/attention/backends/flashinfer.py#L2685-L2697)传给两次矩阵乘。[合入代码](https://github.com/vllm-project/vllm/blob/c0c7867e8e01124fec91062216836edf06e1c913/vllm/v1/attention/backends/flashinfer.py#L3053-L3062)只传 attention scale 和 1。[回归用例](https://github.com/vllm-project/vllm/blob/c0c7867e8e01124fec91062216836edf06e1c913/tests/v1/attention/test_attention_backends.py#L1038-L1068)把 Q/K/V scale 设为 0.25/0.5/2，全用 1 会漏检。另一个问题在 decode，SM90/SM12x 上的主线 [#71013](https://github.com/vllm-project/vllm/pull/71013) 遇到 XQA 不支持的 `fp8_e5m2` 时按 KV 组[退到原生 FlashInfer](https://github.com/vllm-project/vllm/blob/27ea8d3607910e4b88ee8e4b5d604dfd9c234d9e/vllm/v1/attention/backends/flashinfer.py#L1245-L1256)。

</details>

<details>
<summary>SGLang 的主缓存、索引、模拟量化与按需解码</summary>

- **KV 不是权重格式的别名。** [SGLang 量化 KV 文档](https://github.com/sgl-project/sglang/blob/17f75650225b8be206dac66ca6f628fb5ba25f7a/docs/docs/advanced_features/quantized_kv_cache.mdx)与 [dtype dispatch](https://github.com/sgl-project/sglang/blob/17f75650225b8be206dac66ca6f628fb5ba25f7a/python/sglang/srt/mem_cache/kv_cache_dtype.py)展示：SM100 的 NVFP4 可原样供 prefill，另一个 prefill 路径先解为 FP8 workspace、decode 仍读 packed FP4；A2 的 INT8 特例面向兼容 DSA，512-rank latent + BF16 RoPE 和 FP32 scales 为 656 B/层/token（BF16 为 1152 B），并非所有 A2 模型的 KV dtype。主 KV、indexer KV 和 spec draft KV 各自检查兼容性；不能把 indexer INT8 与 HiCache 支持混到主 KV 路径。
- **压缩索引键，主 KV 也变小了吗？** 北京时间 12 月 30 日合入的 [SGLang Ling CSA](https://github.com/sgl-project/sglang/pull/62363) 把池化后的[完整块索引键](https://github.com/sgl-project/sglang/blob/60d23a1ef6c6791cfe9a70d26666fe45c3f03a03/python/sglang/srt/layers/attention/ling/csa_indexer.py#L181-L193)旋转后量化成 FP8。64 token 一页、每 4 个 token 共用一个索引键时，[16 组索引键（每组 128 B 键和 4 B 尺度）](https://github.com/sgl-project/sglang/blob/60d23a1ef6c6791cfe9a70d26666fe45c3f03a03/python/sglang/srt/layers/attention/ling/csa_ops.py#L10-L25)合计 2,112 B。选中物理槽位后，[FlashMLA](https://github.com/sgl-project/sglang/blob/60d23a1ef6c6791cfe9a70d26666fe45c3f03a03/python/sglang/srt/layers/attention/ling/csa_attention.py#L103-L139)仍读原始 BF16 MLA 缓存。该 PR 的 CPU 检查覆盖了未完成块的恢复和模拟提交，见[按接受前缀提交的例子](../decoding-acceleration/industry.md#验证一整窗拒绝后究竟留下了什么)。模型注册、CUDA 服务和跨机实测需另查。
- **有 FP4 编码器就能开 FP4 服务吗？** SGLang 主线 [#57589](https://github.com/sgl-project/sglang/pull/57589) 为 SM90 加了 [PyTorch NVFP4 编码](https://github.com/sgl-project/sglang/blob/5c47a79fe655017b264334d4d5f38b76beeb25da/python/sglang/srt/layers/quantization/kvfp4_tensor.py#L201-L229)，但 [CUDA 服务入口](https://github.com/sgl-project/sglang/blob/5c47a79fe655017b264334d4d5f38b76beeb25da/python/sglang/srt/arg_groups/kv_cache_hook.py#L271-L285)仍只允许 `is_sm100` 或 `is_sm120` 检查通过的设备指定 `nvfp4`。在昇腾，[Qwen4 的开关](https://github.com/sgl-project/sglang/blob/ef6a219974b686f464cc6bc7dbbada1064bdb487/python/sglang/srt/models/qwen4_exp.py#L2204-L2208)遇到非 `fp4_e4m3_block16` 缓存时，[一次调用](https://github.com/sgl-project/sglang/blob/ef6a219974b686f464cc6bc7dbbada1064bdb487/python/sglang/srt/models/qwen4_exp.py#L2331-L2341)用独立的 E4M3 尺度对压缩 K、V 做 FP4 模拟量化。[#60812](https://github.com/sgl-project/sglang/pull/60812) 的 A3/950DT 结果没有改动前的同机对照，也不能据此把缓存按半字节计。
- **解量化随池大小还是活跃长度增长？** 沿 [SAGE 的注意力读法](https://workbench.sage.org.ai/#/topics/kv-quantization?view=analysis&problem=attention-consumption) 看另一种格式。SGLang [#60612](https://github.com/sgl-project/sglang/pull/60612) 合入的 Triton `fp4_mx_block16` 用 E2M1 与每 16 值一份 UE8M0。非 MLA 的平坦布局可在 [decode 内按需解码](https://github.com/sgl-project/sglang/blob/6512f42f98969fc425e662618e0898a4554a1ac6/python/sglang/srt/layers/attention/triton_backend.py#L3192-L3225)，[extend 在索引数少于池容量时只展开索引行](https://github.com/sgl-project/sglang/blob/6512f42f98969fc425e662618e0898a4554a1ac6/python/sglang/srt/layers/attention/triton_backend.py#L2516-L2563)，不匹配的布局回原路径。作者在 H200 NVL 上测 40Q/8KV、D128、池容量 1,845,345、有效长度 4,096、B=32 的 GQA decode，20 次中位数从整池展开的 21.73 ms 降至 0.354 ms，单独测 BF16 attention 仅需 0.201 ms。

</details>

<details>
<summary>ROCm 稀疏 MLA、Vulkan 与 TensorRT 的格式差异</summary>

- **一个有实测边界的容量例子。** [vLLM #60321](https://github.com/vllm-project/vllm/pull/60321)合入 ROCm AITER rope-free sparse MLA 的 `mxfp4_mla` 读写：每 512-wide latent 为 256 B E2M1 + 16 B E8M0，相对 BF16 的 1024 B 是 3.76× 理论 token 容量比。该 PR 的 Triton attention 解到 BF16 再 dot；MI355X/GLM-5.3-Flash TP4 的 2,048 入/128 出、并发 8、16 条请求各测一次，BF16 与 MXFP4 分别为 322.5、323.9 output tok/s。后续 [#64323](https://github.com/vllm-project/vllm/pull/64323) 仍是提案，[gfx950、512 维](https://github.com/vllm-project/vllm/blob/b000fd6e5162f264331b2a1bea0796b90790cf34/vllm/v1/attention/backends/mla/rocm_aiter_mla_sparse.py#L1457-L1465) 仅在纯 decode 批次尝试直接读 packed 行。QK 用 [FP4 × MXFP8](https://github.com/vllm-project/vllm/blob/b000fd6e5162f264331b2a1bea0796b90790cf34/vllm/v1/attention/ops/mxfp4_mla/decode.py#L214-L227)，PV 将 V 按 32 token 重组为 E4M3。另测 MI355X、同模型 FP8 权重、TP2、2,048 入/256 出、并发 64，输出吞吐从 1,226–1,228 增至 1,276 tok/s。对照解量化后的精确 attention，输出平均相对误差从 0.17% 升至 2.8%。
- **Vulkan 上的 FP8 缓存也有两条路径。** llama.cpp [将 K、V 都设为 `f8_e4m3`](https://github.com/ggml-org/llama.cpp/blob/20ec61bb6296e42c27a8fb0e95baf6e7792897f0/tools/server/README.md#L71-L72) 后，[Vulkan 选择器](https://github.com/ggml-org/llama.cpp/blob/20ec61bb6296e42c27a8fb0e95baf6e7792897f0/ggml/src/ggml-vulkan/ggml-vulkan.cpp#L11127-L11210)还检查 FP32 累加、布局、对齐和协作矩阵能力。RDNA4 的 CM1 路径要求至少 64 行 Q，未命中原生路径仍可展开成 FP16。[已合入的 #35377](https://github.com/ggml-org/llama.cpp/pull/35377) 在 Llama-3.1-8B Q6_K、已有 32,768 token、pp512 下把 KV 从 F16 换到 FP8，Radeon AI PRO R9700 为 1,931 → 2,330 tok/s，RTX 3090 为 1,877 → 1,788 tok/s。两张卡都需另查精度。
- **格式对照。** [TensorRT 11.5](https://docs.nvidia.com/deeplearning/tensorrt/11.5.0/inference-library/quantized-types-schemes.html)与 [cuDNN Block Scaling](https://docs.nvidia.com/deeplearning/cudnn/latest/operations/BlockScaling.html)把 INT4 weight-only、E2M1 NVFP4（16 元素块、E4M3 block scale，另有外层 scale）和 MXFP8（32 元素块、E8M0）区分开；[NVIDIA Model Optimizer](https://github.com/NVIDIA/Model-Optimizer/blob/356b061dd30b18bba1c6d18463f39821b87ca097/README.md)是导出/优化入口，不是宣称某个下游 kernel 命中的证据。 即使都写 W4A8，TensorRT-LLM 的 [CUTLASS AWQ 专家实现](https://github.com/NVIDIA/TensorRT-LLM/blob/c0eebde25ed96671d7a08e46d4eaf8239bd3911e/tensorrt_llm/_torch/moe/fused_moe/cutlass/w4a8_awq.py#L27-L49)用 group-scaled INT4 权重与 **FP8** 激活，该实现只声明 SM89/90；不是上文昇腾普通 Linear 的 **INT8** 激活，也不是整个引擎的硬件矩阵。

上面的 TensorRT 11.5.0 旧地址已失效，可查 [11.5.1 格式和块尺度表](https://docs.nvidia.com/deeplearning/tensorrt/11.5.1/inference-library/quantized-types-schemes.html)。检查 INT4 或 FP4 前先对齐存储类型、分组轴和外层尺度。

</details>

### 递推状态在哪一端变成八位

同一个“INT8 state”可能改变每次恢复的递推初值，也可能只在前缀换出和取回时产生舍入。先查状态驻留在哪一层存储，再选复现输入。

**vLLM 的设备内检查点。** 固定版 [`MambaDType`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/config/cache.py#L62-L63)只有 `auto`、FP32、FP16、BF16。对 [Gated DeltaNet](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/model_executor/layers/mamba/mamba_utils.py#L122-L130)，[`_mamba_state_dtype`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/model_executor/layers/mamba/mamba_utils.py#L98-L110)先确定卷积状态，`mamba_ssm_cache_dtype=auto` 时递推状态随它。改 `--kv-cache-dtype` 不能据此认定 GDN 状态也变成 INT8。

对比两种八位状态。vLLM 的 Mamba2 需要在设备上同步恢复码字和解码尺度。SGLang 的 HiCache 可以只压缩换出的 temporal state。后者首先影响能保留多少条前缀，命中后还要付出解码成本。

<details>
<summary>vLLM Mamba2 · 行尺度、回放环，准入增加但 INT8 解码吞吐下降</summary>

- [v0.36.0 的 Mamba2 配置](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/docs/features/automatic_prefix_caching.md#L79-L103)已有 `--mamba-ssm-cache-dtype int8` 或 `fp8`。在主线 [后端声明](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/config/mamba.py#L39-L61)及[启动校验](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/config/vllm.py#L4234-L4271)里，要求 FlashInfer decode、`--use-replayssm`、Triton prefill、自动 SSU 算法、BF16 激活。[`MambaMixer2`](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/layers/mamba/mamba_mixer2.py#L390-L401)另查 head dim=64、state size=128。[GDN 的 dtype 计算](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/layers/mamba/mamba_utils.py#L111-L153)仍会拒绝这两种八位状态。
- [`mamba2_state_shape`](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/layers/mamba/mamba_utils.py#L213-L230)给每个 `(本地 head, head_dim 行)` 增加一份 FP32 解码尺度。128 值的一行由 FP16 的 256 B 变成 `128 + 4 = 132 B`，[卷积状态和回放环](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/layers/mamba/mamba_utils.py#L70-L105)另计。预填[写末状态和前缀边界](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/layers/mamba/mamba_mixer2.py#L1155-L1166)，[`store_quantized_ssm_state`](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/layers/mamba/mamba_mixer2.py#L1323-L1342)把码字放入 `kv_cache[1]`、尺度放入 `kv_cache[2]`。恢复时同步搬两者，[decode 回放](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/layers/mamba/ops/ssu_dispatch.py#L511-L538)用 `state_scale`，随机舍入参数作用于 decode 写回。
- [#52962 的早期测量](https://github.com/vllm-project/vllm/pull/52962)在旧开关版本 `927e98f`、单 GB300、Nemotron-3-Super-120B-A12B-NVFP4、补丁版 FlashInfer、FP8 KV、窗口 16、自然 MTP3 上，固定 160 GiB 缓存，4,096 条 GSM8K 请求、每条 256 token，每种状态两轮。FP16 / INT8 / FP8 依次准入 1,221 / 2,001 / 2,001 条，步长 102.1 / 174.3 / 167.6 ms，decode 41,571 / 40,059 / 41,674 tok/s。准入多约 64%，INT8 吞吐反降约 3.6%。这是旧修订的容量对照，不能移作当前版本或昇腾的性能结论。

</details>

<details>
<summary>CPU 检查 · 极小的非零行为什么能让同一行的零变成 NaN</summary>

[预填编码](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/layers/mamba/ops/ssm_state_quantization.py#L31-L56)对 FP8 先为分母设下界，全零行另走 `encode=1`。令一行既有 0 又有 `2⁻¹²¹`，[E4M3FN 上限取 448](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/layers/mamba/ops/ssm_state_quantization.py#L78-L83)。用 Python 标准库只重放 FP32 的缩放步骤。

```python
from ctypes import c_float
from math import isfinite, isnan

amax = 2.0 ** -121
old = c_float(448 / amax).value
safe = c_float(448 / max(amax, 448 * 2.0 ** -117)).value
assert not isfinite(old) and isnan(0.0 * old)
assert safe == 2.0 ** 117 and 0.0 * safe == 0.0
print(1.0 / safe)  # FP32 解码尺度，2**-117
```

断言在 CPU 通过。它只检查溢出风险。上面 PR 的另组 GSM8K 贪心评测中，FP8 加尺度下界前有 392/1,319 题答案无效，改后两轮均为零。作者说明未隔离其他变化。实测仍需沿恢复、回放和下一次写回逐行检查非有限值。

</details>

<details>
<summary>SGLang HiCache · 压缩主机槽，区分命中率、答案和相同文本</summary>

**SGLang 的主机和 L3 检查点。** [`--hicache-mamba-dtype int8`](https://github.com/sgl-project/sglang/blob/59d352c8f45f7dbe1ce26663219679e6038f7486/docs/docs/advanced_features/server_arguments.mdx#L2519-L2522)控制换出时的 temporal state，conv 保持原精度。[`MambaPoolHost`](https://github.com/sgl-project/sglang/blob/59d352c8f45f7dbe1ce26663219679e6038f7486/python/sglang/srt/mem_cache/pool_host/mamba.py#L99-L114)按 `[H,d_v,d_k]` 布局，为每个 `(h,k)` 存一份原状态 dtype 的尺度，若[打包不省空间就跳过](https://github.com/sgl-project/sglang/blob/59d352c8f45f7dbe1ce26663219679e6038f7486/python/sglang/srt/mem_cache/pool_host/mamba.py#L222-L249)。[D2H 前打包](https://github.com/sgl-project/sglang/blob/59d352c8f45f7dbe1ce26663219679e6038f7486/python/sglang/srt/mem_cache/pool_host/mamba.py#L900-L947)，[H2D 逐层解码](https://github.com/sgl-project/sglang/blob/59d352c8f45f7dbe1ce26663219679e6038f7486/python/sglang/srt/mem_cache/pool_host/mamba.py#L815-L878)。[Triton 编码](https://github.com/sgl-project/sglang/blob/59d352c8f45f7dbe1ce26663219679e6038f7486/python/sglang/kernels/ops/mamba/mamba_int8_hicache.py#L30-L52)用已舍入到目标类型的尺度求码字，未满足条件时用 `Int8CheckpointStore`。这条路径不要求运行中的 GDN 每步都写 INT8。

[#55896](https://github.com/sgl-project/sglang/pull/55896)以 Qwen3.6-35B-A3B-NVFP4、GB10、BF16 KV、`extra_buffer` 为例。30 层、每层 FP32 temporal `[32,128,128]`、BF16 conv `[8192,3]`，每层打包后为 `524,288 + 16,384` B，连 conv 约 16.88 MiB/槽，原为 61.41 MiB。16 GiB 主机预算下重复 16 份 32K 前缀，命中率 87.5%→100%，已知答案两组均对 16 份，同文本计数却是 12→13 份。要拆解收益，先固定相同命中集合，只计打包、搬运和解码，再放开池大小统计减少的重算。

</details>

### 同一份低比特权重，在哪一步变了？

**先查校准，再查装载、热更新和执行。** 依次核对尺度与码字、捕获图绑定的存储和实际 kernel，再比较相同权重下各后端接受的激活格式。

<details>
<summary>校准与装载 · 网格舍入、观察器、合并 QKV、零点与位模式</summary>

- **校准时，一次舍入会改变下一步选出的尺度吗？** LLM Compressor [#3681](https://github.com/vllm-project/llm-compressor/pull/3681) 在 A100 的 512×2,048 BF16 权重上发现，FP8 逐通道网格搜索有 173/512 个通道选出的尺度与 eager 不同。缺少原生 E4M3FN 转换时，经 E4B15 中转会把中点 84 舍到 88。[修复](https://github.com/vllm-project/llm-compressor/blob/fe00b913e18ba001512d5367250fd6930ebcbe1a/src/llmcompressor/utils/triton_utils.py#L199-L223)按指数确定步长，用 `rint` 舍到偶数尾数，得到 80。原生路径不变。
- **观察器名字相同，能照搬旧分数吗？** LLM Compressor [#3736](https://github.com/vllm-project/llm-compressor/pull/3736) 合入后，[`mxfp4_ceil_x`](https://github.com/vllm-project/llm-compressor/blob/a65ba3f07515f222b257f5e498cebb8f793931e3/src/llmcompressor/observers/min_max.py#L17-L49)默认把块极值乘 7/7.25 再生成尺度。[Qwen3-14B 在 8×950PR 的旧实验](https://github.com/vllm-project/llm-compressor/blob/a65ba3f07515f222b257f5e498cebb8f793931e3/docs/research/mxfp4-ceilx-qwen3-14b-yzmkbk.md#L19-L60)用 BF16 计算 `ceil(log2(absmax / 7.25))`。仅量化 Linear 权重、跳过输出头，GPQA Diamond 和 AIME 十轮均值比 minmax 高 1.52 和 3.00 个百分点，各赢 6 轮。未记录 vLLM 版本，新实现未复测。

- **装载：合并 QKV 一定要重定标吗？** SGLang 的 [FP8 装载点](https://github.com/sgl-project/sglang/blob/68aa558e6e57f93a3cc73d1332d3cee48f73d28f/python/sglang/srt/layers/quantization/fp8.py#L1445-L1467)调用[统一 scale 的函数](https://github.com/sgl-project/sglang/blob/68aa558e6e57f93a3cc73d1332d3cee48f73d28f/python/sglang/srt/layers/quantization/utils.py#L205-L234)。未融合且各 shard 尺度不同时，按逻辑宽度展开再用最大尺度量化；单尺度或各尺度**完全相等**则原样返回，已融合 checkpoint 另有哨兵分支。[#54703](https://github.com/sgl-project/sglang/pull/54703) 的 [CPU 反例](https://github.com/sgl-project/sglang/blob/68aa558e6e57f93a3cc73d1332d3cee48f73d28f/test/registered/unit/layers/quantization/test_requantize_with_max_scale.py#L100-L118)：E4M3 最小正值 `2⁻⁹` 乘 `10⁻⁵` 小于 FP16 最小正次正规数的一半，绕行 FP16 就归零。先比拼接前后的码字和尺度，再查 GEMM；这是装载保真，不是推理提速。
- **装载后 shape 正确，零点就对了吗？** vLLM [XPU 的 Torch W4A16 实现](https://github.com/vllm-project/vllm/blob/5520801f0f03eb20cfc756946d179c37d4ab5453/vllm/model_executor/kernels/linear/mixed_precision/pytorch.py#L129-L142)要解包 INT32 零点。K=256、N=64、组长 32 时，组数与 N/8 都是 8，转置前后都是 8×8。[#76268](https://github.com/vllm-project/vllm/pull/76268) 合入后优先看 `output_dim`，0 要转置，1 保持，缺元数据时才按形状推断。[CPU 回归](https://github.com/vllm-project/vllm/blob/5520801f0f03eb20cfc756946d179c37d4ab5453/tests/kernels/quantization/test_w4a16_kernel_selection.py#L368-L428)逐值检查解出的 8×64 零点，PR 作者未在本地测 XPU GEMM。
- **同样的整数容器，是数值还是位模式？** [Ascend 310P 的静态 W8A8](https://github.com/vllm-project/vllm-ascend/blob/55decb67e4d945c892d50bf150f0be510f841548/vllm_ascend/_310p/quantization/methods/w8a8_static.py#L38-L47)要求 `deq_scale` 的 INT64 低 32 位保存 FP32 位模式。[#28016](https://github.com/vllm-project/vllm-ascend/pull/28016) 先 `view(torch.int32)` 再扩宽，已打包的 INT64 原样传递。直接转整数会把 `3.578e-7` 截成零。

</details>

<details>
<summary>换权与执行 · 捕获图、计划表、路由、CPU 与 Apple Silicon</summary>

- **换权：新权重到了，旧图读到了吗？** vLLM-Ascend 的 [Native FP8 Linear](https://github.com/vllm-project/vllm-ascend/blob/86e5d7adc9ba54365cc85911362d20ca76275571/vllm_ascend/quantization/methods/w8a8/fp8_block.py#L611-L632)同时交换权重和 scale 的块轴，让 checkpoint 名 `weight_scale_inv` 与 kernel 名 `weight_scale` 指向同一参数。[重载测试](https://github.com/vllm-project/vllm-ascend/blob/86e5d7adc9ba54365cc85911362d20ca76275571/tests/ut/quantization/methods/w8a8/test_fp8_block.py#L759-L794)刻意改动两者，检查地址、别名和旧视图读到的值。验证时用非方阵，比较重载后 eager、已捕获图和冷启动新权重；地址没变但内容没更新也应判错。[#24937](https://github.com/vllm-project/vllm-ascend/pull/24937) 的 950DT 单层验证不覆盖所有 MXFP8 路径，[worker 的权重丢弃路径](https://github.com/vllm-project/vllm-ascend/blob/86e5d7adc9ba54365cc85911362d20ca76275571/vllm_ascend/worker/worker.py#L476-L498)仍拒绝 NZ 模式。
- **执行：相邻的 M 可能不是同一个 kernel。** 已选 vLLM 的 TRT-LLM/CUTLASS block-FP8 路径时，[SM103 计划表](https://github.com/vllm-project/vllm/blob/562b8b37a009ec6062cb0de38ff5856af980c5cd/vllm/model_executor/kernels/linear/cute_dsl/skinny_fp8_block_gemm.py#L291-L346)对 `(N,K)=(2048,2048)` 只列 M=2、4；batch-invariant 禁用该计划。若 scale 布局满足[二次分派](https://github.com/vllm-project/vllm/blob/562b8b37a009ec6062cb0de38ff5856af980c5cd/vllm/model_executor/kernels/linear/fp8/flashinfer.py#L398-L425)，M=2 命中 skinny，M=3 则走 TRT-LLM。记录图填充后的 M，别用客户端并发代替。[#70205](https://github.com/vllm-project/vllm/pull/70205) 在 B300、Qwen3.6-35B-A3B-FP8、TP1、随机 512/512 的八轮对照中，C=2 的中位 TPOT 降 8.5%，C=8 只降 0.2%（A/A 波动 ±0.8%）；作者说明端到端测量早于最后一次 TP2 计划删项。
- **FP8 配方不变，换核后还要验质量吗？** 北京时间 12 月 30 日合入的 [AITER #9926](https://github.com/ROCm/aiter/pull/9926) 只更新表项。Qwen3.8-Flash-Next 的 [1×128 W8A8](https://github.com/ROCm/aiter/blob/7185527bbd0a8e3777aabc2dd931e1002f53efea/aiter/configs/model_configs/a8w8_blockscale_tuned_fmoe_qwen3_8_flash_next_gfx950.csv#L12-L16) 把 M 向上取整到 2 的幂，命中 2,048、4,096、8,192 或 16,384 时从单段汇编切到两段 CK。单 MI355X、随机权重、Zipf(1.1) 路由、M=16,384，五个进程的 `fused_moe` 耗时中位数从 4.29 降至 2.59 ms，对照 FP32 解量化参考的相对 L2 误差从 0.0443 降至 0.0436。另测 GSM8K 250 题四轮、模拟接受长度 2.32，均分 90.9% → 89.6%，两组范围重叠。
- **CPU 上测到的是激活量化误差，还是实现误差？** SGLang [v1.0.1 的 CPU Linear](https://github.com/sgl-project/sglang/blob/v1.0.1/python/sglang/kernels/aot/csrc/cpu/gemm_fp8.cpp#L912-L950) 保留高精度输入。主线 [#55170](https://github.com/sgl-project/sglang/pull/55170) 在 Intel Diamond Rapids 上增加 AMX-FP8。[VNNI4 权重](https://github.com/sgl-project/sglang/blob/1873f194aa60c1045a1e8a6fd0fcb9b9e5a65174/python/sglang/kernels/aot/csrc/cpu/gemm_fp8.cpp#L1066-L1084)要求编译和运行时都支持 FP8 BRGEMM，走 W8A8、FP32 累加。旧布局可走 W8A16。取 M=1、N=K=4,096、128×128 块 E4M3 权重、BF16 输入输出，W8A8 对照原始激活与 FP32 矩阵乘的相对 L2 误差为 2.7266%，改用独立逐 token 量化激活的参考则为 0.1655%。两者的参考权重都已量化。
- **Apple Silicon 上，支持格式就会用原生矩阵乘吗？** [PyTorch 2.16](https://pytorch.org/blog/pytorch-2-16-release-blog/) 的 MPS `_scaled_mm_v2` 接受 MXFP8 和 NVFP4。若输入按 16 B 对齐，且 [M≤4、K 为 32 的倍数](https://github.com/pytorch/pytorch/blob/v2.16.0/aten/src/ATen/native/mps/kernels/ScaledMM.h#L10-L36)，[分派](https://github.com/pytorch/pytorch/blob/v2.16.0/aten/src/ATen/native/mps/operations/ScaledMM.mm#L78-L113)先选小行数路径。它按 32 个值[解码并做 FP32 FMA](https://github.com/pytorch/pytorch/blob/v2.16.0/aten/src/ATen/native/mps/kernels/ScaledMM.metal#L540-L640)，逐块施加尺度。行数增大后，满足 Metal 4.1、紧密布局和 128 B 对齐等条件的 MXFP8 才可选原生块缩放，NVFP4 仍要解码。

</details>

<details>
<summary>MXFP4 路由专家 · Ascend、ROCm 和 SM100 的激活覆盖范围</summary>

**同为 MXFP4 专家，能否只换激活？** 12 月末以下三个改动均已合入各自主线。先固定权重和路由行，再核对目标模型、草稿与每个专家分支收到的 dtype。

| 入口 | 选择条件和实际输入 | 最容易漏掉的对照 |
|---|---|---|
| Ascend compressed-tensors | [v0.35.0rc1](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc1/vllm_ascend/quantization/configs/compressed_tensors_config.py#L343-L349) 把仅含 packed MXFP4 权重的配方映射到 W4A8。[#28309](https://github.com/vllm-project/vllm-ascend/pull/28309) 只给[这类 MoE 层](https://github.com/vllm-project/vllm-ascend/blob/a1a8b6c2f7dbeae29ffc96971d953c97164410e1/vllm_ascend/quantization/configs/compressed_tensors_config.py#L354-L363)增加 `--quantization-config.moe.activation` 选择。 | 省略或 `mxfp8` 用 A8，`mxfp4` 用 A4，JSON 显式 `null` 保留 BF16/FP16。Linear 和已解析的动态激活配方不随之改变。PR 的隔离测试只验证分派。 |
| ROCm gfx950，DeepSeek-V4/V4.1 的 [AITER MegaMoE](https://github.com/vllm-project/vllm/blob/57f41cbaf170abb94b41268761cdd2c4d3afddf0/docs/features/quantization/online.md#L168-L176) | [#74869](https://github.com/vllm-project/vllm/pull/74869) 在[构造时](https://github.com/vllm-project/vllm/blob/57f41cbaf170abb94b41268761cdd2c4d3afddf0/vllm/models/deepseek_v4/amd/mega_moe.py#L245-L266)让相同开关只对目标模型生效。默认 A8，可切 A4，显式 `null` 报错，MTP/DSpark 草稿仍用 A8。 | A4 会[排除只支持 A8 的 `fused_ep8`](https://github.com/vllm-project/vllm/blob/57f41cbaf170abb94b41268761cdd2c4d3afddf0/vllm/models/deepseek_v41/amd/akr_experts.py#L79-L93)。MI355X、AITER 0.1.32、EP4、每 rank 16,384 行时，预填每层 MoE 用时 4.93 → 4.10 ms。双机 16×MI355X 分离部署只在预填端切 A4，用本地补丁和模拟接受长度 3.51，未端到端验证合入的开关。 |
| SM100/103，`flashinfer_moe_ep_cutedsl` | [#78472](https://github.com/vllm-project/vllm/pull/78472) 在 [CuTe DSL 分派](https://github.com/vllm-project/vllm/blob/10049ef6849e9e4cd05f35bd2d2734df532aba8b/vllm/model_executor/layers/fused_moe/flashinfer_moe_ep.py#L382-L419)保留 MXFP4 权重，配 MXFP8 激活，免去先展开 BF16 再量化成 NVFP4。 | PR 在 4×GB200、FlashInfer 0.7.7 跑通 DeepSeek-V4.1-Flash。只修复装载崩溃而保留重编码的基线同时改了 W 和 A，无法单独归因于权重舍入。 |

</details>

### Quantization diagnosis

**用同一行数据定位首次分叉。** 先在相同 token 和路由下保留三个结果。R0 是原始高精度输入和权重的参考，R1 用实际量化码字与尺度解码后做高精度乘法，Y 是目标核结果。对齐 bias、激活、TP 归约和输出转换后，`R1−R0` 反映表示误差，`Y−R1` 还包含实现、累加顺序和舍入差异。再单独只换 W、只换 A。若融合路径拿不到中间量，明确标出只能比较整体。对于 KV 或递推状态，在固定历史下逐步检查首次异常位置，再做允许 EOS 的自由生成，报逐题翻转、输出长度与完成时间。

[组内专家探针](platform.md#分解专家误差)给出一个量级对照。高斯输入下，W4A8 链对同编码参考的相对误差约 0.42%，对原浮点链却有 19.60%。若测试只比较前者，即使全部通过也不知道模型损失了多少。

<details>
<summary>定位表 · 单步慢、长上下文、专家掉分、无损传输与对应研究问题</summary>

先按**最先失约的指标**定位，再选表示。相同的“4 bit”可能是在省读权重的时间、省 KV 页，或用更低精度换更大的并发；这三个结果不能互相代替。

| 现场观察 | 能区分原因的对照 | 优先读什么 |
|---|---|---|
| **模型装得下，单请求 decode 仍慢。** | 相同 batch 和上下文，先固定 GEMM 的 M/N/K，比较常驻权重、读取字节和 unpack/scale 时间，再把同一个核放回 decode step。若 kernel 胜、TPOT 不动，看 attention/通信在步内的占比。 | [Weight-Only](papers/01-weight-only.md#weight-only--rotation-12) 的 GPTQ 是跨卡数装载对照；SqueezeLLM 则能区分稠密权重和高精度残差的付费点。 |
| **低位算术只在大 batch 赢，或一启用就掉分。** | 不只扫 batch：对同一层记录实际 token 行数 M；MoE 另记每 expert 的 M。保持权重不变，分开测 activation quant、变换/残差、GEMM；用同一百分比的高精度 outlier 同时报质量和延迟。 | [W/A 与硬件格式](papers/02-activation.md#weight-activation--hardware-formats-16)：SmoothQuant 转移尺度；RoMeo 把部分 token 切到 INT8。后者的 SGLang prefill 在同一张卡上随 batch 从负收益翻正。 |
| **长上下文不再 OOM，但每条请求没变快。** | 固定上下文、active batch，看 attention 实际读多少页；再固定显存，放开 admission，看能多接多少请求。两组都记 prefill 写入/转换、decode 历史读取、TTFT/ITL 和满足 SLO 的请求数。 | [KV 量化](papers/04-kv.md#kv-cache-quantization-11)：SAW-INT4 区分单请求和系统 TPS；JanusQuant 在 prefill 读全精度 KV，decode 才用混精 attention；BitDecoding 的 sparse MLA 限定读集，容量下降不等于读量同比下降。 |
| **平均位宽相同，某些 expert 或生成后段掉质量。** | 冻结 token 序列做逐层对照：静态分配对动态预算，拆开 router 选择是否变化与 expert 输出误差；递推模型另用 BF16 + 同样的更新缓冲，对比逐步/分段重编码，看误差随生成长度的变化。 | [Mixed precision](papers/03-mixed-precision.md#mixed-precision--bit-allocation-12) 的 PagedWeight 花显存保任务分数；[Recurrent state](papers/05-state.md#recurrent-state-quantization-4) 的 PACE 把更新重排与 INT4 的贡献拆开。 |
| **要求 bit-identical，又受 CPU→设备带宽或多模型容量限制。** | 先定义“无损”相对哪个 checkpoint，逐块比对解码字节。其后把同驻留量的未压缩 offload、压缩传输+解码、可装下时的常驻基线分开；记录链路字节和未被计算掩盖的解压时间。 | [Lossless & Delta](papers/06-lossless.md#lossless--delta-compression-6)：ENEC 针对权重搬运，MINE 重建已量化权重，DeltaZip 允许有损 delta，三者的等价对象不同。 |

</details>

<details>
<summary>CUDA 采集 · 区分包装方法、设备核和重叠时间段</summary>

**怎样把分支和耗时配起来？** 先在关闭采集时测稳态。以主线 CUDA 为例，给服务加[采集配置](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/docs/contributing/profiling.md#L17-L36) `--profiler-config '{"profiler":"torch","torch_profiler_dir":"./trace","torch_profiler_record_shapes":true}'`，查内存时另开 `torch_profiler_with_memory`。预热后向 [`/start_profile`](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/docs/contributing/profiling.md#L106-L135) 发 POST，传 `{"max_iterations":20}` 限制 worker 的采集步数。到限后仍要 POST `/stop_profile`，结束前端采集。

按 rank、步、层和投影名对齐有效行、填充后 M、N/K、输入和尺度的 dtype/stride、实际设备核、转换时间和峰值临时字节。[注册的动态算子](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/kernels/linear/fp8/flashinfer.py#L342-L350)可覆盖两条子路径，eager 还可能绕过包装。看它下面的实际调用，再分开统计首字与逐步耗时，重叠区间只计一次。性能比较另记固定并发和满足同一质量、延迟门槛的最大吞吐。

</details>

## Industry practice & engineering developments

### DeepSeek 与 MiniMax 的权重和缓存

**先追一份专家权重，再追同一层写出的缓存。** DeepInfer 把每字节两个 FP4 权重连同尺度复制到本地专家槽。对启用滑窗的稀疏 decode，FlashMLA 的 `k_cache` 收到滑窗，`extra_k_cache` 才是压缩缓存。普通 prefill 还要分配或复用 BF16 工作区。测峰值时，按本步实际展开行数算。

<details>
<summary>DeepInfer 与 FlashMLA · 本地专家拼接、528 B 与 288 B 行、窗口覆盖顺序</summary>

**DeepSeek V4.1 Flash：文件里逐专家存，运行时按本地槽布局。** DeepInfer 的 [HF 层覆盖判断](https://github.com/deepseek-ai/DeepInfer/blob/5393484725695547dbe5e84f28688ea5b11ea762/deepinfer/hugging_face/weights.py#L117-L149)核对整层专家编号、数量及每个专家的 w1/w3/w2 与配套尺度；[实际装载](https://github.com/deepseek-ai/DeepInfer/blob/5393484725695547dbe5e84f28688ea5b11ea762/deepinfer/hugging_face/weights.py#L281-L325)才按本地专家 ID 逐个拼接 `[w1; w3]` 和独立的 w2。INT8 容器每字节装两个 E2M1；行主序 E8M0 字节按后端整数类型重解释，复制进列主序尺度区，不再经过通用 FP8 量化。核对迁移前后结果时，先把本地槽反查回逻辑专家、恢复尺度和两半投影的次序；直接对两个 rank 的原始存储做哈希，可能只测出了布局差异。

**FlashMLA 字节 ABI。** [DeepSeek V4.1 的 FlashMLA sparse decode](https://github.com/deepseek-ai/FlashMLA/blob/98cea9223f942d0dac14e19a7151da860207d169/README.md#L142-L149)用 528 B（含量化 RoPE 的 512 B E4M3 + 16 B E8M0）的 `k_cache`，288 B FP4 只能作 `extra_k_cache`（256 B E2M1 + 32 B E4M3 scale）。它与 ROCm #60321 的 272 B NoPE 记录即使都叫 4-bit 也不能互换。9 月 10 日先发布 V4.1 kernel；9 月 30 日 Ascend sparse 增量改变 packing 并移除 Hopper 和旧模型支持，旧布局查 [legacy revision](https://github.com/deepseek-ai/FlashMLA/tree/ba89a3466e9470ad08ab39738d4e7bb66989e1e7)。也不要把 V4.0 教程里保留 BF16 RoPE 的另一套布局看成这里的 ABI。

**同名「主缓存」要先对齐接口。** [DeepInfer 部署问答](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/doc/inference_deployment_qa.md#L267-L275)把每 16 值一个 E4M3 scale、无全局 scale 的 FP4 称作 Main KV，而 indexer KV 和 routed expert 权重都是每 32 值一份 UE8M0。另存的 [SWA 状态](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/doc/inference_deployment_qa.md#L221-L225)按 528 B/token/层计算。[开启 SWA 时](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/deepinfer/model_executor/models/v4_modules/attn.py#L699-L727)，`swa_cache` 和 `ca_cache` 分别传给 [FlashMLA](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/deepinfer/model_executor/layers/attention_backend.py#L119-L138) 的 `k_cache` 和 `extra_k_cache`。DeepSeek [披露](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/doc/inference_deployment_qa.md#L197-L201)块布局改变或框架改动影响 KV 值时，旧缓存不能复用，未在生产中做过格式迁移。

**同一份 DeepInfer 缓存，预填读到的是什么？** [`cdd32f0` 的粒度选择](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/deepinfer/model_executor/model_metadata_utils.py#L37-L39)把启用 FP4 的主压缩 KV 与 SWA 分开。普通 prefill [分配或复用 BF16 工作区](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/deepinfer/model_executor/models/v4_modules/attn.py#L784-L811)，按[历史 SWA、当前 SWA、压缩 KV](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/deepinfer/model_executor/models/v4_modules/attn.py#L873-L889)排列。[`load_paged_kv_cache`](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/deepinfer/model_executor/layers/tilelang_ops/load_paged_kv_cache.py#L37-L58)按 `(物理块, 起点, 终点, 目标偏移)` 取段，主缓存和 SWA 解成 BF16，索引仍可保留码字和尺度。由于旧窗口和写入槽可能重叠，[先读旧 SWA 再写新段](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/deepinfer/model_executor/models/v4_modules/attn.py#L919-L953)。核算峰值时按实际 gather 行数乘 `head_dim × 2 B` 计这块工作区，跨层共享时按生命周期计一次。复现错读时让旧页和新段具有不同的已知值，检查覆盖前后的槽号、段边界和未填满的输出行。

</details>

<details>
<summary>DeepSeek 在 Ascend 上的低位专家、共享专家和配套 wheel</summary>

**DeepSeek Ascend（公开代码、上游集成、硬件证据分别读）。** [DeepGEMM-Ascend](https://github.com/deepseek-ai/DeepGEMM-Ascend/blob/fd5d22d85e17d6b47bab5587a53cde4a7c3c7cf7/README.md)在 `fd5d22d` 要求 CANN 9.3.0，表中的冷 L2 测量却是 950DT/CANN 9.20，不是 910B2 或整机吞吐。[TileKernels](https://github.com/deepseek-ai/TileKernels/blob/370fc7fcc09a6f7ea04679ee65c9a9f3b50f4a18/README.md)的 casting/dequant 和 SwiGLU+quant 是生产低比特操作数的入口；[DeepEP-Ascend](https://github.com/deepseek-ai/DeepEP-Ascend)的 FP8 dispatch / BF16 combine 是通信表示，不等于后接 FP4 GEMM。 [vLLM-Ascend #24148](https://github.com/vllm-project/vllm-ascend/pull/24148)已把 V4.1 的 opt-in MegaMHC→MegaGate→MegaMoE 集成进 `ae91cdc`：符合条件时 MegaMHC 写入对称 buffer 的 MXFP8 activation + packed scale，标准 MXFP8 quant + copy 为备选。该 PR 报 46 项 CPU 检查，当时未给出多卡 A5 性能和精度；依赖另行交付的 DeepGEMM wheel。不要与通用 block-FP8 checkpoint 的 `native` 专家分支混用。

**同一套 MegaMoE，换的是哪一路专家？** 12 月两条路径都已合入 vLLM-Ascend，复现时还要核对 `--kernel-config` 中的 `moe_backend` 和配套 wheel。

- [#25709](https://github.com/vllm-project/vllm-ascend/pull/25709) 的 `deep_gemm_mega_moe_opt` 需单独的 `deep_gemm_pod`。[对称 buffer](https://github.com/vllm-project/vllm-ascend/blob/3f890258a62f558a234ab4d8b8c9bd4c1223eb41/vllm_ascend/ops/fused_moe/deepgemm_mega_moe.py#L412-L446)向路由专家提供 MXFP4 输入，配 W4，共享专家仍用 MXFP8。`auto` 不启用此路径。作者在 8 节点共 64×950DT、TP1/EP64 上用 `ff35f5861` 跑通 DeepSeek-V4.1-Flash 与 DSpark，解码使用 Mock KV，不能据此判断整机精度。
- 12 月 29 日的 [#24450](https://github.com/vllm-project/vllm-ascend/pull/24450) 为 `deep_gemm_mega_moe` 增加 950 TP1 + EP 上的 W8A8。[打包条件](https://github.com/vllm-project/vllm-ascend/blob/3f890258a62f558a234ab4d8b8c9bd4c1223eb41/vllm_ascend/quantization/methods/w8a8/w8a8_mxfp8.py#L454-L466)包括组长 32、两片 w13 和 `MAX_EXPONENT`。[配套补丁](https://github.com/vllm-ascend/deep-build/pull/1)让路由专家直接读 FP8 权重，旧 wheel 不接受 `fp8xfp8` 时[初始化报错](https://github.com/vllm-project/vllm-ascend/blob/3f890258a62f558a234ab4d8b8c9bd4c1223eb41/vllm_ascend/ops/fused_moe/deepgemm_mega_moe.py#L190-L209)。作者用特制 wheel 在 8×950DT（32 Cube）上对照 FP32，覆盖有无共享专家和空 token rank。安装包中是否包含补丁需另查。

</details>

<details>
<summary>MiniMax · M4 的训练配方与 M3 的投影热更新失败</summary>

**MiniMax M4（生产设计披露）。** [M4 技术报告 §2.4.2](https://github.com/MiniMax-AI/MiniMax-M4/blob/d9eb072eccf724f68ad96c53d0a57cd887d4843c/docs/MiniMax_M4_Technical_Report.pdf)与 [Forge V2](https://www.minimax.io/blog/forge-v2)：1M-context mid-training 开始 QAT，routed experts 和 MSA2 indexer Q/K 用块 FP4，attention/shared experts/MSA2 main 用 FP8，反向用解量化 BF16。论文/博客另报告 rollout 同步时低学习率更新落在半个 FP4 bin 内、由高精度 SFT master initialization 或 stochastic rounding 改善；它说明训练—rollout—服务精度的系统接口，不是通用 PTQ 质量结果或 Ascend kernel 复现。

**MiniMax M3 的换权为什么要分两次看？** 另一条可核的实现来自 vLLM-Ascend，不能据此推断 M4 生产部署。[M3 的 QKV 绑定条件](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/models/minimax_m3/minimax_m3.py#L1637-L1679)包括输入分片、层位置、融合能力和更新模式。在已绑定的路径中，[本地行数至少 512、未超上限且拿到量化激活](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/models/minimax_m3/minimax_m3.py#L883-L895)才调用 `all_gather_matmul_v3`。AGMM V3 读 ND 视图，QMM 读重排后的存储。[装载顺序](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/quantization/methods/w8a8/w8a8_mxfp8.py#L326-L353)要求在重排覆盖源数据之前，用 `refill_derived` 分别刷新 ND 权重与尺度。[回归用例](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/tests/ut/quantization/methods/w8a8/test_w8a8_mxfp8.py#L204-L297)同时检查地址和内容。

[#28362](https://github.com/vllm-project/vllm-ascend/pull/28362)作者用两张 950DT、TP2、关闭 WeightTransfer 的投影测试，在变基前的 `6e91c3636` 上通过四种布局与更新组合中的三种。直接重载到 NZ 在首次 `copy_` 就失败，尚未进入视图刷新。逐层重载到 NZ 通过。模型级 WeightTransfer 测试会关闭该融合，不能覆盖这个故障。核对热更新时，把同一份新权重分别送入普通投影与已绑定的 AGMM，再同冷启动比较。

</details>

### 一份 W4A8 配方能说明哪些层的精度

**先查校准分片。** 八个分片里同一专家的激活极值不变，只交换它们所属的 rank，TensorRT-LLM 示例脚本算出的输入尺度就从 0.125 变到 1。先验尺度再查设备，否则可能把导出差异记在 GEMM 上。

<details>
<summary>火山引擎与 TensorRT-LLM · W4A8 覆盖哪些层，分片乱序和缺片各会怎样</summary>

**火山引擎与 TensorRT-LLM。** [字节跳动技术团队的 DeepSeek-R1 部署指引](https://developer.volcengine.com/articles/7599494340172578852)在单机 8×96 GB GPU 上给出两种 `--act_scales` 来源。可用现成的 `act_scales.safetensors`，也可用 ModelOpt `FP8_DEFAULT_CFG` 校准目录。转换脚本以 9 份切层，快速验证用 TP8、MoE EP8、MoE TP1。作者称 MMLU 和 MATH-500 相比 FP8 差异在 0.5% 以内，未给逐题结果。机器数和并行方式都会影响吞吐。另一个入口是[火山方舟的自定义模型](https://docs.volcengine.com/docs/ark/run-inference-with-custom-models?lang=zh)，例如 Qwen3-8B 的 BF16 和 W8A8_FP8 对应不同可部署版本，公开接口未说明所用内核和 KV 格式。

用 [TensorRT-LLM v1.4.0rc8 转换脚本](https://github.com/NVIDIA/TensorRT-LLM/blob/v1.4.0rc8/examples/quantization/quantize_mixed_precision_moe.py#L197-L222)做独立源码对照。它只重打包 `mlp.experts`，先把 128×128 FP8 块[恢复到 BF16 精度，再沿 K 每 128 值取绝对最大值除以 7](https://github.com/NVIDIA/TensorRT-LLM/blob/v1.4.0rc8/examples/quantization/quantize_mixed_precision_moe.py#L130-L146)，舍入、限幅并打包 INT4。[`quant_cfg.json`](https://github.com/NVIDIA/TensorRT-LLM/blob/v1.4.0rc8/examples/quantization/quantize_mixed_precision_moe.py#L279-L304)把第 3 至 60 层（从 0 计）的路由专家标为 `W4A8_AWQ`，注意力、共享专家与前三层 dense MLP 列为 `FP8_BLOCK_SCALES`，KV 项为 `None`。[CUTLASS 候选](https://github.com/NVIDIA/TensorRT-LLM/blob/v1.4.0rc8/tensorrt_llm/_torch/moe/fused_moe/cutlass/w4a8_awq.py#L27-L49)另要求 SM89/90、OSS CUTLASS 构建，由核内量化激活。部署文章没有锁定这份修订，不能据它指定火山的生产内核。

**同一组激活极值，调换 rank 顺序会怎样？** 脚本[按 `--parts` 切层](https://github.com/NVIDIA/TensorRT-LLM/blob/v1.4.0rc8/examples/quantization/quantize_mixed_precision_moe.py#L175-L182)，与[目录模式固定查 8 个校准分片](https://github.com/NVIDIA/TensorRT-LLM/blob/v1.4.0rc8/examples/quantization/quantize_mixed_precision_moe.py#L239-L254)无关。对照 [rc8 合并循环](https://github.com/NVIDIA/TensorRT-LLM/blob/v1.4.0rc8/examples/quantization/quantize_mixed_precision_moe.py#L42-L62)与[主线 `2b49149`](https://github.com/NVIDIA/TensorRT-LLM/blob/2b49149c116ba72d7abb21646825f3d29114b798/examples/quantization/quantize_mixed_precision_moe.py#L56-L62)，字符串 `key` 与 `merged_state_dict.items()` 里的键值对不匹配，重复键直接覆盖，随后[按 448 换算输入尺度](https://github.com/NVIDIA/TensorRT-LLM/blob/v1.4.0rc8/examples/quantization/quantize_mixed_precision_moe.py#L110-L127)。CPU 单独运行这两个函数，用标量替代张量和文件读取，给 8 个分片同一专家 `w2` 的同一个键，极值为 `448,392,…,56`。正序尺度 0.125，反序 1，若取全局最大值应均为 1。各片都填 112 时均为 0.25。检查实际导出时先查重名键及值是否相同，键互斥或直接传单文件时不触发这个反例。火山披露的评测究竟用了哪份尺度文件尚不清楚。

这里的反序是把值重新分配到 rank 0–7，读取顺序始终由 rank 决定，与目录枚举顺序无关。另测只给 7 片，[读取循环](https://github.com/NVIDIA/TensorRT-LLM/blob/v1.4.0rc8/examples/quantization/quantize_mixed_precision_moe.py#L42-L62)告警后仍按 8 项索引，抛 `IndexError`。全部缺失时则报告错误并返回空字典。生产转换先核完整性、同键极值和最终导出值。

</details>

<details>
<summary>复制运行 · 无需 CUDA 或模型，用同一个 w2 键重放两版转换函数</summary>

在上述任一 TensorRT-LLM 源码根目录运行，只执行已核对的两段本地函数。模拟文件存在性和标量接口，五组结果为 0.125、1、0.25、IndexError、空字典。未测试真实张量广播或完整转换。

```bash
python3 -B - <<'PY'
from __future__ import annotations
import ast, re
from types import SimpleNamespace as NS
from pathlib import Path

p = Path("examples/quantization/quantize_mixed_precision_moe.py")
names = {"load_and_preprocess_state_dict", "get_scales_from_amax"}
nodes = [n for n in ast.parse(p.read_text()).body if getattr(n, "name", "") in names]
exec(compile(ast.Module(nodes, []), str(p), "exec"))
class Scalar(float):
    def to(self, *args): return self
    def unsqueeze(self, *args): return self
def rank(f):
    return int(re.search(r"rank(\d+)-", f)[1])
os = NS(path=NS(exists=lambda f: rank(f) < len(values)))
key = "layers.3.ffn.experts.0.w2.input_quantizer._amax"
torch = NS(load=lambda f, **kw: {key: Scalar(values[rank(f)])}, max=max)
for values in (range(448, 0, -56), range(56, 449, 56), [112]*8, [112]*7, []):
    try:
        d = load_and_preprocess_state_dict(".")
        print(get_scales_from_amax(3, 4, d))
    except IndexError as err:
        print(type(err).__name__)
PY
```

</details>

<details>
<summary>百度 FastDeploy 与腾讯 AngelSlim · 分片、旋转块与编码步长</summary>

**百度飞桨的分片边界。** [FastDeploy v2.5.0](https://github.com/PaddlePaddle/FastDeploy/releases/tag/v2.5.0)的 [`w4afp8` 简写](https://github.com/PaddlePaddle/FastDeploy/blob/002f925082cd1a804e838a3907b7d3bbc918635c/fastdeploy/model_executor/layers/quantization/__init__.py#L103-L115)把 dense 配成 block-wise FP8、MoE 配成 INT4 权重与 FP8 激活。[#5888](https://github.com/PaddlePaddle/FastDeploy/pull/5888)使 [Hadamard 块长](https://github.com/PaddlePaddle/FastDeploy/blob/002f925082cd1a804e838a3907b7d3bbc918635c/fastdeploy/model_executor/layers/quantization/__init__.py#L42-L52)随中间维的 TP 分片变化。以 1,536 为例，TP1/2/4/8 算出 512/256/128/64，TP5 不能整除，配置即报错。[在线路径](https://github.com/PaddlePaddle/FastDeploy/blob/002f925082cd1a804e838a3907b7d3bbc918635c/fastdeploy/model_executor/layers/moe/fused_moe_cutlass_backend.py#L1144-L1156)先旋转 down 权重，[按 128 分组量化](https://github.com/PaddlePaddle/FastDeploy/blob/002f925082cd1a804e838a3907b7d3bbc918635c/fastdeploy/model_executor/layers/moe/fused_moe_cutlass_backend.py#L1044-L1061)后将其尺度再除以 Hadamard 块长的平方根。旋转块和量化组是两个参数。即使配置通过，[生成的 GEMM 表](https://github.com/PaddlePaddle/FastDeploy/blob/002f925082cd1a804e838a3907b7d3bbc918635c/custom_ops/utils/auto_gen_w4afp8_gemm_kernel.py#L202-L216)未覆盖形状、专家数与填充组合也会抛错。

**腾讯 AngelSlim，先检查保存的步长。** [主线 #414](https://github.com/Tencent/AngelSlim/pull/414) 修复 `w4a8_fp8` 实际导出时用组内绝对最大值除以 7 编码、除以 8 解码的问题。[QDQModule](https://github.com/Tencent/AngelSlim/blob/a6a666ad1bc3531ead604da7133decf222f5221d/angelslim/compressor/quant/modules/helper_layer.py#L552-L568)改为用同一份 `absmax/8` 编码和保存，码字限于 `[-8, 7]`。[#423](https://github.com/Tencent/AngelSlim/pull/423) 再让 PTQ 读取实际的分组大小。[CPU 用例](https://github.com/Tencent/AngelSlim/blob/e37697889f578997fd72b2e35da98b5ff47c3b98/tests/test_w4a8_fp8_group_size.py#L33-L81)在组长 64、128 下分别核对步长张量的形状和值。移植时先把解包值和 fake quant 对齐，再测下游。这里验证的是导出，未由此证明线上使用了相应的 INT4 算子。

</details>

**同一份 FP8 文件换到国产设备，检查装载后还剩什么。** [天数智芯](https://github.com/Deep-Spark/vllm-iluvatar/blob/ca1976415de89b0d16980a0cf9de2ebb2480ea05/vllm_iluvatar/model_executor/layers/quantization/ilu_runtime/linear/fp8_to_w8a8.py#L33-L72)可在各卡把块 FP8 重编码为逐行 INT8，沿 K 切分时，若各卡尺度不同，须先还原再归约。[摩尔线程](https://github.com/MooreThreads/vllm-musa/blob/37623078395a84bb041b9630de020415bddfcb78/vllm_musa/optimization_contract/policy.py#L459-L518)会在特定分段图模式下改走框架实现，避免回放复用旧的激活尺度。

<details>
<summary>国产后端源码 · 天数智芯按本地 K 切片重编码，摩尔线程防止图回放读旧尺度</summary>

**天数智芯。** [vllm-iluvatar 的显式转换](https://github.com/Deep-Spark/vllm-iluvatar/blob/ca1976415de89b0d16980a0cf9de2ebb2480ea05/vllm_iluvatar/model_executor/layers/quantization/ilu_runtime/linear/fp8_to_w8a8.py#L33-L72)要求 E4M3FN 源和匹配的 128×128 或 32×32 块，强制 FP8 执行与转换冲突。[装载后处理](https://github.com/Deep-Spark/vllm-iluvatar/blob/ca1976415de89b0d16980a0cf9de2ebb2480ea05/vllm_iluvatar/model_executor/layers/quantization/ilu_runtime/linear/_w8a8.py#L51-L75)按[本地行展开块尺度](https://github.com/Deep-Spark/vllm-iluvatar/blob/ca1976415de89b0d16980a0cf9de2ebb2480ea05/vllm_iluvatar/model_executor/layers/quantization/conversions/fp8_to_int8.py#L48-L64)，再用每行绝对最大值除以 127 编成 INT8，全零行的尺度取 1。[沿 K 切分](https://github.com/Deep-Spark/vllm-iluvatar/blob/ca1976415de89b0d16980a0cf9de2ebb2480ea05/vllm_iluvatar/model_executor/layers/quantization/ilu_runtime/linear/fp8_to_w8a8.py#L4-L9)时，各 rank 的尺度可能不同。先各自还原部分和，再归约。移植时若先相加整数结果再乘同一尺度，逻辑就变了。

[后处理与执行](https://github.com/Deep-Spark/vllm-iluvatar/blob/ca1976415de89b0d16980a0cf9de2ebb2480ea05/vllm_iluvatar/model_executor/layers/quantization/common/w8a8_linear.py#L64-L86)分开看。[动态对称激活](https://github.com/Deep-Spark/vllm-iluvatar/blob/ca1976415de89b0d16980a0cf9de2ebb2480ea05/vllm_iluvatar/model_executor/layers/quantization/backends/w8a8/linear.py#L720-L751)可复用元组或命中预量化结果，否则现场量化。[补齐后按实际 M 查表](https://github.com/Deep-Spark/vllm-iluvatar/blob/ca1976415de89b0d16980a0cf9de2ebb2480ea05/vllm_iluvatar/model_executor/layers/quantization/backends/w8a8/linear.py#L767-L831)，无匹配函数时调 `ixf_ops.w8a8`，输出再裁掉填充。对照[130×250 非整块测试](https://github.com/Deep-Spark/vllm-iluvatar/blob/ca1976415de89b0d16980a0cf9de2ebb2480ea05/tests/model_executor/layers/quantization/test_ilu_fp8_to_w8a8_linear.py#L132-L158)，先比较码字和 `[130,1]` 通道尺度。[示例配置](https://github.com/Deep-Spark/vllm-iluvatar/blob/ca1976415de89b0d16980a0cf9de2ebb2480ea05/tests/model_executor/layers/quantization/test_ilu_fp8_to_w8a8_linear.py#L285-L309)里的 `kv_b_proj` 另走 W8A16。

**摩尔线程。** 这份 vllm-musa [锁定同一 v0.32.0 核心](https://github.com/MooreThreads/vllm-musa/blob/37623078395a84bb041b9630de020415bddfcb78/third_party/PINS#L6-L13)。[分段图捕获时旧尺度可能被重读](https://github.com/MooreThreads/vllm-musa/blob/37623078395a84bb041b9630de020415bddfcb78/vllm_musa/platform.py#L526-L554)，因此[默认策略](https://github.com/MooreThreads/vllm-musa/blob/37623078395a84bb041b9630de020415bddfcb78/vllm_musa/optimization_contract/policy.py#L459-L518)对可能使用 FP8 的方案选框架实现。检查 [QuantFP8.forward_oot](https://github.com/MooreThreads/vllm-musa/blob/37623078395a84bb041b9630de020415bddfcb78/vllm_musa/model_executor/layers/quantization/input_quant_fp8.py#L21-L45)，这里的 `forward_native` 表示框架路径。关闭这条保护后，二维动态分组输入才有机会走 MUSA 专用量化。

CPU 单独取出[策略测试](https://github.com/MooreThreads/vllm-musa/blob/37623078395a84bb041b9630de020415bddfcb78/tests/test_quantized_piecewise_native_scope.py#L20-L63)对应的选择函数。显式分段图下 `fp8`、`compressed-tensors` 触发保护，`w8a8_int8`、`awq` 不触发。非分段图四组均不触发。设备上交替输入两批不同峰值，比较 eager 与回放时同一行的尺度、输出和实际算子。两家均只作源码对照。

</details>

### 在服务端核对容量、延迟与质量

**固定并发后再放开容量。** Cloudflare 的 Kimi K2.6 在 H200 解码端，并发 32 时 BF16 换 FP8 KV，1,558 降到 1,489 tok/s。只有 FP8 能到并发 64，达到 2,192 tok/s。若允许 EOS，还需确认[同一批请求何时完成](platform.md#复算服务结果)。

<details>
<summary>Cloudflare 与 Apple · 分离部署的两个精度选择，缓存缩小但预填峰值上升</summary>

**Cloudflare：同负载测步速，再测容量。** [Kimi K2.6 在 H200 上的 SGLang 分离部署](https://blog.cloudflare.com/smaller-faster-safer-models/)将预填 KV 留在 BF16。解码端并发 32 时，BF16/FP8 KV 分别为 1,558/1,489 tok/s，只有 FP8 达到并发 64、2,192 tok/s。峰值收益不能归为固定并发的算子提速。同文的 GLM 5.2 则换**权重**。TP8 下 FP8 → INT4 的单并发解码从 60 升至 92 tok/s，但预填从约 10,160 降至 8,660 tok/s，因此两池分别用 FP8 预填、INT4 解码。GSM8K exact match 从 94.39% 变为 93.56%，相近的任务分数不保证逐样本一致。

**Apple MLX LM，缓存减小后峰值为何增加？** [v0.32.2 服务端](https://github.com/ml-explore/mlx-lm/blob/93e6d4a6447b3080861985947f0820e76fcb957d/mlx_lm/server.py#L768-L773)设置 `--kv-bits` 就禁用批处理，即便 [offset 尚未达到量化起点](https://github.com/ml-explore/mlx-lm/blob/93e6d4a6447b3080861985947f0820e76fcb957d/mlx_lm/generate.py#L305-L311)。到达条件时，普通 [`KVCache.to_quantized`](https://github.com/ml-explore/mlx-lm/blob/93e6d4a6447b3080861985947f0820e76fcb957d/mlx_lm/models/cache.py#L396-L404)转换已有 K、V，[旋转缓存](https://github.com/ml-explore/mlx-lm/blob/93e6d4a6447b3080861985947f0820e76fcb957d/mlx_lm/models/cache.py#L553-L554)则抛错。[服务文档](https://github.com/ml-explore/mlx-lm/blob/93e6d4a6447b3080861985947f0820e76fcb957d/mlx_lm/SERVER.md#L35-L51)指出默认起点是 5,000，非融合注意力还要存与预填步长和上下文长度乘积相关的分数矩阵。[#1832 的脚本](https://github.com/ml-explore/mlx-lm/pull/1832)把起点改为 0，Qwen1.5-0.5B-Chat-4bit、输出上限 8。FP16→4 bit 的缓存为 786.6→226.5 MB，预填步长 2,048 时峰值却由 1,877.5 升到 2,126.2 MB，步长 512 时降至 1,427.2 MB。脚本用 `stream_generate`，未报告硬件，不能拿来推断并发服务速度。

</details>

<details>
<summary>NVIDIA · 页上的 FP4 如何变成 FP8 MMA 输入，等长缓存为何仍不能互读</summary>

**NVIDIA：KV 在卡上、在盘上，以及在算子里，分别用什么？** [TensorRT-LLM 的 DSA KV 契约](https://github.com/NVIDIA/TensorRT-LLM/blob/c0eebde25ed96671d7a08e46d4eaf8239bd3911e/docs/source/features/quantization.md#nvfp4-kv-cache-layout-of-dsa-models)区分仅在 Host/Disk 压缩与 GPU 上的 active NVFP4。对于 512 NoPE + 64 RoPE，`fp8rope` 每 token 每层为 352 B（256 B E2M1 + 64 B E4M3 RoPE + 32 B scale）；符合条件的 generation 直接读取，context 仍把选中的 token 展开为 FP8。即使直接读 packed 页，[该 PrimTS loader](https://github.com/NVIDIA/TensorRT-LLM/blob/c0eebde25ed96671d7a08e46d4eaf8239bd3911e/tensorrt_llm/_torch/attention/backends/prims_ts/kernels/mla_decode/helpers/nvfp4_kv.py#L3-L21)最后消费的也是 FP8 MMA tile，不是 FP4 attention 算术。[PR #22666](https://github.com/NVIDIA/TensorRT-LLM/pull/22666)给出 PD 分机反例：相同 GPU、软件和 dtype，resident worker 与 sparse-offload worker 的 `auto` 仍可能选不同布局；测试显式统一到 `residual`，并非产品新增了自动转码。读卡时先问双方页布局、scale 和 residual 设置能否互读，再算节省多少容量。

**DeepSeek-V4.1 的 SWA 行等长就能互读吗？** 在 [TensorRT-LLM v1.4.0rc8 的 CSA2](https://github.com/NVIDIA/TensorRT-LLM/blob/v1.4.0rc8/docs/source/features/sparse-attention.md#L386-L401) 上，SM100/103/107 显式 `fp8` 默认选 PrimTS，SWA 每行 512 B E4M3，整个进程共享一个 2 的幂次尺度。`fp8_ds_mla` 默认选原生 trtllm-gen，另存 16 B UE8M0 分组尺度。`auto` 和 `bfloat16` 也用 528 B 的持久行。两端即便都是 512 B，[原生传输注册](https://github.com/NVIDIA/TensorRT-LLM/blob/v1.4.0rc8/tensorrt_llm/_torch/disaggregation/native/peer.py#L185-L199)仍会拒绝双方都声明但不一致的尺度指数。检查两端 `TRTLLM_CSA2_SWA_FP8_AMAX`，再查算子临时缓冲的精度。

**NVIDIA Nemotron 3.5 Lightning，QAD 恢复了哪项质量？** [公开 ModelOpt 配方](https://github.com/NVIDIA/Model-Optimizer/blob/e9aaed0351d1d684891451dc11e7d0521b3ba55b/modelopt_recipes/models/nvidia/NVIDIA-Nemotron-3.5-Lightning-30B-A3B-BF16/ptq/w4a16_nvfp4_4o6.yaml#L19-L76)按块在两个候选 NVFP4 权重尺度中选 MSE 较低者，专家和输出头用 W4A16，Mamba 投影和 KV 用 FP8，MTP 保留 BF16。[厂商报告图 2、表 4](https://developer.nvidia.com/blog/developing-nemotron-3-5-lightning-nvfp4-with-qad-using-nvidia-model-optimizer/)中，这类 PTQ 搜索得到的尺度在蒸馏时冻结。最终检查点的 BF16 / PTQ / QAD 在 Terminal-Bench v2.1 上为 24.44 / 22.05 / 25.84，在长上下文 AA-LCR 上为 52.38 / 50.00 / 48.50。早期实验还把 Mamba 投影压到 W4A16，不能混用不同配方的恢复率。

</details>

<details>
<summary>AMD 与 Google 的反例 · 权重值守恒、物理页跨度与验证时复用</summary>

**AMD，预填和解码怎样消费同一份 MXFP4？** [GLM-5.3-Flash 的 gfx942 报告图 4–7](https://rocm.blogs.amd.com/software-tools-optimization/di-glm53-mxfp4/README.html)用的是定制 vLLM。[预填装载](https://github.com/raviguptaamd/vllm/blob/439eabe5ca5ad82df3d54a3518a598196bd09448/vllm/model_executor/layers/quantization/utils/mxfp4_utils.py#L76-L123)把 routed experts 转成 128×128 的 FP8 块，非零组的指数跨度超过 11 或逐值不等就拒绝。该 checkpoint 实测最大跨度为 8。这里保持的是 MXFP4 权重值。[解码](https://github.com/raviguptaamd/vllm/blob/439eabe5ca5ad82df3d54a3518a598196bd09448/vllm/model_executor/layers/quantization/quark/quark_moe.py#L1606-L1624)仍存四位，在 FlyDSL 内展开做 BF16 乘法。两台各 8×MI325X、1P1D、两侧 EP8，AgentX 并发 16 时两种 checkpoint 总吞吐相差不超过 1.2%。改成 120 条并发请求各带 480K 共享前缀、8K 独有输入和 4K 输出，D 端仍逐请求驻留前缀。第二组机器上把 FP8 换成 MXFP4，运行中请求数的峰值从 104 增至 120，输出吞吐增 13.2%，第一组只增 6.1%。

**Google 的 TurboQuant 和同名服务选项。** [Google Research](https://research.google/blog/turboquant-redefining-ai-efficiency-with-extreme-compression/)介绍了旋转量化后的 1-bit QJL 残差。H100 上最高 8× 指四位方案相对 FP32 K 计算 attention logits 的速度。[vLLM v0.36.0](https://github.com/vllm-project/vllm/blob/v0.36.0/vllm/model_executor/layers/quantization/turboquant/config.py#L46-L75) 省去 QJL，`turboquant_3bit_nc` 对旋转后的 K 做 Lloyd–Max 量化，对 V 做均匀量化。D=128 时，[每层每 token 每 KV 头](https://github.com/vllm-project/vllm/blob/v0.36.0/tests/quantization/test_turboquant.py#L41-L75)为 50 B K + 52 B V，含范数、尺度和零点。算容量还要看页跨度。主线 [#75522](https://github.com/vllm-project/vllm/pull/75522) 直接测 GB200 上 Gemma-3-270M 配置的四位 SoA 写入，64 token 的页内容为 16,768 B，跨度却是 65,536 B。此测试未加载模型权重。[gfx950 的分派](https://github.com/vllm-project/vllm/blob/59cacad5b57f0922c9856f49dac01e43aba4aea1/vllm/v1/attention/backends/turboquant_attn.py#L1137-L1158)也对非连续页改走 Triton，不能用此次 GB200 测试推断 AMD 性能。

**AMD，四位 KV 在验证时要读几遍？** [UltraQuant 报告表 1、2.1、4.1](https://rocm.blogs.amd.com/software-tools-optimization/spec-decode-ultraquant/README.html)用 vLLM PR 快照测单 MI355X 上的 Qwen3.8-27B、MTP k=5。[v0.36.0 的 FlyDSL 分派](https://github.com/vllm-project/vllm/blob/v0.36.0/vllm/v1/attention/backends/ultraquant_attn.py#L3-L20)将 D=256 且满足条件的请求留在 decode。K 先做 Hadamard 旋转，K、V 用 E2M1 和每 32 值一份 UE8M0。宽度 2–8 的 verify 共享一次 KV tile 读取，过宽则[拆行](https://github.com/vllm-project/vllm/blob/v0.36.0/vllm/v1/attention/backends/ultraquant_attn.py#L356-L389)。AgentX 并发 32 时，FP8、四位逐位置验证、四位合并验证分别为 273.2、280.7、345.8 output tok/s。每组仅回放一次 600 s，各自按 SPEED-Bench 编程集固定平均接受长度为 3.3269、2.2058、3.2651，不能把差额全算成少读 KV。另用真实接受过程跑三轮不同种子的 GPQA Diamond，合并验证 528/594，FP8 为 525/594。另见[同报告的 DSpark K=7 对照](../decoding-acceleration/industry.md#industry-practice--engineering-developments)，两组草稿与接受长度不同。

</details>
