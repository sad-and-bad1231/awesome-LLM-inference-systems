# 运行时与调度 · Agent & Workflow Serving · 3/3

[← 专题入口](../../runtime-scheduling.md) · [工业实现](../industry.md) · [组织与固定平台](../platform.md) · [研究问题与论文](README.md) · [问题速查](README.md#问题速查) · [上一册](06-agent-2.md)

#### W4 Edge workflow and changed application state

Bound the work by its physical action, voice context, plan-cache or changed on-device prompt contract.

##### 端侧动作、语音和持续变化输入如何改变调度？

**同题辨析** · AgenticCache 验证旧计划，VLASH 预测动作后的状态。[VLASH 表 II](https://arxiv.org/pdf/2512.01031v2#page=7) 在 H100、50 Hz、每段 25 步时，同步与异步推理均耗时 23.2 ms，推算的最大反应时间却相差一整段的 500 ms。改变打断时刻，测首次正确动作和任务成功率。语音另查首段有效音频，GUI 查操作时的界面版本。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [AgenticCache: Cache-Driven Asynchronous Planning for Embodied AI Agents](https://proceedings.mlsys.org/paper_files/paper/2026/hash/c66a9db149261435664284a20b6f1d42-Abstract-Conference.html) | MLSys 2026 | **[problem]** 具身多智能体在重复场景中逐步调用 planner，很多相邻计划状态可复用。<br>**[gap]** 只记 prompt/KV 仍要调用大模型，盲用旧计划又可能和环境分歧。<br>**[approach]** 缓存计划转移并异步更新和验证，状态不匹配时继续调用 planner。<br>**[evidence]** MLSys 表 4，RTX 4090 工作站运行仿真，规划器经 OpenAI API 调用。冷启动长程任务对 CoELA，GPT-5 耗时 11.57→6.19 小时，但成功率 82.2%→80.6%；GPT-5-nano 同组则是 42.8%→62.8%。<br>**[takeaway]** 复用的是环境相关的计划与转移，不是 KV；冷热缓存、模型和任务长度会改变命中及错误代价，汇总的成功率改善并不保证任一配置不回退。 [全文](https://proceedings.mlsys.org/paper_files/paper/2026/file/c66a9db149261435664284a20b6f1d42-Paper-Conference.pdf) |
| 2026 | [VLASH: Real-Time VLAs via Future-State-Aware Asynchronous Inference](https://arxiv.org/abs/2512.01031) | IROS 2026 (MIT Han Lab 公开列示；2025 arXiv preprint) | **[problem]** 视觉语言动作模型同步生成让 action loop 阻塞，朴素异步会在旧状态上执行动作。<br>**[gap]** 执行不中断本身不解决预测错位与反应慢问题。<br>**[approach]** VLASH 以预测未来机器人状态来训练/推理，生成与执行重叠，并另做 action quantization。<br>**[evidence]** 表 II 在 H100 上以 π0.5、单图、50 Hz、每段 25 步测得同步与 VLASH 单次推理均为 23.2 ms。按同步 `500 + 2L`、异步 `2L` 算得最大反应延迟从 546.4 降到 46.4 ms（11.8×）；同表 RTC 为 96.8 ms，后两者相差约 2.1×。<br>**[takeaway]** 消掉的是上一段动作的等待窗口。这里的最大反应延迟由执行时长和推理时长推算，不能替代实机任务成功率或闭环完成时间。 [全文](https://arxiv.org/pdf/2512.01031v2) |
| 2026 | [Scalable Context Orchestration for Serving LLMs Over Voice](https://doi.org/10.1145/3830418.3843860) | SOSP 2026 (official; [author preprint](https://arxiv.org/abs/2609.04288)) | **[problem]** 连续语音中转录、音频 fidelity 与 turn-taking 控制共同决定交互延迟和 token 成本。<br>**[gap]** 只存文本可能丢音频信息，整段保留音频又昂贵且不耐网络丢包。<br>**[approach]** llmovoice 将语音变成可选择不同 fidelity 的交互单元，并控制断点与上下文选择。<br>**[evidence]** §5 表 2、图 9，对默认 OpenAI Realtime API，MSP-PODCAST 每轮成本降至 1/24.9，保留 GPT-4o 评审分的 88.7%。RT2 上成本降至 1/4.4，保留 98.7%。<br>**[takeaway]** 若假设 OpenAI 缓存率为 100%，MSP 的成本比缩至 1.8×。这是 API 价格和模型评分的联合对照，不给出硬件加速比或绝对准确率。 [全文](https://arxiv.org/pdf/2609.04288v1) |
| 2026 | [MobiInfer: Accelerating On-Device GUI Agents with Workload-Aware Inference](https://arxiv.org/abs/2611.08496) | arXiv 2026 (preprint) | **[problem]** 端上 GUI agent 反复 prefill 相似 prompt，结构化输出与 app 操作还引入累积延迟。<br>**[gap]** 只换模型或调整一处 decode 不一定降低任务墙钟时间。<br>**[approach]** MobiInfer 按 GUI 调用形状复用 prompt 工作并加速结构化解码，保持已有模型不重训。<br>**[evidence]** OnePlus 13、OPPO Find X8 和 Redmi K50 上以 INT8 MAI-UI-2B、GELab-Zero-4B 跑 AndroidWorld 与 111 项实机任务，对部署版 MNN 平均 2.4× E2E 加速，任务成功率和存储另报。<br>**[takeaway]** Table 2 的逐步配对检查表明 canonical prompt＋pruned vocab 的动作类型准确度为 91.3%，原始 MNN 为 91.8%，与基线动作类型吻合 98.1%，此项忽略坐标和参数差异；更快的格式生成不是逐步输出相同。 [全文](https://arxiv.org/pdf/2611.08496v1) |
