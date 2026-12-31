# 量化与压缩 · 组织与固定平台

[← 专题入口](../quantization-compression.md) · [工业实现](industry.md) · [研究问题与论文](papers/README.md)

[固定平台实验](#固定平台实验) · [组织资源](#组织资源--公开-mod) · [升级与跨平台](#上游与跨平台资料) · [同题对照](papers/README.md#同题对照)

双卡 910B2 的一轮历史对照里，同一批 200 题换成动态 INT8 KV，输出 token/s 提高 **2.18%**，整批完成却多用 **1.61 秒**。量化臂多生成了 2.42% 的 token。先[复算这个差异](#复算服务结果)，再用定长对照查乘法有没有变快，用逐题配对查答案有没有变差。 [版本、设备与记录方法](../README.md#固定实验平台)

| 你现在能做什么 | 从哪里开始 | 能验证什么 |
| --- | --- | --- |
| 只有 CPU | [分解专家误差](#分解专家误差) · [复算服务结果](#复算服务结果) | 对同一批原始记录换参考值或计时分母，分清数值损失和系统代价。 |
| 有 910B2 和同源权重 | [启动最小对照](#启动最小对照) · [定位误差](#在同一段文本上定位误差) · [追踪乘法](#追踪乘法) | 核对每层实际方法、转换位置和耗时，复核跳过层。 |
| 长上下文或混合架构 | [静态 INT8 KV](#静态-int8-kv) · [递推状态](#递推状态) · [状态回退](#状态回退) | 确认哪一种状态拥有最新值，哪些页真的被读取或展开。 |
| 已有服务结果 | [批次与热点](#按请求批次和算子查时间) · [容量与质量](#容量与质量复验) | 将排队、算子耗时、生成量、显存预算和计分样本逐项对齐。 |
| 换设备或引擎 | [版本选择](#版本选择) · [模型特例](#模型特例) · [CUDA 对照](#cuda-对照) | 重查校准、存储、乘法和输出四处的精度与布局。 |

下文的 **CPU 复核** 只覆盖公开测试、算术和历史数据复算。设备命令是复现起点，实机数字均归原报告。先跑通同版本的未压缩基线，再换制品或开关。若基线本身失败，保留失败位置，暂停算加速比。

## 固定版本源码

### 固定平台实验

[固定实验平台](../README.md#固定实验平台) · vLLM `v0.32.0` + vLLM-Ascend `v0.32.0rc1`

[Ascend 910B2 属于 A2](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/device/hardware.py#L25-L58)。[兼容矩阵](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/community/versioning_policy.md#L20-L26)与[Core 的 Python 要求](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/pyproject.toml#L23-L35)取交集，服务选 Python 3.11 或 3.12。配套 CANN 9.2.1、PyTorch 2.10.0、torch_npu 2.10.0.post7，另列 Triton Ascend 3.6.0.post2 和 Mooncake 0.3.14.rc1。启动前用 `python -m pip show vllm vllm-ascend torch torch-npu`、`npu-smi info` 和安装包清单核对每台机器，另存源码提交、未提交差异、驱动、CANN 算子包、模型和 tokenizer 修订。检查 `importlib.util.find_spec("vllm_ascend").origin`，防止本地源码覆盖 wheel。

#### 启动最小对照

用同一个 tokenizer 轮流启动 BF16 和同源 W8A8。先锁住每卡 4 GiB KV、TP1、eager、并发 1 和 4。每臂每档并发预期生成 64 × 128 个输出 token。依次保留四份材料，分别是服务日志、逐请求 JSON、同文本 logprobs 和另跑的短 trace。换任务或放宽显存留到最后。

<details>
<summary>准备与启动 · 两个终端共用路径，服务端一次运行一臂</summary>

**只改变权重和激活配方，先测一张卡。** 选同源、能同时满足两臂内存预算的稠密模型。可从[固定版 Llama 3 8B Instruct 示例](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/examples/quantization/llm-compressor/w8a8_int8_dynamic.py#L8-L25)起步。取得模型和数据使用权、准备好独立的 llmcompressor 导出环境后，在插件源码根运行 `python3 examples/quantization/llm-compressor/w8a8_int8_dynamic.py`。它用 UltraChat `train_sft` 前 512 条、shuffle seed 42、最长 2,048 token，[SmoothQuant 0.8 + GPTQ W8A8](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/examples/quantization/llm-compressor/w8a8_int8_dynamic.py#L52-L82) 跳过 `lm_head`，还会在 NPU 做生成检查。冻结数据、工具版本与样本顺序。已有量化制品可跳过转换。

**隔离导出和服务。** 例程[先做 NPU 生成再保存](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/examples/quantization/llm-compressor/w8a8_int8_dynamic.py#L70-L82)，`dispatch_for_generation` 导入或 `.to("npu")` 失败时没有本次完整制品。固定服务锁定 [torch 2.10.0、torch-npu 2.10.0.post7、transformers 5.19.0](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/requirements.txt#L16-L38) 与 [compressed-tensors 0.17.0](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/requirements/common.txt#L42)。例如 [llmcompressor 0.16.0 发行版](https://github.com/vllm-project/llm-compressor/blob/16e0cd6a5eae4516102c83ff01c13816fbf575d4/setup.py#L120-L140) 要求 torch ≥ 2.12、transformers ≥ 5.24、compressed-tensors 0.21.0，不能直接装进这一服务环境。先在导出端核对导入、设备支持与保存格式，分别存两端依赖清单。在干净的固定服务环境重新加载并检查量化分派、参考输出和质量，导出成功本身不能证明兼容。

下面是两个终端的 Bash 示例。两个终端都设 `BASE` 为同一 BF16 模型目录，`ARM` 取 `bf16` 或 `w8`，另设 `INT8` 为同源 compressed-tensors 目录，`RUN` 为本轮独立输出目录。服务端一次只起一臂。若选 [ModelSlim 导出](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/user_guide/feature_guide/quantization.md#L34-L56)，给量化臂另加 `--quantization ascend`，并检查 `quant_model_description.json`。示例不启用投机、前缀复用或 KV 传输。`auto` 会[读取模型配置](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/engine/arg_utils.py#L2256-L2269)，应核实两臂实际都用 BF16 KV。

```bash
export BASE=/models/base INT8=/models/w8a8
export ARM=bf16                 # 第二轮两端都改为 w8
export RUN="$PWD/results/$ARM"  # 两端从同一目录启动，复测时换目录
```

**终端一启动服务。** 4 GiB 是每 rank 的 KV 字节预算示例，两臂须能承受同一预算。

```bash
mkdir -p "$RUN"
case "$ARM" in
  bf16) CKPT="${BASE:?请设置原始模型目录}" ;;
  w8)   CKPT="${INT8:?请设置同源量化模型目录}" ;;
  *)    exit 2 ;;
esac
vllm serve "$CKPT" --host 127.0.0.1 --port 8000 --served-model-name qtest \
  --tokenizer "$BASE" --dtype bfloat16 --tensor-parallel-size 1 --enforce-eager \
  --kv-cache-dtype auto --kv-cache-memory-bytes 4294967296 \
  --max-model-len 4096 --max-num-seqs 4 --max-num-batched-tokens 512 \
  --enable-chunked-prefill --no-enable-prefix-caching --seed 0 \
  >"$RUN/server.log" 2>&1
```

</details>

<details>
<summary>发请求 · 固定生成长度，保存并发 1 和 4 的逐请求记录</summary>

**终端二在服务就绪后发请求。** 先用并发 1，再只改并发上限。

```bash
export VLLM_USE_RUST_BENCH=0 PYTHONHASHSEED=0
curl -fsS http://127.0.0.1:8000/v1/models
for c in 1 4; do
  vllm bench serve --backend openai --base-url http://127.0.0.1:8000 \
    --endpoint /v1/completions --model qtest --tokenizer "$BASE" \
    --dataset-name random --random-input-len 1024 --random-output-len 128 \
    --random-range-ratio 0 --ignore-eos --temperature 0 --seed 17 \
    --max-concurrency "$c" --request-rate inf --num-warmups 4 --num-prompts 64 \
    --percentile-metrics ttft,tpot,itl,e2el --metric-percentiles 50,95,99 \
    --goodput ttft:2000 tpot:100 --save-result --save-detailed \
    --result-dir "$RUN" --result-filename "$ARM-c$c.json"
done
```

1. **先核对负载。** 对齐[采样长度](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/datasets/datasets.py#L1887-L1907)、tokenizer 与最终 token ID。逐臂核对[结果字段](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L1281-L1301)的 `completed=64`、`failed=0`、`input_lens`、`output_lens` 和总输出 8,192 token。随机请求用于定长计时，另用冻结题集判质量。失败、短输出、排队与超时分别记。`inf` 和客户端并发上限不能证明引擎一直满批。64 条只够排错。

</details>

每档并发先比 `duration` 和达标请求/s。[客户端](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/lib/endpoint_request_func.py#L255-L287)遇到首个非空 `choices` 就记 TTFT，即使 text 为空。最后一次这样的事件给出 latency。[等待并发名额](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L969-L984)发生在请求计时之前，却占用[整批时间](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L1011-L1090)。一条请求的 TTFT 达标，排队的用户仍可能超时。

<details>
<summary>用结果 JSON 重算两种达标请求数 · 无需 NPU，保留失败与短输出</summary>

离线复算只依赖 Python 3.10+ 标准库。将代码保存为 `check.py`。从两轮的共同工作目录运行 `python3 check.py results/{bf16/bf16,w8/w8}-c1.json`，再改成 `-c4.json`。依次输出秒、请求/s、输出 token/s、按 CLI 计时和把客户端排队加入首字等待后的达标请求/s。断言失败时保留该轮并查日志，切勿只挑满长成功样本。

```python
import json, math, sys
from pathlib import Path

def check(file):
    d = json.loads(Path(file).read_text())
    assert (d["completed"], d["failed"]) == (64, 0)
    assert len(d["errors"]) == 64 and not any(d["errors"])
    assert d["output_lens"] == [128] * 64 and d["total_output_tokens"] == 8192
    assert len(d["input_lens"]) == 64 and sum(d["input_lens"]) == d["total_input_tokens"]
    duration = d["duration"]
    assert math.isfinite(duration) and duration > 0
    good = queued_good = 0
    for first, last, wait, n in zip(d["ttfts"], d["latencies"], d["queue_times"],
                                    d["output_lens"], strict=True):
        assert 0 <= first <= last and wait >= 0 and math.isfinite(last + wait)
        step = (last - first) / (n - 1)
        good += first <= 2 and step <= .1
        queued_good += wait + first <= 2 and step <= .1
    for key, count in (("request_throughput", 64), ("output_throughput", 8192),
                       ("request_goodput", good)):
        assert math.isclose(d[key], count / duration, rel_tol=1e-6), key
    print(file, duration, 64 / duration, 8192 / duration, good / duration, queued_good / duration)
    return d["input_lens"]

base, test = map(check, sys.argv[1:])
assert base == test, "check random prompt lengths"
```

[逐请求字段](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L1279-L1300)使用秒，CLI 传入毫秒。[打分](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L605-L663)按请求同时检查两个上限，输出至多 1 个 token 的成功请求只在 goodput 中按 TPOT=0 处理，此处固定 128。缺 usage 时可能重新分词估长，[随机输入解码再编码](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/datasets/datasets.py#L678-L686)也可能偏离 1,024。相同长度不能证明相同 token ID，正式对照应另存并逐条比对实际输入。

**CPU 对照。** 给固定版 [calculate_metrics](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L744-L762) 和上面的脚本同一组合成记录。64 个请求各输出 128 token，62 个恰好同时达标，另两条分别让 TTFT 或 TPOT 超限。两边均得到 62 个达标请求。再给前三条各加 1 秒客户端排队，按包含该等待的口径只剩 59 个。短输出、错误、非有限值和两臂输入长度错位另测拒绝。

</details>

<details>
<summary>另开诊断轮 · 关联主机调用、设备任务，再关闭采样测端到端</summary>

1. **再抓短 trace。** 另开诊断轮，服务端加 `--profiler-config.profiler=torch --profiler-config.torch_profiler_dir="$RUN/trace" --profiler-config.torch_profiler_with_memory=true`，客户端缩成 4 条并加 `--profile`。确认[开始](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L938-L946)和[停止](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L1459-L1470)均成功，检查[worker](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/worker.py#L1361-L1388)按 rank 导出的 CPU/NPU 时间线。[NPU profiler](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/profiler/torch_npu_profiler.py#L40-L76)与 msmonitor daemon 互斥，且不记录完整算子参数。另用 eager 断点记 dtype、shape、stride、scale 维度和每个 expert 的行数，按同一步的 host 调用与 device kernel 对齐。看同步、重叠和 rank 尾部，不能把并行 stream 上的耗时直接相加。
2. **最后判收益。** 去掉断点和 profiler，交错重启两臂做多轮 A/A、A/B。固定 active batch、上下文和每 rank 的实际 M/N/K 看单步与 TTFT、TPOT、ITL，报告中位数、尾部和轮间波动。再固定整卡显存，放开 KV 字节预算、并发和到达率，逐档报峰值 HBM、可用块、抢占、失败率和达标请求/s。上面[联合 SLO](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L1819-L1829)仅示例 TTFT 2,000 ms、TPOT 100 ms。先定业务阈值与质量容限，报告质量通过且超过基线波动的收益。只多装下请求就记容量收益。

</details>

#### 在同一段文本上定位误差

先把两臂送入同一前缀，比较下一真实 token 的负对数概率。`ΔNLL = log p(BF16) − log p(W8)`，正值表示量化臂给它分配的概率更低。沿绝对差最大的那一位回放相同前缀，再查第一处异常的投影和尺度。

<details>
<summary>取回 prompt 的条件概率 · 屏蔽首位、拒绝截断与错位，计算逐 token 误差</summary>

在两个服务各自运行时，用同一份已知文本取回输入 token 的条件对数概率。这个例子只检查接口，不能代表模型质量。`RUN` 仍分两臂。正式复验再换同一批冻结文本，并加跨 128、512 等分块边界的长样本。

```bash
curl -fsS http://127.0.0.1:8000/v1/completions -H 'Content-Type: application/json' \
  -d '{"model":"qtest","prompt":"一周有七天，所以两周有十四天。","max_tokens":0,"echo":true,"logprobs":1,"return_token_ids":true,"temperature":0}' \
  >"$RUN/teacher.json"
```

固定版[采样参数](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/openai/completion/protocol.py#L373-L397)内部仍设生成上限 1，[echo 分支](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/openai/completion/serving.py#L535-L553)只把 prompt 放进这份 logprobs。读取[prompt_token_ids](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/openai/completion/serving.py#L581-L593)，去掉没有前文的首项。[返回值](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/openai/completion/serving.py#L676-L708)会在 −9,999 截断，遇到下限先排查。以下存为 `compare.py`，执行 `python compare.py bf16/teacher.json w8/teacher.json`，按实际运行目录替换两个路径。

```python
import json, math, sys
from pathlib import Path
def read(path):
    c = json.loads(Path(path).read_text())["choices"][0]
    ids, lp = c["prompt_token_ids"], c["logprobs"]["token_logprobs"]
    assert len(ids) == len(lp) > 1 and lp[0] is None
    assert all(v is not None and math.isfinite(v) and v > -9999 for v in lp[1:])
    return ids, lp[1:]
ids, a = read(sys.argv[1])
ids2, b = read(sys.argv[2])
assert ids == ids2
delta = [x - y for x, y in zip(a, b)]
i = max(range(len(delta)), key=lambda j: abs(delta[j]))
print(len(delta), math.fsum(delta) / len(delta), i + 1, ids[i + 1], delta[i])
```

输出依次为计分位置数、平均 ΔNLL（量化减基线，单位 nat/token）、绝对变化最大的位置（含首项、从 0 起）、该 token ID 和该位 ΔNLL。正值表示对真实 token 赋予的概率降低。取这个位置及之前的相同前缀回放，先找首个中间张量明显偏离的层，再查异常通道、饱和率和专家路由。多篇文本应汇总损失与有效位置数。另用生成任务检验分叉后果。**CPU 复核**只对合成响应检查了符号、位置、错 ID、缺位、非有限值和下限拒绝，没有发送设备请求。

</details>

#### 追踪乘法

对照[工业页的 TP4 算例](industry.md#从层名追到实际乘法)或上面的 TP1 实机。ModelSlim 先查合并前每个分片的配方，再看 worker 的内层方法。若选中动态 INT8，沿 `[M,K] × [K,N] → [M,N]` 核对每行和每列的尺度。看到 `QuantMatmul` 还需排除 FP8 同名路径。

<details>
<summary>从配置到实际方法 · ModelSlim、compressed-tensors 与同名 FP8 入口</summary>

**W8A8 到底是哪种乘法？** [ModelSlim](https://gitcode.com/Ascend/msmodelslim) 看 [逐层描述](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/developer_guide/Design_Documents/quantization.md#L29-L46)：同一模型的 `in_proj_qkvz` 可为 `W8A8_DYNAMIC`，router 和 norm 仍为 `FLOAT`。[LLM Compressor](https://github.com/vllm-project/llm-compressor) 则看 [compressed-tensors 分派](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/quantization/configs/compressed_tensors_config.py#L366-L382)，[无需指定 `--quantization ascend`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/user_guide/feature_guide/quantization.md#L187)。

**哪些层实际量化了？** 比较 [vLLM LinearBase](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/model_executor/layers/linear.py#L287-L293) 和 [AscendLinearBase](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/linear.py#L169-L175) 的方法选择。以 ModelSlim 为例，[合并投影](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/quantization/configs/modelslim_config.py#L408-L439)的常规分片描述若只提供一部分，会报 `KeyError`，量化类型相互冲突会报 `ValueError`。一致的 `FLOAT` 走[非量化 Linear](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/quantization/configs/modelslim_config.py#L821-L837)。按层记录实际 scheme。

**同名算子不证明同种精度。** [W8A8_DYNAMIC](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/quantization/methods/w8a8/w8a8_dynamic.py#L60-L134) 用逐输出通道的 INT8 权重和逐 token 的 INT8 激活。普通输入现场做 `npu_dynamic_quant`，二维输入可提前量化成 `PreparedLinearInput`，由 `apply` 复用数据与尺度。[W8A8FP8_DYNAMIC](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/quantization/methods/w8a8/w8a8fp8_dynamic.py#L33-L74) 将两者换成 E4M3，仍调用父类的 `npu_quant_matmul`。INT8 路径可在乘法时传入 bias，FP8 路径在乘法后另加。算子名相同，仍须核对输入、权重 dtype 和设备能力。

</details>

<details>
<summary>装载与第一次乘法 · 在 worker 里确认 dtype、布局和一次乘加的数值</summary>

**拿到一次真实调用。** 在各 rank 的 `process_weights_after_loading` 返回后和第一次 `apply` 各停一次。[AscendLinearMethod 适配器](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/quantization/method_adapters.py#L74-L85)把具体方案放在内层 `quant_method`，[先后处理权重再分派](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/quantization/method_adapters.py#L194-L224)。只打印最外层类名会漏掉一层。以下表达式在持有 `layer` 的 worker 调试帧运行。不要在图回放或正式计时中逐步打印。

```python
method = getattr(layer, "quant_method", None)
scheme = getattr(method, "quant_method", method)
print(getattr(layer, "prefix", "?"), type(method).__name__, type(scheme).__name__)
for name in ("weight", "weight_scale", "scale_bias", "w13_weight", "w2_weight"):
    t = getattr(layer, name, None)
    if t is not None:
        print(name, tuple(t.shape), t.stride(), t.dtype, t.numel() * t.element_size())
```

- **W8A8 Linear。** [初始权重与尺度](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/quantization/methods/w8a8/w8a8_dynamic.py#L80-L92)为 `[N,K]`、`[N,1]`，处理后看 `[K,N]`、`[N]`。在乘法前核对 `quantized_x` 第 0 维与 `pertoken_scale` 行数，查 profiler 中 `DynamicQuant`、`QuantMatmul` 的关联事件。前者消失时反查 [prepare_input_for_overlap](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/quantization/methods/w8a8/w8a8_dynamic.py#L94-L134)。给同一份二维激活分别传原张量与预处理结果，比较输出、量化次数以及生产者到 matmul 完成的墙钟。张量逻辑字节不含 NZ 填充、别名或临时分配。

再停在[动态 INT8 的乘法返回处](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/quantization/methods/w8a8/w8a8_dynamic.py#L111-L143)，即第 132 行执行前。仅用于普通二维输入、每列一个对称尺度、无偏置或一维浮点 bias 的情形。这里传给核的是 `weight_scale`，另存的 `weight_scale_fp32` 不能代替实参。下面将逻辑张量拷回 CPU，取首行前八列作高精度参考。整份权重会同步传输，先确认主存，不在计时轮执行。

```python
import torch, torch_npu
xq, w = quantized_x, layer.weight
sx, sw = pertoken_scale, layer.weight_scale
m, k = xq.shape
n = w.shape[1]
assert xq.dtype == w.dtype == torch.int8 and w.shape == (k, n)
assert sx.shape == (m,) and sw.shape == (n,) and output.shape == (m, n)
for t in (xq, sx, w, sw, output):
    print(tuple(t.shape), t.dtype, t.stride())
print("weight format", torch_npu.get_npu_format(w), "output", output_dtype)
a = xq.detach().cpu()[:1].double()
b = w.detach().cpu()[:, :8].double()
ref = (a @ b) * sx.detach().cpu()[0].double() * sw.detach().cpu()[:8].double()
if bias is not None:
    ref += bias.detach().cpu()[:8].double()
got = output.detach().cpu()[:1, :8].double()
print(ref, got, (got - ref).abs().max().item())
```

先比较反量化后的结果，再看按输出 dtype 舍入后的差。分开记录这一段的计算误差与相对原始 BF16 模型的量化误差。小规模乘加能查出尺度乘反或列错位，不能据此判断硬件累加精度。

[设备布局策略](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/utils.py#L350-L404)先排除 FP32、meta 和单例矩阵轴。无强制策略时，0 关闭 NZ，1 可转 INT8，2 还可转 FP16/BF16。融合预处理接管时应追到它自己的转换点。对照[格式号 29](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/utils.py#L63-L63)和[插件实际取格式的调用](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/eplb/eplb_communicator.py#L143-L153)，逻辑转置和 NZ 重排要分开记。

</details>

短 trace 按 rank、同一步与关联 ID 从 host 调用找到 device task，记下 kernel 名、stream 和起止时间。[固定 profiler](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/profiler/torch_npu_profiler.py#L50-L76)关闭了 `op_attr` 与 `record_op_args`，要把这张时间线和上面的实参一同保存。若只有 Python 名字，设备选核仍待确认。

**910B2 上怎么测？** 选可装载的 INT8 配方与 BF16 配对，固定请求、质量门槛和每个 rank 的 M/N/K。先记[装载后转置及可选 NZ 转换](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/quantization/methods/w8a8/w8a8_dynamic.py#L136-L143)和常驻字节，再按 prefill / decode 分报激活量化、乘法及投影总耗时（µs/次）。若复用预量化输入，沿生产者到消费者计未被遮蔽的时间。对同一批 token 比逐层输出误差，再开放生成测任务分数。扩大 batch 另测容量。

<details>
<summary>换 W4A8 时先查哪里 · 打包、专家分组、融合条件和拒绝样例</summary>

- **W4A8 Linear。** [装载](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/quantization/methods/w4a8/w4a8.py#L676-L697)拒绝非零 weight offset。每个 INT8 容器放两个 INT4，转成单组后按 INT32 看作 `[1,K,N/8]`。K 为 16 的倍数且 N 为 64 的倍数才尝试 NZ。FP32 scale 按位重解释后扩到 INT64。[执行](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/quantization/methods/w4a8/w4a8.py#L641-L674)用 `npu_grouped_matmul`，`group_list=[M]`、type 1，激活位移补偿 `scale_bias` 随乘法传入，模型 bias 单独加。用[形状回归](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/tests/ut/quantization/methods/w4a8/test_w4a8.py#L342-L384)的 `(K,N)=(16,64)/(16,80)/(8,64)` 测路径，只第一组应调用转换助手。另查物理格式，mock 转换通过只说明条件成立。
- **W4A8 专家。** 记录实际路由直方图，区分行数和前缀和。[type 0 转 1](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/quantization/methods/w4a8/w4a8.py#L406-L413)时 `[2,2,5]` 应还原为 `[2,0,3]`。在命中[融合 SwiGLU](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/quantization/methods/w4a8/w4a8.py#L463-L516)时找 `grouped_matmul_swiglu_quant_v2` 与[第二次 GMM](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/quantization/methods/w4a8/w4a8.py#L518-L563)之间的中间 INT8 和 scale。若看到拆分的 GMM 或 SiTU，先回查激活函数与融合条件。用同一批 token 冻结 top-k 路由再做[误差分解](#分解专家误差)，单列重新路由后的变化。

准备好对应 vLLM 与插件测试依赖后，可在固定插件根跑 `python -m pytest -q tests/ut/quantization/configs/test_modelslim_config.py tests/ut/quantization/methods/w4a8/test_w4a8.py -k 'fused_module_inconsistent or nz_conversion_alignment or reject_asymmetric or c8_kv_cache_attention'`。[Q/K/V 类型冲突](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/tests/ut/quantization/configs/test_modelslim_config.py#L1323-L1332)应触发拒绝。用实际服务日志确认命中层，单测无法确定真机最终选核。

</details>

<details>
<summary>追进 AscendC · 只有对应 tiling key 才能确认 MSD 将八位输入拆成高低两部分</summary>

**从 W4A8 Python 调用追到 AscendC。** 下面只跟固定版融合专家的 A8W4 MSD 分支。W4A8 是按权重、激活命名，内核名把激活写在前面。普通 Linear、SiTU、独立 GMM 不套用这条链。

1. [Python](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/quantization/methods/w4a8/w4a8.py#L504-L516)把 `weight_assist_matrix`、每行激活尺度和分组表传给 `_C_ascend`。[Torch 适配器](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/csrc/gmm/grouped_matmul_swiglu_quant_v2/grouped_matmul_swiglu_quant_v2_torch_adpt.h#L39-L71)取第一份权重尺度的末维 N，分配 `[M,N/2]` 的 INT8 输出与 `[M]` 的 FP32 尺度，调用 `aclnnGroupedMatmulSwigluQuantWeightNzV2`。在[ACLNN 入口](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/csrc/gmm/grouped_matmul_swiglu_quant_v2/op_host/op_api/aclnn_grouped_matmul_swiglu_quant_v2.cpp#L115-L169)，单张量列表要有五维物理存储，按 `[E,N/64,K/16,16,8]` 解释。多张量列表逐个检查四维存储。三维逻辑视图不说明 NZ 形状正确。
2. 确认部署的 OPP 路径、算子版本与 tiling key。[host 选择 tiling 模板](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/csrc/gmm/grouped_matmul_swiglu_quant_v2/op_host/grouped_matmul_swiglu_quant_v2_tiling.cpp#L36-L53)，与设备的 key 要分开看。只有在[A8W4 MSD 编译分支且 key=2](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/csrc/gmm/grouped_matmul_swiglu_quant_v2/op_kernel/grouped_matmul_swiglu_quant_v2.cpp#L35-L54)时，这里才用 INT4 × INT4。[预处理](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/csrc/gmm/grouped_matmul_swiglu_quant_v2/op_kernel/grouped_matmul_swiglu_quant_v2_a8w4_msd_pre.h#L164-L201)把每个有符号 INT8 码字拆成高四位和减 8 的低四位。[乘法](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/csrc/gmm/grouped_matmul_swiglu_quant_v2/op_kernel/grouped_matmul_swiglu_quant_v2_a8w4_msd_mid.h#L273-L283)带入对应权重尺度。[后处理](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/csrc/gmm/grouped_matmul_swiglu_quant_v2/op_kernel/grouped_matmul_swiglu_quant_v2_a8w4_msd_post.h#L124-L182)将 FP16 中间结果转 FP32，按高位乘 16 加低位合并，再加辅助矩阵、乘逐 token 尺度、做 SwiGLU、重新量化。只有符号名而看不到 key 时，将内核分支记为待确认。
3. **CPU 复核**穷举 256 个码字。取 −1 时高位为 −1、低位为 7，合并是 −9。每个乘积都少了一个偏移，理想整数点积需补 `8 × 权重码字之和`。实际补偿还要匹配权重尺度和分组，不能直接用这个整数代替制品值。

```python
for x in range(-128, 128):
    h, low = x // 16, (x & 15) - 8
    assert -8 <= h < 8 and -8 <= low < 8
    assert 16 * h + low + 8 == x
```

</details>

#### 静态 INT8 KV

**同样是两个 128-token 的 query，第二批可能多一次整批展开。** 固定 GQA、静态 C8、零 offset、eager 和 block size 128。两条都是首段且原始浮点 K/V 可用时，直接读浮点值。若第一条已有 128 个历史 token，整个 prefill 子批都要取页。DecodeOnly 还要另查分页 FIA 的尺度输入。

以本地 8 个 KV 头、每头 128 维、块表 2×2 为例。取 512 个槽的 INT8 K+V 共 1,048,576 B，保留 384 个有效位置，展开到 BF16 共 1,572,864 B。这里算的是一层的两份逻辑载荷。实际峰值取决于缓冲区寿命、复用与填充，需从 trace 另读。

<details>
<summary>从 C8 配方到 FIA · 同时确认缓存 dtype、写页、读页与图捕获</summary>

**静态 INT8 KV 在哪一步展开？** 以同机 GQA、无 KV transfer、eager 且 K/V 均为对称量化为例。[vLLM 的 CacheDType](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/config/cache.py#L39-L59) 里有 `int8_per_token_head`。Ascend 另给[配置](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/patch/platform/patch_kv_cache_dtype.py#L53-L77)和 [CLI](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/platform.py#L374-L397) 加入 `int8`。[ModelSlim](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/quantization/configs/modelslim_config.py#L1177-L1195) 要有 `kv_cache_type="C8"`，按 `k_proj.kv_cache_scale` 收集层号，[分派](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/quantization/configs/modelslim_config.py#L839-L855)先查 FA 与 indexer。[Attention 初始化](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/model_executor/layers/attention/attention.py#L194-L226)调用 [create_weights](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/quantization/methods/kv_cache/kv_c8.py#L119-L139) 后，先看实现类是否为 `AscendC8AttentionBackendImpl`，再查 [FullAttentionSpec.dtype](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/model_executor/layers/attention/attention.py#L670-L677) 是否为 `torch.int8`。此处只设 `int8`、缺少对应配方时，[后端检查](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/attention_v1.py#L608-L625)会拒绝。

- **先核 offset。** 逐层检查[加载后的 K/V offset](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/quantization/methods/kv_cache/kv_c8.py#L129-L146)是否全零。[写入和分页展开](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/attention_v1.py#L1565-L1591)对偏移量的处理不同。用不饱和的常数张量做 CPU 检查，`x=1`、`scale=0.5`、`offset=1` 时，写入 `round(x/scale+offset)=3`，分页路径只乘尺度，得到 1.5。换成零 offset 得到 1。这一反例只核算 Python 分支，真实权重与设备结果待测。
- **写页与 decode。** [静态通道尺度](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/attention_v1.py#L1487-L1520)按 TP 取片并缓存。将前 `num_actual_tokens` 行 K/V [舍入、限幅](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/attention_v1.py#L1570-L1591)，[按 slot 写入 NZ 页](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/attention_v1.py#L1804-L1829)时跳过 KV 共享的读方。[DecodeOnly](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/attention_v1.py#L1593-L1626) 要求 block size 为 32 的倍数，把分页 INT8 K/V 和 antiquant scale 交给 BNSD FIA。图捕获会[提前转到 full_graph_fia](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/attention_v1.py#L1428-L1439)，需另查调用。
- **分块 prefill。** [ChunkedPrefill](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/attention_v1.py#L1677-L1718) 中，若所有 prefill 都是首段且原始浮点 K/V 可用，就直接取浮点输入。只要一条满足 `seq_len > 本段 q_len`，整个 prefill 子批都从页表[先 gather 再去填充、反量化](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/attention_v1.py#L1531-L1568)，交给 TND FIA。固定本步 query 数及其余请求，比较全是首段与混入一条续段的两批。触发展开时，按层、按步记 gather 槽数 `prefill_bt.numel() × block_size`（含填充）、有效 token 数 `sum(prefill_sl)`、临时峰值字节和转换耗时。[常驻页字节](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/kv_cache_interface.py#L544-L560)相同也可能有不同的展开成本。

</details>

<details>
<summary>筛选两批请求 · 用非零 offset 反例检查读写是否互逆</summary>

**构造能定位分支的两步。** 另选支持上述静态 C8 的 GQA ModelSlim 制品，量化臂用 `--quantization ascend --kv-cache-dtype int8 --block-size 128`，其余按上文 eager 模板。基线需有 W/A 相同、仅 KV 为浮点的配方并核实各层 cache spec。[C8 层选择](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/quantization/configs/modelslim_config.py#L924-L929)取决于权重元数据，[create_weights](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/quantization/methods/kv_cache/kv_c8.py#L119-L130)可改写存储 dtype，单把 CLI 改回 `auto` 不足以确立基线。

在[分派点](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/attention_v1.py#L1414-L1446)选中 `ChunkedPrefill` 再读 `num_decodes` 以后的行。**两条各 128 个 query 只是 prefill 子批。** 打开分块预填充、关闭投机，保留同一条 decode 在首行，`num_decodes=1`。全批 `q_lens=[1,128,128]`，先筛 `seq_lens=[513,128,128]`，再筛 `[513,256,128]`。后者第一条 prefill 已有 128 个历史 token，若块表切片恰为 2×2，则取 512 个槽、保留 384 个 token，第二条也参与展开。实际按表宽计，不把手算值当作采样结果。历史长度也改变了 attention 工作量，归因时单列 gather、去填充、反量化，不能把整个 step 差都算给展开。

**CPU 复核。** 用上述长度隔离运行 [MRv1](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v1/model_runner.py#L1826-L1853) 和 [MRv2](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/attn_utils.py#L687-L717) 的状态选择，以及[首段判断](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/attention_v1.py#L1684-L1705)。两批都进入 `ChunkedPrefill`，浮点 K/V 齐全时，前者直取，后者展开。去掉 decode 后全是首段的一批会进 `PrefillNoCache`。负载模板不保证凑出这些批次，按实际调度记录筛选。

```python
for offset in (0, 1):
    code = max(-128, min(127, round(1 / 0.5 + offset)))
    print(code, code * 0.5, (code - offset) * 0.5)
```

**CPU 复核**得到 `(2, 1.0, 1.0)` 与 `(3, 1.5, 1.0)`，依次是码字、分页展开值和[无块表 INT8 分支](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/attention_v1.py#L1757-L1770)的还原值。非零 offset 应先查制品和消费者契约，不能直接外推到使用原始浮点 K/V 的首段。

</details>

#### 递推状态

**GDN 的 state 不跟随 KV 开关。** Qwen3.5 先看[配置改写](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/model_executor/models/config.py#L853-L883)。如果 HF 文本配置带 `mamba_ssm_dtype`，它会替换 `auto`，显式指定不同精度会告警并采用用户值。再从[模型配置](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/model_executor/models/qwen3_5.py#L388-L396)取两种缓存精度。[dtype 计算](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/model_executor/layers/mamba/mamba_utils.py#L98-L130)里卷积状态看 `--mamba-cache-dtype` 与模型 dtype，递推状态的 `--mamba-ssm-cache-dtype auto` 在该函数内跟随卷积状态。先读模型解析后的有效配置，再核对[实际缓存](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/gdn.py#L518-L529)的两块张量。

只改递推缓存的精度时，在相同前缀的分块边界各抓一次核输入与写回。即使常驻状态显示 FP32，内置分支仍可能在核前转成 BF16。

<details>
<summary>单独改变递推精度 · 分块、连续执行与续算的三处对照</summary>

| 复验动作 | 断点、trace 与判据 |
| --- | --- |
| 选能装下的 Qwen3.5 混合模型，锁定 BF16 计算、W/A、KV、TP、卷积缓存和 token 序列。仅将 `--mamba-ssm-cache-dtype` 从 `float32` 改为 `bfloat16`。 | [prefill 选择](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/gdn.py#L822-L865)优先看 BF16 输入、PCP=1 与 FLA 可用性。未用 FLA 且探测通过时，内置 [npu_chunk_gated_delta_rule](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/gdn.py#L356-L379)把初始状态转 BF16。即使缓存为 FP32，也要查这一处舍入。其余看[Triton 分支与写回](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/gdn.py#L894-L924)。拒绝或换核都要单列。 |
| 对同一条序列先完整 prefill，再改变分块边界重复，保留同一后缀逐 token 续算。 | 按层记录 gather 前后、核入口和写回的 dtype、轴序与物理 stride。比较边界前后 state 相对 L2、下一 token logits、首个 greedy 分叉位置和末段任务分数。另计每个活跃槽的状态与补齐字节、每步读写和转换耗时。用[状态回退实验](#状态回退)单独检验压缩副本何时可丢。 |

</details>

## 组织资源 · 公开 MOD

以下数字来自项目公开记录。各自的宿主、插件版本和设备决定了结论范围，均未在上方固定平台独立复现。

拿到 Qwen3.5 混精制品，先[按层验配方](#核对混精制品)，再用[同编码参考](#分解专家误差)查核，最后[逐题比质量、按时间窗比吞吐](#容量与质量复验)。若改的是 KV 或 GDN，先做[同前缀续写与回退](#状态回退)。

<details>
<summary>按改变的对象找项目、硬件条件和负结果</summary>

| 改变的对象 | 公开项目 | 验证边界 |
| --- | --- | --- |
| 权重与激活 | [Ascend Quant Toolkit](https://github.com/vLLM-HUST/vllm-ascend-quant-hust/blob/3f1eb6aa4cae9251e337c87b908dcdc6fc9b0c8d/README.md#L93-L125) · [制品检查](https://github.com/vLLM-HUST/vllm-ascend-quant-hust/blob/3f1eb6aa4cae9251e337c87b908dcdc6fc9b0c8d/src/ascend_quant_toolkit/scope.py#L130-L171) | Qwen3.5-35B-A3B 的专家 W4A8，GDN 三个投影和 attention Q/K/V 用 W8A8。`verify-artifact` 查六个分片的总字节和[合并投影类型](https://github.com/vLLM-HUST/vllm-ascend-quant-hust/blob/3f1eb6aa4cae9251e337c87b908dcdc6fc9b0c8d/src/ascend_quant_toolkit/scope.py#L85-L111)。[单卡 910B3](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/tech-outcomes-20261117/ascend-quant/README.md#L121-L149) 上同一 SWE 前缀复用负载、并发 16、900 s 窗口、KV 固定 18.85 GiB，W8A8 → 混精为 205.58 → 203.39 output tok/s。混精将 KV 预算提高到 33.49 GiB 时为 404.81 output tok/s。另测 [WikiText-2 PPL](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/tech-outcomes-20261117/ascend-quant/README.md#L213-L223) 为 7.1785 → 7.4009，不能把容量收益算给 INT4 乘法。 |
| 模型宽度 | [SliceGPT](https://github.com/vLLM-HUST/vllm-hust-slicegpt/blob/2cceb7ac36ffce5b1a9760320e47926607e534b7/README.md#L21-L36) · [启动检查](https://github.com/vLLM-HUST/vllm-hust-slicegpt/blob/2cceb7ac36ffce5b1a9760320e47926607e534b7/packages/runtime/src/vllm_hust_slicegpt/compatibility.py#L43-L71) | 旋转后裁剪，要求未量化权重、TP1、PP1、eager。[单卡 910B2](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/2fb7d8905584b06df1098042144107282c8916a8/reports/slicegpt-ascend-910b2-20261206/README.md#L42-L69) 上 Qwen2.5-14B FP16，随机 1024 入 / 256 出，1 req/s、每轮 200 请求、三轮均值。dense → 裁剪 25% 并优化 QKV 和 attention 的 `s2-both`，[平均 TPOT](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/2fb7d8905584b06df1098042144107282c8916a8/reports/slicegpt-ascend-910b2-20261206/summary.json#L62-L95) 123.34 → 92.63 ms，p99 TTFT 却升至 2,163 ms（原 2,015 ms）。[Qwen3.8-27B](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/fca6e4f14a50ac90e5b65bd76ce588ea2da4a5db/reports/slicegpt-qwen38-27b-a800-20261226/README.md#L50-L58) 在这对宿主上因 GDN 接口不匹配，稠密基线也未跑通。 |
| 递归状态 | [GDN State Codec](https://github.com/vLLM-HUST/gdn-state-codec/blob/50771dab2bb2bae55d5c839269113221ec08ea76/src/gdn_state_codec/runtime.py#L567-L615) · [回退测试](https://github.com/vLLM-HUST/gdn-state-codec/blob/50771dab2bb2bae55d5c839269113221ec08ea76/tests/test_runtime_fallback.py#L43-L104) | 单请求 decode 时，`replace` 只更新压缩状态。只要还留有编码槽，混合批或多请求 decode 会拒绝退回旧的 dense 状态。`shadow` 可丢弃副本。[历史 AgentX 首轮](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/819b1975f346dca514f58880ca62518850100b2d/archive/mod-git-20261022/gdn-state-codec/snapshot/evidence/qwen35-agentx-v020-expanded-20261009/ROUND-RESULTS.md#L9-L29)（Qwen3.5-35B-A3B，[vLLM 0.23.0 StateAxis、双 910B2、TP2 eager](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/819b1975f346dca514f58880ca62518850100b2d/archive/mod-git-20261022/gdn-state-codec/snapshot/evidence/qwen35-agentx-v020-expanded-20261009/ROUND-RESULTS.md#L44-L54)），四档输入各测三次、输出 128 token。总耗时中位数相对原生 −0.60% 至 +0.81%，TTFT 均变慢。输出哈希均变化，未测任务分数。 |
| 历史 KV | [KVCompress](https://github.com/vLLM-HUST/vllm-ascend-kvcompress-hust/blob/6434b05d018763830d9f119206b1b20f0a72cab1/README.md#L63-L77) · [PyramidKV](https://github.com/vLLM-HUST/vllm-ascend-pyramidkv-hust/blob/ea713133e92e8507b86c97212a18bdd9c8c917ed/README.md#L79-L91) | 前者的 TriAttention 与 AoH 要求 BF16/FP16 KV，后者按层分配保留预算。先查[保留了哪些位置](../kv-cache-memory/platform.md#组织资源--公开-mod)，另算每个位置的字节数。 |
| KV 正确性 | [IntelliStream StateAxis INT8 KV](https://github.com/intellistream/stateaxis-identity-bound-int8-kv/blob/cd13f29ed74577a5708e04c92fc68e916d8d1d41/src/stateaxis_identity_bound_int8_kv/__init__.py#L10-L66) · [历史判据](https://github.com/intellistream/stateaxis-identity-bound-int8-kv/blob/cd13f29ed74577a5708e04c92fc68e916d8d1d41/evidence/historical-real-npu-accuracy-gate/README.md#L8-L26) | Qwen2.5-14B 的 NZ-5D 历史组件测得写入与 attention 合计耗时 P50 缩短 5.76%，但[只量化首层或末层](https://github.com/intellistream/stateaxis-identity-bound-int8-kv/blob/cd13f29ed74577a5708e04c92fc68e916d8d1d41/evidence/historical-real-npu-accuracy-gate/qwen14b_hybrid_kv_full_model_v214_audit.json#L72-L90)也让第 3 个 greedy token 从 536 变为 264。因未过逐 token 一致性检查，未跑在线对照。当前 `audit_only` 保留 BF16，按 INT8 数据与尺度估算字节。 |
| KV 存储精度 | [Quantized KV Cache](https://vllm-hust.sage.org.ai/plugins.html#quantized-kv-cache-migration) · [Adaptive Quantized KV](https://vllm-hust.sage.org.ai/plugins.html#ascend-adaptive-quantized-kv) | 前者以 [动态 per-channel INT8](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/website-publication/data/ecosystem.json#L1753-L1756) 完成 Qwen2.5-14B 单卡功能回归。另在 R10、910B2 按 Qwen3.5 每 rank 的形状测单层，KV 张量约减半，分页 decode 慢约 21–23%，冻结 CLI 未启用整模。后者[仅验证打包与发现](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/website-publication/data/ecosystem.json#L1087-L1095)，缺 observer 和 ACL Graph 生命周期接口，管理器拒绝启用。 |

</details>

### 先在 CPU 跑通

这轮重跑 **203 项**。六个仓库的 Python 检查分别为 61、31、20、47、40、1，共 200 项。另有 3 项 GDN C++ 参考测试。11 项状态回退已包含在 31 项内。SliceGPT 的 `zero_slice`、管理器激活、设备算子和后文的独立算术复核均不计入。

<details>
<summary>在各自提交运行六组测试 · 环境、命令、子集与未覆盖项</summary>

每行从链接所指的公开提交单独检出，在各自仓库根执行。下表是本次复核，Python 3.12.16、pytest 8.4.2。用独立环境安装对应测试依赖。未加载模型权重，未请求真实服务。

| 项目与检查目标 | 最小运行入口 | CPU 复核 |
| --- | --- | --- |
| [Ascend Quant Toolkit 3f1eb6a](https://github.com/vLLM-HUST/vllm-ascend-quant-hust/blob/3f1eb6aa4cae9251e337c87b908dcdc6fc9b0c8d/tests/test_scope.py#L109-L177)，混精、缺片与 FLOAT 约束 | `python -m pip install pytest numpy jsonschema safetensors` 后运行 `PYTHONPATH=src python -m pytest -q tests` | 61 项通过，含[配方指纹](https://github.com/vLLM-HUST/vllm-ascend-quant-hust/blob/3f1eb6aa4cae9251e337c87b908dcdc6fc9b0c8d/tests/test_qwen35_recipe.py#L1-L18)与合成权重。NumPy 2.3.5、jsonschema 4.26.0、safetensors 0.8.0。 |
| [GDN State Codec 50771da](https://github.com/vLLM-HUST/gdn-state-codec/blob/50771dab2bb2bae55d5c839269113221ec08ea76/tests/test_manifest03_plugin.py#L12-L34)，开关、状态和错误处理 | `PYTHONPATH=src python -m pytest -q tests`。C++20 参考另跑状态回退小节的命令。 | 31 项通过，其中回退 11 项。C++ 参考 3 项通过。 |
| [swe-prefix-reuse ef43ced](https://github.com/vLLM-HUST/swe-prefix-reuse/blob/ef43ced21e870e2faa1122f89f831ddf39443bf6/tests/test_client.py#L1-L31)，本机回环 HTTP/SSE、窗口和排空 | 安装 aiohttp 3.14.5 和 pytest 后执行 `PYTHONPATH=src python -m pytest -q tests/test_client.py tests/test_runner.py` | 20 项通过。[一个跨窗请求](https://github.com/vLLM-HUST/swe-prefix-reuse/blob/ef43ced21e870e2faa1122f89f831ddf39443bf6/tests/test_runner.py#L123-L140)在 1 秒内收到 5 个 token，之后排空 7 个，双卡记 2.5 tok/s/卡，窗内完成请求为 0。 |
| [hust-eval-client-mmlu-pro 29b2448](https://github.com/vLLM-HUST/hust-eval-client-mmlu-pro/blob/29b244894d9529012032e8510e38b6ea87dc6151/tests/test_client_flow.py#L16-L51)，固定计划与计分 | `PYTHONPATH=src:tests python -m unittest discover -s tests` | 47 项通过，含[失败保留与断点续跑](https://github.com/vLLM-HUST/hust-eval-client-mmlu-pro/blob/29b244894d9529012032e8510e38b6ea87dc6151/tests/test_client_flow.py#L84-L121)。测试用模拟服务，制备真实计划另需数据和 tokenizer。 |
| [SliceGPT 2cceb7a](https://github.com/vLLM-HUST/vllm-hust-slicegpt/blob/2cceb7ac36ffce5b1a9760320e47926607e534b7/tests/test_plugin.py#L95-L149)，制品、宿主拒绝、混合层形状 | 安装 NumPy、packaging、safetensors、pytest 后运行 `PYTHONPATH=packages/runtime/src:packages/toolkit/src python -m pytest -q tests/test_artifact.py tests/test_plugin.py tests/test_qwen3_5.py -k 'not zero_slice'` | 40 项通过。未选依赖 PyTorch 和 Transformers 的零裁剪数值测试。 |
| [IntelliStream StateAxis INT8 KV cd13f29](https://github.com/intellistream/stateaxis-identity-bound-int8-kv/blob/cd13f29ed74577a5708e04c92fc68e916d8d1d41/tests/test_manifest.py#L15-L37)，元数据和禁止分派 | 见[状态回退](#状态回退)的最小命令与依赖限制。 | [元数据 1 项](https://github.com/intellistream/stateaxis-identity-bound-int8-kv/blob/cd13f29ed74577a5708e04c92fc68e916d8d1d41/tests/test_mod_metadata.py#L1-L17)通过，字节计算与非法配置另用直接调用检查。 |

GDN 的 C++ 测试命令见[状态回退](#状态回退)。`test_manifest.py` 用来阅读分派约束，这里的 1 项只运行 `test_mod_metadata.py`。

</details>

### 核对混精制品

先跑 [Ascend Quant Toolkit](https://github.com/vLLM-HUST/vllm-ascend-quant-hust/blob/3f1eb6aa4cae9251e337c87b908dcdc6fc9b0c8d/README.md#L93-L125) 的 `verify-artifact`，再从一个专家和一个 GDN 层各取一份分片对照 worker。顶层虽写 `W8A8_DYNAMIC`，40 层专家的 gate、up、down 却都是 W4A8。把投影合并前后的类型、尺度轴和哈希一同保存，别用磁盘大小代替 HBM。

<details>
<summary>核对六个分片、逐层清单和合并投影 · 另查 INT8 平滑因子回放</summary>

1. **核身份。** vLLM-HUST 的[制品清单](https://github.com/vLLM-HUST/vllm-ascend-quant-hust/blob/3f1eb6aa4cae9251e337c87b908dcdc6fc9b0c8d/docs/artifacts/qwen35-w4a8-gdnw8a8-tp1-20261023.md#L9-L48)绑定 Qwen3.5-35B-A3B `712cf743`、无旋转、`calibImages`，YAML 摘要前缀 `0bcef0f5`。[量化环境](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/tech-outcomes-20261117/ascend-quant/ENVIRONMENT.md#L19-L27)是 msmodelslim 26.1.0、torch 与 torch_npu 2.9.0、Transformers 5.2.0，和后面的服务环境分开。本次核了配方摘要。取得授权权重后，在工具源码环境 `python -m pip install -e . --no-deps`，执行 `ascend-quant-toolkit verify-artifact --artifact "$ARTIFACT" --recipe qwen35-35b-a3b-w4a8-gdnw8a8 --hash`。将输出摘要逐片与清单比对。六个权重分片共 24,047,130,272 B，[报告另有 24,096,662,520 B 的统计口径](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/tech-outcomes-20261117/ascend-quant/README.md#L32-L43)。不能把文件大小当装载后 HBM。
2. **核覆盖。** 顶层 `model_quant_type=W8A8_DYNAMIC` 会掩盖专家 INT4。剔除顶层元数据后按清单查 W4A8_DYNAMIC / W8A8_DYNAMIC / FLOAT / W8A16，依次为 122,880 / 360 / 1,611 / 0 个张量条目。[40 层 × 256 个专家的 gate/up/down](https://github.com/vLLM-HUST/vllm-ascend-quant-hust/blob/3f1eb6aa4cae9251e337c87b908dcdc6fc9b0c8d/README.md#L114-L125)用 W4A8，30 个 GDN 层的 qkv/z/out 和 10 个全注意力层的 q/k/v 用 W8A8。另核 30 对合并投影和 7 组浮点保护范围。[单方案契约 1.1.0](https://github.com/vLLM-HUST/vllm-ascend-quant-hust/blob/3f1eb6aa4cae9251e337c87b908dcdc6fc9b0c8d/docs/artifacts/qwen35-w4a8-gdnw8a8-tp1-20261023.md#L58-L69)拒绝混合制品的 `prepare-runtime` 和 `export-contract`。`verify-artifact` 通过也不等于运行时扩展生效。
3. **核平滑变换。** 单独研究 ModelSlim `iter_smooth` 的 INT8 线时，对同源 BF16 和 INT8 制品用[源码 CLI](https://github.com/vLLM-HUST/vllm-ascend-quant-hust/blob/3f1eb6aa4cae9251e337c87b908dcdc6fc9b0c8d/src/ascend_quant_toolkit/cli.py#L327-L365)的 `build-smoothing --model "$BASE" --artifact "$ARTIFACT" --output "$FIT"`、`inspect-smoothing --attachment "$FIT"`，再用 `build-online-view` 检查覆盖。[因子回放](https://github.com/vLLM-HUST/vllm-ascend-quant-hust/blob/3f1eb6aa4cae9251e337c87b908dcdc6fc9b0c8d/src/ascend_quant_toolkit/attachment.py#L1-L24)对权重施加输入、输出通道因子，兼顾 norm 和合并别名。[负边界用例](https://github.com/vLLM-HUST/vllm-ascend-quant-hust/blob/3f1eb6aa4cae9251e337c87b908dcdc6fc9b0c8d/tests/test_attachment.py#L277-L294)把分母特意设为 128，全 −1 行要保住 −128，而 CLI 默认分母为 127。记录码字匹配率、scale 最大偏差及未覆盖层。不能把该附件当作上游在线 INT8 的默认校准流程。

</details>

### 分解专家误差

**第一处排查是参考值。** [组内 P1-3 探针](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/tech-outcomes-20261117/ascend-quant/data/results/gcy-547/p1-3/README.md#L3-L23)测的是 Qwen3.5-35B-A3B 专家链。[该组是专家 W4A8、GDN 保持 BF16 的对照线](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/tech-outcomes-20261117/ascend-quant/README.md#L178-L191)，区别于上方混精主制品。按[归档环境](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/tech-outcomes-20261117/ascend-quant/ENVIRONMENT.md#L19-L28)读单卡 910B3、CANN 9.1.0。2026-10-30 的[结果表](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/tech-outcomes-20261117/ascend-quant/data/results/gcy-547/p1-3/RESULT.md#L1-L40)用合成高斯、t3 重尾和加尖峰输入。每臂每分布取 9 层，每条记录含专家 0/64/128/192、每专家 32 token，共 54 条记录。

| 参考输出 | 固定或替换的量 | 比较量 |
| --- | --- | --- |
| B → A | BF16 原权重换成解量化权重，保持浮点激活与 FP32 参考乘法 | 权重舍入 |
| A → A2 → A2q | 先逐 token 量化再还原输入激活，再对 SwiGLU 中间量做理想的 INT8 编解码 | 输入异常值与中间编码的代价，A2 是探针变量名 |
| A2q → C | 换成真实打包、scale、`scale_bias` 和两级 GMM | 相同编码下的实现偏差。另算 C 对 B 才包含原始权重损失。 |

<details>
<summary>下载 54 条探针记录 · 对照摘要，复算六组分层均值</summary>

**CPU 复核。** 从[修正后的 probe_raw.jsonl](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/tech-outcomes-20261117/ascend-quant/data/results/gcy-547/p1-3/probe_raw.jsonl)下载原始文件到当前目录，按[公开校验清单](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/tech-outcomes-20261117/ascend-quant/SHA256SUMS#L100-L108)核验。归档将文件放在 `p1-3/` 根，旧说明中的 `out/` 是原工作目录。以下只用 Python 标准库，逐层等权平均链输出的相对 Frobenius 误差。各项分母不同，不能直接相加。

```python
import hashlib, json
from pathlib import Path
from statistics import mean
raw = Path("probe_raw.jsonl").read_bytes()
assert hashlib.sha256(raw).hexdigest() == "24dc2764ce2f114b997592accb694f9c7f97333dfd67d6f4d3bb1ddafd2a0157"
rows = [json.loads(s) for s in raw.splitlines()]
assert len(rows) == len({(r["arm"], r["dist"], r["layer"]) for r in rows}) == 54
keys = ["A_vs_B", "A2_vs_A", "A2q_vs_A2", "C_vs_A2q", "C_vs_B"]
for arm in ("w4a8", "w8a8"):
    for dist in ("gauss", "t3", "outlier"):
        part = [r for r in rows if (r["arm"], r["dist"]) == (arm, dist)]
        assert len(part) == 9
        print(arm, dist, *[round(mean(r["metrics"]["chain"][k]["rel_fro"]
                                    for r in part), 6) for k in keys])
```

| 输入与方案 | 权重 A/B | 输入激活 A2/A | 中间编码 A2q/A2 | 真实核 C/A2q | 相对 BF16 的 C/B |
| --- | ---: | ---: | ---: | ---: | ---: |
| 高斯 W4A8 | 0.194933 | 0.011430 | 0.016750 | 0.004224 | 0.195980 |
| 高斯 W8A8 | 0.015067 | 0.011470 | 0.017073 | 0.003721 | 0.025496 |
| 加尖峰 W4A8 | 0.195545 | 0.058120 | 0.017235 | 0.005113 | 0.204563 |

</details>

六组均值与[作者按臂和分布汇总](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/tech-outcomes-20261117/ascend-quant/data/results/gcy-547/p1-3/summary_by_arm_dist.csv)相符。高斯 W4A8 对同编码参考偏差约 0.42%，对原浮点链约 19.60%。若只检查前者，会漏掉主要误差。尖峰输入放大激活一项，下一步应换真实各层激活，先固定路由，再测 router 翻转、逐位置 ΔNLL 和配对任务分数。

**另有两个会造出假差异的细节。** [原探针](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/tech-outcomes-20261117/ascend-quant/data/results/gcy-547/p1-3/README.md#L73-L100)报告 GMM2 在该栈上改写了输入，测 GMM1 应先留副本，修正前的 `no_scale_bias.gmm1_C_vs_A2` 作废。`weight_assist_matrix` 不能传空。置零消融时，上述 W4A8 共 27 条记录的 `no_scale_bias.chain_C_vs_A2.rel_fro` 均值为 1.96194。保留 scale 而漏传补偿项会完全改变结论。[尝试从外部拟合补偿结构也失败](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/tech-outcomes-20261117/ascend-quant/data/results/gcy-547/p1-3/README.md#L38-L44)。

#### 同名算子怎样换实现

先锁定完整 OPP 和 TP2 宿主，在同一活跃专家数下比较 [A8W4 Compact](https://github.com/vLLM-HUST/vllm-ascend-quant-hust/blob/3f1eb6aa4cae9251e337c87b908dcdc6fc9b0c8d/a8w4_compact/README.md#L3-L32) 与原核，先过输出和尺度校验，再查时间线。若专家行数未对齐，或者切换 vendor 时遮掉其他算子，这轮计时没有可比性。

<details>
<summary>验证 Compact 是否生效 · NZ 顺序、空专家、描述符和 1,024 行边界</summary>

[A8W4 Compact](https://github.com/vLLM-HUST/vllm-ascend-quant-hust/blob/3f1eb6aa4cae9251e337c87b908dcdc6fc9b0c8d/a8w4_compact/README.md#L3-L32)缩短活跃专家描述符的扫描，项目标注的环境是 910B3、CANN 9.1、含对应插件的 HUST 宿主，Qwen3.5-35B-A3B W4A8/GDN-W8A8、双卡 TP2。先用 `a8w4-compact check` 核对宿主，按[安装与检查](https://github.com/vLLM-HUST/vllm-ascend-quant-hust/blob/3f1eb6aa4cae9251e337c87b908dcdc6fc9b0c8d/a8w4_compact/README.md#L33-L66)确认完整 vendor。只把单算子包放到 OPP 搜索路径首位会遮掉 GDN 等算子。固定上游组合缺少此插件时止于源码对照。

先核对[输入构造](https://github.com/vLLM-HUST/vllm-ascend-quant-hust/blob/3f1eb6aa4cae9251e337c87b908dcdc6fc9b0c8d/a8w4_compact/src/vllm_ascend_a8w4_compact/bundles/assets/validation/validate.py#L35-L60)。按 INT8 容器转 NZ，之后才 `view(torch.int32)`。若先改成 INT32 再转 NZ，分块也会随之改变。给算子传只含整块权重的单元素列表，按专家拆成多个元素会走不同路径。这个脚本使用合成尺度和零补偿，只检验两套实现是否一致，不验证真实制品的补偿是否正确。

**先固定逻辑设备号。** 进入 `a8w4-compact assets` 指向的 `validation/`，按可见卡映射设置 `DEV`，导出全新的 `A8W4_VALIDATE_DIR`，并给本轮取唯一的 `RUN_ID`。[验证器](https://github.com/vLLM-HUST/vllm-ascend-quant-hust/blob/3f1eb6aa4cae9251e337c87b908dcdc6fc9b0c8d/a8w4_compact/src/vllm_ascend_a8w4_compact/bundles/assets/validation/validate.py#L124-L136)默认从 `A8W4_VALIDATE_DEVICE` 取卡号，缺省 4。[探针](https://github.com/vLLM-HUST/vllm-ascend-quant-hust/blob/3f1eb6aa4cae9251e337c87b908dcdc6fc9b0c8d/a8w4_compact/src/vllm_ascend_a8w4_compact/bundles/assets/validation/probe_kernel.py#L34-L50)默认 0，独立使用 `--device`。两者都显式传同一值。

- 在独立进程按[原脚本](https://github.com/vLLM-HUST/vllm-ascend-quant-hust/blob/3f1eb6aa4cae9251e337c87b908dcdc6fc9b0c8d/a8w4_compact/src/vllm_ascend_a8w4_compact/bundles/assets/validation/validate.py#L1-L15)分别执行 `python validate.py run --device "$DEV" --tag stock` 和 `VLLM_ASCEND_A8W4_COMPACT=1 python validate.py run --device "$DEV" --tag compact`，第一臂清除该开关并恢复原 OPP。核实首次调用前实际加载的完整 OPP 和插件状态。[落盘的 `active`](https://github.com/vLLM-HUST/vllm-ascend-quant-hust/blob/3f1eb6aa4cae9251e337c87b908dcdc6fc9b0c8d/a8w4_compact/src/vllm_ascend_a8w4_compact/bundles/assets/validation/validate.py#L87-L100) 在计时之后求值，[探针初始化](https://github.com/vLLM-HUST/vllm-ascend-quant-hust/blob/3f1eb6aa4cae9251e337c87b908dcdc6fc9b0c8d/a8w4_compact/src/vllm_ascend_a8w4_compact/bundles/assets/validation/probe_kernel.py#L8-L12)只显式启用自定义算子，两者都要用实际加载路径和 trace 确认选核。`python validate.py compare --a stock --b compact` [只比较了 y 的位模式](https://github.com/vLLM-HUST/vllm-ascend-quant-hust/blob/3f1eb6aa4cae9251e337c87b908dcdc6fc9b0c8d/a8w4_compact/src/vllm_ascend_a8w4_compact/bundles/assets/validation/validate.py#L93-L120)，还要在 `A8W4_VALIDATE_DIR` 下用 NumPy 打开 `stock.npz`、`compact.npz` 为 `a`、`b`，另验 `np.array_equal(a["y_scale"].view(np.uint32), b["y_scale"].view(np.uint32))`，再核对解量化结果。这里比较的是脚本转成 FP32 后的数组。
- 每个条件分别执行 `A8W4_VALIDATE_T=24 A8W4_VALIDATE_ACTIVE=8 python probe_kernel.py --device "$DEV" --tag "stock8-${RUN_ID:?}" --iters 20`，用 `VLLM_ASCEND_A8W4_COMPACT=1` 和 `compact8-` 前缀重复，避免复用 `/tmp/a8w4_kprof_<tag>`，固定 E=256、K=2048、N=1024、type 1。再只改活跃专家数为 24，另取两个新 tag。[计数按整除构造](https://github.com/vLLM-HUST/vllm-ascend-quant-hust/blob/3f1eb6aa4cae9251e337c87b908dcdc6fc9b0c8d/a8w4_compact/src/vllm_ascend_a8w4_compact/bundles/assets/validation/probe_kernel.py#L14-L32)，若取 10，实际只分出 20 行。[10 次预热后采样](https://github.com/vLLM-HUST/vllm-ascend-quant-hust/blob/3f1eb6aa4cae9251e337c87b908dcdc6fc9b0c8d/a8w4_compact/src/vllm_ascend_a8w4_compact/bundles/assets/validation/probe_kernel.py#L44-L64)的匹配只查 `GroupedMatmul` 子串，需回到 trace 按 device 类别和迭代过滤。先对比 µs/核，再看真实路由下每步 MoE 与 TPOT。核对[历史 TP2 报告](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/qwen35-w4a8-gdnw8a8-tp2-20261030/README.md#L32-L36)的开关，这一轮 Compact 未开启，不能拿曲线替代对照。
- 追[描述符生成](https://github.com/vLLM-HUST/vllm-ascend-quant-hust/blob/3f1eb6aa4cae9251e337c87b908dcdc6fc9b0c8d/a8w4_compact/src/vllm_ascend_a8w4_compact/bundles/assets/kernel/op_kernel/grouped_matmul_swiglu_quant_v2_a8w4_msd_pipeline.h#L145-L211)时，检查单个 AIV 核把分组表搬到 UB，跳过空专家，写出活跃 ID 和累计行数。E=256 时需 `(2E+2)×4=2056 B`。[后处理二分查找](https://github.com/vLLM-HUST/vllm-ascend-quant-hust/blob/3f1eb6aa4cae9251e337c87b908dcdc6fc9b0c8d/a8w4_compact/src/vllm_ascend_a8w4_compact/bundles/assets/kernel/op_kernel/grouped_matmul_swiglu_quant_v2_a8w4_msd_post.h#L261-L305)要求只切一次工作区、描述符放得下，且分组总行数 M [不超过 1,024](https://github.com/vLLM-HUST/vllm-ascend-quant-hust/blob/3f1eb6aa4cae9251e337c87b908dcdc6fc9b0c8d/a8w4_compact/src/vllm_ascend_a8w4_compact/bundles/assets/kernel/op_kernel/grouped_matmul_swiglu_quant_v2_utils.h#L64-L66)。固定 8 个活跃专家，在有效形状内把 `A8W4_VALIDATE_T` 从 1,024 改为 1,032，观察后处理是否回到原扫描。用同一 M 下 stock/compact 的差值判断，不能直接相减两个 M 的耗时。不要使用[不支持 TP2 的早期补丁](https://github.com/vLLM-HUST/vllm-ascend-quant-hust/blob/3f1eb6aa4cae9251e337c87b908dcdc6fc9b0c8d/a8w4_compact/README.md#L83-L91)。

</details>

### 按请求、批次和算子查时间

用 [vLLM-HUST Profiling](https://github.com/vLLM-HUST/vllm-hust-profiling/blob/4a0dfbfd33779b03db6998350825ad7ff889789e/README.md) 拆解请求排队和 decode 批次执行。前者变长先查准入，后者变长再对齐活跃行数和 NPU 任务。同一组三个样本 `[1,2,100]`，两种 p99 算法会给出 2 和 98.04。

<details>
<summary>对齐请求、批次和设备热点 · 预检、脚本差异、CSV 与分位数复算</summary>

[vLLM-HUST Profiling](https://github.com/vLLM-HUST/vllm-hust-profiling/blob/4a0dfbfd33779b03db6998350825ad7ff889789e/README.md) 适合把排队、框架与模型执行分开。它依赖 msServiceProfiler，和上文 torch profiler 分轮做。先在兼容容器取源码并按仓库配置路径，显式导出 `DEVICE`、`PORT`、全新的 `ROOT_DIR` 和 `VLLM_ROOT`、`VLLM_ASCEND_ROOT` 两个源码目录。[预检查](https://github.com/vLLM-HUST/vllm-hust-profiling/blob/4a0dfbfd33779b03db6998350825ad7ff889789e/scripts/check_environment.sh#L22-L43)还会检查 14B/7B、两种数据集、`ms_service_profiler` 与 `msguard`，默认只记当前 HEAD。另查[脚本加载的 CANN 与符号表](https://github.com/vLLM-HUST/vllm-hust-profiling/blob/4a0dfbfd33779b03db6998350825ad7ff889789e/scripts/run_msserviceprofiler.sh#L69-L101)。若存在旧 9.0.0 环境，脚本可能再次加载它，须排除版本混用并指定匹配的 `PROFILING_SYMBOLS_PATH`。下面是单臂诊断模板。

在 Profiling 仓库的独立副本中，先按[组织实验的观测条件](../benchmarking-analysis/platform.md#组织实验的观测条件)下「打通服务采集与调度身份」保存 `read_random.py`，在 `scripts/run_msserviceprofiler.sh` 的 `BENCH_ARGS` 中给 `--save-result` 同行加 `--save-detailed` 并记录差异。在采集终端重新设置本臂的 `CKPT`，前面服务脚本中的变量不会自动传过来。空值会让[路径脚本](https://github.com/vLLM-HUST/vllm-hust-profiling/blob/4a0dfbfd33779b03db6998350825ad7ff889789e/config/paths.env#L32-L37)另找默认 14B 模型。核实 `DEVICE` 与两个可见卡环境变量映射到同一张获分配的卡，确认以下绑核设置受支持。

```bash
export VLLM_COMMIT=5df63a7203cdb9328d824a27b682e77c7b9928be
export VLLM_ASCEND_COMMIT=24487f4f48ee99cf45d86d1c504e645549b8c1ef
: "${ROOT_DIR:?请指定全新采集目录}" "${DEVICE:?请指定分配的卡}" "${PORT:?请指定空闲端口}"
export ROOT_DIR DEVICE PORT
export VLLM_USE_RUST_BENCH=0 PYTHONHASHSEED=0
export HOST=127.0.0.1 MODEL_14B="${CKPT:?请在此终端指定本臂模型目录}"
export ADDITIONAL_CONFIG='{"enable_cpu_binding":false}'
test -d "$MODEL_14B" && test ! -e "$ROOT_DIR" &&
  bash scripts/check_environment.sh &&
  SCENARIO_FILTER=random-online MODE_FILTER=true RANDOM_PROMPTS=32 RANDOM_REQUEST_RATE=1 \
    bash scripts/run_profiling.sh &&
  python3 read_random.py true
```

- [场景脚本](https://github.com/vLLM-HUST/vllm-hust-profiling/blob/4a0dfbfd33779b03db6998350825ad7ff889789e/scripts/run_profiling.sh#L58-L88)会跳过已有结果，TP1、eager、1 req/s、随机 1,024 入 / 256 出、最长 4,096、最多 8 条序列。[服务命令](https://github.com/vLLM-HUST/vllm-hust-profiling/blob/4a0dfbfd33779b03db6998350825ad7ff889789e/scripts/run_msserviceprofiler.sh#L177-L196)未加 `--quantization ascend`，[客户端](https://github.com/vLLM-HUST/vllm-hust-profiling/blob/4a0dfbfd33779b03db6998350825ad7ff889789e/scripts/run_msserviceprofiler.sh#L232-L249)使用制品自身 tokenizer，默认没指定 `--temperature 0`。先用可自动识别且 tokenizer 相同的制品，核实实际输出长度。跑 ModelSlim 或需要锁定 KV 预算时，按前面模板对齐参数并记录脚本差异。宿主符号变更导致采集不到事件时，以缺测处理。
- 在[解析结果](https://github.com/vLLM-HUST/vllm-hust-profiling/blob/4a0dfbfd33779b03db6998350825ad7ff889789e/scripts/analyze_top10.py#L179-L209)对齐 `queue_p95_ms`、`decode_model_exec_p95_ms` 和 `model_exec_max_ms`。[原数据](https://github.com/vLLM-HUST/vllm-hust-profiling/blob/4a0dfbfd33779b03db6998350825ad7ff889789e/scripts/analyze_top10.py#L130-L165)来自请求、批次 CSV 与 profiler.db。若只有排队增大，先看准入和有效批量。若 decode 执行变慢，再对齐实际活跃行数与 NPU 时间线，定位量化、搬运或乘法。`eager-ab-comparison` 按[同场景不同 eager](https://github.com/vLLM-HUST/vllm-hust-profiling/blob/4a0dfbfd33779b03db6998350825ad7ff889789e/scripts/analyze_top10.py#L227-L243)配对，此处单臂 `pairs` 为空。分别保存两种权重的标准输出，比较 `rows` 中相同模式的记录。只有全场景流程才在此基础上另写 `metrics-all-runs.json` 等报表。
- **CPU 复核统计口径。** 在该仓库根运行下面的合成例子。[组内脚本](https://github.com/vLLM-HUST/vllm-hust-profiling/blob/4a0dfbfd33779b03db6998350825ad7ff889789e/scripts/analyze_top10.py#L58-L62)的 CSV 和 slice 分位数取排序后 `floor(p×(n−1))` 的样本，[固定版 vllm bench serve](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L753-L777)用 NumPy 插值。相同的三项输入给出 2 与约 98.04。脚本从 benchmark JSON 直接读入的 p99 不重算。比较时对齐数据源、样本集合与算法。

```python
import numpy as np
from scripts.analyze_top10 import summarize
x = [1., 2., 100.]
print(summarize(x)["p99"], np.percentile(x, 99))
```

</details>

### 容量与质量复验

**把节省的权重空间让给 KV，服务会发生什么变化？** 在单卡 910B3 的 SWE 前缀复用记录里，固定 18.85 GiB 后两组速率接近。把混精的池扩大后，900 秒内完成的请求更多，最长已见 prompt 也从 40,244 增至 59,957 token。工作量随会话推进改变，无法从这组结果单独估计乘法加速。

| 配方与 KV 预算 | 窗内输出 token | token/s/卡 | 窗内完成 | 窗后排空时间 |
| --- | ---: | ---: | ---: | ---: |
| [W8A8 · 18.85 GiB](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/tech-outcomes-20261117/ascend-quant/data/results/perf/w8a8-18.85g/c16/summary.json#L1-L42) | 185,019 | 205.58 | 351 | 63.02 s |
| [混精 · 18.85 GiB](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/tech-outcomes-20261117/ascend-quant/data/results/perf/w4a8gdn-18.85g/c16/summary.json#L1-L42) | 183,054 | 203.39 | 350 | 75.65 s |
| [混精 · 33.49 GiB](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/tech-outcomes-20261117/ascend-quant/data/results/perf/w4a8gdn-33.49g/c16/summary.json#L1-L42) | 364,332 | 404.81 | 608 | 73.09 s |

三组并发 16，均有 16 个请求在截止后完成。只算窗内到达的 token，跨窗请求的前半段也算，分母固定 900 秒。逐一核对[第一组](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/tech-outcomes-20261117/ascend-quant/data/results/perf/w8a8-18.85g/c16/config.json#L79-L115)、[第二组](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/tech-outcomes-20261117/ascend-quant/data/results/perf/w4a8gdn-18.85g/c16/config.json#L79-L115)、[第三组](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/tech-outcomes-20261117/ascend-quant/data/results/perf/w4a8gdn-33.49g/c16/config.json#L79-L117)，可见设备编号为 0、0、1。大池按制品字节差估预算，复测应固定物理卡、实测常驻与峰值、重置缓存并交错运行。

<details>
<summary>重跑容量对照 · 版本、前缀复用、MTP、900 秒窗口与排空</summary>

**把 SWE 的 900 秒和质量测试分开跑。** 上表的[容量组](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/qwen35-w4a8-gdnw8a8-tp1-20261023/README.md#L18-L30)用单 910B3、TP1、无 EP、BF16 KV、真实 MTP2、前缀复用、`max-model-len=262144`。vLLM `f18cf803c`、Ascend `74f0c0a27`、CANN 9.1.0、torch 2.13.0+cpu、torch_npu 2.13.0.rc1，含[三个本地改动](https://github.com/vLLM-HUST/vllm-ascend-quant-hust/blob/3f1eb6aa4cae9251e337c87b908dcdc6fc9b0c8d/README.md#L160-L170)。请求 FULL，实际降到 FULL_DECODE_ONLY。同一服务按 C1 → C16 连跑，不重置前缀缓存。单档只观测一次。重建时分两问。

- **精度改变后同负载有无变化？** 同一 `prepared/qwen35.json`（摘要 `ac1fbf98…`），[同 KV 组](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/tech-outcomes-20261117/ascend-quant/README.md#L98-L140)两臂固定 `--kv-cache-memory-bytes 20242376704`、util 0.95、seed 0、1 卡。每档另做 60 s 资格检查，正式 900 s。同步记录实际活跃数、命中 token、抢占、队列和 MTP 接受长度。原 C16 差约 1.1%，单次结果不足以判快慢。[19.22 GiB 补测](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/tech-outcomes-20261117/ascend-quant/README.md#L160-L176)各档方向也不一致。
- **释放的空间能多接多少？** 用同一混精制品把 KV 调到 35,956,596,497 B，重跑同档。历史客户端是 `6861242d`。新实验按[当前客户端 prepare/run](https://github.com/vLLM-HUST/swe-prefix-reuse/blob/ef43ced21e870e2faa1122f89f831ddf39443bf6/README.md#L14-L53)准备同 tokenizer、`--max-context 262144` 和服务清单，参照[历史命令](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/tech-outcomes-20261117/ascend-quant/README.md#L386-L401)设置 `--concurrency 16 --duration 900 --chips 1 --seed 0`。它要求流式返回 token ID 和最终 usage，[每次会话用新 cache_salt](https://github.com/vLLM-HUST/swe-prefix-reuse/blob/ef43ced21e870e2faa1122f89f831ddf39443bf6/README.md#L108-L124)，只在会话内部复用。按[流式分片到达时刻](https://github.com/vLLM-HUST/swe-prefix-reuse/blob/ef43ced21e870e2faa1122f89f831ddf39443bf6/src/swe_prefix_reuse/runner.py#L28-L74)算窗内 output tok/s/卡，另报排空，核实实际覆盖的最大轮数与长度。换当前客户端后重测两臂。

</details>

**同卡混精净少 39 题，实际有 1,039 道题的正误改变。** 对 12,032 题逐 ID 复算，W8A8 → 混精为 9,026 题都对、1,967 题都错、539 题由对转错、500 题由错转对。无效答案 53 → 56，长度截止 1,531 → 1,538，均留在分母。另一条 GDN 浮点 W4A8 → 混精丢 518 题、补回 449 题。[对照原配对表](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/tech-outcomes-20261117/ascend-quant/data/results/mmlu/analysis/pair-analysis.json#L55-L82)

<details>
<summary>离线复算质量 · 检查 SHA-256、逐题翻转与 WikiText-2 有效位置</summary>

**质量从总 NLL 和逐题翻转读。** [W8A8](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/tech-outcomes-20261117/ascend-quant/data/results/ppl/ppl_w8a8_tp1_20261113T101838Z.json#L4-L12)与[混精](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/tech-outcomes-20261117/ascend-quant/data/results/ppl/ppl_w8a8nr_tp1_20261113T101838Z.json#L4-L12)的单卡 TP1 WikiText-2 JSON 都是 297,053 个原始 token、298 个分块、零失败。CPU 复核 `per_chunk` 第三列，297 块各计 999 个预测位置，尾块 52 个，共 296,755 个。用 `exp(nll_sum / tokens)` 得 7.1785 与 7.4009，不能平均各块 PPL。[TP2 的混精结果另列](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/tech-outcomes-20261117/ascend-quant/README.md#L213-L226)，单卡放不下 BF16 原权重。

同项目[任务配置](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/tech-outcomes-20261117/ascend-quant/ENVIRONMENT.md#L31-L37)为 MMLU-Pro 全 12,032 题、并发 16、temperature 0、seed 17、最大输出 2,048、32K 上下文、关 APC/MTP、无重试。[作者配对表](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/tech-outcomes-20261117/ascend-quant/README.md#L245-L264)中，单 910B3 TP1 的官方 W8A8、专家 W4A8 且 GDN 浮点、混精主制品分别答对 9,565、9,595、9,526 题。BF16 的 9,609 题来自双卡 TP2。混精相对同卡 W8A8 少 39 题，作者配对差 −0.324 个百分点，95% 区间 −0.849 至 +0.201。对 GDN 浮点的 W4A8 少 69 题，区间 −1.080 至 −0.067。配方不同，定位 GDN 单项损失还要在同一制品上逐个投影回退。

在 [校验清单](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/tech-outcomes-20261117/ascend-quant/SHA256SUMS#L221-L233) 所在目录 `reports/tech-outcomes-20261117/ascend-quant/` 用 Python 3 运行。`w8a8nr` 对应混精主制品。先打印无效与达上限计数，再打印从对照臂到混精臂的四格表和百分点差，最后重算两臂 PPL。分块 NLL 有小数舍入，允许每块半个末位误差。题号、类别、标准答案与 prompt 长度相同仍不足以证明逐 token 输入相同。

```python
import csv, hashlib, json, math
from collections import Counter
from pathlib import Path

expected = {p: h for h, p in (s.split(maxsplit=1) for s in Path("SHA256SUMS").read_text().splitlines())}
def check(p):
    assert hashlib.sha256(p.read_bytes()).hexdigest() == expected[str(p)]
    return p

def rows(arm):
    p = check(Path("data/results/mmlu") / arm / "per-case-outcomes.csv")
    with p.open(encoding="utf-8", newline="") as f:
        items = list(csv.DictReader(f))
    by_id = {r["case_id"]: r for r in items}
    assert len(by_id) == len(items) == 12032
    assert all(r["transport_success"] == "1" and r["correct"] in ("0", "1") for r in items)
    print(arm, sum(r["valid"] == "0" for r in items), sum(r["finish_reason"] == "length" for r in items))
    return by_id

b = rows("w8a8nr")
for arm in ("w8a8", "w4a8gcy"):
    a = rows(arm)
    assert a.keys() == b.keys()
    assert all(a[i][k] == b[i][k] for i in a for k in ("category", "gold", "prompt_tokens"))
    pairs = Counter((int(a[i]["correct"]), int(b[i]["correct"])) for i in a)
    print(arm, pairs, 100 * (pairs[0,1] - pairs[1,0]) / len(a))

for arm in ("w8a8", "w8a8nr"):
    d = json.loads(check(Path(f"data/results/ppl/ppl_{arm}_tp1_20261113T101838Z.json")).read_text())
    assert not d["failed_chunks"] and len(d["per_chunk"]) == 298
    assert sum(t for _, _, t in d["per_chunk"]) == d["tokens"] == 296755
    assert abs(math.fsum(v for _, v, _ in d["per_chunk"]) - d["nll_sum"]) < .00015
    print(arm, math.exp(d["nll_sum"] / d["tokens"]))
```

</details>

<details>
<summary>用公开客户端测新制品 · 一份冻结计划，冒烟与全量各用独立目录</summary>

新实验可用[hust-eval-mmlu-pro](https://github.com/vLLM-HUST/hust-eval-client-mmlu-pro/blob/29b244894d9529012032e8510e38b6ea87dc6151/README.md#L68-L103)依次 `prepare` 固化计划、`receipt` 记录冒烟服务、`run --limit 20` 冒烟，重启后换独立目录重做 `receipt`，跑完整计划，再 `summary`。检查[实传并发和偏离项](https://github.com/vLLM-HUST/hust-eval-client-mmlu-pro/blob/29b244894d9529012032e8510e38b6ea87dc6151/src/hust_eval_mmlu_pro/mmlu_pro/run.py#L80-L117)。`materialize --sample 200` 是另一个吞吐子集，不能替换全量计分。即使固定 seed 也应做[重复运行](https://github.com/vLLM-HUST/hust-eval-client-mmlu-pro/blob/29b244894d9529012032e8510e38b6ea87dc6151/README.md#L147-L156)。

使用[客户端参数](https://github.com/vLLM-HUST/hust-eval-client-mmlu-pro/blob/29b244894d9529012032e8510e38b6ea87dc6151/src/hust_eval_mmlu_pro/cli.py#L143-L179)和[汇总入口](https://github.com/vLLM-HUST/hust-eval-client-mmlu-pro/blob/29b244894d9529012032e8510e38b6ea87dc6151/src/hust_eval_mmlu_pro/cli.py#L206-L212)。安装该提交的客户端及数据依赖，`ASSETS` 指向校验过的两个 parquet，`REF` 指向固定版 MMLU-Pro 仓库，`BASE` 给出相同 tokenizer 与对话模板。历史轮要求 32K 上下文、最大输出 2,048、并发 16，关闭 APC 与 MTP。先按所测模型配置独立服务，勿沿用前面的 4,096 长度和 4 序列上限。

**按服务进程留证。** 每臂设置 `SMOKE`、`RUN` 为两个不同的新目录，在各目录留本次启动日志 `server.log` 和实际启动参数 `argv.json`（JSON 字符串数组，勿含凭据）。`PROFILE` 指向目录外按本臂填写的期望配置，参照[示例 profile 与参数](https://github.com/vLLM-HUST/hust-eval-client-mmlu-pro/blob/29b244894d9529012032e8510e38b6ea87dc6151/README.md#L71-L88)。[同目录不能重复采集](https://github.com/vLLM-HUST/hust-eval-client-mmlu-pro/blob/29b244894d9529012032e8510e38b6ea87dc6151/src/hust_eval_mmlu_pro/receipt.py#L44-L79)，若不传 `--profile`，只记录服务信息，不生成 `receipt/effective.json`。每次检查该文件的差异和未验证项，尤其是模型、量化、缓存、并发和上下文。用[核对函数](https://github.com/vLLM-HUST/hust-eval-client-mmlu-pro/blob/29b244894d9529012032e8510e38b6ea87dc6151/src/hust_eval_mmlu_pro/config_check.py#L179-L235)测 `max_num_seqs=16`，没有日志和参数时得到 `ok=true` 且该项在 `unverified` 内。仅传值 16 的启动参数，变为 `argv_only`。参数改为 8 则 `ok=false`。另核服务实际生效值，核对通过后再发请求。

```bash
# 只在第一轮制备一次，PLAN 指向尚不存在的目录
hust-eval-mmlu-pro mmlu-pro prepare --assets "$ASSETS" --model-path "$BASE" \
  --reference "$REF" --output "$PLAN"

# 冒烟服务就绪后，在同一 Bash 终端分步执行
URL=http://127.0.0.1:8000
args=(--plan "$PLAN" --base-url "$URL" --served-model qtest --concurrency 16 --expected-concurrency 16)
capture() {
  hust-eval-mmlu-pro receipt --run-dir "${1:?}" --base-url "$URL" \
    --profile "${PROFILE:?}" --startup-log "$1/server.log" --server-argv "$1/argv.json"
}
capture "$SMOKE"
```

检查冒烟回执，确认服务名 `qtest` 和各项参数与本臂配置一致后运行。

```bash
hust-eval-mmlu-pro mmlu-pro run "${args[@]}" --output "$SMOKE/smoke" --limit 20
```

冒烟通过后，在服务端停止本次进程，按相同配置冷启动，重新保存日志和参数到 `RUN`。等服务就绪，在刚才的客户端终端继续。

```bash
test "${SMOKE:?}" != "${RUN:?}" && capture "$RUN"
```

检查全量回执，并与冒烟轮对照。旧目录、错误服务或回执不完整都先停下排查。

```bash
hust-eval-mmlu-pro mmlu-pro run "${args[@]}" --output "$RUN/all"
```

核对退出状态和下方的全量清单，再汇总。

```bash
hust-eval-mmlu-pro mmlu-pro summary --plan "$PLAN" --accuracy-dir "$RUN/all"
```

先对照 `cases.json` 和 `contract.json`。[计划冻结 token ID](https://github.com/vLLM-HUST/hust-eval-client-mmlu-pro/blob/29b244894d9529012032e8510e38b6ea87dc6151/src/hust_eval_mmlu_pro/mmlu_pro/plan.py#L78-L104)，[运行前校验计分器、摘要和题号](https://github.com/vLLM-HUST/hust-eval-client-mmlu-pro/blob/29b244894d9529012032e8510e38b6ea87dc6151/src/hust_eval_mmlu_pro/mmlu_pro/plan.py#L214-L226)。用 `case_id`、`prompt_sha256` 连接各臂 `results.json`，再对照传输状态、停止原因、原答和判分。有传输失败时，客户端可[先写出完整结果](https://github.com/vLLM-HUST/hust-eval-client-mmlu-pro/blob/29b244894d9529012032e8510e38b6ea87dc6151/src/hust_eval_mmlu_pro/mmlu_pro/run.py#L153-L168)，再[以非零状态退出](https://github.com/vLLM-HUST/hust-eval-client-mmlu-pro/blob/29b244894d9529012032e8510e38b6ea87dc6151/src/hust_eval_mmlu_pro/cli.py#L66-L72)。核齐所有计划题号，保留失败及其对分数的影响。缺结果的中断轮不能当作全量。先定可接受的质量降幅，再结合区间判断。

</details>

<details>
<summary>判分客户端的成功条件 · 缺少流结束标记时重放三条合成响应</summary>

这版[公开客户端](https://github.com/vLLM-HUST/hust-eval-client-mmlu-pro/blob/29b244894d9529012032e8510e38b6ea87dc6151/src/hust_eval_mmlu_pro/mmlu_pro/run.py#L32-L77)把首段非空文本时间记作 TTFT，与前面 vLLM bench 的首个非空 choices 定义不同。正常结束读取时，它用 `finish_reason` 判成功。例如[读取循环](https://github.com/vLLM-HUST/hust-eval-client-mmlu-pro/blob/29b244894d9529012032e8510e38b6ea87dc6151/src/hust_eval_mmlu_pro/mmlu_pro/run.py#L48-L70)收到 stop 后再收到仅含 `error` 的 JSON，仍可能返回成功。每次尝试另存原始流，核对同一非空响应 ID、无错误帧、唯一合法结束原因、最后一包 usage 与输入输出计数、末尾恰一条 `[DONE]`。缺失、重复或矛盾均单列，失败留在原计划分母。

在客户端源码根执行以下 CPU 测试。只替换 HTTP 响应，未调用模型或服务。

```bash
PYTHONPATH=src python3 -B - <<'PY'
import json
from io import BytesIO
from unittest.mock import patch
from hust_eval_mmlu_pro.mmlu_pro.run import one_request, _OPENER

case = dict(case_id="t", prompt=[12], prompt_sha256="dummy", prompt_tokens=1,
            max_tokens=8, ignore_eos=False)
for finish, done in (("stop", False), (None, True), ("stop", True)):
    line = json.dumps({"choices": [{"text": "B", "finish_reason": finish}]})
    stream = "data: " + line + "\n\n" + ("data: [DONE]\n\n" if done else "")
    with patch.object(_OPENER, "open", return_value=BytesIO(stream.encode())):
        r = one_request("http://localhost", "test", case, dict(seed=17, temperature=0), 1)
    print(finish, done, r["success"], "usage" in r)
PY
```

依次打印结束原因、是否带 `[DONE]`、客户端是否判成功、是否收到 usage。实测第一条有 stop、无结束标记仍成功，第二条只有结束标记却失败，第三条两者都有仍可缺 usage。这里检验新客户端的判据，不能反推下节历史流的完整性。

</details>

### 复算服务结果

**输出 tok/s 上升，同一批题更快做完了吗？** 沿 [SAGE 的服务收益分析](https://workbench.sage.org.ai/#/topics/kv-quantization?view=analysis&problem=serving-benefit#kv-ascend-results) 查[独立插件实测](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/e69953fca8e229f2a40f876d9a65e7ac72795a7d/reports/tech-outcomes-20261117/quantized-kv-cache/quick-test-20261116/README.md#L41-L53)。Qwen3.5-35B-A3B BF16 权重，双 910B2、TP2、`FULL_DECODE_ONLY`、关闭前缀缓存。两组均按默认 BF16 KV → 动态 INT8 KV 列出。诊断进程另验 INT8 attention。宿主含本地修改，复现还需归档的差异。

- **允许 EOS。** [MMLU-Pro 固定 200 题](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/e69953fca8e229f2a40f876d9a65e7ac72795a7d/reports/tech-outcomes-20261117/quantized-kv-cache/quick-test-20261116/README.md#L15-L38)各跑一轮，正确 142 → 145 题，[逐题配对](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/e69953fca8e229f2a40f876d9a65e7ac72795a7d/reports/tech-outcomes-20261117/quantized-kv-cache/quick-test-20261116/quality-pairs.json)有 21 题由对转错、24 题由错转对。输出 689,141 → 705,836 token，输出速率 1,029.12 → 1,051.53 tok/s（+2.18%）。输出量增加 2.42%，从首次提交到最后完成的时间也由 669.64 增至 671.25 s（+0.24%），平均 TTFT 23.65 → 29.26 s。不能据此判质量等价。
- **固定输出。** [并发 8 的合成文本](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/e69953fca8e229f2a40f876d9a65e7ac72795a7d/reports/tech-outcomes-20261117/quantized-kv-cache/quick-test-20261116/README.md#L55-L83)，预热 60 s、准入 300 s，计入排空。每请求输出 512 token，输入 4,096 / 16,384 token 时输出速率分别下降 3.96% / 12.02%。启动日志的 KV 容量 1,293,312 → 2,305,832 token，不能推出达标并发或 HBM 节省。取得完整归档目录和分片后，可用 `python verify.py` 离线复算。

两臂均对 121 题、均错 34 题。请求速率 0.298667 → 0.297953 req/s。[两臂各 21 条达上限，越界答案 4 → 1](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/tech-outcomes-20261117/quantized-kv-cache/quick-test-20261116/README.md#L24-L39)，均保留在分母。配对准确率差近似 95% 区间为 −5.09 至 +8.09 个百分点。未预设等价界限，不显著不能证明等价。

<details>
<summary>离线复算 200 题 · 小文件查分母，64 个分片从原始流重建</summary>

**CPU 复核逐题配对。** 下载上方 `quality-pairs.json`，下列分母取自[原批次墙钟](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/tech-outcomes-20261117/quantized-kv-cache/quick-test-20261116/README.md#L13-L30)。这只复核已发布判分、输出量和速率。若要从原始流重建时间戳与判分，按[完整验证说明](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/tech-outcomes-20261117/quantized-kv-cache/quick-test-20261116/README.md#L73-L85)取得 64 个分片后运行独立验证器。

```python
import json
from collections import Counter
from statistics import mean
with open("quality-pairs.json", encoding="utf-8") as f:
    rows = json.load(f)
assert len(rows) == len({r["case_id"] for r in rows}) == 200
assert all(r[a]["success"] for r in rows for a in ("B0", "B1"))
print(Counter((r["B0"]["correct"], r["B1"]["correct"]) for r in rows))
for arm, seconds in (("B0", 669.6414255071431), ("B1", 671.2478602509946)):
    out = sum(r[arm]["output_tokens"] for r in rows)
    print(arm, out, round(out / seconds, 2), round(len(rows) / seconds, 6),
          round(mean(r[arm]["ttft_s"] for r in rows), 2))
```

本次在 `reports/tech-outcomes-20261117/quantized-kv-cache/quick-test-20261116/` 执行 `python3 -B verify.py`（Python 3.12，不加 `--write`）。先[逐片验哈希、合并归档并核对 1,700 个成员](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/tech-outcomes-20261117/quantized-kv-cache/quick-test-20261116/verify.py#L352-L387)，再[核验每题原始事件流](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/tech-outcomes-20261117/quantized-kv-cache/quick-test-20261116/verify.py#L169-L202)和[定长两阶段请求](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/tech-outcomes-20261117/quantized-kv-cache/quick-test-20261116/verify.py#L252-L291)，最后[比对两份派生 JSON](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/tech-outcomes-20261117/quantized-kv-cache/quick-test-20261116/verify.py#L388-L405)，均通过。重算的请求/s 下降约 0.24%，平均 TTFT 增约 23.71%。

</details>

<details>
<summary>保留实验限制和负结果 · 未隔离缓存、HBM 误列、撤回数据与拒绝分派</summary>

- [该轮实机条件](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/tech-outcomes-20261117/quantized-kv-cache/quick-test-20261116/README.md#L41-L53)为 32,768 上下文、每步最多 2,048 token、最多 200 条序列、util 0.80、chunked prefill、temperature 0、seed 0、最多生成 8,192 token。B1 先跑，B0 后跑，编译缓存未隔离。此轮插件 `0136fde`、vLLM `4f61604`、Ascend `e5870e6`，后两者含改动，另有四个未归档测试文件。不能把 200 当作实测活跃并发。另测的合成固定长度组中，`C8` 指客户端并发 8。按[formal 字段](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/tech-outcomes-20261117/quantized-kv-cache/quick-test-20261116/audited-results.json)的 `accepted_output_tokens / batch_wall_s` 复算。4,096 输入时为 48,128/323.910 → 45,056/315.733，16,384 输入时为 32,768/314.807 → 28,672/313.099，单位为 token/秒，分母含排空。[原报告 HBM=0](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/tech-outcomes-20261117/quantized-kv-cache/quick-test-20261116/README.md#L57-L63)源自列匹配失败，不能作为实测值。[采样缺口](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/tech-outcomes-20261117/quantized-kv-cache/quick-test-20261116/README.md#L64-L71)和生成量差异使峰值不能作为配对 HBM 证据。
- [旧长上下文增幅已撤回](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/tech-outcomes-20261117/quantized-kv-cache/README.md#L3-L19)。[R10 的 3,072 修订版](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/website-publication/data/ecosystem.json#L1753-L1756)只在 4K/16K/32K 六格测组件，另一个单卡回放仅有 3 次 API 功能请求。[Adaptive 项](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/website-publication/data/ecosystem.json#L1087-L1095)在 Python 3.10/3.12/3.14 验到包发现。要继续，先在独立诊断进程确认运行中的 KV dtype、有效校准槽、图回放尺度地址和 attention 调用。缺宿主接口时记录拒绝，不用上游静态 C8 代跑动态插件。

</details>

### 状态回退

**先问哪一份状态仍然有效。** IntelliStream 的历史 INT8 KV 即使只改首层或末层，第 3 个 greedy token 仍由 536 变成 264，未进在线计时。当前审计路径只估字节，未验证管理器激活。GDN 的 `shadow` 可丢副本，`replace` 不更新 dense，仍有编码槽时整体切回会读旧值，必须拒绝。

<details>
<summary>IntelliStream · 审计字节、错误注入与三 token 失败记录</summary>

**IntelliStream 的 INT8 候选为什么没有在线曲线？** 从[仓库根](https://github.com/intellistream/stateaxis-identity-bound-int8-kv/blob/cd13f29ed74577a5708e04c92fc68e916d8d1d41/README.md#L8-L33)执行 `sha256sum --check evidence/historical-real-npu-accuracy-gate/SHA256SUMS`，本次 7 份记录通过。另跑 `PYTHONPATH=src python -m pytest -q tests/test_mod_metadata.py` 通过 1 项。当前包索引未找到[整套测试要求的 `vllm-hust-ext>=0.3,<0.4`](https://github.com/intellistream/stateaxis-identity-bound-int8-kv/blob/cd13f29ed74577a5708e04c92fc68e916d8d1d41/pyproject.toml#L14-L15)，未验证管理器激活或整套测试。用下列 CPU 片段对照[字节与禁止分派测试](https://github.com/intellistream/stateaxis-identity-bound-int8-kv/blob/cd13f29ed74577a5708e04c92fc68e916d8d1d41/tests/test_manifest.py#L25-L37)。48 层、8 个 KV 头、头维 128，K/V 对称逐层逐通道 BF16 scale。每个独立状态的尺度另占 196,608 B。128 token 的结果为 25,165,824 与 12,779,520 B。这里没有测设备分配。

```bash
PYTHONPATH=src python - <<'PY'
from stateaxis_identity_bound_int8_kv import IdentityBoundInt8KvConfig, identity_bound_int8_kv
cfg = identity_bound_int8_kv()
assert cfg.audit_only and not cfg.protocol_dispatch
assert cfg.projected_cache_bytes(128) == (25_165_824, 12_779_520)
print(cfg.projected_cache_bytes(128))
for op in (lambda: IdentityBoundInt8KvConfig(protocol_dispatch=True),
           lambda: cfg.projected_cache_bytes(0)):
    try:
        op()
    except ValueError:
        continue
    raise AssertionError("accepted invalid configuration")
PY
```

[V213–217 的失败链](https://github.com/intellistream/stateaxis-identity-bound-int8-kv/blob/cd13f29ed74577a5708e04c92fc68e916d8d1d41/evidence/ISSUE14_INT8_KV_CLOSURE.md#L11-L23)从整模缩到单层，七档全局 scale 倍数 0.5–1.25 仍无法恢复，GQA + NZ 下 FIAS V3 在 tiling 阶段拒绝 key offset（ACLNN 561002）。[只量化第 14 至 33 层的原始审计](https://github.com/intellistream/stateaxis-identity-bound-int8-kv/blob/cd13f29ed74577a5708e04c92fc68e916d8d1d41/evidence/historical-real-npu-accuracy-gate/qwen14b_middle_hybrid_kv_v217_audit.json#L13-L49)显示分页字节减少 20.8319%，第三个 token 仍错。预登记字节预测和完成标记无效，保留原始三 token 失败，未进入 128 token 验收或在线计时。组件 P50 的原始样本分布未由该结案页给出。

可查的[旧管理器源码](https://github.com/intellistream/vllm-hust-ext-manager/blob/4ce977b2787591245435350691e1f392ec4c82db/pyproject.toml#L5-L9)声明 `0.2.0.dev0`，不满足这里的 0.3 系列依赖。

</details>

<details>
<summary>GDN · 运行 C++ 参考、验证回退、复查双请求 HTTP 200 内嵌错误</summary>

**GDN 的旧 dense 副本还能恢复吗？** 在 GDN State Codec 源码根运行[可移植参考](https://github.com/vLLM-HUST/gdn-state-codec/blob/50771dab2bb2bae55d5c839269113221ec08ea76/CMakeLists.txt#L1-L25)。本次用 CMake 3.31.10、G++ 14.2.0。[非方阵回环](https://github.com/vLLM-HUST/gdn-state-codec/blob/50771dab2bb2bae55d5c839269113221ec08ea76/native/tests/gdn_state_codec_qwen38_gdn_adapter_test.cpp#L18-L34)先用 2×3 检查 provider 的 [value,key] 与 codec 的 [key,value]，避免 128×128 方阵掩盖转置错误。

```bash
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build --parallel 2
ctest --test-dir build --output-on-failure
PYTHONPATH=src python -m pytest -q tests/test_runtime_fallback.py
```

1. 在兼容宿主按[管理器示例](https://github.com/vLLM-HUST/gdn-state-codec/blob/50771dab2bb2bae55d5c839269113221ec08ea76/README.md#L51-L86)检查 `org.vllm-hust.gdn-state-codec`，显式配置匹配 native 库绝对路径与 enable 变量，先 `vllm-hust-ext run --dry-run -- vllm serve "$MODEL" --enforce-eager`。[原生构建说明](https://github.com/vLLM-HUST/gdn-state-codec/blob/50771dab2bb2bae55d5c839269113221ec08ea76/README.md#L107-L116)用 910B2、CANN 9.1.0。图模式、投机、非目标架构不放行。当前是独立插件，旧 StateAxis 记录不能当作该入口的成绩。
2. 用 `shadow` 跑同一后缀。[quant_only 入口](https://github.com/vLLM-HUST/gdn-state-codec/blob/50771dab2bb2bae55d5c839269113221ec08ea76/src/gdn_state_codec/runtime.py#L460-L503)要求连续 FP32 `[H,128,128]`，另存 INT8 残差、平滑因子、尺度和补偿。[第 16 步后](https://github.com/vLLM-HUST/gdn-state-codec/blob/50771dab2bb2bae55d5c839269113221ec08ea76/src/gdn_state_codec/runtime.py#L775-L792)下一次更新前重拟合，记录窗口首尾、重拟合耗时、槽号和[shadow 相对 RMS](https://github.com/vLLM-HUST/gdn-state-codec/blob/50771dab2bb2bae55d5c839269113221ec08ea76/src/gdn_state_codec/runtime.py#L870-L893)。[阈值 0.02](https://github.com/vLLM-HUST/gdn-state-codec/blob/50771dab2bb2bae55d5c839269113221ec08ea76/src/gdn_state_codec/runtime.py#L17-L22)达到即拒绝。shadow 维护双份状态并同步取数，不能测替换收益。
3. 先用[回退用例](https://github.com/vLLM-HUST/gdn-state-codec/blob/50771dab2bb2bae55d5c839269113221ec08ea76/tests/test_runtime_fallback.py#L43-L126)构造单请求、混批、同槽续写和新 prefill。`replace` 不写回 dense。任一编码槽仍存活时禁止整体切回原生 decode。同槽续写读旧值必须拒绝，新 prefill 覆盖可使该槽失效，其他槽的续写另判。[检查发生在卷积更新前](https://github.com/vLLM-HUST/gdn-state-codec/blob/50771dab2bb2bae55d5c839269113221ec08ea76/src/gdn_state_codec/runtime.py#L567-L617)，不能捕获异常后强行用旧状态续跑。

[历史 AgentX 的四档](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/archive/mod-git-20261022/gdn-state-codec/snapshot/evidence/qwen35-agentx-v020-expanded-20261009/ROUND-RESULTS.md#L9-L38)是 328/457/648/1,033 输入，逐档预热 1 次再保留 3 次。[实测提交 c7faafe](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/archive/mod-git-20261022/gdn-state-codec/snapshot/evidence/qwen35-agentx-v020-expanded-20261009/ROUND-RESULTS.md#L44-L56)用 CANN 9.1.0、最大长度 2,048、util 0.9、`quant_only`、vector、replace、边界幂迭代 0。TTFT 中位数慢 2.09%–4.43%。真双请求探针两路 HTTP 200 流均内嵌 500，服务终止。只发出一条的早期对照不算双请求。[缺少路由算子的两次基线启动失败](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/archive/mod-git-20261022/gdn-state-codec/snapshot/evidence/qwen35-agentx-v020-expanded-20261009/ROUND-RESULTS.md#L84-L100)不进计时。

</details>

### 保留位置和裁剪宽度

KV 选择改变历史位置，SliceGPT 改变矩阵宽度。前者先对齐逻辑位置和 RoPE，后者先核投影维度和混合精度。A800 的裁剪对照里，换校准集后五条对话都能正常回复，WikiText-2 PPL 却由 7.8171 升至 8.3420。计时、生成和任务判分要分别验。

<details>
<summary>复核选择与裁剪 · 兼容检查、失败制品、校准分布与 A800 原始记录</summary>

**CPU 先查裁剪是否破坏混精约定。** SliceGPT 的[两层小模型](https://github.com/vLLM-HUST/vllm-hust-slicegpt/blob/2cceb7ac36ffce5b1a9760320e47926607e534b7/tests/test_qwen3_5.py#L73-L90)把残差宽度从 32 改为 24、28，GDN 的 QKV 矩阵应为 64×24，下一层带门的 attention Q 为 128×28。[双分片测试](https://github.com/vLLM-HUST/vllm-hust-slicegpt/blob/2cceb7ac36ffce5b1a9760320e47926607e534b7/tests/test_qwen3_5.py#L108-L157)验证分片索引损坏会被拒绝。本次另在合成 FP16 制品上每次只把一个 `linear_attn` 参数转为 FP32，再运行 `seal_directory` 和 `validate_directory`。`A_log`、`dt_bias`、`norm.weight` 分别放行，`in_proj_qkv.weight` 报 `Tensor shape/dtype mismatch`，符合[允许名单](https://github.com/vLLM-HUST/vllm-hust-slicegpt/blob/2cceb7ac36ffce5b1a9760320e47926607e534b7/packages/runtime/src/vllm_hust_slicegpt/artifact.py#L17-L21)与[逐张量检查](https://github.com/vLLM-HUST/vllm-hust-slicegpt/blob/2cceb7ac36ffce5b1a9760320e47926607e534b7/packages/runtime/src/vllm_hust_slicegpt/artifact.py#L335-L364)。这里查的是模型参数，不能据此判定运行时递推缓存的 dtype。

- **固定精度后再变位置。** KVCompress 的[宿主检查](https://github.com/vLLM-HUST/vllm-ascend-kvcompress-hust/blob/6434b05d018763830d9f119206b1b20f0a72cab1/src/vllm_ascend_kvcompress/host/contracts.py#L54-L65)排除量化 KV。按[源启动](https://github.com/vLLM-HUST/vllm-ascend-kvcompress-hust/blob/6434b05d018763830d9f119206b1b20f0a72cab1/README.md#L50-L77)用 `scripts/set_env.sh run b0` 与 `run b1` 分进程对照，固定 BF16、TP、关闭异步和前缀缓存，记录每层每头的保留位置、拷贝量、有效长度和语义 RoPE 位置。PyramidKV 另跑[select_pyramid_indices](https://github.com/vLLM-HUST/vllm-ascend-pyramidkv-hust/blob/ea713133e92e8507b86c97212a18bdd9c8c917ed/src/vllm_ascend_pyramidkv/algorithm.py#L123-L151)与[materialize_pyramid_kv](https://github.com/vLLM-HUST/vllm-ascend-pyramidkv-hust/blob/ea713133e92e8507b86c97212a18bdd9c8c917ed/src/vllm_ascend_pyramidkv/algorithm.py#L188-L219)。预算覆盖全文时应返回空选择和原长度，压缩时查尾窗与逐层预算。[两个修改器冲突](https://github.com/vLLM-HUST/vllm-ascend-pyramidkv-hust/blob/ea713133e92e8507b86c97212a18bdd9c8c917ed/README.md#L61-L75)时应停止。不能把删位置和减位宽两份收益相乘。
- **固定宽度后再换校准分布。** SliceGPT 先看[依赖分界](https://github.com/vLLM-HUST/vllm-hust-slicegpt/blob/2cceb7ac36ffce5b1a9760320e47926607e534b7/README.md#L12-L32)。通用工具链锁定 Transformers 4.41.0，Qwen3.5/3.6/3.8 的 `slicegpt-qwen35` 另需 ≥4.57 或 5.x。按[独立工具环境](https://github.com/vLLM-HUST/vllm-hust-slicegpt/blob/2cceb7ac36ffce5b1a9760320e47926607e534b7/README.md#L63-L95)构造或取得 v1 制品，`slicegpt-artifact validate "$MODEL_DIR"` 后用[管理器启动](https://github.com/vLLM-HUST/vllm-hust-slicegpt/blob/2cceb7ac36ffce5b1a9760320e47926607e534b7/README.md#L117-L145)。[宿主提交校验](https://github.com/vLLM-HUST/vllm-hust-slicegpt/blob/2cceb7ac36ffce5b1a9760320e47926607e534b7/packages/runtime/src/vllm_hust_slicegpt/compatibility.py#L8-L50)要求 `3e67bc6b5` + `83a519c8e`。表中 910B2 结果用[CANN 9.1.0、插件 9b568cb](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/slicegpt-ascend-910b2-20261206/README.md#L3-L23)，[random seed 0](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/slicegpt-ascend-910b2-20261206/contract.json#L77-L88)，`runtime_effective=null`。比较 dense、相同裁剪率的未优化版本与 `s2-both`，分开报形状和融合收益。先修复[原生 Qwen3.8 的 prefill_end 与空 QKV 参数问题](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/slicegpt-qwen38-27b-a800-20261226/README.md#L50-L58)再验插件。
- **PPL 与对话能否正常结束要分开验。** [Qwen3.8-27B 的单 A800 80 GB 对照](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/slicegpt-qwen38-27b-a800-20261226/README.md#L62-L75)，BF16、TP1、eager、最大长度 2,560、最多 32 条序列，裁剪 20% 到 4,096 维。单用 WikiText-2 校准，5 个聊天提示全部立即结束。换 50% ShareGPT 模板混合校准，5 条均能流畅回复，WikiText-2 服务 PPL 却从 7.8171 升至 8.3420。[仍有推理漂移](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/slicegpt-qwen38-27b-a800-20261226/README.md#L45-L49)，5 条能回答不能当作 5 题答对。

**CPU 复核 A800 证据包。** [原栈与数据划分](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/slicegpt-qwen38-27b-a800-20261226/README.md#L3-L18)是插件 `879ed9f`、vLLM `3e67bc6b5`、CUDA 13.0、torch 2.13.0+cu130、Transformers 5.17.0。WikiText-2 取 train 64×2,048 校准、test 32×2,048 评测。[纯文本](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/slicegpt-qwen38-27b-a800-20261226/evidence/a800_s020_wikitext_serving.json#L1-L19)与[混合校准](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/slicegpt-qwen38-27b-a800-20261226/evidence/a800_s020_chatcal_serving.json#L1-L15)的 `ppl_tokens` 都是 65,504，等于 32×2,047 个预测位置。原文中 32×2,048 是输入量 65,536。逐条比 `generations`，五个 prompt 相同，前者五次只回 ID 248046，后者生成 46、128、128、128、101 个 ID。本次在报告目录执行 `python3 verify.py` 通过。注意[脚本的 PPL 断言](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/slicegpt-qwen38-27b-a800-20261226/verify.py#L66-L70)只比 dense、纯文本 20% 与 25% 对应的 Toolkit 值，不能据此宣称混合校准也已独立核对。

</details>

## 上游与跨平台资料

### 版本选择

截至 2026-12-31，先锁定整套环境，再决定追哪一项变化。下面只给源代码和复验入口。版本升级本身会改变调度、编译和算子，不能把跨版本的耗时差直接归因给量化。

| 对照组 | 版本与用途 |
| --- | --- |
| 固定组 | 910B2 在本文上半部的 v0.32 配对复现。保存基线制品、固定请求 ID、逐层方法表、负例和 trace。 |
| 升级候选 | [Ascend v0.35.0rc2](https://github.com/vllm-project/vllm-ascend/releases/tag/v0.35.0rc2) 对齐 vLLM v0.35.0。按[完整兼容矩阵](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/docs/source/user_guide/release_notes.md#L3-L24)另建环境，镜像 Python 3.12，wheel 支持 3.11/3.12。CANN 基础镜像 `9.3.0_20261222201300`、对应机型 ops-transformer 9.3.0 build 20261217、torch 2.13.0+cpu、torch_npu 2.13.0.post1+dev20261216。两个 CANN 构建日期不同。 |
| 追新组 | [vLLM v0.36.0](https://github.com/vllm-project/vllm/releases/tag/v0.36.0) 单独看。下文 Ascend 主线 `51133d9` 的[配套 vLLM 提交](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/.github/vllm-main-verified.commit)是 `49130c548905a096cc70e91a16de356e1ac4b834`。CUDA 小节的 vLLM `051b29b` 另测。先用各自的 BF16 做 A/A，再验证量化臂。 |

#### 同一块 FP8 权重如何落地

**先区分拒绝、展开、重编码和原生乘法。** 跟同一层通用块 FP8 Linear，910B2 固定版可把权重展开到模型精度，rc2 对未跳过的这种层直接拒绝。950 的默认 MX 路径会重新量化，显式 `native` 才尝试保留 128×128 块。四种结果应在启动日志、常驻张量和首轮 trace 中分别辨认。

<details>
<summary>核对两个版本和 950 的分派顺序 · 先查跳过层，再查设备和模式</summary>

1. **固定组。** [通用 FP8 配置](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/quantization/configs/fp8_config.py#L45-L59)要求动态激活与块尺度。跟一层 Linear，[仅 950 建立 MXFP8 方法](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/quantization/methods/w8a8/fp8_block.py#L178-L182)。[装载后处理](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/quantization/methods/w8a8/fp8_block.py#L199-L238)先按块还原，非 950 或 K 不能按 MX 分组的路径保留模型精度，执行[非量化乘法](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/quantization/methods/w8a8/fp8_block.py#L250-L259)。被 attention 吸收的投影会提前返回，不能盯着它等 `apply`。910B2 上先算展开后能否装下。
2. **升级组。** [硬件检查](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/vllm_ascend/quantization/configs/fp8_config.py#L24-L38)改为在 A2/A3、300I Duo 拒绝这种通用块 FP8。已有模型先用 BF16 版，或回到匹配硬件的 INT8 制品。该限制不覆盖所有厂商自定义混精格式。
3. **950PR / 950DT。** 选同一份 128×128 块的 E4M3 权重，按[模式表与限制](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/docs/source/user_guide/feature_guide/quantization.md#L114-L133)分别试默认 `mxfp8` 与 `--additional-config '{"fp8_mode":"native"}'`。前者装载时重编码，每 32 元素一份 E8M0。用[单测](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/tests/ut/quantization/methods/w8a8/test_fp8_block.py#L192-L212)查双尺度打包后的展开。后者[保留块值与 FP32 scale](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/vllm_ascend/quantization/methods/w8a8/fp8_block.py#L575-L620)，跟到[实际乘法](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/vllm_ascend/quantization/methods/w8a8/fp8_block.py#L644-L669)。窄分片可降 TP 再试。显式 native 与动态 EPLB 冲突，MoE 还会拒绝融合 MC2 / MegaMoe。分别记录首装峰值和耗时、常驻格式、首层误差、任务分数、稳态 kernel 与 TPOT。
4. **回看 INT8。** rc2 的 [W8A8_DYNAMIC.apply](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/vllm_ascend/quantization/methods/w8a8/w8a8_dynamic.py#L108-L158)还可接收 `QuantizedActivation`。若 trace 少一次动态量化，向前查生产者的 scale、形状和等待事件，确认是否把工作移出了本层。

rc2 先[按层跳过并校验块与设备](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/vllm_ascend/quantization/configs/fp8_config.py#L161-L183)，再查[显式模式与冲突项](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/vllm_ascend/quantization/configs/fp8_config.py#L41-L79)。默认 MX 先过[分片校验](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/vllm_ascend/quantization/methods/w8a8/fp8_block.py#L252-L285)，之后才可能因 K 不能按 32 重组而[留在模型精度](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/vllm_ascend/quantization/methods/w8a8/fp8_block.py#L288-L334)。如果在校验阶段已经报错，则没有后续的展开回退。

</details>

**950 的 native 能接受半块吗？** 本 rank 参与归约的 K 必须对齐 128，合并投影内部的 N 切点也必须对齐。只有 `allow_fp8_block_shape_mismatch=True` 且本 rank 拥有完整末段时，才允许最后一个输出分段的尾块不足 128。[形状检查](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/vllm_ascend/quantization/methods/w8a8/fp8_block.py#L558-L609)失败会报错。

<details>
<summary>三个边界例子 · 单测、转置后尺度、G-B 乘法和被吸收的投影</summary>

CPU 仅重放形状检查函数，固定 K=4096，分别关闭和启用尾块豁免。TP1 的 `[128,64]` 从拒绝变为通过，`[64,128]` 始终拒绝。TP2 的全局 `[256,384]` 在每个 rank 上是 `[128,192]`，两种设置都拒绝。末段总共只有三行尺度，分给两卡各取两行会越界。可在 rc2 插件根运行[原始回归](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/tests/ut/quantization/methods/w8a8/test_fp8_block.py#L592-L629)。

```bash
python -m pytest -q tests/ut/quantization/methods/w8a8/test_fp8_block.py \
  -k weight_shapes_follow_the_tile_layout_of_each_rank
```

通过后跟到[后处理](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/vllm_ascend/quantization/methods/w8a8/fp8_block.py#L611-L632)。一般 Linear 的 E4M3FN 权重转为 `[K,N]`，可转 NZ。FP32 尺度也转置，按 `[ceil(K/128),ceil(N/128)]` 留在 ND。被 attention 吸收的投影则先还原到模型精度并移除块尺度。对前者，[现场或预处理的块激活](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/vllm_ascend/quantization/methods/w8a8/fp8_block.py#L634-L673)进入 `npu_quant_matmul`，[group_sizes](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/vllm_ascend/quantization/methods/w8a8/fp8_block.py#L72-L79) 为 `[1,128,128]`，偏置在返回后另加。

</details>

<details>
<summary>同一份 MXFP4 专家权重 · 只变激活，排除不适用的制品</summary>

**再做一组只换激活的专家对照。** 对于只有打包 MXFP4 权重、没有激活配方的 compressed-tensors 制品，[rc2](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/vllm_ascend/quantization/configs/compressed_tensors_config.py#L343-L349)默认选 `W4A8_MXFP`。主线 [#28309](https://github.com/vllm-project/vllm-ascend/pull/28309) 的[覆盖条件](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/quantization/configs/compressed_tensors_config.py#L354-L363)只作用在这类 MoE。先跑 `python -m pytest -q tests/ut/quantization/configs/test_compressed_tensors_config.py -k native_mxfp4`，核对[分派矩阵](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/tests/ut/quantization/configs/test_compressed_tensors_config.py#L181-L206)。在支持对应核的 950 环境保留同一制品，分别省略、追加 `--quantization-config '{"moe":{"activation":"mxfp4"}}'`、把值改为 JSON `null`。应依次选 A8、A4、A16，最后一组保留 BF16/FP16 激活。Linear 和已经解析出动态激活方案的专家不能被一并切换。先核对解析结果，非混合打包配置可能忽略 `input_activations`，独立 MXFP4 后端则绕过这段代码。记录逐专家输入尺度、实际 GMM、临时峰值和同路由误差。这里只验证了源码条件，不能把 registry mock 当作硬件支持。

</details>

#### INT8 KV 的两套布局

固定版的静态 C8 可能在 prefill 展开。rc2 的 QFA 在一个物理页里依次放 INT8 K、逐位置逐头的 FP32 K 尺度、INT8 V。V 的静态尺度另取。先验证实际布局，再对齐同一续段的输出。

<details>
<summary>从一页的三个偏移追到 QFA · V 尺度缺失、共享写页和多卡限制</summary>

主线对旧式 GQA C8 已给出[弃用告警](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/quantization/methods/kv_cache/kv_c8.py#L121-L144)。要在 rc2 试全量化 QFA，先查[A2 能力表](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/vllm_ascend/device/hardware_profile.py#L453-L477)，用 `--quantization ascend --kv-cache-dtype int8` 加上声明 `QK_INT8_DYNAMIC_V_INT8` 的 ModelSlim 制品。沿[双条件](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/vllm_ascend/utils.py#L1804-L1820)、[fa_v.scale](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/vllm_ascend/quantization/configs/modelslim_config.py#L699-L704)查到[AscendQFA3Int8Impl](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/vllm_ascend/attention/attention_v1.py#L135-L145)。类名中的 3 不能代替设备探测。

- **写入缓存页的内容。** [页规划](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/vllm_ascend/attention/attention_int8_gqa.py#L56-L104)要求 D 是 32 的倍数，KV 头数与 D/32 均为 2 的幂。K/V 用 INT8 PA_NZ，中间另有逐 token、逐头的 FP32 K descale。D=128 时每 token 每 KV 头 128+4+128=260 B，BF16 为 512 B，尚未计静态尺度与填充。[写页](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/vllm_ascend/attention/attention_int8_gqa.py#L365-L388)动态量化 K，V 用逐头静态尺度。查是否实际装载标定值，避免把全 1 回退当校准。[执行](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/vllm_ascend/attention/attention_int8_gqa.py#L461-L489)时再查 Q 量化及 `quant_flash_attn`。固定相同的分块批，比较页内容、首个续段输出和边界饱和率。

按每页 128 个位置、8 个 KV 头、D=128 手算。[三个视图](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/vllm_ascend/attention/attention_int8_gqa.py#L116-L155)的页内字节偏移依次为 0、131,072、135,168，K/V 形状均为 `[1,8,4,128,32]`，K 尺度为 `[1,8,128,1]`。载荷共 266,240 B。物理页距不能更小，底层起点与页距均需 4 B 对齐。

[传给 attention 之前](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/vllm_ascend/attention/attention_int8_gqa.py#L448-L490)移除 K 尺度的末轴，将 Q 尺度转为头在前，KV 共享的读方跳过写页。V 尺度缺失或长度不符时，[可能取全 1](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/vllm_ascend/attention/attention_int8_gqa.py#L395-L408)，需核对校准键与已装载值。

- **多卡负例。** rc2 [主动拒绝](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/vllm_ascend/attention/attention_int8_gqa.py#L196-L219) PCP>1 和跳层。主线 [#28922](https://github.com/vllm-project/vllm-ascend/pull/28922) 改为[先 gather K/V 再量化](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/attention/attention_int8_gqa.py#L311-L354)，Q 仍本地处理。按[PCP=2 用例](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/tests/ut/attention/test_qfa_impl_guards.py#L49-L108)先在 `tests/ut/attention/test_qfa_impl_guards.py` 核 K、V、descale 三者的页号和偏移，再上机看分片与复制两种 decode、填充行和空 rank 参与通信。单列 all-gather 耗时。PR 的 A3 记录不能证明 910B2 实测，跳层限制另查。

</details>

#### 在线量化和状态续算

把首次装载时的权重编码和生成过程中的状态写回分开测。前者先查沿 K 切分的各 rank 有没有使用同一尺度，后者在第 128 个位置取出缓存，与恰在此截断的运行比较。

<details>
<summary>主线在线量化 · 配方与拒绝项、跨 TP 尺度和两份不同提交的 950DT 记录</summary>

**在线 INT8 的权重从哪里来？** Ascend 主线 [#22970](https://github.com/vllm-project/vllm-ascend/pull/22970) 提供[实验性 BF16 首次逐层装载](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/docs/source/user_guide/feature_guide/quantization.md#L137-L165)。取同一个 BF16 MoE 目录，在上方 BF16 模板中先只追加 `--quantization online --quantization-config '{"linear":"int8_per_channel_static"}'`。再把这两个选项整体换成 `--quantization int8_per_channel`，多覆盖无 expert bias 的门控路由专家。显式 `targets` 替代默认值，[省略 activation](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/quantization/configs/online_config.py#L38-L52)才取逐 token 动态 INT8。不要传 null。FP16 计算、已量化权重、在线 LM head、重载均不适用。

- 在[编码器](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/quantization/methods/online/int8.py#L50-L130)检查每输出通道的 absmax/127，沿 K 切分时先跨 TP 取最大值。按实际存储尺度舍入并夹到 ±127。用[零行和极小值测试](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/tests/ut/quantization/methods/online/test_int8.py#L34-L82)检查尺度下溢。对照只切 K 的同一层，先拼回码字和尺度，再比真实激活、路由与输出。记录装载顺序和瞬时峰值。
- [PR 作者的几组数据](https://github.com/vllm-project/vllm-ascend/pull/22970)要按提交拆开。Qwen4-35B-A3B 在单 950DT、插件 `3328865db`、vLLM `a2bf3a188` 冒烟时命中 301 个 Linear 和 40 个 MoE 模块。质量表来自更早的 `28df81669` 显式配方，同一 950DT 顺序跑 BF16 与在线 INT8，TP1、ACL Graph、前缀复用、`reasoning_effort=xhigh`、同输入 ID 和 seed，65,536 减输入为输出上限，留 4,096 给最终回答。单采样 GPQA Diamond 175/198 → 172/198，GSM8K 五样本提示 1,276/1,319 → 1,274/1,319。该版原生全离线 W8A8 在 warm-up 因 `aclnnDequantSwigluQuantV2` 拒绝零 clamp 报 EZ0026。吞吐参照另带共享专家修复，不能宣称与原生离线持平。作者仍列 A2/A3 硬件验证待办。

</details>

<details>
<summary>GDN 内部检查点 · 按相同精度和分块边界复验写回</summary>

**内部检查点会多舍入一次吗？** Ascend 主线 [#25596](https://github.com/vllm-project/vllm-ascend/pull/25596) 将 A2/A3 的 CHUNK64 对照扩到 A5 生产端的 CHUNK32。先看[条件](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ops/gdn_checkpoint.py#L41-L77)，包括 align 缓存、BF16、PCP=1、无 ubatching、K/V 头维均为 128 和传输策略。沿[边界续算](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ops/gdn_checkpoint.py#L132-L187)检查第二段读入精度。在对应 NPU 环境执行 `python -m pytest -q tests/e2e/pull_request/one_card/test_gdn_checkpoint_states.py -k internal_state_matches_cache_roundtrip`。[192 token 的用例](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/tests/e2e/pull_request/one_card/test_gdn_checkpoint_states.py#L30-L68)在第 128 处取状态，转置后与截断运行结果经缓存 dtype 回环逐值比较，再看余下 64 个 token。PR 的性能组两臂均为 FP32 SSM，改变的是切分与导出，不能用作降低 state 精度的收益。

</details>

### 模型特例

MiniMax 要把主模型、索引器和草稿的页分开核对。DeepSeek 要把专家、输出投影和两份缓存分开核对。DeepInfer 的例子里，D=512 时主缓存仍占 528 B/位置，额外缓存才可能换成 288 B/位置。

<details>
<summary>MiniMax · 在 P 最后一次写页和 D 第一次读取时检查跨层切换</summary>

**MiniMax-M3.1-Flash 的三个缓存。** [固定版清单](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/user_guide/release_notes.md#L7-L12)列 A3、950DT，[rc2 清单](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/docs/source/user_guide/release_notes.md#L43-L49)增加 A2 W4A8。以下读插件的公开适配，不推断厂内线上部署。

| 从哪份脚本开始 | 上机核对 |
| --- | --- |
| [A2 的 1P1D 示例](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/docs/source/tutorials/models/MiniMax-M3.1-Flash.md#L544-L576)是两台 prefill 加四台 decode，每台 8 卡。P 为 DP1 × TP4 × PP4，D 为 DP8 × TP4 × PP1。 | 用带 `fa_v.scale` 的 W4A8，P、D 都设 [`--kv-cache-dtype int8 --kv-cache-dtype-skip-layers 0 1 2 57 58 59`](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/docs/source/tutorials/models/MiniMax-M3.1-Flash.md#L744-L756)。查[加载到 int8_v_scale](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/vllm_ascend/models/minimax_m3/minimax_m3.py#L1726-L1734)及[跳过层回到 auto](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/vllm_ascend/models/minimax_m3/minimax_m3.py#L187-L214)，这六层应为 BF16。DSpark 草稿 KV 另设 BF16。这是模型专用的稀疏缓存，不能照搬到上面的通用 QFA。 |
| [950DT 的三机示例](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/docs/source/tutorials/models/MiniMax-M3.1-Flash.md#L658-L671)主模型 FP8，indexer MXFP4，DSpark 草稿 BF16。 | 在[主缓存格式选择](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/vllm_ascend/models/minimax_m3/minimax_m3.py#L181-L234)打印层号与返回值。A5、非草稿、物理 E4M3、D=128、块长 128、BF16 计算、60 层、主模型 PCP/DCP 均为 1 且传输兼容时，0–3 与 56–59 层走 `fp8_fallback`，其余为 `a8c4`，条件不满足返回 `native`。单查 CLI 会漏掉分层存储。 |

在 P 最后一次写页和 D 第一次读页，对照层 2/3/4 和 55/56/57 的实际 dtype、页宽、scale 来源与有效 token ID。主模型、indexer、草稿分别记字节。先检查传输前后同一逻辑位置是否一致，再比较固定索引下的 attention 输出。开放 indexer 后另记 top-k 重合率、首个不同 token 和接受长度。

</details>

<details>
<summary>DeepSeek 与 DeepInfer · 首请求失败、MXFP4 专家和两套稀疏索引</summary>

**DeepSeek 的权重与缓存从两个入口查。**

- **Ascend rc2。** [#28575](https://github.com/vllm-project/vllm-ascend/pull/28575) 回移的故障发生在 DeepSeek-V4.1-Flash W4A8、`weight_nz_mode=2`。服务能启动，首次请求却报 HTTP 500。出错的是仍用 BF16 的 `wo_a`。[变换顺序](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/vllm_ascend/ops/linear.py#L133-L144)应先让权重按 `[n_local_groups, hidden_size, o_lora_rank]` 成为连续三维存储，再转 NZ。仅改视图可能让打包仍读取底层二维形状。在插件根执行 `python -m pytest -q tests/ut/ops/test_linear.py -k nz_conversion_receives_final_grouped_layout`。[回归](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/tests/ut/ops/test_linear.py#L186-L226)中 32×64 应成为 2×64×16，另验 ND 重载保持地址。回移者未重跑 NPU。真机验收至少走完首请求、续写和数值对照。
- **DeepInfer。** 先按[专家映射](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/deepinfer/hugging_face/weights.py#L117-L149)核 w1/w3 的拼接顺序、w2 与每个分片的尺度。[本地专家装载](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/deepinfer/hugging_face/weights.py#L293-L325)用三维 INT8 容器存 FP4，UE8M0 按位打包，标为 MXFP4 后跳过通用 FP8 尺度转换。[部署问答](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/doc/inference_deployment_qa.md#L267-L275)把专家、indexer 的每 32 元素 UE8M0 与主 KV 中 FP4 的每 16 元素 E4M3 区分开。先取一个本地专家，对同一 HF 片段解包比较再检查路由。
- **从 SWA 追到 FlashMLA。** 在[启用滑窗的分支](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/deepinfer/model_executor/models/v4_modules/attn.py#L699-L728)，SWA 是 `k_cache`，另一份 CA 是 `extra_k_cache`。核对[融合与普通调用](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/deepinfer/model_executor/layers/attention_backend.py#L89-L139)的两组索引、长度与输出。融合版还返回 FP8 数据和尺度。按[V4.1 稀疏 decode 布局](https://github.com/deepseek-ai/FlashMLA/blob/98cea9223f942d0dac14e19a7151da860207d169/README.md#L144-L151)，D=512，每 token 主缓存为 512 B E4M3（含 RoPE）加 16 B E8M0。只有额外缓存可换成 256 B E2M1 加 32 B E4M3，偶数维放低半字节。节省量按实际 CA token 数算，不能乘全部历史长度。
- **最小复验。** 在支持该版本的 B200 或 Ascend 950 环境按[测试入口](https://github.com/deepseek-ai/FlashMLA/blob/98cea9223f942d0dac14e19a7151da860207d169/README.md#L61-L69)执行 `python tests/test-sparse-decode.py`，先检查[设备筛选后的用例](https://github.com/deepseek-ai/FlashMLA/blob/98cea9223f942d0dac14e19a7151da860207d169/tests/test-sparse-decode.py#L278-L286)。[新格式已移除 Hopper 支持](https://github.com/deepseek-ai/FlashMLA/blob/98cea9223f942d0dac14e19a7151da860207d169/README.md#L1-L12)。从[两种额外缓存](https://github.com/deepseek-ai/FlashMLA/blob/98cea9223f942d0dac14e19a7151da860207d169/tests/test-sparse-decode.py#L141-L150)选相同头数的一对，固定原始 Q、KV 与索引，仅换额外缓存编码。`seed=-1` 会[逐例递增](https://github.com/deepseek-ai/FlashMLA/blob/98cea9223f942d0dac14e19a7151da860207d169/tests/test-sparse-decode.py#L166-L188)，要显式传同一 seed 并核对原始张量。按[参考解码](https://github.com/deepseek-ai/FlashMLA/blob/98cea9223f942d0dac14e19a7151da860207d169/tests/quant.py#L139-L190)先核码字与尺度，再比输出、LSE、写入和 decode 耗时。仅运行性能组不能替代正确性组。

</details>

### CUDA 对照

先在 vLLM 找到真正入选的类，再重放[M 从 31 到 32 的分派](industry.md#同一层的-m-从-31-变到-32-时换了什么)。在 SGLang 固定逻辑形状只改地址步幅。在 TensorRT-LLM 固定浮点页，只改输出精度。三者分别检验选核、向量对齐与读页类型。

下述测试按各源码链接的提交运行。发布版另查 [SGLang v1.0.1](https://github.com/sgl-project/sglang/releases/tag/v1.0.1) 和 [TensorRT-LLM v1.4.0rc8](https://github.com/NVIDIA/TensorRT-LLM/releases/tag/v1.4.0rc8)，先确认包含对应改动。

<details>
<summary>vLLM · 跳过层、禁用候选与 H100 同精度换 tile 对照</summary>

**vLLM 先问有没有量化，再问实际选核。**

1. [#70395](https://github.com/vllm-project/vllm/pull/70395) 的[Fp8Config.is_ignored](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/layers/quantization/fp8.py#L214-L239)处理父模块和融合层。执行 `python -m pytest -q tests/quantization/test_fp8.py -k 'ignored_module or ignored_full_layer'`。[映射后](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/tests/quantization/test_fp8.py#L1196-L1226)视觉塔子层应保留浮点，名称相似的 `vision_tower_extra.linear` 不能被误跳过。
2. 以 `VLLM_LOGGING_LEVEL=DEBUG` 启动同一块 FP8 模型，从[Selected 日志](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/kernels/linear/__init__.py#L727-L750)定位 Linear 类名。在[_first_usable_kernel](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/kernels/linear/__init__.py#L594-L614)看禁用列表、compute capability、activation scale 和配置兼容性。另开进程只把该类加入 `VLLM_DISABLED_KERNELS`，复查日志与 GPU trace。[强制候选失败后](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/kernels/linear/__init__.py#L662-L701)仍可能尝试经 `--linear-backend` 筛选的列表。全失败时保存 ValueError 的逐项理由。单独跟 MoE，不能用 Linear 选核证明专家实现。
3. [#78510 的 H100 报告](https://github.com/vllm-project/vllm/pull/78510)给出了不改位宽的对照。单 H100 PCIe 80 GB，TP1，Qwen3-30B-A3B-Thinking-2507-FP8 `60d80c8`，`VLLM_BATCH_INVARIANT=1`，48 层 `TritonExperts`。nightly `2e184bc6`，Python 3.14.4、torch 2.14.0+cu132、Triton 3.8.0、驱动 590.48.01。只替换 `b2d1dad` / `45fe999` 的配置文件。[Hopper 表项](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/model_executor/determinism/batch_invariant_configs.py#L1502-L1512)匹配 E=128、N=768、K=2048、块 128×128，tile 从 64×64×32 改到 64×128×128，4 warps、3 stages。
4. 复跑该 PR 命令时用 util 0.85、最大长度 8,192、关闭 APC、random、并发 32、忽略 EOS。先预热 32 条 128 入 / 64 出、seed 999，再发 128 条 128 入 / 512 出、seed 1。作者交错重启 4 / 3 轮，均值 1,744 → 2,092 output tok/s。另测前 1、7、64 行单独执行和嵌入 512 行批次的位一致性。原测试有一项在 util 0.4 装不下，两臂临时改到 0.85 才通过，另有受限模型未覆盖。不能外推到其他 Hopper 卡或未开启 batch invariance 的路径。

</details>

<details>
<summary>SGLang · 步幅、窄路径和未写槽</summary>

**SGLang 的步幅会改写分派。** 在 Blackwell 按 [#63409](https://github.com/sgl-project/sglang/pull/63409) 运行 `python -m pytest -q test/registered/kernels/ops/kvcache/test_fused_fp8_qkv_kv_cache.py`。取[带步幅的 NHD 用例](https://github.com/sgl-project/sglang/blob/59d352c8f45f7dbe1ce26663219679e6038f7486/test/registered/kernels/ops/kvcache/test_fused_fp8_qkv_kv_cache.py#L90-L131)，Hkv=1、D=128、Q 为空。BF16/FP16 输入每向量 16 元素要求地址对齐 32 B，FP8 输出对齐 16 B，相关步幅亦为 16 的倍数。核[宽度、工作量和索引检查](https://github.com/sgl-project/sglang/blob/59d352c8f45f7dbe1ce26663219679e6038f7486/python/sglang/kernels/jit/csrc/attention/fused_fp8_qkv_kv_cache.cuh#L348-L408)。在测试副本中只把 `extra=32` 改为 8，检查 trace 中 `fused_fp8_qkv_kv_cache_flat_v256_kernel` 是否换成窄路径。命中槽逐字节对参考，未写槽、保留槽 0 和视图外区必须不变。分开记 JIT 冷启动与稳态写页耗时。

</details>

<details>
<summary>TensorRT-LLM · 低精度输出下读取浮点 KV，续段与 decode 都要验</summary>

**NVIDIA TensorRT-LLM 的输出精度不能决定 KV 读法。** [#24988](https://github.com/NVIDIA/TensorRT-LLM/pull/24988) 修复分页 context 在 BF16/FP16 KV 配低精度输出时按 E4M3 读取的错误。在未请求 SageAttention 的情况下，查[mFP8ContextFMHA](https://github.com/NVIDIA/TensorRT-LLM/blob/2b49149c116ba72d7abb21646825f3d29114b798/cpp/tensorrt_llm/thop/attentionOp.cpp#L903-L911)的 separate-KV 与实际量化类型。运行 `python -m pytest -q tests/unittest/_torch/attention/test_trtllm_paged_context_fmha_gate.py -k output_with_unquantized_kv_cache`。[SM100 系列 NVFP4 输出用例](https://github.com/NVIDIA/TensorRT-LLM/blob/2b49149c116ba72d7abb21646825f3d29114b798/tests/unittest/_torch/attention/test_trtllm_paged_context_fmha_gate.py#L344-L389)取 Q/KV 头 16/8、D=128、输出尺度 2，先写 24 再续 16，最后做 decode。逐段确认 Q/K/V 仍为浮点计算，低比特输出解码后应[全有限、余弦达阈值、平均绝对值之比在 0.9–1.1](https://github.com/NVIDIA/TensorRT-LLM/blob/2b49149c116ba72d7abb21646825f3d29114b798/tests/unittest/_torch/attention/test_trtllm_paged_context_fmha_gate.py#L334-L341)。硬件不符的跳过项不计通过。

</details>
