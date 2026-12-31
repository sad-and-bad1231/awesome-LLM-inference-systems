# MoE 与稀疏执行 · 研究问题与论文

[← 专题入口](../../moe-sparse-execution.md) · [工业实现](../industry.md) · [组织与固定平台](../platform.md)

[同题对照](#同题对照) · [问题速查](#问题速查) · [分册目录](#papers-112)

## Research directions (4)

按论文实际改变的对象归主类，按 trace 症状横向检索。改变 dispatch 的打包/到达顺序属于通信；移动相同专家副本属于 placement；让选中专家从主存变得可用属于 offload。若改变了计算本身，注明选中的是历史位置、FFN 通道、token 还是整层，并检查质量。

| Direction | Papers | What to work on |
|---|---:|---|
| [Expert Routing & Communication](01-routing.md#expert-routing--communication-26) | 26 | 先固定逻辑 top-k，区分 dispatch 字节、接收就绪与 combine 完成；改变选中专家时另核质量。 |
| [Placement, Balance & MoE Serving](02-placement.md#placement-balance--moe-serving-26) | 26 | 慢卡在等更多 token，还是多读了几份权重？固定显存预算，比较分副本、搬专家和重排请求。 |
| [Expert Offload & Heterogeneous Execution](03-offload-1.md#expert-offload--heterogeneous-execution-32) | 32 | 缺失时搬权重还是搬激活？先核对驻留、预取和淘汰，再看暴露的等待与挤出的 KV。 |
| [Sparse Attention & Conditional Compute](04-sparse-1.md#sparse-attention--conditional-compute-28) | 28 | 少选历史页、通道、层或 token 后，扣除打分和重排，哪些长度与批量仍能在同等质量下提速？ |
| **Total** | **112** | |

## 同题对照

先固定路由重放，把最慢 rank 拆成等待 token、专家计算、回传和最终合并。再放开路由测质量。专家副本缓解负载偏斜，稀疏注意力削减历史读量，两者共享带宽预算，不能用同一个稀疏率概括。

**前沿问题 · 热点响应速度能不能快过路由漂移？** [CRAFT](02-placement.md#如何给热点分副本并匹配物理拓扑) 预留副本，[UltraEP](02-placement.md#用预测还是在途路由决定下一次搬迁) 等本层 gate 出数，[Obscura](02-placement.md#负载已经倾斜时从哪里借权重和算力) 则从上一层估计跨机余量。固定总流量和总槽位，只改热点持续轮数。逐次记下发现热点、权重可用、新映射生效和热点消失的时刻；若首个受益微批晚于热点结束，再快的拷贝也救不了这一轮。

**均值一样，为什么还会轮流拖尾？** [Cov-EPLB](02-placement.md#均衡目标该看每步负载还是活跃专家数) 关注同一批里哪些专家一起热，[METRO](02-placement.md#均衡目标该看每步负载还是活跃专家数) 关注同一份权重被几张卡读取。例：两卡各有 A、B 两个专家的副本，本步各来 32 行。每个专家在两卡平分和每卡独占一个专家都得到 32 行/卡，前者每卡却要读两份权重。固定每步的路由与每卡槽数，分别看有效行、tile 数、活跃权重字节与最慢卡耗时；只有后两项一起下降，才支持减少重复读取的解释。

**[Agent 分池](../../../frontiers/papers/agent.md#agent-native-inference-systems) 何时会输给混批？** [按工作流阶段分池](https://arxiv.org/pdf/2612.44757v1#page=9) 能缩小专家工作集，也会拆散可用请求。先在[同一组请求](02-placement.md#能否通过重排请求避免移动专家)上交叉开关分池和专家预置，再逐步拉长工具等待，保留 KV 迁移、各池空转和任务完成时间。若中位 TBT 改善而按时完成的任务减少，优先查低流量池的凑批等待。

**从上游到企业实现**

| [上游决策点（独立快照）](../industry.md#上游与跨平台资料) | [企业公开证据与适用边界](../industry.md#industry-practice--engineering-developments) |
|---|---|
| [vLLM](https://github.com/vllm-project/vllm/blob/a4050053a9d21a1cc4f53c57da65ed018fb0e600/vllm/model_executor/layers/fused_moe/prepare_finalize/deepep_v2.py#L166-L229)的准备与收尾 决定交换边界，[EPLB](https://github.com/vllm-project/vllm/blob/a4050053a9d21a1cc4f53c57da65ed018fb0e600/vllm/distributed/eplb/eplb_state.py#L1046-L1114)将物理副本计数聚合回逻辑专家。先判负载偏斜，再决定搬副本还是优化传输。 | [DeepEP-Ascend](https://github.com/deepseek-ai/DeepEP-Ascend/blob/f5ea3045ba7f5c181b10f804f1eabd572db7b431/tests/ep/test_ep.py#L412-L430)计数器 含本地 token，[MegaMoE](https://github.com/deepseek-ai/DeepGEMM-Ascend/blob/fd5d22d85e17d6b47bab5587a53cde4a7c3c7cf7/tests/test_mega_moe.py#L295-L325)测试 只算远端拉取和推送且排除尺度等元数据。统一远端有效字节和收尾时刻以后才能比较链路效率。 |

**重点问题** · 点击论文简称进入对应小组。中栏数字沿用作者实验，右栏的[验证范围](../../README.md#验证范围)针对[固定平台](../platform.md#固定平台实验)，均为实验建议。

| 小问题与论文 | 已经验证到哪一步 | 结论边界与固定平台验证 |
|---|---|---|
| **交换变快和通信被遮住有什么区别？**<br>[UBEP](01-routing.md#传输拓扑与中间拷贝如何影响-dispatch) · [COMET](01-routing.md#专家何时可以先算回传何时真正完成) · [StreamEP](01-routing.md#专家何时可以先算回传何时真正完成) | UBEP 在 CM384、EP256 对 CANN EP，算子延迟 151→112 μs。COMET 在 8×H800 对 Tutel，单层（EP8、top-2、M=16384）遮蔽率 68.6%→86.5%，另一组 Megatron 整模型实验延迟平均低 31.8%。StreamEP 另测共享 RoCE 下的峰值窗口。 | 同一 token 分布分别量裸交换、可见等待和最终 epilogue。DeepEP-Ascend 的逻辑接收量含本地 token，不能拿来直接除网卡峰值。<br>**本版观测** · 先按真实通信方法分组，标出 prepare、dispatch、专家计算、combine、finalize 到末次归约的边界。另记链路实传字节和最后消费者开始时刻，重叠区间只计一次。若未触发跨 rank 交换，保留本地路径结果。 |
| **专家小矩阵的瓶颈是形状还是权重供给？**<br>[Decoding the Skew](01-routing.md#如何应对分组矩阵偏斜和权重流量) · [Expert Streaming](01-routing.md#如何应对分组矩阵偏斜和权重流量) | Decoding the Skew 用 B200 路由回放对固定 bucket，看实际分组 GEMM。Expert Streaming 在测试芯片参数下做 RTL 周期模拟，报告片上存储低于 32 MB，约为 EP/Hydra 的五分之一。 | 一个能检验现有 GPU 上分桶浪费，一个探索硬件容量边界。先固定每专家 token 直方图再评估搬运。<br>**代理实验** · 冻结各源 rank 的逻辑 top-k 与权重，只置换专家的物理 rank。核对每专家行数不变，比较各 rank 的分组 GEMM 和最晚完成时间。按源和目的分记有效行、填充行与提交字节。无实机交换时只算按目的分发的远端行数，不能换算成 ALLGATHER 实传量。 |
| **热点值得常驻副本还是在线搬迁？**<br>[CRAFT](02-placement.md#如何给热点分副本并匹配物理拓扑) · [Director](02-placement.md#用预测还是在途路由决定下一次搬迁) · [vExpert](02-placement.md#负载已经倾斜时从哪里借权重和算力) | 八节点 R1/K2 上，CRAFT 的 CRA8 相对均匀 EPLB 按 TTFT 饱和拐点计算的稳定请求率平均为 1.15/1.12×，不是逐请求 SLO 计数。Director 对离线放置在 32 卡 H200 延迟低 48%。vExpert 在构造漂移、64×H100、B256 对无均衡 SGLang 吞吐高 28.4%，换成每卡多驻留一个专家的 EPLB 对照则高 20%。 | 看热点寿命内节省的最慢 rank 时间能否偿还复制和切换。分别对常驻冗余与无冗余，避免夸大在线策略。<br>**代理实验** · 从路由轨迹估计每个热点驻留期少等的总时间，与复制权重和切换映射的实测成本对照。没有迁移事件时只给可接受成本上限。 |
| **专家放 CPU 是搬权重还是搬激活？**<br>[Fiddler](03-offload-1.md#怎样按设备特性选择专家或子算子落点) · [KTransformers](03-offload-1.md#怎样按设备特性选择专家或子算子落点) | Fiddler 在单卡混合执行 Mixtral-8×7B，15 组单请求对 llama.cpp 平均 1.26×。换到双路 Xeon 8452Y、A100 和 DS-V3/V2.5、Qwen2 MoE 后，KTransformers 关闭 deferral 的 BF16 decode 对 Fiddler 为 2.42–4.09×；两个倍率不能相乘。 | 锁定实际执行专家集合、CPU 线程和 NUMA。延迟执行部分专家会改语义，应把质量和无跳过路径分开。<br>**额外条件** · 需独立 CPU 专家实现及 NUMA 绑定。逐次分开发往主机的激活、取回设备的权重和重叠后等待。仅卸载 KV 不能代替专家卸载。 |
| **超长 prefill 跳过多少块才回本？**<br>[MInference 1.0](04-sparse-1.md#利用头模式或代理信号如何预选区域) · [XAttention](04-sparse-1.md#如何以低代价筛块或筛-token-并真正跳算) | MInference 在 A100、Llama-3-8B 从 100K 的 1.8× 到 1M 的 10× prefill。XAttention 在 256K、stride 16/8 对 dense 的 attention 组件为 13.5/9.8×。 | 把选块开销、遗漏重要块的质量损失、非 attention 层加回。长度和计时边界都不同，组件峰值不决定 TTFT。<br>**代理实验** · 固定模型、序列和分块，先测 dense attention 占 TTFT 的份额。即使把该段完全消去，剩余时间仍超标时，单改选块无法达标。 |
| **逐步选历史会吃掉 decode 收益吗？**<br>[LServe](04-sparse-1.md#解码如何复用选页结果并减少历史读量) · [LycheeDecode](04-sparse-1.md#解码如何复用选页结果并减少历史读量) | LServe 在 A100、两款模型的 decode 吞吐对 vLLM 平均 1.5×。LycheeDecode 在 128K、B1、预算 4096 下对全注意力最高 2.7×，对 TidalDecode 为 1.73×。 | 同样预算下同时给 dense 与已有稀疏基线。增加刷新间隔后再看突发跨段引用能否找回。<br>**额外条件** · 需要同模型的 dense 与稀疏路径及可调的刷新周期。把刷新步、复用步和漏召回后的补读分别计时，检查最坏间隔。 |

### 问题速查

括号为论文数。每篇只在一个小问题下完整收录，跨问题对照沿用同一条目。

- **Expert Routing & Communication** · [传输拓扑与中间拷贝如何影响 dispatch？](01-routing.md#传输拓扑与中间拷贝如何影响-dispatch)（6） · [专家何时可以先算、回传何时真正完成？](01-routing.md#专家何时可以先算回传何时真正完成)（7） · [如何应对分组矩阵偏斜和权重流量？](01-routing.md#如何应对分组矩阵偏斜和权重流量)（3） · [改变激活和连接能省掉哪些通信？](01-routing.md#改变激活和连接能省掉哪些通信)（3） · [能否改变路由来换取容量或时延？](01-routing.md#能否改变路由来换取容量或时延)（7）
- **Placement, Balance & MoE Serving** · [如何给热点分副本并匹配物理拓扑？](02-placement.md#如何给热点分副本并匹配物理拓扑)（4） · [均衡目标该看每步负载还是活跃专家数？](02-placement.md#均衡目标该看每步负载还是活跃专家数)（3） · [容量规划如何联合考虑计算与存储层？](02-placement.md#容量规划如何联合考虑计算与存储层)（2） · [用预测还是在途路由决定下一次搬迁？](02-placement.md#用预测还是在途路由决定下一次搬迁)（5） · [负载已经倾斜时从哪里借权重和算力？](02-placement.md#负载已经倾斜时从哪里借权重和算力)（6） · [能否通过重排请求避免移动专家？](02-placement.md#能否通过重排请求避免移动专家)（5） · [如何在线调整专家并行组成员？](02-placement.md#如何在线调整专家并行组成员)（1）
- **Expert Offload & Heterogeneous Execution** · [怎样预判下一批所需专家？](03-offload-1.md#怎样预判下一批所需专家)（5） · [预取之后该保留哪些专家？](03-offload-1.md#预取之后该保留哪些专家)（2） · [缺失专家怎样分批搬入并避免阻塞？](03-offload-1.md#缺失专家怎样分批搬入并避免阻塞)（6） · [怎样按设备特性选择专家或子算子落点？](03-offload-1.md#怎样按设备特性选择专家或子算子落点)（4） · [如何跨批或跨阶段重叠 CPU 与 GPU 工作？](03-offload-1.md#如何跨批或跨阶段重叠-cpu-与-gpu-工作)（5） · [如何从常驻专家中让出 KV 与循环状态空间？](03-offload-1.md#如何从常驻专家中让出-kv-与循环状态空间)（3） · [专家压缩与替代执行各自损失什么？](03-offload-2.md#专家压缩与替代执行各自损失什么)（7）
- **Sparse Attention & Conditional Compute** · [利用头模式或代理信号如何预选区域？](04-sparse-1.md#利用头模式或代理信号如何预选区域)（4） · [如何以低代价筛块或筛 token 并真正跳算？](04-sparse-1.md#如何以低代价筛块或筛-token-并真正跳算)（4） · [解码如何复用选页结果并减少历史读量？](04-sparse-1.md#解码如何复用选页结果并减少历史读量)（7） · [不读全部 value 如何估计输出？](04-sparse-1.md#不读全部-value-如何估计输出)（2） · [主机 KV 如何赶上稀疏 attention？](04-sparse-1.md#主机-kv-如何赶上稀疏-attention)（2） · [FFN 的零值和低贡献通道能否转成批级跳算？](04-sparse-1.md#ffn-的零值和低贡献通道能否转成批级跳算)（5） · [专家权重如何在推理前压缩？](04-sparse-2.md#专家权重如何在推理前压缩)（1） · [跳过层以后如何维护服务状态？](04-sparse-2.md#跳过层以后如何维护服务状态)（1） · [哪些 token 不再需要进入高层？](04-sparse-2.md#哪些-token-不再需要进入高层)（2）

<a name="papers-91"></a>

<a name="papers-103"></a>

<a name="papers-113"></a>

## Papers (112)

Entries marked **[full-text pending]** identify the remaining evidence gap. Keep kernel benchmarks, hardware simulations and online serving results separate.

- [Expert Routing & Communication](01-routing.md)（26 篇）
- [Placement, Balance & MoE Serving](02-placement.md)（26 篇）
- [Expert Offload & Heterogeneous Execution · 1/2](03-offload-1.md)（25 篇）
- [Expert Offload & Heterogeneous Execution · 2/2](03-offload-2.md)（7 篇）
- [Sparse Attention & Conditional Compute · 1/2](04-sparse-1.md)（24 篇）
- [Sparse Attention & Conditional Compute · 2/2](04-sparse-2.md)（4 篇）
