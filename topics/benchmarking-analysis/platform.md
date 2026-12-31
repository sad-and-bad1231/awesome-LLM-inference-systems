<a name="评测与系统分析--组织资源与实验平台"></a>

# 评测与系统分析 · 组织与固定平台

[← 专题入口](../benchmarking-analysis.md) · [工业实现](industry.md) · [研究问题与论文](papers/README.md)

[固定平台实验](#固定平台实验) · [真实负载回放](#真实负载回放) · [上游与跨平台资料](#上游与跨平台资料) · [组织资源 · 公开 MOD](#组织资源--公开-mod) · [历史实验复核](#历史实验复核)

对齐计划、实际发送和服务端时间，重算逐请求的联合达标率。 [版本、设备与记录方法](../README.md#固定实验平台)

**先算多少请求完整且按时返回。** 每秒多生成一些 token，用户可能等得更久。给同一批逻辑请求编号，冻结输入、到达和质量条件，把请求达标率和每秒合格请求数一起报告，再用同一负载定位时间花在哪里。下文区分 CPU 核验、作者历史实测与上机方案。本页没有新增设备跑数。

| 手边有什么 | 从哪一步开始 | 先看哪项证据 |
|---|---|---|
| 只有 CPU | [伪造一条中途报错的流](#流式成功与失败)或[跑组内回放探针](#从请求到多轮任务) | HTTP 成功、首轮成功、会话完成分别计数 |
| 一张 910B2 和本地模型 | [端到端对照](#先复现客户端排队) → [诊断慢步](#从慢请求追到设备) | 同一 ID 的首字、队列和完成时刻，再找对应的 step 与 rank |
| 生产形状或匿名日志 | [检查时间、长度与复用](#真实负载回放) → [选择回放器](#从请求到多轮任务) | 到达、历史内容、会话依赖能保留到哪一层 |
| 已有优化数字 | [复算分母](#历史实验复核) → [审查受损请求](#吞吐提高哪些请求反而变慢) | 每个独立进程或配对、受保护的尾延迟、质量与负结果 |

还可按问题跳转到[达标复算](#延迟起点与达标交集)、[微基准](#微基准与整机验收)、[950DT 选路](#内核快了多少能兑现到服务)、[SGLang 与 AIPerf](#同一文件在-sglang-和-aiperf-中意味着什么)、[组内采集](#组织实验的观测条件)或[图档位对照](#图档位与独立重复)。

<a name="固定版本源码"></a>

## 在同一套服务上做对照

### 固定平台实验

[固定实验平台](../README.md#固定实验平台) · vLLM `v0.32.0` + vLLM-Ascend `v0.32.0rc1`

#### 先复现客户端排队

**CPU 先验算。** 四条请求定在 0、20、40、60 ms 发出。假设各占一个名额 100 ms，拿到名额后 30 ms 出首包。只给一个名额时，客户端报的四个 TTFT 都是 30 ms。从计划算却是 30、110、190、270 ms，按 70 ms 门槛只过 1 条。放开到四个名额才全部通过。实机要检查压力是否转移到了服务端。

<details>
<summary>用四条请求检查发压器是否隐藏了等待</summary>

```python
from heapq import heapreplace
for cap in (1, 4):
    free = [0] * cap
    times = []
    for plan in (0, 20, 40, 60):
        start = max(plan, free[0])
        heapreplace(free, start + 100)
        times.append(start + 30 - plan)
    print(cap, times, sum(t <= 70 for t in times))
```

这是确定性的排队算例。实际请求到达时刻、服务时间和并发上限会相互影响。先冻结外部计划，异步创建任务，另记到手的名额、连接与服务入场。用固定数量的虚拟用户收到完整回复再发下一条时，系统越慢，新请求越少。两种实验分开报告。

</details>

<details>
<summary>910B2 上机第一步，启动服务并留一条原始流</summary>

以下用单张 910B2（A2）、本地完整 Qwen3-0.6B、FP16、TP1、无投机和外部 KV 连接器，关闭前缀缓存，先隔离客户端并发。结合[Core 的 Python 要求](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/pyproject.toml#L23-L35)和[固定版兼容矩阵](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/community/versioning_policy.md#L20-L26)，设备环境选 Python 3.11 或 3.12、CANN 9.2.1、PyTorch 2.10.0、torch_npu 2.10.0.post7，按需核对 Triton Ascend 3.6.0.post2 与 Mooncake 0.3.14.rc1。记录驱动、镜像摘要、实际安装路径、两仓提交与本地补丁、模型和 tokenizer 修订。安装版本相同的两个环境仍可能加载不同的代码。

在独占的测试环境中把两端 `MODEL` 设成同一个本地目录。一个终端启动服务，另一个终端运行客户端，把文件写到新的实验目录。

```bash
export MODEL=/path/to/Qwen3-0.6B
python3 -m pip show vllm vllm-ascend torch torch-npu
vllm serve "$MODEL" --host 127.0.0.1 --port 8000 --tensor-parallel-size 1 \
  --dtype float16 --max-model-len 8192 --max-num-seqs 8 \
  --no-enable-prefix-caching --enable-per-request-metrics --enable-prompt-tokens-details
```

```bash
export MODEL=/path/to/Qwen3-0.6B
export VLLM_USE_RUST_BENCH=0 PYTHONHASHSEED=0
curl -fsS http://127.0.0.1:8000/health
curl -fsS http://127.0.0.1:8000/v1/models
python3 - <<'PY' > preflight.json
import json, os
request = dict(model=os.environ["MODEL"], prompt="Counting 1 2", n=1,
               max_tokens=8, temperature=0, ignore_eos=True, return_token_ids=True,
               stream=True, stream_options=dict(include_usage=True))
print(json.dumps(request))
PY
curl -fsSN http://127.0.0.1:8000/v1/completions \
  -H 'Content-Type: application/json' -H 'X-Request-Id: preflight-1' \
  --data-binary @preflight.json > preflight.sse
```

</details>

<details>
<summary>核对首包、输入输出 ID、结束原因与 usage 末包</summary>

**先查响应。** 下面检查只适合当前 [completions 单行 data 格式](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/openai/completion/serving.py#L404-L425)与[结束顺序](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/openai/completion/serving.py#L480-L504)。在客户端结果目录用普通模式 Python 执行，保留断言。只按换行符拆行，避免把 JSON 文本中的 U+2028 当作换行。当前请求没开持续统计，故非末包有 usage 也要拒绝。将输出 ID 与独立的贪心参考对齐时，使用原始 ID 序列，不能只比较长度或排除特殊 token 后的文本。若缺提示 ID，先查服务是否回传、是否[跳过空 prefill 片](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/openai/completion/serving.py#L365-L380)或被代理裁剪。缺少计时字段时单列无法归因，不按 0 补。

```python
from pathlib import Path
import json, math

raw = Path("preflight.sse").read_text(encoding="utf-8")
assert raw.endswith("\n\n")
lines = raw[:-1].split("\n")
assert len(lines) % 2 == 0 and all(not s for s in lines[1::2])
assert all(s.startswith("data:") for s in lines[::2])
data = [s[5:].strip(" \t") for s in lines[::2]]
assert data and data[-1] == "[DONE]" and data.count("[DONE]") == 1
events = [json.loads(s) for s in data[:-1]]
assert len(events) >= 2 and all("error" not in e for e in events)
assert all(isinstance(e["id"], str) and e["id"].strip() for e in events)
assert len({e["id"] for e in events}) == 1
tail = events[-1]
assert tail["choices"] == []
assert all(e.get("usage") is None and len(e["choices"]) == 1 for e in events[:-1])
choices = [e["choices"][0] for e in events[:-1]]
assert all(c["index"] == 0 for c in choices)
assert choices[-1]["finish_reason"] == "length"
assert all(c.get("finish_reason") is None for c in choices[:-1])
ids = [i for c in choices for i in (c.get("token_ids") or [])]
prompts = [c["prompt_token_ids"] for c in choices if c.get("prompt_token_ids")]
u = tail["usage"]
assert all(type(u[k]) is int for k in ("prompt_tokens", "completion_tokens", "total_tokens"))
assert len(ids) == u["completion_tokens"] == 8
assert len(prompts) == 1 and len(prompts[0]) == u["prompt_tokens"]
assert all(type(i) is int and i >= 0 for i in ids + prompts[0])
assert u["total_tokens"] == u["prompt_tokens"] + u["completion_tokens"]
for key in ("time_to_first_token_ms", "queue_time_ms"):
    x = tail["metrics"][key]
    assert type(x) in (int, float) and math.isfinite(x) and x >= 0, key
print(tail["id"], len(ids), tail["metrics"])
```

</details>

<details>
<summary>定义 queue_trial，跑 128 条请求的短测并保留明细</summary>

**再做成组测量。** 下面是一次检查流程的短测。发压端路径、硬件与资源占用也要记录。

```bash
queue_trial() {
  vllm bench serve --model "$MODEL" --backend openai \
    --base-url http://127.0.0.1:8000 --endpoint /v1/completions \
    --dataset-name random --random-input-len 512 --random-output-len 64 \
    --random-range-ratio 0 --temperature 0 --ignore-eos --seed "${3:-7}" \
    --num-prompts 128 --request-rate 4 --burstiness 1 --max-concurrency "$2" \
    --ready-check-timeout-sec 0 --num-warmups 0 --request-id-prefix "$1-" \
    --metric-percentiles 50,95,99 \
    --percentile-metrics ttft,tpot,itl,e2el,client_queue_time,e2el_including_client_queue \
    --goodput ttft:500 tpot:50 e2el:4000 \
    --save-result --save-detailed --result-filename "$1.json"
}
queue_trial warm 1 8 && queue_trial A1 1 && queue_trial A2 1 && queue_trial B1 8
```

- **预热。** 单次请求只验协议。正式测量前用同形状的独立请求预热到编译、捕图结束，舍弃示例中的 `warm` 轮。关闭预热和就绪请求时必须自行确认服务已就绪。更换配置后从相同冷暖状态重做。原始响应、本地路径与生成文本只在受控实验目录保存。
- **确认客户端。** 固定版可[转交 Rust 二进制](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/cli/benchmark/main.py#L23-L35)，这里选 [Python 入口](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/cli/benchmark/serve.py#L4-L22)。[随机负载](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/datasets/datasets.py#L1887-L1918)固定输入输出的目标长度，显式[指定贪心](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L2177-L2207)。字符串 prompt 还可能[经服务端分词对齐](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L81-L153)。比较请求序号、实际输入 ID 摘要与 `input_lens`，核对输出长度和逐条结束原因。强制等长用于比较工作量，自然 EOS 与任务评分另跑。
- **先做 A/A。** A1、A2 同配置，用于发现缓存、编译、客户端事件循环或频率漂移。B1 只改并发上限。示例阈值单位为毫秒，128 条足以查字段，p99 只由尾部极少量样本决定。正式对照预先约定目标、可接受退化、负载档和独立重复数。每对按相同流程起新进程、预热并交替 AB/BA，保留每对差值、顺序与不确定性。A/A 也出现同级别波动就暂缓归因。若队列接近零，先在 A 单独扫描速率，再在同一个有压档重做两臂。只放宽客户端名额也可能把等待移到服务端，必须同时看两端。

第三个参数控制随机种子。预热用 8，测量用 7。上机复核要查实际输入摘要、预热是否覆盖计划中的各个图档。两臂使用同一套预热流程并排空。若基线预热只触发单请求图档，而测试还会出现混排大批次，先补同样的混排预热再读稳态指标。另测冷启动时明确区分空 KV、空编译缓存和未捕图。

**另存协议证据。** [详细结果](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L1278-L1302)没有逐条终态、原始流或响应 ID。单独做诊断时可在命令里加 [`--extra-body '{"return_token_ids":true}'`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L1957-L1965)。需自行在[请求函数](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/lib/endpoint_request_func.py#L221-L293)收到字节后、去空白前记录单调时刻、序号和字节，按协议还原事件，检查上面的断言。以计划行号和尝试号关联，连接池等待与请求头发送可参考 [SWE 的 aiohttp 回调](https://github.com/vLLM-HUST/swe-prefix-reuse/blob/ef43ced21e870e2faa1122f89f831ddf39443bf6/src/swe_prefix_reuse/arrival_runner.py#L51-L75)。每次记录写入的耗时或丢弃数。额外回显会增加字节量，两臂都要做同样的诊断，并用轻量记录保留正式轮次的终态。

</details>

**正式对照。** 上面的短测用来查字段。另起两次同配置 A/A 检查漂移，再按 A₁、B₁、B₂、A₂ 跑两对。每轮用独立结果目录，重启服务，按同一流程预热后排空，关闭采集，复用同一份输入和到达计划。A 限 1 个客户端名额，B 限 8 个，其他项不动。逐对报 B−A，连同计划迟到、服务等待、失败和合格数一起看。两对反向或效果落在 A/A 波动内，就先增加独立重复。

#### 延迟起点与达标交集

先为每个计划 ID 保留一行。达标率用完整、正确且同时过线的唯一 ID 数除以计划数，goodput 用同一分子除以声明的秒数。超时、未发出和未排空分列，重试成功只交付一次。

若 1,000 条成功请求中首字和 TPOT 各有 9 条超限，两个 p99 即使都合格，超限 ID 重合时有 991 条同时合格，完全错开时只有 982 条。先比对 `completed + failed`、计划数与各数组长度，再算交集。没有计划和终态明细时，只报告能复核的内置口径。

<details>
<summary>从计划到完成逐条重建时间，区分三种起点和两个窗口</summary>

**客户端排队改变了哪个达标指标？** 在 910B2 上固定请求顺序、计划到达、随机种子、缓存冷热与服务配置，只改 `--max-concurrency`。[客户端等待](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L969-L985)从创建任务前计到请求函数打点，含调度和等待并发名额，不含创建任务前的迟到。[汇总](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L1318-L1327)只在设置并发上限时计算成功请求的队列分布，含等待的 E2EL 还要求 `request_rate` 有限。[生成任务默认只选 TTFT、TPOT、ITL](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L2207-L2215)，要看两项额外分布，须在 `--percentile-metrics` 中[显式列出](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L1357-L1380) `client_queue_time,e2el_including_client_queue`。先查完成数，空列表也可能显示为 0。测冷前缀时指定 `--ready-check-timeout-sec 0 --num-warmups 0`，另用不共享前缀的请求预热，避免[就绪检查与预热](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L843-L919)先用首条输入。

**判读**　[内置 goodput](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L605-L663)按请求函数起点逐条判断成功请求是否同时达标，不含客户端等待。`completion_tokens` 缺失或为 0 时重分词，无 tokenizer 时回退为 1。多 token 请求的 TPOT 为 `(E2EL − TTFT) / (输出数 − 1)`。输出数 ≤1 时按 0 参与判断，却不进入均值。另按计划到达重算 TTFT 和 E2EL，单列失败、超时和未发出的请求。起点前移不改变首个输出后的 TPOT，不能把两个分布的 p99 相加。

**边界示例**　计划 0 ms 到达，[创建任务前](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L1070-L1081)已是 15 ms，[completions 在调用 `session.post` 前](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/lib/endpoint_request_func.py#L228-L270)打点为 40 ms，首个非空 `choices` 列表在 80 ms 到达。内置 TTFT 为 40 ms，加客户端等待后为 65 ms，从计划到达算是 80 ms，按 70 ms 门槛就会翻转。40 ms 不是网卡发包时刻，80 ms 也未必已有可见文字。

**如何复算？** 在 [`get_request`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L454-L516) 保存每条 `delay_ts` 和生成器起点的单调时钟。有限固定速率、无 ramp、非零累计间隔下，`burstiness=1` 的原始间隔服从指数分布，随后统一缩放，示例末次计划到达为 128/4 = 32 秒。计划时间 `P` 是起点加偏移。生成器用 `time.time()`，请求用 `perf_counter()`，不要直接相减。每次尝试记录 `run / 原始序号 / attempt / x-request-id / 响应 id` 的对应关系。[客户端设置请求头](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/lib/endpoint_request_func.py#L139-L146)，[服务会构造 completion ID](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/openai/completion/serving.py#L138-L145)。保留映射，别假定字符串完全相同。

| 要重建的时间 | 计算或采集方法 |
|---|---|
| 创建前 `C`、函数起点 `S` | 明细数组按提交顺序对齐。`S=start_times[i]`，`C=S-queue_times[i]`。`C-P` 才是上游迟到，标准 JSON 缺 `P`。 |
| 首事件 `F`、末事件 `L` | 成功请求取 `F=S+ttfts[i]`、`L=S+latencies[i]`，均用秒。另在 SSE 解析处按单调钟记录首个非空 ID、可见文本及结束事件。录屏、`curl` 输出文件和整包时间无法还原逐 token 时刻。 |
| 计划口径 | 对该 ID 先算 `F-P` 与 `L-P`，再与 TPOT、正确性和最终状态逐条求交集。若用户要求的是可见文字，另用首个可见文本时刻。单 token 请求的 TPOT 单列为无区间，复算内置规则才取 0。 |
| 两种分母 | [内置 req/s](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L744-L752) 用通过条数除以[含等待任务结束的计时段](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L1011-L1090)。另冻结计划窗口、完成截止与排空策略。联合达标率除以计划数，达标吞吐除以观测秒数，排空期完成另列。全量输出 tok/s 和合格请求/s 分报。 |

</details>

<details>
<summary>重算 A1.json，CPU 样例从内置 64 条降为含排队的 32 条</summary>

**先复核 A1 的内置分数。** 在结果目录运行。只接受上面固定 64 输出、客户端全成功的样例。[原始明细](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L1280-L1299)用秒，第一列为完成数，后面依次为内置合格数、含客户端等待的合格数、因此失去资格的请求数。最后一项只反映 `C→S`。还没有正式判定协议、内容和计划到达口径。

```python
import json, math

with open("A1.json") as f:
    d = json.load(f)
n = d["completed"]
assert n == d["num_prompts"] == 128 and d["failed"] == 0
assert d["total_output_tokens"] == n * 64 and 0 < d["duration"] < math.inf
cols = [d[k] for k in ("output_lens", "ttfts", "latencies", "queue_times", "errors")]
assert all(len(col) == n for col in cols)
good = with_queue = 0
for length, first, last, wait, err in zip(*cols):
    assert all(math.isfinite(x) for x in (first, last, wait))
    assert not err and length == 64 and 0 <= first <= last and wait >= 0
    tpot_ok = (last - first) / (length - 1) <= 0.050
    good += tpot_ok and first <= 0.500 and last <= 4
    with_queue += tpot_ok and first + wait <= 0.500 and last + wait <= 4
assert math.isclose(good / d["duration"], d["request_goodput"])
print(n, good, with_queue, good - with_queue)
```

在 CPU 上用固定版 `calculate_metrics` 做过一次合成校验。把 `(首片, 末片, 等待)` 的 `(0.49,1,0.02)`、`(0.51,1,0)`、`(0.1,3.9,0.1)`、`(0.4,1,0.01)` 各重复 32 次，每次完成 64 个 token，设总时长 34 秒。四组依次是计入等待才超时、首片超时、TPOT 超时、全部通过。复算打印 `128 64 32 32`，与内置合格数一致。这个样例只验计量逻辑。

若断言失败，先对齐请求预算、错误、usage 与终态，保留失败的计划 ID。不要删掉坏行再缩小分母。要保存 `P`，可在隔离副本中紧挨 [`start_ts = time.time()`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L507-L515) 采一次 `p0 = time.perf_counter()`，把 `p0`、`delay_ts` 和原始序号留在内存，结束后再导出。两臂偏移逐项相同比只报同一 seed 更有说服力。若系统墙钟跳变，丢弃这组计时并保留原因。

</details>

#### 流式成功与失败

先用一个负例验客户端。发出一个正常输出事件后，让连接正常结束，故意漏掉结束标记。若这也算成功，就另存原始流，并行核对结束原因、末包、token 数和协议终态。流里两个事件相隔 80 ms，只观察到一次 ITL。包里每个 token 何时可见仍然未知。

<details>
<summary>对齐三种 TTFT、事件与 token、HTTP 200 内的错误</summary>

**同名 TTFT 从哪儿起算？** 对流式 completions，逐请求记录 SSE 事件时刻和末包计时字段。固定版[客户端](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/lib/endpoint_request_func.py#L255-L287)把最后一次非空 `choices` 当作 E2EL 终点，尾部 usage 只更新 token 数。[同版 chat](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/lib/endpoint_request_func.py#L429-L451) 首次 `choices` 里的 `delta.content` 也可能为空。即使指定 `--save-detailed`，其[结果字段](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L1278-L1302)也未保存下列服务端分段。

- 开启 [`--enable-per-request-metrics`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/docs/features/per_request_metrics.md#L60-L69) 并保留统计。单 prompt、`n=1` 且请求或服务端要求返回 usage 时，[末个 usage 包](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/openai/completion/serving.py#L458-L492)才可携带逐请求计时。[`queue_time_ms`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/generate/base/serving.py#L59-L85) 从入队到调度，`time_to_first_token_ms` 从[首次调度到首个输出批的引擎时间戳](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/metrics/stats.py#L547-L575)。缺时间戳的字段按缺测处理。两段相加仍不含客户端等待和返回路径。

- [Prometheus 首 token 直方图](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/metrics/loggers.py#L1284-L1287)另用[本轮统计时刻减请求 `arrival_time`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/metrics/stats.py#L501-L523)，单位为秒。某请求若入队后等 30 ms、调度后再等 10 ms，逐请求的服务端 TTFT 是 10 ms。勿用它替换客户端 TTFT，也不要把 30 ms 再加到含排队的读数上。

**把流式事件当 token 会怎样？** 用 CPU 模拟一秒观测窗，收到两次非空 `choices`，相隔 125 ms，末尾 usage 报 5 个输出 token。[峰值分桶](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L696-L724)只记 2 次事件，窗口平均却是 5 tok/s，TPOT 为 31.25 ms。固定 `stream_interval`，可给 `bench serve` 加 [`--extra-body '{"return_token_ids":true}'`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L1957-L1964)，另存原始 SSE，数每片实际交付的 ID。

**失败如何入账？** HTTP 200 下，首个 `choices` 后收到 `error` 并正常结束，[固定版客户端](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/lib/endpoint_request_func.py#L242-L289)仍可能计成功。[示例代理](../distributed-serving/platform.md#固定平台实验)也可能只转发首片。核对原始流中的错误、结束原因与 `[DONE]`。按计划到达重算 TTFT 和 E2EL，成功且联合达标的请求数除以计划请求数。重试最多计一次达标，所有尝试都计成本。

</details>

<details>
<summary>CPU 假会话，依次试晚到错误、正常 EOF 和传输异常</summary>

**CPU 反例。** 在装好对应 Python 客户端依赖的环境运行下面的假会话，无网络请求。对照三行 SSE，若客户端只要求收过 `choices`，中间的错误能被正常 EOF 掩盖。再只保留第一行数据，让流自然结束，验证客户端是否自行检查协议完整性。换版结果见[上游与跨平台资料](#上游与跨平台资料)。

```python
import asyncio
from vllm.benchmarks.lib.endpoint_request_func import (
    RequestFuncInput, async_request_openai_completions,
)

class Fake:
    status = 200
    def post(self, **kwargs):
        self.content = self
        return self
    async def __aenter__(self):
        return self
    async def __aexit__(self, *args):
        pass
    async def iter_any(self):
        yield b'data: {"choices":[{"text":"x"}]}\n\n'
        yield b'data: {"error":{"message":"late error"}}\n\n'
        yield b'data: [DONE]\n\n'

r = RequestFuncInput("a", "http://127.0.0.1/v1/completions", 1, 2, "dummy")
out = asyncio.run(async_request_openai_completions(r, Fake()))
print(out.success, out.error)
```

将 `iter_any` 的后两行 `yield` 删除，得到正常 EOF。再在首行后加 `raise ConnectionError("cut")`，模拟读流抛错。前者仍判成功，后者判失败。失败样本也留在计划表里。

</details>

#### 从慢请求追到设备

选一个首字迟到的请求和一个同长度、同缓存状态的正常请求。先查客户端等待和服务排队，再找首轮分配到哪些步。若慢在生成中途，列出两次流事件之间的步，找混入的长 prefill、重算和慢 rank。如果缺少请求到批次、worker 或设备事件的关联，只能定位到该时间窗。

<details>
<summary>查调度分支、V2 runner、图模式和实际批次</summary>

1. **调度。** 在 [`EngineCore` 入口](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/core.py#L236-L246)核对是否有批队列。对齐 [`step`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/core.py#L657-L687) 或 [`step_with_batch_queue`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/core.py#L698-L785) 的 `schedule → execute_model → update_from_output`。队列路径的提交与收割可能跨轮，给调度输出和对应 future 同一个 step ID。保存请求到 step 的多对多关系、各请求调度 token 数、prefill/decode 混合、抢占与重算。
2. **执行。** 核对 `VLLM_USE_V2_MODEL_RUNNER` 和 [V2 选择日志](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/mrv2_utils.py#L99-L133)。未强制时普通文本默认 V2，`ngram`、独立 `draft_model` 等默认 V1。再查 [worker 实例化](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/worker.py#L595-L610)的实际类。V2 [进入父类](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/model_runner.py#L706-L752)前处理抢占，建图时[替换图管理器](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/model_runner.py#L1588-L1616)。[分派](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/model_runner.py#L1754-L1815)后记录 `batch_desc.cg_mode`、真实和补齐 token、rank。全零步可直接 `no_forward`。诊断时另开 [`--cudagraph-metrics`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/engine/arg_utils.py#L1670-L1678)核对分布。
3. **图与回退。** [执行分支](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/model_runner.py#L1992-L2045)区分 FULL、分段图、微批与 eager。Ascend FULL 根据 attention backend [选择两条回放路径](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/aclgraph_utils.py#L119-L199)。`ACL graph replay is active` 在 `_graph_relay` 中只打印一次，`_updatable_graph_replay` 另行更新任务。数两条分支的实际调用，缺一条日志不能断言没回放。另起进程加 `--enforce-eager` 只做诊断，保持输入、预算、runner 不变。若命中分布没变，先排查候选未触发。
4. **归因。** 按相同 prompt、KV 长度、真实 batch 和图档配正常步。客户端迟到上升先看连接池和事件循环，服务排队上升查准入与 KV 压力。若同形状步变慢，按 rank 查最后一次主机提交、等待依赖、核执行和通信。慢 collective 要拆开到达偏斜与到齐后的耗时。不同主机先校时，只计关键路径上没有被重叠隐藏的部分。用无采集、同负载对照复验假设。

**先找慢步。** 在单独的诊断进程中保留统计，启动时加 [`--enable-logging-iteration-details`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/engine/arg_utils.py#L1683-L1686)。按 engine 和 [Iteration 序号](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/metrics/loggers.py#L185-L215) 保存 context 与 generation 的请求数、调度 token 数、耗时和 KV 占用。[区分 dummy，排除零 token 调度](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/core.py#L578-L623)。[普通路径](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/core.py#L664-L685)提交执行后才对等待结果及可能的采样计时，[批队列路径](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/core.py#L765-L786)从取出 future 后计时。忙时前一批可能已经重叠执行。单看这列既没有请求 ID，也量不出整步设备耗时。

在可控副本额外保存 `run / engine / 调度序号 / request_id / 本步分配 token / rank`。异步时把序号随调度输出传到 worker，分别标记提交、执行和结果回收。按同一身份比较正常步与慢步的 host 空隙、设备活动区间并集和跨 rank 等待。若只有日志，可定位到混排时段，再做一次带身份标记的窄窗采集。

</details>

<details>
<summary>按窗读 /metrics，分别核对请求命中与 token 命中</summary>

**给服务排队找旁证。** 另一个终端在预热结束、测量中和排空后各取一次 `curl -fsS http://127.0.0.1:8000/metrics`，保存时间戳，长测周期采样。在相同模型和 engine 标签下读数。

- [等待原因](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/metrics/loggers.py#L537-L558) `vllm:num_requests_waiting_by_reason` 的 `capacity` 反映容量，`deferred` 还可能涉及 LoRA、KV 传输或阻塞。对齐 [KV 使用量](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/metrics/loggers.py#L619-L627)和[抢占](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/metrics/loggers.py#L738-L749)，`kv_cache_usage_perc=1` 即满。只凭一个时刻的满载不能解释一轮尾延迟。
- [本地前缀计数](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/metrics/loggers.py#L661-L680)用窗末减窗初的 `vllm:prefix_cache_hits_total` 除以同窗 `vllm:prefix_cache_queries_total` 增量，两者都数 token。分母为零、服务重启或缺序列时不报比率。[外部连接器](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/metrics/loggers.py#L1167-L1188)另计。重试、抢占、窗口边界与 trace 中的原始请求分母逐项核对。
- [TTFT、E2EL、排队直方图](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/metrics/loggers.py#L930-L981)各看桶增量和 `_count`。聚合分布不能定位具体慢请求，转回原始流和 step 映射。`--cudagraph-metrics` 的[日志](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/metrics/loggers.py#L242-L249)还依赖 scheduler 回传统计，空日志要查 [runner 是否实际生成](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/worker/gpu/model_runner.py#L1800-L1814)。

单独复验 APC 时开启前缀缓存，固定一组输入按同一顺序跑冷、热两轮，中间不重启。记录预热是否触碰这批前缀、块大小、驱逐与抢占。服务开启 [`--enable-prompt-tokens-details`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/launchers/cli_args.py#L148-L152)，取[末包](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/openai/completion/serving.py#L447-L474) `usage.prompt_tokens_details.cached_tokens`。缺失要报覆盖率。两条输入长 100、900，若命中 90、0，按请求有过命中为 1/2，按 token 是 90/1,000。这个算例只验加权。

[本地查询](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/kv_cache_manager.py#L249-L301)会跳过禁用或禁止读缓存的请求，完整命中也要至少保留最后一个 token 重算。普通全注意力、无外部 KV、只复用完整 16-token 块时，重复输入长 512 最多复用 496，长 513 可达 512。引擎块大小与回放文件的 hash 粒度分开填。CPU 调用 [`PrefixCacheStats.record`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/metrics/stats.py#L138-L155) 追加一条抢占后查询 100、命中 16，普通计数仍是 90/1,000，抢占项另存。[导出计数](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/metrics/loggers.py#L1167-L1185)和[本地、外部、实际计算量拆分](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/metrics/stats.py#L327-L346)要分开核查。

</details>

<details>
<summary>采集第 2–4 次调用，处理窗口错位和启动失败</summary>

**910B2 采集窗口覆盖了哪几步？** 在[自动选择且未启用 Xlite](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/platform.py#L1480-L1489)的 [A2 默认 NPUWorker](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/device/hardware_profile.py#L294-L307) 上，通过[启动配置](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/developer_guide/performance_and_debug/service_profiling_guide.md#L36-L56)指定 `profiler=torch`、`torch_profiler_dir` 和窗口。`/start_profile` 的[请求体](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/serve/profile/api_router.py#L18-L45)虽接受 `delay_iterations`、`max_iterations`，但[执行器](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/executor/abstract.py#L285-L308)会在 RPC 前[检查签名](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/executor/abstract.py#L42-L51)，即便单次传入 0 也会拒绝。[本版 worker](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/worker.py#L1360-L1388)只接收开关和名称前缀，首次创建带 rank 后缀的实例，重启沿用首次名称。

例如服务启动时设 `delay_iterations=2, max_iterations=3`。若成功启动且无提前停止，worker 在[调用 runner 前](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/worker.py#L888-L908)推进计数，[第 2 次开始、第 5 次停止](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/profiler/wrapper.py#L130-L190)，覆盖第 2–4 次调用。[TorchNPU 封装](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/profiler/torch_npu_profiler.py#L36-L86)的 `_profiler_step()` 每次返回 `True`，计数不按请求数或输出 token 数。它同时采 CPU 和 NPU，与 `msmonitor_use_daemon` 互斥，`torch_profiler_with_stack` 控制 `with_modules`，算子栈固定关闭。即使 worker 自动停止，也要调 [`/stop_profile`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/async_llm.py#L1094-L1135) 关闭会话。

**采集一次。** 完成无 profiler 的性能轮后，诊断进程在原 `vllm serve` 命令追加下列参数，换一个新的本地输出路径。预热完成后在客户端终端运行。

```bash
# 追加到服务启动参数
# --profiler-config '{"profiler":"torch","torch_profiler_dir":"./trace-01","delay_iterations":2,"max_iterations":3,"torch_profiler_with_stack":false}'
(
  curl -fsS -X POST http://127.0.0.1:8000/start_profile || exit 1
  trap 'curl -fsS -X POST http://127.0.0.1:8000/stop_profile' EXIT
  queue_trial diagnosis 8
)
```

采集控制口只用于隔离测试服务。启动失败就停下检查，[未配 profiler 时路由未注册](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/serve/profile/api_router.py#L56-L65)。压测失败也执行停止。也可只给 `bench serve` 加 `--profile`，它在[开始](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L938-L946)和[结束](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L1459-L1468)时各发[无请求体的 POST](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/lib/endpoint_request_func.py#L159-L184)，请求失败未必终止测速。对每个 rank 的 `*ascend_pt` 目录按指南运行 `torch_npu.profiler.profiler.analyse(目录)`，检查 `ASCEND_PROFILER_OUTPUT` 下的 [`trace_view.json`、`kernel_details.csv` 和 `operator_details.csv`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/developer_guide/performance_and_debug/service_profiling_guide.md#L87-L115)。若三步窗口只覆盖首批 prefill，延后或扩窗重新采集。比较同一诊断配置下不开和开启采集的扰动，不能拿采集轮替代无采集成绩。

**控制口成功仍要验文件。** 用固定版 [`WorkerProfiler`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/profiler/wrapper.py#L86-L163) 的原始计数逻辑，CPU 替换底层启动、停止，连续六次 `step()` 后读取 `is_running`。正常为 `011100`。第 2 次模拟启动异常，得到 `000000`。[启动封装](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/profiler/wrapper.py#L86-L101)记警告，会话仍 active，后续步已错过启动条件。检查 worker 日志及每个 rank 产物，显式 [stop 复位](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/profiler/wrapper.py#L176-L190)后再 [start](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/async_llm.py#L1094-L1135)，本例恢复 `011100`。

[固定封装](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/profiler/torch_npu_profiler.py#L47-L86)选择 Level1、Text。先查实际导出类型。下文历史 SQLite 复查需要对应的数据库和同一次采集的辅助文件，不能假设文本导出已有这些文件。

</details>

#### 微基准与整机验收

把慢步的输入长度、batch、布局和图模式带到本地复现。先验分支命中与结果，再测局部耗时。最后回到无采集的端到端对照，检查被拖慢的那组请求是否受益。

<details>
<summary>latency、throughput、serve 各自能证明什么</summary>

**同一条路径，三次缩小范围。** 在单独的离线进程运行下面两个命令，先停掉占同一张卡的测试服务。两者都将采样温度设为 1，忽略 EOS。它们与贪心在线负载的工作量不同，不能直接相减求网络开销。

```bash
vllm bench latency --model "$MODEL" --dtype float16 --tensor-parallel-size 1 \
  --input-len 512 --output-len 64 --batch-size 8 --no-enable-prefix-caching \
  --num-iters-warmup 5 --num-iters 15 --output-json latency.json
vllm bench throughput --model "$MODEL" --dtype float16 --tensor-parallel-size 1 \
  --backend vllm --dataset-name random --num-prompts 128 --random-input-len 512 \
  --random-output-len 64 --num-warmups 8 --no-enable-prefix-caching \
  --output-json throughput.json
```

| 边界 | 读数与下一步 |
|---|---|
| HTTP 服务 | 用上面的 `queue_trial` 判定影响是否在真实并发、正确性和联合 SLO 下仍存在。随机负载的 `inf` 立刻创建任务，有限速率才按间隔生成，`--self-timed` 另按 trace 偏移发起。 |
| 本地引擎 | [latency](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/latency.py#L84-L141) 反复跑同一批随机 ID 的 `generate`，必要时引擎会拆批。加 [`--profile`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/latency.py#L142-L166) 后跑一次采集就返回，拿不到同一轮稳态分位数。[throughput](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/throughput.py#L93-L117) 跑整组请求，[能拿到 RequestOutput 时数真实 ID，否则回退预期长度](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/throughput.py#L1076-L1125)。随机数据[优先取 `--random-*-len`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/throughput.py#L708-L736)。JSON 的 `tokens_per_second` 含输入，输出速度看标准输出。 |
| 算子或元数据 | 取真实慢步的 dtype、shape、stride、槽位与图模式先跑正确性，再隔离预热和反复调用。计时前后同步设备或使用同流事件，保留原始样本。确认真实流量中该分支的次数、占比与依赖关系，重新测端到端，重叠掉的节省不会等量转为用户收益。 |

吞吐示例的 8 条[预热输入](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/throughput.py#L1014-L1022)用 seed+1。另起进程只加 [`--prequeue-requests`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/throughput.py#L125-L151)，暂停调度后开始计时，全部入队再唤醒，直到取回输出。入队和唤醒仍在计时内。逐步对照首批组成和后续气泡，勿把差值当纯调度成本。仅用于支持该操作的[同步 vLLM 后端](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/throughput.py#L636-L641)。

**复用 Ascend 基准时先展开配置。** [官方脚本](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/benchmarks/scripts/run-performance-benchmarks.sh#L217-L265)同一服务依次测多个 QPS。[serving 测例](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/benchmarks/tests/serving-tests.json#L1-L54)用 1、4、16、inf，每档 200 条。VL 用 Vision Arena，并带 `no_stream`，文本 Qwen3-8B 用 ShareGPT、`dummy` 权重与 `disable_log_stats`。[latency](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/benchmarks/tests/latency-tests.json) 和 [throughput](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/benchmarks/tests/throughput-tests.json) 的权重、数据也不同。按 [JSON 转参数规则](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/benchmarks/scripts/run-performance-benchmarks.sh#L39-L53)核对本地 `--help`，注意 [`--no-stream` 只影响数据加载](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/datasets/datasets.py#L1613-L1617)，[chat 的 HTTP 请求体](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/lib/endpoint_request_func.py#L386-L397)仍设置 `stream=true`。逐请求计时与关闭统计冲突。**共享机不要直接运行总脚本**，其[清理函数](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/benchmarks/scripts/run-performance-benchmarks.sh#L77-L86)会按进程名结束其他 Python/VLLM 进程并删除本地配置。按目标单独调用 CLI，质量验收必须换回真实权重。

</details>

<details>
<summary>逐项核对 910B2 与 950 的缓存写回及回退</summary>

**复核 910B2 与 950 的缓存写回。** 按[工业页的分派条件](industry.md#昇腾算子评测与整引擎验收)填写下表。先核对[设备识别](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/device/hardware.py#L25-L75)和[适配器](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/device/device_op.py#L2096-L2105)，在 [indexer](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/indexer.py#L278-L310) 分开记录 K 和可选的 scale 写入。固定 BF16、二维行写、行内连续、行间不重叠和合法槽位。每次只改目标行间距，另列缺算子的结果。

| 设备 | 连续目标 | 行间有空隙 |
|---|---|---|
| [910B2 / A2](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/device/hardware_profile.py#L281-L308) | 安装 SK 时走 [`npu_scatter_nd_update_sk`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/device/device_op.py#L94-L142)，否则走通用路径 | 同左 |
| [950 / A5](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/device/hardware_profile.py#L355-L365) | 有 [`npu_scatter_pa_cache`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/device/device_op.py#L1029-L1053) 时走 PA，否则走通用路径 | 通用 `npu_scatter_nd_update_` |

按[上游回归用例](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/tests/e2e/nightly/single_node/ops/singlecard_ops/test_scatter_nd_update_sk.py#L166-L221)核对三条路径的调用次数、原地址和整块字节，包括未写区域。910B2 只对照 SK 与通用分支，950 上 PA 的性能需单列。

在固定 Ascend 源码根目录执行 `python3 -m pytest -q tests/e2e/nightly/single_node/ops/singlecard_ops/test_scatter_nd_update_sk.py -k test_cache_adaptor_dispatch_preserves_backing_storage`。先看 [2,049 行的 contiguous、row_gap 与 offset](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/tests/e2e/nightly/single_node/ops/singlecard_ops/test_scatter_nd_update_sk.py#L164-L221)。断言按硬件预期检查调用次数，缺 SK 或 PA 时即使通用实现给出正确结果，也可能无法通过此派发测试。FP8 尚有能力门槛。该用例只验证分派和字节正确性，Qwen3-0.6B 冒烟未必调用 indexer。

</details>

#### 真实负载回放

**先核输入总数。** Mooncake Conversation 的 12,031 条请求中，99.92% 有更早出现过的完整前缀块，但这些块只占输入 token 的 37.33%。这是潜在复用量。实测要另查每条请求的 `cached_tokens` 与同窗查询和命中 token 增量。若把文件的 512 当作 16，同样的行只会展开出 4,616,000 / 144,793,823 个输入 ID，剩 **3.19%**。此时吞吐和命中率都不能用来比较原负载。

<details>
<summary>CPU 扫描三份文件，重算候选前缀、超长请求和错误块长</summary>

**文件行、时间和长度一项都不能丢。** [Mooncake FAST’25](https://github.com/kvcache-ai/Mooncake/blob/c5a92b45bc43b2b14cfd11b2081f07e5b292df92/FAST25-release/README.md#L17-L55) 的 Conversation 和 Tool & Agent 来自一小时在线数据的抽样，Synthetic 是 Poisson 到达。三者只公开相对毫秒、长度和前缀块 ID。不要混入早期 arXiv 单文件。按[公开 trace 快照](https://github.com/kvcache-ai/Mooncake/tree/ebb4dc703813154d759bf7db4d5484a214403465/FAST25-release/traces)逐文件检查，每行保留文件名和原始序号。对同一时间戳的请求先集体查询、后插入，只认更早时刻已有的最长连续相同前缀，每块 512 token，舍弃不足一块的尾部。

| 文件 | 有候选前缀的请求 | 候选前缀 token / 输入 token | 输入加输出超过 8,192 的行 |
|---|---:|---:|---:|
| conversation_trace.jsonl | 12,021 / 12,031（99.92%） | 54,058,496 / 144,793,823（37.33%） | 5,570 |
| toolagent_trace.jsonl | 23,592 / 23,608（99.93%） | 115,716,608 / 202,940,084（57.02%） | 5,282 |
| synthetic_trace.jsonl | 1,761 / 3,993（44.10%） | 39,802,880 / 61,194,628（65.04%） | 2,121 |

本页用 CPU 分别按前缀首次出现时间、按时间分组的前缀树核对，三份文件的请求与 token 计数一致。复算时可用下列等价方法。只描述潜在共享，不模拟 prefill 何时完成、实际 KV 容量、淘汰或传输。若直接删除超长行，后续请求失去的前缀也要重算。

```python
import json
from pathlib import Path

for path in sorted(Path("FAST25-release/traces").glob("*_trace.jsonl")):
    first = {}
    hits = matched = total = over = rows = 0
    prev = -1
    wrong = 0
    with path.open() as f:
        for line in f:
            r = json.loads(line)
            t, n, ids = r["timestamp"], r["input_length"], r["hash_ids"]
            assert t >= prev and 512 * len(ids) >= n
            wrong += min(n, 16 * len(ids))
            prev = t
            best = 0
            for k in range(1, n // 512 + 1):
                if first.setdefault(tuple(ids[:k]), t) < t:
                    best = k
            rows += 1
            hits += best > 0
            matched += 512 * best
            total += n
            over += n + r["output_length"] > 8192
    print(path.name, rows, hits, matched, total, over, wrong, round(100 * wrong / total, 3))
```

CPU 独立按时间分组再用前缀树核对了 39,632 行。块长误设为 16 时，三份文件按表中次序只剩 4,616,000、6,553,856、1,949,937 个输入 ID。这里根据展开上限复算总量。真实回放还需检查每条请求展开后的 ID、长度、时间和服务端实收量。

</details>

<details>
<summary>先验四条到达，再查全量抽样与缺失 hash</summary>

**只取前四条做一次到达校验。** 指向上述 Conversation 文件，它们全在 0 ms 到达，最大输入加输出 8,030，适合 8,192 上限。检查实际 token 预算。这里测一次突发，不能当长稳结果。先用无缓存服务，随后单独开启 APC 并确认实际命中。前四条同到达，按上表定义都没有更早的候选，调度先后仍可能造成实际复用。

```bash
export TRACE=/path/to/Mooncake/FAST25-release/traces/conversation_trace.jsonl
PYTHONHASHSEED=0 VLLM_USE_RUST_BENCH=0 vllm bench serve \
  --model "$MODEL" --backend openai --endpoint /v1/completions \
  --dataset-name timed_trace --dataset-path "$TRACE" --num-prompts 4 \
  --self-timed --timed-trace-chunk-hash-size 512 --timed-trace-sec-multiplier 0.001 \
  --seed 7 --temperature 0 --max-concurrency 4 --ready-check-timeout-sec 0 \
  --num-warmups 0 --save-result --save-detailed --result-filename first4.json
```

[固定版用法](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/docs/benchmarking/cli.md#L1089-L1112)和 [`TimedTrace` 展开器](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/datasets/datasets.py#L1456-L1511)按 hash 与块内实际长度生成合成 ID，缺 hash 不补块。锁定 Python、`PYTHONHASHSEED`、tokenizer 和展开后 ID 摘要。发布说明里的示例行有 14 个 hash、6,955 个输入 token、时间戳 27,482 ms，沿用[默认 16 和 1](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/datasets/datasets.py#L1689-L1710)只生成 224 个输入，计划时间变成 27,482 秒。[仅支持 vllm / openai completions，强制忽略 EOS](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L2141-L2162)，[按文件顺序](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/datasets/datasets.py#L1525-L1576)发起，过期不等。`--no-self-timed` 才改按速率生成。默认 `request_rate=inf` 即便有 trace 时间戳，也缺含客户端等待的 E2EL 汇总。保留原计划逐条复算。

**检查展开结果。** 本页从固定版提取 `TimedTrace.sample`、`_expand_prompt` 和 `_sample_token`，用 2,048 个占位 ID（排除 0）做 CPU 形状检查。[示例两行](https://github.com/kvcache-ai/Mooncake/blob/c5a92b45bc43b2b14cfd11b2081f07e5b292df92/FAST25-release/README.md#L31-L52)按 512、0.001 展开为 6,955 / 6,472 个 ID，偏移 27.482 / 30.535 秒，前 6,144 个 ID 一致。Conversation 文件前四行在默认参数下只有 224 / 240 / 240 / 80 个 ID，修正后为 6,758 / 7,322 / 7,236 / 2,290。实机先在[采样返回处](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/datasets/datasets.py#L2274-L2284)检查 `prompt_len`、`expected_output_len`、`timestamp` 和请求次序，再与服务端 usage 对齐。此处只检验预处理，未用真实分词器或模型。

[采样器](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/datasets/datasets.py#L1525-L1576)到 `num_requests` 即停。默认[只请求 1,000 条](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/datasets/datasets.py#L68-L77)。全量审计先登记原文件行数和超长策略，再显式指定条数。把第一行的 `hash_ids` 键移除，CPU 采样仍能返回，但输入长度变为 0。检查 `prompt_len == input_length`。另一个容易漏掉的问题是 Conversation 与 Tool & Agent 的前四行逐条相同，第五行才分开。前四行只能验链路，核对工作负载还得检查文件摘要和分布。

</details>

## 上游与跨平台资料

以下版本和 PR 状态核对至北京时间 2027-01-01。先在同一批 910B2、同一压测客户端重跑新旧原生服务，另做一组只换客户端的对照，最后才在同版服务内开关 MOD。换硬件另列实验，保留两边的模型精度、上下文上限、拓扑和真实回退。

### 升级后要重测什么

**把同一份流喂给不同客户端。** 本页在 CPU 上取两版源码中的 Python 请求函数、事件解析及数据类，对照首个输出事件之后的错误帧和正常结束标记，v0.32.0 打印 `True`，[v0.36.0](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/vllm/benchmarks/lib/endpoint_request_func.py#L275-L319) 打印 `False` 并记录错误。只留首行 `choices` 就结束时，两版都打印 `True`，缺 `[DONE]` 仍需独立校验。另用固定版 `calculate_metrics` 复算 5 个 token、两个事件相隔 125 ms 的 1 秒样例，峰值 2、平均 5、TPOT 31.25 ms。这些是隔离函数核验，没有加载模型或整套服务。

<details>
<summary>同一份响应切在不同字节处，成功与文本都要验</summary>

用前面的假会话，只把 `iter_any` 的内容换成下列三行，打印 `out.success, repr(out.generated_text)`。第一段末尾在 JSON 字符串内部有一个空格。

```python
yield b'data: {"choices":[{"text":"a '
yield b'b"}]}\n\n'
yield b'data: [DONE]\n\n'
```

CPU 结果均为成功，但 [v0.32.0 按网络块去空白](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/lib/endpoint_request_func.py#L237-L243)得到 `'ab'`，[v0.36.0 保留边界](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/vllm/benchmarks/lib/endpoint_request_func.py#L263-L286)得到 `'a b'`。另在一个有效事件后只送半行 JSON 再正常 EOF，两版都判成功。把完整字节流、拆包方式、还原文本、token ID 和终态同时纳入回归。缺 usage 和 tokenizer 时，前述只返回 `x` 的样例在两版合成计分中都能通过 500 ms TTFT 和 20 ms TPOT 门槛。单 token 的 TPOT 在这里按 0 参与门槛，无法据此证明连续生成速度。

</details>

<details>
<summary>升级矩阵、预热盐、chat 首字和采集开关</summary>

| 版本边界 | 如何确认与验证 |
|---|---|
| 配套升级 | [Core v0.35.0](https://github.com/vllm-project/vllm/blob/4cc0dd4cb95e7cbe783e2532778520cfda95b914/vllm/entrypoints/serve/profile/api_router.py#L18-L31) 配 [Ascend v0.35.0rc2](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/docs/source/user_guide/release_notes.md#L3-L23)，后者是修复版。相对 rc1，CANN 基础镜像改为 `9.3.0_20261222201300`，另配卡型匹配的 ops-transformer 20261217。官方镜像 Python 3.12，轮包列 3.11/3.12，PyTorch 2.13.0+cpu、torch_npu 2.13.0.post1+dev20261216、Triton Ascend 3.6.0+dev20261215、Mooncake 0.3.14.post1。[矩阵](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/docs/source/community/versioning_policy.md#L24-L29)的 Python 范围比轮包宽。 |
| 按设备验收 rc2 | [发布说明](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/docs/source/user_guide/release_notes.md#L28-L35)分别记录 A2/A3 MegaMoE 同步不足导致空输出、DeepSeek-V4.1-Flash 在 `weight_nz_mode=2` 转换后首请求 HTTP 500，以及 36 核 950DT FlashMLA prefill 的硬编码核数问题。仅在适用配置保留冷启动首单、实际非空 ID、连续请求和长时间显存曲线。A5 aarch64 另核对 p3 算子包和 JIT 缓存。新卡通过不能代替旧卡验收。 |
| Ascend 主线 | 快照 `51133d9` 中 [release 对照标签](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/.github/vllm-release-tag.commit)为 Core `v0.36.0`，[已验证主线引用](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/.github/vllm-main-verified.commit)为 `49130c5`。[PR 工作流](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/.github/workflows/pr_test.yaml#L233-L245)与[实际选版函数](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/.github/workflows/scripts/pr_ci_prepare.py#L356-L382)按目标分支和测试类型选版，主线设备任务仅在 `main2main` 下追加发行版。选版逻辑与[发布兼容矩阵](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/docs/source/community/versioning_policy.md#L20-L29)分开维护。不能直接拼接两仓最新 HEAD。 |
| 采集窗口 | 升级组合支持 [worker 单次覆盖与改名](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/vllm_ascend/worker/worker.py#L1590-L1622)，例如在已启用 profiler 的空闲会话发 `{"profile_prefix":"trial2","delay_iterations":2,"max_iterations":3,"profiler_kwargs":{"with_stack":true}}`。查[栈设置及失败处理](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/vllm_ascend/profiler/torch_npu_profiler.py#L50-L125)，立即启动失败抛错，延迟启动失败检查日志与缺失的 trace。旧版服务只换客户端无效。 |
| 采集影响过大 | 按[新版本指南](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/docs/source/developer_guide/performance_and_debug/service_profiling_guide.md#L32-L64)在服务启动前设 `PROFILING_MODE=dynamic`，同环境执行 `msprof --dynamic=on --pid="$WORKER_PID" --output=./msprof_profile`，交互输入 `start`、`stop`、`quit`。核对 PID 命名空间，每个 NPU worker rank 单独附加，API 进程不能代替。要看 PyTorch 调用栈时另测框架采集并检查线程争用。 |

- **冷启动的第一条输入。** v0.35.0 的[就绪与预热](https://github.com/vllm-project/vllm/blob/4cc0dd4cb95e7cbe783e2532778520cfda95b914/vllm/benchmarks/serve.py#L932-L1007)、v0.36.0 的[就绪与预热](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/vllm/benchmarks/serve.py#L939-L1015)以及[主线](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/benchmarks/serve.py#L980-L1059)使用独立 `cache_salt`。若[收到 400 或 422](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/vllm/benchmarks/serve.py#L76-L92)，就绪检查可无盐重试。预热须至少一条被这样拒绝且无一成功，才整组无盐重试。查警告、重试次数及首单 `cached_tokens`，字段缺失按未知处理。返回 200 也可能只是后端忽略了盐。
- **首字和缺测。** v0.36.0 的 [chat](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/vllm/benchmarks/lib/endpoint_request_func.py#L404-L419)跳过仅有角色的开场帧，推理、工具调用或没有 `role` 的空字符串仍可触发。与 completions 分列。`--save-result --save-detailed` 后，[服务端毫秒转为秒](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/vllm/benchmarks/lib/endpoint_request_func.py#L114-L129)。[v0.35.0](https://github.com/vllm-project/vllm/blob/4cc0dd4cb95e7cbe783e2532778520cfda95b914/vllm/benchmarks/serve.py#L415-L427)、[v0.36.0](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/vllm/benchmarks/serve.py#L415-L427)与 [Core 主线 051b29b](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/benchmarks/serve.py#L463-L475)任一请求有一项有效值才返回 `server_queue_times`、`server_ttfts`，按请求位置保留 `null`，全无则两列缺失。[goodput](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/vllm/benchmarks/serve.py#L693-L716)仍取客户端时间。
- **区分端点和提案。** 主线 Python [按状态码汇总失败](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/benchmarks/serve.py#L1342-L1354)，未记录状态的归入 `unknown`。[Responses 解析](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/benchmarks/lib/endpoint_request_func.py#L664-L705)即使收到 `response.completed` 也要另查内部状态，先有 delta 再报 `cancelled` 仍可能计成功。[#77130](https://github.com/vllm-project/vllm/pull/77130) 的取消修复、[#78857](https://github.com/vllm-project/vllm/pull/78857) 的 Rust 多轮分段计时、[#78822](https://github.com/vllm-project/vllm/pull/78822) 的最长 ITL 门槛均为待合并提案。其中 #78822 截至北京时间 2027-01-01 04:17 已转为草案。不要把 TPOT 合格当作每次停顿合格。

**从 CPU 微基准回到请求。** Ascend 主线 [KV 池元数据测试说明](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/benchmarks/README.md#L187-L250)要求在可导入两版 scheduler/worker 的兼容环境，从候选仓指定两个检出目录。按指南关闭设备自动加载、限制 CPU 线程后运行 `python3 benchmarks/benchmark_kv_pool_metadata.py --baseline-root "$OLD" --candidate-root . --warmup 3 --rounds 5 --iterations 3 --output meta.json`。[计时循环](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/benchmarks/benchmark_kv_pool_metadata.py#L217-L238)每轮 ABBA、每次 3 个样本，5 轮每臂 30 个样本。先核对源码路径、`verified_operations`、回调次序或 GVA 指纹，再看 `raw_ms`。26 种场景用即时返回的 mock store，只计筛选或地址准备。若 CPU 缩时，再在真实恢复流量对齐重新准入和首个计算步，不能从这里推算 KV 传输带宽。

</details>

### 内核快了多少能兑现到服务

先找服务实际命中的内核版本和形状。若端到端对照用的是更早版本，新增路径只能单独验收。

<details>
<summary>950DT FlashMLA 的列块复用与整轮证据边界</summary>

[Ascend 版本说明](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/docs/source/user_guide/release_notes.md#L73-L75)同时列出内核耗时与整轮吞吐。回看 [FlashMLA prefill 索引合并 #26090](https://github.com/vllm-project/vllm-ascend/pull/26090)，先区分三份证据。以下设备数字均为作者报告。

1. **检查派发。** 升级版 [`combine_prefill_indices`](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/vllm_ascend/ops/triton/dsv41_flashmla_prefill.py#L315-L371)让整行的多个列块共用一次请求归属与 KV 偏移查找。组内请求数[上限 64](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/vllm_ascend/ops/triton/dsv41_flashmla_prefill.py#L10-L19)，SWA 宽 128，压缩宽 0 或 128 的倍数，输出不补列。否则回到按列分块。这里的请求数来自 `plan.geometry.shape[0]`，与客户端并发量分开记。本页在 CPU 上提取函数、用形状替身拦截发射参数。513 行、INT32、128+512 列，64 请求得到 `whole_rows=True`、网格 `(33,1)`，65 请求为 `False`、`(129,5)`。压缩宽 513 或单独补一列也回退。只核对了 Python 选路。
2. **隔离一项。** 在 Ascend v0.35.0rc2 的 950DT 环境运行 `python3 -m pytest -q tests/e2e/nightly/single_node/ops/singlecard_ops/triton/test_dsv41_flashmla_prefill.py`。用[64/65 请求与非整块宽度](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/tests/e2e/nightly/single_node/ops/singlecard_ops/triton/test_dsv41_flashmla_prefill.py#L95-L115)确认边界，另记上述分支参数，检查[逐项 CPU 对照和未写区](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/tests/e2e/nightly/single_node/ops/singlecard_ops/triton/test_dsv41_flashmla_prefill.py#L131-L181)。作者在单卡上固定 32,768 行、均分 64 个请求、零初始上下文、128+512 列 INT32 与长度掩码，仅改请求门槛，两个方向各 12 次，每路径 24 次设备中位数为 1,961.67→59.60 µs。两边都与 CPU 参考一致。
3. **回到真实请求。** 原整轮对照 `4bf0e3f92 → fe0e6bf3c` 仍是上限 16 时的实现。DeepSeek-V4.1-Flash 同机 8×950DT，P/D 同置，TP1/DP8/EP8，关强制 EPLB 与采集，只换索引函数。每 rank 新前缀预热 32 条，随后发 320 条，按完成补位。每条输入 131,072，缓存 126,976，新增 4,096，含重放调度 4,224，只输出 1。按每轮 `320×4096 / 客户端秒数` 算每卡新增输入 tok/s，含排队和排空，再取轮均值。交替顺序，并发 512 时首两对分歧，追加两对后 3/4 改善，20,517→20,861（+1.68%）。并发 32 两对分别 −24.89% 与 +63.59%，方向不稳。12 轮 Triton 无缓存未命中，冷编译另测。首 token 初验 64/64 一样，top-5 集合只匹配 54/64，异批次 A/A 也为 54/64。固定每 rank 的批次和次序后，含重复的 1,056 次比较首 token、top-5 和返回的 logprob 都相同。不能把整轮变化归到后来扩大到 64 的门槛，也没有验证长生成。

</details>

### 同一文件在 SGLang 和 AIPerf 中意味着什么

**CPU 改两行就能发现差别。** 把时间戳按文件顺序改成 28,482、27,482 ms。模拟时钟下，vLLM 等到 28.482 s 后连续发出两条。SGLang 先排序并平移，变成 0、1 s。做引擎对照时外置同一个回放器，逐条对输入 ID、实际入场、轮间依赖和结束原因。

<details>
<summary>SGLang 的突发、二轮占位、缓存与达标分母</summary>

**SGLang 对照。** 在已有的独立 SGLang 服务上运行，`MODEL` 与 `TRACE` 对应该服务和上面的 Conversation 文件。主线快照 `59d352c` 已将[旧入口](https://github.com/sgl-project/sglang/blob/59d352c8f45f7dbe1ce26663219679e6038f7486/python/sglang/benchmark/serving.py)转到 [`server_traffic`](https://github.com/sgl-project/sglang/blob/59d352c8f45f7dbe1ce26663219679e6038f7486/python/sglang/benchmark/server_traffic.py#L776-L802)，Mooncake 要求原生 `sglang` 后端。

```bash
python3 -m sglang.benchmark.server_traffic --backend sglang \
  --host 127.0.0.1 --port 30000 --model "$MODEL" \
  --dataset-name mooncake --dataset-path "$TRACE" --num-prompts 4 \
  --mooncake-num-rounds 1 --mooncake-slowdown-factor 1 --warmup-requests 0 \
  --output-details --output-file sgl.jsonl --goodput ttft:500 tpot:50 e2el:4000
```

- [读取器](https://github.com/sgl-project/sglang/blob/59d352c8f45f7dbe1ce26663219679e6038f7486/python/sglang/benchmark/datasets/mooncake.py#L33-L81)先截取前 N 行，再排序并减去首个时间戳。`--mooncake-slowdown-factor` 放大间隔，[忽略 `--request-rate`](https://github.com/sgl-project/sglang/blob/59d352c8f45f7dbe1ce26663219679e6038f7486/python/sglang/benchmark/server_traffic.py#L389-L407)。vLLM 则从原点等待首条文件偏移。两边分别保存实际计划，截取非零起点的子窗时尤其要核对。
- 只把轮数改为 2，预期生成 8 条请求。[拼接器](https://github.com/sgl-project/sglang/blob/59d352c8f45f7dbe1ce26663219679e6038f7486/python/sglang/benchmark/datasets/mooncake.py#L89-L129)给每个 hash 拼文本和 128 个 `hi`，套用模板，失败时回退成角色文本。续轮用 `story` 占位并连续发出，不等待首轮真实响应。本页提取上面两个函数，用故意抛出模板异常的占位分词器做 CPU 检查，前四行两轮得到 8 条，每条第二轮都包含首轮历史和占位输出。这测共享前缀突发，不能和 vLLM 展开的 512-token 块比较绝对吞吐。做引擎 A/B 时改用同一外部客户端、相同接口与展开后的 ID 序列。
- [原生累计计数](https://github.com/sgl-project/sglang/blob/59d352c8f45f7dbe1ce26663219679e6038f7486/python/sglang/benchmark/traffic_requests.py#L1009-L1025)把[后续包间隔平摊给新增 token](https://github.com/sgl-project/sglang/blob/59d352c8f45f7dbe1ce26663219679e6038f7486/python/sglang/benchmark/traffic_requests.py#L280-L295)，40 ms 的停顿带 4 个 token 可记成四个 10 ms。[OpenAI 路径](https://github.com/sgl-project/sglang/blob/59d352c8f45f7dbe1ce26663219679e6038f7486/python/sglang/benchmark/traffic_metrics.py#L120-L159)有正接受长度时可按重分词结果摊分。[峰值](https://github.com/sgl-project/sglang/blob/59d352c8f45f7dbe1ce26663219679e6038f7486/python/sglang/benchmark/traffic_metrics.py#L197-L222)按每个请求的平均每片产出分配，不能反推真实包大小。[goodput](https://github.com/sgl-project/sglang/blob/59d352c8f45f7dbe1ce26663219679e6038f7486/python/sglang/benchmark/goodput.py#L26-L55)对成功且同时达标者除以时长，`slo_attainment` 除以全部 `outputs` 条数，未生成的计划请求还得另记。

同一批请求另加 `--cache-report`，在 [JSONL 追加结果](https://github.com/sgl-project/sglang/blob/59d352c8f45f7dbe1ce26663219679e6038f7486/python/sglang/benchmark/server_traffic.py#L592-L615)中逐行复查 `cached_tokens`、错误和实际输出。`--warmup-requests 0` 不能保证缓存为空，[自动清理](https://github.com/sgl-project/sglang/blob/59d352c8f45f7dbe1ce26663219679e6038f7486/python/sglang/benchmark/server_traffic.py#L344-L358)受 CI 环境和显式选项影响。隔离诊断时再加 `--profile`，按[服务管理接口](https://github.com/sgl-project/sglang/blob/59d352c8f45f7dbe1ce26663219679e6038f7486/python/sglang/benchmark/traffic_args.py#L448-L455)配置认证。P/D 分离时[显式列出两侧采集地址](https://github.com/sgl-project/sglang/blob/59d352c8f45f7dbe1ce26663219679e6038f7486/python/sglang/benchmark/server_traffic.py#L360-L382)，缺少地址可能跳过采集。不要在日志与结果内保存认证信息。

</details>

<details>
<summary>AIPerf 根轨迹的并发、排空与首包 token 数</summary>

**NVIDIA AIPerf 的完整轨迹。** 选 [Python v0.15.0 Weka 模式](https://github.com/ai-dynamo/aiperf/blob/d0bc7f36a578db20ecffea175d90e47e1e77b519/docs/tutorials/weka-trace.md#L87-L124)和合法取得的 Weka JSON 文件目录 `WEKA_DIR`。先用能容纳这批输入、支持流式 chat 的本地服务，显式指定已部署的模型名称 `SERVED_MODEL`。若模型名不能解析到分词器，补 [`--tokenizer`](https://github.com/ai-dynamo/aiperf/blob/d0bc7f36a578db20ecffea175d90e47e1e77b519/docs/tutorials/weka-trace.md#L199-L202) 指向本地冻结版本。单个 `--model` 会把[父子任务全部重写到同一个模型](https://github.com/ai-dynamo/aiperf/blob/d0bc7f36a578db20ecffea175d90e47e1e77b519/docs/tutorials/weka-trace.md#L273-L285)。不要把 Mooncake JSONL 直接换成这个入口的输入。

```bash
aiperf profile --url localhost:8000 --model "$SERVED_MODEL" \
  --endpoint-type chat --streaming --input-file "$WEKA_DIR" \
  --agentic-replay-lifecycle finite --dataset-sampling-strategy sequential \
  --concurrency 2 --export-level raw
```

对照根轨迹清单与实际入场顺序，逐根查第一次 HTTP 调用、后续相对时刻和传输前驱。[后台子树排空](https://github.com/ai-dynamo/aiperf/blob/d0bc7f36a578db20ecffea175d90e47e1e77b519/src/aiperf/timing/strategies/agentic_replay.py#L405-L439)才释放并发名额。部分跨流依赖由时间戳推断。检查 `profile_export_raw.jsonl` 中同一 worker 的 `start_perf_ns`、最后一次 SSE 和 `response_body_eof_perf_ns`，区分末包与 HTTP 正文结束。不能从 EOF 直接推断引擎提交时刻。有限模式不允许预热、请求/时长上限、循环补样或压缩延迟。用另一个固定时长协议测稳态，并记录起始抽样与重复次数。[原生 Rust 构建](https://github.com/ai-dynamo/aiperf/blob/9e90db48bdb5040230b0149987da0b8051b53396/README.md#L245-L257)仍为实验状态，不能默认跨实现等价。

重算[工业页的两包样例](industry.md#请求都达标了吗先还原联合分布再选择分母)。首包和末包各 3 个 token，相差 80 ms。CPU 调用 vLLM 两版 `calculate_metrics`，得到 ITL 80 ms、TPOT 16 ms，20 ms 的 TPOT 门槛通过，15 ms 不通过。AIPerf Python 开启 `--per-chunk-usage` 且首包确报 3 时，`_decode_token_count` 给分母 3，得到 26.67 ms。将计数换成缺失、0 或 6，测试样例回退到分母 5，得到 16 ms。对照时在原始响应里留首包计数，统一口径后逐请求重算。

</details>

<details>
<summary>Dynamo 与 DeepInfer 的计分单位和硬件条件</summary>

**NVIDIA Dynamo 的同名分数。** 在 v1.8.0 的独立开发环境，仓库根目录执行 `python3 -m pytest -q components/src/dynamo/planner/tests/unit/test_retune_sweep.py -k test_only_goodput_objectives_ignore_the_drain`。按[构造用例](https://github.com/ai-dynamo/dynamo/blob/96860ccd59476b3531cde661bd4e381aab0fd16f/components/src/dynamo/planner/tests/unit/test_retune_sweep.py#L127-L155)，2 卡、到达窗口 900 秒、60 万输出 token 里有 30 万达标，只把排空从 100 改为 300 秒。[Planner 评分](https://github.com/ai-dynamo/dynamo/blob/96860ccd59476b3531cde661bd4e381aab0fd16f/components/src/dynamo/planner/retune/sweep.py#L418-L469)的 Goodput 都是 `300000/900≈333.3` tok/s，Throughput 从 600 降到 500 tok/s。另查[按卡计分](https://github.com/ai-dynamo/dynamo/blob/96860ccd59476b3531cde661bd4e381aab0fd16f/docs/fern/pages/developer-guide/knowledge-base/modular-components/ai-simulate-experimental/sweeper-experimental/optimization-goals.md#L28-L73)所用的时间平均配置卡数。这里分子是达标请求产出的 token。与上面 vLLM 的合格请求数分开报。以上为单测预期，不能推导线上收益。

**950 上的独立计量例。** [DeepInfer](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/README.md#L87-L94)分别用 8 卡 prefill、64 卡 decode。复核 [128K NPU sweep](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/examples/README.md#L161-L172)时，先看 [`VARLEN=0`](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/examples/sweep/run_sweep.sh#L32-L35)、decode EP64、CP1、`nextn=3`，再看[去掉 flush 的步频](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/examples/benchmark.py#L390-L418)。计数器按每步每请求 4 个 token 全接受折算，[画图](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/examples/sweep/plot_pareto.py#L58-L68)用假设接受率 0.75，把两轴都乘 `1+3×0.75=3.25`。用同一份结果只改接受率重绘，就能识别由假设产生的变化。实际提交量另测，[#361](https://github.com/deepseek-ai/DeepInfer/pull/361)仍是提案。[该例的 trace](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/examples/README.md#L83-L89)拼接两步 prefill 和三步 decode，测速窗口不在图内。它不能给出 910B2 上的流式 goodput 或线上生产调度策略。

</details>

## 组织资源 · 公开 MOD

从 [SAGE 负载工作台](https://workbench.sage.org.ai/#/workloads/library) 选有代表性的慢请求，在 [llm-workloads-and-benchmarks](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/src/vllm_hust_benchmark/studio_plan.py#L525-L583) 核对计划。要测一棵会话树能否在窗口内跑完，用 [AgentX](https://github.com/vLLM-HUST/agentx-bench/blob/795554d052068ac9eb63f5a1d2cea468dbb48c50/bench.py#L170-L181) 核对程序预算。要追设备上的停顿，用 [TraceLoom 的公开归档](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/traceloom-tp2-20261027/README.md#L8-L37) 检查采集与解析是否完整。

<details>
<summary>只改请求顺序，长短相遇从 27,782 对降到 8 对</summary>

**CPU 对照。** 令 `TRACE` 指向上文 FAST’25 Conversation 文件，在负载仓 `7aa7cdd` 下用 `PYTHONPATH=src python3` 跑下面代码。保留有序时间槽，第二次把请求按长度排序后填回。只借用 [`profile_factors` 的长短配对](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/src/vllm_hust_benchmark/studio_plan.py#L273-L302)，另按[滑窗算法](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/src/vllm_hust_benchmark/studio_plan.py#L483-L505)算输入峰值。没有真实首 32 个 ID，不推断前缀。输出长度只作回放预算占位。

```python
from collections import deque
from pathlib import Path
import json, os
from vllm_hust_benchmark.studio_plan import profile_factors

rows = [json.loads(s) for s in Path(os.environ["TRACE"]).read_text().splitlines()]
ts = [r["timestamp"] for r in rows]
assert ts == sorted(ts)
n = len(rows)
for inputs in (rows, sorted(rows, key=lambda r: r["input_length"])):
    sizes = [r["input_length"] for r in inputs]
    caps = [r["output_length"] for r in inputs]
    factors = profile_factors(ts, sizes, ["conversation"]*n, [None]*n, caps)
    active = deque()
    cur = peak = 0
    for at, size in zip(ts, sizes):
        while active and at - active[0][0] >= 1000:
            cur -= active.popleft()[1]
        active.append((at, size))
        cur += size
        peak = max(cur, peak)
    print(sum(sizes), factors["mixed_pairs_1s"], peak)
```

两次输入都是 144,793,823 个 token，长度直方图、每秒请求数也一样。相距严格小于 1 秒、一个输入不超过 4,096 而另一个超过的请求对从 27,782 降到 8。任意一秒的输入峰值却从 528,068 升到 1,872,716。排序同时破坏了前缀出现的次序。这是回放器的负例，不能归因到调度。定位真实混排要回原顺序核对实际入场和同一步分到的 token。

完整的 [Studio 计划校验](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/src/vllm_hust_benchmark/studio_plan.py#L328-L390)需要构建时另存的可信回执、manifest 和 `candidate.requests.jsonl`，校验文件摘要、唯一 ID、来源和配额。上面的公开轨迹只调用统计函数，未经过计划导入，不能替代回执。

</details>

<details>
<summary>公开项目目录，区分可执行入口、宿主条件和历史记录</summary>

以下按[组织公开目录](https://vllm-hust.sage.org.ai/plugins.html)和 [SAGE 项目卡](https://workbench.sage.org.ai/#/group-mods)区分已发布代码、宿主回调和历史测量。仅有公开卡片的项目据卡片说明适用范围。

| 观测对象 | 公开项目与复查入口 | 读数边界 |
| --- | --- | --- |
| 多轮程序 | [AgentX Bench](https://github.com/vLLM-HUST/agentx-bench/blob/795554d052068ac9eb63f5a1d2cea468dbb48c50/bench.py#L50-L78) · [冻结配置](https://github.com/vLLM-HUST/agentx-bench/blob/795554d052068ac9eb63f5a1d2cea468dbb48c50/protocol.json#L4-L18) · [EvoScientist](https://github.com/vLLM-HUST/EvoScientist/blob/12a45a76fbe0228b0377c66dfc9922dbf9d984f6/README.md#L104-L111) | 用 [`bench.py plan`](https://github.com/vLLM-HUST/agentx-bench/blob/795554d052068ac9eb63f5a1d2cea468dbb48c50/bench.py#L170-L181) 核对 256K、会话树并发、每 lane 预热 10 次及空闲上限 10 秒。393 个源会话是采样池。`smoke` 900 秒通过[有效性检查](https://github.com/vLLM-HUST/agentx-bench/blob/795554d052068ac9eb63f5a1d2cea468dbb48c50/bench.py#L81-L95)也不能当 `formal` 3,600 秒。回放测服务速度，科研 Agent 应用另记工具等待和任务结果。 |
| 工具等待 | [AgentPerf Local 组织副本](https://github.com/vLLM-HUST/hust-agentperf/blob/1fe80568c1e4b81b338ef276ccc6874a36d3704d/README.md#L102-L108) · [输出策略](https://github.com/vLLM-HUST/hust-agentperf/blob/1fe80568c1e4b81b338ef276ccc6874a36d3704d/agentperf_local/cli/replay.py#L407-L421) · [工具模式](https://github.com/vLLM-HUST/hust-agentperf/blob/1fe80568c1e4b81b338ef276ccc6874a36d3704d/agentperf_local/cli/parsers.py#L229-L234) | 默认回放 8 个任务、168 轮，`none` 跳过工具时间。对同一录制加 [`fixed_delay`](https://github.com/vLLM-HUST/hust-agentperf/blob/1fe80568c1e4b81b338ef276ccc6874a36d3704d/README.md#L172-L177)，测等待怎样改变活跃会话与缓存压力。[CLI](https://github.com/vLLM-HUST/hust-agentperf/blob/1fe80568c1e4b81b338ef276ccc6874a36d3704d/agentperf_local/cli/parsers.py#L186-L193) 的 `exact` 固定各轮输出长度，`recorded` 只设上限，须分组。两种都不评解题质量。 |
| 会话到达与前缀 | [SWE Prefix Reuse 闭环](https://github.com/vLLM-HUST/swe-prefix-reuse/blob/ef43ced21e870e2faa1122f89f831ddf39443bf6/src/swe_prefix_reuse/runner.py#L115-L157) · [新会话计划](https://github.com/vLLM-HUST/swe-prefix-reuse/blob/ef43ced21e870e2faa1122f89f831ddf39443bf6/src/swe_prefix_reuse/arrival_plan.py#L56-L92) · [计时](https://github.com/vLLM-HUST/swe-prefix-reuse/blob/ef43ced21e870e2faa1122f89f831ddf39443bf6/src/swe_prefix_reuse/arrival_runner.py#L149-L180) | `run` 保留[实际输出 ID](https://github.com/vLLM-HUST/swe-prefix-reuse/blob/ef43ced21e870e2faa1122f89f831ddf39443bf6/src/swe_prefix_reuse/client.py#L128-L158)，同会话跨轮复用 salt，新会话换盐。[SWE 客户端](https://github.com/vLLM-HUST/swe-prefix-reuse/blob/ef43ced21e870e2faa1122f89f831ddf39443bf6/src/swe_prefix_reuse/client.py#L104-L157)从首个非空 `token_ids` 计首 token，验收还查提示 ID 回显、`length`、`[DONE]` 和完整输出预算。经[分离代理](../distributed-serving/platform.md#固定平台实验)时另核实际 rank。`swe-session-arrivals` 让新会话（i 从 0 起）在 `i/rate` 秒到达，续轮按上一响应完成加冻结延迟。延迟取自相邻首输出间隔，只模拟等待。比较从 dispatch 和计划发送时刻起算的 TTFT，[漏发到期请求时不报吞吐](https://github.com/vLLM-HUST/swe-prefix-reuse/blob/ef43ced21e870e2faa1122f89f831ddf39443bf6/src/swe_prefix_reuse/arrival_runner.py#L220-L246)。 |
| 请求与回收 | [Request Lifecycle Profiler](https://github.com/intellistream/auto-research-report-website/blob/9376a8e191c64567685f4d0b945b8f010b02fb45/data/group-research/research-atlas.v1.json#L1614-L1622) · [CLM Lifecycle](https://github.com/intellistream/auto-research-report-website/blob/9376a8e191c64567685f4d0b945b8f010b02fb45/data/group-research/research-atlas.v1.json#L1732-L1740) · [投递条件](https://github.com/vLLM-HUST/vllm-hust-website/blob/6cf3cd1e4c013f4e26e1c0e063e8963ddecaaa03/data/ecosystem.json#L1394-L1407) | SAGE 记录前者已接通宿主回调，固定故障的 10 组配对未达 8 组复现门槛，仅靠事件齐全无法判定根因。后者分开完成、抢占和实际 KV 回收。未设控制器时只观察，另核对报告投递数。 |
| 恢复是否完成 | [KV Transfer Observability](https://github.com/intellistream/auto-research-report-website/blob/9376a8e191c64567685f4d0b945b8f010b02fb45/data/group-research/research-atlas.v1.json#L1379-L1387) · [宿主条件](https://github.com/vLLM-HUST/vllm-hust-website/blob/6cf3cd1e4c013f4e26e1c0e063e8963ddecaaa03/data/ecosystem.json#L1114-L1120) | 按请求、worker 代际、rank、恢复轮次与回执串起传输、重新入队、准入、首次计算。公开卡片的单卡 910B2 V1 诊断仅核验 2 次完整恢复，Ascend 调用点含本地改动。多 rank、V2 与本页固定组合仍待验证。 |
| 质量与性能 | [五项固定标准](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/docs/dataset-standards/five-datasets-v1/README.md#L6-L28) · [MMLU-Pro](https://github.com/vLLM-HUST/hust-eval-client-mmlu-pro/blob/29b244894d9529012032e8510e38b6ea87dc6151/src/hust_eval_mmlu_pro/mmlu_pro/scoring.py#L49-L76) · [HLE-Verified](https://github.com/vLLM-HUST/hust-eval-client-hle-verified/blob/534c22cd2d826bed2e8cbcf674bbebf4c3004bc1/src/hust_eval_hle_verified/pipeline.py#L380-L403) · [FrontierScience](https://github.com/vLLM-HUST/hust-eval-client-frontierscience/blob/ff7b4315876258b5d0ac9b9413ef79ae27146fa4/src/hust_eval_frontierscience/pipeline.py#L385-L402) | 固定题单和评分策略。MMLU 缺行或重复会拒收，提取失败计错。HLE 未决留在分母，不能标为确认答错。FrontierScience 有待判项时 `strict_final` 的成功率为空，`mmlu_extract_first` 仍按全分母计。judge 请求不计入 solver 吞吐。SWE、Terminal 各 32 个任务，每臂分别 64、48 条请求，不执行工具。 |
| 图与时间线 | [Profiling 脚本](https://github.com/vLLM-HUST/vllm-hust-profiling/blob/4a0dfbfd33779b03db6998350825ad7ff889789e/scripts/run_profiling.sh#L64-L92) · [TraceLoom](https://workbench.sage.org.ai/group-mods?researchMod=traceloom) · [Ascend Graph Memory Tracker](https://github.com/intellistream/auto-research-report-website/blob/9376a8e191c64567685f4d0b945b8f010b02fb45/data/group-research/research-atlas.v1.json#L3382-L3390) | `MODE_FILTER=both` 比较两种 `enforce_eager` 设置，不能据此估算开关采集的扰动。TraceLoom 用[显式传递的 step ID 和 worker 标记](https://github.com/vLLM-HUST/vllm-hust-website/blob/6cf3cd1e4c013f4e26e1c0e063e8963ddecaaa03/traceloom.html#L145-L154)关联 launch。[Qwen TP1 示例](https://github.com/vLLM-HUST/vllm-hust-website/blob/6cf3cd1e4c013f4e26e1c0e063e8963ddecaaa03/traceloom.html#L82-L99)每次回放关联 339 个成员，设备外包络不与成员时长相加。显存跟踪器只登记了 910B2 单卡有限图档的 Perfetto 导出。 |
| 服务成本估算 | [LLM Serving Cost Pricing Model](https://github.com/intellistream/auto-research-report-website/blob/9376a8e191c64567685f4d0b945b8f010b02fb45/data/group-research/research-atlas.v1.json#L1696-L1704) | 离线 CLI 将满载每百万 token 成本除以利用率，再计运营开销和加价。`gross_margin_rate` 按成本加价使用。示例用占位值，不能充当账单。另以同窗资源成本除以联合达标请求数。 |

</details>

### 从请求到多轮任务

**先选控制变量。** 需要保留真实生成历史时用 SWE，研究录制工具等待时用 AgentPerf，评估会话树按时推进时用 AgentX。不同回放器的 `concurrency=8` 可能分别指 8 条串行 lane、8 棵树或 8 个在途请求，不能直接横比。下面命令分别在链接对应的公开仓库和独立环境运行。

一个反例是 SWE 的 20 个会话首轮全部成功，排空后却完成了 **0 个会话**。探针故意延后续轮。验收时把计划的程序数、提交的请求数、完成的程序数和通过质量检查的任务数分列。

<details>
<summary>SWE 探针与闭环，复用真实输出、会话盐和计划时间</summary>

**1. 只用 CPU 检查 SSE 和到达。** 在 [SWE Prefix Reuse](https://github.com/vLLM-HUST/swe-prefix-reuse/blob/ef43ced21e870e2faa1122f89f831ddf39443bf6/README.md#L14-L39) 的 `ef43ced` 上装好客户端依赖，执行[本地探针](https://github.com/vLLM-HUST/swe-prefix-reuse/blob/ef43ced21e870e2faa1122f89f831ddf39443bf6/scripts/probe_arrival_client.py#L19-L51)。它在回环地址起临时假服务，回显输入，先返回空 ID，再一次发满预算。

```bash
env -u OPENAI_API_KEY PYTHONPATH=src python3 -B scripts/probe_arrival_client.py \
  --sessions 20 --rate 10 --prompt-tokens 128 --output results/probe-20.json
```

本页 CPU 核验使用 Python 3.12，2 秒窗口，20 个会话都按计划启动，20 次首轮请求在窗内完成，无失败和到期漏发，`valid=true`，但 `completed_sessions=0`、`incomplete_sessions_after_drain=20`。[探针故意把续轮延后到窗外](https://github.com/vLLM-HUST/swe-prefix-reuse/blob/ef43ced21e870e2faa1122f89f831ddf39443bf6/scripts/probe_arrival_client.py#L71-L104)。[有效性判据](https://github.com/vLLM-HUST/swe-prefix-reuse/blob/ef43ced21e870e2faa1122f89f831ddf39443bf6/src/swe_prefix_reuse/arrival_runner.py#L220-L258)只约束到期请求与传输协议，不能推出 Agent 解题成功、客户端独立容量或模型吞吐。每次用新输出路径。

**2. 复现会话内部前缀。** [`prepare`](https://github.com/vLLM-HUST/swe-prefix-reuse/blob/ef43ced21e870e2faa1122f89f831ddf39443bf6/README.md#L26-L40)用 `data/open-swe-sample.json.gz` 和冻结 tokenizer 制作同一份 workload。[闭环 `run`](https://github.com/vLLM-HUST/swe-prefix-reuse/blob/ef43ced21e870e2faa1122f89f831ddf39443bf6/README.md#L94-L114)在每条 lane 验完一轮才续发，结束即按队列补一条新会话。对比同一准备文件、同一服务和路由下的 APC 开关，另记实际缓存 owner、复用 token 与重算量。`X-Correlation-ID` 不保证粘性。原生 DP 明确设置 `--data-parallel-size N` 时核对 `lane % N` 对应的实际 rank。按[窗内实际收到的 ID](https://github.com/vLLM-HUST/swe-prefix-reuse/blob/ef43ced21e870e2faa1122f89f831ddf39443bf6/README.md#L126-L141)除以秒数与卡数，排空后到达的 token 不补计。只有一片输出时解码区间不可测，逐请求速度 P90 也不等于 TPOT P90 的倒数。

**3. 固定新会话速率。** 改走 [`swe-session-arrivals prepare`](https://github.com/vLLM-HUST/swe-prefix-reuse/blob/ef43ced21e870e2faa1122f89f831ddf39443bf6/docs/SESSION-ARRIVALS.md#L44-L70) 和 [`run`](https://github.com/vLLM-HUST/swe-prefix-reuse/blob/ef43ced21e870e2faa1122f89f831ddf39443bf6/docs/SESSION-ARRIVALS.md#L84-L102)，示例 `--provider codex --rate 0.1 --duration 1800 --seed 20261002` 需要至少 180 条合格的不同轨迹，8 条样例不够。[相邻调用对加权抽样](https://github.com/vLLM-HUST/swe-prefix-reuse/blob/ef43ced21e870e2faa1122f89f831ddf39443bf6/docs/SESSION-ARRIVALS.md#L9-L36)后冻结等待，模拟的是首输出间隔，用在上一轮完成之后，不能恢复原始用户思考时间或会话内相关性。只改 `--connections`，比较计划到 dispatch、headers sent、连接池等待、序列化、事件循环迟到和 offered TTFT。若服务端队列不变而 offered TTFT 增长，先排查发压端。[TraceLab 的输入口径](https://github.com/uw-syfi/TraceLab/blob/5c6550b0d08beff983e9159fe2575e7a2334c8c1/docs/prompt_cache_accounting.md#L3-L18)也要按提供方处理，Claude 的新增量含 cache creation，[Codex](https://github.com/uw-syfi/TraceLab/blob/5c6550b0d08beff983e9159fe2575e7a2334c8c1/docs/prompt_cache_accounting.md#L70-L83)取总输入减缓存读，计数都不能恢复物理块身份。

</details>

<details>
<summary>AgentPerf 改工具等待，AgentX 拒绝 8K 上下文</summary>

**4. 分开工具等待与输出长度。** [AgentPerf 接入已有服务](https://github.com/vLLM-HUST/hust-agentperf/blob/1fe80568c1e4b81b338ef276ccc6874a36d3704d/README.md#L132-L166)时先确认支持 `ignore_eos` 且上下文满足[默认 65,536](https://github.com/vLLM-HUST/hust-agentperf/blob/1fe80568c1e4b81b338ef276ccc6874a36d3704d/README.md#L104-L120)。先复用完全相同的录制，只改 `none → fixed_delay`，按会话比较实际发起次数、悬空等待和 TTFT。`fixed_delay` 按录制休眠，未执行工具。若 CLI 拒绝 `exact`，先保留失败记录，切换 `recorded` 另立一组。`aa-mini-v1` 只有 6 轮，用于安装检查，不能当 A/A 性能基线。

```bash
for mode in none fixed_delay; do
  uv run agentperf-local run --base-url http://127.0.0.1:8000/v1 \
    --model "$SERVED_MODEL" --output-token-policy exact --tool-mode "$mode" \
    --output-dir "results/tools-$mode"
done
```

**5. 验证 AgentX 启动计划。** 先在 CPU 执行 `python3 -B bench.py plan --target examples/target.json --profile smoke --concurrency 8`。本页用[示例](https://github.com/vLLM-HUST/agentx-bench/blob/795554d052068ac9eb63f5a1d2cea468dbb48c50/examples/target.json)核得 900 秒与并发 8，复制一份只把 `max_model_len` 改成 8,192 则[拒绝并退出 2](https://github.com/vLLM-HUST/agentx-bench/blob/795554d052068ac9eb63f5a1d2cea468dbb48c50/bench.py#L19-L34)。这里没有下载数据或访问模型。正式准备时按[准备步骤](https://github.com/vLLM-HUST/agentx-bench/blob/795554d052068ac9eb63f5a1d2cea468dbb48c50/README.md#L21-L64)执行 `uv sync --locked`、`uv run --frozen python prepare.py`，将 `examples/target.json` 复制到 `.cache/target.json`，填写真实服务、版本、预算和本地 tokenizer。运行 `uv run --frozen python bench.py plan --target .cache/target.json --profile smoke --concurrency 8`，只打印计划。`run` 另验 [AgentX harness 修订](https://github.com/vLLM-HUST/agentx-bench/blob/795554d052068ac9eb63f5a1d2cea468dbb48c50/bench.py#L74-L95)，通用 AIPerf 不能直接替换。256,000 是语料输入加输出的上限，另留模板开销，前面 8K 服务不适用。核对首轮前缀隔离、起始比例 0.25–0.75、seed 20260923、最多 30 秒排空。返回码为 0 且仅一份 `profile_export_aiperf.json`、`metadata.submission_valid=true` 才通过封装层，仍需核验实际硬件和任务完成清单。

</details>

### 组织实验的观测条件

先问采集是否覆盖目标步。组内一次 TP2 历史采集，只给分析器一份含 96,734 行 TASK 的库，程序正常退出却恢复出 **0 次回放**。只补同一 rank 的流映射，恢复出 62 次。逐项核对后，HOST 与 AIV 两对实测的时间差仍然一正一负，无法据此选出更快的后端。

<details>
<summary>CPU 重放，缺 stream_info.db 时为什么会得到零次</summary>

[perf-analyzer 的公开说明](https://github.com/vLLM-HUST/vllm-hust-website/blob/15d9414e4323b4df3c78e0b99ade418b4ab4f742/traceloom.html#L172-L193)注明开发仓访问受限。复查只需公开的 [TraceLoom 0.1.4](https://pypi.org/project/traceloom/0.1.4/) 和[证据包](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/releases/tag/evidence-traceloom-tp2-20261027-v1)。本页核对 `SHA256SUMS` 与 `MANIFEST.json`，逐个校验五个归档内 1,927 个文件。最小实验只取 `traceloom-tp2-c0-host-20261027.tar.zst` 和 `SHA256SUMS`，在新目录运行。使用 Linux x86_64、隔离 Python 环境和支持 zstd 的 tar。

```bash
set -eu
pkg=traceloom-tp2-c0-host-20261027.tar.zst
grep -F "  $pkg" SHA256SUMS | sha256sum -c -
tar --zstd -xf "$pkg" --wildcards \
  'analysis/c0-host/profile-copy/rank0_*_ascend_pt/ASCEND_PROFILER_OUTPUT/ascend_pytorch_profiler_0.db' \
  'analysis/c0-host/profile-copy/rank0_*_ascend_pt/PROF_*/host/sqlite/stream_info.db'
python3 -m pip install traceloom==0.1.4
set -- analysis/c0-host/profile-copy/rank0_*_ascend_pt
test "$#" -eq 1
rank=$1
dir=$(mktemp -d)
mkdir "$dir/ASCEND_PROFILER_OUTPUT"
db=$dir/ASCEND_PROFILER_OUTPUT/ascend_pytorch_profiler_0.db
cp "$rank/ASCEND_PROFILER_OUTPUT/ascend_pytorch_profiler_0.db" "$db"
python3 -m traceloom "$db" --threads 2 --output "$dir/alone.db"
set -- "$rank"/PROF_*
test "$#" -eq 1
dest="$dir/$(basename "$1")/host/sqlite"
mkdir -p "$dest"
cp "$1/host/sqlite/stream_info.db" "$dest/"
python3 -m traceloom "$db" --threads 2 --output "$dir/paired.db"
python3 - "$dir/alone.db" "$dir/paired.db" <<'PY'
from pathlib import Path
import sqlite3, sys
for name in sys.argv[1:]:
    conn = sqlite3.connect(Path(name).resolve().as_uri() + "?mode=ro", uri=True)
    tables = ("TASK", "traceloom_graph_launch", "traceloom_replay_cost_unit",
              "traceloom_replay_cost_member")
    print([conn.execute("SELECT COUNT(*) FROM " + t).fetchone()[0] for t in tables])
    print(conn.execute("SELECT code FROM traceloom_replay_cost_issue").fetchall())
    conn.close()
PY
```

两次解析都返回 0。单库得到 `[96734, 0, 0, 0]`，问题码 `no_replay_units`。多一份 8,192 字节的映射后得到 `[96734, 1798, 62, 46562]`，问题表为空。对照 [0.1.4 源码包](https://files.pythonhosted.org/packages/11/f3/9c7fd1f2dd4f5c9bb86c834f6c01ebf765e9766f14fbe20f7f05871b0a88/traceloom-0.1.4.tar.gz) 中 `native/src/adapters/ascend_sqlite_evidence.cpp` 第 544–563 行，先查数据库同目录的 `host/sqlite/stream_info.db`。在 `ASCEND_PROFILER_OUTPUT` 下找不到时，只有同级恰好一个 `PROF_*` 目录才会取其中的映射。多进程不要合并目录或按最近时间挑文件。

</details>

<details>
<summary>由一次 launch 追到设备任务，再复算八份 profile</summary>

[采集协议与计数](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/traceloom-tp2-20261027/summary.json#L1-L125)限定 Qwen3-0.6B FP16、910B2 双卡、TP2。[同步调度、序列上限 1、每步预算 32、PIECEWISE 档 1，关闭 APC](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/traceloom-tp2-20261027/README.md#L8-L21)。顺序为 HOST → AIV → AIV → HOST。每进程预热两次再串行采两条，每条输入 8、贪心生成 32 并忽略 EOS。归档报告输出一致。只用这组历史配置核对结构，未在本页固定版本重跑推理。

1. 从 `analysis/c0-host/raw-worker-0.json` 的首个 `accepted_bodies` 查原始库。对照[原始表与导出表的关联键](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/traceloom-tp2-20261027/reproduction/striatrace-comparison/raw_tp2_audit.py#L75-L105)，按库身份和 `TASK.rowid` 找 1400 的 `MODEL_EXECUTE`、1411 的 `NOTIFY_WAIT`、1439 的 `NOTIFY_RECORD`，再查 1401 的 `KERNEL_AIVEC`。它在 stream 37 持续 2,160 ns。单库中 `globalTaskId` 可重复 62 次，不能单独作键。
2. 对上述 CPU 重放的 46,562 个成员，逐个比对设备、launch 起点、原始行号、起止与 stream，均与 `worker-0.db` 对齐。再按下一栏规则，直接从八套原始数据库独立重建控制事件和成员。逐行与封存清单比对，273,544 条成员记录全部匹配。
3. 每份 profile 的 model ID 序列以 29 次 launch 为一组，完整重复 62 次，共 14,384 次 launch、496 组。依[区间算法](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/traceloom-tp2-20261027/reproduction/striatrace-comparison/compare_tp2_structures.py#L114-L154)，每组取第一段开始到末段等待结束，另对[成员时间区间排序、合并重叠](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/traceloom-tp2-20261027/reproduction/striatrace-comparison/compare_tp2_structures.py#L176-L196)。并行时直接相加会重复计时。本例 496 组已识别成员的时长和恰好都等于并集。包络减并集还可能包括等待、未覆盖的工作或调度空隙。逐 rank 复算三列中位数均与[历史表](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/traceloom-tp2-20261027/summary.json#L150-L254)一致。

两对都按 HOST → AIV 比较，rank 0 的包络中位数第一对 20.908 → 19.274 ms，第二对 18.063 → 19.768 ms。每次回放的成员数都从 751 降到 352，但包络变化方向相反。独立单位只有 4 个进程，两张卡共享进程，62 组也共享一次启动。没有无采集速度结论，也缺少从生产请求 ID 到这组 launch 的关联。

</details>

<details>
<summary>怎样把一次图回放匹配到 TASK，容差过窄和过宽各漏什么</summary>

对照 [TP2 输入表](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/traceloom-tp2-20261027/reproduction/striatrace-comparison/raw_tp2_audit.py#L38-L75)和[控制事件算法](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/traceloom-tp2-20261027/reproduction/optimization-guidance-v2/raw_replay_baseline.py#L18-L118)，CPU 用 SQLite 联表和排序区间查找复算，输入只取每个 rank 的原始库和流映射。先锁定采集身份，再按以下步骤匹配。

1. 用 `STRING_IDS` 解出 `TASK.taskType`。按启动时刻遍历 `MODEL_EXECUTE`，以同设备、stream、connection 查尚未配对且开始不早于启动结束的 `NOTIFY_WAIT`，要求唯一。
2. 在同设备、已捕获模型的 `NOTIFY_RECORD` 中，要求尚未配对，结束与等待结束之差不超过 10,000 ns，且候选唯一。由它取得 model ID，再核对所在流确实出现在 `CaptureStreamInfo`。第一个例子里 record 和 wait 的结束相差 460 ns。
3. 由有名字或类型的 `COMPUTE_TASK_INFO` 和有名字的 `COMMUNICATION_TASK_INFO` 取 `globalTaskId` **集合**，用来筛任务种类。对同设备、模型及捕获流，只保留起止均落在 launch 开始至三项控制事件最晚结束间的任务。保留原始行号，避免同 ID 多次出现时联表扩行。

以 c0-host 的 rank 0 为例。只改结束容差为 0，没有一项匹配。改成 500 ns，缺 137 项。按历史规则 10,000 ns，匹配 1,798 项。放宽到 500,000 ns，有两项候选不唯一。以上是该组历史数据的敏感性检查。遇到缺失和歧义时保留未匹配记录，不拿最近时刻补齐。

</details>

<details>
<summary>用 step trace 比对实际形状、慢 rank 和整轮周期</summary>

[BetterScale 的计时协议](https://github.com/vLLM-HUST/vllm-hust-website/blob/15d9414e4323b4df3c78e0b99ade418b4ab4f742/docs/BETTERSCALE-STEPS.md#L8-L58)在设备流上从一次执行入口量到下一次，最后一步无后继就舍弃。在 HTTP 排空后统一读事件。另用独立短采集解释异常。逐 cohort 先取平均周期较慢的 rank，再给有效 cohort 等权。按真实分派取样，输入 2,048 可能拆成 1,536 和 512 两步。forward 包络包含提交和等待，两个 forward 之间也可能在做采样和准备。

CPU 从 [Qwen 22 点](https://github.com/vLLM-HUST/vllm-hust-website/blob/15d9414e4323b4df3c78e0b99ade418b4ab4f742/data/betterscale-qwen-steps.json)与 [DeepSeek 33 点](https://github.com/vLLM-HUST/vllm-hust-website/blob/15d9414e4323b4df3c78e0b99ade418b4ab4f742/data/betterscale-dsv4-steps.json)复核周期与速率换算。历史 910B2、Qwen3.8-27B TP2、decode B1、初始 1,024 的周期 30.187 → 27.089 ms，缩短 10.26%，倒数对应的步频上升 11.44%。本例同时换图模式、档位和任务队列，不能单独归功于某个开关。APC 虽开，每组都清缓存和隔离前缀。迁移到真实负载要重新匹配热前缀与混排比例，另报输出 token/s 和用户达标率。

[DeepSeek 的 DP 反例](https://github.com/vLLM-HUST/vllm-hust-website/blob/15d9414e4323b4df3c78e0b99ade418b4ab4f742/docs/BETTERSCALE-STEPS.md#L62-L79)里，1,024 的 prefill 拆为 1,018 加 6。后面 6 个仍是提示续块，误算成 K5 decode 会污染分组。两点基线各有 8 组，候选各仅 2 组且来自同一次启动。先查请求是否在所有 rank 进入同一轮，再决定能否比较。

</details>

<details>
<summary>打通服务采集与调度身份，查漏发、绑核和 P99</summary>

**先选采集层。** 要看服务排队和批次，按 [Ascend MS Service Profiler 指南](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/developer_guide/performance_and_debug/service_profiling_guide.md#L158-L214) 设置 `SERVICE_PROF_CONFIG_PATH`，按需指定 `PROFILING_SYMBOLS_PATH`，启动后将配置的 `enable` 改为 1。采完等文件落盘，在本次目录执行 `msserviceprofiler parse --input-path=./ --output-path output`，先对 `request.csv`、`batch.csv`、`kvcache.csv`，再查 `chrome_tracing.json` 和 `profiler.db`。这组产物与上文 torch_npu 的设备库分别验收。组内[解析包装](https://github.com/vLLM-HUST/vllm-hust-profiling/blob/4a0dfbfd33779b03db6998350825ad7ff889789e/scripts/parse_msserviceprofiler.py#L1-L27)仅处理 Pandas 写入 `rid` 列的兼容问题。[采集脚本](https://github.com/vLLM-HUST/vllm-hust-profiling/blob/4a0dfbfd33779b03db6998350825ad7ff889789e/scripts/run_msserviceprofiler.sh#L285-L309)遇到非零退出也可能继续解析，检查的是有完成且零失败，另核计划数、实发数和终态。

[TraceLoom 接入条件](https://github.com/vLLM-HUST/vllm-hust-website/blob/15d9414e4323b4df3c78e0b99ade418b4ab4f742/traceloom.html#L206-L258)区分 `TracingAsyncScheduler` 与 `LinkedTracingAsyncScheduler`。前者只留调度上下文。要关联设备，需要匹配的独立源码副本、已审核的 `transport-worker.patch`、正常 profiler 及全部相关 producer 的 JSONL。缺任一项就把结论停在已覆盖的层。

- **先检查负载计划。** [SAGE 负载工作台](https://workbench.sage.org.ai/#/workloads/library)已有导出的公开材料计划时，按 [`studio_plan`](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/src/vllm_hust_benchmark/studio_plan.py#L525-L583)执行 `python3 -m vllm_hust_benchmark.studio_plan "$STUDIO_DIR/plan" --receipt "$STUDIO_DIR/receipt.json" --profile`。核对分来源长度、频数、滑窗峰值、相对时序与配额。`runtime=not_executed` 表示只做构造核验。用计划中的同一批 ID 分层观察短长上下文、冷暖前缀和工具阻塞。[SAGE 推理优化定位](https://workbench.sage.org.ai/#/topics/inference-diagnosis)帮助区分工作量变化、偶发慢步和持续回归。
- **同一对照不要暗改绑核。** 按[组内 Profiling 环境说明](https://github.com/vLLM-HUST/vllm-hust-profiling/blob/4a0dfbfd33779b03db6998350825ad7ff889789e/README.md#L65-L92)准备实际模型、设备和新的 `ROOT_DIR`，按下方单场景步骤采集。检查[启动脚本](https://github.com/vLLM-HUST/vllm-hust-profiling/blob/4a0dfbfd33779b03db6998350825ad7ff889789e/scripts/run_profiling.sh#L46-L73)，`false` 臂未给 `ADDITIONAL_CONFIG` 时会额外关闭 CPU 绑定。两臂应显式用同一受支持的设置并核实最终亲和性。例如确认后统一导出 `ADDITIONAL_CONFIG='{"enable_cpu_binding":false}'`。记录 `COMMON_MODEL_14B` 对应的真实版本，`RANDOM_REQUEST_RATE=1` 时核对[参数](https://github.com/vLLM-HUST/vllm-hust-profiling/blob/4a0dfbfd33779b03db6998350825ad7ff889789e/scripts/run_profiling.sh#L65-L87)为 TP1、输入 1,024、输出 256、上下文 4,096、最大并发序列 8、每步预算 4,096。已有 benchmark 和解析 trace 时可能跳过。核对 `versions.txt`、`benchmark/random-online.json`、`parsed/chrome_tracing.json` 后，按 step 和 rank 检查最长项是否在关键路径。
- **同一页两个 P99 可能用不同算法。** [分析器](https://github.com/vLLM-HUST/vllm-hust-profiling/blob/4a0dfbfd33779b03db6998350825ad7ff889789e/scripts/analyze_top10.py#L125-L165)从 `parsed/request.csv` 和 `batch.csv` 读毫秒，另将 [`profiler.db` 的 `slice.duration`](https://github.com/vLLM-HUST/vllm-hust-profiling/blob/4a0dfbfd33779b03db6998350825ad7ff889789e/scripts/analyze_top10.py#L88-L105) 除以一百万。`queue_p99_ms` 等取[排序后下标](https://github.com/vLLM-HUST/vllm-hust-profiling/blob/4a0dfbfd33779b03db6998350825ad7ff889789e/scripts/analyze_top10.py#L58-L63) `int(0.99×(n−1))`，[`p99_ttft_ms` 直接抄 benchmark](https://github.com/vLLM-HUST/vllm-hust-profiling/blob/4a0dfbfd33779b03db6998350825ad7ff889789e/scripts/analyze_top10.py#L179-L192)，固定版 [vLLM 用 NumPy 插值](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L756-L760)。本页 CPU 用 31 个 1 ms 和一个 100 ms 对照，得到 1 ms 和 69.31 ms。先统一样本与分位数算法，再判断尾部变化。全场景流程的 `analysis/metrics-all-runs.csv` 保留全部轮次，[主表同场景同模式优先选 `-32` 后缀](https://github.com/vLLM-HUST/vllm-hust-profiling/blob/4a0dfbfd33779b03db6998350825ad7ff889789e/scripts/analyze_top10.py#L213-L221)，不能据文件名推断独立重复数。
- **只看到事件时，先验证覆盖。** [TraceLoom 公开页](https://github.com/vLLM-HUST/vllm-hust-website/blob/15d9414e4323b4df3c78e0b99ade418b4ab4f742/traceloom.html#L92-L98)的 Qwen3-0.6B Ascend TP1 独立示例有 30 次回放、10,170 个关联成员。[观察条件](https://github.com/vLLM-HUST/vllm-hust-website/blob/15d9414e4323b4df3c78e0b99ade418b4ab4f742/traceloom.html#L145-L154)要求显式身份传递。核对未匹配和重复的 step、缺 rank、回放成员总数及时间重叠，不把相近的 launch 强行归属。对[请求生命周期卡片](https://github.com/intellistream/auto-research-report-website/blob/58de2ae96d0d06a575b3351e14285074622ec903/data/group-research/research-atlas.v1.json#L1615-L1621)保留原故障对照和预设门槛。对[恢复观测卡片](https://github.com/intellistream/auto-research-report-website/blob/58de2ae96d0d06a575b3351e14285074622ec903/data/group-research/research-atlas.v1.json#L1380-L1386)要求同一次恢复的唯一身份和完整回执，缺失、重复均记为不可验证。对 [CLM](https://github.com/intellistream/auto-research-report-website/blob/58de2ae96d0d06a575b3351e14285074622ec903/data/group-research/research-atlas.v1.json#L1733-L1739)分别记录回收意图、实际释放与控制器收件。卡片未给出可独立复跑的实现时，止于这些验收条件。

**只跑 random-online，怎样读结果？** [全场景绘图](https://github.com/vLLM-HUST/vllm-hust-profiling/blob/4a0dfbfd33779b03db6998350825ad7ff889789e/scripts/analyze_top10.py#L349-L359)要查六个场景的两种模式，只跑一项时可能在[写出部分报表之后](https://github.com/vLLM-HUST/vllm-hust-profiling/blob/4a0dfbfd33779b03db6998350825ad7ff889789e/scripts/analyze_top10.py#L383-L395)抛异常。在上述 Profiling 仓库的独立副本中，把以下代码保存为根目录的 `read_random.py`，用普通模式 Python 调用[单轮读取](https://github.com/vLLM-HUST/vllm-hust-profiling/blob/4a0dfbfd33779b03db6998350825ad7ff889789e/scripts/analyze_top10.py#L125-L210)和[场景配对](https://github.com/vLLM-HUST/vllm-hust-profiling/blob/4a0dfbfd33779b03db6998350825ad7ff889789e/scripts/analyze_top10.py#L213-L257)。这里只读本轮默认目录，`-32` 历史目录不参与。

```python
import json, math, os, sys
from pathlib import Path
from scripts.analyze_top10 import one_run, primary_rows, ab_rows

if len(sys.argv) != 2 or sys.argv[1] not in ("true", "false", "both"):
    raise SystemExit("python3 read_random.py true|false|both")
modes = ("true", "false") if sys.argv[1] == "both" else (sys.argv[1],)
assert os.environ["ROOT_DIR"].strip(), "ROOT_DIR"
root = Path(os.environ["ROOT_DIR"])
rows = []
for mode in modes:
    path = root / f"random-online-eager-{mode}"
    raw = json.loads((path / "benchmark/random-online.json").read_text())
    for key, value in dict(num_prompts=32, completed=32, failed=0,
                           total_output_tokens=32*256).items():
        assert raw[key] == value, (mode, key, raw[key])
    assert len(raw["input_lens"]) == 32 and all(n > 0 for n in raw["input_lens"])
    assert sum(raw["input_lens"]) == raw["total_input_tokens"]
    assert raw["output_lens"] == [256]*32, (mode, "output_lens")
    assert isinstance(raw["errors"], list) and len(raw["errors"]) == 32, (mode, "errors")
    for i, error in enumerate(raw["errors"]):
        assert error in ("", None), (mode, i, error)
    r = one_run(path)
    assert r and r["scenario"] == "random-online" and r["mode"] == mode
    for k in ("trace_present", "request_csv_present", "batch_csv_present"):
        assert r[k], (mode, k)
    assert (path / "parsed/chrome_tracing.json").stat().st_size > 0
    for k in ("duration_s", "output_throughput", "mean_tpot_ms", "p99_ttft_ms",
              "queue_p95_ms", "decode_model_exec_p95_ms", "model_exec_max_ms"):
        assert r[k] is not None and math.isfinite(r[k]) and r[k] >= 0, (mode, k)
    assert r["duration_s"] > 0 and r["output_throughput"] > 0
    rows.append(r)
pairs = ab_rows(primary_rows(rows))
assert len(pairs) == len(modes) - 1
print(json.dumps(dict(rows=rows, pairs=pairs), allow_nan=False))
```

**采集前准备。** 用[ Python 版 `vllm bench`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/cli/benchmark/main.py#L23-L35)。在同一副本的 `scripts/run_msserviceprofiler.sh` 中，给 [`BENCH_ARGS` 的 `--save-result`](https://github.com/vLLM-HUST/vllm-hust-profiling/blob/4a0dfbfd33779b03db6998350825ad7ff889789e/scripts/run_msserviceprofiler.sh#L232-L249) 同行追加 `--save-detailed`，保存差异。原脚本[不保留 `output_lens` 与 `errors`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L2380-L2395)，缺列时停下补采。固定版 [random + openai 会忽略 EOS](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/benchmarks/serve.py#L2133-L2139)。核对实际输入长度与模板，逐条保存完整流以独立判断终态。指定绝对路径 `CKPT`、已分配设备号 `DEVICE`、空闲端口 `PORT`（[资源检查](https://github.com/vLLM-HUST/vllm-hust-profiling/blob/4a0dfbfd33779b03db6998350825ad7ff889789e/scripts/check_runtime_resources.sh#L10-L22)要求 `npu-smi` 能直接查询该设备）、全新的绝对路径 `ROOT_DIR`，导出两个源码根 `VLLM_ROOT` 和 `VLLM_ASCEND_ROOT`。核实[可见卡、CANN 和符号表](https://github.com/vLLM-HUST/vllm-hust-profiling/blob/4a0dfbfd33779b03db6998350825ad7ff889789e/scripts/run_msserviceprofiler.sh#L61-L90)以及[7B、两个数据集和采集依赖](https://github.com/vLLM-HUST/vllm-hust-profiling/blob/4a0dfbfd33779b03db6998350825ad7ff889789e/scripts/check_environment.sh#L22-L43)。预检通过也要核对工作进程加载的版本。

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
  SCENARIO_FILTER=random-online MODE_FILTER=both RANDOM_PROMPTS=32 RANDOM_REQUEST_RATE=1 \
    bash scripts/run_profiling.sh &&
  python3 read_random.py both
```

**判读。** 只采 eager 时两处 `both` 都改为 `true`。CPU 用合成 benchmark、CSV 与 SQLite 复跑，单臂 `rows` 含一条记录、`pairs` 为空，双臂两条记录、一对。在 false 臂的索引 30 注入超时错误，`both` 中止且不输出配对，单读 `true` 仍通过。缺列、短输出或关键指标缺失也会中止。`trace_present` 只查文件，`mode_evidence` 只查[日志关键字](https://github.com/vLLM-HUST/vllm-hust-profiling/blob/4a0dfbfd33779b03db6998350825ad7ff889789e/scripts/analyze_top10.py#L116-L122)。再检查版本、实际绑核、图回放、trace 可读性和事件覆盖。逐一用请求 ID 和时间窗排除探活、预热及额外请求，CSV 行数和这 32 条没有天然的一一对应关系。任一臂缺数据都不能宣称加速。

</details>

### 历史实验复核

#### 不上机先核对分母

按原始直方图和计时复算，再数独立对照。15 份候选记录中有 3,090 条成功请求，另有 11 处复用对照，不能把复用位置算成新一轮运行。

<details>
<summary>复核 SR2/SR4 输出长度、时钟与共享专家命中</summary>

[负载仓 #917](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/pull/917) 与[官网 #911](https://github.com/vLLM-HUST/vllm-hust-website/pull/911)补齐了公开计数和时钟。[官网复核页](https://vllm-hust.sage.org.ai/reproduce.html)下载完整离线包时核对 SHA-256、[发布修订](https://github.com/vLLM-HUST/vllm-hust-website/blob/15d9414e4323b4df3c78e0b99ade418b4ab4f742/.github/benchmark-publication.toml)和[说明](https://github.com/vLLM-HUST/vllm-hust-website/blob/15d9414e4323b4df3c78e0b99ade418b4ab4f742/scripts/reproduction/guide.md#L1-L11)。用 Python 3.10+ 在解压后的空白工作副本中执行 `python3 -I -B -X utf8 verify.py`，核对 PASS 和基准提交。作者报告覆盖 80 组配对、160 个速率，另列 252 条测量记录。查看 [`pair_inputs`、`measurements`、`sr_inputs` 与 `validation`](https://github.com/vLLM-HUST/vllm-hust-website/blob/15d9414e4323b4df3c78e0b99ade418b4ab4f742/scripts/reproduction/guide.md#L28-L50)。留意复用对照、只测基线、未测和不适用，早期 R10 有些窗口缺计数与时钟，只能复核全程值。

**可独立复算的子集。** 在 [llm-workloads-and-benchmarks `7aa7cdd`](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/sr-rate-inputs-v1/README.md#L1-L25) 根目录运行下面代码即可，无需引擎和题目。`observations` 是候选测量，[输出长度直方图](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/sr-rate-inputs-v1/candidates.json#L3-L16)的每行给出长度与请求数。`reused_controls` 是复用位置。

```python
from pathlib import Path
import json, math

data = json.loads(Path("reports/sr-rate-inputs-v1/candidates.json").read_text())
rows = [r for group in data["observations"].values() for r in group.values()]
for r in rows:
    hist = r["output_length_histogram"]
    assert sum(n for _, n in hist) == r["requests"]
    tokens = sum(length * n for length, n in hist)
    assert tokens == r["output_tokens"]
    assert math.isclose(tokens / r["duration_seconds"], r["reported_rate"], rel_tol=1e-10)
print(len(rows), sum(r["requests"] for r in rows),
      sum(len(v) for v in data["reused_controls"].values()))
```

本页 CPU 复算结果为 `15 3090 11`，分别是 SR2/SR4 候选记录、成功请求和复用位置数。只验证这些汇总数字的算术，未运行完整离线包或重判答案。SR2 五项取 v2，C8 取 v3。SR4 的 C8 计时含排空，另有[固定 900 秒的配对](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/sr-rate-inputs-v1/paired.json)只数窗内输出。不能让两者共用一个分母。独立的 [C1 与 judge 数据](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/sr-rate-inputs-v1/additional.json)不拼到主对照。

**怎样证明确实走了新路径？** [SR4 共享专家融合实测](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/b1-sr4-20261120/README.md#L1-L26)基于 B1-r8，Qwen3.5-35B-A3B BF16，2×910B2、TP2、E36/R54、MTP2、FULL，Host State 4 GiB/rank、KV 20 GiB/rank。16K 并发 8 的两轮中，[两 rank 的正式回放数下界](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/b1-sr4-20261120/summary.json#L446-L478)分别为每卡 3,738 和 3,716。候选[首轮](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/sr-rate-inputs-v1/candidates.json#L3051-L3065) `191×256 / 302.7976`、[复测](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/sr-rate-inputs-v1/candidates.json#L3081-L3095) `190×256 / 302.3186`，得到 161.48 和 160.89 tok/s。两次都复用同一份 159.63 tok/s 的 r8 对照。吞吐增加 1.16%、0.79%，TTFT P95 却增加 1.57%、7.31%。MMLU-Pro 正确数 147→143/200，FrontierScience 66→62/160，未决 8→9。保留为场景结果，未通过常规准入。两轮有命中证据，仍缺两组独立的新基线。

</details>

#### 图档位与独立重复

先把同一轮的两臂配对。检查启用后实际命中哪些图档，还要记录额外捕图时间、图显存和损失的 KV 容量。

<details>
<summary>五对图档实验与 SGLang 扩展包的可复现边界</summary>

**一次实验有多少独立样本？** [Graph Coverage](https://github.com/vLLM-HUST/vllm-hust-graph-coverage/blob/518415a3f55dc249f92b4a244fd14b6d232d704f/src/traceloom_graph_coverage/__init__.py#L14-L38) 默认不改参数，显式启用要求图执行、`max_num_seqs=4`、开启分块预填充、关闭前缀缓存且步预算为 32 或 128。[历史协议](https://github.com/vLLM-HUST/vllm-hust-graph-coverage/blob/518415a3f55dc249f92b4a244fd14b6d232d704f/evidence/protocol.json#L1-L49)在单张 910B2、Qwen3-0.6B FP16、TP1、步预算 32 下，把图档 `[1,2,4]` 扩到 `[1,2,4,8,16,32]`。按[逐进程结果](https://github.com/vLLM-HUST/vllm-hust-graph-coverage/blob/518415a3f55dc249f92b4a244fd14b6d232d704f/evidence/result.json#L7-L86)复算，每进程 8 个无采集批次取中位数，再按臂各取 5 个进程的中位数，978.66 → 420.66 ms，下降 57.02%，输出 token 一致。以 5 对进程评估波动，80 个批次包含进程内重复。原 vLLM / vLLM-Ascend 提交为 `0fc695f` / `f4a08bd`，有历史观测补丁。按[交替顺序](https://github.com/vLLM-HUST/vllm-hust-graph-coverage/blob/518415a3f55dc249f92b4a244fd14b6d232d704f/docs/EVIDENCE.md#L17-L23)迁到[固定平台](#固定平台实验)需重查命中、启动开销和显存。

上述[冻结协议](https://github.com/vLLM-HUST/vllm-hust-graph-coverage/blob/518415a3f55dc249f92b4a244fd14b6d232d704f/evidence/protocol.json)还固定 torch_npu 2.10.0.post4、异步调度，四条输入 8/48/96/160 token 同时到达，每条输出 16，预热 1 批。用 [公开配置包](https://github.com/vLLM-HUST/vllm-hust-graph-coverage/blob/518415a3f55dc249f92b4a244fd14b6d232d704f/src/traceloom_graph_coverage/__init__.py#L14-L38)做 CPU 检查。在其根目录用 `PYTHONPATH=src python3` 运行以下代码。B 从相同原始参数单独构造，若把 A 的显式档位直接塞给 B，包会拒绝冲突。

```python
from traceloom_graph_coverage import configure
from statistics import median
import json

cfg = dict(max_num_seqs=4, max_num_batched_tokens=32,
           enable_chunked_prefill=True, enable_prefix_caching=False)
assert configure(cfg) == cfg
b = configure(cfg, enabled=True)
assert b["compilation_config"]["cudagraph_capture_sizes"] == [1, 2, 4, 8, 16, 32]
assert "compilation_config" not in cfg
try:
    configure(dict(cfg, enforce_eager=True), enabled=True)
except ValueError:
    pass
else:
    raise AssertionError("eager should be rejected")

rows = json.load(open("evidence/result.json"))["service"]["processes"]
pairs = {k: {r["arm"]: r["batch_ms"] for r in rows if r["block"] == k}
         for k in range(5)}
assert len(rows) == 10 and all(len(p) == 2 for p in pairs.values())
a, b = (median(p[arm] for p in pairs.values()) for arm in ("default", "expanded"))
print(round(a, 2), round(b, 2), round(100 * (1 - b / a), 2))
print([round(100 * (1 - p["expanded"] / p["default"]), 2) for p in pairs.values()])
```

本页验证了默认不变、显式扩档与 eager 拒绝，复算 5 对批完成时间的降幅为 55.08%、58.48%、57.80%、56.98%、57.81%。与上面的两臂中位数之比是不同统计量。迁移时把两组配置分别交给 `LLM(**kwargs)`，同时保存启动参数和引擎最终档位。若基线已覆盖目标形状，先确认两臂仍有差别。另测冷启动时间、图显存和可用 KV。预算 128 的[另一次实验](https://github.com/vLLM-HUST/vllm-hust-graph-coverage/blob/518415a3f55dc249f92b4a244fd14b6d232d704f/docs/EVIDENCE.md#L3-L7)保留编译缓存，额外捕图约 1.30 秒、图内存约 10 MiB，不能计入上述预算 32 的跑数。

**SGLang 的已测核心和可安装包要分开。** 组内 [Prepared Dispatch](https://github.com/vLLM-HUST/sglang-hust-prepared-dispatch/blob/27e296ffbb9515b9015609caf8fb7eafac7f4a23/README.md#L1-L18) 用于 SGLang 0.5.23 `297e54f`、Torch 2.10.0+cpu、TorchNPU 2.10.0.post6、CANN 9.1。两臂都保留 batch-copy，只在候选为 28 个 FIA 调用预建固定参数，每步仍传实时 KV 长度。[冻结协议](https://github.com/vLLM-HUST/sglang-hust-prepared-dispatch/blob/27e296ffbb9515b9015609caf8fb7eafac7f4a23/evidence/protocol.json)为 Qwen3-0.6B BF16、910B2 TP1，图档 1/2/4/8，batch 5、输入 128、输出 64、温度 0、忽略 EOS、保留 top-1 logprob，每进程预热 2 批、计时 6 批。AB/BA/BA/AB 共 8 个无采集进程。[作者报告](https://github.com/vLLM-HUST/sglang-hust-prepared-dispatch/blob/27e296ffbb9515b9015609caf8fb7eafac7f4a23/docs/EVIDENCE.md#L1-L24)四个配对吞吐比的中位数 1.09346，240 个请求的 15,360 个生成 token、top-1 ID 及所选与 top-1 logprob 一致。初版 ABI 构建失败，未计时。采样诊断与服务测速分开。

复查公开包先按[专用检出与检查步骤](https://github.com/vLLM-HUST/sglang-hust-prepared-dispatch/blob/27e296ffbb9515b9015609caf8fb7eafac7f4a23/README.md#L19-L72)执行 `traceloom-prepared-dispatch mount /path/to/sglang-mod --with-batch-copy`，指定独立的 `TRACELOOM_PREPARED_DISPATCH_BUILD`，再执行 `traceloom-prepared-dispatch build` 和 `traceloom-prepared-dispatch check`。只挂载默认关闭。候选设 `TRACELOOM_PREPARED_DISPATCH_ENABLE=1`，诊断设 `TRACELOOM_PREPARED_DISPATCH_EVIDENCE=1` 与 `TRACELOOM_PREPARED_DISPATCH_METADATA_GUARD=1`，按 PID 核对安装、图准备、首次生效和活跃 KV。另查 batch 2 与 3→2→1，关诊断再计时。重启时清除开启变量恢复共同基线，`TRACELOOM_PREPARED_DISPATCH_KILL_SWITCH=1` 优先。[打包之后尚无独立设备复测](https://github.com/vLLM-HUST/sglang-hust-prepared-dispatch/blob/27e296ffbb9515b9015609caf8fb7eafac7f4a23/docs/EVIDENCE.md#L19-L35)，不能把该结果转写为当前 SGLang 或 vLLM 的收益。

</details>

<a name="吞吐提高哪些请求反而变慢"></a>

#### 任务质量与分组延迟

**吞吐提高，哪些请求反而变慢？**

一个抢占重算案例里，压力请求首字从 1,567 降至 693 ms，长请求完成却从 1,200 升到 2,561 ms。输出一致仍触犯事先约定的 5% 退化上限。

<details>
<summary>五项任务的质量分母与长请求退化反例</summary>

**先查五项清单。** 在负载仓 `7aa7cdd` 根目录执行 `python3 -I -B docs/dataset-standards/five-datasets-v1/verify.py`。本页用该提交的完整公开目录在 CPU 上[验证通过](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/docs/dataset-standards/five-datasets-v1/verify.py#L10-L72)。脚本核对文件成员、大小与摘要、任务去重和分层、Frontier 排序、SWE 与 Terminal 的任务和请求数。每臂分别是 200 / 200 / 160 道题与 64 / 48 次轨迹请求。这里验证清单身份，未取题或运行推理。

**锁定质量契约。** [固定五项标准](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/docs/dataset-standards/five-datasets-v1/README.md#L6-L28)中，MMLU-Pro 固定 200 题同时到达，输出上限 8,192、温度/seed 为 0。HLE 200 题按 Gold 文本 64、图像 10、Revision 文本 113、图像 13 分层，Frontier 分 Olympiad 100 与 Research 60，solver 上限 16,384、judge 8,192、并发 16。SWE 和 Terminal 使用冻结历史、原工具描述、`tool_choice=none`，并发 8、输入上限 16,384、输出上限 2,048，保留 EOS。后四项温度 0、seed 17、关闭 thinking。轨迹逐项对齐 `/tokenize` ID 摘要，换新 salt 排除 KV 复用。固定两臂 judge 身份，保留失败、预算截断、提取错误和未决，分开报配对答对→答错及答错→答对。公开协议不附全量题目、答案或运行环境，只有汇总时不能重判。

- **换指标。** vLLM-HUST [五项公开结果](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/five-datasets-standard-20261113/summary-public-v2.json#L1-L39)合并 15 个封存阶段，未新增推理。Qwen3.5-35B-A3B BF16、双卡 910B2 TP2，从 B0 到 B1 同时更换多项软件。[MMLU-Pro 200 题](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/five-datasets-standard-20261113/summary-public-v2.json#L43-L155)输出从 465.78 升到 935.99 tok/s，答对题数 150 → 149。[HLE 200 题](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/five-datasets-standard-20261113/summary-public-v2.json#L163-L257)输出从 560.66 升到 840.50 tok/s，平均 TTFT 却从 530.47 升至 899.32 ms。[稳定性订正](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/five-datasets-standard-20261113/STABILITY-AUDIT-v1.md#L17-L55)还区分输入长度、最终总上下文和持续处于 16K 以上的真实任务窗口。这些变化无法归因到单一 MOD，也不能据请求全部返回判定长稳通过。

  [两套运行栈](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/five-datasets-standard-20261113/summary-public-v2.json#L21-L37)从 Core/Ascend 0.18 系列变到 Core `f18cf803c`、Ascend `74f0c0a27` 的开发构建，Torch 2.9→2.13。[按输入和总上下文分别计数](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/five-datasets-standard-20261113/STABILITY-AUDIT-v1.md#L22-L32)，HLE 两臂输入达 16K 均为 0，加输出后分别有 119、124 条达 16K。这不提供连续真实任务窗口，停服后的错误也要与服务期崩溃区分。

- **换请求群。** IntelliStream [StateAxis 抢占重算](https://github.com/intellistream/stateaxis-preemption-recompute/blob/4402c6567d50105192b881916d0ed9edc3f0485b/evidence/ISSUE57_PREEMPTION_RECOMPUTE_CLOSURE_20260815.md#L40-L84)在 Qwen2.5-14B BF16、17 个状态槽、320 个 KV 块下，对 1 个长请求和 4 个压力请求做 3 组配对实验，每次都重启服务。候选每次重算 2,178 token，输出一致，压力请求 TTFT p50 的跨轮中位数从 1,567 降至 693 ms，长请求的端到端时延却从 1,200 升至 2,561 ms，违反 5% 退化上限。[当前 mock worker 验证](https://github.com/intellistream/stateaxis-preemption-recompute/blob/4402c6567d50105192b881916d0ed9edc3f0485b/EVIDENCE.md#L3-L23)只覆盖接入与正确性。

  [原始 R1 与 R2 条件](https://github.com/intellistream/stateaxis-preemption-recompute/blob/4402c6567d50105192b881916d0ed9edc3f0485b/evidence/ISSUE57_PREEMPTION_RECOMPUTE_CLOSURE_20260815.md#L21-L55)显示，R1 用 256 块无法容纳 17×18 块，提交 15、完成 14 后停下，不报性能。R2 用 Ascend 0.23.0rc1 镜像、16 个预留状态、2,177-token 输入、调度 batch 1，长请求输出 32，压力请求各输出 1。三对顺序 AB/BA/AB，预留状态就绪后计到全部请求完成。候选每轮仅抢占和恢复各一次，回退为零，长请求 TTFT 几乎不变，TPOT 29.280→73.170 ms。[冻结结论](https://github.com/intellistream/stateaxis-preemption-recompute/blob/4402c6567d50105192b881916d0ed9edc3f0485b/evidence/ISSUE57_PREEMPTION_RECOMPUTE_CLOSURE_20260815.md#L61-L86)为负，维持默认关闭。复查时把[事件序列和各臂记录](https://github.com/intellistream/stateaxis-preemption-recompute/blob/4402c6567d50105192b881916d0ed9edc3f0485b/EVIDENCE.md#L10-L23)按请求和代际对上，先验释放、失效、恢复与输出，再判是否超过受保护请求的上限。

</details>

**交付一次对照。** 原始请求和 trace 留在实验侧。公开摘要至少列明版本、工作量与唯一变量，计划、发出、成功、合格和排空数量，质量分母、各分层尾延迟及每对结果，实际分支命中、回退、未覆盖条件和证据链接。启动被拒、路径没触发、触发后无收益、正确性失败分开记录，避免把任何一种写成零开销。
