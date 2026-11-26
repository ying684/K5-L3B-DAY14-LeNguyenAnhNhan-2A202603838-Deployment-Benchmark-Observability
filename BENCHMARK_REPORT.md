# Benchmark & Observability Report — Day 14

**Run environment** · Windows, Python 3.11.18, local mock agent, 26 November 2026.

## 1. Service objectives

The load runner used p95 ≤ 500 ms and error rate ≤ 2%. The final evaluation requires 23/23 correct with zero regressions.

## 2. Performance

Each row represents 300 requests to v2. Throughput peaked at 82.8 requests/s at concurrency 50, then fell to 51.99 at 100 while p95 rose to 5,059.2 ms. The observed slowdown is consistent with queueing under load.

In the develop app, a single five-character question produced histogram count 1 and sum 5 in agent_question_length_chars. The HTTP request counter accumulates calls, and the in-flight gauge tracks current work. Route-template labels keep arbitrary URL paths from creating a separate time series for each request.

| Concurrency | RPS | p50 (ms) | p95 (ms) | p99 (ms) | Error rate | SLO | Evidence |
|---:|---:|---:|---:|---:|---:|---|---|
| 1 | 4.22 | 187.1 | 226.3 | 1702.1 | 0.33% | Pass | [load_v2_c1](reports/load_v2_c1.json) |
| 10 | 45.37 | 184.4 | 221.1 | 1659.1 | 0.00% | Pass | [load_v2_c10](reports/load_v2_c10.json) |
| 50 | 82.8 | 224.0 | 1151.2 | 1723.6 | 0.67% | Fail | [load_v2_c50](reports/load_v2_c50.json) |
| 100 | 51.99 | 1097.3 | 5059.2 | 5237.4 | 0.67% | Fail | [load_v2_c100](reports/load_v2_c100.json) |

### Tail latency at concurrency 20

| Slow rate | Average (ms) | p95 (ms) | p99 (ms) | Evidence |
|---:|---:|---:|---:|---|
| 0 | 181.5 | 216.0 | 236.8 | [load_v2_slow_0](reports/load_v2_slow_0.json) |
| 0.03 | 213.5 | 216.4 | 1695.6 | [load_v2_slow_0.03](reports/load_v2_slow_0.03.json) |
| 0.1 | 323.4 | 1678.0 | 1708.0 | [load_v2_slow_0.1](reports/load_v2_slow_0.1.json) |

At a 3% slow-request rate, p95 stayed near the zero-slow baseline while p99 rose from 236.8 to 1,695.6 ms. At 10%, enough requests were slow to move p95 as well. A mean alone would hide the frequency of these long waits.

## 3. Answer quality

Both baseline runs used the original knowledge base with injected errors disabled. Costs are simulated USD.

| Version | Correct | Accuracy | Avg tokens | Total cost | Cost per correct | Quality gate | Evidence |
|---|---:|---:|---:|---:|---:|---|---|
| v1 | 1/23 | 4.35% | 56.4 | 0.000394 | 0.00039435 | Fail | [eval_v1](reports/eval_v1.json) |
| v2 | 21/23 | 91.30% | 109.3 | 0.000764 | 3.639e-05 | Pass | [eval_v2](reports/eval_v2.json) |
| v2 after KB fix | 23/23 | 100% | 112.7 | 0.000782 | 3.4e-05 | Pass (100%) | [eval_v2_fixed](reports/eval_v2_fixed.json) |

The original v2 run had zero regressions against v1. Two questions returned the generic fallback answer.

| Question | Missing terms in original v2 |
|---|---|
| security-02 | token, hết hạn, chữ ký |
| scaling-03 | cpu, memory, custom metrics |

The development knowledge base now explains signed JWTs and expiry, and identifies CPU, memory and custom metrics as HPA inputs. After restarting v2, the evaluator compared every question to the original v2 baseline. It returned exit code 0 at the 100% threshold with zero regressions. A required CI job can run this same command and use its nonzero exit status on a regression or threshold miss to block a merge.

