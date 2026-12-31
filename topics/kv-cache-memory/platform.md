<a name="kv-cache-与上下文记忆--实验平台"></a>

# KV 与上下文 · 组织与固定平台

[← 专题入口](../kv-cache-memory.md) · [工业实现](industry.md) · [研究问题与论文](papers/README.md)

[固定平台实验](#固定平台实验) · [上游与跨平台资料](#上游与跨平台资料) · [组织资源 · 公开 MOD](#组织资源--公开-mod) · [同题对照](papers/README.md#同题对照)

本页用 CPU 复核公开记录与控制逻辑。上机前核对[版本、设备与记录方法](../README.md#固定实验平台)。910B2 实验列出源码预期，历史设备结果另标来源。

| 手边条件 | 建议顺序 | 第一个检查点 |
|---|---|---|
| 只有 Python | [复算一条真实交接](#复算一条真实交接) → [拆分流量](#一次交接有两个方向) → [复算吞吐](#一条曲线的分母) | D 记 66，P 实际只给了 13 |
| 可以运行 CPU 测试 | [重放路由故障](#路由索引可信时才能派发) · [核实注意力选路](#核实注意力选路) | 路由估 128 时该降级还是拒绝？单步只算一个位置算不算 decode？ |
| 一张 910B2 | [校准 APC](#从请求到物理槽) → [换 CPU 回载](#本地命中后还要搬多少) → [抓时间线](#定位主机和设备等待) | 本地命中 384，外部再命中 128 / 128（100%），模型仍算最后一个位置 |
| 有两个副本或混合模型 | [跨副本](#跨副本读回) · [Hybrid KV](#混合状态的共同恢复点) · [失败注入](#读回失败如何收尾) · [P/D 切点](#交接切点与本地冷算) | 恢复点要同时有可读的页与位置正确的循环状态 |
| 正在迁版本或接 MOD | [版本差异](#上游与跨平台资料) · [vLLM-HUST](#vllm-hust-的复用与压缩) · [IntelliStream](#intellistream-的状态生命周期) | 记录服务拒绝、跳过、回退、零触发与真实执行。 |

## 复算一条真实交接

打开 [vLLM-HUST 的 share03 记录](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/db0089b6d961bf4285491101e7c3724a10d3da60/results/2026-12-31-ride-ampd/decisions.csv#L718)。第 3 轮，历史 438，加 13，共 451 个输入。D0 保留前一轮的页，路由器选 P1 算增量。D0 的调度记录中 `ext=66`。要解释它，先从两端各找一次 `step`。

用 Bash 和 Python 3 直接运行下方折叠里的代码。只依赖标准库，在 [pd-kv-transfer-opt 固定提交](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/db0089b6d961bf4285491101e7c3724a10d3da60/ride-ampd/README.md#L5-L18)的根目录读本地数据，在空目录运行则下载[两份公开压缩记录](https://github.com/vLLM-HUST/pd-kv-transfer-opt/tree/db0089b6d961bf4285491101e7c3724a10d3da60/results/2026-12-31-ride-ampd/raw/out/share03)（共约 1.9 MB）。该组用四张 910B2、Qwen2.5-14B、TP1、2P2D、Host TCP，详细条件见[整组实验](#一次交接有两个方向)。

<details>
<summary>复制运行 · 逐笔对齐发送、接收、装回和首字，无需安装 vLLM</summary>

```bash
python3 -B - <<'PY'
import gzip, json
from pathlib import Path
from urllib.request import urlopen

rev = "db0089b6d961bf4285491101e7c3724a10d3da60"
root = "results/2026-12-31-ride-ampd/raw/out/share03"
rid = "share03-1-3"
def read(name, key):
    path = f"{root}/{name}.jsonl.gz"
    url = f"https://raw.githubusercontent.com/vLLM-HUST/pd-kv-transfer-opt/{rev}/{path}"
    with (open(path, "rb") if Path(path).is_file() else urlopen(url, timeout=60)) as f:
        return [r for r in map(json.loads, gzip.GzipFile(fileobj=f)) if r[key] == rid]

r, = read("requests", "id")
events = read("events", "rid")
def one(kind, inst):
    e, = (x for x in events if x["event"] == kind and x["inst"] == inst)
    return e

p, d = one("step", "P1"), one("step", "D0")
for s in (p, d):
    assert s["apc"] + s["ext"] == s["start"] == s["n"] - s["take"]
    print(s["inst"], s["apc"], s["ext"], s["start"], s["take"])
tail = one("tail", "D0")
assert (tail["start"], tail["end"]) == (d["apc"], r["hist"] - 1)
bytes_per_token = 48 * 2 * 8 * 128 * 2
for src, dst, lo, hi in [("D0", "P1", 0, p["start"]), ("P1", "D0", p["start"], d["start"])]:
    send, recv, load = one("send", src), one("recv", dst), one("load", dst)
    assert (send["lo"], send["hi"]) == (recv["lo"], recv["hi"]) == (load["start"], load["end"])
    assert send["dst"] == dst and recv["src"] == src
    assert (lo, hi, hi - lo) == (load["start"], load["end"], load["copied"])
    assert send["size"] == recv["size"] == load["copied"] * bytes_per_token
    print(src, dst, send["size"], "load at +ms", round((load["ns"]-r["begin"])/1e6, 3))
assert d["ext"] == tail["end"] - tail["start"] + p["take"]
print("TTFT ms", (r["first"] - r["begin"]) / 1e6)
PY
```

</details>

| 依执行顺序核对 | 实际记录 | 源码里哪一步决定了它 |
|---|---|---|
| D0 → P1 | `[0,437)`，85,917,696 B | 上轮最后一个采样 ID 还没过模型。[D 保留的页](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/db0089b6d961bf4285491101e7c3724a10d3da60/ride-ampd/scheduler.py#L73-L87)只覆盖 437 个位置 |
| P1 首步 | `apc=0 ext=437 start=437 take=13` | [接历史、补尾](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/db0089b6d961bf4285491101e7c3724a10d3da60/ride-ampd/connector.py#L222-L230)，算上轮末位和 12 个新增位置 |
| P1 → D0 | `[437,450)`，2,555,904 B | [按区间导出](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/db0089b6d961bf4285491101e7c3724a10d3da60/ride-ampd/connector.py#L294-L310)。对照[双向发送明细](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/db0089b6d961bf4285491101e7c3724a10d3da60/results/2026-12-31-ride-ampd/share03-link.csv#L14-L15) |
| D0 首步 | `apc=384 ext=66 start=450 take=1` | [匹配](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/db0089b6d961bf4285491101e7c3724a10d3da60/ride-ampd/connector.py#L65-L75)的 66 个位置里，先[从持有的旧页复制](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/db0089b6d961bf4285491101e7c3724a10d3da60/ride-ampd/connector.py#L231-L243) `[384,437)` 的 53 个，再装入 13 个。D 算位置 450，首次收到输出时已过 940.662071 ms |

**看时间线。** 相对同机客户端发起时刻，P1 与 D0 的 `load` 记录分别出现在 +776.737 和 +889.823 ms。两者都是时间点，不能相加。这里的 [`move`](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/db0089b6d961bf4285491101e7c3724a10d3da60/ride-ampd/connector.py#L196-L220) 在当前流同步后才返回。`step` 是主机记录，设备前向耗时看[另行采集的事件对](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/db0089b6d961bf4285491101e7c3724a10d3da60/ride-ampd/connector.py#L244-L253)。

**验错。** 该模型每位置 `48 层 × 2 × 8 个 KV 头 × 128 维 × 2 B = 196,608 B`。若用 `66 × 196608` 估计 P → D 的字节数，会多算 10,420,224 B。检查 `tail` 与 `load` 两类事件即可发现。D 在[更新本次输出时解开旧页引用](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/db0089b6d961bf4285491101e7c3724a10d3da60/ride-ampd/scheduler.py#L56-L71)。本条 `tail.checked=false`、`load.checked=null`，只能验区间与字节。要查逐字节比对，换用 [`probe04` 的校验路径](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/db0089b6d961bf4285491101e7c3724a10d3da60/ride-ampd/connector.py#L255-L278)。

<a name="固定版本源码"></a>

## 逐请求验证

### 固定平台实验

[固定实验平台](../README.md#固定实验平台) · vLLM `v0.32.0` + vLLM-Ascend `v0.32.0rc1`

以 [Core `5df63a7`](https://github.com/vllm-project/vllm/tree/5df63a7203cdb9328d824a27b682e77c7b9928be) 和 [Ascend `24487f4`](https://github.com/vllm-project/vllm-ascend/tree/24487f4f48ee99cf45d86d1c504e645549b8c1ef) 为准。插件是候选版。[匹配环境](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/community/versioning_policy.md#L20-L26)与[Core 的 Python 要求](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/pyproject.toml#L23-L35)的交集为 Python 3.11 或 3.12。配套 CANN 9.2.1、PyTorch 2.10.0、torch_npu 2.10.0.post7、Triton Ascend 3.6.0.post2，对应的 Mooncake 版本为 0.3.14.rc1。先记录实际镜像、驱动、包版本和路径、两仓补丁、卡型、可见卡与拓扑、权重与 tokenizer 修订。下面的服务示例假定环境已就绪，模型已准备好，独占一张 A2，使用 Bash。每次重启先停上一组，保留原始日志，端口按需替换。

**先跑最小对照。** 以下固定实验用 Qwen3-0.6B、TP1、BF16、eager。先只开 APC，再仅加本机 CPU 卸载。两组都串行、无抢占、冷暖分开。从[四次请求](#从请求到物理槽)开始，再查[复制完成到重新上批的等待](#定位主机和设备等待)。

#### 从请求到物理槽

若只校准离线 APC，可用[单卡脚本](../README.md#先在一张卡上校准前缀命中)。需要看连接器时，先在同一个服务端 shell 建立下列参数，保留统计，不加投机和连接器。用 `vllm serve --help=all` 核实[响应明细开关](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/launchers/cli_args.py#L148-L151)。核对 [runner 判定](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/mrv2_utils.py#L68-L132)与启动日志。普通文本默认应见 `using Model Runner V2 by default`。若环境设置了 `VLLM_USE_V2_MODEL_RUNNER`，以覆盖后的日志为准。走 V1 时应换对应的 worker 插桩。

```bash
export PYTHONHASHSEED=0
MODEL=Qwen/Qwen3-0.6B  # 也可指向固定修订的本地权重
base=( "$MODEL" --host 127.0.0.1 --served-model-name kv-lab
       --tensor-parallel-size 1 --dtype bfloat16 --enforce-eager
       --gpu-memory-utilization 0.5 --max-model-len 2048
       --enable-prefix-caching --enable-prompt-tokens-details --enable-per-request-metrics )
vllm serve "${base[@]}" --port 8000
```

**客户端探针。** [只发一组 ID](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/openai/completion/protocol.py#L50-L60)，禁止自动加特殊 token。单条、`n=1`，[返回输入和生成 ID](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/openai/completion/serving.py#L580-L616)。把下面代码保存为 `kv_probe.py`，用普通 Python 运行，保留断言。

<details>
<summary>展开复制 kv_probe.py · 标准库、非流式校准、流式首字和错误检查</summary>

```python
import argparse, json, time
from urllib.request import Request, urlopen

ap = argparse.ArgumentParser()
ap.add_argument("salt")
ap.add_argument("length", type=int)
ap.add_argument("--port", type=int, default=8000)
ap.add_argument("--no-load", action="store_true")
ap.add_argument("--stream", action="store_true")
ap.add_argument("--out", type=int, default=1)
ap.add_argument("--expect-cached", type=int)
ap.add_argument("--edit129", action="store_true")
a = ap.parse_args()
ids = [42] * a.length
if a.edit129:
    assert len(ids) >= 129
    ids[128] = 43
body = dict(model="kv-lab", prompt=ids, add_special_tokens=False, n=1,
            temperature=0, max_tokens=a.out, return_token_ids=True, cache_salt=a.salt)
if a.no_load:
    body["kv_transfer_params"] = {"max_load_tokens": 0}
if a.stream:
    body.update(stream=True, stream_options={"include_usage": True})
url = f"http://127.0.0.1:{a.port}/v1/completions"
req = Request(url, json.dumps(body).encode(), {"Content-Type": "application/json"})

def chunks(response):
    if not a.stream:
        yield json.load(response), None
        return
    for line in response:
        if line.startswith(b"data:"):
            received = time.perf_counter()
            data = line[5:].strip()
            if data == b"[DONE]":
                return
            yield json.loads(data), received
    raise RuntimeError("stream ended without [DONE]")

rid = usage = metrics = prompt = finish = first = None
out = []
t0 = time.perf_counter()
with urlopen(req, timeout=120) as response:
    for d, received in chunks(response):
        if "error" in d:
            raise RuntimeError(d["error"])
        rid = rid or d["id"]
        assert rid and rid == d["id"]
        usage = d.get("usage") or usage
        metrics = d.get("metrics") or metrics
        for c in d["choices"]:
            assert c["index"] == 0
            prompt = c.get("prompt_token_ids") or prompt
            delta = c.get("token_ids") or []
            if delta and not out:
                first = received
            out.extend(delta)
            finish = c.get("finish_reason") or finish
wall = time.perf_counter() - t0
cached = ((usage or {}).get("prompt_tokens_details") or {}).get("cached_tokens")
print(json.dumps(dict(id=rid, length=a.length, cached=cached, output=out,
    finish=finish, metrics=metrics, wall_s=wall,
    client_ttft_ms=None if first is None else (first-t0)*1000)), flush=True)
assert prompt == ids and usage and usage["prompt_tokens"] == len(ids)
assert finish in ("stop", "length") and 0 < len(out) == usage["completion_tokens"] <= a.out
if a.expect_cached is not None:
    assert cached == a.expect_cached, (cached, a.expect_cached)
```

</details>

另开客户端 shell，确认 `curl -fsS http://127.0.0.1:8000/v1/models` 已就绪。新服务只用独立盐预热，例如 `python3 kv_probe.py warm 513`。在没有其他业务、没有驱逐的实例上执行下列序列。换一轮用新盐，生产请求不要复用示例盐。

```bash
kv_metrics() {
  curl -fsS "http://127.0.0.1:${1:-8000}/metrics" |
    grep -E '^vllm:((external_)?prefix_cache_(hits|queries)|prompt_tokens_(cached_)?by_source|kv_cache_usage_perc|num_preemptions|num_requests_kv_fetch_by_stage|kv_offload_(load|store|lookup|allocation))'
}
kv_metrics
python3 kv_probe.py a 512 --expect-cached 0
python3 kv_probe.py a 512 --expect-cached 384
python3 kv_probe.py a 513 --expect-cached 512
python3 kv_probe.py b 513 --expect-cached 0
kv_metrics
```

**本地预期。** 冷启动后四次 `cached_tokens` 应为 **0、384、512、0**，第 1、2 次互比，第 3、4 次互比生成 ID。返回缺字段先查开关。对比[同一模型、同一引擎的计数增量](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/metrics/loggers.py#L661-L703)，等统计发布后再读，确认 `num_preemptions` 未增。按 token 计，这四次本地合计应为 896 / 2,050。想排除 APC 时另起一组，仅把 `--enable-prefix-caching` 换成 `--no-enable-prefix-caching`，此时将预期命中改为 0，也要核对实际块长、runner 和后端。未启用计数时分母为零，不能报命中率。

**测首字。** 保持暖态，执行 `python3 kv_probe.py a 512 --stream --expect-cached 384`。`client_ttft_ms` 从发起请求计到第一条带[生成 ID](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/openai/completion/serving.py#L409-L421)的数据行，空分片不计。终止时查 [末次 usage 分片](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/openai/completion/serving.py#L458-L488) 和 `[DONE]`，超时、中途断开或缺计数单列。非流式的 `wall_s` 含整次往返。服务端 [queue_time_ms 和 time_to_first_token_ms](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/generate/base/serving.py#L60-L82) 分别从入队到首次调度、首次调度到首批输出。

**关联请求。** 响应 `id` 形如 `cmpl-…`，单提示在[送入引擎前](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/openai/completion/serving.py#L139-L182)追加 `-0`。[引擎默认再加 8 个随机字符](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/input_processor.py#L353-L371)。先按前缀找到内部 ID，再用完整 ID 关联调度、搬运与完成事件。`metrics` 的逐请求计时只在[单提示且 n=1](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/openai/completion/serving.py#L618-L650)时有明确归属。

<details>
<summary>按请求 ID 下断点 · 改第 129 个 ID、换页表和切换算子</summary>

| 在哪里设断点或记录 trace | 只改一个条件 | 如何判断 |
|---|---|---|
| [渲染器传盐](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/renderers/online_renderer.py#L731-L750) → [Request 追加块哈希](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/request.py#L225-L230) → [首块混入盐](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/kv_cache_utils.py#L641-L663)与[父哈希链](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/kv_cache_utils.py#L695-L725) → [按组取页](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/block_pool.py#L198-L225) | 输入仍是 513 个 ID，只改盐。接着跑 `python3 kv_probe.py a 513 --edit129 --expect-cached 128`，将第 129 个 ID 由 42 换成 43。 | 空白对照组仅用原串预热，换盐应为 0。改第 2 页首 ID 后只保留第 1 页的 128 个命中，后续相同内容也受前缀链影响。 |
| [拿页时驱逐旧哈希](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/block_pool.py#L666-L700)、[touch / free / evict](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/block_pool.py#L751-L820) | 先让两请求持有相同页，逐个释放。另用小池施压，记录每个物理页的哈希、引用数和空闲队列位置。 | 最后一个引用归零后，带哈希的页仍可命中。移除哈希也不会释放仍被持有的页。非空、单引用且无哈希才符合这里的可写检查。 |
| [V2 块表](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/block_table.py#L107-L166) → [物理槽](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/triton/v2/block_table/compute_slot_mappings.py#L73-L113) → [写入 K/V](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/attention_v1.py#L1185-L1244) | 限 TP1、无上下文并行、普通注意力，核实 kernel 块长也为 128。取位置 127、128 和 129，换一组非连续物理页再比对。 | 逻辑页表若为 `[7,2]`，零起始位置的槽依次为 `1023,256,257`。排除填充和[不用 token 槽的循环组](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ops/triton/v2/block_table/compute_slot_mappings.py#L41-L55)。检查写入位置、读表及续写，不能直接拿逻辑页号当物理地址。 |
| [Ascend 注意力分派](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/attention_v1.py#L1286-L1308)与 [using_paged_attention](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/utils.py#L288-L307) | 先将输出上限增到 16，确认实际进入纯 decode。固定形状与 `FULL_DECODE_ONLY`，仅改变 `pa_shape_list` 是否含实际形状。 | 普通头维、无投机、无滑窗，还要满足设备能力和形状。eager 基线仍可分页存储，但这里应走 fused infer attention。核实 [_npu_paged_attention 调用](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/attention_v1.py#L1140-L1158)及 trace，512 维大头另有特判。 |

没有设备时，也可在**装好 Core 测试依赖**的对应源码根目录用 [盐隔离](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/tests/v1/core/test_prefix_caching.py#L3320-L3356)与[小池驱逐](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/tests/v1/core/test_prefix_caching.py#L2880-L2910)核对页表。以下上游测试命令是复现起点，需检查实际收集、失败和跳过数。

```bash
python3 -m pytest -q -rs tests/v1/core/test_prefix_caching.py -k 'test_cache_key_salting or test_evict or test_computed_blocks_not_evicted'
```

</details>

#### 核实注意力选路

**CPU 复核。** 在固定版 Ascend 的 [`build_attn_state`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/attn_utils.py#L687-L717) 中，给普通生成请求传入总长和本次调度量。512/512 判为 `PrefillNoCache`。512/128 开关分块分别为 `ChunkedPrefill` 和 `PrefillCacheHit`。512/1 判为 `DecodeOnly`，与 512/128 混批并开启分块时改为 `ChunkedPrefill`。

<details>
<summary>复算五个分支 · 只取固定提交中的枚举和函数，需要 NumPy</summary>

在包含指定提交的 vllm-ascend 仓库根目录执行。截取[枚举](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/attention_v1.py#L157-L162)和函数原文，构造最小配置。Python 3.12.16、NumPy 2.3.5 复核。行号只对该提交有效。

```bash
rev=24487f4f48ee99cf45d86d1c504e645549b8c1ef
{
  cat <<'PY'
from __future__ import annotations
from enum import Enum
from types import SimpleNamespace as NS
import numpy as np
PY
  git show "$rev:vllm_ascend/attention/attention_v1.py" | sed -n '157,162p'
  git show "$rev:vllm_ascend/worker/v2/attn_utils.py" | sed -n '687,717p'
  cat <<'PY'
for lengths, query, chunk in [([512], [512], True), ([512], [128], True),
                              ([512], [128], False), ([512], [1], True),
                              ([512, 512], [1, 128], True)]:
    cfg = NS(model_config=NS(runner_type="generate"),
             scheduler_config=NS(enable_chunked_prefill=chunk))
    q = np.array(query)
    print(query, chunk, build_attn_state(cfg, np.array(lengths), len(q), q, q).name)
PY
} | python3 -B -
```

</details>

上机另查[实际入批的各行长度](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/v2/model_runner.py#L924-L949)、写槽和[传给 FIA 的 K/V 视图与页表](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/attention_v1.py#L891-L911)。对照[写入范围和选核条件](industry.md#从已算长度到注意力状态)。普通头维的 eager 基线即使出现 `DecodeOnly`，也不满足 `FULL_DECODE_ONLY`。CPU 检查没有执行 scatter 或 attention。

#### 本地命中后还要搬多少

<details>
<summary>边界条件 · 为什么 APC 只命中 384，64 / 65 个 ID 测不出差别</summary>

**外部命中 100% 就能跳过整个 prefill 吗？** 在 910B2 上用 Qwen3-0.6B，单个全注意力组、TP1，无投机、无抢占。开启 APC 后插件会[把块长设为 128](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/utils.py#L1453-L1473)，此时[单组匹配粒度](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/kv_cache_utils.py#L824-L846)也为 128，显式设 `prefix_match_unit=16` 会报错。串行重放相同的 512 个输入 ID，本地为取得 logits [最多查到 511](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/kv_cache_manager.py#L249-L304)，[按整页取 384](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/single_type_kv_cache_manager.py#L779-L790)。若四页仍在，追加一个 ID 再查即可命中 512 个。64 和 65 个 ID 都不够一页。

</details>

在服务端原 shell 停掉纯 APC 服务，保留 `base`，加 1 GiB CPU 层。一次只改一个变量，第二次启动只把 `blocks_per_chunk` 从 1 改成 2。这里的 chunk 是连接器的搬运粒度。

```bash
offload='{"kv_connector":"OffloadingConnector","kv_role":"kv_both",
  "kv_connector_extra_config":{"spec_name":"CPUOffloadingSpec",
  "cpu_bytes_to_use":1073741824,"blocks_per_chunk":1}}'
vllm serve "${base[@]}" --port 8000 --kv-transfer-config "$offload"
```

1. **先写。** 客户端用新盐 `python3 kv_probe.py c 512`，记录 ID，等[所有写任务回报完成](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/distributed/kv_transfer/kv_connector/v1/offloading/scheduler.py#L1952-L1973)，核实 `complete_store` 覆盖四页。若只排队，查[下一步才提交的 store](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/distributed/kv_transfer/kv_connector/v1/offloading/worker.py#L246-L271)，可用独立盐短请求推进。固定睡眠不能证明写完。
2. **再读。** 本地仍热，采集 `kv_metrics` 前后快照，执行 `python3 kv_probe.py c 512 --stream --expect-cached 512`。同粒度再试 `python3 kv_probe.py c 512 --stream --no-load --expect-cached 384`。第三组按上面说明换成两页、重启并重做写入，省略 `--no-load`，预期 384。
3. **验对照。** 三组本地均应命中 384。比对生成 ID 和结束原因。[查找返回值](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/distributed/kv_transfer/kv_connector/v1/offloading/scheduler.py#L1039-L1097)为 `None` 时要再查，0 表示本次外部没有新增量。用 `request_id → job_id → rank` 关联[worker](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/distributed/kv_transfer/kv_connector/v1/offloading/worker.py#L253-L308)，验证 H2D 实际发生的组。

用 `OffloadingConnector` 分组预热，每次最多生成 1 个 token。确认四页均已写回，保留本地缓存，再重放 512 个 ID。下表按源码推导，假设分配与读回成功，未在 910B2 实测。[外部查询分母](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L1039-L1048)只算本地没覆盖的 128 个 token。

| 每个卸载 chunk | 外部读限制 | 外部命中 / 查询 token | 仍要前向计算的提示 token |
|---|---|---|---|
| 1 页 | 不限 | 128 / 128 | 1，恢复后仍须得到最后位置的 logits |
| 1 页 | `max_load_tokens=0` | 0 / 128 | 128，保留本地命中，禁止外部读 |
| 2 页 | 不限 | 0 / 128 | 128，剩余长度[不足一个完整 chunk](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/distributed/kv_transfer/kv_connector/v1/offloading/scheduler.py#L814-L824)，即使外部有数据也不会查后端 |

**怎么读计数器**　第一行在[首次调度](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L1074-L1081)按 [512 − 384 − 128](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/metrics/stats.py#L327-L346) 记下 0 个本地计算 token。[分配](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/kv_cache_manager.py#L598-L618)可推迟发布，进入[等待接收](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L1320-L1341)时 `request.num_computed_tokens` 已是 512。[异步接收完成](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L3154-L3173)才退回 511。把命中、接收完成、重新上批、首字分别打点，不能用计数器推断设备没算，也不能把排队时间计作 DMA。

[输出处理器](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/engine/output_processor.py#L733-L743)读取的仍是 prefill 统计，三行在此例中的 API 总命中应为 512、384、384。P/D 模式可能优先回报 P 端命中。

**测试时怎样追日志。** 仅使用隔离环境。服务启动命令前加 [`VLLM_LOGGING_LEVEL=DEBUG`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/envs.py#L850-L853)。以下是固定源码中的预期片段，`…` 代表会随请求变化的部分。正式计时关掉调试和采集。

| 搜索片段 | 此时能确认什么 |
|---|---|
| [`offloading … chunks upto … tokens (job …)`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/distributed/kv_transfer/kv_connector/v1/offloading/scheduler.py#L1825-L1835) | 提交计划已有作业号。等所有 worker 回报才算写完 |
| [`hit 128 offloaded tokens after 384 GPU hit tokens`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/distributed/kv_transfer/kv_connector/v1/offloading/scheduler.py#L945-L952) | 查找命中。Core 日志在 NPU 上也写 GPU。只看这一行无法确认已分配或完成 |
| [`Finished recving KV transfer for request …`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L3222-L3231) | 调度器收到结束信号。再查失败集合、请求是否仍活跃，以及从 511 续算的那一步 |
| [`max_load_tokens set to 0`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/distributed/kv_transfer/kv_connector/v1/offloading/scheduler.py#L390-L400) | 限读参数已解析。预期没有该请求的读任务，写任务仍可能出现 |

<details>
<summary>配置与监控 · 限读、分块、按来源的 token 和传输字节</summary>

**对照开关**　请求级 [`kv_transfer_params.max_load_tokens`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/docs/features/kv_offloading_usage.md#L25-L47) 是实验项。在 `/v1/completions` 的[请求体](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/openai/completion/protocol.py#L379-L384)中省略该字段，或加入字段 `"kv_transfer_params":{"max_load_tokens":0}`。设 0 [仍可写回](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/tests/v1/kv_connector/unit/offloading_connector/test_scheduler.py#L3279-L3316)，本地 APC 仍可命中。参照[单卡配置](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/tests/e2e/pull_request/one_card/test_cpu_offloading.py#L153-L175)，将 `kv_connector_extra_config` 里的 `block_size` 换成 `blocks_per_chunk`，两键[不能并存](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/distributed/kv_transfer/kv_connector/v1/offloading/config.py#L98-L135)。按[卸载配置](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/user_guide/feature_guide/kv_cache_cpu_offload.md#L83-L102)核对 `blocks_per_chunk` 为 1 或 2，分开测 [pinned CPU 与共享 mmap](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/user_guide/feature_guide/kv_cache_cpu_offload.md#L133-L139) 的带宽。

把 [prompt_tokens_by_source](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/metrics/stats.py#L440-L468) 的 `local_cache_hit`、`external_kv_transfer`、`local_compute` 与[各层准入计数](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/metrics/loggers.py#L757-L795)对照。它们表示 token 归属。另取[传输计数](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/distributed/kv_transfer/kv_connector/v1/offloading/metrics.py#L22-L84) `kv_offload_load_bytes`、`kv_offload_store_bytes`、`*_time` 和 `*_size` 直方图的窗口差量。前两项单位是字节，时间按秒累计。监控导出名可能带 `_total`，按实际标签读取。无外部 job 且只有本地计数增长时，不应报告 H2D 收益。

</details>

#### 定位主机和设备等待

**910B2 上，传输时间从哪里算起？** [910B2 属于 A2](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/device/hardware.py#L25-L33)。以下为源码推导。[插件注册](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/__init__.py#L57-L72)保留上游调度器，把两种 spec 交给 [NPU worker](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/kv_pool/kv_offload/native/npu.py#L41-L97)。[注册缓存](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/kv_pool/kv_offload/native/offloading_connector.py#L167-L184)时，拆开的 attention K/V 或列表形式的 Mamba 状态需适配布局，其余走父类。一次命中按以下顺序核对。

1. **提交。** [按组生成地址](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/kv_pool/kv_offload/native/cpu_npu.py#L145-L194)，每个数据分量累加 `group_size × page_size_bytes`。同样读回一页（128 个 token），每页字节数和分量数仍会影响传输量与复制条数。[编译时](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/CMakeLists.txt#L133-L161)默认探测 CANN 头文件，也可显式覆盖。[swap_blocks_batch](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/csrc/torch_binding.cpp#L254-L330) 有批量接口时将 H2D / D2H 交给 `aclrtMemcpyBatchAsync`，否则逐条发 `aclrtMemcpyAsync`。批量调用失败直接报错，不会重试逐条复制。
2. **完成。** [D2H 先等模型流](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/kv_pool/kv_offload/native/cpu_npu.py#L200-L244)，H2D 和 D2H 都要等各自方向的上一笔完成，再记开始事件。队首结束事件就绪后，按 job 返回复制字节数与事件间耗时（秒）。[worker 按 load / store 分账](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/distributed/kv_transfer/kv_connector/v1/offloading/worker.py#L283-L308)。保持总字节不变，改变复制条数，另记提交到完成的墙钟与消费流实际等待。仅看事件间隔会漏掉开始前的等待。

**为什么服务端首字更快，客户端反而更慢？** 固定版首次异步读把请求留在等待队列，[本轮直接跳过 `SCHEDULED`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L1320-L1352)。[首次调度时间](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/metrics/stats.py#L568-L575)用[真正上批那一轮的时间戳](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L629-L632)。因而异步读和读完再排队会体现在 `queue_time_ms`。同步读随本轮执行，可能落入 `time_to_first_token_ms`。假设两项从 2 + 8 ms 变为 11 + 3 ms，后一项省了 5 ms，入队到首个输出却多了 4 ms。客户端另含前处理和网络，仍要实测。

看热点时，在消费端的 `kv_metrics` 找 [`vllm:num_requests_kv_fetch_by_stage`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/metrics/loggers.py#L569-L591)。`waiting_to_start` 堆积时查准入，`in_progress` 查提交、复制和完成回报，[`completed_waiting`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L3221-L3229) 堆积时查[重入批次](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L1362-L1370)。[周期日志](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/metrics/loggers.py#L303-L308)里也有 `KV fetch:`。这是各阶段的当前请求数，短请求可能整段落在两次采样之间。单请求仍看上面的事件。

**如何判定负收益。** 同一页长、复用机会和实际输出预算下，交错重跑允许加载与 `--no-load`。每对算 `Δ = 允许加载的 client_ttft_ms − 禁止加载的 client_ttft_ms`。若第一组确实多读一页、少算 127 个位置，Δ 仍为正，这一对的首字就变慢了。记录各对差值和失败率。未加载、抢占、输出分叉另标，不能只保留成功且加速的请求。

<details>
<summary>单卡用例与短时间线 · 先看复制流，再追完成到重新上批</summary>

3. **校验。** [单卡测试](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/tests/e2e/pull_request/one_card/test_cpu_offloading.py#L115-L161)用 128-token chunk，输入长度模 128 余 1。看到 CPU 写入事件后清本地前缀，重放并比对贪心输出 ID。输出相同也可能来自重算，还要核对 H2D job。另一个[耗时对照](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/tests/e2e/pull_request/one_card/test_cpu_offloading.py#L63-L112)比较 10 轮 `generate` 墙钟（每轮输入 10,001 个 token，最多生成 1 个），[仅 CPU 单层要求至少 8 轮快于冷算](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/tests/e2e/pull_request/one_card/test_cpu_offloading.py#L199-L205)。多层共享 mmap 没有这项速度断言。

在 Ascend 仓运行 `python3 -m pytest -q -rs tests/e2e/pull_request/one_card/test_cpu_offloading.py`。该用例另启 [ZMQ 事件订阅](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/tests/e2e/pull_request/one_card/test_cpu_offloading.py#L33-L57)，检查 `BlockStored.medium == "CPU"`。上面的 HTTP 命令没有订阅事件，需要插桩确认完整写回。若切多层，先让工作集超过 CPU 层，核实[实际文件读、直读探测和缓冲 I/O 回退](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/user_guide/feature_guide/kv_cache_cpu_offload.md#L60-L101)，仅加文件层不能保证请求访问磁盘。

按[Ascend 服务采集指南](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/developer_guide/performance_and_debug/service_profiling_guide.md#L34-L61)在隔离实例获取一次请求附近的 CPU/NPU 时间线。只有带配置启动才有[这两个端点](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/entrypoints/serve/profile/api_router.py#L33-L64)。窗口参数写在启动配置里，[固定 worker](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/worker/worker.py#L1360-L1388)不接受请求级迭代参数覆盖，见[执行器检查](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/executor/abstract.py#L285-L308)。

```bash
# 服务端另起有采集能力的一组，目录改成空的本地路径
vllm serve "${base[@]}" --port 8000 --kv-transfer-config "$offload" \
  --profiler-config '{"profiler":"torch","torch_profiler_dir":"./kv-trace","torch_profiler_with_stack":false}'
# 客户端先用独立盐预热，确认目标盐 c 的四页已写完，再采集
curl -fsS -X POST http://127.0.0.1:8000/start_profile
python3 kv_probe.py c 512
curl -fsS -X POST http://127.0.0.1:8000/stop_profile
```

**如何找热点。** 同一组先跑无采集窗口，再以相同负载取短 trace。用构建日志的 `CANN_MEMCPY_BATCH_ASYNC`、实际加载的扩展及运行时 API 名核对批量分支。若 H2D 事件很短但提交到结束很长，先查前序任务和流依赖。若设备已完成而首字仍慢，按请求查 worker 轮询、调度等待和[重新分配的前向量](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L1109-L1136)。统计从实际进入模型的 query 位置取值，去掉图填充、区分首次 prefill、历史重放与 decode。不要把重叠的各 rank 或各流时间直接相加。

</details>

#### 跨副本读回

**另一实例能直接用吗？** 另按 [A2 缓存池配置](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/user_guide/feature_guide/kv_cache_pool_ascend_store.md#L23-L40)让两个副本接同一 Mooncake 后端，均用 [`AscendStoreConnector`、`kv_both`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/user_guide/feature_guide/kv_cache_pool_ascend_store.md#L450-L470)。固定模型、布局、[块哈希种子](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/kv_cache_utils.py#L125-L172)和盐。A 写入 512 个 ID 后，让本地冷的 B 追加一个 ID 再读。用未出现过的新盐对照，核实本地和共享池均未命中。分别看[外部命中和扣除本地后的加载量](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_scheduler.py#L354-L404)。例如同样命中 512 个 token，B 本地已命中 384 个时只需再加载 128 个。A2 不套用 A3 的存储与 P/D 流量分离配置。本机 CPU 回载和 [P/D 点对点交接](../distributed-serving/platform.md#固定平台实验)都不能证明跨请求共享。

<details>
<summary>两个副本的最小配置、按盐预热顺序和后端返回码</summary>

1. **配置。** 按[固定指南的配置和 master 示例](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/user_guide/feature_guide/kv_cache_pool_ascend_store.md#L99-L167)在隔离环境只起一个 `mooncake_master`。两端的 `mooncake.json` 对准同一 master、租户与命名空间，`protocol=ascend`，先关 SSD。先按[制品与 ABI 核对步骤](../distributed-serving/platform.md#在-a2-上启动一次交接)在两端分别运行 `python -m pip show mooncake-transfer-engine mooncake-transfer-engine-npu`，核对模块路径、wheel 标签与 libc。[固定指南](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/user_guide/feature_guide/kv_cache_pool_ascend_store.md#L36-L40)另要求非默认租户至少 0.3.12、逐层至少 0.3.14。两进程都定义前述 `base`、相同 `PYTHONHASHSEED`，同机分配互不重叠的卡与独立 HTTP 端口。跨机要分别从各自回环地址发探针。
2. **启动。** 不与原生 CPU offload 叠加。默认验证整组同步读，后续单独把 `load_async` 置为 `true`。只有异步且非逐层时，调度器才[返回异步加载标记](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_scheduler.py#L405-L430)。例子沿用小模型作连通性探针，若初始化或布局校验失败，保留出错项并回到该版已验证的模型配置。

```bash
export MOONCAKE_CONFIG_PATH=/absolute/path/to/mooncake.json
# 两个终端各定义一次。卡号按实际空闲设备调整，第三个参数是本机查找标识。
start_pool() {
  local card=$1 http=$2 lookup=$3 store
  store=$(printf '{"kv_connector":"AscendStoreConnector","kv_role":"kv_both","kv_connector_extra_config":{"backend":"mooncake","lookup_rpc_port":"%s","load_async":false}}' "$lookup")
  ASCEND_RT_VISIBLE_DEVICES="$card" vllm serve "${base[@]}" --port "$http" --kv-transfer-config "$store"
}
# A 终端运行 start_pool 0 8000 0
# B 终端运行 start_pool 1 8001 1
```

**预热前先看两个 IPC 地址。** 独立 TP1 服务的 DP 索引都为 0。[客户端按目录、标识和 DP 索引拼路径](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/lookup_key.py#L24-L54)，[工作进程在同一路径绑定](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/lookup_key.py#L114-L126)。同目录沿用 0 会争用同一 socket，HTTP 端口不同也可能绑定失败或错查。按[固定指南](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/user_guide/feature_guide/kv_cache_pool_ascend_store.md#L1556)给 A 用 0、B 用 1，或为两个服务分别设独立且可写的 `VLLM_RPC_BASE_PATH`。在各自环境查启动日志，用 `ss -xlpn | grep lookup_rpc_port_` 核对监听进程。若基目录为 `/tmp`，应分别看到 `/tmp/lookup_rpc_port_0_dp_rank0`、`/tmp/lookup_rpc_port_1_dp_rank0`。确认归属再预热，master、租户、命名空间、模型、哈希种子和实验盐仍须对齐。

3. **请求。** 在 A 运行 `python3 kv_probe.py pool-a 512`，等待[逐 key 写成功](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/backend/mooncake_backend.py#L693-L724)。在本地冷的 B 执行 `python3 kv_probe.py pool-a 513 --port 8001`，另用 `pool-b` 新盐重复 513。要构造 B 本地 384 的对照，先在空池用全新盐给 B 发送 384，再让 A 补到 512，最后 B 读 513。每次确认实际驻留和写回。
4. **判读。** 在 [scheduler](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_scheduler.py#L354-L430) 核对 `kvpool hit tokens` 和 `need to load`，再查[分配后的 LoadSpec](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_scheduler.py#L454-L499)、[worker 的 can_load、分组和异步队列](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L913-L957)、[后端逐项返回码](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/backend/mooncake_backend.py#L736-L770)及首个消费层。非逐层时，本地冷、热两组的新增量应为 512、128。若只发 512，整段命中还会减 1，worker 可能按完整物理粒度读回。逐层路径即使新增量为零也可能加载，须直接量字节。

</details>

**核对最后一页。** 保持 B 本地 384、池有 512，先用独立实验盐发 512，再用另一组同样准备好的盐发 513。同步非逐层、同 TP、粒度 128，预期 [`kvpool hit tokens / need to load`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_scheduler.py#L386-L404) 分别为 `511 / 127`、`512 / 128`。两次 [`get_token_len`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L929-L946) 都应为 512。若日志有 `backend get returned` 仍要查 [`m_store.get` 的返回值和失败分支](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L1049-L1097)。固定版 Mooncake 同步路径在登记坏页后也可能打印这行。

#### 混合状态的共同恢复点

**外部读了 32 个 token，为什么只少算 16 个？** 另看 vLLM 核心的混合模型分支。设无投机、无滑窗重放，调度块长 32，满足 [Mamba align 与细粒度匹配条件](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/kv_cache_utils.py#L750-L789)，[实际匹配粒度](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/kv_cache_coordinator.py#L680-L706)为 16。请求 97 token，attention 连续命中 96，[循环状态回查](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/single_type_kv_cache_manager.py#L1484-L1504)最晚只找到 80。普通本地查询取[各组共同恢复点](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/kv_cache_coordinator.py#L896-L931) 80，[shared_prefix_boundary](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/kv_cache_manager.py#L312-L321) 为 96，供调度器决定后续在哪留检查点。若接入支持该粒度的外部源，[从整块边界 64 询问](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L969-L1027)，返回 16 时保留本地 80，返回 32 时才丢弃本地尾段、按 64 + 32 恢复。此时外部计 32 个 token，实际多跳过的只有 16 个。若另一种连接器[允许先按较长的 attention 命中询问](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L558-L568)，又没拿到外部补充，仍须[回到共同边界](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L1029-L1048)。

**在两处断点核对 16 和 96。** 同一例子中，[混合协调器](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/kv_cache_coordinator.py#L922-L931)的第三个数是缺口 `96 − 80 = 16`。[`KVCacheManager`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/kv_cache_manager.py#L312-L321) 仅在缺口非零时加回共同长度，得到分叉位置 96。没有外部补充时仍从 80 开始。

<details>
<summary>两条 Core 断言 · 区分共享分叉提示和物理检查点</summary>

先把两件事拆成可执行的 Core 测试，表中的 128-token A2 单组口径不适用于这些夹具。

```bash
python3 -m pytest -q -rs \
  tests/v1/core/test_prefix_caching.py::test_hybrid_cache_mamba_align_shared_prefix_detection \
  tests/v1/core/test_mamba_align_chunk_split.py::test_partial_checkpoint_resume_stops_at_mamba_block_boundary
```

- [第一个用例](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/tests/v1/core/test_prefix_caching.py#L2579-L2650)用 16-token 块。共享三块再加 7 个 token 时可恢复 48。仅改第三块最后一个 ID，前两块仍共享，循环状态缺中间检查点，实际恢复 0，`shared_prefix_boundary=32`。这是下一次切分位置。

- [第二个用例](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/tests/v1/core/test_mamba_align_chunk_split.py#L183-L213)从 1,984 处续算长度为 3,602 的请求。固定内部检查点列会与初态列别名冲突，即使开启检查点也先停在下一个物理块边界。[块长 1,600](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/tests/v1/core/test_mamba_align_chunk_split.py#L34-L38)，本步算 `3,200 − 1,984 = 1,216` 个位置，剩 402 个。移到真实模型时逐组记 attention 可见长度、循环状态对应位置、卷积历史、物理槽和最终前向起点。比较同一切分下的冷算与恢复，再比较整段冷算，防止把切分产生的数值差异归咎于传输。

</details>

#### 读回失败如何收尾

**读回失败后能否重算？** 先确认连接器如何上报失败。[原生 offload worker](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/distributed/kv_transfer/kv_connector/v1/offloading/worker.py#L283-L289)要求 job 成功。对能上报 `failed_recving` 的连接器，[kv_load_failure_policy](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/config/kv_transfer.py#L88-L91) 默认 `fail`，调度器[结束出错请求](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L2306-L2325)。改为 `recompute` 时，[等待接收的请求先清零进度](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L3341-L3374)，[接收收尾时释放分配](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L3132-L3153)，重试仍可能本地命中。多组只上报 `invalid_block_ids` 会因页号归属不明而报错。分别统计出错请求、重试次数与实际补算 token。

用 `python3 -m pytest -q -rs tests/v1/kv_connector/unit/test_kv_load_failure_recovery.py` 在 Core 测试夹具注入失败。[同一次接收同时标完成和失败](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/tests/v1/kv_connector/unit/test_kv_load_failure_recovery.py#L38-L70)，`fail` 检查 `FINISHED_ERROR`、请求移除及空闲页恢复，`recompute` 检查进度为零且下一次调度确实出现该请求。另查[多组页号保护](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/tests/v1/kv_connector/unit/test_kv_load_failure_recovery.py#L382-L396)和[异步无效页不能污染前缀缓存](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/tests/v1/kv_connector/unit/test_invalid_blocks_correctness.py#L293-L327)。在重试或抢占后用新请求复查同前缀，比较输出序列和仍可查到的页。

**特别检查 AscendStore。** [固定版限制](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/user_guide/feature_guide/kv_cache_pool_ascend_store.md#L21-L39)明确排除混合注意力的 `recompute`。以 [Mooncake 同步 get](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/pool_worker.py#L1049-L1096) 为例，单组可登记无效页，多组在该分支打印错误并跳过按页回退。不能把 Core 的模拟测试当作这个组合的恢复承诺。出现缺组、错代或读回状态不明时，将对应样本记为失败，保留日志和输出差异。

#### 稀疏解码的硬件门槛

**910B 构建清单有 Copy-SFA，为什么还不能做稀疏卸载？** 固定版 [Sparse Decode Offload](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/user_guide/feature_guide/layerwise_and_sparse_kv_cache_offloading.md#L125-L135) 要求主 KV 为 BF16，索引可单独 INT8。[配置检查](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/ascend_config.py#L1706-L1753)拒绝 950、缺少 `index_topk`、CP 或 PP 大于 1 等组合，常规路径要求 D 端 consumer。[910B 构建清单](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/csrc/build_aclnn.sh#L92-L139)列有融合算子，但 [CMake](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/CMakeLists.txt#L81-L107) 只为 A3（`ascend910_93`）定义 `VLLM_ASCEND_ENABLE_SPARSE_KV_OFFLOAD`。受该宏保护的[五个主机绑定](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/csrc/torch_binding.cpp#L3060-L3103)在[管理器初始化](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/sparse_kv_offload/sparse_kv_offload_manager.py#L519-L528)时[缺一个就报错](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/sparse_kv_offload/sparse_kv_offload_manager.py#L75-L99)。标准 A2 构建过不了这一关，调试开关 `keep_device_kv_cache` 也无法补齐绑定。

<details>
<summary>受支持设备上的容量、选核回退和缺绑定检查</summary>

在具备绑定的环境，[容量规划](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/sparse_kv_offload/sparse_kv_offload_manager.py#L239-L299)取 NPU、扣除对齐预留的主存和工作负载三个块数上限的最小值。只增加 `dram_size_per_dp_GB`，记录 `limiting_factor` 与实际块数。受 NPU 限制时，扩主存也不增加容量。[Copy-SFA 的正常批次](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/sfa_kv_offload.py#L296-L310)还需无 prefill 且查询长度符合限制。若未选中 Copy-SFA 且未开 `use_fused_overlap`，[回到父类](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/sfa_kv_offload.py#L1587-L1606)需要[保留完整设备 KV](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/sfa_kv_offload.py#L172-L180)，不能用该调试结果推断卸载后的容量。

先在已加载对应扩展的进程核对 `enable_custom_op()` 和 `_sparse_kv_ops()`，记下缺失的绑定名。过关后固定模型、上下文、batch、TopK 和总显存，比较每步选中行、HBM 命中行、主存回填行、等待和 attention 输出。前缀 APC 省 prefill，活跃历史回填发生在 decode，两个命中率分开报。

</details>

## 上游与跨平台资料

### 升级先复测什么

**先在原 910B2 上重做纯 APC、CPU 单层和同组输出 ID 对照。** 固定负载客户端、采样、工作集和到达顺序，记录实际页长、图档、模型 runner 和算子。版本换代通常连 CANN 和运行时一起变，先报整栈差异，再在同栈切单个开关。主线均为本次核对的固定快照。

<details>
<summary>确认版本 · rc2 的依赖、CI 锁定的 Core 与独立主线</summary>

| 栈 | 能复查的差异 | 新的判据 |
|---|---|---|
| [Core `v0.35.0`](https://github.com/vllm-project/vllm/tree/4cc0dd4cb95e7cbe783e2532778520cfda95b914) + [Ascend `v0.35.0rc2`](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/docs/source/user_guide/release_notes.md#L3-L24) | [兼容矩阵](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/docs/source/community/versioning_policy.md#L22-L27)列出 rc1 和 rc2 的 CANN 构建差异。rc2 官方镜像 Python 3.12，CANN `9.3.0_20261222201300` 配 ops-transformer 9.3.0 的 20261217 构建，PyTorch 2.13.0+cpu、torch_npu 2.13.0.post1+dev20261216、Triton Ascend 3.6.0+dev20261215、Mooncake 0.3.14.post1。 | [TieringOffloadingSpec](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/docs/source/user_guide/feature_guide/kv_cache_cpu_offload.md#L99-L134) 固定文件层、CPU 容量、工作集，单切 `pin_shared_mmap`（默认关闭）。缺批量复制或 `aclrtHostRegisterV2`、注册失败可[回到 pageable mmap](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/vllm_ascend/distributed/kv_transfer/kv_pool/kv_offload/native/cpu_npu.py#L469-L530)。查 `Pinned shared offload mmap` 的范围、大小与回滚告警，启动预触页和稳态传输分开计。 |
| [Ascend `51133d9` 主线的主测 Core](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/.github/vllm-main-verified.commit) 与 [CI 发行标签](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/.github/vllm-release-tag.commit) | 前者是 `49130c54`，后者为 [Core `v0.36.0`](https://github.com/vllm-project/vllm/tree/770a0d5eab903ce8c34f7fd24334cb190dabae94)。[主线工作流](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/.github/workflows/pr_test.yaml#L233-L245)按[测试矩阵](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/.github/workflows/scripts/pr_ci_prepare.py#L356-L382)给 CPU 单测列出两者。端到端默认取前者，`main2main` 才加入后者。 | 分别记录 Core SHA、插件 SHA 与测试入口。不能把下列较晚的 Core 主线修复记作配套发行版已验证。 |
| [Core 主线 `051b29b`](https://github.com/vllm-project/vllm/tree/051b29b9ed79ed25ddad64805c4afecc90df9502) | 混合状态截断、直接文件卸载的写入者有新测试。 | 先在 Core 本身跑相应断言，再查待测插件能否注册同一 spec。CPU、分层文件和直接 FS 三条路径分别记录。 |

</details>

<details>
<summary>迁移回归 · 同步预算、路由事件、部分复制失败、抢占、循环状态和重复写入</summary>

**迁移回归清单**

- **同一步命中，是否都要异步等待。** 在 Core v0.36.0 执行 `python3 -m pytest -q -rs tests/v1/kv_connector/unit/offloading_connector/test_scheduler.py -k 'sync_load_budget_is_shared_per_step or sync_partial_tail_load_targets_hashed_blocks'`。用[两个 28-token 命中](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/tests/v1/kv_connector/unit/offloading_connector/test_scheduler.py#L1522-L1570)耗用只够一次的预算，检查 `(28, False)` 后是 `(28, True)`，再查真正的加载目的页。[每 worker 每步的预算](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/vllm/distributed/kv_transfer/kv_connector/v1/offloading/scheduler.py#L1187-L1211)按命中 token 数乘每 token KV 字节数扣减，可能高估实际量。覆盖全部输入仍异步，`sync_load_budget_bytes` 默认 0，需要[循环状态预复制](https://github.com/vllm-project/vllm/blob/770a0d5eab903ce8c34f7fd24334cb190dabae94/vllm/distributed/kv_transfer/kv_connector/v1/offloading/state.py#L259-L268)时还会清零。该测试没有覆盖固定版的 Ascend worker。
- **事件覆盖两块，实际能复用几块。** 在 Core 主线跑 `python3 -m pytest -q -rs tests/v1/core/test_prefix_caching.py -k test_null_parent_block_hash`。[掩码](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/tests/v1/core/test_prefix_caching.py#L4702-L4744)由空改为 `[False, True]` 时，[事件区间](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/core/block_pool.py#L127-L180)仍覆盖逻辑块 2 和 3，但[只报块 3 的哈希](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/tests/v1/core/test_prefix_caching.py#L4743-L4764)，父哈希取逻辑块 1。重建路由目录须检查组号和实际哈希数。

- **半笔传输失败。** 在 0.35.0rc2 的 Ascend 仓运行 `python3 -m pytest -q -rs tests/e2e/pull_request/one_card/test_cpu_offloading.py -k partial_cpu_offload_copy`。[测试](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/tests/e2e/pull_request/one_card/test_cpu_offloading.py#L22-L64)只让首段复制成功，目标已部分改写，job 1 必须报失败，job 2 完整成功再比内容。[实现](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/vllm_ascend/distributed/kv_transfer/kv_pool/kv_offload/native/cpu_npu.py#L227-L246)尝试为已发出的复制补记结束事件。即使提交接口返回真也不能发布目的页。主线另查[轮询出错、缺事件和停机保留描述符](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/tests/ut/distributed/kv_transfer/kv_pool/kv_offload/native/test_native_transfer_failure.py#L70-L184)。
- **抢占后找回的是哪一页。** [Ascend #28840](https://github.com/vllm-project/vllm-ascend/pull/28840) 的[管理器绑定](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/distributed/kv_transfer/kv_pool/kv_offload/preempt_offload/manager.py#L229-L235)同时检查 `get_block_hash_info`、`touch_block_ids`、`free_block_ids`。少一项就切旧池适配器。跑[绑定测试](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/tests/ut/distributed/kv_transfer/kv_pool/kv_offload/preempt_offload/test_preempt_offload_connector.py#L499-L528)的四个参数，核对同一哈希、有效长度和引用 `1 → 2 → 1`。另测[循环状态尾块私有](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/tests/ut/distributed/kv_transfer/kv_pool/kv_offload/preempt_offload/test_preempt_offload_connector.py#L479-L498)，不能因为完整 attention 页可共享就合并循环快照。
- **载入了未来的状态。** [Core #79134](https://github.com/vllm-project/vllm/pull/79134) 已合入，适用边界看[查找时的整块下取整](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/distributed/kv_transfer/kv_connector/v1/offloading/scheduler/scheduler.py#L675-L689)。在 Core 主线运行 `python3 -m pytest -q -rs tests/v1/kv_connector/unit/offloading_connector/test_scheduler.py -k mamba_state_is_loaded_only`。[两组夹具](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/tests/v1/kv_connector/unit/offloading_connector/test_scheduler.py#L10211-L10239)输入 100，较小的 4-token 草稿块只命中至 92，16-token 循环状态只能恢复至 80。断言命中长度 **和** 实际读取的状态 key，避免载入 96 后再次推进。PR 作者另报 RTX 3080 Laptop、WSL2、LFM3-1.7B、eager、Triton attention、INT8 per-token-head 且跳过滑窗层，22 个贪心提示各冷算、短输入挤出、清本地再读。改动前命中/状态位置为 224/256，修正后 128/128，无挤出对照 256/256。相对冷算答案不同仍有 15/22、6/22、7/22。原报告注明整模采样在最终 rebase 前，草稿组合只测调度。不能据此推断固定版也出现相同差错。
- **重复写同一路径。** [Core #74824](https://github.com/vllm-project/vllm/pull/74824) 已合入，[FS spec](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/v1/kv_offload/fs/spec.py#L93-L105)传递共享布局，另查[真正写入的 rank](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/vllm/distributed/kv_transfer/kv_connector/v1/offloading/worker.py#L99-L114)。跑 `python3 -m pytest -q -rs tests/v1/kv_offload/fs/test_fs_spec.py -k 'replicated_ranks or non_replicated_tp'`，检查[TP2/4 的路径断言](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/tests/v1/kv_offload/fs/test_fs_spec.py#L223-L262)。再在同机复制式 MLA 下另用空实验目录，记录首次发布同一 key 的写入次数及所有 rank 的 ack。文件已存在会掩盖重复提交，跨节点还要检查每节点本地 rank 0。

</details>

### 交接切点与本地冷算

**先核对 P 能给多少，再验证 D 读过什么。** 在安装了测试依赖的 Core [`051b29b`](https://github.com/vllm-project/vllm/blob/051b29b9ed79ed25ddad64805c4afecc90df9502/tests/v1/kv_connector/unit/test_nixl_connector_hma.py#L1638-L1690) 根目录运行下列调度测试。这里没有实测 NIXL。

```bash
python3 -m pytest -q -rs tests/v1/kv_connector/unit/test_nixl_connector_hma.py -k mamba_checkpoint_cut
```

用例含 12 个双端组合和 5 个 D 端分支。50-token 提示带 Mamba 时，两端开检查点回退应切到 48，默认 49。pull 明报 32 时 D 按 32 加载，报 50 则返回 0，回到本地计算。另查源端截断后的长度和 D 的实际前向位置，防止单看接收成功。

<details>
<summary>实机错例 · NIXL 报 543 个位置全命中，第五个输出仍然错</summary>

[Core #59330 的早期版本](https://github.com/vllm-project/vllm/pull/59330)在 `2dddf9bee4` 使用同机 GB200 两进程、Gemma 3 270M IT、TP1、eager、Triton attention、窗口 512、块长 16。项目方用 `LLM.generate` 对比 D 本地预填充，未经过 HTTP 和 Mooncake。

重放输入 `[2000 + ((13*i + 3*N) % 15000) for i in range(N)]`，N 取 527、528、543、1023。设 `VLLM_BATCH_INVARIANT=1`，关 APC、温度 0、忽略 EOS，P 最多生成 1 个，D 生成 8 个。pull 转发 P 的传输参数，push 共用传输 ID 且省略 P 的长度。

旧实现 pull 在 543 全命中，D 第五个输出为 107，本地为 108。新路径两种方向每次只交 `N−1`，8 次交接的各 8 个输出 ID 都与本地相同。定位时同时比首个分叉处的候选分数、窗口左端是否仍在和 `vllm:external_prefix_cache_hits` 增量。这是作者对早期修订的设备记录。

</details>

### A2 与 950 的检查点和稀疏读回

[硬件映射](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/device/hardware.py#L51-L60)把 950 归为 A5。先固定驱动、工具链、模型和实际加载的算子包，再核对路径。

<details>
<summary>GDN 检查点 · 设备门槛与实际调用次数</summary>

**GDN 检查点。** [Ascend #25596](https://github.com/vllm-project/vllm-ascend/pull/25596) 已合入主线。在可用环境按[默认关闭的开关](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ascend_config.py#L1000-L1008)对照 `--additional-config '{"gdn_internal_prefill_checkpoints":true}'`。先测本地 prefill，要求 [align、BF16、K/V 头维均为 128、PCP1、无微批切分](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ops/gdn_checkpoint.py#L16-L77)。逐层查 `_ascend_internal_checkpoint_enabled` 和 `_ascend_gdn_prefill_backend`。A2/A3 的 CHUNK64 与 A5 的 CHUNK32 要分别确认[硬件能力、宿主页映射和 FLA 接口](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/attention/gdn.py#L194-L211)。普通本地路径可能用 Triton，层不支持导出时仍由调度器切分。P/D 只在特定非池化 MooncakeConnectorV2 pull 生产端放行，A5 生产端无所需 FLA 时不启用。

在 Ascend 主线运行 `python3 -m pytest -q -rs tests/e2e/pull_request/one_card/test_gdn_checkpoint_states.py -k checkpoint_roundtrip`。[先比较续接输出、最终状态、卷积历史与未用槽](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/tests/e2e/pull_request/one_card/test_gdn_checkpoint_states.py#L285-L310)。再区分检查点在末尾还是行内，[一次模型前向仍可能有两次 FLA 调用](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/ops/gdn_checkpoint.py#L132-L190)。A5 专项在[缺 CHUNK32 时跳过](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/tests/e2e/pull_request/one_card/test_gdn_checkpoint_states.py#L324-L344)。

</details>

<details>
<summary>HiSparse · rc2 配置、主线变化、映射能力与跳过判据</summary>

**HiSparse 候选版。** 在 Ascend 0.35.0rc2，[旧方案的稀疏 decode](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/docs/source/user_guide/feature_guide/layerwise_and_sparse_kv_cache_offloading.md#L218-L230)仍要求 A3，[950 示例](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/docs/source/user_guide/feature_guide/layerwise_and_sparse_kv_cache_offloading.md#L45-L52)对应逐层 prefill。另一个 [HiSparse 路径](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/docs/source/user_guide/feature_guide/hisparse.md#L25-L47)声明 A2/A3 走 arch22 的 INT8 C8，950 走 BF16 或原生 E4M3FN C8，与旧开关互斥。以 [A2 的配置](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/docs/source/user_guide/feature_guide/hisparse.md#L53-L82)为例，先按模型要求补齐权重量化参数，主 KV 和索引类型要同时匹配。

```bash
python3 -m pytest -q -rs tests/e2e/pull_request/one_card/test_hisparse_int8.py -k test_int8_resolver_refill_attention
# 确认四种组合确实执行，再换成匹配该布局的稀疏 MLA 模型
VLLM_USE_V2_MODEL_RUNNER=1 vllm serve "$MODEL_PATH" --host 127.0.0.1 \
  --block-size 128 --kv-cache-dtype int8 \
  --attention-config '{"indexer_kv_dtype":"int8","hisparse_config":{"eager_host_mirror":true}}' \
  --kv-transfer-config '{"kv_connector":"HiSparseConnector","kv_role":"kv_both","kv_connector_extra_config":{"host_pool_gib":4}}'
```

[原生 ACL 映射](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/vllm_ascend/hisparse/host_pool.py#L180-L213)要求 HDK 26.1 或更新版本，仍须查能力值和注册地址。对照[截断容量与图捕获开关](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/tests/e2e/pull_request/one_card/test_hisparse_int8.py#L74-L97)，[逐行比对物理槽、主存和输出](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/tests/e2e/pull_request/one_card/test_hisparse_int8.py#L210-L229)。再跟到 [decode 的 swap_in](https://github.com/vllm-project/vllm-ascend/blob/1a362d60227e697c28fd72467549adb497275036/vllm_ascend/attention/sfa_hisparse.py#L752-L786)，选中行中只有常驻和热池都缺的部分才回填。比较等 TopK 下的实际回填行和耗时。

**HiSparse 主线。** [主线支持表](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/docs/source/user_guide/feature_guide/hisparse.md#L41-L52)列出 A3 的 SFA INT8 C8、QSA P/D BF16，以及 950PR/950DT 的 SFA BF16 或原生 E4M3FN C8。这张表没有列 A2，不能沿用 rc2 的整模支持结论。910B2 先按[回填用例](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/tests/e2e/pull_request/one_card/test_hisparse_int8.py#L74-L97)核实 AIV 主存映射。`status=207000` 或 `status=0` 同时 `capability=0` 会跳过，单算子通过仍缺整模证据。950 另看 [#29195](https://github.com/vllm-project/vllm-ascend/pull/29195)。仅在 [HiSparseConnector 的额外配置](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/hisparse/utils.py#L11-L38)里单切 `enable_hisparse_urma_prefetch`，默认关闭。P/D 检查 [Decode consumer、MemFabric 和 TP/PP/PCP/DCP 均为 1](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/hisparse/config.py#L126-L170)。用[重建 profile 和分配失败测试](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/tests/ut/hisparse/test_urma_profile.py#L131-L215)核对实际注册，再比较命中行、回填行、搬运与等待。

</details>

### 用相同的探针核对不同系统

[Atlas](https://infra.tokendancehub.com/) 和 [SAGE 恢复问题](https://workbench.sage.org.ai/#/topics/kv-eviction?view=analysis&problem=recovery)用于找线索。下面只比较能在各自源码、运行指南或接口中观察的环节，厂商接口用它自己的请求格式。

<details>
<summary>跨实现探针 · Dynamo、NIXL、Mooncake、SGLang 与 LMCache</summary>

| 要验证的说法 | 可操作的对照 | 结论能到哪一步 |
|---|---|---|
| **NVIDIA Dynamo 路由估算能预测实际复用吗** | 在已配好 Dynamo 与后端的隔离环境按[四 GPU 启动脚本](https://github.com/ai-dynamo/dynamo/blob/5386f0b4a176f91b5bf8b94ee96afe0a4f1f5040/examples/backends/vllm/launch/disagg_router.sh#L9-L65)运行 2P2D，Qwen3-0.6B、块长 64、固定哈希种子。用两段共享前缀的请求，先预热一个 P，再换盐。用[路由 API](https://github.com/ai-dynamo/dynamo/blob/5386f0b4a176f91b5bf8b94ee96afe0a4f1f5040/docs/fern/pages/developer-guide/knowledge-base/modular-components/router/router-examples.md#L28-L43)的 `get_overlap_scores`、`dump_events` 和不传请求 ID 的只读 `best_worker` 对照实际选中的 P 与后端命中数。 | 负载也影响选择。保存 worker、事件顺序和估分时刻，再看目标 worker 的本地匹配。预估分数、缓存事件和 D 端收齐数据是三种证据。 |
| **NIXL 已交付了吗** | 先按 [NIXL 双端示例](https://github.com/ai-dynamo/nixl/blob/a0a8baa80a9d3e4ca3d4019fdf243a2b302d69eb/README.md#L317-L325)验证目标与发起端，[等所有 handle 成功](https://github.com/ai-dynamo/nixl/blob/a0a8baa80a9d3e4ca3d4019fdf243a2b302d69eb/examples/python/expanded_two_peers.py#L33-L50)。在另一个匹配的 Core 环境按 [NixlPull 读提交](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/distributed/kv_transfer/kv_connector/v1/nixl/pull_worker.py#L540-L567)追踪同一请求的多笔 handle，记录字节、耗时、`PROC`、`DONE` 和错误。 | [完成与失败集合](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/distributed/kv_transfer/kv_connector/v1/nixl/base_worker.py#L3077-L3114)必须一起看，再查[接收后的块长与布局处理](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/distributed/kv_transfer/kv_connector/v1/nixl/base_worker.py#L2753-L2784)及第一次 attention 消费。上述 Core 引用解释固定版实现，Dynamo 示例实际安装的 Core 要单独锁定。 |
| **Mooncake 目录命中能发布目标页吗** | 在独立 Store 测试中，对同一 key 分别观察写入前、写入完成和删除后的 [ReadReplicaList](https://github.com/kvcache-ai/Mooncake/blob/f80ed5ab61e302d9ba1d61930204de4c0587cdd8/mooncake-store/src/master_service.cpp#L5308-L5343)。记下缺键、无可读副本、可读副本和读租约，随后验证实际 get 返回和目标内容。 | 上游另有[解压到主机缓冲](https://github.com/kvcache-ai/Mooncake/blob/f80ed5ab61e302d9ba1d61930204de4c0587cdd8/mooncake-integration/store/store_py.cpp#L3723-L3764)的 API，按[示例](https://github.com/kvcache-ai/Mooncake/blob/f80ed5ab61e302d9ba1d61930204de4c0587cdd8/mooncake-store/src/compression/README.md#L99-L121)分别给足和缩小目标容量，逐项验返回值。晚发现的 CRC 错误可能已改写缓冲。固定 AscendStore 用的是 multi-buffer get，不能混作同一路径。 |
| **SGLang 的主存命中来自哪一层** | [Ascend HiCache](https://github.com/sgl-project/sglang/blob/cec9693794527e8c6bf25337371ab43f87bf8802/docs/docs/advanced_features/hicache_best_practices.mdx#L21-L48)先只开 `--enable-hierarchical-cache`，再加已配置的 Mooncake L3。保持模型解析出的布局、请求盐与本地容量一致，构造设备冷、主机热和本地主机也冷两种请求。 | 先看[预取进度与加载起点、长度](https://github.com/sgl-project/sglang/blob/cec9693794527e8c6bf25337371ab43f87bf8802/python/sglang/srt/managers/scheduler.py#L6383-L6401)，再查[重新匹配和准入](https://github.com/sgl-project/sglang/blob/cec9693794527e8c6bf25337371ab43f87bf8802/python/sglang/srt/managers/scheduler.py#L6243-L6255)。区分常驻 L2 和暂存转运的 L3 数据，不能对两层重复记命中。 |

**找回和重算的分界会随负载移动。** [LMCache 项目方对照](https://blog.lmcache.ai/en/2026/12/15/p2p-peer-or-recompute/)使用两台各八张 H200 的节点，每模型实例占一张 GPU，每节点八张 400 Gb/s RDMA 网卡及 2×10 Gb/s 以太网聚合，vLLM 0.32.0、LMCache MP `3bfa771a`、NIXL 1.5.2 / UCX。Qwen3-8B、约 7K 输入、16 个在途请求时，重算、RDMA 命中、TCP 命中的客户端首字中位数分别为 1.44、0.24、8.66 秒，一个节点还有其他作业。迁移时固定同一前缀和回复预算，每档并发单独测冷算、远端热读与未命中。把查询、排队、传输、设备安装、残余前向画在同一时间轴，比较关键路径与冷算，不能拿链路标称峰值代替。

</details>

<details>
<summary>跨实现探针 · DeepInfer 离线窗口与火山方舟读写口径</summary>

**DeepSeek DeepInfer。** [生产披露](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/doc/inference_deployment_qa.md#L217-L245)可作一个纸面检查。GPU 部署将分页 KV 放在 [3FS](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/doc/inference_deployment_qa.md#L108-L114)，SWA 在主机内存另查目录。取输入长 1,024，YOCO 条件下命中上限为 1,024 − 134 = 890。若整块命中 768，区间 [640, 768] 有 SWA 则可用到 768，否则有效起点退至 640，重放末 128 以近似重建窗口，保留既有 block KV。公开代码可核对[分页和窗口各自的载入段](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/deepinfer/model_executor/models/v4_modules/attn.py#L919-L938)与 [Ascend 布局断言](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/deepinfer/model_executor/layers/tilelang_ops/asc/load_paged_kv_cache.py#L17-L36)，看不到完整生产控制面。

另在 [DeepInfer 自己的环境](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/README.md#L33-L83)测 V4.1-Flash，Ascend 路线列 950、aarch64 和 CANN 9.3。按[离线 benchmark](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/examples/README.md#L71-L81)固定 `--context_length 32768 --non_cached_tokens 4096`，在 `python examples/benchmark.py` 后分别加 `--yoco_clip 0`、`--yoco_clip 140 --yoco_clip_mask`、`--yoco_clip 140`。按[参数定义](https://github.com/deepseek-ai/DeepInfer/blob/cdd32f0ce5827ccdb817745d961d27c5353ec61e/examples/benchmark.py#L31-L50)，后两组保持可见域一致，用 mask 作数值参考，查 compact 是否减少 consumer 层实际计算。基准先算共同前缀再分叉，不能复现生产的 3FS 路由或把 140 当作生产命中上限中的 134。

**火山引擎方舟。** 用[官方上下文缓存示例](https://docs.volcengine.com/docs/ark/context-cache?lang=zh&redirect=1)对支持的同一模型重复长前缀，只替换尾问。分别查 Chat 的 `usage.prompt_tokens_details.cached_tokens` 与 Responses 的 `usage.input_tokens_details.cached_tokens`。显式实验另起一条链，引用同一已缓存的 `previous_response_id`，切换[写入选项](https://docs.volcengine.com/docs/ark/create-model-responses-api?lang=zh)。即使 `caching.type=disabled` 也可能读取旧缓存，且隐式缓存没有因此关闭。以实际缓存 token、响应是否完整与端到端时延为准，API 没有披露物理页长、调度、所在介质或搬运时间。

</details>

## 组织资源 · 公开 MOD

先看[公开项目卡](https://workbench.sage.org.ai/#/group-mods)，再按下表查宿主、触发记录和原始对照。仅有项目卡的条目按公开说明记录，代码与复跑条件以各仓库披露为准。下列数字来自项目方在各自宿主上的实验。迁到[固定平台](#固定平台实验)时，先确认发生了几次真实的恢复、切表或释放。

标注「CPU 复核」的地方只运行了相应的控制逻辑、测试或公开数据复算。

按症状跳转。选错 worker 查[路由回执](#路由索引可信时才能派发)，吞吐反转查[并发和排空](#一条曲线的分母)，漏算流量查[双向交接](#一次交接有两个方向)。改缓存策略后输出变化，分别查[旧事实](#复用前缀与改写事实)、[切表时机](#切表与按头选页)、[冷块读回](#冷热分层与请求调度)和[会话代际](#intellistream-的状态生命周期)。

### 路由索引可信时才能派发

**vLLM-HUST Prefix Router。** [公开版 `6b7b661`](https://github.com/vLLM-HUST/vllm-hust-prefix-router/blob/6b7b6610b99c7abd70e77e09f5264d8945bcdd7b/README.md)独立于引擎运行。先按[故障矩阵说明](https://github.com/vLLM-HUST/vllm-hust-prefix-router/blob/6b7b6610b99c7abd70e77e09f5264d8945bcdd7b/docs/reliability-delivery.md#L25-L43)在该仓根目录验证合成 HTTP 后端，再接真实引擎。若宿主只有无版本序列回放，缺省拒绝，显式放宽也只有尽力恢复。文本池有多个别名时固定 `fingerprint.served_model_name` 和数值型 `PYTHONHASHSEED`，分别试错别名和同前缀不同盐，核对最终分派和请求回执。

```bash
# vLLM-HUST/vllm-hust-prefix-router @ 6b7b661，进入新的 Python 虚拟环境
python3 -m pip install aiohttp==3.14.5 msgspec==0.23.0 packaging==26.4 \
  pyzmq==27.3.0 pytest==9.2.0 pytest-asyncio==1.5.0
export PYTHONPATH="$PWD/src"
out=$(mktemp -d)/matrix
python3 -B experiments/reliability/control_fault_matrix.py --output-dir "$out"
python3 -B experiments/reliability/control_fault_matrix.py --validate "$out"
python3 -B -m pytest -q -p no:cacheprovider tests/test_{control_fault_matrix,event_recovery,native_replay,request_fingerprint,prefix_index,receipt_identity,planner}.py
```

**CPU 复核。** Python 3.12.16，以上七个测试模块共 96 项通过。矩阵另跑生成与校验，均返回 `pass`，4 种到达模式 × 6 种故障 × 2 种处理方式，共 48 组、576 次顺序请求。两种策略共享同一条虚拟时钟轨迹。可从 `hotspot-history-gap-*.json` 按 `attempt_id` 对照[校验器](https://github.com/vLLM-HUST/vllm-hust-prefix-router/blob/6b7b6610b99c7abd70e77e09f5264d8945bcdd7b/experiments/reliability/control_fault_matrix.py#L350-L420)。

- 虚拟到达时刻落在 [3, 6) 秒时，检查 `view.ready=false`。旧提示仍估计 128 个 token，`safe-fallback` 应改派 cold、预测为 0，`strict-reject` 应返回 503 且没有派发。恢复后再看事件代际和回执序号。
- [三个资格标志](https://github.com/vLLM-HUST/vllm-hust-prefix-router/blob/6b7b6610b99c7abd70e77e09f5264d8945bcdd7b/experiments/reliability/control_fault_matrix.py#L458-L483)都应为假。该实验没有测实际 KV 复用、字节传输保护或并发尾延迟。接入服务后用同一请求 ID 对齐路由估分、后端命中、加载和输出，分别统计降级与拒绝。

**定位故障窗口内的一条请求。** 这次复核的 `hotspot/history-gap/3` 在虚拟第 3 秒到达。两份文件中 `view.next_seq=2`、`unsafe_retained_hint_tokens=128`，索引都不可用。降级一侧回执 `node_id=cold`、`predicted_cached_tokens=0`、HTTP 200。拒绝一侧 `node_id=null`、`terminal=http_503`。若两边都发往原缓存节点，先查回放缺口后的可用标记。

### 一条曲线的分母

在 [llm-workloads-and-benchmarks `7aa7cdd`](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/public-reproduction-20261231/README.md) 根目录运行公开复算。这里与后面的 AMPD 用不同的仓库。固定提交可用 `git rev-parse HEAD` 与链接核对，复核时在独立检出中执行，避免覆盖原始记录。

```bash
python3 -B website-publication/data/public-reproduction-v1/recompute.py
python3 -B reports/shared-kv-replay-20261221/recompute.py
```

[第一段](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/website-publication/data/public-reproduction-v1/recompute.py)核对公布的比值、计数与时间，[第二段](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/shared-kv-replay-20261221/recompute.py)复算相同输出预算下的共享 KV 对照。**CPU 复核**得到 80 组配对比值，76 个运行臂可从 token 与计时直接还原速率，另核对 168 个历史速率字段和 42 个 C15 变化。项目级对照还有[独立计数附件](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/sr-rate-inputs-v1/README.md)，下面从 [paired.json](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/reports/sr-rate-inputs-v1/paired.json) 取编号 5。它和编号 44 共用一条 Native 曲线，不能把基线重复计为独立实验。

<details>
<summary>复算编号 5 和 44 · 五档并发、900 秒固定窗口，排空单列</summary>

```python
import json
from pathlib import Path

rows = json.loads(Path("reports/sr-rate-inputs-v1/paired.json").read_text())["pairs"]
points = [r for r in rows if r["record"] == 5]
assert {r["workload"] for r in points} == {"C1", "C2", "C4", "C8", "C16"}
for r in points:
    a, b = r["control"], r["candidate"]
    assert r["timing"] == "fixed_window_excluding_drain"
    assert a["duration_seconds"] == b["duration_seconds"] == 900
    x, y = a["output_tokens"] / 900, b["output_tokens"] / 900
    print(r["workload"], f"{x:.3f} → {y:.3f} tok/s, {y / x - 1:+.2%}",
          "排空请求", a["drained"], b["drained"])
```

</details>

**PegaFlow 五档并发。** [原始配置与执行记录](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/e759add873a1f0a3d2f54b004c2eb650fc811245/archive/mod-git-20261022/website-source-vllm-hust-website/snapshot/docs/FRONTIER-QWEN35-PEGAFLOW.md#L1-L31)为 2026 年 9 月的 SWE 线上回放，复用 `swe-unified-native-20260927`，候选 `cd64ecc2` 每档仅一个 900 秒窗口。Qwen3.5-35B-A3B BF16、910B2、TP2/PP1/DP1、关闭 EP、APC 开、Mamba align、异步调度、MTP2、思考开启、温度 0、FULL_AND_PIECEWISE、上下文上限 262,144、最多 16 序列、批 token 上限 4,096、每芯片 KV 26,038,239,232 B。候选使用 `PegaKVConnector` 读写与 30 GiB 锁页池，五窗合计成功加载 3,386 次、保存 3,050 次。

| 窗内输出，排空另列 | Native | PegaFlow | 吞吐变化 |
|---|---:|---:|---:|
| C1，两组各排空 1 请求 | 82,391 token | 58,971 token | −28.43% |
| C16，两组各排空 16 请求 | 323,775 token | 413,744 token | +27.79% |

**CPU 复核。** 中间 C2、C4、C8 分别为 +9.44%、+9.42%、+24.16%。五点几何平均 +6.34% 掩盖了 C1 回退。这里不含排空，不能与下面的完工吞吐相除。下一轮应同批重跑 Native、交错次序，逐档带上有效加载量、回退比例、正确性和首字尾延迟。

<details>
<summary>同一 Native 基线 · 为什么控制器的 30 次部分请求没有证明部分回载</summary>

**同一基线，换成 Materialization Arrival Control。** 把脚本的 `== 5` 改为 `== 44`。按[该项目的主机与窗口记录](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/archive/mod-git-20261022/website-source-vllm-hust-website/snapshot/docs/FRONTIER-QWEN35-KV-MATERIALIZATION.md#L3-L44)，仍是上述双 910B2 模型拓扑、调度预算和 900 秒口径，SWE Prefix Reuse D1，Core 带控制器接口和遥测，候选 `53a6b113`。**CPU 复核**五档依次为 −1.04%、+1.31%、+9.22%、+11.90%、+15.16%，几何平均 +7.13%。[控制器的 1,845 次决策](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/archive/mod-git-20261022/website-source-vllm-hust-website/snapshot/docs/FRONTIER-QWEN35-KV-MATERIALIZATION.md#L47-L58)分成 1,745 次整段、30 次部分与 70 次重算。30 次部分请求都因已有更长的完整前缀而转成锚点内完整复用。另表的 1,633 次调度侧部分复用与控制器决策不在同一层，不能把这里的增益归给部分回载。对照下文零命中的 MMLU-Pro，先核对工作负载有没有复用机会。

</details>

### 一次交接有两个方向

先复算[一条多轮请求](#复算一条真实交接)，再用同一套记录检查整组。如果历史比整页命中加尾页复制多一个位置，先找上一轮已采样、还没过模型的末位。

<details>
<summary>运行归档校验 · 四份记录、实际计算量、发送字节和九份 CSV</summary>

**vLLM-HUST RIDE Local / AMPD。** 先读[分布式专题的多轮调度对照](../distributed-serving/papers/02-disaggregation-1.md#多轮请求该跟随原状态还是搬迁)与 [ICML 2026 论文](https://proceedings.mlr.press/v306/he26r.html)。这里是[项目方独立实现](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/db0089b6d961bf4285491101e7c3724a10d3da60/results/2026-12-31-ride-ampd/README.md#L43-L48)，固定拓扑，不包含部署搜索。在 [pd-kv-transfer-opt `db0089b`](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/db0089b6d961bf4285491101e7c3724a10d3da60/ride-ampd/README.md#L1-L18) 根目录运行下列命令。[标准库检查器](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/db0089b6d961bf4285491101e7c3724a10d3da60/ride-ampd/evidence.py#L54-L133)按请求关联页引用、批次、发送、接收和装回。下面在其上额外核对历史和实际计算量。用 Python 3.10 以上版本，保留断言。

```bash
python3 -B ride-ampd/tests.py
root=results/2026-12-31-ride-ampd/raw/out
python3 -B ride-ampd/evidence.py "$root/share03" "$root/carry01" "$root/probe04" "$root/exact04"
PYTHONPATH=ride-ampd python3 -B - <<'PY'
from evidence import read

for arm in ("share03", "carry01"):
    rows, events, meta = read("results/2026-12-31-ride-ampd/raw/out/" + arm)
    steps = [e for e in events if e["event"] == "step"]
    hits = sum(e["apc"] for e in steps if e["inst"].startswith("D"))
    tail = sum(e["end"] - e["start"] for e in events if e["event"] == "tail")
    last = sum(r["turn"] > 1 for r in rows)
    fresh = sum(r["add"] for r in rows)
    p, d = [sum(e["take"] for e in steps if e["inst"].startswith(side))
            for side in ("P", "D")]
    assert hits + tail + last == sum(r["hist"] for r in rows)
    assert p + d == fresh + last
    print(arm, "APC/尾页/上轮末位", hits, tail, last, "新增/P/D首步", fresh, p, d)
    for side in ("D", "P"):
        sent = [e for e in events if e["event"] == "send" and e["src"].startswith(side)]
        print(side, "发送次数和字节", len(sent), sum(e["size"] for e in sent))
PY
```

**CPU 复核。** 7 个策略单元测试通过，`share03`、`carry01`、`probe04`、`exact04` 四份归档的检查通过。下表把重算的执行量与[项目方窗口和时间](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/db0089b6d961bf4285491101e7c3724a10d3da60/results/2026-12-31-ride-ampd/README.md#L7-L43)对齐。另在独立检出中执行 [`python3 -B ride-ampd/analyze.py`](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/db0089b6d961bf4285491101e7c3724a10d3da60/ride-ampd/analyze.py)，重建标定模型、23 组记录和 1,145 条路由决策。该脚本会覆盖汇总，按下列方式验证，本轮生成的 9 份 CSV 与仓库归档逐字节一致。

```bash
report=results/2026-12-31-ride-ampd
before=$(mktemp)
sha256sum "$report"/*.csv > "$before"
python3 -B ride-ampd/analyze.py
sha256sum -c "$before"
grep '^share03-85-1,' "$report/decisions.csv"
```

</details>

[平台](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/db0089b6d961bf4285491101e7c3724a10d3da60/results/2026-12-31-ride-ampd/raw/platform.json#L1-L18)沿用[四张 910B2 的 RIDE PPD](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/db0089b6d961bf4285491101e7c3724a10d3da60/results/2026-12-28-ride-ppd/README.md#L71-L77)。同机 2P2D、Qwen2.5-14B-Instruct BF16、每实例 TP1、vLLM 0.23.0+empty、Ascend 0.23.0.post1、RIDE 控制面 0.3.4、原平台图模式，页长 128、单序列上限 8,192、单批 4,096。双向共用 Host TCP 1 Gbps，按 256 KiB 分片，不加 RTT。ShareGPT 100 会话，泊松均值 1 会话/秒，种子 42，温度 0.8，忽略 EOS，按实际回答续接，每会话独立盐。TTFT/ITL 目标为 350/40 ms。只改变最近 10 秒没有新完成样本时如何估计，未曾观测的实例仍取零。

| 计入排空，每组一轮 | D → P 历史读回 | P → D 增量 | P 实算 + D 首步 | 输出 / 完工秒数 |
|---|---:|---:|---:|---:|
| share03 空窗填零 | 79 次，13,035,307,008 B | 107 次，1,645,608,960 B | 8,370 + 21,142 | 124,713 / 190.553522 ≈ 654.48 token/s |
| carry01 沿用最近观测 | 4 次，121,700,352 B | 22 次，222,167,040 B | 1,130 + 28,382 | 124,713 / 160.486519 ≈ 777.09 token/s |

- **先对 token。** 两组均完成 452/452，历史 292,332 个位置 = APC 269,824 + D 私有尾页复制 22,156 + 上轮已采样但未过模型的末位 352。实算同为 29,160 个新增位置 + 352。若历史长 H、总输入长 N，[按边界切分](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/db0089b6d961bf4285491101e7c3724a10d3da60/results/2026-12-31-ride-ampd/README.md#L67-L71)。令 `h=max(H−1,0)`，远端先取 `[0,h)`，只回传 `[h,N−1)`，D 算末位。P 的占位采样不计入用户输出。
- **再对字节。** 每位置 2 × 48 层 × 8 KV 头 × 128 维 × 2 B = 196,608 B。[逐笔链路记录](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/db0089b6d961bf4285491101e7c3724a10d3da60/results/2026-12-31-ride-ampd/share03-link.csv)可按物理长度乘这个数并与[两向汇总](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/db0089b6d961bf4285491101e7c3724a10d3da60/results/2026-12-31-ride-ampd/summary.csv)对齐。主组约 89% 的有效载荷来自历史回读。两组命中量相同，路由却使流量和首字等待不同。各一轮且后继到达受生成影响，不能据此给两种策略排名，也没有验证跨机 RDMA。

<details>
<summary>回到单请求 · 等了 20 秒的队列与 28+1 的贪心分叉</summary>

- **再查一个慢请求。** 在[决策记录](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/db0089b6d961bf4285491101e7c3724a10d3da60/results/2026-12-31-ride-ampd/decisions.csv)按 `rule=ttft`、`selected_n=0` 筛选。主组 107 次去 P，82 次窗口无样本，其中 48 次已有排队。以 `share03-85-1` 为例，P0 的 `pending=8`，入队到弹出约 20.00 s，实际前向约 33.47 ms，首字约 20.38 s。没有新样本不等于空闲。两组平均 TTFT 为 2,079 ms 和 138 ms。正式两组都未逐字节回读，仍需小测验证目的内容。
- **最后排除切分差异。** [11 对贪心比较](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/db0089b6d961bf4285491101e7c3724a10d3da60/results/2026-12-31-ride-ampd/README.md#L94-L103)中一对输出分叉。对这条 29-token 输入，D 整段冷算首位出现并列。把单卡也切成 28+1 后，四种 P/D 组合和同边界参考的首位前五名与后续 8 个输出一致。重放时先核对目的页和尾页，再做同边界冷算对照。

</details>

### vLLM-HUST 的复用与压缩

#### 复用前缀与改写事实

复测按最终输入 ID 分组。先计算共同前缀能覆盖几个完整块，再记复用决策和真实跳过长度。逐个替换靠前、中部、尾部的事实，核验新旧答案和首个分叉位置。把整段精确复用、近似复用、未复用分开统计。

<details>
<summary>StateAxis、Materialization 与 SimLLM · 无共享整页、零命中和复用旧答案</summary>

| 状态决策 | 公开项目 | 对照重点 |
| --- | --- | --- |
| 前缀够长吗 | [StateAxis Prefix Cache Policy](https://github.com/vLLM-HUST/stateaxis-prefix-cache-policy/blob/1a6cc368774e0403d864db49721265877f2d4a9e/README.md#L5-L17) | 由 Extension Manager 显式切换原生 APC。[单卡 910B2、Qwen3-8B](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/ddc4f6a3290e447260fc8f6c03ea36d3ca514e23/archive/mod-git-20261021/stateaxis-prefix-cache-policy/snapshot/evidence/mmlu-pro-qwen3-8b-repeated-20261015/RESULT.json#L19-L67) 的 MMLU-Pro 性能子集每臂 40 请求，eager，最大长度 4,096、最多 16 序列、批 token 预算 8,192，输出长 64、到达率 inf，依次 OFF/ON、ON/OFF、OFF/ON，ON 命中 40,960 / 55,102 token，三组配对的输出吞吐变化中位数 +11.00%。换成 [Qwen3.5-35B-A3B align](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/ddc4f6a3290e447260fc8f6c03ea36d3ca514e23/archive/mod-git-20261021/stateaxis-prefix-cache-policy/snapshot/README.md#L28-L35)，200 条提示没有一对共享完整的 2,048-token 页，先做[分词审计](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/ddc4f6a3290e447260fc8f6c03ea36d3ca514e23/archive/mod-git-20261021/stateaxis-prefix-cache-policy/snapshot/evidence/mmlu-pro-qwen3.5-35b-boundary-20261016/README.md#L3-L24)。独立的 [StateAxis APC](https://vllm-hust.sage.org.ai/plugins.html#stateaxis-automatic-prefix-cache) 历史窗口只观察到插入和淘汰，命中为零。 |
| 复用哪一段 | [Materialization Arrival Control](https://vllm-hust.sage.org.ai/plugins.html#kv-materialization-arrival-control) | 分别统计整段回载、按块部分回载与重算。[MMLU-Pro 历史筛选](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/kv-arrival-guarded-retest-20261021/README.md#L16-L28)缺少复用锚点，200 次全选重算，只为各请求设置独立的 `cache_salt`。[48 请求复测](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/kv-arrival-guarded-retest-20261021/README.md#L89-L125)预热后不允许计时窗口内出现 Triton JIT miss，TP2、MTP2、FULL，固定 E24/R36、每卡 20 GiB State、8 GiB host，两臂均禁用 Torch 磁盘编译缓存，每臂输入 68,844、输出 12,288 token，两臂均零命中，原来的大幅收益未复现。不能据此评价部分复用。 |
| 旧事实会留下吗 | [SimLLM](https://github.com/vLLM-HUST/vllm-ascend-simllm-hust/blob/4cfb53d7dee6f1e956a5263b73e656832854185b/README.md#L40-L53) | Qwen3.5 的 `exact` 需完整源前缀和循环快照。默认近似策略 `tail_anchor` 在语义命中时[限制跳过长度](https://github.com/vLLM-HUST/vllm-ascend-simllm-hust/blob/4cfb53d7dee6f1e956a5263b73e656832854185b/src/vllm_ascend_simllm/patch/patch_model_runner.py#L400-L426)，[重置循环状态](https://github.com/vLLM-HUST/vllm-ascend-simllm-hust/blob/4cfb53d7dee6f1e956a5263b73e656832854185b/src/vllm_ascend_simllm/patch/patch_model_runner.py#L1532-L1547)并重算尾部。[单卡 910B3、35B-A3B W8A8](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/simllm-issue3-ttft-admission-20261102/README.md#L7-L38) 用 TP1、eager、页长 128、温度 0、回答上限 64，关原生 APC、分块 prefill 和思考，构造 16k 串行输入。第二轮新 wheel 的 8 个目标的 TTFT 中位数降 45.9%，其中 7 个返回旧答案，全组短答正确数从 12/12 降至 5/12。[复跑](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/simllm-issue3-ttft-admission-20261102/README.md#L78-L95)时记录改写位置。把门槛提到 8,192 token 只能拦短请求。 |

</details>

#### 切表与按头选页

**KVCompress 复现。** 从[宿主锁和校准步骤](https://github.com/vLLM-HUST/vllm-ascend-kvcompress-hust/blob/6434b05d018763830d9f119206b1b20f0a72cab1/README.md#L38-L62)准备匹配的 HUST 两仓、权重、页长与本地配置。按源码示例用 `scripts/set_env.sh run b0 -- vllm serve …`，再只切 `b1`。Qwen3.5-35B-A3B、TP2、BF16、128-token 页，先关 APC 和异步调度。[触发检查](https://github.com/vLLM-HUST/vllm-ascend-kvcompress-hust/blob/6434b05d018763830d9f119206b1b20f0a72cab1/docs/usage/serving.md#L39-L46)如下。

- TriAttention 先发短请求验连通，再用约 6,000-token 提示、`max_tokens=2048`。同一请求要有 `KV compression scheduler commit`、各 TP worker 的 `KV compression worker commit acknowledged` 和提交后的续写。检查所有 rank 的块表与源页延迟归还。
- AoH 改用[另一份配置](https://github.com/vLLM-HUST/vllm-ascend-kvcompress-hust/blob/6434b05d018763830d9f119206b1b20f0a72cab1/docs/usage/serving.md#L17-L25)与[采集开关](https://github.com/vLLM-HUST/vllm-ascend-kvcompress-hust/blob/6434b05d018763830d9f119206b1b20f0a72cab1/docs/usage/serving.md#L49-L58)，在有局部头的 rank 查 `AOH_PROFILE` 的 `logical_kv_bytes` 与 `dense_kv_bytes`。全局头对照或短输入可能相等。此法不发压缩提交，逻辑字节也不能作为 HBM 读流量。
- 验证实际触发后，按[负载指引](https://github.com/vLLM-HUST/vllm-ascend-kvcompress-hust/blob/6434b05d018763830d9f119206b1b20f0a72cab1/docs/benchmark/README.md#L5-L13)选 MMLU-Pro quick 200 题、五集 full 每臂 672 次求解，或定制 mixed 每臂 40 次。保存失败、超时、未判题和输出变化，三种口径分报。

<details>
<summary>KVCompress、PyramidKV 与 KNorm · 零提交时不能归因于压缩</summary>

| 状态决策 | 公开项目 | 对照重点 |
| --- | --- | --- |
| 何时能替换页表 | [KVCompress](https://github.com/vLLM-HUST/vllm-ascend-kvcompress-hust/blob/6434b05d018763830d9f119206b1b20f0a72cab1/README.md#L63-L77) · [宿主版本](https://github.com/vLLM-HUST/vllm-ascend-kvcompress-hust/blob/6434b05d018763830d9f119206b1b20f0a72cab1/requirements/ascend-host.json) | 默认 TriAttention 把选中的 KV 写入私有块，[接受输出并核对源块表后](https://github.com/vLLM-HUST/vllm-ascend-kvcompress-hust/blob/6434b05d018763830d9f119206b1b20f0a72cab1/src/vllm_ascend_kvcompress/runtime/scheduler.py#L301-L351)才切表，排队批次仍可能占用旧页。实验性 [AoH](https://github.com/vLLM-HUST/vllm-ascend-kvcompress-hust/blob/6434b05d018763830d9f119206b1b20f0a72cab1/docs/design/methods.md#L23-L39) 让全局头保留历史、局部头回收过期页，要求关闭 APC 和投机。分开记录语义位置、物理页与延迟释放，两种方法分别测量。 |
| 真的压缩了吗 | [PyramidKV](https://github.com/vLLM-HUST/vllm-ascend-pyramidkv-hust/blob/ea713133e92e8507b86c97212a18bdd9c8c917ed/src/vllm_ascend_pyramidkv/algorithm.py#L85-L109) · [KNorm](https://github.com/vLLM-HUST/vllm-hust-knorm/blob/446d103e31b5e32c6dfbb63c3f17c0b4c4691e17/HOST_CONTRACT.md#L11-L14) | 前者按层分配保留量。[rc2 单对实验](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/pyramidkv-rc2-longbench-20261201/README.md#L4-L50)用 0.4.0rc2.dev0、CANN 9.1.0、两张 910B2、Qwen3.5-35B-A3B BF16、TP2、图模式、MTP2，align 1368/beta-2、批量元数据，每 worker 预留 8 GiB。两臂各 411 请求，合成负载每格三组，一张卡有保活进程。全组 ON 有 327 次提交、654 次 TP 确认，但在并发 4、输入 1,024 token 时，输出吞吐升 29.25% 却零提交。输入增至 8,192 token 后，相对同长度基线，平均 TTFT 降 9.23%，平均 TPOT 升 9.28%，输出吞吐降 0.83%。8K、24K 在并发 1 和 4 下的吞吐均回退。[MMLU-Pro 70 题](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/pyramidkv-rc2-mmlu-20261201/README.md#L15-L32)两臂都零提交。KNorm 的 `import_only` 会在启用前拦截，等待块表替换复验。 |

</details>

<details>
<summary>Retrieval-DSA 的 Quest · CPU 对照、热槽驱逐与硬件测试的跳过条件</summary>

**Retrieval-DSA 的 Quest。** [公开版本 `6931c4a`](https://github.com/vLLM-HUST/vllm-hust-retrieval-DSA/blob/6931c4a2550182bd02b9be0aa62ce59db1a10dfb/README.md#L1-L18)在 prefill 仍看完整可见历史。decode 以旋转后 K 的逐维最小值、最大值为每个查询头[选至多预算减一的历史页](https://github.com/vLLM-HUST/vllm-hust-retrieval-DSA/blob/6931c4a2550182bd02b9be0aa62ce59db1a10dfb/src/hust_quest/cache.py#L8-L19)，另保留当前尾页。默认通用检索页为 16 个 token，每头预算 103 页，宿主块仍可为 128。先在仓库根目录和全新 Python 3.12 环境跑 CPU。

```bash
python3 -m pip install numpy==1.26.4
python3 -m pip install 'torch==2.10.0+cpu' --index-url https://download.pytorch.org/whl/cpu
OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 QUEST_TEST_DEVICE=cpu PYTHONPATH=src \
  python3 -B -m unittest discover -s tests -v
```

**CPU 复核。** 收集 29 项，通过 25 项，4 项 Ascend FIA / paged TND 测试跳过。[向量与标量对照](https://github.com/vLLM-HUST/vllm-hust-retrieval-DSA/blob/6931c4a2550182bd02b9be0aa62ce59db1a10dfb/tests/test_vector.py#L10-L24)在种子 117、257 个位置、2 组、每组 32 维、热槽数 0/1/4/16 下检查返回内容、槽归属和统计相同。再沿以下路径核对。

1. [每头可见量](https://github.com/vLLM-HUST/vllm-hust-retrieval-DSA/blob/6931c4a2550182bd02b9be0aa62ce59db1a10dfb/src/hust_quest/cache.py#L123-L137)用 `selected_tokens / dense_tokens`。同一 KV 组的头可选到相同页。[向量路径](https://github.com/vLLM-HUST/vllm-hust-retrieval-DSA/blob/6931c4a2550182bd02b9be0aa62ce59db1a10dfb/src/hust_quest/vector.py#L32-L58)先对组和页去重，核对 `unique = hits + misses` 与 `restore_bytes = misses × unit`。热槽不够时还要在覆盖前保留本步的命中页。用单独的 H2D trace 核实物理流量。
2. [通用 GQA 启动](https://github.com/vLLM-HUST/vllm-hust-retrieval-DSA/blob/6931c4a2550182bd02b9be0aa62ce59db1a10dfb/README.md#L29-L50)用 BF16、eager、runner V1、同步调度，禁用 APC、投机、量化 KV、连接器、PP 和 CP。[不兼容会拒绝挂接](https://github.com/vLLM-HUST/vllm-hust-retrieval-DSA/blob/6931c4a2550182bd02b9be0aa62ce59db1a10dfb/src/hust_quest/runtime.py#L168-L205)，结束与抢占时要丢弃历史。回到稠密基线要恢复原 worker、插件与环境再重启。
3. [混合模型另有脚本](https://github.com/vLLM-HUST/vllm-hust-retrieval-DSA/blob/6931c4a2550182bd02b9be0aa62ce59db1a10dfb/docs/ascend.md#L35-L47)。项目参考环境为 [910B3、CANN 9.1.0、PyTorch 2.10.0、torch-npu 2.10.0.post4，两个宿主均有本地改动](https://github.com/vLLM-HUST/vllm-hust-retrieval-DSA/blob/6931c4a2550182bd02b9be0aa62ce59db1a10dfb/docs/ascend.md#L1-L15)。具备该环境后，给两张空闲卡和 Qwen3.5-35B-A3B BF16 路径，运行 `bash scripts/run_ascend.sh "$MODEL_DIR" --qwen35 --length 32768 --steps 32 --rounds 3 --batch 1 --tp 2`。在[三臂结果](https://github.com/vLLM-HUST/vllm-hust-retrieval-DSA/blob/6931c4a2550182bd02b9be0aa62ce59db1a10dfb/scripts/run_ascend.sh#L40-L47)先对齐 dense 和 full 的全历史续写，再对比 quest 和 full 的页数、每步耗时、输出差异与任务得分。此处不主张固定栈能直接加载该插件。

</details>

#### 冷热分层与请求调度

定位跨层慢请求，分别记「决定写入、实际写完、进入候选、真正读回、设备可用、首次消费」的时刻。未读盘的输出分叉仍应归入同一批次，检查批形、重算、切分与数值路径。

**KV Tiering 的三段验收。** [`78b7367` 的可移植测试](https://github.com/vLLM-HUST/vllm-hust-kv-tiering/blob/78b73679bc80a942737724354b51bffc28843255/README.md#L94-L114)可在独立的 Python 3.12 环境运行。进入仓库根目录，保留跳过原因。

```bash
python3 -m pip install pytest==9.2.0
unset VLLM_KV_TIERING_RUN_NPU_TESTS
PYTHONPATH=src python3 -B -m pytest -q -rs -p no:cacheprovider tests -m 'not host and not npu'
```

**第一段，CPU 复核。** 188 项通过，另有 34 个子测试通过，4 个模块因未装 torch 或匹配的 vLLM 而跳过。看[分段 prefill 仍累计单请求写预算](https://github.com/vLLM-HUST/vllm-hust-kv-tiering/blob/78b73679bc80a942737724354b51bffc28843255/tests/test_policy.py#L116-L141)、[共享前缀等最后一个会话释放](https://github.com/vLLM-HUST/vllm-hust-kv-tiering/blob/78b73679bc80a942737724354b51bffc28843255/tests/test_lifecycle_state.py#L176-L203)、[部分提交与同步都失败时保留视图和作业](https://github.com/vLLM-HUST/vllm-hust-kv-tiering/blob/78b73679bc80a942737724354b51bffc28843255/tests/test_async_worker_safety.py#L305-L331)、[跨进程租约保护和删除后禁止重新发布](https://github.com/vLLM-HUST/vllm-hust-kv-tiering/blob/78b73679bc80a942737724354b51bffc28843255/tests/test_segment_store_safety.py#L374-L419)。其中异步事件由夹具模拟。

<details>
<summary>KV Tiering · 两层和三层配置，如何确认读盘且状态完整</summary>

**第二段，两层。** 核对[宿主提交和补丁](https://github.com/vLLM-HUST/vllm-hust-kv-tiering/blob/78b73679bc80a942737724354b51bffc28843255/README.md#L54-L80)，安装插件不会自动打补丁。按[准备与回放](https://github.com/vLLM-HUST/vllm-hust-kv-tiering/blob/78b73679bc80a942737724354b51bffc28843255/docs/reproduction.zh-CN.md#L60-L120)先跑 Native，再加 `--kv-transfer-config "$(cat examples/swe-prefix-replay.json)"`。[双 910B2、TP2、CANN 9.1.0](https://github.com/vLLM-HUST/vllm-hust-kv-tiering/blob/78b73679bc80a942737724354b51bffc28843255/docs/reproduction.zh-CN.md#L11-L29)、Qwen3.5-35B-A3B BF16、eager、APC 开、异步调度、无 MTP，用同一 `plan.json` 跑 `scripts/replay_swe.py`。每轮等全部完成，下一轮沿用录制历史，最多 128 并发，温度 0，忽略 EOS，固定输出 32。对照[14 GiB CPU 总预算](https://github.com/vLLM-HUST/vllm-hust-kv-tiering/blob/78b73679bc80a942737724354b51bffc28843255/docs/reproduction.zh-CN.md#L123-L136)、单请求 64 MiB 新写入上限、600 秒工作集和 HBM 0.8/0.6 水位，统计因容量拒绝的请求与实际补算。这组不开文件层，也未测工具任务解决率。项目还标注[原始大附件待公开](https://github.com/vLLM-HUST/vllm-hust-kv-tiering/blob/78b73679bc80a942737724354b51bffc28843255/docs/evaluation-index.zh-CN.md#L20-L36)。
**第三段，三层。** 匹配宿主先执行 `python3 -m pytest -q -rs tests/test_connector_policy_contract.py -k complete_spec_manager_fs_promotion_roundtrip`。整模另用 [pressure-tiering.json](https://github.com/vLLM-HUST/vllm-hust-kv-tiering/blob/78b73679bc80a942737724354b51bffc28843255/examples/pressure-tiering.json) 配独立文件目录，CPU 1 GiB、文件 64 GiB。仅将 `secondary_tiers` 改成空列表做对照。选含确定答案的长前缀，确认同一组的文件写完、HBM 与 CPU 都已驱逐，再重访。按[三层验收](https://github.com/vLLM-HUST/vllm-hust-kv-tiering/blob/78b73679bc80a942737724354b51bffc28843255/docs/reproduction.zh-CN.md#L138-L164)查文件完成读取、CPU → NPU 恢复、真实跳过长度和续写输出。

</details>

<details>
<summary>按成本和正确性选对照 · SuperLoad、BidKV、PegaFlow 与 KV Controller</summary>

[BidKV 的 Ascend 适配仓库](https://github.com/vLLM-HUST/vllm-ascend-hust-bidkv)已于 2026-07-24 归档。下文的 `5ee8025` 是历史快照。核对[上游抢占策略](../../communities/research-labs.md#排队与显存)时，请分开记录上游版本和适配版本。

| 状态决策 | 公开项目 | 对照重点 |
| --- | --- | --- |
| 哪些冷块值得写 | [KV Tiering](https://github.com/vLLM-HUST/vllm-hust-kv-tiering/blob/78b73679bc80a942737724354b51bffc28843255/src/vllm_hust_kv_tiering/policy.py#L187-L233) · [Mapped KV Offload](https://vllm-hust.sage.org.ai/plugins.html#ascend-mapped-kv-offload) | KV Tiering 用高低水位控制卸载。启用成本估计时，若 `复用概率 × (重算耗时 − 恢复耗时) ≤ 安全系数 × 写入耗时`，则拒绝写入。[混合模型依赖指定宿主补丁](https://github.com/vLLM-HUST/vllm-hust-kv-tiering/blob/78b73679bc80a942737724354b51bffc28843255/README.md#L56-L65)，需验证 attention 与 GDN 整组回读。映射主存包仅可发现和检查。 |
| 读回快，续写也对吗 | [SuperLoad](https://vllm-hust.sage.org.ai/plugins.html#superload) · [写回对照](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/superload-q35-writeback-20261218/README.md#L3-L32) | 固定写入筛选，再拆存储读取和 H2D。[预建快照回放](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/superload-q35-sharegpt-20261221/README.md#L3-L28)在双 910B2、Qwen3.5-35B-A3B BF16、TP2、eager、Ascend 插件 0.23 上比较 SuperLoad 0.8.0 与 LMCache 0.5.9。Longhorn ext4 直读，排除建库与 4 条预热。SuperLoad 每卡 3 × 28 MiB 暂存，LMCache MP 用文件 L2、4 GiB L1、在途上限 168 MiB。单轮 24 对 ShareGPT 请求，每波 2 × 2,048 + 2 × 6,144 前缀，各加 64 个源 token 后贪心生成 16 个，TTFT P95 分别为 1.66 和 1.99 秒，首 token 一致 24/24，[完整 16 token 一致 18/24](https://github.com/KimmoZAG/SuperLoad/blob/7b6b244fdb15bda033c3ef20e68abbd2a3981a70/macro/results/qwen35-tp2+sharegpt/audit.json)。[另一组加盐对照](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/superload-q35-decode-20261220/README.md#L3-L17)为两轮 64 输入、并发 8，29 对分叉有 27 对的目标请求没读盘，复查时也要保留同批重算请求。 |
| 空间紧张时暂停谁 | [BidKV](https://vllm-hust.sage.org.ai/plugins.html#bidkv) · [PegaFlow](https://vllm-hust.sage.org.ai/plugins.html#pegaflow-vllm-connectors) | [Ascend 版公开选择器](https://github.com/vLLM-HUST/vllm-ascend-hust-bidkv/blob/5ee80256d263d58b1e512d9d436d47e9bac564ba/vllm_ascend_bidkv/selector.py#L572-L604)按已算 token 估计释放量，结合完成度与抢占历史排序。核对最后一个引用归还的物理页。[冻结 R10 的原生压力测试](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/website-publication/data/r10-parallel-components-20261124/summary.json#L278-L299)在 910B2、Qwen3.5-35B-A3B BF16、TP2、89 块、并发 8 下跑完 24 请求，两次占满仍零抢占，候选未启动。另看 [PegaFlow 2P2D 原型](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/pegaflow-restore-causal-20261110/MODEL-RERUN-20261111.md#L5-L25)，两个 128 MiB 锁页槽在完成事件后才能复用。两机四卡 910B2、Qwen2.5-14B-Instruct-1M-plainrope BF16、每实例 TP1、两仓 0.23、CANN 9.1、FULL_DECODE_ONLY、APC 128-token 页、每实例 24 GiB CPU 池，跨机 RDMA，P 保存完成再提交 D，固定历史和会话依赖、泊松名义速率 3 请求/秒、种子 17 的[六组回放](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/pegaflow-restore-causal-20261110/MODEL-RERUN-20261111.md#L29-L77)全部完成，六会话压力下单次原生恢复仍可达 128 秒。 |
| 工具返回前能准备什么 | [KV Controller](https://vllm-hust.sage.org.ai/plugins.html#kv-controller) | [24-program SWE-smith](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/kv-controller-swe-smith-20261114/README.md#L3-L43) 用双 RTX A6000、两个 Qwen2.5-0.5B-Instruct 副本，24 个程序同时到达，每臂 437 次前台调用。与简单后台重算相比，选择性预热在两次对照中分别缩短整批时间 1.51% 和 2.07%。另换 TokenCake 调度与 CPU 保存，含后台的 prefill token 分别减少 20.41% 和 23.86%，整批反而慢 8.36% 和 16.37%。要看最后完成的程序。 |
| 状态正确性与驻留布局 | [Request State Correction](https://vllm-hust.sage.org.ai/plugins.html#hust-m01-correction)、[Packed Pinned-Host State](https://vllm-hust.sage.org.ai/plugins.html#hust-joint-packed)、[Guarded Progress Copy](https://vllm-hust.sage.org.ai/plugins.html#guarded-progress-async)、[State FA Page Copy](https://vllm-hust.sage.org.ai/plugins.html#state-page-copy) | 按历史项目卡，r6 管理请求快照与锁页主存分配，r8 约束异步 H2D 源所有权，R9 适配页复制。核对源缓冲何时允许重用和同前缀续写一致性，组合验收无法给出各 MOD 独立收益。 |

</details>

<details>
<summary>Accepted Token State Fusion · 组件变快与整模答对数下降</summary>

**接受的 token 何时能发布。** [Accepted Token State Fusion](https://github.com/vLLM-HUST/vllm-hust-accepted-state-fusion/blob/dbf0232c63c5c82b7a923f4b45260851f3fbcbae/README.md#L1-L31)只在既有 H2D 之后融合活跃行重排、接受计数写回和尾部填充。**CPU 复核**在该仓运行 `python3 -B -m unittest discover -s tests -v`，通过 4 个[构建器检查](https://github.com/vLLM-HUST/vllm-hust-accepted-state-fusion/blob/dbf0232c63c5c82b7a923f4b45260851f3fbcbae/tests/test_builder.py#L15-L54)，覆盖源文件不匹配时禁止生成。它们没有执行 Triton 内核。

- [项目方组件记录](https://github.com/vLLM-HUST/vllm-hust-accepted-state-fusion/blob/dbf0232c63c5c82b7a923f4b45260851f3fbcbae/evidence/summary.json#L23-L56)有 144 组 CPU 一致性用例，910B2 上 7 个形状各做 3 次图正确性回放。取 8 个活跃行，eager 同步完成时间从 162.89 降至 69.22 μs，图内事件间隔仅从 18.74 降至 18.18 μs。
- [同卡整模筛选](https://github.com/vLLM-HUST/vllm-hust-accepted-state-fusion/blob/dbf0232c63c5c82b7a923f4b45260851f3fbcbae/evidence/summary.json#L58-L130)用 R10 2026.11.21.10、Qwen3.5-35B-A3B BF16、双 910B2 TP2、E36/R54、FULL、MTP2。两 rank 的预热都须见 `R10_RESEARCH_ACCEPTED_STATE_PUBLICATION`。首次候选因封存后缺内核缓存失败，补缓存重跑，复用对照，不计启动。十题输出量从 28,592 降至 25,888，吞吐降 6.39%，P95 TPOT 升 3.22%，答对 10 → 6。两轮原生分别答对 7 和 10，存在波动。该版本筛选失败、默认关闭，缺匹配宿主时止于构建器检查。

</details>

<details>
<summary>vLLM-HUST 原对照表 · 核对扩展前的宿主与负结果</summary>

**vLLM-HUST · 从一次复用追到输出**

| 状态决策 | 公开项目 | 对照重点 |
| --- | --- | --- |
| 前缀够长吗 | [StateAxis Prefix Cache Policy](https://github.com/vLLM-HUST/stateaxis-prefix-cache-policy/blob/1a6cc368774e0403d864db49721265877f2d4a9e/README.md#L5-L17) | 由 Extension Manager 显式切换原生 APC。[单卡 910B2、Qwen3-8B](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/ddc4f6a3290e447260fc8f6c03ea36d3ca514e23/archive/mod-git-20261021/stateaxis-prefix-cache-policy/snapshot/evidence/mmlu-pro-qwen3-8b-repeated-20261015/RESULT.json#L19-L67) 的 MMLU-Pro 性能子集每臂 40 请求，ON 命中 40,960 / 55,102 token，三组配对的输出吞吐变化中位数 +11.00%。换成 [Qwen3.5-35B-A3B align](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/ddc4f6a3290e447260fc8f6c03ea36d3ca514e23/archive/mod-git-20261021/stateaxis-prefix-cache-policy/snapshot/README.md#L28-L35)，200 条提示没有一对共享完整的 2,048-token 页，先做[分词审计](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/ddc4f6a3290e447260fc8f6c03ea36d3ca514e23/archive/mod-git-20261021/stateaxis-prefix-cache-policy/snapshot/evidence/mmlu-pro-qwen3.5-35b-boundary-20261016/README.md#L3-L24)。独立的 [StateAxis APC](https://vllm-hust.sage.org.ai/plugins.html#stateaxis-automatic-prefix-cache) 历史窗口只观察到插入和淘汰，命中为零。 |
| 复用哪一段 | [Materialization Arrival Control](https://vllm-hust.sage.org.ai/plugins.html#kv-materialization-arrival-control) | 分别统计整段回载、按块部分回载与重算。[MMLU-Pro 历史筛选](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/kv-arrival-guarded-retest-20261021/README.md#L16-L28)缺少复用锚点，200 次全选重算，只为各请求设置独立的 `cache_salt`。[48 请求复测](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/kv-arrival-guarded-retest-20261021/README.md#L89-L125)预热后不允许计时窗口内出现 Triton JIT miss，两臂均零命中，原来的大幅收益未复现。不能据此评价部分复用。 |
| 旧事实会留下吗 | [SimLLM](https://github.com/vLLM-HUST/vllm-ascend-simllm-hust/blob/4cfb53d7dee6f1e956a5263b73e656832854185b/README.md#L40-L53) | Qwen3.5 的 `exact` 需完整源前缀和循环快照。默认近似策略 `tail_anchor` 在语义命中时[限制跳过长度](https://github.com/vLLM-HUST/vllm-ascend-simllm-hust/blob/4cfb53d7dee6f1e956a5263b73e656832854185b/src/vllm_ascend_simllm/patch/patch_model_runner.py#L400-L426)，[重置循环状态](https://github.com/vLLM-HUST/vllm-ascend-simllm-hust/blob/4cfb53d7dee6f1e956a5263b73e656832854185b/src/vllm_ascend_simllm/patch/patch_model_runner.py#L1532-L1547)并重算尾部。[单卡 910B3、35B-A3B W8A8](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/simllm-issue3-ttft-admission-20261102/README.md#L7-L38) 关闭原生 APC，构造 16k 串行输入，8 个目标的 TTFT 中位数降 45.9%，其中 7 个返回旧答案，全组短答正确数从 12/12 降至 5/12。[复跑](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/simllm-issue3-ttft-admission-20261102/README.md#L78-L95)时记录改写位置。把门槛提到 8,192 token 只能拦短请求。 |
| 真的压缩了吗 | [PyramidKV](https://github.com/vLLM-HUST/vllm-ascend-pyramidkv-hust/blob/ea713133e92e8507b86c97212a18bdd9c8c917ed/src/vllm_ascend_pyramidkv/algorithm.py#L85-L109) · [KNorm](https://github.com/vLLM-HUST/vllm-hust-knorm/blob/446d103e31b5e32c6dfbb63c3f17c0b4c4691e17/HOST_CONTRACT.md#L11-L14) | 前者按层分配保留量。[rc2 单对实验](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/pyramidkv-rc2-longbench-20261201/README.md#L4-L50)用两张 910B2、Qwen3.5-35B-A3B BF16、TP2、图模式、MTP2，每 worker 预留 8 GiB。全组 ON 有 327 次提交、654 次 TP 确认，但在并发 4、输入 1,024 token 时，输出吞吐升 29.25% 却零提交。输入增至 8,192 token 后，相对同长度基线，平均 TTFT 降 9.23%，平均 TPOT 升 9.28%。[MMLU-Pro 70 题](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/pyramidkv-rc2-mmlu-20261201/README.md#L15-L32)两臂都零提交。KNorm 的 `import_only` 会在启用前拦截，等待块表替换复验。 |
| 读回快，续写也对吗 | [SuperLoad](https://vllm-hust.sage.org.ai/plugins.html#superload) · [写回对照](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/superload-q35-writeback-20261218/README.md#L3-L32) | 固定写入筛选，再拆存储读取和 H2D。[预建快照回放](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/superload-q35-sharegpt-20261221/README.md#L3-L28)在双 910B2、Qwen3.5-35B-A3B BF16、TP2、eager、Ascend 插件 0.23 上比较 SuperLoad 0.8.0 与 LMCache 0.5.9。单轮 24 对 ShareGPT 请求，TTFT P95 分别为 1.66 和 1.99 秒，首 token 一致 24/24，[完整 16 token 一致 18/24](https://github.com/KimmoZAG/SuperLoad/blob/7b6b244fdb15bda033c3ef20e68abbd2a3981a70/macro/results/qwen35-tp2+sharegpt/audit.json)。[另一组加盐对照](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/superload-q35-decode-20261220/README.md#L3-L17)中，29 对分叉有 27 对的目标请求没读盘，复查时也要保留同批重算请求。 |
| 空间紧张时暂停谁 | [BidKV](https://vllm-hust.sage.org.ai/plugins.html#bidkv) · [PegaFlow](https://vllm-hust.sage.org.ai/plugins.html#pegaflow-vllm-connectors) | [Ascend 版公开选择器](https://github.com/vLLM-HUST/vllm-ascend-hust-bidkv/blob/5ee80256d263d58b1e512d9d436d47e9bac564ba/vllm_ascend_bidkv/selector.py#L572-L604)按已算 token 估计释放量，结合完成度与抢占历史排序。核对最后一个引用归还的物理页。另看 [PegaFlow 2P2D 原型](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/pegaflow-restore-causal-20261110/MODEL-RERUN-20261111.md#L5-L25)，两个 128 MiB 锁页槽在完成事件后才能复用。四卡 910B2、Qwen2.5-14B 变体的[六组回放](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/pegaflow-restore-causal-20261110/MODEL-RERUN-20261111.md#L29-L77)全部完成，六会话压力下单次原生恢复仍可达 128 秒。 |
| 工具返回前能准备什么 | [KV Controller](https://vllm-hust.sage.org.ai/plugins.html#kv-controller) | [24-program SWE-smith](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/kv-controller-swe-smith-20261114/README.md#L3-L43) 用双 RTX A6000、两个 Qwen2.5-0.5B 副本。与简单后台重算相比，选择性预热在两次对照中分别缩短整批时间 1.51% 和 2.07%。另换 TokenCake 调度与 CPU 保存，含后台的 prefill token 分别减少 20.41% 和 23.86%，整批反而慢 8.36% 和 16.37%。要看最后完成的程序。 |
| 状态正确性与驻留布局 | [Request State Correction](https://vllm-hust.sage.org.ai/plugins.html#hust-m01-correction)、[Packed Pinned-Host State](https://vllm-hust.sage.org.ai/plugins.html#hust-joint-packed)、[Guarded Progress Copy](https://vllm-hust.sage.org.ai/plugins.html#guarded-progress-async)、[State FA Page Copy](https://vllm-hust.sage.org.ai/plugins.html#state-page-copy) | r6 管理请求快照与锁页主存分配，r8 约束异步 H2D 源所有权，R9 适配页复制。核对源缓冲何时允许重用和同前缀续写一致性，组合验收无法给出各 MOD 独立收益。 |

</details>

### IntelliStream 的状态生命周期

用 [SAGE 的恢复问题](https://workbench.sage.org.ai/#/topics/kv-eviction?view=analysis&problem=recovery)拆开保护、抢占和回读。下面的公开仓库通过 Extension Manager 绑定 StateAxis 宿主。历史设备对照只说明当时的候选，当前的配置检查和计数不能替代设备对照。

<details>
<summary>仅检查配置 · 三份清单、约束和非法开关的拒绝</summary>

**CPU 先验配置。** 在同一新目录并排检出 [Session Lifecycle](https://github.com/intellistream/stateaxis-session-lifecycle/blob/8d5098fb07a1621d1562e135a9ef7eaa7da185bb/src/stateaxis_session_lifecycle/__init__.py#L10-L30)、[Incremental Eviction](https://github.com/intellistream/stateaxis-incremental-eviction/blob/687f01faec29979a8299c5791ca07ab494c816bc/src/stateaxis_incremental_eviction/__init__.py#L10-L29) 和 [Typed Hybrid State Groups](https://github.com/intellistream/stateaxis-typed-hybrid-state-groups/blob/d8d1c6c807aa9e898cfff7773e815d94d9b703e8/src/stateaxis_typed_hybrid_state_groups/__init__.py#L10-L53)，目录名取各仓原名，提交取链接中的 SHA。下列检查只依赖三份仓库的 `src/` 和根目录的 `RESEARCH_MANIFEST.json`，在父目录执行。

```bash
PYTHONPATH=stateaxis-session-lifecycle/src:stateaxis-incremental-eviction/src:stateaxis-typed-hybrid-state-groups/src \
  python3 -B - <<'PY'
from dataclasses import replace
from hashlib import sha256
from importlib import import_module
import json
from pathlib import Path

for name, key in [("session_lifecycle", "generation_bound"),
                  ("incremental_eviction", "single_victim_only"),
                  ("typed_hybrid_state_groups", "atomic_cohort_publication")]:
    root = Path("stateaxis-" + name.replace("_", "-"))
    module = import_module("stateaxis_" + name)
    path = Path(module.__file__).with_name("vllm-hust-extension-v0.3.json")
    meta = json.loads(path.read_text())
    digest = sha256((root / "RESEARCH_MANIFEST.json").read_bytes()).hexdigest()
    assert meta["activation"]["additional_config"]["stateaxis_mod"]["manifest_sha256"] == digest
    cfg = getattr(module, name)()
    assert getattr(cfg, key) is True
    try:
        replace(cfg, **{key: False})
    except ValueError:
        print(name, key, "拒绝修改")
    else:
        raise AssertionError(key)
PY
```

**CPU 复核。** 三份包清单的摘要一致性校验通过，各自将代际约束、单目标驱逐、成组原子发布改为假均被拒绝。只验证了 Python 配置。继续验证时，分别保留下面三类记录。

</details>

1. **选择。** 在 Incremental Eviction 根目录运行 `cargo test --manifest-path native/Cargo.toml --lib`。用[全排序参考](https://github.com/intellistream/stateaxis-incremental-eviction/blob/687f01faec29979a8299c5791ca07ab494c816bc/native/src/lib.rs#L279-L328)对照淘汰次序。把异代、持有租约、正在搬运、受保护的状态分别放入候选，观察何时不可选、何时需要全排序。
2. **准入。** 在装有对应 Extension Manager 和 MOD 的宿主，进入 Typed Hybrid 仓，[依次执行 check 与 plan](https://github.com/intellistream/stateaxis-typed-hybrid-state-groups/blob/d8d1c6c807aa9e898cfff7773e815d94d9b703e8/README.md#L16-L37)。禁用扩展再查，计划关闭时真实释放与复用应拒绝启动。单独设置计划摘要不构成授权。
3. **执行。** 建立同根双分支，先关闭其一，再给存活分支加容量压力、取消并重试。按会话、代际、持有者与组记录借出、发布、恢复、最终释放。原前缀和新分支各验一次续写。注入旧代回执或缺少一个状态组时，检查是否错误归还或发布半套状态。

<details>
<summary>宿主实测与限制 · 驱逐、预取等待、抢占损失与原子发布</summary>

| 状态决策 | 公开实现与验证入口 | 能从记录读出什么 |
| --- | --- | --- |
| 谁还能引用会话根 | [Session Lifecycle](https://github.com/intellistream/stateaxis-session-lifecycle/blob/8d5098fb07a1621d1562e135a9ef7eaa7da185bb/RESEARCH_MANIFEST.json#L5-L19) · [R3c 对照](https://github.com/intellistream/stateaxis-session-lifecycle/blob/8d5098fb07a1621d1562e135a9ef7eaa7da185bb/evidence/issue11-session-pressure-20260815-r3/RESULT.md) | 按代际跟踪持有者，最后一个持有者关闭后才回收共享状态，压力下允许打破软保护。910B2、Qwen2.5-14B BF16、17 个状态槽、256 个物理块，每臂三轮新进程。两组每轮都按 19 个逻辑操作计算吞吐。仅对照组出现的 `409 StaleState` 计入墙钟时间，不另计一次操作。补算的提示 token 从 12 降到 0，TTFT P99 却从 63.965 升至 65.091 ms。 |
| 驱逐选择快了多少 | [Incremental Eviction](https://github.com/intellistream/stateaxis-incremental-eviction/blob/687f01faec29979a8299c5791ca07ab494c816bc/evidence/bitmap-dynamic-age-crossover-kunpeng920-20261010/README.md#L6-L27) · [三对在线实验](https://github.com/intellistream/stateaxis-incremental-eviction/blob/687f01faec29979a8299c5791ca07ab494c816bc/evidence/qwen25-7b-matched-real-npu-20261010/README.md#L11-L65) | 在鲲鹏 920 上从 17 个状态中选一个，动态分值为 `value_density / sqrt(max(age_seconds, 1))`，三进程每格各 20,000 次。选择耗时 P50 从全排序的 600 ns 降到位图索引的 300 ns。选 4 或 8 个时变慢，选多个或超过 64 个状态时退回全排序。单卡 910B2、Qwen2.5-7B-Instruct BF16、64 个串行请求，每轮启用时实际选择 47 次且零回退，输出一致，三对吞吐变化 −1.276%、+0.005%、+3.257%，方向不稳定。 |
| 谁承担重算 | [Preemption Recompute](https://github.com/intellistream/stateaxis-preemption-recompute/blob/4402c6567d50105192b881916d0ed9edc3f0485b/evidence/ISSUE57_PREEMPTION_RECOMPUTE_CLOSURE_20260815.md#L45-L78) | Qwen2.5-14B BF16，0.23.0rc1，2,177-token 提示、保留 16 个状态，17 槽、320 块、调度批量 1。长请求输出 32 个，四条短请求各输出 1 个，共同争用剩余槽。[首轮 256 块不足](https://github.com/intellistream/stateaxis-preemption-recompute/blob/4402c6567d50105192b881916d0ed9edc3f0485b/evidence/ISSUE57_PREEMPTION_RECOMPUTE_CLOSURE_20260815.md#L32-L53)，17 × 18 = 306，未完成，排除。对照关抢占。三次对照中，实验组每轮抢占并恢复一次，重算 2,178 token。短请求 TTFT P50 降 55.78%，长请求停留时间升 113.38%。只看整批墙钟会漏掉受损请求。 |
| 预取有多少重叠 | [Host Tier Residency](https://github.com/intellistream/stateaxis-host-tier-residency/blob/d8f28487f5cf8d76b70991991eb8fd30d70dc920/README.md#L16-L29) · [Async KV Transfer](https://vllm-hust.sage.org.ai/plugins.html#stateaxis-async-kv-transfer) | 旧版单 worker、910B2、Qwen2.5-14B 的[一对实验](https://github.com/intellistream/stateaxis-host-tier-residency/blob/d8f28487f5cf8d76b70991991eb8fd30d70dc920/evidence/ISSUE9_HOST_TIER_PREFETCH_CLOSURE_20260815.md#L38-L62)用 0.23 镜像，每臂一个新进程。实验组预取申请、应用、回退为 1/1/0，同步执行批次挡在恢复前，预取排队 570.013 ms，H2D 只用 3.684 ms，主机命中墙钟从 596.474 增至 631.609 ms。另一项[冻结 R5 异步组件](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/archive/mod-git-20261021/stateaxis-async-kv-transfer/snapshot/README.md#L21-L38)用单 910B2、Qwen2.5-14B BF16、每臂三个新进程，实验组 [3/3 出现设备重叠](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/7aa7cdd3afe0d99fcd6c206986ef0b71aae2e278/archive/mod-git-20261021/stateaxis-async-kv-transfer/snapshot/evidence/issue76-async-transfer-20260815-r5/result.json#L1-L63)，主机命中 P50 从 592.597 降至 333.716 ms。它不能抵销前一负例，0.2.0 和在线服务仍待复测。 |
| 哪些状态必须一起发布 | [Typed Hybrid State Groups](https://github.com/intellistream/stateaxis-typed-hybrid-state-groups/blob/d8d1c6c807aa9e898cfff7773e815d94d9b703e8/RESEARCH_MANIFEST.json#L6-L46) · [Workflow Disaggregated Residency](https://github.com/intellistream/stateaxis-workflow-disaggregated-residency/blob/786dcfeebec2652b537d0f09544fc20e952d35e7/README.md#L10-L16) | 前者把 Qwen3.8 的 48 层循环状态与 16 层完整 KV 共同准入、原子发布，分别写时复制与只读共享。[TP4 验证](https://github.com/intellistream/stateaxis-typed-hybrid-state-groups/blob/d8d1c6c807aa9e898cfff7773e815d94d9b703e8/evidence/hystatebench-current-blocker-20261013/README.md#L3-L28)因版本标识不匹配在设备准入前中止，且只有两张空闲卡。后者 v0.2 只评估远端候选并恢复本地已校验状态，没有跨机搬运。 |
| 真正少读了多少 | [Shared Prefix Attention](https://github.com/intellistream/stateaxis-shared-prefix-attention/blob/59609808185acc659d1f3b84c4920e8f6140b149/README.md#L8-L20) · [Identity-bound INT8 KV](https://github.com/intellistream/stateaxis-identity-bound-int8-kv/blob/cd13f29ed74577a5708e04c92fc68e916d8d1d41/README.md#L8-L21) | 前者只统计同代、等长、128-token 边界的共享候选，仍走普通分页注意力。后者只估算含尺度的字节，BF16 仍是实际状态。历史共享内核在配对计时中未通过正确性检查，INT8 整模贪心输出也有差异。候选计数和预计字节均不能代替 HBM 实测。 |

</details>

<details>
<summary>IntelliStream 原对照表 · 核对状态与驻留条件</summary>

**IntelliStream · StateAxis 把哪些状态留到了下一轮？**

| 状态决策 | 公开实现与验证入口 | 能从记录读出什么 |
| --- | --- | --- |
| 谁还能引用会话根 | [Session Lifecycle](https://github.com/intellistream/stateaxis-session-lifecycle/blob/8d5098fb07a1621d1562e135a9ef7eaa7da185bb/RESEARCH_MANIFEST.json#L5-L19) · [R3c 对照](https://github.com/intellistream/stateaxis-session-lifecycle/blob/8d5098fb07a1621d1562e135a9ef7eaa7da185bb/evidence/issue11-session-pressure-20260815-r3/RESULT.md) | 按代际跟踪持有者，最后一个持有者关闭后才回收共享状态，压力下允许打破软保护。910B2、Qwen2.5-14B BF16、17 个状态槽，每臂三轮。两组每轮都按 19 个逻辑操作计算吞吐。仅对照组出现的 `409 StaleState` 计入墙钟时间，不另计一次操作。补算的提示 token 从 12 降到 0，TTFT P99 却从 63.965 升至 65.091 ms。 |
| 驱逐选择快了多少 | [Incremental Eviction](https://github.com/intellistream/stateaxis-incremental-eviction/blob/687f01faec29979a8299c5791ca07ab494c816bc/evidence/bitmap-dynamic-age-crossover-kunpeng920-20261010/README.md#L6-L27) · [三对在线实验](https://github.com/intellistream/stateaxis-incremental-eviction/blob/687f01faec29979a8299c5791ca07ab494c816bc/evidence/qwen25-7b-matched-real-npu-20261010/README.md#L11-L65) | 在鲲鹏 920 上从 17 个状态中选一个，动态打分下选择耗时 P50 从全排序的 600 ns 降到位图索引的 300 ns。选多个或超过 64 个状态时退回全排序。单卡 910B2、Qwen2.5-7B-Instruct BF16、64 个串行请求，每轮启用时实际选择 47 次且零回退，输出一致，三对吞吐变化 −1.276%、+0.005%、+3.257%，方向不稳定。 |
| 谁承担重算 | [Preemption Recompute](https://github.com/intellistream/stateaxis-preemption-recompute/blob/4402c6567d50105192b881916d0ed9edc3f0485b/evidence/ISSUE57_PREEMPTION_RECOMPUTE_CLOSURE_20260815.md#L45-L78) | Qwen2.5-14B BF16，一条长请求与四条短请求争用剩余状态槽。三次对照中，实验组每轮抢占并恢复一次，重算 2,178 token。短请求 TTFT P50 降 55.78%，长请求停留时间升 113.38%。只看整批墙钟会漏掉受损请求。 |
| 预取有多少重叠 | [Host Tier Residency](https://github.com/intellistream/stateaxis-host-tier-residency/blob/d8f28487f5cf8d76b70991991eb8fd30d70dc920/README.md#L16-L29) · [Async KV Transfer](https://vllm-hust.sage.org.ai/plugins.html#stateaxis-async-kv-transfer) | 旧版单 worker、910B2、Qwen2.5-14B 的[一对实验](https://github.com/intellistream/stateaxis-host-tier-residency/blob/d8f28487f5cf8d76b70991991eb8fd30d70dc920/evidence/ISSUE9_HOST_TIER_PREFETCH_CLOSURE_20260815.md#L38-L62)中，预取排队 570.013 ms，H2D 只用 3.684 ms，主机命中墙钟从 596.474 增至 631.609 ms。异步组件另测了 H2D 与计算重叠，仍需复测在线墙钟。 |
| 哪些状态必须一起发布 | [Typed Hybrid State Groups](https://github.com/intellistream/stateaxis-typed-hybrid-state-groups/blob/d8d1c6c807aa9e898cfff7773e815d94d9b703e8/RESEARCH_MANIFEST.json#L6-L46) · [Workflow Disaggregated Residency](https://github.com/intellistream/stateaxis-workflow-disaggregated-residency/blob/786dcfeebec2652b537d0f09544fc20e952d35e7/README.md#L10-L16) | 前者把 Qwen3.8 的 48 层循环状态与 16 层完整 KV 共同准入、原子发布，分别写时复制与只读共享。[TP4 验证](https://github.com/intellistream/stateaxis-typed-hybrid-state-groups/blob/d8d1c6c807aa9e898cfff7773e815d94d9b703e8/evidence/hystatebench-current-blocker-20261013/README.md#L3-L28)因版本标识不匹配在设备准入前中止。后者 v0.2 只评估远端候选并恢复本地已校验状态，没有跨机搬运。 |

</details>

### 复核入口

<details>
<summary>跨专题案例 · 闭环负载、GDN 回退和 TailGuard 的带宽上限</summary>

**复核入口 · 先固定复用机会，再看是否真的少搬了数据**

- **会话与共享前缀。** [评测专题](../benchmarking-analysis/platform.md#组织资源--公开-mod)中的 [SWE Prefix Reuse](https://github.com/vLLM-HUST/swe-prefix-reuse/blob/ef43ced21e870e2faa1122f89f831ddf39443bf6/README.md#L75-L112) 逐轮拼入真实生成 ID，会话内沿用同一盐，每次新回放换盐。核对最大实际输入长度、到达的轮次和缓存所属 rank。该闭环排除了跨会话复用。若要看共享前缀之上的回放收益，另看[单卡 910B2 的共享 KV 回放](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/shared-kv-replay-20261221/README.md#L7-L34)。Qwen3-0.6B BF16、0.23 运行时，在已共享前缀的基线上增加 singleton 回放，MultiFieldQA-en 仅 88/150 篇触发。按全部 150 篇、每篇生成 32 token 计算，计入前缀预载后吞吐增幅从 31.89% 缩至 21.87%，QA F1 降 0.28 个百分点。[离线复算](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/08a41eb21c22ec356f96f63e14275c9725921663/reports/shared-kv-replay-20261221/recompute.py)能核对汇总，不能重判答案。
  - 另一组 QASPER 1,451 请求，吞吐增幅从 4.52% 缩至 3.15%，Answer F1 相同但一条输出序列变化。两组均不含服务启动。
- **混合状态的回退。** [GDN State Codec](https://github.com/vLLM-HUST/gdn-state-codec/blob/50771dab2bb2bae55d5c839269113221ec08ea76/src/gdn_state_codec/runtime.py#L567-L614) 的 `replace` 模式没有把新状态写回稠密槽，续接该槽做 prefill 会报错。混批、多请求 decode 或投机需要原生路径时，只要仍有替换槽就拒绝回退，避免读旧状态。[历史 0.2.0 四种首轮形状](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks/blob/819b1975f346dca514f58880ca62518850100b2d/archive/mod-git-20261022/gdn-state-codec/snapshot/README.md#L31-L37)的输出摘要均不同于原生，连同[量化专题](../quantization-compression/platform.md#组织资源--公开-mod)核对精度边界。
- **交接与带宽。** [分布式专题](../distributed-serving/platform.md#组织资源--公开-mod)中的 [TailGuard](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/68dc3957cbc341092abdc85c31b4284d6e7f8f2f/tailguard-tcp-pilot-1p2d/stream_2p2d/staging.py#L68-L84) 逐视图异步提交，整批同步后才交付或复用缓冲。[同机八张 910B2 的 2P2D 对照](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/68dc3957cbc341092abdc85c31b4284d6e7f8f2f/results/2026-12-23-tailguard-stream-2p2d/README.md#L94-L107)用 Qwen3.5-35B-A3B BF16、双侧 APC 和主机 TCP，200 请求共输出 12,291 token。每轮[实际交接 27,641,774,080 字节](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/68dc3957cbc341092abdc85c31b4284d6e7f8f2f/results/2026-12-23-tailguard-stream-2p2d/study/summary.json)，四个发送进程共享 1 Gbps 时，即使全程满速也要 221.13 秒。[两轮含排空吞吐](https://github.com/vLLM-HUST/pd-kv-transfer-opt/blob/68dc3957cbc341092abdc85c31b4284d6e7f8f2f/results/2026-12-23-tailguard-stream-2p2d/README.md#L3-L11)为 53.85、53.76 token/s，已接近 55.58 token/s 的上界。这个界限要求传输量固定，跨机 RDMA 另测。
  - **交接条件。** 每实例 TP2/EP2、16 槽、批预算 4,096、D 端 FULL_DECODE_ONLY，双侧 APC 和各自 256 GiB Mooncake 池。12 个 SWE 会话、10 个闭环客户端，保留历史输出与工具间隔，P 响应加 9.92726 ms，主机 TCP 每 256 KiB 限速。本轮 L 因未完成切档整轮剔除。独立核对的 40 个分片逐字节相同，未验证自然采样。

</details>

**交付一份可复查的对照。** 各臂保存版本、配置、工作负载摘要、预热与正式请求数、起止和排空时刻。按请求 ID 关联下列三条记录，使用合成输入或获准公开的去标识数据。

| 记录 | 最小字段 | 失败时先查 |
|---|---|---|
| 命中 | 输入长度、盐的试验组、rank、本地和外部的命中及分母、各组恢复位置 | 盐或布局不一致、零个共享整页、已被逐出、循环状态缺失 |
| 搬运 | 各方向的实际字节与 job 数，提交、完成、首次消费及失败原因 | 零触发、物理粒度放大、排队、缺应答、错误发布 |
| 补算与结果 | 实际前向位置、重试、完整输出 ID 与结束原因、首字、逐 token 间隔、完成吞吐和任务分数 | 同切分冷算、丢失的末位、重复推进、旧事实、超时和未完成请求 |

先用单请求证明路径，再以交错顺序、等到达与等输出预算复测。精确恢复以同切分冷算为参照，发生分叉就追到首个不同位置和对应状态。近似策略预先确定能接受的任务质量损失。报告分母、独立重复次数、每次变化和失败样本，只有一次配对时保留为单次观察。
