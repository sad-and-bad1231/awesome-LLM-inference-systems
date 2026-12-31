# 研究前沿 · 研究问题与论文

[← 前沿入口](../README.md) · [工业实现](../industry.md) · [组织与固定平台](../platform.md)

按系统问题回到八个专题的原始条目。这里保留跨专题的约定、反例和待观察方向。

| 范式与问题 | 先查执行路径 | 再查实验条件 |
|---|---|---|
| [Agent 会话](agent.md) · 分支恢复时，哪个副本能及时提供有效前缀？ | [工业实现](../industry.md#agent-会话能回到哪个副本) | [实验与复核](../platform.md#agent-回放与前缀恢复) |
| [引擎演化](evolution.md) · 重新启动搜索后，收益来自已有补丁还是过往经验？ | [工业实现](../industry.md#引擎演化的上线条件) | [实验与复核](../platform.md#区分搜索继承与跨任务迁移) |
| [扩散推理](diffusion.md) · 提议、验证、去噪和最终提交各算哪一步？ | [工业实现](../industry.md#扩散模型的提议与提交) | [实验与复核](../platform.md#在固定版本追踪-canvas) |
| [共享证据](shared-evidence.md) · 同一份文档上的多个判定还能保持独立吗？ | [工业实现](../industry.md#共享文档中的独立判定) | [实验与复核](../platform.md#一份文档中的多个判断能否重排) |
| [实时交互](interactive.md) · 回放到哪一帧，才算反馈真的交付？ | [工业实现](../industry.md#实时交互的取消和交付) | [实验与复核](../platform.md#一边说话一边等工具结果) |

## Watching, not yet promoting

- **[Reasoning/test-time-compute control](https://proceedings.iclr.cc/paper_files/paper/2026/hash/ae8d4084f418bb51575c2ca6c658a05b-Abstract-Conference.html).** Plan-and-Budget (Table 3) changes subtask token allocations. Before using them as [queue priorities](../../topics/runtime-scheduling/papers/01-batching-1.md#如何把截止期或服务率化为队列优先级), include the planner’s work and test quality and deadline attainment under contention.
- **Separate accelerator-sharing contracts.** [Weave](https://www.usenix.org/conference/osdi26/presentation/wu-tianyuan) budgets [RL job slowdown](../../topics/runtime-scheduling/papers/04-preemption.md#推理每步还能容纳多少训练工作) against solo execution. [llm-d](https://llm-d.ai/blog/rl-post-training-co-operative-time-slicing) interleaves cooperative RL phases. [Berth](../../topics/runtime-scheduling/papers/04-preemption.md#后台工作在哪个边界让出设备才能保住前台时限) controls background kernel submissions. Its [vLLM study, §5.8](https://arxiv.org/pdf/2611.25091v1#page=11) uses iteration slack to preserve background throughput. It cannot see request queues or reserve KV capacity.
- **Request-owned model updates.** [RW-TTT](../../topics/runtime-scheduling/papers/01-batching-2.md#音频与有状态生成怎样按就绪时间推进) batches reads and commits mutable state per owner and version. [Table 4](https://aclanthology.org/2026.emnlp-main.232/) reports 29.51 → 274.61 aggregate tok/s from serial to batched cached decode on one GPU, eight Qwen3-4B In-Place-TTT streams. Prompt state was ready. Next check whether rollback across ranks preserves owner versions.
- **[Fleet planning](../../topics/runtime-scheduling/papers/03-autoscaling.md#怎样用画像或搜索确定部署组合) versus execution.** [Koi, Table 2](https://arxiv.org/pdf/2610.24355v1#page=9) reports +17.79% mixed goodput and −20% cost/SLO token in a 104-GPU, one-provider experiment against OpenEvolve. Projected outputs for deadline-met batch jobs count in the mixed goodput. The +45.24% is a separate simulated result. Its [public executor](https://github.com/Tandemn-Labs/tandemn-koi/blob/42b4c4519e2deddb55bb11bec28b7b3a53412231/src/executor/executor.py#L11-L32) sends a plan to a downstream controller.
