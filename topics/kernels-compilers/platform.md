<a name="算子与编译--工程实验平台"></a>

# 算子与编译 · 组织与固定平台

[← 专题入口](../kernels-compilers.md) · [工业实现](industry.md) · [研究问题与论文](papers/README.md)

[专题目录](../README.md) · [固定平台实验](#固定平台实验) · [升级与换卡](#上游与跨平台资料) · [组织资源](#组织资源--公开-mod) · [离线复算](#不用设备复算两组服务记录) · [算子实验](#从服务热点拆到单核)

**一项 GDN 优化在 40 对组件测试中全部胜出，为什么双卡服务反而慢了约 3%？** 从手头能跑的实验入手。下文设备数字来自对应项目，按原负载解读。[版本、设备与记录方法](../README.md#固定实验平台)

1. **只有 CPU。** 用 [R11 负载仓](#不用设备复算两组服务记录)的四个 JSON 复核两种并发下的吞吐和逐轮胜负。查代码可直接跑 [GDN 分派单测](#gdn-单行和多行如何选核)。
2. **有 910B2。** 在 Split Batch 的[双门合并](#双门合并遇到非连续输出)中计入切片复制，再用[单行路由](#moe-单行分发变慢为何还要测两次-gmm)测分发和两次 GMM 的总耗时。实测前核对宿主版本。
3. **已能启动固定版服务。** 沿 [Qwen2.5 模型入口](industry.md#从模型找出实际投影)到[两组短请求](#用一组短请求定位-attention)，先确认 8 行图真的换了核，再关闭采集复测服务。

<details>
<summary>按症状找实验 · 图改写、专家分发、量化加载、950 与 CUDA</summary>

| 手头的现象 | 从哪里开始 | 先留什么证据 |
|---|---|---|
| 换了配置，trace 还是旧核 | [PA 与 FIA](#用一组短请求定位-attention) · [图融合](#图改写到底融合了什么) | 每层头维、物理行、捕获记录、FX 节点和回放次数 |
| MoE 分发耗时上升 | [单行路由](#moe-单行分发变慢为何还要测两次-gmm) · [GMM2 阈值](#6145-行是请求数吗) | 每个专家的行数、分组表格式和两次 GMM 总时间 |
| 量化加载失败或切换后端后答错 | [模型检查](#量化模型在加载前就不匹配怎么办) · [状态回退](#gdn-的常量递归状态与回退) | 投影类型、状态池副本、改写前后的有效行 |
| 换成 950 后捕图失败 | [RecoverSSM](#在-950-上拆开-tilelang-的预热验证和提交) · [Split-K](#用-split-k-单测验证-tilelang-后端) | Verify 和 Commit 的特化键、状态精度、工具链版本 |
| CUDA 上矩阵乘或 attention 异常 | [FP8 线性层](#cuda--谁选中了这次-fp8-线性层) · [掩码尾块](#fp8-attention-在掩码边界丢精度) | 量化尺度、实际核、最后一列索引和数值对拍 |

</details>

<a name="固定版本源码"></a>

## 在引擎里确认执行路径

### 固定平台实验

[固定实验平台](../README.md#固定实验平台) · vLLM `v0.32.0` + vLLM-Ascend `v0.32.0rc1`

**先核对环境。** 在 910B2 上核对 [vLLM `5df63a7`](https://github.com/vllm-project/vllm/tree/5df63a7203cdb9328d824a27b682e77c7b9928be)、[Ascend `24487f4`](https://github.com/vllm-project/vllm-ascend/tree/24487f4f48ee99cf45d86d1c504e645549b8c1ef) 与[配套表](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/community/versioning_policy.md#L20-L26)。结合[Core 的 Python 要求](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/pyproject.toml#L23-L35)，固定服务选 Python 3.11 或 3.12。配套 CANN 9.2.1、PyTorch 2.10.0、torch_npu 2.10.0.post7，Triton Ascend 3.6.0.post2，使用 Mooncake 时另核对 0.3.14.rc1。

服务端和客户端分别留存 `vllm --version`、`python -m pip freeze`，核实可编辑安装指向哪个 checkout，另记镜像摘要、驱动、固件、CANN 算子包、模型与分词器 revision、启动参数和每个 rank 的设备映射。版本字符串无法排除本地补丁。

#### 用一组短请求定位 attention

**图档位相同，实际执行的 attention 分支相同吗？** 在 [910B2（A2）](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/device/hardware.py#L25-L34) 上选普通生成层 `AscendAttentionBackendImpl`，头维 128，无滑窗、无投机、无 sinks，固定模型、KV 长度轨迹、dtype、并行配置与请求顺序。两组均在启动前设 [`VLLM_USE_V2_MODEL_RUNNER=0`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/mrv2_utils.py#L99-L132)，启动日志核实 Runner V1。固定 `--compilation-config '{"cudagraph_mode":"FULL_DECODE_ONLY","cudagraph_capture_sizes":[8,16]}'`，只改 [`pa_shape_list`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/faqs.md#L320-L322)，将 `--additional-config '{"pa_shape_list":[16]}'` 中的列表换成 `[8,16]`，分开捕图和预热。

**让 8 行图从 FusedInferAttentionScore（FIA）切到 PagedAttention（PA），16 行图都用 PA。**

以下用单卡 TP1 定位路径。两个终端都将 `MODEL` 设置为同一份本地模型目录，例如未量化的 Qwen2.5-7B-Instruct，先核对层参数与实际 backend。第一终端按[服务采集指南](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/developer_guide/performance_and_debug/service_profiling_guide.md#L34-L68)启动 A。换 B 时先停止 A，将 `PA` 改为 `[8,16]` 后整段重启，分别使用新的 trace 和缓存目录，核对最终生效的[图档](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/platform.py#L1388-L1425)。

若采用上述 Qwen2.5，先[核对模型内 Q/KV 拆分](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/model_executor/models/qwen2.py#L139-L166)和 [NPU 的投影方法](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/linear.py#L169-L174)。在固定版插件仓用下面的搜索找断点。诊断轮两臂设 `export VLLM_LOGGING_LEVEL=DEBUG`，用 [`Running batch with cudagraph_mode`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v1/model_runner.py#L2511-L2522) 定位本步，计时轮关闭。记录调度 token、`batch_desc.num_tokens` 和捕图时的 `query.shape[0]`，勿在回放内逐层同步打印张量。

```bash
rg -n 'num_tokens=num_tokens_unpadded|CUDAGraphStat\(' vllm_ascend/worker/v1/model_runner.py
rg -n 'def (reshape_and_cache|forward_impl|full_graph_pa|full_graph_fia)\(' vllm_ascend/attention/attention_v1.py
```

```bash
export VLLM_USE_V2_MODEL_RUNNER=0
PA='[16]'
RUN=$(mktemp -d)
echo "$RUN"
export VLLM_CACHE_ROOT="$RUN/cache"
vllm serve "$MODEL" --host 127.0.0.1 --port 8000 \
  --dtype bfloat16 --tensor-parallel-size 1 --max-model-len 2048 \
  --max-num-seqs 16 --no-enable-prefix-caching --cudagraph-metrics \
  --compilation-config '{"cudagraph_mode":"FULL_DECODE_ONLY","cudagraph_capture_sizes":[8,16]}' \
  --additional-config "{\"pa_shape_list\":$PA}" \
  --profiler-config "{\"profiler\":\"torch\",\"torch_profiler_dir\":\"$RUN/trace\",\"torch_profiler_with_stack\":false}"
```

第二终端等服务就绪后发相同的[随机负载](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/datasets/datasets.py#L1888-L1906)。固定种子、输入输出长度和并发上限，先用 7，再将两臂并发都换成 9 观察另一档。[客户端](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L894-L949)在预热后请求开始采集，末尾请求[停止采集](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L1457-L1474)。检查两个端点均成功，404 时先检查服务端 profiler 配置。每轮用新的[结果目录](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L1767-L1776)。

```bash
OUT=$(mktemp -d)
echo "$OUT"
vllm bench serve --backend openai --base-url http://127.0.0.1:8000 \
  --model "$MODEL" --tokenizer "$MODEL" --dataset-name random \
  --random-input-len 256 --random-output-len 64 --random-range-ratio 0 \
  --seed 17 --temperature 0 --ignore-eos --request-rate inf \
  --num-prompts 28 --max-concurrency 7 --num-warmups 7 \
  --profile --save-result --save-detailed --result-dir "$OUT"
```

并发上限不能保证七个请求同时解码。混批、排空和图未命中的步分开统计。只在相同的有效长度轨迹、图档、层和 rank 上检查换核。若收不到目标批次，用等长、同批提交的请求重试。压力测试另跑，去掉客户端 `--profile` 和服务端 `--profiler-config`、`--cudagraph-metrics`，保留相同的预热策略。

<details>
<summary>复查源码 · 请求补齐与 DP、分配与运行、捕图与回放、512 维特例</summary>

1. **区分请求数与物理行数。** [NPU runner](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v1/model_runner.py#L3655-L3720) 先检查已有状态与每请求调度量，再调用 vLLM [补齐形状](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/cudagraph_dispatcher.py#L130-L153)并[匹配图键](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/cudagraph_dispatcher.py#L300-L322)。DP 同步后还可能重新分派。逐 rank 记实际调度 token、最终 `batch_desc.num_tokens`、运行模式和捕图时的 `query.shape[0]`。图未命中而转 eager 的步另计。
2. **区分分配与执行。** [分配 KV](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v1/model_runner.py#L5361-L5383) 时，[连续布局判断](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/utils.py#L309-L321)对页内没有额外填充的普通生成层传入 `runtime_shape=None`，此例只查列表是否非空。[执行时](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/attention_v1.py#L1295-L1306)需 `DecodeOnly` 且无滑窗，再按[物理行数查表](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/utils.py#L288-L306)。例如 7 个请求各解码一个 token，补到 8 行，`[16]` 走 FIA，`[8, 16]` 走 PA。若补到 16 行，两臂都走 PA。核对 K/V stride，改用空列表可能连布局一起改变。
3. **区分捕图与回放。** [PA](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/attention_v1.py#L823-L859) 和 [FIA](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/attention_v1.py#L725-L753) 在捕图时登记不同的算子。[回放](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/compilation/acl_graph.py#L297-L319)沿用捕获的任务，[更新参数](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/attention_v1.py#L519-L562)时 PA 取 `context_lens`，普通 FIA 取 Q 累计长度和 KV 长度列表，两者都可带页表。用同一图档轮换页号与有效长度，对照输出和实际设备调用，分别报告算子耗时（µs/层/次）、整步耗时（ms/步）和回放次数。只数 Python 分派会漏掉回放。

**判读**　[硬件能力表](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/device/hardware_profile.py#L260-L312)中 A2 支持 PA。投机配置或不支持 PA 的设备会先被排除；两项都通过时，[512 维头](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/device/utils.py#L21-L24)会在图模式和形状检查前返回真。仍须满足外层条件。只调度一个 token 也要查[状态](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v1/model_runner.py#L1826-L1836)，整批都没有已计算 token 时先判为 `PrefillNoCache`。FIA 也能[按页表读缓存](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/attention_v1.py#L897-L910)，看到分页 KV 无法判断调了哪个核。

</details>

| 只看符合以上前提的步 | A · `[16]` | B · `[8,16]` | 如何排查 |
|---|---|---|---|
| 分配检查 `runtime_shape=None` | 真 | 真 | 同为连续布局候选，检查实际 stride 与页内填充 |
| 7 行有效，最终 8 行 | FIA | PA | 图键相同，捕获的算子应不同 |
| 9 行有效，最终 16 行 | PA | PA | 负对照。如仍有明显差异，先查实际 KV 长度、排队和采样扰动 |
| 开投机或设备不支持普通 PA | PA 条件失败 | PA 条件失败 | 单独验证拒绝分支，不并入主对照 |

**还原一次 7 → 8。** 先查 [V1 的入参](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v1/model_runner.py#L2613-L2619)和 [`num_actual_tokens`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v1/model_runner.py#L3976-L3983)。普通运行步写缓存时看 [`slot_mapping` 与 K/V 的有效前缀](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/attention_v1.py#L1226-L1241)。整图回放还要看填充槽和下一步回读，不能把捕图时的固定切片当成逐步观测。对同一 8 行图先换页号、再只改历史长度。若输出仍指向前一批，先查动态参数更新与流等待，暂停测速。

[单测](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/tests/ut/attention/test_attention_v1.py#L69-L107)把分配、运行形状、空列表、投机和 512 维头分开断言。可在插件仓运行 `python -m pytest -q tests/ut/attention/test_attention_v1.py -k 'paged_attention or pa_contiguous'`。该用例模拟了硬件能力。真实执行还要把[普通 PA](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/attention_v1.py#L1140-L1159) 的 [`_npu_paged_attention`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/attention_v1.py#L843-L858)、[FIA](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/attention_v1.py#L725-L753) 的 `npu_fused_infer_attention_score.out` 与 trace 对齐，排除 workspace 查询、预热与捕图。

看任务入参。PA 传 `context_lens`，FIA 的[普通因果分支](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/attention_v1.py#L664-L674)用 `TND`、`sparse_mode=3` 和两份长度。拿到设备任务名后，再去[查 torch_npu 与 CANN](#910b2--从-cann-调用到-ascend-c-分块)。

**把一次回放还原出来。** 按[官方解析步骤](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/developer_guide/performance_and_debug/service_profiling_guide.md#L88-L110)检查每个 `*ascend_pt/ASCEND_PROFILER_OUTPUT`，未解析时对实际目录调用 `torch_npu.profiler.profiler.analyse`。从 `operator_details.csv` 找框架算子，从 `kernel_details.csv` 取设备任务。按时间线的关联 ID、stream 和步边界回查发起者，先看最长一步里能阻塞下游的任务。一个框架算子可能拆出多项设备任务。逐步留下一行，再按形状汇总。

```text
轮次  rank  step  层  阶段  有效token  补齐行  KV长度分布  图键/模式  回放次数  算子/回退原因  设备µs  整步ms
```

同输入先比有效行、未写槽、下一步 KV 回读和有限性，另查首个输出 token 分歧及其 logits。近似计算按该算子参考实现的精度标准判，承诺逐位一致时直接比位。命中率用计时窗口内目标层实际执行候选的次数除以该层应执行次数，分母包含回退。多流任务的耗时和可能超过墙钟。正式计时另记到达率、请求成功与截断数、TTFT、TPOT、P95 和输出 token/s，成对换序，分开报告冷编译、预热与稳态。

<details>
<summary>只有 kernel_details.csv 时 · 按设备和步筛选的 Python 脚本，缺列时如何处理</summary>

**只拿到 CSV 时先做哪一步？** 单独保存下面的 Python 代码，按 `python step.py kernel_details.csv 0 17` 读取一个 rank 的一个设备、一个步，把 0 与 17 换成文件里的实际 ID。固定版 wheel 的构建提交定义了[这五列](https://github.com/Ascend/pytorch/blob/3363ea59d49f3e08cfd8d4a1f532b756ccda0682/torch_npu/profiler/analysis/prof_common_func/_csv_headers.py#L4-L9)，先[映射原始列名](https://github.com/Ascend/pytorch/blob/3363ea59d49f3e08cfd8d4a1f532b756ccda0682/torch_npu/profiler/analysis/prof_view/_kernel_view_parser.py#L21-L33)，再[按任务开始时间归步](https://github.com/Ascend/pytorch/blob/3363ea59d49f3e08cfd8d4a1f532b756ccda0682/torch_npu/profiler/analysis/prof_view/_kernel_view_parser.py#L61-L78)。对照 torch_npu 上游 `c65b6a4` 的[字段投影](https://github.com/Ascend/pytorch/blob/c65b6a4edce3344c77715caa3d8c2981574bd594/torch_npu/profiler/analysis/prof_common_func/_csv_headers.py#L1-L9)和[分步逻辑](https://github.com/Ascend/pytorch/blob/c65b6a4edce3344c77715caa3d8c2981574bd594/torch_npu/profiler/analysis/prof_view/_kernel_view_parser.py#L56-L85)。只有拿到步边界才添加 `Step Id`。固定版安装件须先核对表头，缺列时回到时间线手动圈选，不能把全文件当一轮。

```python
import csv, math, sys
from collections import defaultdict
from statistics import median

path, device, step = sys.argv[1:]
times = defaultdict(list)
with open(path, newline="", encoding="utf-8-sig") as f:
    reader = csv.DictReader(f)
    fields = {"Step Id", "Device_id", "Name", "Accelerator Core", "Duration(us)"}
    missing = fields.difference(reader.fieldnames or [])
    if missing:
        raise SystemExit(f"缺列 {sorted(missing)}，请核对版本和时间线")
    for r in reader:
        if (r["Device_id"].strip(), r["Step Id"].strip()) != (device, step):
            continue
        us = float(r["Duration(us)"])
        if not math.isfinite(us) or us < 0:
            raise ValueError(r["Duration(us)"])
        times[r["Name"], r["Accelerator Core"]].append(us)
if not times:
    raise SystemExit("目标设备和步没有记录")
print("次数  设备合计µs  中位数µs  最长µs  核类型  名称")
for (name, core), xs in sorted(times.items(), key=lambda kv: -sum(kv[1]))[:10]:
    print(len(xs), round(sum(xs), 3), round(median(xs), 3), max(xs), core, name)
```

这张表用于找值得展开的任务。同名任务可能包含不同层和形状，跨步任务也可能延伸到下一步。回到时间线按设备、开始时间、关联 ID 与实际输入形状拆开，区分一个耗时很长的任务和大量短任务串行发射。若多个任务重叠，只按累计设备时间排序可能遗漏阻塞下一步的短尾。

</details>

上面的服务命令两臂都开 [`--cudagraph-metrics`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/engine/arg_utils.py#L1670-L1675)，核对[同步后的 `num_unpadded_tokens / num_padded_tokens / runtime_mode`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v1/model_runner.py#L3703-L3732)。这些统计不含算子名。采集前还要检查缓存是否共享，[`VLLM_CACHE_ROOT`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/envs.py#L710-L717)只隔离 vLLM 的缓存根目录，另查 Triton、后端编译器与驱动缓存。

#### 图改写到底融合了什么

**融合开关打开，V 的归一化也进核了吗？** 另取 BF16、V 无可学习缩放的层，固定 [`PIECEWISE` 模式](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/user_guide/feature_guide/graph_mode.md#L34-L45)，确认[编译器](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/compilation/compiler_interface.py#L327-L346)进入 `fusion_pass_compile`。vLLM [加载平台 pass manager](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/compilation/backends.py#L854-L858)，[Ascend](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/platform.py#L201-L212) 按 [`fuse_qknorm_rope`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/compilation/graph_fusion_pass_manager.py#L52-L70) 加入改写。只切换此项。检查[注册条件和匹配数](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/compilation/passes/qknorm_rope_fusion_pass.py#L302-L382)、改写后 FX 及设备 trace。仅归一化 Q/K 的模式要求发现的首个注意力层头维为 128。带 V 归一化的模式按各层形状注册，还要检查 Triton、硬件能力和单 token 的片上缓冲区（UB）用量。

按[该核的 UB 预算公式](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/triton/linearnorm/split_qkv_rmsnorm_rope_vnorm.py#L327-L351)，head 与 RoPE 宽均为 256 时，每 rank 的 Q/KV 头数为 32/8 需 111,104 字节，超过[预算上限 87,040 字节](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/triton/linearnorm/split_qkv_rmsnorm_rope_vnorm.py#L37-L48)，跳过该形状；16/4 需 55,808 字节，仍要匹配子图才会替换为 [`qkv_rmsnorm_rope_vnorm`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/device/device_op.py#L983-L1008)。这是选核条件，不能用不同 TP 之间的时差估计融合收益。参照[单算子测试](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/tests/e2e/nightly/single_node/ops/singlecard_ops/triton/test_split_qkv_rmsnorm_rope_vnorm.py#L81-L147)分别核对 Q/K/V，再计稳态耗时和首次编译时间。

<details>
<summary>在 Gemma 4 31B 逐层复核 · 两档 TP、开关、注册用例与单核误差</summary>

选模型时可从[固定版注册测试的 Gemma 4 31B 形状](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/tests/ut/compilation/test_qknorm_rope_fusion_pass.py#L31-L42)入手。以下按该测试令 RoPE 宽等于头维。一个 TP2 进程内，滑窗层 `(头维,Q 头,KV 头)=(256,16,8)` 需 70,144 字节，全注意力层 `(512,16,2)` 需 97,280 字节。[测试断言](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/tests/ut/compilation/test_qknorm_rope_fusion_pass.py#L112-L136)只为前者注册。TP4 的 `(256,8,4)` 和 `(512,8,1)` 则都能注册。因此要在同一模型内逐层对齐，不能把首层的命中推给全网。上面的 Qwen2.5 请求只用来定位 PA/FIA。

**实际操作。** 核对[编译与算子配置各自的层级](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ascend_config.py#L450-L465)，在含相应子图的模型上单独启动 `--compilation-config '{"cudagraph_mode":"PIECEWISE"}' --additional-config '{"ascend_compilation_config":{"fuse_qknorm_rope":false}}'`，B 只把 `false` 改为 `true`。两臂均用 `VLLM_LOGGING_LEVEL=DEBUG`。先看 `Fused ... QKNorm and Rope patterns`，再看替换节点的实际参数与输出，防止把只改写 Q/K 的匹配数算给 V。

令 `Q、K` 为每 rank 的 Q、单份 KV 隐藏宽度，`R` 为 RoPE 宽度。预算 `6(Q+2K)+4Q+2K+2R` 字节里，第一项同时保存 BF16 输入和 FP32 归约副本，K 分片可复用 Q 的缓冲。

```bash
python -m pytest -q tests/ut/compilation/test_qknorm_rope_fusion_pass.py
python -m pytest -q tests/e2e/nightly/single_node/ops/singlecard_ops/triton/test_split_qkv_rmsnorm_rope_vnorm.py
```

[第一项](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/tests/ut/compilation/test_qknorm_rope_fusion_pass.py#L96-L146)检查逐形状注册、超预算和硬件缺核。[第二项](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/tests/e2e/nightly/single_node/ops/singlecard_ops/triton/test_split_qkv_rmsnorm_rope_vnorm.py#L11-L25)在 A2/A3 上测 1、16、1024、10240 token 等形状，FP32 参考比较使用 `atol=0.05, rtol=0.005`，另有带 bias 的用例。上面的 32/8 和 16/4 是预算推演，不在这份单算子的参数表里。不要用能编译或单测跳过来代替数值检查。

</details>

#### 从线性层走到两次分组乘

1. **先找矩阵乘前的一次读写。** 记录本 rank 激活 `[M,K]`、逻辑权重 `[N,K]`、stride、bias、输入与累加精度。固定版[未量化入口](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/linear.py#L137-L143)经 [`unquantized_gemm` 注册](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/linear.py#L49-L71) 调 `F.linear`。另选动态 W8A8 线性层，[加载后](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/quantization/methods/w8a8/w8a8_dynamic.py#L136-L143)可能转置并转 NZ。[执行](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/quantization/methods/w8a8/w8a8_dynamic.py#L94-L134)时普通张量要先 `npu_dynamic_quant`，`PreparedLinearInput` 已带逐 token 尺度，直接进入 `npu_quant_matmul`。在同权重、同输入下对照两种传参，核对量化值、尺度形状、输出 dtype 及误差。计时从生成量化输入之前开始，查另一个 stream 上是否已做了同一份工作。
2. **再固定路由。** 沿[分发、MLP、归并](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/fused_moe/moe_comm_method.py#L151-L185)抓 `topk_ids`、权重、专家计数或累计边界、逆置换、通信方式、动态 EPLB 与有效行掩码。只走普通 [`apply_moe_mlp`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/fused_moe/moe_mlp.py#L48-L80) 的动态 W8A8 + SwiGLU 路径，先排除量化 LoRA 和整段 MegaMoE。保持相同专家直方图，重启时只切换 `--additional-config '{"ascend_fusion_config":{"fusion_ops_gmmswigluquant":false}}'` 中的布尔值。[开关](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/fused_moe/moe_utils.py#L382-L386)还要过[量化类型判断](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/fused_moe/dataclass/moe_mlp.py#L84-L104)，不要把这组参数套到 BF16 专家上。
3. **验证是哪种融合。** [W8A8 路径](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/quantization/methods/w8a8/w8a8_dynamic.py#L415-L508)中，普通 SwiGLU、融合开启、动态 EPLB 关闭时查 `grouped_matmul_swiglu_quant_weight_nz`。动态 EPLB 配合[自定义算子条件](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/fused_moe/moe_utils.py#L310-L312)才选 tensor-list 版本。关融合后，MC2 分支保留 INT32 的 GMM1 中间量再做 `npu_dequant_swiglu_quant`，另一分支拆开算激活与量化。两臂都要跟到 [GMM2](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/quantization/methods/w8a8/w8a8_dynamic.py#L539-L552) 和反排。记录两次 GMM 间临时分配峰值、额外读写、量化尺度和整链时间，别按 prefill/decode 名字猜通信方式。

<details>
<summary>动态 W8A8 分支单测与 NZ 列表实机对拍 · 累计行边界和尺度容差</summary>

先在插件仓跑 `python -m pytest -q tests/ut/ops/test_moe_mlp.py -k 'apply_gmm1_act_quant or fused_path'`，查看[模拟分支断言](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/tests/ut/ops/test_moe_mlp.py#L70-L164)。实机再分别送均衡、单一热点和含空专家的路由，每种各做 A/B，逐段核对激活、输出尺度、最终输出和非有限值。

[A2/A3 的 NZ 列表单核检查](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/tests/e2e/nightly/single_node/ops/singlecard_ops/test_grouped_matmul_swiglu_quant_weight_nz_tensor_list.py#L105-L143)从 `python -m pytest -q tests/e2e/nightly/single_node/ops/singlecard_ops/test_grouped_matmul_swiglu_quant_weight_nz_tensor_list.py` 起步。`M=8192, K=7168, E=4, N=4096`，INT8 输入、NZ 权重，累计行边界 `[2048,4096,6144,8192]`。分别核对有效输出和量化尺度，后者的 `atol=1e-9, rtol=1e-6`。这验证了列表接口。要宣称服务使用了它，仍需有实际分支与设备调用证据。

</details>

## 上游与跨平台资料

截至 2026-12-31，升级时在原 910B2 上先重跑原生对照和失败用例，再试候选。软件、设备、模型分别换，跨代耗时不能直接归因于重写了某一核。

| 目标 | 固定什么 | 优先重验 |
|---|---|---|
| 原软件换 950 | [950 是 A5](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/device/hardware.py#L53-L60)，查[固定版能力表](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/device/hardware_profile.py#L355-L407) | 此版 A5 没有上面的普通 PA 和带 V 的图融合。仅 Q/K 另有 [SIMT 实现](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/device/device_op.py#L1963-L1991)。不要用 A2 的命中率作预期 |
| 同机升级候选 | [vLLM v0.35.0](https://github.com/vllm-project/vllm/tree/4cc0dd4cb95e7cbe783e2532778520cfda95b914) + [Ascend v0.35.0rc2](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/docs/source/community/versioning_policy.md#L20-L28)（`1a362d6`） | [12 月 30 日发布说明](https://github.com/vllm-project/vllm-ascend/releases/tag/v0.35.0rc2)指明镜像 Python 3.12，A2/A3/A5 的 wheel 构建用 3.11/3.12。CANN 基础镜像 `9.3.0_20261222201300` 配各代 ops-transformer `9.3.0, build 20261217`。PyTorch `2.13.0+cpu`、torch_npu `2.13.0.post1+dev20261216`、Triton Ascend `3.6.0+dev20261215`。950 aarch64 还要核对算子 wheel 与 JIT 缓存 `p3` |
| 跟踪上游 | [vLLM v0.36.0](https://github.com/vllm-project/vllm/releases/tag/v0.36.0) 与两个仓库的 main 分开记 | Ascend `51133d9` 的 [CI 发布对照](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/.github/vllm-release-tag.commit) 是 v0.36.0，[PR 工作流](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/.github/workflows/pr_test.yaml#L233-L245)按[分支与任务选版](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/.github/workflows/scripts/pr_ci_prepare.py#L356-L382)，主线端到端测试默认用 [`49130c5`](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/.github/vllm-main-verified.commit)。独立阅读的 vLLM `051b29b` 快照不等于这套 CI 组合，不能由此给 rc2 更换 Core |

**先确认无图路径能否运行。** 在 `51133d9` 的 V2 上保留同一批输入和实际捕获档位，分别核对命中与超档步。记录分派的 `cg_mode`、各 rank 行数和[细粒度 TP 配置](industry.md#图改写与设备回放)。当 [DP 大于 1 且需要图](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/worker/v2/model_runner.py#L281-L282)时，例如输出投影或 MLP 的细粒度 TP 大于 1，本步 `NONE` 会[报错](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/worker/v2/model_runner.py#L1112-L1120)。验收时把拒绝、实际 eager 与成功回放分开计数。其他配置还需核对执行日志。

<details>
<summary>迁移时重测三项 · 512 维选核、DP 掩码、GDN checkpoint 和 beta 语义</summary>

同一路线的[中间版本](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/docs/source/community/versioning_policy.md#L26-L29)也要单独建环境。v0.34.0 + Ascend v0.34.0rc1 沿用原 Torch 和 Triton Ascend 版本，CANN 已换成 `9.3.0_20261128161700`。v0.35.0 + Ascend v0.35.0rc1 用 `9.3.0_20261203200000`。先把整个版本组合视为一个迁移实验，再在能共用同一套依赖的版本内做单开关对照。

**最容易失效的三个断言**

1. **512 维一定走 PA。** rc2 的[旧分支](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/vllm_ascend/attention/utils.py#L335-L353)仍有特判。主线 [#28519](https://github.com/vllm-project/vllm-ascend/pull/28519) 已[移除该特判](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/attention/utils.py#L431-L459)。A2/A3 的指定 Gemma 4 型号、512 维、无滑窗、decoder 层改查 [FA3 选择器](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/attention/backend_selector.py#L292-L343)。要求因果全注意力、FP16/BF16 KV 等，缺 `flash_attn_npu_3` 或约束不符报错。用 [`test_gemma4_fa3.py`](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/tests/ut/attention/test_gemma4_fa3.py#L48-L137) 分别测 256 维滑窗、512 维全注意力和缺包。分层核对统一 KV 池及 trace。V2 另查 [v0.36](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/vllm/v1/worker/gpu/cudagraph_utils.py#L557-L601)、[CI 锁定 Core](https://github.com/vllm-project/vllm/blob/49130c548905a096cc70e91a16de356e1ac4b834/vllm/v1/worker/gpu/cudagraph_utils.py#L583-L625) 和[主线图分派](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/worker/gpu/cudagraph_utils.py#L583-L625)，等长 decode 先试对应 query 长度，再试兼容的 token 档，否则回 eager。[Ascend V2 管理器](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/worker/v2/aclgraph_utils.py#L70-L96)继承选图接口，图命中仍不能说明选中了哪个 attention backend。
2. **少一次 DP 同步就更快。** rc2 [#28061](https://github.com/vllm-project/vllm-ascend/pull/28061)修复 A2/A3 在特定 MegaMoE 路径上的空输出与性能回退。[设备策略](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/vllm_ascend/device/hardware_profile.py#L453-L501)配合 [`enable_fused_mc2` 和实际 MegaMoE 支持](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/vllm_ascend/utils.py#L1719-L1728)阻止跳过同步。查 [`global_bs==0` 与 `mc2_mask`](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/vllm_ascend/ops/fused_moe/moe_comm_method.py#L605-L621) 能否生成有效的 `x_active_mask`，A5 对应分支传 `None`。先跑 `python -m pytest -q tests/ut/core/test_utils.py -k megamoe_dp_sync` 的[组合用例](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/tests/ut/core/test_utils.py#L851-L884)。实机给不同 DP rank 不等长输入，记录空文本、有效行、掩码和通信等待，再看 TPOT。A3 报告不能替代 A2 重跑。
3. **都叫 GDN，门控输入就能复用。** 主线 [#25596](https://github.com/vllm-project/vllm-ascend/pull/25596)把内部 checkpoint 的[切分计划](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/attention/gdn_attn_builder.py#L182-L218)移到[批次元数据构建](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/attention/gdn_attn_builder.py#L714-L731)。按[配置说明](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/docs/source/user_guide/configuration/additional_config.md#L611-L625)另开前缀缓存、align 模式、BF16、K=V=128、PCP1、无 ubatching，单独切换 `gdn_internal_prefill_checkpoints`。A5 的 FLA CHUNK32 在核内做 sigmoid，A2/A3 的 CHUNK64 与 Triton 接收处理后的 [beta](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/attention/gdn.py#L1426-L1468)。缺核或主机页映射时，本地及 A2/A3 生产端可回 Triton，[A5 生产端](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ops/gdn_checkpoint.py#L41-L77)缺必要能力保留调度器切分。按[单卡测试](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/tests/e2e/pull_request/one_card/test_gdn_checkpoint_states.py#L307-L325)分别在块内和块末导出，比较续块输出、状态页和 forward 次数。不要让 beta 被激活两次。

</details>

### GDN 单行和多行如何选核

用 [Ascend 主线 `51133d9`](https://github.com/vllm-project/vllm-ascend/tree/51133d998eea2dbfb16d14cadbcc75c7df652dd5)，与上面的固定版分开。先在源码根目录用 CPU PyTorch、pytest 和 einops 运行[上游测试](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/tests/ut/ops/test_fused_gdn_prepare.py#L12-L35)。它抽取 Python 函数，模拟 Triton 发射与后续 core，覆盖 [TP 分片和行间填充](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/tests/ut/ops/test_fused_gdn_prepare.py#L44-L56)及 [forward 分派](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/tests/ut/ops/test_fused_gdn_prepare.py#L169-L220)。不需要加载 NPU 扩展。

```bash
python -B -m pytest -q -p no:cacheprovider --confcutdir=tests/ut/ops tests/ut/ops/test_fused_gdn_prepare.py
```

回到 [Qwen3.5 的 2 号层](industry.md#同一模型的两种注意力)，取非交错、无独立 QKV、`use_packed_gdn=False` 的路径。投影行数 M，连续 BF16 的 QKVZ 为 `[M,6144]`，BA 为 `[M,32]`，输入同设备，hidden 也是 BF16。先看 [forward](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/attention/gdn.py#L763-L783)，再看[输入限制](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ops/triton/fla/fused_gdn_prepare.py#L202-L217)和[分块规则](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ops/triton/fla/fused_gdn_prepare.py#L79-L94)。下表仅对这个宽度成立。

| 物理 M | 准备动作 | [发射网格](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ops/triton/fla/fused_gdn_prepare.py#L160-L165) |
|---|---|---|
| 1 | 直接分割，单行视图本来就连续，另行清零 core | 不发这个准备核 |
| 2、15 | QKV 宽 4096，core 宽 2048，每个程序一行 | `(2,1)`、`(15,1)` |
| 16、17 | 每个程序两行，最后一块用[有效行掩码](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ops/triton/fla/fused_gdn_prepare.py#L45-L68) | `(8,1)`、`(9,1)` |
| 16，BA 列步幅改为 2 | 形状相同，资格检查失败，回拆分路径 | 不发这个准备核 |

<details>
<summary>在 CPU 复算上表 · 用同一提交的资格函数、分块函数与 PyTorch 视图</summary>

在上条命令的目录运行。脚本复用单测的加载方式，仅模拟这组前提下的选择。把行间填充 17 列与列步幅 2 分开测。若一行有效已补到两行，先用投影的 M=2，再检查 core 如何裁剪。

```python
import runpy
import torch

ns = runpy.run_path("tests/ut/ops/test_fused_gdn_prepare.py")["ns"]
supports, tile = ns["supports_gdn_prepare"], ns["_prepare_config"]
for m, expected in [(1, None), (2, 2), (15, 15), (16, 8), (17, 9)]:
    x = torch.empty(m, 6144, dtype=torch.bfloat16)
    ba = x.new_empty(m, 32)
    assert x[:, :4096].is_contiguous() == (m == 1)
    assert supports(x.new_empty(m, 6161)[:, :6144], ba, 4096, 16, 128)
    assert not supports(x, x.new_empty(m, 64)[:, ::2], 4096, 16, 128)
    grid = None
    if m > 1 and supports(x, ba, 4096, 16, 128):
        rows, cols = tile(m, 4096, 2048, x.dtype)
        grid = ((m + rows - 1) // rows, (4096 + cols - 1) // cols)
    assert grid == (None if expected is None else (expected, 1))
    print(m, grid)
```

</details>

**换 stride 后还要查编译。** [核签名](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ops/triton/fla/fused_gdn_prepare.py#L32-L42)把 QKVZ、BA 的行步幅作为 `tl.constexpr`，而 [预热枚举](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ops/triton/fla/fused_gdn_prepare.py#L121-L142)面向紧凑投影。行间加 17 列仍能通过分派，却可能需要另一份特化。分开记录首次编译、再次调用和首次捕图，别把冷启动当成稳态复制开销。

**把清零也算进来。** 这组双 BF16 输入中，[准备核](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ops/triton/fla/fused_gdn_prepare.py#L53-L76)逐行复制 QKV 与 BA，清零 core，[Z 仍共享原存储](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ops/triton/fla/fused_gdn_prepare.py#L260-L270)。逻辑读写共 `2×(4096+32)×2 + 2048×2 = 20,608` 字节/行。该数只算这个核。在设备上每个 M 内分别对照拆分实现，连同后续 core、Z 归一化、状态回写和输出投影一起测。检查有没有把原本的视图改成实拷贝、把下游拷贝前移，或仅减少发射。输出、未触碰的槽和下一步都要对拍。

### 在 950 上拆开 TileLang 的预热、验证和提交

v0.35.0rc2 的 [GDN RecoverSSM](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/vllm_ascend/ops/tilelang/gdn_recoverssm_adapter.py#L34-L50) 要求命中 [Qwen4 架构与文本类型](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/vllm_ascend/models/qwen4_exp/recoverssm_config.py#L12-L48)、ReplaySSM、1–3 个草稿 token、已安装 TileLang 和 [`SUPPORT_TILELANG`](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/vllm_ascend/device/hardware_profile.py#L540-L611)。窗口包含当前 token，宽度为 2、3、4。[A2](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/vllm_ascend/device/hardware_profile.py#L405-L477) 缺这项能力，用 Triton 作该路径对照。950 上固定形状，将短窗口 checkpoint 从 BF16 换为 FP32，[解析器](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/vllm_ascend/ops/tilelang/gdn_recoverssm_adapter.py#L107-L114)返回空。即便拿到 TileLang 内核，[Verify](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/vllm_ascend/ops/tilelang/gdn_recoverssm_adapter.py#L221-L233)仍要过 `can_use_chunked_verify`，否则走 Triton。[Commit](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/vllm_ascend/ops/tilelang/gdn_recoverssm_adapter.py#L254-L275)另备地址与步幅表，不能从 Verify 反推。

<details>
<summary>950 验证命令 · 检查预热特化键、接受长度、尾块和提交后的状态</summary>

```bash
python -m pytest -q tests/ut/model_executor/warmup/test_gdn_recoverssm_tilelang_warmup.py
python -m pytest -q tests/e2e/nightly/single_node/ops/tilelang/test_tilelang_gdn_recoverssm.py \
  tests/e2e/nightly/single_node/ops/tilelang/test_tilelang_gdn_commit.py
```

按[预热设计](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/docs/source/developer_guide/Design_Documents/tilelang_jit_warmup.md#L1-L24)和[复用用例](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/tests/ut/model_executor/warmup/test_gdn_recoverssm_tilelang_warmup.py#L89-L112)记录每个设备、window、头数、状态 dtype 和特化键。回放时改接受长度、尾块和 padding，分别比较[有效输出与 replay 缓冲](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/tests/e2e/nightly/single_node/ops/tilelang/test_tilelang_gdn_recoverssm.py#L17-L65)、[提交后的状态](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/tests/e2e/nightly/single_node/ops/tilelang/test_tilelang_gdn_commit.py)，分列首次编译和两阶段稳态 µs/次。若已经选中 TileLang，捕图时[缺预热的特化](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/vllm_ascend/ops/tilelang/ascend_jit_warmup.py#L29-L45)会直接报错，应补相同键的预热再捕图。把这种失败统计为回退会高估覆盖。

</details>

### 6145 行是请求数吗

主线 [#25739](https://github.com/vllm-project/vllm-ascend/pull/25739)改的是 **W4A8 专家第二次分组乘的输入行数阈值**。[固定版](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/quantization/methods/w4a8/w4a8.py#L544-L559)没有这项参数。主线 [`apply_gmm2`](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/quantization/methods/w4a8/w4a8.py#L609-L627)读取分发和激活之后的 `hidden_states.shape[0]`，[A2](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/device/hardware_profile.py#L500-L508) 从 6145 行起传 `tuning_config=[0,0,-1]`，低于此值或[A3、A5、310P](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/tests/ut/device/test_hardware_profile.py#L331-L341) 传 `None`。不能拿 `--max-num-batched-tokens` 或请求数直接查表。

<details>
<summary>6144 / 6145 / 8192 的分支单测，以及 8×910B3 的 TTFT 与 KV 容量代价</summary>

先跑 `python -m pytest -q tests/ut/quantization/methods/w4a8/test_w4a8.py -k apply_gmm2_tuning_config` 核对[6144、6145、8192 三个点](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/tests/ut/quantization/methods/w4a8/test_w4a8.py#L337-L360)。再从各 rank 捕获同一批 GMM2 的输入、权重、尺度、偏置、分组表，**在每个形状内部**只换 `tuning_config`。比较 BF16 输出、内核时长、工作区峰值，然后在相同显存上限下查可分配 KV 块和抢占。相邻形状之差混入了工作量变化。

[PR 作者的 A2 对照](https://github.com/vllm-project/vllm-ascend/pull/25739)用 8×910B3 64 GB，DeepSeek-V4.1-Flash 全 40 层 W4A8，[Core `cd32c41`](https://github.com/vllm-project/vllm/commit/cd32c411e0366decdf6bfd28e821072977a9b4e2)，CANN 9.2.1，DP8/EP8，HTTP、并发 8、输入 16K 输出 1、eager、SWA bounded replay、前缀缓存开、`enable_fused_mc2=0`、token 预算 8192、显存比例 0.94。三轮 TTFT 中位数 2.9879→2.8694 秒，报告 8/8 一致。同配置 `profile_run` 峰值激活 6.71→7.55 GiB，可用 KV 3.78→2.94 GiB。这组结果提示要复测长输出的容量代价，不能外推到 910B2 或图回放。

</details>

## 组织资源 · 公开 MOD

以下结果来自各项目的公开记录，宿主和版本各异。先在计时窗口核实分支命中，再比较组件与服务。

先选一个可以改变的调用。看服务分母从[公开计时复算](#不用设备复算两组服务记录)开始，看步幅从[双门合并](#双门合并遇到非连续输出)开始，看消费者从[单行 MoE](#moe-单行分发变慢为何还要测两次-gmm)开始。GDN 请分开查[常量、槽位和回退](#gdn-的常量递归状态与回退)，attention 另看[分段与图更新](#前缀分段与主机图更新)。

先查[交付清单](https://github.com/vLLM-HUST/vllm-ascend-split-batch-hust/blob/3a49838474fab6625431cb5f6b0ca2740a9f97a3/docs/delivery-inventory.md#L10-L21)和宿主提交，再查 worker 初始化、候选首次执行和正式窗口逐 rank 命中。没有同版公开源码的条目只用来核验报告或设计对照。历史测量不随插件迁移到固定版。

<details>
<summary>十个算子项目原始对照表 · 宿主、命中和回退条件</summary>

| 改动位置 | 公开项目 | 执行边界 |
| --- | --- | --- |
| GEMM 与激活 | [OPset](https://vllm-hust.sage.org.ai/plugins.html#vllm-hust-opset) · [SAGE 算子剖析](https://workbench.sage.org.ai/#/topics/operator-optimization) · [原实验](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/819b1975f346dca514f58880ca62518850100b2d/archive/mod-git-20261022/vllm-hust-opset/snapshot/docs/optimizations/linear-swiglu-graph.md#L5-L25) | Qwen2.5-7B BF16、910B2，未量化的 Graph/Triton 把 gate/up 投影和 SwiGLU 合在一核，省去 `[M, 2N]` 写回再读。M=32 时各同步采样 50 次，均值 0.4989→0.4095 ms；M>128 回原路径。[R10 两个 rank](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/sr-exploration-20261120/README.md#L97-L109)均未打开所需的 batch-invariant。 |
| 舍入与清零 | [共享专家修正及反例](https://github.com/vLLM-HUST/vllm-hust-weight-layout-research/blob/28e7e3e09053b3b1d5c5b8daf5d33a65bfb5f811/evidence/fusion/README.md#L5-L23) · [三轮服务对照](https://github.com/vLLM-HUST/vllm-hust-weight-layout-research/blob/28e7e3e09053b3b1d5c5b8daf5d33a65bfb5f811/evidence/fusion/README.md#L32-L50) | 双 910B2、Qwen3.5-35B-A3B、TP2，融合核先把 FP32 累加值舍入到输入精度再激活。C1 短、长输入 TPOT 配对差的 95% 区间都含零。另测 Persistent MatMul，输入 `(20,2048)`、权重 `(6144,2048)` 时 `empty` 出现非有限值，保留 `zeros`。用 NaN 预填输出再检查覆盖。 |
| 专家输出 | [OpFuse](https://vllm-hust.sage.org.ai/plugins.html#opfuse) · [门控](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/website-publication/data/ecosystem.json#L1008-L1012) · [归并计时](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/r10-plugin-paired-mmlu10-20261125/measurements/opfuse-routed-combine-gather.json#L19-L44) | 单卡 910B2，BF16 共享专家 sigmoid 查表在 3、6 行略快，12–108 行变慢。另一项用 Triton 替代路由专家原生 unpermute，三种合成路由下输出逐位一致，210 对中 200 对更慢。[组件初筛](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/r10-plugin-paired-mmlu10-20261125/README.md#L3-L8)止步于此。 |
| 整段 MLP | IntelliStream [StateAxis Launch Fusion](https://github.com/intellistream/stateaxis-launch-fusion/blob/a3f81dcacecc81c45ea7759cfe36eb3fd9ad93f2/README.md#L5-L27) · [原始计时与门槛](https://github.com/intellistream/stateaxis-launch-fusion/blob/a3f81dcacecc81c45ea7759cfe36eb3fd9ad93f2/evidence/issue54-full-mlp-heterogeneous24-r3-npu4/summary.md#L27-L56) | Qwen2.5-14B BF16、物理 B32，PTO 候选与前后两次对照各测 50 次。按对照→候选→对照，设备事件均值为 421.815→370.623→442.236 µs。两次对照漂移 4.727%，超过预设 2%，不据此认定提速。 |
| GDN 门控 | [GDN Optimizations](https://github.com/vLLM-HUST/vllm-hust-gdn-optimizations/blob/31dc754bd53da92aa2d00cdf5f4a56e8dcd045a0/README.md#L13-L52) · [实际分派](https://github.com/vLLM-HUST/vllm-hust-gdn-optimizations/blob/31dc754bd53da92aa2d00cdf5f4a56e8dcd045a0/src/vllm_hust_gdn_optimizations/static_decay.py#L115-L136) | `static-decay` 在加载后缓存 [`-exp(A_log)`](https://github.com/vLLM-HUST/vllm-hust-gdn-optimizations/blob/31dc754bd53da92aa2d00cdf5f4a56e8dcd045a0/src/vllm_hust_gdn_optimizations/kernels.py#L107-L111)，不缓存请求状态。token 行数、每 rank 头数或连续性不符时走原门控。逐 rank 查 `cache-prepared` 和 `candidate-exercised`，所列宿主 NPU 性能待验，`native-delayed` 拒绝启用。 |
| GDN 预填充 | [Split Batch 交付清单](https://github.com/vLLM-HUST/vllm-ascend-split-batch-hust/blob/3a49838474fab6625431cb5f6b0ca2740a9f97a3/docs/delivery-inventory.md#L16-L21) · [宿主实现](https://github.com/vLLM-HUST/vllm-ascend-hust/blob/6cae2f6bc1e88fc6064bf941034a1d80bff4f7d6/vllm_ascend/ops/gdn.py#L654-L724) · [验证入口](https://github.com/vLLM-HUST/vllm-ascend-split-batch-hust/blob/3a49838474fab6625431cb5f6b0ca2740a9f97a3/ops/gdn_prefill_fused/README.md#L12-L31) | 根规划器标为 `import_only`，不能激活双流回放。[后来合入的宿主分支](https://github.com/vLLM-HUST/vllm-ascend-split-batch-hust/blob/3a49838474fab6625431cb5f6b0ca2740a9f97a3/docs/delivery-inventory.md#L51-L51) `based/split-batch-baseline` 默认关闭此优化。[`VLLM_HUST_GDN_PREFILL_FUSED=1`](https://github.com/vLLM-HUST/vllm-ascend-hust/blob/6cae2f6bc1e88fc6064bf941034a1d80bff4f7d6/vllm_ascend/ops/gdn.py#L134-L140) 的预处理与状态读写融合要求纯 prefill、BF16 输入、连续 FP32 状态池、无投机掩码等，保留原 `npu_chunk_gated_delta_rule`。用非连续块表列和负槽号核对[写回](https://github.com/vLLM-HUST/vllm-ascend-hust/blob/6cae2f6bc1e88fc6064bf941034a1d80bff4f7d6/vllm_ascend/ops/triton/gdn_prefill_fused.py#L241-L265)及下一块回读；[首块追踪](https://github.com/vLLM-HUST/vllm-ascend-split-batch-hust/blob/3a49838474fab6625431cb5f6b0ca2740a9f97a3/ops/gdn_prefill_fused/REPORT.md#L19-L25)没测到续块读取。 |
| 前缀与注意力 | [FIA Shared Prefix 归档](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/17849854fd6c988ac2546d13f3d4dd24152701ff/reports/fia-gdn35-20261216/README.md#L7-L19) · [离线复算](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/17849854fd6c988ac2546d13f3d4dd24152701ff/reports/fia-gdn35-20261216/README.md#L21-L46) · [Attention Optimizations](https://github.com/vLLM-HUST/vllm-ascend-attention-optimizations/blob/555cef0dcdad10cecc772884c53533e76e623d33/src/vllm_ascend_attention_optimizations/__init__.py#L22-L38) | 双 910B2、Qwen3.5-35B-A3B BF16、TP2、单草稿 MTP，16 个独立请求正反序各一轮。`bench/pool.py` 的 `net` 计入种子时间，排除种子输出。原生、页映射加分叉共读、共享掩码加分叉共读分别为 67.457、113.133、106.742 token/s。三组输出量不同，共享掩码在短前缀上可退化，质量非劣未建立。Attention Optimizations 拒绝旧 selector。 |
| 共享前缀分组 | IntelliStream [StateAxis Shared Prefix Attention](https://github.com/intellistream/stateaxis-shared-prefix-attention/blob/59609808185acc659d1f3b84c4920e8f6140b149/README.md#L8-L22) · [V262 计时](https://github.com/intellistream/stateaxis-shared-prefix-attention/blob/59609808185acc659d1f3b84c4920e8f6140b149/evidence/historical-real-npu-component-gates/qwen14b_suffix_valid_v262_npu_timing_r01_rejected.json#L5-L16) | 0.2.0 仅统计共用同一代物理状态、等长且对齐 128-token 块的 decode 行，仍走普通分页注意力。历史 V262 在 B32、2048-token 前缀下，后缀长 145 token 的配对计时出现非有限值。开关对照只能估计统计开销，候选行数不能换算成实测 HBM 流量。 |
| 注意力分段边界 | [Ascend Attention Boundary](https://github.com/xmdhb/vllm-hust-ascend-attention-boundary/blob/3572713e7944ea877b22f2a8a6bb053f348bfd25/src/vllm_hust_ascend_attention_boundary/boundary.py#L42-L96) · [Core Attention Boundary](https://github.com/xmdhb/vllm-hust-core-attention-boundary/blob/b5bc92a513a4ad043e39c7e2e3d6c4f4351114ff/src/vllm_hust_core_attention_boundary/boundary.py#L112-L163) · [R10 初筛](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/sr-exploration-20261120/README.md#L130-L138) | 对照[固定版的分段顺序](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/utils.py#L525-L541)。Ascend 用 [`searchsorted`](https://github.com/xmdhb/vllm-hust-ascend-attention-boundary/blob/3572713e7944ea877b22f2a8a6bb053f348bfd25/src/vllm_hust_ascend_attention_boundary/boundary.py#L13-L17) 找首个 prefill，但全 decode 提前返回也会记 `runtime_effective`。Core 三段路径用查询长度与序列长度区分 extend 和 prefill。逐段核对请求数和 token 数。R10 的 Ascend 命中证据在预热期，Core 未确认双 rank 命中。 |
| 图更新 | [SGLang Prepared Dispatch](https://github.com/vLLM-HUST/sglang-hust-prepared-dispatch/blob/27e296ffbb9515b9015609caf8fb7eafac7f4a23/README.md#L14-L63) · [动态参数](https://github.com/vLLM-HUST/sglang-hust-prepared-dispatch/blob/27e296ffbb9515b9015609caf8fb7eafac7f4a23/src/traceloom_prepared_dispatch/policy.py#L35-L56) · [配对证据](https://github.com/vLLM-HUST/sglang-hust-prepared-dispatch/blob/27e296ffbb9515b9015609caf8fb7eafac7f4a23/docs/EVIDENCE.md#L3-L34) | SGLang 0.5.23、910B2、CANN 9.1，预封装 28 条 FIA 记录的固定参数，[C++ 分派](https://github.com/vLLM-HUST/sglang-hust-prepared-dispatch/blob/27e296ffbb9515b9015609caf8fb7eafac7f4a23/src/traceloom_prepared_dispatch/typed_plan.cpp#L99-L111)仍传实时 KV 长度。Qwen3-0.6B BF16、TP1，[B5、128 入 64 出](https://github.com/vLLM-HUST/sglang-hust-prepared-dispatch/blob/27e296ffbb9515b9015609caf8fb7eafac7f4a23/evidence/protocol.json#L1-L36)，两臂保留 batch-copy，四对独立进程吞吐比中位数 1.0935。封装后的适配器待复测，[R10](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/r10-plugin-paired-mmlu10-20261125/README.md#L10-L16)也未触发对应入口。 |

</details>

### MoE 单行分发变慢，为何还要测两次 GMM

这是 [vLLM-HUST Split Batch 的单行分发实验](https://github.com/vLLM-HUST/vllm-ascend-split-batch-hust/tree/3a49838474fab6625431cb5f6b0ca2740a9f97a3/ops/moe_decode_dispatch)。[原报告](https://github.com/vLLM-HUST/vllm-ascend-split-batch-hust/blob/3a49838474fab6625431cb5f6b0ca2740a9f97a3/ops/moe_decode_dispatch/REPORT.md#L3-L25)中的 #110 用 `additional_config.qwen35_moe_decode_dispatch`。后来 [#111 的交付记录](https://github.com/vLLM-HUST/vllm-ascend-split-batch-hust/blob/3a49838474fab6625431cb5f6b0ca2740a9f97a3/docs/delivery-inventory.md#L41)和[宿主开关](https://github.com/vLLM-HUST/vllm-ascend-hust/blob/6cae2f6bc1e88fc6064bf941034a1d80bff4f7d6/vllm_ascend/envs.py#L34-L35)显示，`based/split-batch-baseline` 的 `6cae2f6` 已改读 `VLLM_HUST_MOE_DECODE_DISPATCH=1`，默认关闭。**在宿主里选路径**，安装根规划器不会启用此核。

1. [静态检查](https://github.com/vLLM-HUST/vllm-ascend-hust/blob/6cae2f6bc1e88fc6064bf941034a1d80bff4f7d6/vllm_ascend/ops/fused_moe/token_dispatcher.py#L351-L372)要求 Qwen3.5 MoE 文本模型、TP2、非 EP、256 个本地专家、Top-8、Triton、支持稀疏分组表，无 LoRA 和动态或强制 EPLB。[逐次检查](https://github.com/vLLM-HUST/vllm-ascend-hust/blob/6cae2f6bc1e88fc6064bf941034a1d80bff4f7d6/vllm_ascend/ops/fused_moe/token_dispatcher.py#L374-L400)要求连续 BF16 `[1,2048]` 和同卡连续 INT32 `[1,8]`，无量化、额外映射、冗余专家、输入侧路由加权等。填充成两行时[回到原生路由](https://github.com/vLLM-HUST/vllm-ascend-hust/blob/6cae2f6bc1e88fc6064bf941034a1d80bff4f7d6/vllm_ascend/ops/fused_moe/token_dispatcher.py#L468-L497)。单 token 的分块预填充尾部也可能满足条件。**开启 `VLLM_HUST_GMM_ROUTE_TRACE_DIR` 会关闭候选**，诊断改看独立的设备 trace。
2. 对照[分发核](https://github.com/vLLM-HUST/vllm-ascend-hust/blob/6cae2f6bc1e88fc6064bf941034a1d80bff4f7d6/vllm_ascend/ops/triton/moe_decode_dispatch.py#L20-L77)和[完整子链](https://github.com/vLLM-HUST/vllm-ascend-split-batch-hust/blob/3a49838474fab6625431cb5f6b0ca2740a9f97a3/ops/moe_decode_dispatch/bench_l0.py#L142-L180)。一个 Triton launch 启动 8 个 program，每个写一份相同的激活和 32 个专家条目。第 0 个还写稳定逆置换。type 2 表先按专家号排非空组，再排空组，两个原生 GMM 直接消费。用路由 `[9,2,2,0,2,1,2,9]` 手算，非空前缀应为 `(0,1),(1,1),(2,4),(9,2)`，原槽到排序位置应为 `[6,2,3,0,4,1,5,7]`。还原 256 项计数，与 type 1 逐项比较，再验两次 GMM 和反排。
3. 在对应宿主先跑 [`python -m pytest -q tests/ut/ops/test_moe_decode_dispatch.py`](https://github.com/vLLM-HUST/vllm-ascend-hust/blob/6cae2f6bc1e88fc6064bf941034a1d80bff4f7d6/tests/ut/ops/test_moe_decode_dispatch.py#L67-L84)，确认默认关闭、单行命中和多行回退。用隔离解释器载入该宿主，再到 Split Batch 仓执行[微基准](https://github.com/vLLM-HUST/vllm-ascend-split-batch-hust/blob/3a49838474fab6625431cb5f6b0ca2740a9f97a3/ops/moe_decode_dispatch/README.md#L13-L28)。计时只含图回放，打开服务开关前后要分进程。数值标准是有限、同 dtype、逐位一致，另换输入和路由后重放。

[脚本](https://github.com/vLLM-HUST/vllm-ascend-split-batch-hust/blob/3a49838474fab6625431cb5f6b0ca2740a9f97a3/ops/moe_decode_dispatch/bench_l0.py#L192-L206)使用可见设备 0，先把单卡可见范围限制到分配的设备。保留 Python 断言。[第二条命令](https://github.com/vLLM-HUST/vllm-ascend-split-batch-hust/blob/3a49838474fab6625431cb5f6b0ca2740a9f97a3/tools/operator_tools/l0_trace_record.py#L156-L178)按现有证据目录校验结构，带 `--dry-run` 只打印记录，不改原数据。

```bash
OUT=$(mktemp -d)
python ops/moe_decode_dispatch/bench_l0.py --out "$OUT/moe.json"
python tools/operator_tools/l0_trace_record.py moe_decode_dispatch --receipt "$OUT/moe.json" --dry-run
```

**读原记录时分清两个分母。** [原环境与宿主指纹](https://github.com/vLLM-HUST/vllm-ascend-split-batch-hust/blob/3a49838474fab6625431cb5f6b0ca2740a9f97a3/ops/moe_decode_dispatch/evidence.json#L3-L57)为 910B2、CANN 9.1.0、Torch 2.13.0+cpu、torch_npu 2.13.0.rc1、Triton Ascend 3.2.2，Core `f18cf803`，Ascend 基底 `c2987c11` 加候选，不能用后续开关倒推历史命中。

| 范围 | 项目报告 | 判读 |
|---|---|---|
| 单卡合成 TP 分片，BF16，[互异 8 专家](https://github.com/vLLM-HUST/vllm-ascend-split-batch-hust/blob/3a49838474fab6625431cb5f6b0ca2740a9f97a3/ops/moe_decode_dispatch/bench_l0.py#L16-L29)，每臂预热 12 次，120 对交替采样，每次 4 次回放，[设备事件计时](https://github.com/vLLM-HUST/vllm-ascend-split-batch-hust/blob/3a49838474fab6625431cb5f6b0ca2740a9f97a3/ops/moe_decode_dispatch/bench_l0.py#L65-L108) | [分发中位数](https://github.com/vLLM-HUST/vllm-ascend-split-batch-hust/blob/3a49838474fab6625431cb5f6b0ca2740a9f97a3/ops/moe_decode_dispatch/evidence.json#L388-L411) 21.845→25.243 µs/次，[完整本地链](https://github.com/vLLM-HUST/vllm-ascend-split-batch-hust/blob/3a49838474fab6625431cb5f6b0ca2740a9f97a3/ops/moe_decode_dispatch/evidence.json#L413-L447) 101.048→74.187 µs/次 | 分发承担了建表工作，须查消费者跳过空专家后省下多少时间。另跑重复专家、全选 255 号专家 |
| 双卡 Qwen3.5-35B-A3B BF16、TP2、FULL_AND_PIECEWISE、B1、1024 入 128 出、无投机、关前缀缓存、开分块预填充、温度 0、种子 42。只截 32 个 decode 步 × 40 层 | [rank 0](https://github.com/vLLM-HUST/vllm-ascend-split-batch-hust/blob/3a49838474fab6625431cb5f6b0ca2740a9f97a3/ops/moe_decode_dispatch/evidence.json#L221-L264) 和 [rank 1](https://github.com/vLLM-HUST/vllm-ascend-split-batch-hust/blob/3a49838474fab6625431cb5f6b0ca2740a9f97a3/ops/moe_decode_dispatch/evidence.json#L269-L302) 各命中 1280 次、回退 0，两臂每卡各 2560 次 GMM。rank 0 的分发累计 +13,825.24 µs，两次 GMM 合计 −35,284.98 µs | 这是该窗口的设备任务差额。还要算通信、等待和其他核，不能把差额当作服务加速。[36 对请求、4608 个输出 token](https://github.com/vLLM-HUST/vllm-ascend-split-batch-hust/blob/3a49838474fab6625431cb5f6b0ca2740a9f97a3/ops/moe_decode_dispatch/REPORT.md#L13-L25)的数值检查没有替代正式服务配对 |

**每层多了多少工作？** 只在上表 rank 0 的 1280 个命中上摊销，分发约 +10.80 µs，两次 GMM 合计约 −27.57 µs，三项设备任务净少约 16.77 µs/次。这里没有扣除重叠，也没算反排。拿这个差额回时间线找相邻任务和跨卡等待，不能再乘两卡预测服务收益。

### 从投影到专家输出，哪些中间量可以省

#### 双门合并遇到非连续输出

[组内合并双门的反例](https://github.com/vLLM-HUST/vllm-ascend-split-batch-hust/blob/3a49838474fab6625431cb5f6b0ca2740a9f97a3/ops/moe_gate_merge/REPORT.md#L3-L23)在 910B2、Qwen3.5-35B-A3B、TP2、BF16 decode 下，把 `[32,2048]` 的 256 路 router 与 1 路共享门合并。紧凑输出的行距变成 257 个元素即 514 字节，切开再做两次 `contiguous`，图回放全链反而更慢，未集成。复验要同时圈出 GEMM 和两次复制，另测带对齐填充的同语义实现，先验证尾部和读回范围。

**先把两组记录分开。** [早期汇总](https://github.com/vLLM-HUST/vllm-ascend-split-batch-hust/blob/3a49838474fab6625431cb5f6b0ca2740a9f97a3/ops/moe_gate_merge/evidence.json#L4-L36)给出的两次 GEMM 为 21.81 µs，合并乘法为 13.22 µs，接上切片连续化后为 26.19 µs。省下的 8.59 µs 小于报告中的额外 12.97 µs。现存 [`bench_l0.py`](https://github.com/vLLM-HUST/vllm-ascend-split-batch-hust/blob/3a49838474fab6625431cb5f6b0ca2740a9f97a3/ops/moe_gate_merge/bench_l0.py#L11-L63) 只捕获两张图，分别做两次乘法和合并后两次连续化。限制到分配的 NPU 后，在 Split Batch `3a49838` 运行 `python ops/moe_gate_merge/bench_l0.py`。它用设备 0、种子 42，交替预热 20 次，再顺序各回放 200 次，打印平均 µs。仅靠这条命令不能还原裸合并乘法或配对中位数。

[另一次保留布局的复测](https://github.com/vLLM-HUST/vllm-ascend-split-batch-hust/blob/3a49838474fab6625431cb5f6b0ca2740a9f97a3/ops/moe_gate_merge/evidence.json#L44-L92)用 910B2、CANN 9.1.0、Torch 2.10.0+cpu、torch_npu 2.10.0.post4、Triton 3.2.0，输入为合成形状。[预热 10 次，100 个样本，每张图重复 20 次、交替顺序](https://github.com/vLLM-HUST/vllm-ascend-split-batch-hust/blob/3a49838474fab6625431cb5f6b0ca2740a9f97a3/ops/moe_gate_merge/evidence.json#L251-L265)。合并权重在计时外准备，图事件包含回放调度和输出复制，未锁频。

| 本地 M | 两次乘法 → 合并后连续化，中位数 µs | 检查切片 |
|---|---|---|
| [1](https://github.com/vLLM-HUST/vllm-ascend-split-batch-hust/blob/3a49838474fab6625431cb5f6b0ca2740a9f97a3/ops/moe_gate_merge/evidence.json#L93-L143) | 10.285 → 4.404 | 单行时两个切片均已连续 |
| [8](https://github.com/vLLM-HUST/vllm-ascend-split-batch-hust/blob/3a49838474fab6625431cb5f6b0ca2740a9f97a3/ops/moe_gate_merge/evidence.json#L145-L196) | 11.2085 → 8.4735 | 两个视图跨行，仍有净收益 |
| [32](https://github.com/vLLM-HUST/vllm-ascend-split-batch-hust/blob/3a49838474fab6625431cb5f6b0ca2740a9f97a3/ops/moe_gate_merge/evidence.json#L198-L249) | 10.3455 → 13.209 | 两次连续化都留在计时内，净收益变负 |

三档均过本次 `atol=rtol=0.001` 检查。未重测模型、内存峰值、服务或 MOD，也未证明当前宿主命中。按连续 BF16 输出手算，32 行切片连续化需读写 `32×257×2×2 = 32,896` 字节。这个量不大，仍要区分复制发射、跨行访问和乘法自身的分块变化。记录两种切片的 stride，不能只看 257 的奇偶。

<details>
<summary>CPU 检查视图是否触发复制，设备上怎样拆开乘法和连续化</summary>

```python
import torch

for m in (1, 8, 32):
    y = torch.empty((m, 257), dtype=torch.bfloat16)
    for z in (y[:, :256], y[:, 256:]):
        assert z.stride() == (257, 1)
        assert z.is_contiguous() == (m == 1)
        assert (z.contiguous().data_ptr() == z.data_ptr()) == (m == 1)
```

在同一 M 另捕获只做合并乘法的图，按轮次换序。先比较连续化前后两个输出与原生门控，再看图内复制和后续 Top-K、共享专家是否还要求连续。若下游可直接消费带步幅视图，另测这条完整路径。只删除两次 `contiguous` 的微基准改变了输出契约，不能直接替换进服务。

</details>

#### Linear 与 SwiGLU

[OPset](https://vllm-hust.sage.org.ai/plugins.html#vllm-hust-opset) · [SAGE 算子剖析](https://workbench.sage.org.ai/#/topics/operator-optimization) · [原实验](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/819b1975f346dca514f58880ca62518850100b2d/archive/mod-git-20261022/vllm-hust-opset/snapshot/docs/optimizations/linear-swiglu-graph.md#L5-L25)

Qwen2.5-7B BF16、910B2，未量化的 Graph/Triton 把 gate/up 投影和 SwiGLU 合在一核，省去 `[M, 2N]` 写回再读。K=3584，N=18944，M=32 时每臂预热 10 次、同步采样 50 次，均值 0.4989→0.4095 ms。M>128 回原路径。[R10 两个 rank](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/sr-exploration-20261120/README.md#L97-L109)均未打开所需的 batch-invariant。

<details>
<summary>CBUF 超限、128 / 129 行回退与 ShareGPT 64 请求服务记录</summary>

按上述 BF16 形状，单次省去的逻辑读写量为 `2 × M × 2N × 2 B = 4.625 MiB`，实际 HBM 流量要结合缓存命中看。原实验 256 列 tile 超出 CBUF，128 列能编译，[较大的多 tile 形状还出现错误值](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/819b1975f346dca514f58880ca62518850100b2d/archive/mod-git-20261022/vllm-hust-opset/snapshot/docs/optimizations/linear-swiglu-graph.md#L46-L54)。在 128 和 129 行分别做同形状对拍，129 行应保留 GEMM 和 `npu_swiglu`，另查未知 FX 子图的回退。

[归档接入说明](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/819b1975f346dca514f58880ca62518850100b2d/archive/mod-git-20261022/vllm-hust-opset/snapshot/README.md#L49-L79)对应 OPset 0.3.2 与 Triton Ascend 3.2.2。先验证同版宿主，核对 `VLLM_BATCH_INVARIANT=1` 和[单项选择](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/819b1975f346dca514f58880ca62518850100b2d/archive/mod-git-20261022/vllm-hust-opset/snapshot/README.md#L26-L38) `VLLM_HUST_OPERATOR_OPTIMIZATIONS=linear-swiglu-graph`，防止一并开启其他优化。[原服务实验](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/819b1975f346dca514f58880ca62518850100b2d/archive/mod-git-20261022/vllm-hust-opset/snapshot/docs/optimizations/linear-swiglu-graph.md#L28-L51)在 Qwen2.5-7B-Instruct、910B2、BF16、CANN 9.0.0、Graph、batch-invariant 下，预热 8 请求，ShareGPT 64 请求、并发 4、输出长度 128，三轮配对输出吞吐均值 187.5615→197.3891 token/s，TPOT 均值 19.3481→18.6088 ms。[六次正式运行](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/819b1975f346dca514f58880ca62518850100b2d/archive/mod-git-20261022/vllm-hust-opset/snapshot/docs/optimizations/linear-swiglu-graph.md#L30-L44)均完成 64/64，另配对的正确性提示文本输出一致。未做负载预热的一轮受 Triton 首次 JIT 影响，TPOT 反而退化。

[公开兼容配置](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/website-publication/data/ecosystem.json#L3375-L3380)另列 CANN 9.1 beta.3。不能把 CANN 9.0.0 下的测量移给它，ACLNN 和量化路径也要另验。

</details>

#### 共享专家的舍入与清零

[共享专家修正及反例](https://github.com/vLLM-HUST/vllm-hust-weight-layout-research/blob/28e7e3e09053b3b1d5c5b8daf5d33a65bfb5f811/evidence/fusion/README.md#L5-L23) · [三轮服务对照](https://github.com/vLLM-HUST/vllm-hust-weight-layout-research/blob/28e7e3e09053b3b1d5c5b8daf5d33a65bfb5f811/evidence/fusion/README.md#L32-L50)

<details>
<summary>TP2 服务置信区间和 Persistent MatMul 的非有限值 · 为什么保留 zeros</summary>

双 910B2、Qwen3.5-35B-A3B BF16、TP2、batch-invariant、Graph，融合核先把 FP32 累加值舍入到输入精度再激活。C1 输入 20 或 939 token、均生成 64 token，每轮预热 3 次、计时 5 次。按三对独立进程均值计算，短、长输入 TPOT 配对差（原生减候选）的描述性 95% 区间分别为 `[−0.4903,1.0894]` 和 `[−0.5358,0.7379]` ms，都含零。

[该次环境](https://github.com/vLLM-HUST/vllm-hust-weight-layout-research/blob/28e7e3e09053b3b1d5c5b8daf5d33a65bfb5f811/evidence/fusion/README.md#L100-L101)是 Core `0fc695f`、Ascend `5cb98ca`、CANN 9.1.0、Torch 2.10.0+cpu、torch_npu 2.10.0.post4、Triton Ascend 3.2.2。

另测 Persistent MatMul，输入 `(20,2048)`、权重 `(6144,2048)` 时 `empty` 出现非有限值，保留 `zeros`。用 NaN 预填输出再检查覆盖。

外层 FX 看不到 `moe_forward_shared` 内的投影，先确认内部适配已执行。固定输入，将输出缓冲依次预填 0、7、NaN，覆盖最后一块和下一次回放。若有效位依赖旧值，停止比较 `empty` 的时延。该反例尚未定位到具体编译阶段。[并发 2 首轮基线波动](https://github.com/vLLM-HUST/vllm-hust-weight-layout-research/blob/28e7e3e09053b3b1d5c5b8daf5d33a65bfb5f811/evidence/fusion/README.md#L45-L52)也应保留，不能混进 C1。

</details>

#### 反排和整段 MLP

[OpFuse](https://vllm-hust.sage.org.ai/plugins.html#opfuse) · [门控](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/website-publication/data/ecosystem.json#L1008-L1012) · [归并计时](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/r10-plugin-paired-mmlu10-20261125/measurements/opfuse-routed-combine-gather.json#L19-L44)

单卡 910B2，BF16 共享专家 sigmoid 查表在 3、6 行略快，12–108 行变慢。另一项用 Triton 替代路由专家原生 unpermute，三种合成路由下输出逐位一致，210 对中 200 对更慢。[组件初筛](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/r10-plugin-paired-mmlu10-20261125/README.md#L3-L8)止步于此。

<details>
<summary>反排原始证据 · 合成路由分布、特殊值和 210 对计时</summary>

结合[逐对记录](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/r10-plugin-paired-mmlu10-20261125/measurements/opfuse-routed-combine-gather.json#L62-L80)和[特殊值检查](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/r10-plugin-paired-mmlu10-20261125/README.md#L3-L8)复查。R10 `2026.11.24.10` 的反排使用 Qwen3.5-35B-A3B BF16 的 TP2 每侧几何，256 专家、Top-8，3/6/12/24/40 行各有 spread、hot、no-zero，15 格各 14 对，交替顺序。原生臂包含索引 abs。输入另含 NaN、Inf、正负零与次正规值，共核对 3,667,968 个输出值。真实路由频率未观测，不能用这 15 格简单平均估计服务收益。

</details>

IntelliStream [StateAxis Launch Fusion](https://github.com/intellistream/stateaxis-launch-fusion/blob/a3f81dcacecc81c45ea7759cfe36eb3fd9ad93f2/README.md#L5-L27) · [原始计时与门槛](https://github.com/intellistream/stateaxis-launch-fusion/blob/a3f81dcacecc81c45ea7759cfe36eb3fd9ad93f2/evidence/issue54-full-mlp-heterogeneous24-r3-npu4/summary.md#L27-L56)

<details>
<summary>PTO 整段 MLP · 基线漂移 4.727%，封存形状与宿主装配</summary>

Qwen2.5-14B BF16、物理 B32，PTO 候选与前后两次对照各起新进程，预热 5 次、测 50 次。按对照→候选→对照，设备事件均值为 421.815→370.623→442.236 µs。两次对照漂移 4.727%，超过预设 2%，不据此认定提速。

[封存参数](https://github.com/intellistream/stateaxis-launch-fusion/blob/a3f81dcacecc81c45ea7759cfe36eb3fd9ad93f2/src/stateaxis_launch_fusion/__init__.py#L8-L24)要求工作区 1,769,472 字节、对齐 512。先在该仓用 `PYTHONPATH=src python -c 'from stateaxis_launch_fusion import LaunchFusionConfig as C; C(physical_batch=16)'` 验证修改封存配置会抛 `ValueError`。合法配置下遇到非 B32 的运行批次则应回 ACLNN，这与修改配置本身不同。

具备该仓测试依赖时跑 [`pytest -q`](https://github.com/intellistream/stateaxis-launch-fusion/blob/a3f81dcacecc81c45ea7759cfe36eb3fd9ad93f2/tests/test_manifest.py#L11-L31)。按[ECPA 示例](https://github.com/intellistream/stateaxis-launch-fusion/blob/a3f81dcacecc81c45ea7759cfe36eb3fd9ad93f2/README.md#L10-L24)在该仓为以下两条命令设置 `VLLM_HUST_EXT_CONFIG=evidence/ecpa-contract-20261011/manager-config.json`，先 `vllm-hust-ext extension check org.vllm-hust.stateaxis-launch-fusion`，再 `vllm-hust-ext run --dry-run -- /bin/true`。这只能验证装配，宿主还须识别封存的 PTO 组件并产生实际执行记录，关闭后保留 ACLNN 对照。[上一版越界](https://github.com/intellistream/stateaxis-launch-fusion/blob/a3f81dcacecc81c45ea7759cfe36eb3fd9ad93f2/evidence/issue54-full-mlp-heterogeneous24-r3-npu4/summary.md#L8-L21)把 1024 元素静态 tile 按 768 元素的动态工作量安排 UB 偏移，相邻区域重叠。修正版把静态容量也调到 768，按静态占用推导所有偏移。先逐段列出 UB 起止地址，再看耗时。

</details>

### 量化模型在加载前就不匹配怎么办

[vLLM-HUST 的量化工具 0.5.0](https://github.com/vLLM-HUST/vllm-ascend-quant-hust/blob/3f1eb6aa4cae9251e337c87b908dcdc6fc9b0c8d/README.md#L18-L50)有一个不必加载权重的入口。在 `3f1eb6a` 的源码树和装了 pytest 的 CPU 环境里先做前一项。后一项仅在安装工具并持有该配方的完整本地模型时运行，`ARTIFACT` 指向模型目录。仓库不附权重。

<details>
<summary>量化配方的 CPU 测试、6 片权重清单与单 910B3 的验证边界</summary>

```bash
PYTHONPATH=src python -m pytest -q tests/test_qwen35_recipe.py tests/test_scope.py
ascend-quant-toolkit verify-artifact --artifact "$ARTIFACT" \
  --recipe qwen35-35b-a3b-w4a8-gdnw8a8
```

[合成反例](https://github.com/vLLM-HUST/vllm-ascend-quant-hust/blob/3f1eb6aa4cae9251e337c87b908dcdc6fc9b0c8d/tests/test_scope.py#L92-L180)分别放入 W8A16、缺失或类型不一致的 `in_proj_qkv / in_proj_z`、误量化的 FLOAT 层和错误分片。[检查器](https://github.com/vLLM-HUST/vllm-ascend-quant-hust/blob/3f1eb6aa4cae9251e337c87b908dcdc6fc9b0c8d/src/ascend_quant_toolkit/scope.py#L130-L174)读 `quant_model_description.json` 与分片清单，[配方](https://github.com/vLLM-HUST/vllm-ascend-quant-hust/blob/3f1eb6aa4cae9251e337c87b908dcdc6fc9b0c8d/README.md#L114-L125)要求专家 W4A8、GDN 的 QKV/Z/输出投影 W8A8、共享专家保留浮点等，共 6 片、24,047,130,272 字节。两路 GDN 投影会合并加载，只有一侧量化可能到装配时才失败。[命令](https://github.com/vLLM-HUST/vllm-ascend-quant-hust/blob/3f1eb6aa4cae9251e337c87b908dcdc6fc9b0c8d/src/ascend_quant_toolkit/cli.py#L112-L117)对返回 `valid=false` 的检查退出码为 2。`valid=true` 也不验证每个权重值或目标设备可执行性。

[混合格式不能套用单方案运行契约](https://github.com/vLLM-HUST/vllm-ascend-quant-hust/blob/3f1eb6aa4cae9251e337c87b908dcdc6fc9b0c8d/README.md#L139-L167)。原曲线来自单 910B3、TP1 和有本地改动的宿主，不能移作固定版的性能对照。通过离线检查后，在分配的机器上先记录一个实际投影和一层专家使用的量化实现，分别核对输入转换、内部累加和输出精度，再用[固定版的分组乘检查](#从线性层走到两次分组乘)定位耗时。

</details>

### GDN 的常量、递归状态与回退

**加载时能缓存什么？** [GDN Optimizations](https://github.com/vLLM-HUST/vllm-hust-gdn-optimizations/blob/31dc754bd53da92aa2d00cdf5f4a56e8dcd045a0/README.md#L13-L52) · [实际分派](https://github.com/vLLM-HUST/vllm-hust-gdn-optimizations/blob/31dc754bd53da92aa2d00cdf5f4a56e8dcd045a0/src/vllm_hust_gdn_optimizations/static_decay.py#L115-L136)

`static-decay` 在加载后缓存 [`-exp(A_log)`](https://github.com/vLLM-HUST/vllm-hust-gdn-optimizations/blob/31dc754bd53da92aa2d00cdf5f4a56e8dcd045a0/src/vllm_hust_gdn_optimizations/kernels.py#L107-L111)，不缓存请求状态。token 行数、每 rank 头数或连续性不符时走原门控。逐 rank 查 `cache-prepared` 和 `candidate-exercised`，所列宿主 NPU 性能待验，`native-delayed` 拒绝启用。

<details>
<summary>验证 static-decay 的宿主、开关、1 / 16 行命中与 2 行回退</summary>

在该 MOD 仓设置 `HOST` 为 Ascend-HUST `7602797` 的本地根目录，用 [`python tools/check_host_contract.py "$HOST"`](https://github.com/vLLM-HUST/vllm-hust-gdn-optimizations/blob/31dc754bd53da92aa2d00cdf5f4a56e8dcd045a0/tools/check_host_contract.py#L17-L26) 检查源文件。按实填 `VLLM_HUST_GDN_STATIC_DECAY_EXPECTED_LAYERS` 和 `VLLM_HUST_GDN_STATIC_DECAY_HEADS_PER_RANK`，只切换 `VLLM_HUST_GDN_OPTIMIZATIONS=static-decay`。

[默认候选行数](https://github.com/vLLM-HUST/vllm-hust-gdn-optimizations/blob/31dc754bd53da92aa2d00cdf5f4a56e8dcd045a0/src/vllm_hust_gdn_optimizations/static_decay.py#L77-L95)为 1、16，用 2 行和非连续输入作负例。[内核](https://github.com/vLLM-HUST/vllm-hust-gdn-optimizations/blob/31dc754bd53da92aa2d00cdf5f4a56e8dcd045a0/src/vllm_hust_gdn_optimizations/kernels.py#L82-L111)按 8 头、64 行分块。[入口](https://github.com/vLLM-HUST/vllm-hust-gdn-optimizations/blob/31dc754bd53da92aa2d00cdf5f4a56e8dcd045a0/src/vllm_hust_gdn_optimizations/kernels.py#L11-L21)对 `seq_len`、`NUM_HEADS` 等参数指定 `do_not_specialize`，不等于所有形状都能过宿主门槛。`candidate-exercised` 只首次发出，不能用日志行数估计调用次数。检查两个输出 `g、beta`，再比状态更新，换权重后用新进程重建缓存。

</details>

**首块和续块的工作不同。** [Split Batch 交付清单](https://github.com/vLLM-HUST/vllm-ascend-split-batch-hust/blob/3a49838474fab6625431cb5f6b0ca2740a9f97a3/docs/delivery-inventory.md#L16-L21) · [宿主实现](https://github.com/vLLM-HUST/vllm-ascend-hust/blob/6cae2f6bc1e88fc6064bf941034a1d80bff4f7d6/vllm_ascend/ops/gdn.py#L654-L724) · [验证入口](https://github.com/vLLM-HUST/vllm-ascend-split-batch-hust/blob/3a49838474fab6625431cb5f6b0ca2740a9f97a3/ops/gdn_prefill_fused/README.md#L12-L31)

根规划器标为 `import_only`，不能激活双流回放。[后来合入的宿主分支](https://github.com/vLLM-HUST/vllm-ascend-split-batch-hust/blob/3a49838474fab6625431cb5f6b0ca2740a9f97a3/docs/delivery-inventory.md#L51-L51) `based/split-batch-baseline` 默认关闭此优化。[`VLLM_HUST_GDN_PREFILL_FUSED=1`](https://github.com/vLLM-HUST/vllm-ascend-hust/blob/6cae2f6bc1e88fc6064bf941034a1d80bff4f7d6/vllm_ascend/ops/gdn.py#L134-L140) 的预处理与状态读写融合要求纯 prefill、BF16 输入、连续 FP32 状态池、无投机掩码等，保留原 `npu_chunk_gated_delta_rule`。用非连续块表列和负槽号核对[写回](https://github.com/vLLM-HUST/vllm-ascend-hust/blob/6cae2f6bc1e88fc6064bf941034a1d80bff4f7d6/vllm_ascend/ops/triton/gdn_prefill_fused.py#L241-L265)及下一块回读。[首块追踪](https://github.com/vLLM-HUST/vllm-ascend-split-batch-hust/blob/3a49838474fab6625431cb5f6b0ca2740a9f97a3/ops/gdn_prefill_fused/REPORT.md#L19-L25)没测到续块读取。

<details>
<summary>Split Batch 的宿主测试与手算 · 非连续块表、负槽、下一块回读和失败记录</summary>

[旧说明](https://github.com/vLLM-HUST/vllm-ascend-split-batch-hust/blob/3a49838474fab6625431cb5f6b0ca2740a9f97a3/ops/gdn_prefill_fused/README.md#L5-L9)提到 `additional_config` 优先。宿主 `6cae2f6` 的[单测](https://github.com/vLLM-HUST/vllm-ascend-hust/blob/6cae2f6bc1e88fc6064bf941034a1d80bff4f7d6/tests/ut/ops/test_qwen35_gdn_prefill_fused.py#L19-L30)已明确断言配置字段不存在，需在启动前设环境变量并重启。查[运行时条件](https://github.com/vLLM-HUST/vllm-ascend-hust/blob/6cae2f6bc1e88fc6064bf941034a1d80bff4f7d6/vllm_ascend/ops/gdn.py#L664-L685)的 PCP1、K/V 头维 128 与末轴步幅。在该宿主执行下面两项，第一项核对默认关闭及每 rank 的 `(K头,V头,头维)=(8,16,128)` 可用、`(3,6,128)` 不可用，第二项需要单卡。[预处理检查](https://github.com/vLLM-HUST/vllm-ascend-hust/blob/6cae2f6bc1e88fc6064bf941034a1d80bff4f7d6/vllm_ascend/ops/triton/gdn_prefill_fused.py#L37-L45)要求两种头数均为正的 2 的幂，V 头数是 K 头数的整数倍。

```bash
python -m pytest -q tests/ut/ops/test_qwen35_gdn_prefill_fused.py
python -m pytest -q tests/e2e/pull_request/one_card/ops/test_qwen35_gdn_prefill_fused.py \
  -k ssm_cache_strided_block_table
```

[手算一个宽度 2 的用例](https://github.com/vLLM-HUST/vllm-ascend-hust/blob/6cae2f6bc1e88fc6064bf941034a1d80bff4f7d6/tests/e2e/pull_request/one_card/ops/test_qwen35_gdn_prefill_fused.py#L135-L162)。把每个状态槽初始化为自己的编号。取块表第 0 列得到 `[3,1,5,-1]`，步幅为 2。历史标记 `[1,1,0,1]`，应读到 `[3,1,0,0]`。四行新值为 `[20,21,22,23]`，槽 5 虽没有历史仍应写 22，负槽必须跳过。换序读槽 `[5,3,1]`，应得 `[22,20,21]`。这能区分“本行不读历史”和“本行不写状态”。

在 Qwen3.5-35B-A3B、910B2、TP2、BF16 的[实验](https://github.com/vLLM-HUST/vllm-ascend-split-batch-hust/blob/3a49838474fab6625431cb5f6b0ca2740a9f97a3/ops/gdn_prefill_fused/REPORT.md#L3-L17)中，组件用单卡合成分片，模型验证用双卡。按[单卡脚本](https://github.com/vLLM-HUST/vllm-ascend-split-batch-hust/blob/3a49838474fab6625431cb5f6b0ca2740a9f97a3/ops/gdn_prefill_fused/bench_l0.py#L197-L220)在上面 Split Batch 仓用新建的 `OUT` 目录另跑 `python ops/gdn_prefill_fused/bench_l0.py --out "$OUT/gdn.json"`。

先验全首块，再在同一个状态池让部分行续算。块表取一列会保留原来的行步幅，[按 8192 元素分块](https://github.com/vLLM-HUST/vllm-ascend-hust/blob/6cae2f6bc1e88fc6064bf941034a1d80bff4f7d6/vllm_ascend/ops/triton/gdn_prefill_fused.py#L21-L46)的写核要用索引自身的 stride 并跳过负槽。换批序、让未选槽预填哨兵值，比较整个池与下块输出。[报告](https://github.com/vLLM-HUST/vllm-ascend-split-batch-hust/blob/3a49838474fab6625431cb5f6b0ca2740a9f97a3/ops/gdn_prefill_fused/REPORT.md#L7-L21)中旧版确实读错过非连续列，修正后预处理仍略慢。首次启动曾因循环导入中断，测试还曾误判偏移视图的末槽，修复后重跑，旧计时不混用。另查直接取 Z 的输出归一化，它可能在混批生效，不可倒推出纯 prefill 核已命中。

</details>

**状态过期时还能直接回原生核吗？** [GDN State Codec](https://github.com/vLLM-HUST/gdn-state-codec/blob/50771dab2bb2bae55d5c839269113221ec08ea76/README.md#L27-L47)是默认关闭、未通过性能与精确性验收的实验。`replace` 在压缩槽仍有效且未回写稠密池时，[保护逻辑](https://github.com/vLLM-HUST/gdn-state-codec/blob/50771dab2bb2bae55d5c839269113221ec08ea76/src/gdn_state_codec/runtime.py#L568-L618)拒绝续读该槽或在混批、投机、多请求时直接回退。`shadow` 保有稠密状态，允许清掉压缩槽并记原生回退。

<details>
<summary>运行 State Codec 的 CPU 回退测试</summary>

在该仓 `50771da`、已装 pytest 的 CPU 环境运行 `PYTHONPATH=src python -m pytest -q tests/test_runtime_fallback.py`。[用例](https://github.com/vLLM-HUST/gdn-state-codec/blob/50771dab2bb2bae55d5c839269113221ec08ea76/tests/test_runtime_fallback.py#L43-L108)先造活槽，再分别保留、失效或转 shadow，[宿主测试](https://github.com/vLLM-HUST/gdn-state-codec/blob/50771dab2bb2bae55d5c839269113221ec08ea76/tests/test_runtime_fallback.py#L111-L169)要求在卷积修改状态之前拒绝。这里验证的是状态所有权，不涉及 NPU 加速。

</details>

<details>
<summary>归档 · GDN 前后处理 12 核降到 2 核，为什么还要逐题核验</summary>

**怎样区分少发几个核和整步变快？** [Qwen3.5-35B-A3B 前后处理归档](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/opset-qwen35-gdn-prepost-20261215/README.md#L1-L12)使用 30 个非交错 GDN 层、双 910B2 TP2、CANN 9.1.0、Torch 2.10.0+cpu、torch_npu 2.10.0.post4、Triton Ascend 3.2.2，Core `0fc695f`、Ascend `5cb98ca`，FULL_AND_PIECEWISE、捕图 1/2/4/8/16/32。对照原生与 `qwen35-gdn-prepost-fusion`，[M=8 的 20 次回放剖析](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/opset-qwen35-gdn-prepost-20261215/evidence/profile_summary_M8.json#L1-L66)每次 12→2 核，设备任务合计 46.222→6.806 µs。

先找原来的 ConcatD 和 6 次 Slice，再找替代的 post-conv 和 gated RMSNorm。[同形状微基准](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/opset-qwen35-gdn-prepost-20261215/README.md#L46-L58)是 48.94→10.22 µs，计时口径不同。[首轮 MMLU-Pro Small](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/opset-qwen35-gdn-prepost-20261215/README.md#L36-L44)都答对 143/200，但各有 23 道仅一侧答对，截断 21→24。[归档边界](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/opset-qwen35-gdn-prepost-20261215/README.md#L67-L69)明确未合入 OPset。带投机掩码、PCP>1、310P 等应回退。这里不能从归档还原同版插件。

</details>

### 前缀、分段与主机图更新

沿同一请求记录页号、有效长度、图档和更新时刻。共享前缀先核对计费窗口，分段先查有没有实际执行搜索，图更新再查实时长度是否传进捕获任务。

<details>
<summary>FIA Shared Prefix · 种子耗时、不同输出量与短前缀退化</summary>

**共享前缀要把种子算进几次？** [FIA Shared Prefix 归档](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/17849854fd6c988ac2546d13f3d4dd24152701ff/reports/fia-gdn35-20261216/README.md#L7-L19) · [离线复算](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/17849854fd6c988ac2546d13f3d4dd24152701ff/reports/fia-gdn35-20261216/README.md#L21-L46) · [Attention Optimizations](https://github.com/vLLM-HUST/vllm-ascend-attention-optimizations/blob/555cef0dcdad10cecc772884c53533e76e623d33/src/vllm_ascend_attention_optimizations/__init__.py#L22-L38)

双 910B2、Qwen3.5-35B-A3B BF16、TP2、单草稿 MTP，开原生前缀缓存，四个数据集共 16 个独立请求正反序各一轮。`bench/pool.py` 的 `net` 计入种子时间，排除种子输出。原生、页映射加分叉共读、共享掩码加分叉共读分别为 67.457、113.133、106.742 token/s。三组分别输出 7735、7619、8143 token，共享掩码在短前缀上可退化，质量非劣未建立。Attention Optimizations 拒绝旧 selector。

按归档的校验顺序还原到空目录，运行 `python3.12 bench/pool.py` 再查 `bench/recompute_model.py n1 z1`。不要安装归档 wheel。另看 FG 在 GSM8K 冷启动的 P95 上升和热批次 MTP 接受率下降，独立采样的 HBM 不能解释整轮墙钟。

</details>

<details>
<summary>StateAxis · 统计开关、128-token 对齐和 V262 非有限值</summary>

**计数和加速要分开验证。** IntelliStream [StateAxis Shared Prefix Attention](https://github.com/intellistream/stateaxis-shared-prefix-attention/blob/59609808185acc659d1f3b84c4920e8f6140b149/README.md#L8-L22) · [V262 计时](https://github.com/intellistream/stateaxis-shared-prefix-attention/blob/59609808185acc659d1f3b84c4920e8f6140b149/evidence/historical-real-npu-component-gates/qwen14b_suffix_valid_v262_npu_timing_r01_rejected.json#L5-L16)

0.2.0 仅统计共用同一代物理状态、等长且对齐 128-token 块的 decode 行，仍走普通分页注意力。[V250 和 V262](https://github.com/intellistream/stateaxis-shared-prefix-attention/blob/59609808185acc659d1f3b84c4920e8f6140b149/README.md#L14-L22) 都未获准启用，V262 单独的正确性通过也没能覆盖配对计时中的失败。历史 V262 在 B32、2048-token 前缀下，每臂预热 5 次、交替采样 20 次。后缀 130 token 未过精度，145 token 出现非有限值，161 token 虽过精度，三档均未达各降 20% 的耗时门槛。开关对照只能估计统计开销，候选行数不能换算成实测 HBM 流量。

[配置](https://github.com/intellistream/stateaxis-shared-prefix-attention/blob/59609808185acc659d1f3b84c4920e8f6140b149/src/stateaxis_shared_prefix_attention/__init__.py#L9-L31)还要求稳定顺序、组规模 2–32、不延长状态寿命。可在 CPU 上运行 `PYTHONPATH=src python -c 'from stateaxis_shared_prefix_attention import SharedPrefixAttentionConfig as C; C(telemetry_only=False)'`，预期拒绝，不能靠改一位开关启用旧核。

在该仓按[安装与验证](https://github.com/intellistream/stateaxis-shared-prefix-attention/blob/59609808185acc659d1f3b84c4920e8f6140b149/README.md#L24-L33)运行 `pytest -q`。把同一组请求依次换为新一代物理页、长度差 1、长度相等但未对齐，观察候选计数何时归零并确认设备端仍为普通 PA。

</details>

<details>
<summary>Retrieval DSA · Quest 的检索页、全页控制与旧环境双卡命令</summary>

**稀疏取页在哪里花时间？** [vLLM-HUST Retrieval DSA](https://github.com/vLLM-HUST/vllm-hust-retrieval-DSA/blob/6931c4a2550182bd02b9be0aa62ce59db1a10dfb/README.md) 的 Quest 从旋转后 K 的逐维极值给页打分，按 query 头选择并包含尾页。先装 `'.[test]'` 并执行 `python -m unittest discover -s tests -v`。通用路径要求 BF16 GQA、V1、eager、同步调度、无前缀缓存与投机，`QUEST_PAGE=16` 是逻辑检索页，不能和引擎 `--block-size 128` 混用。[参考实验](https://github.com/vLLM-HUST/vllm-hust-retrieval-DSA/blob/6931c4a2550182bd02b9be0aa62ce59db1a10dfb/docs/ascend.md#L1-L21)在有本地改动的 910B3/CANN 9.1.0 环境，选配的 Ascend C 回载核要求两侧行步幅同为 2088 页。

对 Qwen3.5-35B-A3B BF16，按[专用脚本](https://github.com/vLLM-HUST/vllm-hust-retrieval-DSA/blob/6931c4a2550182bd02b9be0aa62ce59db1a10dfb/docs/ascend.md#L38-L54)做原生、全页控制、稀疏三组。[启动脚本](https://github.com/vLLM-HUST/vllm-hust-retrieval-DSA/blob/6931c4a2550182bd02b9be0aa62ce59db1a10dfb/scripts/run_ascend.sh#L7-L46)默认只暴露一张卡，设置 `VLLM_VERSION=0.25.1` 和 V1 runner。先按[旧环境布局](https://github.com/vLLM-HUST/vllm-hust-retrieval-DSA/blob/6931c4a2550182bd02b9be0aa62ce59db1a10dfb/docs/ascend.md#L3-L13)设置 `QUEST_RUNTIME`，其下要有 `.venv/bin/python`、`vllm-hust` 和 `vllm-ascend-hust`。文档记录的两个基础提交为 `d0f22d2` 和 `9bf964c`，不能还原未随提交发布的本地改动。下例的 `0,1` 换为分配的空闲设备，`MODEL` 指向对应本地模型，预先检查主机内存和 HBM。

```bash
ASCEND_RT_VISIBLE_DEVICES=0,1 bash scripts/run_ascend.sh "$MODEL" \
  --qwen35 --length 32768 --steps 32 --rounds 3 --batch 1 --tp 2
```

逐头对照[页集合、尾页、主机内容和回载](https://github.com/vLLM-HUST/vllm-hust-retrieval-DSA/blob/6931c4a2550182bd02b9be0aa62ce59db1a10dfb/scripts/check_reference_trace.py#L125-L199)，分别量打分、搬运、FIA 和整步，再查任务质量。只拿到逻辑页号时尚未完成 attention。也不要把它当作[另一个 CANN Quest 实验](industry.md#上游与跨平台资料)的调用证明。

</details>

<details>
<summary>分段改写 · 怎样用有序混批揭示全 decode 提前返回</summary>

**同一条“已生效”日志能证明做过搜索吗？** [Ascend Attention Boundary](https://github.com/xmdhb/vllm-hust-ascend-attention-boundary/blob/3572713e7944ea877b22f2a8a6bb053f348bfd25/src/vllm_hust_ascend_attention_boundary/boundary.py#L42-L96) · [Core Attention Boundary](https://github.com/xmdhb/vllm-hust-core-attention-boundary/blob/b5bc92a513a4ad043e39c7e2e3d6c4f4351114ff/src/vllm_hust_core_attention_boundary/boundary.py#L112-L163) · [R10 初筛](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/sr-exploration-20261120/README.md#L130-L138)

对照[固定版的分段顺序](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/utils.py#L525-L541)。Ascend 用 [`searchsorted`](https://github.com/xmdhb/vllm-hust-ascend-attention-boundary/blob/3572713e7944ea877b22f2a8a6bb053f348bfd25/src/vllm_hust_ascend_attention_boundary/boundary.py#L13-L17) 找首个 prefill，但全 decode 提前返回也会记 `runtime_effective`。Core 三段路径用查询长度与序列长度区分 extend 和 prefill。逐段核对请求数和 token 数。R10 的 MMLU-Pro 十题、并发 10、双 910B2 初筛中，Ascend 命中证据在预热期，Core 未确认双 rank 命中。

用排好序的一批，阈值 1，`query_start_loc=[0,1,2,5,9]`、`seq_lens=[9,17,20,4]`。Core 应返回请求数 `(2,1,1)`、token 数 `(2,3,4)`。Ascend 默认两段返回 `(2,2,2,7)`。再换全 decode，单独数真正调用 `find_first_true_boundary` 的次数。`searchsorted` 依赖单调掩码，不能拿打乱的分段直接跑。

</details>

<details>
<summary>R10 多捕一档图 · 初筛、判分订正与确认跑的截断</summary>

**多捕一档图，判分怎么变了？** [R10 同机初筛](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/r10-plugin-paired-mmlu10-20261125/README.md#L21-L39)在 Qwen3.5-35B-A3B、双 910B2、BF16、TP2、FULL 3072、MTP2、65536 上下文下并发固定 MMLU-Pro 十题。保留 40 行图和混合图，只多捕 30 行图。原生两侧各命中 40 行 477 次，新档各命中 410 次。候选首次启动在计时前退出，修正接入才完成顺序配对。输出吞吐 354.59→409.26 token/s，完成窗口 68.229→62.897 秒，输出工作量不同。

[判分订正与确认跑](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/r10-graph30-scoring-correction-20261125/README.md)保留原分 10→8。取最后一个明确选项后两臂都为 10/10，但没有一题生成文本完全相同。另起候选进程，30 行每卡命中 480 次，修正后 9/10，仍有一题在 8192 token 上限截断。质量未过。若要定位分歧，保存请求到图的成员映射、首个不同 token 前的 logits 和状态，只有按 rank 汇总的图次数无法归因。

</details>

<details>
<summary>SGLang Prepared Dispatch · 28 条 FIA 记录的动态参数、ABI 失败与配对吞吐</summary>

**SGLang 对照。** [SGLang Prepared Dispatch](https://github.com/vLLM-HUST/sglang-hust-prepared-dispatch/blob/27e296ffbb9515b9015609caf8fb7eafac7f4a23/README.md#L14-L63) · [动态参数](https://github.com/vLLM-HUST/sglang-hust-prepared-dispatch/blob/27e296ffbb9515b9015609caf8fb7eafac7f4a23/src/traceloom_prepared_dispatch/policy.py#L35-L56) · [配对证据](https://github.com/vLLM-HUST/sglang-hust-prepared-dispatch/blob/27e296ffbb9515b9015609caf8fb7eafac7f4a23/docs/EVIDENCE.md#L3-L34)

SGLang 0.5.23、910B2、CANN 9.1，预封装 28 条 FIA 记录的固定参数，[C++ 分派](https://github.com/vLLM-HUST/sglang-hust-prepared-dispatch/blob/27e296ffbb9515b9015609caf8fb7eafac7f4a23/src/traceloom_prepared_dispatch/typed_plan.cpp#L99-L111)仍传实时 KV 长度。Qwen3-0.6B BF16、TP1，[B5、128 入 64 出](https://github.com/vLLM-HUST/sglang-hust-prepared-dispatch/blob/27e296ffbb9515b9015609caf8fb7eafac7f4a23/evidence/protocol.json#L1-L36)，两臂保留 batch-copy，四对独立进程吞吐比中位数 1.0935。封装后的适配器待复测，[R10](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/r10-plugin-paired-mmlu10-20261125/README.md#L10-L16)也未触发对应入口。

按同版 SGLang `297e54f`、Torch 2.10.0+cpu、torch_npu 2.10.0.post6 在独立副本做 `traceloom-prepared-dispatch build` 和 `check`。两臂均挂 `--with-batch-copy`，只切 `TRACELOOM_PREPARED_DISPATCH_ENABLE`。先在 B5、B2 和 3→2→1 排空时打开 `TRACELOOM_PREPARED_DISPATCH_METADATA_GUARD=1`，逐记录核对实时 KV。正式计时关 guard 和 profiler。

图档 1/2/4/8，温度 0、忽略 EOS、开 top-1 logprob，按 AB/BA/BA/AB 换序，每进程预热 2 批、测 6 批，240 请求共 15,360 个输出 token，作者报告 token、top-1 ID 和 logprob 一致。

最早的生成头文件 ABI 未通过，成功版走 TensorList-out 签名，不能再乘一次 batch-copy 的收益。[另采的 28 次调用](https://github.com/vLLM-HUST/sglang-hust-prepared-dispatch/blob/27e296ffbb9515b9015609caf8fb7eafac7f4a23/docs/EVIDENCE.md#L3-L15)合计中位数 2.874→1.953 ms，整个更新 worker 为 4.624→3.942 ms，和未采集的正式吞吐分开。

</details>

### 不用设备复算两组服务记录

**先读结论。** R11 的 9B 实验中，GDN 组件在 80 和 96 行都过了筛选，放到 C24 等长解码却两轮均降速。先看[原始指标与判据](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/r11-isolated-1226/matrix.md#L46-L60)，再用下方脚本复算。第一组 35B 用于校验时间窗口，第二组 9B 才有换核对照。

<details>
<summary>另配到达轨迹和站点编排 · BURSTGPT、DeepLinkEngine 与直连基线</summary>

**先选工具。** [llm-workloads-and-benchmarks](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/README.md#L1-L15)保管负载、协议与公开证据。在装好相应数据组件的环境运行 `python -m vllm_hust_benchmark.workload_data source-plan BURSTGPT`，分清[读取、准备与执行脚本](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/workload-preparation/README.md#L3-L19)。只有到达轨迹时，注明补出的 prompt、输出上限、是否流式、种子与到达率，不能声称复现真实语义。需要站点编排时，[`vllm-hust-benchmark experiment ... --dry-run`](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/README.md#L17-L33)还依赖配套 DeepLinkEngine 和站点配置，检查最终命令与是否直连。仅做上述单核筛查时，先用固定版 `vllm bench serve`，不要把加控制器与换核放在同一次 A/B。

</details>

<details>
<summary>第一组 · 35B C8 合成负载，为什么要把排空计入吞吐分母</summary>

**第一组检验吞吐的分母。** [12 月 30 日的 R11 独立补测](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/r11-35b-synthetic-c8-20261230/README.md#L1-L25)用 Qwen3.5-35B-A3B BF16、双 910B2、TP2、CANN 9.1.0、R11 2026.11.26.11、steady-mixed-1536、E36/R54、MTP2、FULL 图。8 路闭环直连，温度 0、种子 17、忽略 EOS、固定输出 256，正式窗口前缀命中为零。两档分别预热 60 秒，正式提交 300 秒后排空。首个非空推理或正文增量作为首包，TPOT 分母为 255，尾延迟取最近秩。

| 实际输入 token/请求 | 正式完成 | 输出 token | 含排空秒数 | 双卡输出 token/s | TPOT P95（ms） |
|---:|---:|---:|---:|---:|---:|
| 4115 | 457 | 116992 | 302.697 | 386.50 | 19.73 |
| 16407 | 204 | 52224 | 304.809 | 171.33 | 41.86 |

各档只测一次，未评质量。两 rank 在编译封存后未见 Dynamo 或 Triton 新编译，CANN 编译未监测。请求已排空，退出时有工作进程超时，最终记录完成清理。与官方 vLLM 0.30 的[测量窗口和用卡](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/r11-comparison-coverage-20261230/README.md#L3-L13)不同，不能相除得到优化收益。

</details>

**组件计时全胜，服务吞吐也会升吗？** [R11 的 9B GDN 实验](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/r11-isolated-1226/README.md#L74-L79)保持块宽不变，沿 V 轴拆分并行程序。双 910B2、BF16、TP2、MTP2、CANN 9.1.0 下，[80 和 96 行](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/r11-isolated-1226/operator32.json#L2-L43)两档在每张卡的 40 对组件计时中都快于原版，108 行两卡均为 0/40。

这一组用 R11 2026.11.26.11，9B 用 mixed3072 底包与封存调度源。[这次组件测试](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/r11-isolated-1226/matrix.md#L46-L53)用 162 槽 FP32 状态池，12 组输入排列，比较八个输出和完整状态池。每卡每档逐位一致、至少胜 32 对且节省中位数相对原耗时中位数超过 3% 才能进入整机试验。

整机对照只放行 80 和 96 行，其余走原版。并发 24，[每批排空后再发下一批](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/r11-isolated-1226/matrix.md#L92-L101)，五批共 120 请求，各生成 768 token。按总输出除以五批时长之和，[正序](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/r11-isolated-1226/wider1.json)和[反序](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/r11-isolated-1226/wider2.json)吞吐分别下降 3.12% 和 3.06%，两轮均在两卡观测到 80 行图回放。计时包含候选的图观测开销，等长输出也有文本差异。[并发矩阵](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/r11-isolated-1226/matrix.md#L46-L60)还区分满载和排空命中。

对照 C32 时，五批共 160 请求，各生成 768 token。两档都看正反序，不能用一次测量决定是否启用。

每格先预热一批，正式请求忽略提前结束。[正序数据](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/r11-isolated-1226/wider1.json#L146-L206)和[反序数据](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/r11-isolated-1226/wider2.json#L146-L206)均以 A 为原版，B 为候选。每行只在轮内按 `总输出 token / 五批墙钟之和` 算吞吐，排除批间空档。图回放计数是候选每批内部首末观测差的合计，给出下界。表中两数按两张卡分别列出。

| 并发与次序 | A → B 秒 | 吞吐变化，B 获胜批次 | B 可核实的图回放 |
|---|---|---|---|
| C24，AB | 71.363 → 73.659 | −3.12%，0/5 | 80 行 1326 / 1354 |
| C24，BA | 68.461 → 70.624 | −3.06%，0/5 | 80 行 1261 / 1261 |
| C32，AB | 78.284 → 75.745 | +3.35%，4/5 | 96 行 1300 / 1300，80 行 37 / 39 |
| C32，BA | 77.057 → 76.698 | +0.47%，3/5 | 96 行 1332 / 1333，80 行 12 / 12 |

**能排除什么？** C24 两轮各多花约 2.30、2.16 秒，两卡均有 80 行图的观测，不能用“目标图从未回放”解释。没有全量分母，仍算不出候选覆盖率。C32 的第一轮过了速度线，反序重测没有。改变并发也换了图宽和批内邻居，两组差值不能当作 96 行相对 80 行的核收益。

**单个组件快了 4.35%，够过整机门槛吗？** 以 C24 正序为例。吞吐要提高 3%，相同输出量就要把五批总时长压到 `71.363 / 1.03 ≈ 69.28` 秒，实测还差约 4.38 秒。假设每次调用都能像第一张卡的 80 行组件一样省 4.35%，其余耗时不变且串行，组件在原墙钟中的占比至少要到 `(1−1/1.03) / 0.0435 ≈ 67%`。这只是检查收益量级的假设，实际占比要从关键路径算，两卡节省不能直接相加。

**下一轮如何定位？** 公开[实验条件](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/r11-isolated-1226/matrix.md#L92-L102)中仅候选有图观测器。先保持原核，独立进程做无观测与同等观测的 A/A。再让原核和候选携带相同观测，固定请求内容、次序、图档与预热，交换启动顺序。按满载、排空分段对齐两卡的图号、步长、GDN 子链、下一次通信等待和草稿接受长度。若子链变短但末卡到达时间不变，查重叠和慢 rank。若每步时延近似但步数增加，先查接受长度与批次变化。最后去掉观测、重测服务。原记录不能单独归因给观测器或 kernel。

C24 两轮的 TPOT P95 分别上升 0.82%、3.38%，TTFT P95 却一升一降。每轮各 92,160 个输出 token，120 个请求中分别有 105、97 个文本不同，不能当作逐题判错数。C32 各 122,880 个输出 token。

<details>
<summary>CPU 复算 · Python 3.11 标准库，核对四个 JSON 的计时和整机筛选结果</summary>

从[负载仓 `7aa7cdd`](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/tree/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278) 根目录运行以下 Python 3.11 标准库示例。只用[脱敏时钟](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/r11-35b-synthetic-c8-20261230/timings.json)、[组件汇总](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/r11-isolated-1226/operator32.json)和上述两个 `wider*.json`。打印第一组完成数、吞吐和 TPOT P95，第二组检查组件准入条件、五批等量输出和尾延迟，再打印分卡回放、吞吐变化、胜出批数和文本差异数。组件汇总无法重算每对原始时钟。第一组还可运行 [`python reports/r11-35b-synthetic-c8-20261230/recompute.py`](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/r11-35b-synthetic-c8-20261230/recompute.py#L238-L260)，它需要同提交历史汇总和网站数据，并会[逐字节校验](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/r11-35b-synthetic-c8-20261230/recompute.py#L322-L332)。

```python
import json, math
from pathlib import Path

root = Path("reports")
phases = json.loads((root / "r11-35b-synthetic-c8-20261230/timings.json").read_text())["phases"]
for key in ("4096-formal", "16384-formal"):
    p = phases[key]
    rows = p["requests"]  # 通道、提交、首增量、结束、输出数
    assert all(0 <= t < 300 and t < f <= e <= p["duration_seconds"] and n == 256
               for _, t, f, e, n in rows)
    tpot = sorted(1000 * (e - f) / (n - 1) for _, _, f, e, n in rows)
    rate = sum(r[-1] for r in rows) / p["duration_seconds"]
    print(key, len(rows), round(rate, 2), round(tpot[math.ceil(.95 * len(rows)) - 1], 2))

trial = root / "r11-isolated-1226"
for rows, ranks in json.loads((trial / "operator32.json").read_text()).items():
    assert len(ranks) == 2
    for r in ranks:
        assert r["passed"] == (r["exact"] and r["wins"] >= 32 and r["saving_pct"] > 3)
    print(rows, [(r["wins"], round(r["saving_pct"], 2)) for r in ranks])

for filename in ("wider1.json", "wider2.json"):
    run = json.loads((trial / filename).read_text())
    arms = run["arms"]
    for c in (24, 32):
        a, b = (arms[k][f"decode{c}"] for k in ("A", "B"))
        assert a["tokens"] == b["tokens"] == 5 * c * 768
        assert a["prompt_tokens"] == b["prompt_tokens"] and a["n"] == b["n"] == 5 * c
        for d in (a, b):
            assert len(d["wave_rates"]) == 5
            assert math.isclose(d["rate"], d["tokens"] / d["seconds"])
        wins = sum(y > x for x, y in zip(a["wave_rates"], b["wave_rates"], strict=True))
        gain = 100 * (a["seconds"] / b["seconds"] - 1)
        tails = all(b[k] <= 1.05 * a[k] for k in ("ttft_p95", "tpot_p95"))
        passed = gain > 3 and wins >= 4 and tails
        assert wins == b["wins"] and math.isclose(gain, b["rate_pct"])
        assert passed == b["speed_screen"] and len(b["observed_replays"]) == 2
        print(run["order"], c, f"{gain:+.2f}%", wins, passed, b["different_text"],
              b["observed_replays"])
        if c == 24:
            print("达到 +3% 还需省的秒数", round(b["seconds"] - a["seconds"] / 1.03, 2))
            for k in ("ttft_p95", "tpot_p95"):
                print(k, f'{100 * (b[k] / a[k] - 1):+.2f}%')

```

</details>

两轮轮换了输入，场景顺序也反转。[原筛查线](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/r11-isolated-1226/matrix.md#L92-L101)要求每轮提速超过 3%、至少四批胜出且 TTFT 和 TPOT 的 P95 均不超过对照 105%，C24 和 C32 都没有连续两轮通过。同批矩阵还记录了关闭信号之后的退出码 130 和 `EngineDeadError`，进程组最终退出。另做自然结束和逐题核验，保留[曾误取思考阶段答案的判分更正](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/r11-isolated-1226/README.md#L14-L38)。四轮重复 200 题仍只有 200 道独立题。

<details>
<summary>逐层对拍 · 回放后同步导致服务停滞，如何改成影子验证</summary>

**怎样验证 kernel agent 选出的快核？** 用搜索时未见的图宽、填充边界和批内邻居回放。分满载与排空两段，分别用候选实际执行次数除以目标层调用次数，回退计入整步时间。将执行前的状态复制给候选，与原版逐层比较输出、整池写回和下步回读。R11 的[48 行逐层对拍](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/r11-isolated-1226/README.md#L52-L60)仅覆盖该宽度和所测输入，未验证其他图宽。

[原探针](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/r11-isolated-1226/README.md#L52-L60)首次在每次回放后立刻同步读数，服务停滞且 SSE 不完整，该轮作废。改到下一次回放前的同步点后，16 个请求、输出上限 384、双卡各两个图实例、各 48 次可核验重放、24 个 GDN 层，共 4608 次 BF16 输出与 FP32 整池比较未见位差异。模型继续使用原版输出，影子运行不计入速度或精度。

</details>

对照[清零、准备与融合](industry.md#少做一次准备还是换了一个算子)、[SAGE 流水线剖析](https://workbench.sage.org.ai/#/topics/pipeline-reordering)与 [RSI 前沿](../../frontiers/papers/evolution.md#autonomous-inference-optimization--rsi)。

## 从服务热点拆到单核

从最慢且可复现的一步导出**本 rank 的参数**。至少要有物理形状与有效行、dtype、stride、转置、权重打包、尺度布局、输出是否预分配、激活和偏置位置。先让单核吃到相同输入，再把压缩、搬运、反排和跨流等待逐段放回来。端到端只换该层实现，验证关键路径是否真的缩短。

### 910B2 · 从 CANN 调用到 Ascend C 分块

**8 行图的两条路径在 torch_npu 哪里分开？** 以 [PyPI `torch-npu 2.10.0.post7`](https://pypi.org/project/torch-npu/2.10.0.post7/#files) 的 CPython 3.11、manylinux_2_28_aarch64 包为例。该包 `torch_npu/version.py` 给出 [构建提交 `3363ea5`](https://github.com/Ascend/pytorch/tree/3363ea59d49f3e08cfd8d4a1f532b756ccda0682)。在这个提交的 [`third_party`](https://github.com/Ascend/pytorch/tree/3363ea59d49f3e08cfd8d4a1f532b756ccda0682/third_party) 树查 [op-plugin 子模块](https://github.com/Ascend/pytorch/blob/3363ea59d49f3e08cfd8d4a1f532b756ccda0682/.gitmodules#L1-L3)，锁定 [`79a4271`](https://github.com/Ascend/op-plugin/tree/79a42714ebf7662b5a3f7361f2b86ebb3dc4a1e3)。下面是该源码组合的分支推演。

| 固定版、普通 BF16 decode | 从 Python 向下核对 | 容易混淆的地方 |
|---|---|---|
| B 组 [PA 执行](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/attention_v1.py#L1140-L1159) | 捕图进 `full_graph_pa`，登记 [`_npu_paged_attention`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/attention_v1.py#L823-L858)。普通执行直接调它。A2 [worker 注册 ATB](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/worker.py#L194-L201)，接口指向 [`torch.ops.atb`](https://github.com/Ascend/op-plugin/blob/79a42714ebf7662b5a3f7361f2b86ebb3dc4a1e3/op_plugin/python/atb/_atb_ops.py#L119-L123) → [C++ 实现](https://github.com/Ascend/op-plugin/blob/79a42714ebf7662b5a3f7361f2b86ebb3dc4a1e3/op_plugin/ops/atb/PagedAttentionAtb.cpp#L103-L116) | [`PagedAttentionOperation`](https://github.com/Ascend/op-plugin/blob/79a42714ebf7662b5a3f7361f2b86ebb3dc4a1e3/op_plugin/ops/atb/PagedAttentionAtb.cpp#L43-L59) 传块表与 `context_lens`。有已定义的 workspace 时走 `RunAtbCmdWithWorkspace`，否则 `RunAtbCmd`。不要只搜 FIA 的 ACLNN 符号。 |
| A 组 FIA，无 sinks | [`full_graph_fia`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/attention_v1.py#L702-L747) 先取 workspace，登记 [`npu_fused_infer_attention_score.out`](https://github.com/Ascend/op-plugin/blob/79a42714ebf7662b5a3f7361f2b86ebb3dc4a1e3/op_plugin/config/op_plugin_functions.yaml#L6223-L6225)。看 [`out_symint`](https://github.com/Ascend/op-plugin/blob/79a42714ebf7662b5a3f7361f2b86ebb3dc4a1e3/op_plugin/ops/opapi/FusedInferAttentionScoreKernelNpuOpApi.cpp#L497-L527) 的设备、workspace 和 [CANN 版本条件](https://github.com/Ascend/op-plugin/blob/79a42714ebf7662b5a3f7361f2b86ebb3dc4a1e3/op_plugin/utils/OpUtils.cpp#L460-L466) | 非 950、[版本查询](https://github.com/Ascend/pytorch/blob/3363ea59d49f3e08cfd8d4a1f532b756ccda0682/torch_npu/csrc/core/npu/GetCANNInfo.cpp#L553-L564)确认 CANN ≥ 8.1.RC1 时，带 workspace 的分支更新 `aclnnFusedInferAttentionScoreV3`，不带则普通调用 V3。阈值未过另查 V2 和参数限制。[最大 workspace 查询](https://github.com/Ascend/op-plugin/blob/79a42714ebf7662b5a3f7361f2b86ebb3dc4a1e3/op_plugin/ops/opapi/FusedInferAttentionScoreKernelNpuOpApi.cpp#L608-L623)要从执行计数剔除。 |
| 另查有 sinks 的捕图 | [改走 `full_graph_fia_v2`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/attention_v1.py#L925-L933)，登记 [`npu_fused_infer_attention_score_v2.out`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/attention_v1.py#L797-L817) | [这个接口](https://github.com/Ascend/op-plugin/blob/79a42714ebf7662b5a3f7361f2b86ebb3dc4a1e3/op_plugin/ops/opapi/FusedInferAttentionScoreV2KernelNpuOpApi.cpp#L547-L574)非 950 走 V4、950 走 V5。普通 [`.out` 的 950 分支](https://github.com/Ascend/op-plugin/blob/79a42714ebf7662b5a3f7361f2b86ebb3dc4a1e3/op_plugin/ops/opapi/FusedInferAttentionScoreKernelNpuOpApi.cpp#L531-L544)也走 V5。单看数字后缀会找错接口。 |

<details>
<summary>不用 NPU 查固定包版本与子模块 · 文件摘要、构建树、动态库和 ABI 对照</summary>

令 `WHEEL` 为下载的 `torch_npu-2.10.0.post7-cp311-cp311-manylinux_2_28_aarch64.whl` 路径，`TORCH_NPU_SRC` 为包含上述提交的 Ascend/pytorch 本地仓。无需安装或加载 wheel。

```bash
sha256sum "$WHEEL"
python -m zipfile -l "$WHEEL" | grep -E 'version.py|libtorch_npu.so|libop_plugin_atb.so'
python -c 'import sys,zipfile; print(zipfile.ZipFile(sys.argv[1]).read("torch_npu/version.py").decode())' "$WHEEL"
git -C "$TORCH_NPU_SRC" ls-tree 3363ea59d49f3e08cfd8d4a1f532b756ccda0682 third_party/op-plugin
```

此文件的 SHA256 为 `2e007ed9d0893ff823bf29559c12c45892b06024ff93a894516a72d5fec29e6d`。用不同架构、Python 或站点重打包版本时重新查。PA 注册失败先看 [`libop_plugin_atb.so` 加载和 NNAL 报错](https://github.com/Ascend/op-plugin/blob/79a42714ebf7662b5a3f7361f2b86ebb3dc4a1e3/op_plugin/python/atb/_atb_ops.py#L63-L89)。另核对 [TorchNPU V2 bridge](https://github.com/Ascend/op-plugin/blob/c5853e35fec78b5046d59a80f85da900be7d676c/op_plugin/ops/opapi/FusedInferAttentionScoreV2KernelNpuOpApi.cpp#L458-L470) 与 [CANN 9.1 V4](https://www.hiascend.com/document/detail/en/CANNCommunityEdition/910/API/aolapi/context/ops-transformer/aclnnFusedInferAttentionScoreV4.md) / [V5](https://www.hiascend.com/document/detail/en/CANNCommunityEdition/910/API/aolapi/context/ops-transformer/aclnnFusedInferAttentionScoreV5.md) 的版本和 ABI。

上面的独立 V2 bridge 也按非 950 与 950 区分 V4/V5。固定版示例的 `npu_fused_infer_attention_score.out` 不能单靠名字对应到这段 V2 代码。

</details>

对照[从 torch_npu 追到已安装的 CANN 二进制](../attention-fusion-map.md#ascend-from-torchnpu-name-to-the-installed-cann-binary)，将 wheel、动态库与算子包版本、运行时符号和设备任务配对。只有同名 Python 接口时，把底层实现记为未知。

#### 一块 MatMul 怎样做双缓冲

以下用独立 CATLASS 样例练习算块与同步。前面的 attention 与线性层没有因此被证明使用这个模板。

另在 A2/A3 按 [CATLASS 基础 MatMul 样例](https://gitcode.com/cann/catlass/blob/8be1211c848e59f1d0c6c308052472b09684ea85/examples/00_basic_matmul/README.md) 的环境编译。末参 0 换成分配到的设备号。先检查 `Compare success.`，再采集单核。

```bash
bash scripts/build.sh 00_basic_matmul
(cd output/bin && ./00_basic_matmul 256 512 1024 0)
```

按[构造与调度](https://gitcode.com/cann/catlass/blob/8be1211c848e59f1d0c6c308052472b09684ea85/examples/00_basic_matmul/basic_matmul.cpp#L61-L130)画出搬运。FP16 行主序 `A[M,K] × B[K,N] → C[M,N]`，`MmadAtlasA2Pingpong<true>`，L1 分块 `128×256×256`，L0 分块 `128×256×64`。输出平面有 2×2 块，每块沿 K 搬 4 个窗口，每个窗口再分 4 段参与乘累加。这些段在核内执行。总共只有四个输出块，不能用这个小例判断多核吞吐。

**`<true>` 控制什么？** 看 [dispatch policy](https://gitcode.com/cann/catlass/blob/8be1211c848e59f1d0c6c308052472b09684ea85/include/catlass/gemm/dispatch_policy.hpp#L37-L42)和 [BlockMmad 特化](https://gitcode.com/cann/catlass/blob/8be1211c848e59f1d0c6c308052472b09684ea85/include/catlass/gemm/block/block_mmad_pingpong.hpp#L45-L54)。布尔参数启用 `ENABLE_UNIT_FLAG`，两级输入缓冲各有两份由 `STAGES=2` 决定。改成 `false` 仍有双缓冲，改变的是矩阵乘与写回的同步。

| 每核的空间 | 按 [静态检查](https://gitcode.com/cann/catlass/blob/8be1211c848e59f1d0c6c308052472b09684ea85/include/catlass/gemm/block/block_mmad_pingpong.hpp#L103-L136) 复算 | [AtlasA2 模板上限](https://gitcode.com/cann/catlass/blob/8be1211c848e59f1d0c6c308052472b09684ea85/include/catlass/arch/arch.hpp#L16-L26) |
|---|---|---|
| L1 的 A、B | `(128×256 + 256×256)×2 B×2` = 384 KiB | 512 KiB |
| L0A、L0B | `128×64×2 B×2` = 32 KiB，`64×256×2 B×2` = 64 KiB | 各 64 KiB |
| L0C | [FP32 累加](https://gitcode.com/cann/catlass/blob/8be1211c848e59f1d0c6c308052472b09684ea85/include/catlass/gemm/helper.hpp#L94-L97)，`128×256×4 B` = 128 KiB | 128 KiB |

**沿一个输出块找等待。** [预取下一窗](https://gitcode.com/cann/catlass/blob/8be1211c848e59f1d0c6c308052472b09684ea85/include/catlass/gemm/block/block_mmad_pingpong.hpp#L221-L252)时，MTE2 等 MTE1 释放另一份 L1 缓冲，搬完才通知可读。MTE1 等矩阵单元归还 L0 输入缓冲，再[读当前窗，末段取完后释放 L1](https://gitcode.com/cann/catlass/blob/8be1211c848e59f1d0c6c308052472b09684ea85/include/catlass/gemm/block/block_mmad_pingpong.hpp#L272-L314)。看[累加和写回](https://gitcode.com/cann/catlass/blob/8be1211c848e59f1d0c6c308052472b09684ea85/include/catlass/gemm/block/block_mmad_pingpong.hpp#L320-L360)，首段初始化 L0C，随后累加，启用 unit flag 时末段标为 `0b11`。只有生产与消费确实重叠才可能隐藏搬运时间。

**先做一个失败预测。** 同样的输入精度、M/N 分块和级数，只把 L0 的 K 从 64 加到 128，L0B 就要 128 KiB，超过上限，应在静态检查处失败。合法实验保持 K/N 轴按 512 字节对齐，固定分块，扩到足够铺满多轮计算核的 M 后，只改 `GemmIdentityBlockSwizzle<3,0>` 的合法遍历方向。在相同 M 下比较输出、GM 到 L1 的读量、L2 命中、搬运与 Cube 重叠和尾部空闲。没有对应计数器时只报时延与待验证假设。

把 tile 的收益放回[双门合并的 1、8、32 行](#双门合并遇到非连续输出)看。即使第一个矩阵乘更快，后续两个消费者可能各要一份紧凑输出。

### CUDA · 谁选中了这次 FP8 线性层

回到 vLLM v0.32.0，在支持块量化的同一份 FP8 权重上，保持 TP、输入和图档，分别给服务追加 [`--linear-backend auto`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/engine/arg_utils.py#L1808-L1810)、`deep_gemm`、`cutlass` 或 `triton`（替换参数值）。先查[逐量化方案覆盖](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/config/kernel.py#L350-L385)，再查[候选顺序](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/model_executor/kernels/linear/__init__.py#L479-L490)。FlashInfer 的动态 DeepGEMM 实现排在直接调用的 DeepGEMM 前面。没有指定后端实现的层型可自动选，过滤后[逐个检查](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/model_executor/kernels/linear/__init__.py#L689-L723)仍无可用实现则抛错。记录实际类名、被拒原因和最终 GPU kernel。

对直接的 [DeepGEMM 分支](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/model_executor/kernels/linear/scaled_mm/deep_gemm.py#L47-L82)检查 Hopper/Blackwell、模型限制、BF16 输出、动态 1×128 激活尺度，以及[本地权重](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/utils/deep_gemm.py#L1021-L1040)的 N 是 64 的倍数、K 是 128 的倍数。另造一个 K 不对齐的用例，记录跳过、换核或报错发生在哪层。

<details>
<summary>运行 FP8 对拍、DeepGEMM 基准与 Triton 调度实验 · 确认实际扫描的 M</summary>

```bash
python -m pytest -q tests/kernels/quantization/test_block_fp8.py -k deep_gemm_matmul
python benchmarks/kernels/deepgemm/benchmark_fp8_block_dense_gemm.py
```

- [数值测试](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/tests/kernels/quantization/test_block_fp8.py#L275-L323)用同一份 FP8 值和尺度算参考，要求 `mean(abs(out-ref))/mean(abs(ref)) < 0.001`。检查 pytest 的跳过原因。[微基准](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/benchmarks/kernels/deepgemm/benchmark_fp8_block_dense_gemm.py#L22-L97)另用量化前 BF16 乘积做 `calc_diff`，这还包含量化损失。
- [第二次赋值才是实际形状](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/benchmarks/kernels/deepgemm/benchmark_fp8_block_dense_gemm.py#L238-L283)。固定 `N=4096,K=7168` 会跑 `M=64,128,4096`，第一张表里的 M=8 没有执行。权重按 128×128 分块，三臂都把量化放在计时外。激活尺度布局不同，DeepGEMM 还预分配 C。[默认预热 100、计时 10000 次](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/benchmarks/kernels/deepgemm/benchmark_fp8_block_dense_gemm.py#L121-L152)，计时循环两端同步，表中 GB/s 用 `(MK+KN+2MN)/秒/10⁹`，没算尺度、缓存复用和重读。另测含量化和输出分配的一轮。
- 按 [Nsight Systems 的服务采集方式](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/docs/contributing/profiling.md#L227-L269)启用图节点追踪，取一个迭代定位 CPU 发射间隙、流等待和最长 GPU 任务。再用 Nsight Compute 单独采这个核的 DRAM 字节、L2 命中、寄存器和活跃 warp。收集计数器时的耗时不并入服务基线。

**怎样把调度顺序单独拿出来测？** 在 Triton 仓跑 [`python python/tutorials/03-matrix-multiplication.py`](https://github.com/triton-lang/triton/blob/8a02dd2bb279e456e8e9e451ce34f8ec9ea0cef0/python/tutorials/03-matrix-multiplication.py#L339-L379)。[自动调优键](https://github.com/triton-lang/triton/blob/8a02dd2bb279e456e8e9e451ce34f8ec9ea0cef0/python/tutorials/03-matrix-multiplication.py#L228-L269)是 M/N/K。另在本地实验副本中把候选限制为同一组块尺寸、warp 数和流水级数，仅切换 `GROUP_SIZE_M`。让 M、N 都跨多块，看同时处理一组行块是否减少 B 的重复读取。再加 M/N/K 均有尾块的输入，按[K 补零与输出掩码](https://github.com/triton-lang/triton/blob/8a02dd2bb279e456e8e9e451ce34f8ec9ea0cef0/python/tutorials/03-matrix-multiplication.py#L302-L325)核对最后一行和最后一列，FP16 例按 `atol=1e-2, rtol=0` 与 PyTorch 比。

</details>

<details>
<summary>SM90a 的 CUTLASS profiler 构建与验证参数</summary>

若要独立筛 FP16 的 CUDA tile，按 [NVIDIA CUTLASS 构建说明](https://github.com/NVIDIA/cutlass/blob/c01754ffdfe8dfb16b5e26b73ffea8028f687a55/media/docs/cpp/profiler.md#L1-L21)选实际架构。以下以 SM90a 为例，确认[编译进了所需实例](https://github.com/NVIDIA/cutlass/blob/c01754ffdfe8dfb16b5e26b73ffea8028f687a55/media/docs/cpp/profiler.md#L36-L51)，再按[验证选项](https://github.com/NVIDIA/cutlass/blob/c01754ffdfe8dfb16b5e26b73ffea8028f687a55/media/docs/cpp/profiler.md#L255-L277)限制布局。只比较累加类型、输出类型、布局和 epilogue 相同且验证通过的实例。零匹配先查编译过滤器和对齐限制。FP16 和块量化 FP8 各自对照。

```bash
cmake -S . -B build -DCUTLASS_NVCC_ARCHS=90a
cmake --build build --target cutlass_profiler
build/tools/profiler/cutlass_profiler --operation=Gemm --m=128 --n=4096 --k=7168 \
  --A=f16:row --B=f16:column --beta=0 --warmup-iterations=10 \
  --profiling-iterations=50 --verification-enabled=true
```

</details>

#### FP8 attention 在掩码边界丢精度

[NVIDIA 12 月 30 日的修复](https://github.com/NVIDIA/cutlass/commit/c01754ffdfe8dfb16b5e26b73ffea8028f687a55)针对 B300（SM103）上示例 77 的前向 FMHA。TMEM 硬件归约看到的是掩码前的分数。若未来位置恰有大值，取错最大值会把合法位置的指数项压得很小，转 FP8 时可能归零。旧条件看首列加 12，覆盖完整 128 列时最末列却是首列加 127。[修复后](https://github.com/NVIDIA/cutlass/blob/c01754ffdfe8dfb16b5e26b73ffea8028f687a55/examples/77_blackwell_fmha/collective/sm100_fmha_fwd_mainloop_tma_warpspecialized.hpp#L578-L601)检查线程实际加载的末列，在需要掩码时，末列必须既不晚于 q 又小于有效 K，否则用寄存器归约。

<details>
<summary>用修复前后两个提交测试 511 与 512 列，保留参考校验和非有限值</summary>

分别在父提交 `cec0533` 与修复提交 `c01754f` 的独立源码目录，按[构建条件](https://github.com/NVIDIA/cutlass/blob/c01754ffdfe8dfb16b5e26b73ffea8028f687a55/examples/77_blackwell_fmha/CMakeLists.txt#L116-L130)选支持 103a 的 CUDA 和主机编译器。以下是边界探针，作者仅明确报告了 FP8、头维 64、causal 验证失败。

```bash
cmake -S . -B build-103 -DCUTLASS_NVCC_ARCHS=103a
cmake --build build-103 --target 77_blackwell_fmha_fp8
build-103/examples/77_blackwell_fmha/77_blackwell_fmha_fp8 \
  --b=1 --h=4 --h_k=4 --d=64 --q=512 --k=512 --mask=causal --verify --iterations=1
```

另取 `--mask=residual`，在此模式下单独将 K 从 512 改为 511，检查尾列。保存[参考校验](https://github.com/NVIDIA/cutlass/blob/c01754ffdfe8dfb16b5e26b73ffea8028f687a55/examples/77_blackwell_fmha/77_blackwell_fmha.cu#L883-L917)的 `[OK]`、`[FAIL]` 与输出偏差，`[--]` 未验证，[不支持的设备和工具链](https://github.com/NVIDIA/cutlass/blob/c01754ffdfe8dfb16b5e26b73ffea8028f687a55/examples/77_blackwell_fmha/77_blackwell_fmha.cu#L1039-L1050)甚至可能返回 0。还要确认编译进了硬件统计分支。这个修复不能证明某个 vLLM attention backend 已经调用该样例。

</details>

### DeepInfer 的专家边界和 DeepGEMM 的布局

[DeepSeek 公开的 V4 MLP](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/deepinfer/model_executor/models/v4_modules/mlp.py#L571-L616)在 `use_mega_moe` 为真时提前进入另一条实现。普通路径先路由和分发，等待接收缓冲，传入 `handle.psum_num_recv_tokens_per_expert`，在[两次分组乘之间](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/deepinfer/model_executor/models/v4_modules/mlp.py#L408-L461)做 SwiGLU 和类型转换，最后归并共享专家与路由专家。[分组接口](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/deepinfer/model_executor/models/v4_modules/mlp.py#L115-L143)区分 BF16 和 FP8 激活配低精度权重，均开启 `use_psum_layout`。这里传累计边界。前面的稀疏二元组不能直接当作累计表。还有一个容易误读的计时点，`routed_experts` 只在非 prompt 的第 1 号层打开，再按 MoE 层数缩放。要估整步时间需实际逐层采集。

<details>
<summary>DeepGEMM 的分组布局和 DeepInfer 的别名条件 · M=1 累加还是 bias</summary>

在 [DeepGEMM 的 CUDA 条件](https://github.com/deepseek-ai/DeepGEMM/blob/09e7d8e7edfb12b84042526bff814844b2c1dbbf/README.md#L31-L38)下（SM90/SM100、CUDA ≥12.9、CUTLASS ≥4.0、C++20），用 `python -m pytest -q tests/test_bf16.py -k test_m_grouped_gemm_contiguous` 对照[连续分组用例](https://github.com/deepseek-ai/DeepGEMM/blob/09e7d8e7edfb12b84042526bff814844b2c1dbbf/tests/test_bf16.py#L103-L138)。记录分组数、实际行、填充行、对齐、权重主序、是否用累计表。先按 `valid_mask` 比 `calc_diff < 1e-5`，要求清零时另验填充。再固定有效行总量，比较均匀、偏斜与空组，核对两次乘及逆排列后的结果。该测试只隔离了 BF16 分组乘，不含 DeepInfer 通信和线上调度。

**M=1 时，看形状能分清累加和偏置吗？** [DeepInfer BF16 线性层](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/deepinfer/model_executor/layers/linear.py#L109-L132)有 `out_acc` 时让 C 指向输出，若还有 bias，乘后再加。没有累加时，bias 可作为独立 `[1,N]` 传入。对照 [DeepGEMM-Ascend 普通 GEMM](https://github.com/deepseek-ai/DeepGEMM-Ascend/blob/fd5d22d85e17d6b47bab5587a53cde4a7c3c7cf7/csrc/apis/gemm.hpp#L99-L123)，非空实张量比较 C、D 的首地址。即使共用底层存储，偏移不同仍可能走 bias 分支。取已知非零初值，分别测 C=D 和独立 C，与 `A@B.T+D_old`、`A@B.T+bias` 对拍。再把 M 改成 2，检查独立 `[2,N]` 的 C 会被拒绝。记录是否多发一次加法核。这是对两份公开接口的核查，不能据此推断生产部署。

</details>

### 950 · 把选块、编译与缓存命中拆开

[DeepGEMM-Ascend 的构建条件](https://github.com/deepseek-ai/DeepGEMM-Ascend/blob/fd5d22d85e17d6b47bab5587a53cde4a7c3c7cf7/README.md#L22-L47)列出 950、CANN 9.3.0 的 `bisheng`、`ld.lld`、`aclnnGemmSyrk` 头与库、torch_npu 和 TileLang。其[性能表](https://github.com/deepseek-ai/DeepGEMM-Ascend/blob/fd5d22d85e17d6b47bab5587a53cde4a7c3c7cf7/README.md#L102-L105)另标 950DT、CANN 9.20、冷 L2。不要把性能表当作本地 9.3.0 的基线，910B2 也不在这份验证范围内。

<details>
<summary>DeepGEMM-Ascend 与 DeepJIT · 冷暖进程、未对齐 K、跨步输入与缓存目录</summary>

```bash
export DG_JIT_CACHE_DIR="$(mktemp -d)"
DG_JIT_DEBUG=1 python tests/test_bf16_gemm.py normal --skip-prof
DG_JIT_DEBUG=1 python tests/test_bf16_gemm.py normal --skip-prof
python tests/test_bf16_gemm.py unaligned-k --skip-prof
python tests/test_bf16_gemm.py strided --skip-prof
python tests/test_bf16_gemm.py normal
```

- [选择测试](https://github.com/deepseek-ai/DeepGEMM-Ascend/blob/fd5d22d85e17d6b47bab5587a53cde4a7c3c7cf7/tests/test_bf16_gemm.py#L37-L55)时先跑正确性。前两行 Python 命令跨进程共用新目录。逐形状核对编译命令、加载时间、选择的 block，再对不对齐 K 和不同 stride 各做一次独立检查。末行包含性能测试，调试变量保持关闭。估算[计算轮数](https://github.com/deepseek-ai/DeepGEMM-Ascend/blob/fd5d22d85e17d6b47bab5587a53cde4a7c3c7cf7/csrc/jit_kernels/heuristics.hpp#L220-L240)时把 M、N 各自向上取整到块，乘批数再除以核心数向上取整。[搬运估算](https://github.com/deepseek-ai/DeepGEMM-Ascend/blob/fd5d22d85e17d6b47bab5587a53cde4a7c3c7cf7/csrc/jit_kernels/heuristics.hpp#L291-L318)还看外层步幅、L2 扇区和尺度。用固定输入只改行间距，分辨选块发生变化和同一块读量增加。
- [初始化代码](https://github.com/deepseek-ai/DeepGEMM-Ascend/blob/fd5d22d85e17d6b47bab5587a53cde4a7c3c7cf7/csrc/jit/jit.hpp#L80-L95)以 `DG` 创建 DeepJIT 运行时。[变量](https://github.com/deepseek-ai/DeepGEMM-Ascend/blob/fd5d22d85e17d6b47bab5587a53cde4a7c3c7cf7/README.md#L87-L97)在首次创建时读取，缺省回查 `DJ_JIT_*`。多目录按顺序找，未命中写入首目录。另在 DeepJIT 仓按设备分别跑 [`python tests/test_ascend.py`](https://github.com/deepseek-ai/DeepJIT/blob/da3996ba528cfb51d435229ba020d3d74aac65e9/tests/test_ascend.py#L350-L381) 或 [`python tests/test_cuda.py`](https://github.com/deepseek-ai/DeepJIT/blob/da3996ba528cfb51d435229ba020d3d74aac65e9/tests/test_cuda.py#L367-L387)。记录首次编译、同进程再次调用、换进程复用目录以及独立空目录四种耗时，再单列图回放。冷 L2、编译缓存未命中和图未捕获是三件事。
- 用 [DeepJIT CUDA 的缓存定义](https://github.com/deepseek-ai/DeepJIT/blob/da3996ba528cfb51d435229ba020d3d74aac65e9/README.md#L294-L327)检查 `cache_v2/<tag>/<digest_prefix>/<digest>/`。签名、NVCC 版本（剔除构建日期行）、有效编译选项、后处理钩子与受追踪源码树都参与摘要。固定 tag 只改受追踪的头文件应检查新产物。只改 `extra_meta` 或开启 `dump_sass` 不会改变摘要，旧缓存命中不会补生成 SASS。保留原目录，改用新目录重新编译取证。CUDA 产物名称与摘要规则不要直接套到 Bisheng。

</details>

#### 用 Split-K 单测验证 TileLang 后端

要把 TileLang 工具链和服务适配分开，在 950 隔离环境按 [TileLang 的 Ascend 指南](https://github.com/tile-ai/tilelang/blob/c5ea2e29ae914ce8b21c9dc05b9a401ebaf646f5/tilelang/ascend/README.md#L12-L39)核对 CANN、Bisheng、PyTorch 与 torch_npu，另取该仓 `c5ea2e2`。按[样例入口](https://github.com/tile-ai/tilelang/blob/c5ea2e29ae914ce8b21c9dc05b9a401ebaf646f5/examples/ascend/README.md#L30-L42)先做数值对照。

<details>
<summary>Split-K · 普通与确定性归并、正确性与计时使用的不同 K</summary>

```bash
export TILELANG_CACHE_DIR="$(mktemp -d)"
python examples/ascend/example_gemm_splitk.py --no-bench
python examples/ascend/example_gemm_splitk.py --deterministic --no-bench
```

- [切块条件](https://github.com/tile-ai/tilelang/blob/c5ea2e29ae914ce8b21c9dc05b9a401ebaf646f5/examples/ascend/example_gemm_splitk.py#L15-L43)为 16 个 block，M/N/K 每块各 256。正确性输入 `M=N=512,K=4096,split_k=8`，两组各 8 个 block，输出共 4 块，每组管 2 块，每个分片累加 2 个 K 块。换 `split_k=3` 应在构图时拒绝。
- [原子累加](https://github.com/tile-ai/tilelang/blob/c5ea2e29ae914ce8b21c9dc05b9a401ebaf646f5/examples/ascend/example_gemm_splitk.py#L65-L100)先让 0 号分片覆盖写，屏障后其余分片原子加。确定模式仍启用原子加，但按分片顺序写，每轮全体同步。[参考与计时](https://github.com/tile-ai/tilelang/blob/c5ea2e29ae914ce8b21c9dc05b9a401ebaf646f5/examples/ascend/example_gemm_splitk.py#L105-L136)用 BF16 输入、FP32 输出，与 `x.float() @ w.float().T` 比较，`rtol=atol=1e-2`。确定模式还要同输入再算一次、零容差比较。
- 去掉 `--no-bench` 后，计时变为 **K=8192**，msprof 预热 30 次、测 50 次。先为这个形状补同输入对拍，再比较同步等待和耗时。换 CANN 后重启进程，检查[生成源码、工具链标记和 `.aibin`](https://github.com/tile-ai/tilelang/blob/c5ea2e29ae914ce8b21c9dc05b9a401ebaf646f5/tilelang/ascend/README.md#L53-L75)，区别缓存失效与内核变慢。

</details>

---

记录结论时给出**可重复的输入、真正命中的分支、失败边界和计时分母**。若只通过单核正确性，就停在这一级。服务结论还需要同版宿主、逐 rank 命中、同负载配对和输出核验。