## 4. Observability

The following readings use the Grafana dashboard queries at 2026-11-26T16:18:02+00:00. The stack had three agents behind Nginx. During this experiment the small mock model was configured with a 20% upstream error rate and a 30% slow-request rate.

Over the one-minute window, /ask received 15.31 requests/s with 18.88% server errors. Average latency was 568.0 ms and histogram-estimated p95 was 1893.7 ms. The slow-request setting pushed the upper tail well above the mean.

The traffic panel showed 172.20.0.4:8000 at 5.07 req/s, 172.20.0.8:8000 at 5.22 req/s, 172.20.0.9:8000 at 5.02 req/s. Token rates were input 911.8/s, output 485.5/s. The v2 prompt includes retrieved context, which adds input tokens. Nginx returned 404 for /metrics; Prometheus scrapes each agent on the internal network.

### Alert experiment

Elapsed time starts when the configuration change was requested. A three-second polling loop recorded first observed firing. Both faults were enabled in the same run, so the timings include agent recreation and Prometheus evaluation.

| Change | Alert | First observed firing |
|---|---|
| MOCK_ERROR_RATE=0.2 | AgentHighErrorRate | 102.3 s |
| MOCK_SLOW_RATE=0.3 | AgentHighLatencyP95 | 162.4 s |

The two alerts were simultaneously firing at 2026-11-26T16:16:32.656537+00:00. Model-cost, paused-replica and v1 quality experiments were outside this combined run. The earlier v1 evaluation shows how a quality gate can detect a regression that infrastructure metrics alone would miss.

### Trace and log correlation

The slow successful request had trace ID `72a1794d7b085ae4f2029b5edecbf36e`. The full POST /ask span took 1789.67 ms. Its longest leaf operation, `chat mock-llm-small`, accounted for 1762.20 ms (98.47%). This log line has the same trace ID:

~~~json
{"ts": "2026-11-26T16:16:48.344960+00:00", "level": "INFO", "service": "observable-agent", "instance": "793cfbfa3374", "event": "http_request", "trace_id": "72a1794d7b085ae4f2029b5edecbf36e", "span_id": "d5c779ea8845dbdc", "request_id": "7f3347d6d773", "method": "POST", "route": "/ask", "status": 200, "ms": 1788.9}
~~~

The separate error trace `c9d040a5703811b10e309c2abe70eb67` contains an exception event on `chat mock-llm-small`. Captured evidence: [Grafana](screenshots/grafana-dashboard.png), [slow trace](screenshots/jaeger-slow-trace.png), [error trace](screenshots/jaeger-error-trace.png), and [two firing alerts](screenshots/prometheus-alert-firing.png).

## 5. Scaling

Locust ran headless against Nginx for two minutes per run, with 100 users and a spawn rate of 10/s. Both runs used v2, the small mock model, 120 ms base latency, zero injected slow requests and a 1% injected error rate. Each row comes from the final Aggregated CSV row (POST /ask plus GET /health).

| Replicas | Requests | RPS | p50 (ms) | p95 (ms) | p99 (ms) | Failures | Evidence |
|---:|---:|---:|---:|---:|---:|---:|---|
| 1 | 8064 | 67.45 | 190 | 230 | 330 | 77 | [scale_1_stats.csv](benchmark-results/scale_1_stats.csv) |
| 3 | 8129 | 67.95 | 190 | 220 | 240 | 76 | [scale_3_stats.csv](benchmark-results/scale_3_stats.csv) |

At the same user count, p95 moved from 230 to 220 ms and throughput from 67.45 to 67.95 requests/s. Each simulated user waits 0.5–2 seconds between tasks, and each model call retains its own latency. Adding replicas at this fixed workload does not imply a threefold rise in throughput.

## 6. Conclusions

The local tests showed three distinct effects. Rare delays first appeared at p99. Retrieval corrected answers at a higher token cost per question. Under injected faults, a trace and its matching log identified the model-call span within a specific slow request. A scheduled evaluation could complement the infrastructure alerts by tracking answer quality over time.
