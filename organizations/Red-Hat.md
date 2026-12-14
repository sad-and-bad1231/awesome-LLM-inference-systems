# Red Hat / llm-d

[← Organizations](README.md)

Red Hat is a founding contributor and distributor of **llm-d**, not the sole owner of its router or vLLM. Follow the distinction from desired service state to an individual request:

| Boundary | Primary source | What it decides |
|---|---|---|
| Create or update the service | [KServe’s LLMInferenceService reconciler](https://github.com/kserve/kserve/blob/28dda6440bb3c3a0ae1ebd474d92a5067507a578/pkg/controller/v1alpha2/llmisvc/controller.go#L310-L374) | The controller resolves base configs, reconciles model workloads and then networking/router resources. This is Kubernetes reconciliation, not the per-request endpoint choice. |
| Discover candidates and express priority | [Gateway API InferencePool schema](https://github.com/kubernetes-sigs/gateway-api-inference-extension/blob/f6274684049e1fdda587d8adfe6d7f07032c083e/api/v1/inferencepool_types.go#L57-L105) · [llm-d Router InferenceObjective v1](https://github.com/llm-d/llm-d-router/blob/8baa9fa2e85452efaddea95e12e78ad7fe8d97cc/apix/v1/inferenceobjective_types.go#L53-L91) | A pool selects pods in its namespace; an objective assigns priority to requests targeting named or label-selected pools. A priority is not a latency guarantee and does not allocate GPUs. |
| Admit and pick | [Endpoint Picker architecture](https://github.com/llm-d/llm-d-router/blob/8baa9fa2e85452efaddea95e12e78ad7fe8d97cc/docs/architecture.md#filters-scorers-and-the-data-layer) · [standalone routing experiment](https://github.com/llm-d/llm-d-router/blob/8baa9fa2e85452efaddea95e12e78ad7fe8d97cc/test/perf/config/studyanalysis/precise_prefix_scaling_analysis.md#1-executive-performance-matrix) | Filters and scorers apply the configured policy to eligible endpoints. With 10 simulator replicas, 100k-token prompts and 10 QPS, precise-prefix picker p95 was 6.78 / 4.85 / 6.65 ms at 1 / 2 / 3 EPP replicas: this measures the routing path, not GPU TTFT or a monotonic scaling law. |

## Kimi K3.1 Pro routing

The [llm-d launch post’s deployment section](https://llm-d.ai/blog/deploy-kimi-k3-1-pro-with-llm-d) describes approximate prefix matching on both tracks. The [pinned community recipes](https://github.com/llm-d/llm-d/blob/b47cd4652ad74b44184abc66682cd346ee5fffcf/guides/models/kimi-k3-1/README.md) make different decisions:

- **GB300 / vLLM, split P/D.** [Prefill publishes KV events](https://github.com/llm-d/llm-d/blob/b47cd4652ad74b44184abc66682cd346ee5fffcf/guides/models/kimi-k3-1/modelserver/gpu/vllm/base/prefill-lws.yaml#L101-L105). The [router](https://github.com/llm-d/llm-d/blob/b47cd4652ad74b44184abc66682cd346ee5fffcf/guides/models/kimi-k3-1/router/kimi-k3-1-gpu.values.yaml#L87-L112) uses a precise index with 2,048-token blocks **and** 30-second speculative indexing, so a routing prediction alone cannot certify a hit. [Only the prefill profile scores prefix overlap](https://github.com/llm-d/llm-d/blob/b47cd4652ad74b44184abc66682cd346ee5fffcf/guides/models/kimi-k3-1/router/kimi-k3-1-gpu.values.yaml#L151-L173); decode scores active requests, queue and KV utilization.
- **TPU v7x / SGLang, unified.** The [approximate LRU](https://github.com/llm-d/llm-d/blob/b47cd4652ad74b44184abc66682cd346ee5fffcf/guides/models/kimi-k3-1/router/kimi-k3-1.values.yaml#L11-L49) models HBM **plus** the HiCache host tier: (532,352 + 1,064,832) / 128 = 12,478 blocks per replica. A predicted match may still require a host reload. The [kernel’s context limit](RadixArk.md#kimi-k31-pro-context-limit) is smaller than either the modeled cache or the model window.

## Community release versus supported product

The [v1.0 milestone](https://www.redhat.com/en/about/press-releases/llm-d-1-advances-open-cost-efficient-ai-inference-production-scale) and [upstream v1.1.0 release](https://github.com/llm-d/llm-d/releases/tag/v1.1.0) are community artifacts. In v1.1 the multi-cluster routing guide is experimental; its benchmark package stays at v1.0.0 even while other core components move to v1.1.0. Read the [Red Hat component matrix](https://access.redhat.com/kb/llm-d_components) for the shipped pair (e.g., 3.5 lists llm-d 0.9 and vLLM 0.24).

The [3.4 AKS/CKS guide](https://docs.redhat.com/en/documentation/red_hat_ai_inference/3.4/html/deploy_distributed_inference_with_llm-d_on_azure_or_coreweave_kubernetes_service/pr01) explicitly labels that managed-Kubernetes deployment a Technology Preview. [Red Hat AI 3.6, Dec 8](https://www.redhat.com/en/blog/ai-agents-are-reshaping-enterprise-applications-red-hat-ai-evolving-them) makes batch inference generally available and makes P/D generally available **on OpenShift with NVIDIA GPUs over InfiniBand**. Neither an upstream tag nor that qualified GA statement establishes support on all Kubernetes/network/accelerator combinations.
