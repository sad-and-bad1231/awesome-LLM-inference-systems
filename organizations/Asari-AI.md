# Asari AI

[← Organizations](README.md) · [Autonomous optimization](../frontiers/README.md#autonomous-inference-engine-evolution-separate-engine-evolution-from-rsi)

The engine study, hosted endpoint and closed-loop agent tests measure different things. A faster kernel, a shorter queue and fewer model calls can all improve perceived latency; only the first changes kernel time.

| Question | What the first-party source shows | What to carry forward |
|---|---|---|
| **Did changing vLLM improve serving?** | The [July engineering report](https://asari.ai/blog/inference-optimization) compares modified and stock vLLM 0.23 on 8×B200 for DeepSeek V4 Pro and GLM 5.2. Across selected maximum concurrencies the authors report up to 16% improvements in throughput and interactivity; each concurrency took about one day of search. Changes included small-M GEMMs and glue code, not just server flags. | InferenceX and default vLLM bench produced different request/batch patterns at high concurrency. Compare each change to its own baseline under the **same client**, not to an absolute value from the other driver. |
| **How was correctness or learning tested?** | The same report compares token-level probability distributions on multilingual C4 prompts. A workflow lesson transferred from DeepSeek to GLM reportedly avoided a 44-minute wait on a distributed deadlock. | The first tests output drift without proving bitwise equivalence. The second is a documented transfer case, not evidence that every new task gets faster; a held-out, budget-matched agent ablation would answer the latter question. |
| **What can an API user actually measure?** | The [service page](https://asari.ai/) advertises 500+ tokens/s **per user**, defined there as AgentX p90 end-to-end normalized interactivity for V4.1 Flash. The [API documentation](https://docs.asari.ai/) exposes an OpenAI-compatible client and a versioned model ID. | This is a hosted workload metric, not aggregate throughput, per-layer latency or a speedup against stock vLLM. The separate GLM 5.3 AgentX rates on B200 and MI350X lack a matched stock-engine control; they do not extend July’s speedup curve. |

## Does a faster component finish the job sooner?

- **Queue or decode?** [Fast mode](https://docs.asari.ai/inference/fast-mode.md) changes queue priority, not token generation once admitted. The [model matrix](https://docs.asari.ai/models.md) explicitly excludes both V4.1 Flash 1017 and its Flex variant: a priority request falls back to the standard tier. Check the returned tier. Flex instead trades per-request speed for concurrency.
- **Cloud planner or local action?** [Computer-use study](https://asari.ai/blog/computer-use-agents): DeepSeek V4.1 Flash plans, Mac-side models target clicks, uncertain selections trigger a second check and possibly visual fallback. With action batching and a fresh VM per macOSWorld task, Asari reports 15 s median vs 47 s for GPT-6.2 Sol, but 119 vs 130 completions out of 151. The study does not give a matched-success speedup.
- **Does numerical agreement survive control feedback?** In the [robotics report](https://asari.ai/blog/robotics-inference), a Cosmos3 optimization passed offline numerical tests but lost 11.6 percentage points of simulated manipulation success. The corrected engine retained 1.25× speed vs compiled PyTorch. In the separate π0.5 H100 sweep, compare success at fixed network RTT under a 20 Hz virtual clock, not as physical-robot results.

Use the report for experimental design and the API docs for the client contract. Neither publishes a general-purpose optimizer implementation. [Frontiers](../frontiers/README.md#autonomous-inference-engine-evolution-separate-engine-evolution-from-rsi) compares Asari's evidence with other optimization loops.
