# 分布式与分离式服务 · Fleet Scaling & Reliability · 2/2

[← 专题入口](../../distributed-serving.md) · [工业实现](../industry.md) · [组织与固定平台](../platform.md) · [研究问题与论文](README.md) · [问题速查](README.md#问题速查) · [上一册](04-fleet-1.md) · [下一册](05-heterogeneous.md)

#### 相邻系统：Agent 外部状态与 RL 权重分发

这里搬运的不一定是生成中的 KV：外部查询结果、工作流状态和 rollout 权重分别衡量。

##### 外部环境状态和策略权重怎样在集群中流动？

**同题辨析** · Cortex 复用外部查询，SAGE 错峰放行工作流，TensorHub 分发策略权重。[SAGE 图 6](https://raw.githubusercontent.com/mlresearch/v306/main/assets/liu26co/liu26co.pdf#page=8) 的多工作流争用下，错峰使 P99 从 77 降到 33 s，吞吐也从 43.6 降到 30.7 任务/s。要判断推理是否受益，固定提交速率并从入口计时，核对等待是否移到准入之前、执行时状态版本是否仍有效。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [Cortex: Achieving Low-Latency, Cost-Efficient Remote Data Access For LLM via Semantic-Aware Knowledge Caching](https://www.usenix.org/conference/nsdi26/presentation/ruan-cortex) | NSDI 2026 | **[problem]** Agent 反复访问跨区搜索或代码资源，远端 RPC 延迟和费用会超过本地推理的优化空间。<br>**[gap]** exact-match cache 漏掉语义等价的请求，直接按向量命中又可能返回错误知识。<br>**[approach]** Cortex 将语义元素和成本元数据绑在一起，先召回再由共址的轻量模型判断能否复用。<br>**[evidence]** [正式稿 Fig. 7](https://www.usenix.org/system/files/nsdi26-ruan-cortex.pdf#page=11) 在 H100 集群模拟跨区访问，Search-R1-7B 用 Zipf 0.99 搜索负载在 Musique 上较 exact cache 最高 3.6× 吞吐、85% 以上命中；Fig. 9 Qwen3-8B 的 SWE-Bench 约 +20% 吞吐。<br>**[takeaway]** 这是 Agent 外部知识而非模型 KV；正式稿为 85% 和 20%，不要引用 USENIX 摘要网页的误排倍率。 |
| 2026 | [SAGE: A Dataflow-Native Framework for Modular, Controllable, and Transparent LLM-Augmented Reasoning](https://proceedings.mlr.press/v306/liu26co.html) | ICML 2026 | **[problem]** 检索、生成、存储和工具以 RPC 各自扩容时，下游堵塞会沿 Agent 工作流放大尾延迟。<br>**[gap]** 每段只调自己的吞吐和队列，无法统一控制入口并看到等待由哪个算子造成。<br>**[approach]** SAGE 将声明式工作流编成带有界队列和背压的执行计划，在共同控制面做 admission 和 operator 级观测。<br>**[evidence]** [正式稿 PDF](https://raw.githubusercontent.com/mlresearch/v306/main/assets/liu26co/liu26co.pdf) §5.5 Fig. 6 用 16 台 CPU 节点共享 A6000 上的 Qwen2.5-3B-Instruct，多工作流争用时错峰 admission 对同时启动将 P99 从 77 s 降至 33 s，吞吐从 43.6 降至 30.7 tasks/s。<br>**[takeaway]** 降低利用率换尾延迟不是免费加速；这是工作流执行而非 vLLM token scheduler 的实验。 |
| 2026 | [TensorHub: Scalable and Elastic Weight Transfer for LLM RL Training](https://arxiv.org/abs/2604.09107) | SOSP 2026 (preprint Apr; UW–ByteDance Seed) | **[problem]** RL rollout 扩缩容或训练更新权重时，大批 rollout 同时拉同一份 tensor 会堵住 trainer 出口。<br>**[gap]** 固定 collective group 在节点弹性变化下协调重，所有副本直接拉 trainer 又易争用。<br>**[approach]** TensorHub 用全局引用目录和拓扑感知的流水 P2P 转发，让最先接收的 rollout 自己成为中继。<br>**[evidence]** [§5.1 Fig. 7a](https://arxiv.org/pdf/2604.09107v2#page=10) 在每机 8 张 Hopper GPU、400 Gbps IB 的平台上，8 GPU worker group 的单 shard 50 GB 微基准中为 2.2 s、22 GB/s，NCCL/UCX 分别为 18.8/18.1 GB/s。<br>**[takeaway]** 这里传的是 RL rollout 权重而非在线用户 KV，吞吐对比也不是训练或 rollout 完成时间。 |
