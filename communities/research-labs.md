# 全球推理系统实验室与开源团队

[研究来源与历史记录](README.md#research-source-directory--stable-roles) · [开源项目与版本](README.md#open-source-systems--grouped-by-execution-boundary) · [推理工程社区地图](engineering-map.md) · [企业档案](../organizations/README.md) · [中国推理工程索引](../organizations/china-engineering.md) · [固定实验平台](../topics/README.md#固定实验平台)

[请求与算子](#请求与算子) · [排队与显存](#排队与显存) · [跨设备与多模型](#跨设备与多模型) · [回放与诊断](#回放与诊断) · [用公开数据复算](#用公开数据复算)

**选一个能复查的问题。** 下表按可用资源分流。项目的归属和维护状态回[社区目录](README.md#how-to-read-this-source-map)查，跨引擎对照用[工程地图](engineering-map.md#同样的前缀为什么命中数不同)。

| 手头有什么 | 先做什么 | 留下什么 |
|---|---|---|
| 一台普通电脑 | [算到达峰值](#过滤失败以后峰值还是同一秒吗) → [核对响应时间](#时间戳相等意味着只生成了一个-token-吗) → [分离权重加载与生成](#权重加载和生成分别花了多久) | 原样本和筛选后的分母、时间单位、失败数。三段脚本只用标准库。 |
| 引擎源码或日志 | 查[缓存记账](#请求与算子)和[选核](#同一批次升级后还会走-pa-吗) → [排队与显存](#排队与显存) → [回放与诊断](#回放与诊断) | 同一请求从接纳到首次可读的时间线。用一条不命中的请求做对照。 |
| 准备跨设备复测 | 查[跨设备与多模型](#跨设备与多模型)和[固定实验平台](../topics/README.md#固定实验平台) | 记录真实执行的分支、传输回执和输出质量，再谈速度。单独标记模拟器预测、作者结果和自行实测。 |

## 请求与算子

vLLM [起源于 UC Berkeley Sky，现由开源社区共同开发](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/README.md#L26)。以下用本仓的 Ascend 910B2（A2）源码基线定位观测点。其他团队的实现沿用各自版本。标有 **CPU 检查** 的条目使用合成输入，单独运行所引函数或脚本，按需模拟依赖。未启动推理服务或设备实验。

| 要查什么 | 从源码走到可检查的结果 |
|---|---|
| vLLM `v0.32.0` 的一次查询 | [调度器](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/core/sched/scheduler.py#L1314-L1327)在接纳时记录本地前缀统计，随后仍可能进入 `WAITING_FOR_REMOTE_KVS`。[回归用例](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/tests/v1/core/test_scheduler.py#L1546-L1607)让连接器推迟三次，最终一条请求记一次、查询量为 32 个 token。追查首字延迟还要找远端 KV 就绪时间。 |
| vLLM-Ascend `v0.32.0rc1` 的 Decode 选核 | [`using_paged_attention`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/utils.py#L288-L306)先排除配置了投机解码或硬件不支持的情况，再处理 [头维为 512 的特例](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/device/utils.py#L23)。其他头维才继续查 `FULL_DECODE_ONLY` 和形状表。对照 [A2 模拟用例](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/tests/ut/attention/test_attention_v1.py#L127-L135)。先检查[调用点](README.md#从引擎追到-cann)，再做[三版对照](#同一批次升级后还会走-pa-吗)。 |
| [清华 PACMAN](https://pacman.cs.tsinghua.edu.cn/) · 赤兔 Chitu `v0.6.0` | 稠密 KV 的非空 Decode 先探测 [Ascend C 扩展符号](https://github.com/thu-pacman/chitu/blob/v0.6.0/chitu/attn_backend/npu_attn_backend.py#L128-L130)，决定走 [TND 增量注意力或 BSND 融合算子](https://github.com/thu-pacman/chitu/blob/v0.6.0/chitu/attn_backend/npu_attn_backend.py#L605-L645)。[Qwen3-32B 双 910B2 表](https://github.com/thu-pacman/chitu/blob/v0.6.0/docs/zh/PERFORMANCE.md#L5-L18)默认输入 128、输出 1024，TPS 分母含 Prefill 和 Decode，表中无法识别具体分支。 |
| [清华 MADSys 等](https://madsys.cs.tsinghua.edu.cn/publication/ktransformers-unleashing-the-full-potential-of-cpu/gpu-hybrid-inference-for-moe-models/) · KTransformers `v0.7.3` | [DeepSeek-V4-Flash 配方](https://github.com/kvcache-ai/ktransformers/blob/v0.7.3/doc/en/DeepSeek-V4-Flash_tutorial_for_Ascend_NPU.md#L1-L16)用 910B3 或 A3 单 die、CANN 9.0.0，每层 32 个专家常驻 NPU，224 个在 CPU。配方指定 [SGLang 分支](https://github.com/kvcache-ai/ktransformers/blob/v0.7.3/doc/en/DeepSeek-V4-Flash_tutorial_for_Ascend_NPU.md#L76-L80)，[启动脚本](https://github.com/kvcache-ai/ktransformers/blob/v0.7.3/kt-kernel/tools/ascend_dsv4/serve.sh#L28-L66)限制并发为 1，关闭 Radix Cache。显式打开流式预填充后，默认门槛为 512 个 token。 |
| [北邮](https://xumengwei.github.io/)与北大 [UbiquitousLearning](https://github.com/UbiquitousLearning) · [mllm](https://www.modelscope.cn/organization/mllmTeam) · [Ascend 后端](https://github.com/UbiquitousLearning/mllm/blob/bad788b075255d02c1874c367ed60ff5be8c9619/README.md#L22) | [Qwen 示例](https://github.com/UbiquitousLearning/mllm/blob/bad788b075255d02c1874c367ed60ff5be8c9619/examples/qwen_ascend/main.cpp#L218-L263)先跑一次 `forward`，保留 RoPE 缓存、清空 KV 再计时。`chat_ms` 还包含分词器解码、UTF-8 拼接和终端输出。研究冷启动时另计首次建图耗时。 |
| [耶鲁 ECL](https://www.yecl.org/) · [Pie 团队](https://ingim.org/papers/gim2025pie.pdf#page=1) | [构建和启动](https://github.com/pie-project/pie/blob/7e23505ecab880fd67b82830b478c91c33ec2656/README.md#L35-L57)后，固定模型和贪心采样。[主机循环](https://github.com/pie-project/pie/blob/7e23505ecab880fd67b82830b478c91c33ec2656/examples/quickstart-py/main.py#L11-L30)逐轮等待结果再追加 token，[设备循环](https://github.com/pie-project/pie/blob/7e23505ecab880fd67b82830b478c91c33ec2656/examples/text-completion-py/main.py#L63-L90)取首个 token 后将后续结果直接送回输入通道，主机另收副本。按相同生成长度比较提交次数和逐 token 间隔。复查[空输出](#先检查空输出和零回退)时注意[零输出边界](https://github.com/pie-project/pie/blob/7e23505ecab880fd67b82830b478c91c33ec2656/examples/text-completion-py/main.py#L30-L37)。 |
| [华盛顿大学 SAMPL](https://sampl.cs.washington.edu/) · [UW、CMU 等共同贡献的 FlashInfer](https://flashinfer.ai/2024/02/02/introduce-flashinfer.html) | [主线采样测试](https://github.com/flashinfer-ai/flashinfer/blob/2938602ba6d2d530ca582f231be79f33f59d27c5/tests/utils/test_sampling.py#L1919-L1956)放入多个 NaN。按 `2938602b` 的[接口约定](https://github.com/flashinfer-ai/flashinfer/blob/2938602ba6d2d530ca582f231be79f33f59d27c5/flashinfer/sampling.py#L1440-L1447)，默认路径返回最大 NaN 索引，`batch_invariant=True` 的无效行返回 `-1`。[启用 `check_nan`](https://github.com/flashinfer-ai/flashinfer/blob/2938602ba6d2d530ca582f231be79f33f59d27c5/flashinfer/sampling.py#L1466-L1475)会先抛异常。排查非法 token 时同时保存输入 logits 和两个开关。该测试要求 CUDA，未在本机运行。 |

### 同一批次升级后还会走 PA 吗

**CPU 检查。** 分别取下表的 `using_paged_attention`，模拟硬件支持 PA、图模式 `FULL_DECODE_ONLY`、形状表 `[2, 3]`。旧签名使用[头维 512](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/device/utils.py#L23)，不开投机。这里只检查函数，不生成计算图。

| 版本 | 形状为空，分配时探测 | 运行形状 1 | 运行形状 2 |
|---|---|---|---|
| [固定版 0.32.0rc1](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/utils.py#L288-L306) | 真 | 真 | 真 |
| [0.35.0rc2](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/vllm_ascend/attention/utils.py#L335-L353) | 真 | 真 | 真 |
| [主线 51133d99](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/attention/utils.py#L431-L444) | 真 | 假 | 真 |

只把投机配置从 `None` 改成非空，三版形状 1 都返回假。在主线，[调用点](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/vllm_ascend/attention/attention_v1.py#L1417-L1427)不再传入头维。[分配探测通过](https://github.com/vllm-project/vllm-ascend/blob/51133d998eea2dbfb16d14cadbcc75c7df652dd5/tests/ut/attention/test_attention_v1.py#L60-L76)只说明有可用形状，无法推出形状 1 会执行 PA。

<details>
<summary>在普通电脑上复跑三版 PA 判断</summary>

每次选上表的一个版本，把链接标出的完整函数放到下方注释处，保存为 `check_pa.py`，用 Python 3.10+ 执行 `python3 check_pa.py`。只需要标准库。前两版的头维常量都是 [512](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/vllm_ascend/device/utils.py#L23)。模拟对象只负责提供配置值和设备能力。

```python
from __future__ import annotations
import sys
from inspect import signature
from types import SimpleNamespace as Obj
from unittest.mock import patch

# 在此粘贴要检查的 using_paged_attention 函数

FIA_TND_LARGE_HEAD_FALLBACK_HEAD_SIZE = 512
HardwareCapability = Obj(PAGED_ATTENTION="PA")
def get_current_hardware_profile():
    return Obj(supports=lambda cap: cap == "PA")

def get_ascend_config():
    return Obj(pa_shape_list=[2, 3])

mode = Obj(FULL_DECODE_ONLY=1)
cfg = Obj(speculative_config=None, compilation_config=Obj(cudagraph_mode=1))
pa = using_paged_attention
old = "head_size" in signature(pa).parameters
args = {"head_size": 512} if old else {}
with patch.dict(sys.modules, {"vllm.config.compilation": Obj(CUDAGraphMode=mode)}):
    result = [pa(n, cfg, **args) for n in (None, 1, 2)]
    print(result)
    assert result == [True, old, True]
    cfg.speculative_config = Obj()
    assert not pa(1, cfg, **args)
```

再把旧版的 `head_size` 实参改成 128，第二项也应为假。此时要把对应断言的期望改为 `[True, False, True]`。可用此例区分大头维特例与常规形状检查。

</details>

### 先检查空输出和零回退

**CPU 检查 · Pie 的零输出。** 取 `7e23505e` 的两个 Python 示例，模拟分词、工作集和空流水线。输入编码为 `[1, 2, 3]`，无 BOS，`max_tokens=0`。主机示例的 `tokens[-0:]` 将三项输入全部传给解码器，设备循环示例在创建工作集后直接返回空文本。两个例子均未发起前向。比较两条路径前先验证空输出和停止条件。

**CPU 检查发现流式预填充可能误报。** KTransformers 的[验证脚本](https://github.com/kvcache-ai/ktransformers/blob/v0.7.3/kt-kernel/tools/ascend_dsv4/verify.sh#L114-L125)要求有 `inline resident` 且无回退。用仅含一行 `inline resident` 的合成日志在 Bash 5.2、GNU grep 3.11 单独运行该段，零匹配的 `grep -cE` 先打印 0，再因退出码为 1 触发 `echo 0`。两行 0 使整数比较失败。复查时先确认日志可读，再按行统计两个模式，保留零匹配的单个 0。此例只验证脚本行为，不能据此判定设备回退。

## 排队与显存

| 团队与项目 | 如何拆开容易混淆的效果 |
|---|---|
| [华中科大 CGCL 等](https://sc26.conference-program.com/presentation/?id=pap1108&sess=sess210) · BidKV | [选择要抢占的请求](https://github.com/CGCL-codes/BidKV/blob/3f3a0b31051cedeea63aab24a6f0bcb2ac28f0a2/README.md#L9-L19)，实际释放和重算交给框架。复用[混合与长上下文轨迹清单](https://github.com/CGCL-codes/BidKV/blob/3f3a0b31051cedeea63aab24a6f0bcb2ac28f0a2/experiments/vllm/traces/manifest.json#L2-L25)，对照 [`preempt-evict-sjf` 和 `bidkv`](https://github.com/CGCL-codes/BidKV/blob/3f3a0b31051cedeea63aab24a6f0bcb2ac28f0a2/src/bidkv/adapters/vllm/scheduler_hook.py#L255-L367)。两者都按提示长度排等待队列。运行队列的平均提示长度超过 500 个 token，或采到的 KV 使用率低于[默认阈值 0.95](https://github.com/CGCL-codes/BidKV/blob/3f3a0b31051cedeea63aab24a6f0bcb2ac28f0a2/src/bidkv/adapters/vllm/scheduler_hook.py#L38-L40)时，BidKV 跳过运行队列重排。**CPU 检查**固定两条请求各长 500、预设的保留优先级一低一高。使用率从 0.949 到 0.950，运行队列由保持原序变为高优先级在前。保持 0.950 并把长度都改成 501，又恢复原序。[另见 Ascend 历史适配与负结果](../topics/runtime-scheduling/platform.md#组织资源--公开-mod)。 |
| [香港科大 IE Lab](https://ielab.hkust.edu.hk/LLM-inference.html#traces) · cμ（演示） | 在公开回放中把时间拨到 3000 秒，比较 `Admitted` 和 `Running`。cμ 和 vLLM 的接纳数都为 0，运行中仍分别有 53 和 51 条。[作者实机报告表 4](https://arxiv.org/pdf/2611.04807v2#page=23)中，cμ 平均延迟更低，却比默认 vLLM 更晚清空队列。这里只核到演示和报告，未核到可安装的调度插件。 |
| [华盛顿大学 SyFI](https://syfi.cs.washington.edu/publications/) · DynaFlow | [张量并行脚本](https://github.com/uw-syfi/DynaFlow/blob/02a8d156e7bad67ca1d58f58ef0f283cc30cf988/examples/ae/vllm-bench-tp.py#L11-L19)里 NanoFlow 对照的切分门槛为 4096。[候选切点](https://github.com/uw-syfi/DynaFlow/blob/02a8d156e7bad67ca1d58f58ef0f283cc30cf988/examples/ae/scheduler/vllm/nanoflow.py#L97-L150)必须落在请求边界，任一侧不足就不拆。**CPU 检查**保持总量 8192，两条请求为 4096 + 4096 时可拆，4095 + 4097 时不拆。[脚本关闭了 CUDA Graph](https://github.com/uw-syfi/DynaFlow/blob/02a8d156e7bad67ca1d58f58ef0f283cc30cf988/examples/ae/vllm-bench-tp.py#L63-L68)。 |
| [上海交大 IPADS](https://ipads.sjtu.edu.cn/pub/publication) · KunServe | [`pmm_drop`](https://github.com/SJTU-IPADS/kunserve/blob/35a7d7f43a7b0d66618b28a26b30ca7429d8d6ab/kunserve/worker.py#L454-L508)用更深的流水线和更少的副本换回显存块。恢复前后同时记可用块数、副本数和排队时间。[研究栈](https://github.com/SJTU-IPADS/kunserve/blob/35a7d7f43a7b0d66618b28a26b30ca7429d8d6ab/kunserve/README.md#L3-L22)面向稠密模型，vLLM 和 SGLang 接入列在路线图。 |
| [UCLA、UC Berkeley 等合作](https://www.usenix.org/conference/osdi26/presentation/yu-shan) · Prism | 跨模型回收显存后，按模型查[中止数、P99 首字延迟与每输出 token 时间](https://github.com/Multi-LLM/prism-research/blob/595ec1f170e75a43897a7a2ad58ac5a9820aa2e8/benchmark/multi-model/benchmark.py#L1498-L1520)，防止总吞吐掩盖单个模型退化。[安装配方](https://github.com/Multi-LLM/prism-research/blob/595ec1f170e75a43897a7a2ad58ac5a9820aa2e8/install.md#L22-L40)指定 SGLang `v0.3.4.post2` 镜像和 [kvcached 的 `prism/shm` 分支快照](https://github.com/ovg-project/kvcached/blob/d78649d0c2b7d2ff32eb48a423df7bf60054f4c9/README.md)。 |

## 跨设备与多模型

| 要测的边界 | 对照实验与证据 |
|---|---|
| Prefill 与 Decode 分离 | [北大、UCSD、阶跃星辰等的 DistServe](https://www.usenix.org/conference/osdi24/presentation/zhong-yinmin) · [Hao AI Lab 2025 回顾](https://haoailab.com/blogs/distserve-retro/)。用[模拟器逐请求输出](https://github.com/LLMServe/DistServe/blob/82831f1604cc6b10bebd360f6c437a07790dde9f/simdistserve/benchmarks/simulate_dist.py#L225-L257)计算同时满足首字和平均每输出 token 用时时限的请求比例。不能把两项各自的达标率相乘。[复现说明](https://github.com/LLMServe/DistServe/blob/82831f1604cc6b10bebd360f6c437a07790dde9f/evaluation/docs/README-AE.md#L168-L201)注明图 10 左图改用 OPT-66B 替代 175B，图 11 走模拟。 |
| 端侧草拟与云端验证 | [KAIST INA · SpecEdge](https://ina.kaist.ac.kr/projects/specedge/) 的[服务端](https://github.com/kaist-ina/specedge/blob/1edcaf02ffc41a7b57726450c5357ed216a3b9bc/src/strategy/server_verify/specexec/grpc.py#L476-L499)可复制已有 KV，也可现场预填充。[`latency`](https://github.com/kaist-ina/specedge/blob/1edcaf02ffc41a7b57726450c5357ed216a3b9bc/src/metric/specedge.py#L267-L280)排除第 0 步和目标端预填充，用草稿端与目标端耗时之和除以接受的 token 总数。另采客户端时间戳才能看首字与流式停顿。 |
| 多模态阶段间传张量 | [M* 项目介绍](https://sail.stanford.edu/blog/mstar/) · [斯坦福、华盛顿大学与卡内基梅隆大学](https://github.com/mstar-project/mstar/blob/84c5ae6a2a2e173dc4591d7680b6f5ccff123f42/README.md#L258)。[微基准](https://github.com/mstar-project/mstar/blob/84c5ae6a2a2e173dc4591d7680b6f5ccff123f42/benchmark/transport/README.md#L9-L21)含回执，`tcp-pool` 是估算重复注册成本的实验对照。[干扰测试](https://github.com/mstar-project/mstar/blob/84c5ae6a2a2e173dc4591d7680b6f5ccff123f42/benchmark/transport/microbench.py#L619-L638)排除有未应答探针的点，以免仅用返回样本的 P99 计算可容忍突发量。 |
| GPU 能耗归属 | [密歇根大学 SymbioticLab](https://symbioticlab.org/publications/) 发起的 [ML.ENERGY](https://ml.energy/)，基准 [v3.0 使用 vLLM 0.11.1](https://github.com/ml-energy/benchmark/blob/v3.0/docs/overview.md#L36-L46)。[稳态窗口](https://github.com/ml-energy/benchmark/blob/v3.0/mlenergy/llm/benchmark.py#L909-L921)的 GPU 总能耗除以新增 token 数（至少取 1），再乘单条输出长度[估算请求能耗](https://github.com/ml-energy/benchmark/blob/v3.0/mlenergy/llm/benchmark.py#L954-L960)。它无法给出每条请求的整机实测能耗。 |

## 回放与诊断

| 观测对象与来源 | 先做哪项检查 |
|---|---|
| 对话中新增多少输入 · [SyFI TraceLab](https://syfi.cs.washington.edu/blog/2026-06-25-tracelab/) | [按提供商和会话配对相邻轮次](https://github.com/uw-syfi/TraceLab/blob/5c6550b0d08beff983e9159fe2575e7a2334c8c1/artifacts/prefix_cache/cache_replay/analyze.py#L303-L335)，从本轮追加量分别减上轮全部输出和可见输出。先看带符号的差，再看截到零后的分布。跳轮或隐藏推理内容都会影响解释。 |
| 哪些 token 真要重算 · [华盛顿大学与弗吉尼亚大学 CacheWise](https://arxiv.org/html/2606.16824v1) | [分布脚本](https://github.com/cachewise-project/cachewise-coding-traces/blob/181c435a090d328d00bbbee4c8eeb27d32f3abd2/workload_analysis/plot_prefill_decode_cdf.py#L30-L45)把缓存读取也算进 `prefill`。**CPU 检查**合成一条 `llm_call`，输入 10、缓存读 90、输出 5，得到 100 和 5。要估重算量还得另查引擎命中记录。这里只用公开的轨迹分析代码。 |
| 为何回放多出未命中 · [源于芝加哥大学的 LMCache](https://cs.uchicago.edu/news/cacheblend-university-of-chicagos-game-changer-in-ai-speed-and-precision) `v0.5.9` | [`replay-events`](https://github.com/LMCache/LMCache/blob/v0.5.9/lmcache/cli/commands/trace/replay_events_command.py#L25-L55)向协调器重放缓存事件，`--speed 1` 才按原速，默认尽快发送。[存储回放](https://github.com/LMCache/LMCache/blob/v0.5.9/lmcache/cli/commands/trace/replay_command.py#L150-L164)使用回放端的存储配置，异步加载可能尚未结束。先核对两端配置和完成时间，不能仅凭事件推算 KV 传输耗时。升级至 0.6.0 时，[事件回放仍默认尽快发送](https://github.com/LMCache/LMCache/blob/v0.6.0/lmcache/cli/commands/trace/replay_events_command.py#L53-L61)，[存储回放仍提示异步未完成](https://github.com/LMCache/LMCache/blob/v0.6.0/lmcache/cli/commands/trace/replay_command.py#L150-L164)。另查[多进程请求协议变化](README.md#3-kv-ownership-memory-transfer-and-communication)。 |
| 多智能体预取 · [UCSD ScaleSim](https://arxiv.org/html/2601.21473v1) | [与 KVFlow 共用的 SGLang 分支](https://github.com/PanZaifeng/KVFlow/blob/7ef897eaedc16626a281ccfe0d453fae80251e8f/README.md#L1-L10)里，[`DispatchLoadTasks`](https://github.com/PanZaifeng/KVFlow/blob/7ef897eaedc16626a281ccfe0d453fae80251e8f/python/sglang/srt/managers/scheduler_output_processor_mixin.py#L747-L809)先尝试 LoRA，再处理 KV。**CPU 检查**用单个智能体和一块已逐出且当前未在加载的 KV，模拟 LoRA 预取返回 `False`，`load_back` 调用 0 次。将返回值改为 `True` 或关闭 LoRA 预取，均调用 1 次。注意区分[同名的跨实例 KVFlow](../topics/kv-cache-memory/papers/05-sharing.md#distributed-kv-sharing--transfer-23)。 |
| 如何检查模拟假设 · [SyFI ServingStudio](https://syfi.cs.washington.edu/blog/2026-09-24-introducing-servingstudio/) | [三条请求](https://github.com/SyFI-ServingStudio/ServingStudioSim/blob/3a3947c8ae420b2265b5b2854429d24f4a5b535a/trace/smoke.csv)配[单 H200 预设](https://github.com/SyFI-ServingStudio/ServingStudioSim/blob/3a3947c8ae420b2265b5b2854429d24f4a5b535a/presets/unified_smoke.yaml)，核对模拟输出是否全部完成。[模拟器运行说明](https://github.com/SyFI-ServingStudio/ServingStudioSim/blob/3a3947c8ae420b2265b5b2854429d24f4a5b535a/README.md#L137-L163)给出命令与输出。CPU 模拟依赖[已有内核计时数据](https://github.com/SyFI-ServingStudio/ServingStudioSim/blob/3a3947c8ae420b2265b5b2854429d24f4a5b535a/README.md#L98-L111)，缺项需匹配的硬件补测。[Trainium2 的预测模式](https://github.com/SyFI-ServingStudio/ServingStudioSim/blob/3a3947c8ae420b2265b5b2854429d24f4a5b535a/doc/architecture_compatibility.md#L22-L30)只算编译程序，省略调度、输入拷贝和读回。团队报告中的 GLM-5.2 四卡 B200 案例同时把调度预算和图上限从 2048 改到 2052，单独调整一项的收益仍待验证。 |
| 怎样定位静默错误 · [华盛顿大学与 AWS 的 Ekka](https://github.com/amazon-science/automated-diagnosis-of-silent-errors-in-llm-inference/blob/1e19af2ce5254331aac0f892389fbf4972bcb88c/README.md#L1-L12) | [每次只生成一个 token](https://github.com/amazon-science/automated-diagnosis-of-silent-errors-in-llm-inference/blob/1e19af2ce5254331aac0f892389fbf4972bcb88c/README.md#L128-L141)，对齐 Hugging Face BF16、FP32 和目标引擎的 Prefill 激活。[Zamba2 案例](https://github.com/amazon-science/automated-diagnosis-of-silent-errors-in-llm-inference/blob/1e19af2ce5254331aac0f892389fbf4972bcb88c/bug-cases/vllm/vllm-26812/README.md#L2-L5)的[参考标注指向第 0 层 Mamba](https://github.com/amazon-science/automated-diagnosis-of-silent-errors-in-llm-inference/blob/1e19af2ce5254331aac0f892389fbf4972bcb88c/bug-cases/vllm/vllm-26812/evaluation/gt_buggy_component.json)。案例所列 [vLLM PR #26805](https://github.com/vllm-project/vllm/pull/26805) 已关闭且未合并，当前版本是否受影响需另查。 |

## 用公开数据复算

下面三项只用 Python 标准库。检出各自数据链接指向的提交后，在对应仓库根目录运行。数字来自本次 CPU 复算，上游设备实验未重跑。

### 过滤失败以后峰值还是同一秒吗

[香港科技大学（广州）高性能机器学习实验室](https://github.com/HPMLL)的 [BurstGPT v2.0](https://github.com/HPMLL/BurstGPT/releases/tag/v2.0) 有三组原始和去失败文件。先查表头再套用[字段说明](https://github.com/HPMLL/BurstGPT/blob/d895a53bb7b8ec137d0d2fe203b335835a78c10a/README.md#L23-L48)。本次读取六份表头，前两组各 6 列，只有第 3 组有 `Session ID`、`Elapsed time`。后者计到完整响应。下面只用[第 1 组原始文件](https://github.com/HPMLL/BurstGPT/blob/d895a53bb7b8ec137d0d2fe203b335835a78c10a/data/BurstGPT_1.csv)，与 v2.0 同名发布文件逐字节相同。

```bash
python3 - <<'PY'
import csv
from collections import Counter
arrivals, positive = Counter(), Counter()
with open("data/BurstGPT_1.csv", newline="", encoding="utf-8-sig") as f:
    for row in csv.DictReader(f):
        t = int(row["Timestamp"])
        arrivals[t] += 1
        if int(row["Response tokens"]) > 0:
            positive[t] += 1
t = max(arrivals, key=arrivals.get)
print(sum(arrivals.values()), sum(positive.values()))
print(t, arrivals[t], positive[t], positive.most_common(1))
PY
```

实得 1,429,737 条，其中 1,404,294 条的响应 token 数大于零。按这个条件筛选，结果与 v2.0 的 `BurstGPT_without_fails_1.csv` 逐行一致。第 4,449,998 秒有 **91 条到达，过滤后只剩 2 条**。新峰值在第 1,974,121 秒，降为 36 条。要复现到达压力，就保留原始时间序列，另报被过滤的 25,443 条。仅凭响应长度无法判断失败原因。

接入[vLLM 压测示例](https://github.com/HPMLL/BurstGPT/blob/d895a53bb7b8ec137d0d2fe203b335835a78c10a/example/README.md#L37-L56)时，[生成器](https://github.com/HPMLL/BurstGPT/blob/d895a53bb7b8ec137d0d2fe203b335835a78c10a/example/src/burstgpt/workload.py#L64-L96)只取前 `prompt_num` 行，按 `scale` 缩短时间戳，长度还受上限裁剪。先确认目标峰值确实进入选段。再按[逐请求达标口径](engineering-map.md#压测与计分)算有效吞吐。

### 时间戳相等意味着只生成了一个 token 吗

[哥本哈根 IT 大学 RAD 等](https://itu-dasyalab.github.io/RAD/publication/index.html)研究了 Public AI 的 Apertus 8B 和 70B 服务。[HEIG-VD 公开轨迹](https://github.com/heigvd-software-engineering/apertus-serving-analysis/blob/960bbdc00f88ee77c2317769b2a9078a9b1d2a30/apertus_trace.csv)覆盖 2025 年 9 月至 2026 年 1 月。[字段和过滤说明](https://github.com/heigvd-software-engineering/apertus-serving-analysis/blob/960bbdc00f88ee77c2317769b2a9078a9b1d2a30/README.md#L64-L69)列出已剔除的 140 条失败和 28,267 条无效时长记录。`cache_hit` 记录的是 12 月 18 日启用的 LiteLLM 缓存，不能当作 vLLM 的前缀命中。

```bash
python3 - <<'PY'
import csv
n = missing = equal = multi = 0
with open("apertus_trace.csv", encoding="utf-8-sig", newline="") as f:
    for r in csv.DictReader(f):
        n += 1
        first = r["completion_start_time"]
        if not first:
            missing += 1
        elif first == r["end_time"]:
            equal += 1
            multi += int(r["completion_tokens"]) > 1
print(n, missing, equal, multi)
PY
```

337,155 条记录中，278 条缺少首 token 时间，54,414 条首 token 时间与结束时间相同，后者中有 **54,314 条输出多于一个 token**。核对[分析笔记本](https://github.com/heigvd-software-engineering/apertus-serving-analysis/blob/960bbdc00f88ee77c2317769b2a9078a9b1d2a30/trace_analysis.ipynb)的生成速率时应单列这些记录，并报告分母。仅凭两个相同的时间戳无法还原逐 token 间隔。

### 权重加载和生成分别花了多久

[爱丁堡大学与新加坡南洋理工大学 · ServerlessLLM](https://www.usenix.org/conference/osdi24/presentation/fu) 在 [2025 年 12 月的测试结果](https://github.com/ServerlessLLM/ServerlessLLM/tree/9f50241baa5386e06a9321c51f19a9ef5f964c2b/benchmarks/results/h100_2025)中记录了 H100 SXM 主机、NVMe 和 Qwen3-32B。[`cached` 先预热再重复加载副本 0，`random` 打乱副本顺序](https://github.com/ServerlessLLM/ServerlessLLM/blob/9f50241baa5386e06a9321c51f19a9ef5f964c2b/benchmarks/test_loading.py#L96-L108)。后者不能保证每次都是冷读。

```bash
python3 - <<'PY'
import json
from pathlib import Path
from statistics import mean
for p in sorted(Path("benchmarks/results/h100_2025").glob("*/Qwen_Qwen3-32B_*.json")):
    rows = json.loads(p.read_text())
    print(p.stem, len(rows), round(mean(r["loading_time"] for r in rows), 3),
          round(mean(r["end_to_end_time"] for r in rows), 3), len({r["output_text"] for r in rows}))
PY
```

| 每种格式的样本数 | 平均加载秒数 | 平均生成秒数 | 不同输出文本数 |
|---|---|---|---|
| cached · 5 | 12.466 / 1.253 | 2.850 / 2.734 | 5 / 1 |
| random · 30 | 20.592 / 3.216 | 1.975 / 1.880 | 28 / 1 |

每格依次为 SafeTensors / SLLM。代码[单独计加载时间](https://github.com/ServerlessLLM/ServerlessLLM/blob/9f50241baa5386e06a9321c51f19a9ef5f964c2b/benchmarks/benchmark_utils.py#L104-L135)，`end_to_end_time` [仅测量 `model.generate`](https://github.com/ServerlessLLM/ServerlessLLM/blob/9f50241baa5386e06a9321c51f19a9ef5f964c2b/benchmarks/benchmark_utils.py#L68-L81)。加载时间的差距不能直接换算为在线首字收益。比较生成耗时还须控制采样、实际输出长度和停止条件，文本种数也无法证明精度变化。

## 范围与出处

2027-01-01（北京时间）查阅 [Atlas 团队列表与方向图谱](https://infra.tokendancehub.com/)。“大模型推理与服务系统”方向在学术筛选下显示 187 个条目，含实验室、学者组和联盟。图谱用于发现线索，条目数不能代表独立实验室数量或源码核验数。

结合[既有档案](README.md#research-source-directory--stable-roles)，按项目上游和实验资产归并合作方、分支与别名。优先选取 2025–2026 年能直接检查的执行分支、对照实验或测量数据。早期项目保留可用的复现实验和后续报告。团队归属看项目自述、团队网页和原文署名，软件行为看链接中的版本。本页 24 组案例把 vLLM 与插件合为一组，含 cμ 的公开演示。Prism 的 kvcached 按依赖追溯。查阅时直接引用的 25 个 GitHub 仓库均公开且未归档，11 个默认分支的最近提交在 2026 年 12 月。DistServe 和 SpecEdge 的最近提交仍在 2025 年，复查沿用其原始环境。提交时间无法证明接口兼容，演示也无法确认生产部署。

[三份清单的交集](README.md#how-to-read-this-source-map)按仓库统计。Atlas 中的 [Yale ECL](https://infra.tokendancehub.com/?team=yale-ecl)、[UW SAMPL](https://infra.tokendancehub.com/?team=sampl-uw) 与[港科大（广州）线索](https://infra.tokendancehub.com/?team=hkustgz-xiaowen-chu-hpcml)分别回查团队主页、项目源码和实际 CSV。
