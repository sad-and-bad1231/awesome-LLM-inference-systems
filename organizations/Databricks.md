# Databricks

A model-serving operator with first-party disclosure of **large-scale production inference optimization** across kernel, CPU bottlenecks and request routing. Enterprise ML serving is broader than generative autoregressive decode.

[← Organizations](README.md)

## Public systems evidence

| Source | Concrete mechanism / workload | Critical evidence boundary |
|---|---|---|
| [Superhuman × Databricks correction service](https://www.databricks.com/blog/how-superhuman-and-databricks-built-200k-qps-inference-platform-together) (2026-05-08) | At roughly 50 input / 50 output tokens, per-channel FP8 Q/K/V, output and MLP projections improved pod QPS by up to 30%; several RPC processes fed the fast GPU instead of serializing preparation on one CPU process. **KV stayed unquantized.** | 750→1,200 QPS per H100 pod is the **combined** result. More than 200k QPS and sub-second p99 are fleet figures. The authors checked correction quality; neither the precision tradeoff nor QPS transfers to long-context generation. |
| [Model-adaptive AI serving platform](https://www.databricks.com/blog/ai-serving-platform-adapts-your-model) (2026-06-10) | Model/traffic-aware resource selection, serverless autoscaling and adaptive execution controls across models from classic ML to LLM. | One published platform encompasses **heterogeneous ML tasks**. Vendor-wide peak QPS and millisecond P99 must not be presented as token-streaming LLM benchmarks. |
| [DBRX model and Figure 2](https://www.databricks.com/blog/introducing-dbrx-new-state-art-open-llm) | Databricks' own MoE chooses 4 of 16 experts (36B active of 132B total). The 16-bit TensorRT-LLM comparison uses node-wide TP, ~2,000 input / 256 output tokens and one new user/s. | Compare active compute and resident weights separately; the separately quoted 8-bit hosted token rate is not a point on that 16-bit curve. |
| [Provisioned model units](https://docs.databricks.com/aws/en/machine-learning/foundation-model-apis/model-units) · [benchmark notebook](https://docs.databricks.com/aws/en/machine-learning/foundation-model-apis/prov-throughput-run-benchmark) | Capacity is workload-dependent: Databricks' Llama 4 Maverick example estimates 3,250 tokens/s for 50 model units at 3,500 input / 300 output tokens. The notebook sweeps concurrency and plots aggregate output throughput against request latency. | A model unit is not a GPU, a fixed QPS allotment, or a guarantee for another length mix. After saturation, concurrency can increase queue time without increasing throughput. |

## Fleet versus single-pod diagnosis

For the correction service, Kubernetes round robin produced hot pods at high load. The production router sampled two candidates and chose the one with fewer active requests; autoscaling separately used mean per-pod concurrency. Profile CPU preparation and idle GPU gaps **inside** a pod, then check the **distribution** of in-flight work across pods. Faster GEMMs will not correct an imbalanced queue. [Fleet design and rollout](https://www.databricks.com/blog/how-superhuman-and-databricks-built-200k-qps-inference-platform-together)

## Where request counts stop working

The [multi-tenant LLM platform](https://www.databricks.com/blog/reliable-llm-inference-scale) uses Dicer to route by estimated **model units**, not the short correction service’s request counts. Its example cost is `αI + βO + γ(I + O)²` for input/output lengths I/O, with coefficients calibrated by model and hardware. Two requests with equal total tokens can cost different amounts when one spends more tokens decoding. Output length is unknown at admission: compare **predicted versus realized** load before tuning the autoscaler.

Two other bottlenecks can look like insufficient GPU capacity:

- **Before deployment.** [Kimi K3 distribution](https://www.databricks.com/blog/how-we-ship-terabyte-llm-models-50x-faster): parallel streams shared a single HTTP/2 connection window. Independent connections, concurrent file copies and larger chunks/windows brought the 1.56 TB upload to 32 minutes and replication to all regions to about three hours. The week-long K3 baseline was projected; K2.7’s reported upload went from roughly 12 hours to 14 minutes. Neither timer covers GPU model loading.
- **Before engine admission.** In the [multimodal incident](https://www.databricks.com/blog/reliable-llm-inference-scale), image preprocessing saturated CPU. Switching to Torchvision and tuning `OMP_NUM_THREADS` together more than tripled completed requests/s at unchanged load and replica count. Check CPU throttling and engine arrivals before blaming the vision encoder.

**Status:** first-party + partner engineering reports and product docs; no independent local replay.
