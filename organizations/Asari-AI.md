# Asari AI

[← Organizations](README.md) · [Autonomous optimization](../frontiers/README.md#autonomous-inference-engine-evolution-separate-engine-evolution-from-rsi)

Asari provides two different kinds of evidence: a **paired engine-optimization experiment** on DeepSeek V4 Pro and GLM 5.2, and a **hosted DeepSeek V4.1 Flash** endpoint. The product number is not a replication or continuation of the paper-style experiment.

| Question | What the first-party source shows | What to carry forward |
|---|---|---|
| **Did changing vLLM improve serving?** | The [July engineering report](https://asari.ai/blog/inference-optimization) compares modified and stock vLLM 0.23 on 8×B200. Across selected maximum concurrencies the authors report up to 16% improvements in throughput and interactivity; each concurrency took about one day of search. Changes included small-M GEMMs and glue code, not just server flags. | InferenceX and default vLLM bench produced different request/batch patterns at high concurrency. Compare each change to its own baseline under the **same client**, not to an absolute value from the other driver. |
| **How was correctness or learning tested?** | The same report compares token-level probability distributions on multilingual C4 prompts. A workflow lesson transferred from DeepSeek to GLM reportedly avoided a 44-minute wait on a distributed deadlock. | The first tests output drift without proving bitwise equivalence. The second is a documented transfer case, not evidence that every new task gets faster; a held-out, budget-matched agent ablation would answer the latter question. |
| **What can an API user actually measure?** | The [service page](https://asari.ai/) advertises 500+ tokens/s **per user**, defined there as AgentX p90 end-to-end normalized interactivity for V4.1 Flash. The [API documentation](https://docs.asari.ai/) exposes an OpenAI-compatible client and a versioned model ID. | This is a hosted workload metric, not aggregate throughput, per-layer latency or a speedup against stock vLLM. The API does not establish that the endpoint uses July's hardware, serving version or patches. |

Use the report for experimental design and the API docs for the client contract. Neither publishes a general-purpose optimizer implementation. [Frontiers](../frontiers/README.md#autonomous-inference-engine-evolution-separate-engine-evolution-from-rsi) compares Asari's evidence with other optimization loops.
