# Day 14 mission notes

## Part 1 · Development app

### Five anti-patterns

1. **Prompts in the URL.** The development handler takes a required string query parameter. FastAPI checks its presence, but the handler sets no length limit. A proxy that logs request URLs could retain the prompt. Production reads JSON manually and rejects a missing or empty question with 422. Neither handler declares a Pydantic request model. [develop/app.py L29–39](01-localhost-vs-production/develop/app.py#L29-L39) · [production/app.py L102–108](01-localhost-vs-production/production/app.py#L102-L108)
2. **Hardcoded settings.** The source includes a fake provider key, a database URL containing credentials, and fixed debug and token settings. The launcher binds to localhost on port 8000 and enables reload unconditionally. The development handler calls the mock directly without applying a model or token-limit setting. [develop/app.py L15–22](01-localhost-vs-production/develop/app.py#L15-L22) · [develop/app.py L33–39](01-localhost-vs-production/develop/app.py#L33-L39) · [develop/app.py L47–54](01-localhost-vs-production/develop/app.py#L47-L54)
3. **Sensitive data in plain-text logs.** Three print calls write the full question, configured key and answer. The literal DEBUG prefix gives operators no configurable severity filter. Anyone with access to stdout could see the contents. [develop/app.py L31–39](01-localhost-vs-production/develop/app.py#L31-L39)
4. **Missing probes.** The app exposes a home page and an ask route. The home page can demonstrate basic reachability, but it gives a load balancer no readiness signal. Both dedicated probe paths returned 404 in the verification run. [develop/app.py L25–31](01-localhost-vs-production/develop/app.py#L25-L31) · [develop/app.py L42–43](01-localhost-vs-production/develop/app.py#L42-L43)
5. **Missing application lifecycle hooks.** The development app constructs FastAPI without a lifespan hook and starts Uvicorn with reload enabled. It defines no application-specific cleanup or SIGTERM handler. Uvicorn still has its own shutdown behavior. Both examples expose the ask route without checking an API key. [develop/app.py L9–13](01-localhost-vs-production/develop/app.py#L9-L13) · [develop/app.py L29–39](01-localhost-vs-production/develop/app.py#L29-L39) · [develop/app.py L47–54](01-localhost-vs-production/develop/app.py#L47-L54) · [production/app.py L102–117](01-localhost-vs-production/production/app.py#L102-L117)

### What changes for an operator

| Feature | Development | Production and operator impact |
|---|---|---|
| Configuration | The launcher fixes the bind address, port and reload behavior. | The Settings object reads environment variables with defaults at startup. An operator can reuse an image and change its port or environment on restart. Validation requires an agent key in production, although the ask route never checks it. [develop/app.py L47–54](01-localhost-vs-production/develop/app.py#L47-L54) · [production/config.py L14–35](01-localhost-vs-production/production/config.py#L14-L35) · [production/config.py L37–50](01-localhost-vs-production/production/config.py#L37-L50) · [production/app.py L192–199](01-localhost-vs-production/production/app.py#L192-L199) |
| Health checks | No dedicated probes. | Health reports uptime. Readiness returns 503 when an in-process flag is false. A configured orchestrator can use those signals for routing and restart decisions. The example simulates startup and performs no live dependency or overload check. [production/app.py L56–65](01-localhost-vs-production/production/app.py#L56-L65) · [production/app.py L135–149](01-localhost-vs-production/production/app.py#L135-L149) · [production/app.py L152–161](01-localhost-vs-production/production/app.py#L152-L161) |
| Logging | The handler prints prompt, key and answer. | The production handler logs event names, lengths and client IP. Operators get request context without the prompt or key. The intended formatter includes time and level, but inserting a JSON-encoded message into its quoted message field can produce invalid JSON. An earlier configuration warning can also initialize logging before that formatter is installed. A JSON ingestion pipeline needs verification. [develop/app.py L31–39](01-localhost-vs-production/develop/app.py#L31-L39) · [production/app.py L24–32](01-localhost-vs-production/production/app.py#L24-L32) · [production/app.py L110–122](01-localhost-vs-production/production/app.py#L110-L122) · [production/config.py L39–50](01-localhost-vs-production/production/config.py#L39-L50) |
| Shutdown | No application cleanup hook. | The registered lifespan clears readiness, logs shutdown and briefly sleeps. The SIGTERM callback itself only logs. These are places to implement cleanup. The example neither closes a real client nor measures in-flight request loss during a rollout. [production/app.py L61–74](01-localhost-vs-production/production/app.py#L61-L74) · [production/app.py L180–189](01-localhost-vs-production/production/app.py#L180-L189) |

FastAPI TestClient confirmed development returned 422 for a missing query parameter and 200 for a supplied question. Production returned 200 for both probes after startup, 503 when the test set the readiness flag to false, and 422 for an empty JSON object.

Local Uvicorn run on port 18001, using the supplied development app:

```text
POST /ask?question=Hello
200 {"answer":"Tôi là AI agent được deploy lên cloud. Câu hỏi của bạn đã được nhận."}
```

A fresh run of the same request returned:

~~~text
200 {"answer":"Agent đang hoạt động tốt! (mock response) Hỏi thêm câu hỏi đi nhé."}
~~~

## Part 2 · Docker

1. The base image is `python:3.11`.
2. The working directory is `/app`.
3. Copying requirements before the source lets Docker reuse the dependency installation when only application code changes.
4. `CMD ["python", "app.py"]` sets a default command that an explicit run command replaces. An exec-form `ENTRYPOINT` selects the executable and normally receives the run arguments. [Development Dockerfile](02-docker/develop/Dockerfile)

Both images were built with the repo root as the build context. The production builder installs build dependencies and Python packages. The runtime starts from a separate slim base and copies the installed packages and application, leaving the builder's compiler behind. The measured difference includes both the base-image change and the build layout. [Production Dockerfile](02-docker/production/Dockerfile)

| Image | Docker inspect size (bytes) | Decimal MB |
|---|---:|---:|
| k5-day14-cp2:develop | 1,667,784,528 | 1,667.78 |
| k5-day14-cp2:advanced | 239,815,267 | 239.82 |

The reduction was **85.62%**, calculated as (development bytes − advanced bytes) / development bytes. The running development container returned HTTP 200 to `POST /ask?question=Hello` after startup.

Development container response:

```text
POST /ask?question=Hello → 200
{"answer":"Tôi là AI agent được deploy lên cloud. Câu hỏi của bạn đã được nhận."}
```

```mermaid
flowchart LR
    Client -->|HTTP port 80| Nginx -->|HTTP port 8000| Agent
    Agent -. configured dependency .-> Redis
    Agent -. configured dependency .-> Qdrant
```

Compose reported all four services healthy in project `k5-day14-docker`. The dotted edges show configured addresses and startup dependencies. The two HTTP checks exercised the Nginx-to-agent path. [Compose services](02-docker/production/docker-compose.yml) · [Nginx upstream](02-docker/production/nginx/nginx.conf) · [Agent handler](02-docker/production/main.py)

```text
GET /health → 200
{"status":"ok","uptime_seconds":11.5,"version":"2.0.0","timestamp":"2026-11-26T15:21:43.866384"}
POST /ask {"question":"Explain microservices"} → 200
{"answer":"Agent đang hoạt động tốt! (mock response) Hỏi thêm câu hỏi đi nhé."}
```

## Part 3 · Cloud deployment preparation

The supplied Railway example uses Nixpacks, sets a Uvicorn start command and declares a restart policy for one service. Redis and secrets are configured separately. The Render example declares a Python web service and a Redis service together, supplies build and start commands, and distinguishes generated secrets from manually supplied values. Both examples probe `/health`. Part 6 uses its own Dockerfile to reproduce the runtime tested locally. [Railway example](03-cloud-deployment/railway/railway.toml) · [Render example](03-cloud-deployment/render/render.yaml)

### Cloud Run pipeline

1. Cloud Build installs the requirements and invokes pytest. The test step ends with an unconditional echo, so its shell exit status can mask a test failure.
2. Docker builds the image with commit and latest tags, then pushes both tags to the project registry.
3. The deploy step selects the commit-tagged image and configures a managed Cloud Run service in Singapore with 1–10 instances.
4. The separate service manifest describes concurrency, resource limits, Secret Manager references and startup/liveness probes. The build pipeline deploys via CLI flags and does not apply this manifest. [Build pipeline](03-cloud-deployment/production-cloud-run/cloudbuild.yaml) · [Service manifest](03-cloud-deployment/production-cloud-run/service.yaml)

The [live agent](https://k5-l3b-day14-lenguyenanhnhan-2a202603838.onrender.com) returned 200, 200, 401 and 200 in the four public checks. [Deployment evidence](DEPLOYMENT.md)

## Part 4 · Authentication, rate limiting and budget

Both local servers received JSON `{"question":"Hello"}` on `POST /ask`. The development example uses an API key. The production example issues a signed JWT. The credential values and token hint are redacted.

~~~text
Development POST /ask, missing X-API-Key → 401
{"detail":"Missing API key. Include header: X-API-Key: <your-key>"}
Development POST /ask, invalid X-API-Key → 403
{"detail":"Invalid API key."}
Development POST /ask, valid X-API-Key → 200
{"question":"Hello","answer":"Agent đang hoạt động tốt! (mock response) Hỏi thêm câu hỏi đi nhé."}

Production POST /auth/token, valid demo credentials → 200
{"access_token":"[redacted]","token_type":"bearer","expires_in_minutes":60,"hint":"[redacted]"}
Production POST /ask, missing bearer token → 401
{"detail":"Authentication required. Include: Authorization: Bearer <token>"}
Production POST /ask, invalid bearer token → 403
{"detail":"Invalid token."}
Production POST /ask, valid bearer token, request 1 → 200
{"question":"Hello","answer":"Tôi là AI agent được deploy lên cloud. Câu hỏi của bạn đã được nhận.","usage":{"requests_remaining":9,"budget_remaining_usd":1.8e-05}}
Requests 2–10 → 200 each
Request 11 → 429
{"detail":{"error":"Rate limit exceeded","limit":10,"window_seconds":60,"retry_after_seconds":59}}
~~~

The supplied Part 4 examples returned 403 for a wrong credential. Part 6 separately requires 401 for both missing and wrong API keys. An earlier Part 4 development request with a valid key and an empty body returned 500 because that handler reads JSON.

The limiter protects request capacity per user over a 60-second window. The cost guard protects a dollar budget, so even infrequent calls can exhaust it if their prompts or answers are long. After a successful mock call the app estimates input and output tokens separately at twice their respective word counts. It accumulates cost at $0.00015 per 1,000 input tokens and $0.0006 per 1,000 output tokens. Before the next model call it checks the accumulated spend. Reaching the per-user daily limit triggers 402. The separate global cap returns 503. The supplied example keeps its records in process memory. Its response field named `budget_remaining_usd` actually contains cumulative spend. [Request accounting](04-api-gateway/production/app.py#L138-L160) · [Budget checks](04-api-gateway/production/cost_guard.py#L62-L95)

In an isolated FastAPI TestClient run, the per-user limit was temporarily set to $0.000001 in memory. The first call returned 200 and recorded $0.000018. The next returned the following response before reaching the model.

~~~text
402 {"detail":{"error":"Daily budget exceeded","used_usd":1.8e-05,"budget_usd":1e-06,"resets_at":"midnight UTC"}}
~~~

## Part 5 · Scaling and reliability

### Liveness and readiness

The project `k5-day14-scaling` ran three agents behind Nginx with a shared Redis service. These requests went through port 8080. The health response identifies a running instance and the Redis connection it observed. Readiness checks whether a Redis-backed agent can reach Redis to serve traffic. [Probe handlers](05-scaling-reliability/production/app.py#L187-L215)

~~~text
GET /health → 200
{"status":"ok","instance_id":"instance-9fa848","uptime_seconds":32.7,"storage":"redis","redis_connected":true}
GET /ready → 200
{"ready":true,"instance":"instance-64057b"}
~~~

### In-flight shutdown

The separate Part 5 development app ran under Linux using its documented `python app.py` entry point. After readiness returned 200, a client started the three-second mock request. SIGTERM arrived 0.51 seconds after the request started. The response completed at 3.03 seconds, followed by the lifespan cleanup and exit code 0.

~~~text
INFO:     Shutting down
"POST /ask?question=Hello HTTP/1.1" 200 OK
INFO:     Waiting for application shutdown.
✅ Shutdown complete
INFO:     Application shutdown complete.
server exit 0
~~~

A separate run with `python -m uvicorn app:app` also completed the request but the process remained alive after the 15-second exit deadline. The two launch paths gave different shutdown behavior with this app's module-level signal handler. [Shutdown code and launcher](05-scaling-reliability/develop/app.py#L175-L199)

### Shared session and replica logs

The supplied `python3 test_stateless.py` sent five sequential `POST /chat` requests to localhost:8080 and fetched history for session `1ced200d-29ec-433c-91e2-91d027f447ea`. Requests 1–5 were served by e22d48, 9fa848, 64057b, e22d48 and 9fa848 respectively (each ID has the prefix `instance-`). The history read on agent-1 returned ten messages, alternating user and assistant in the original order. The user turns covered Docker, containers, Kubernetes, load balancing and Redis. Agent-1 served only one chat turn but could read all five pairs because the instances loaded the same Redis session key. Separate in-memory dictionaries would give each replica only its own turns. This test exercised sequential requests. [Session storage](05-scaling-reliability/production/app.py#L59-L85) · [Test script](05-scaling-reliability/production/test_stateless.py)

~~~text
agent-1  | INFO:app:Starting instance instance-64057b
agent-1  | INFO:app:Storage: Redis ✅
agent-1  | INFO:     172.19.0.6:43048 - "GET /chat/1ced200d-29ec-433c-91e2-91d027f447ea/history HTTP/1.1" 200 OK
agent-2  | INFO:app:Starting instance instance-e22d48
agent-2  | INFO:     172.19.0.6:32824 - "POST /chat HTTP/1.1" 200 OK
agent-3  | INFO:app:Starting instance instance-9fa848
agent-3  | INFO:     172.19.0.6:50130 - "POST /chat HTTP/1.1" 200 OK
~~~

## Part 6 · Production readiness

Full Ubuntu WSL2 run with Docker and Python 3.11.18, exit code 0.

~~~text
  📋 Checklist Deliverable
     ✅ Dockerfile (multi-stage, < 500 MB)
     ✅ docker-compose.yml (agent + redis)
     ✅ .dockerignore
     ✅ Health check endpoint (GET /health)
     ✅ Readiness endpoint (GET /ready)
     ✅ API Key authentication
     ✅ Rate limiting
     ✅ Cost guard
     ✅ Config từ environment variables
     ✅ Structured logging
     ✅ Graceful shutdown
     ✅ Public URL ready (Railway / Render config)
----------------------------------------------------------------
  Result: 12/12 tiêu chí đạt · 43/43 checks passed
  🎉 PASS 12/12 — PRODUCTION READY! Deploy nào!
================================================================
~~~

After correcting the Docker health-check URL, the rebuilt image reached healthy on port 8123. The full WSL2 grader again returned 12/12 and 43/43 checks. During Redis outages the supplied implementation uses worker-local rate and cost counters. The four public checks are recorded in [DEPLOYMENT.md](DEPLOYMENT.md).

## AI log

| Request | Assistance received | Personal verification |
| --- | --- | --- |
| Review the assignment and plan the work against the K5 rubric. | Codex compared the rubric and submission checklist, inventoried the evidence files and ran the starter's static checker. The starter met 0 of 12 criteria. | CP0 setup verified in WSL2. The full Part 6 grader belongs to CP5. |
| Use the supplied virtual environment to begin the lab. | Codex verified Python 3.11.18 and bootstrapped pip in the project environment. | Environment setup verified by the recorded checks. |
| Run the local exercises and collect evidence. | Codex installed the pinned Part 6 and benchmark dependencies, exercised the examples, corrected the Part 4 request body, and collected local load and evaluation JSON. | I reviewed the requests, results and interpretation. |
| Continue the benchmark report. | Codex transcribed the nine saved JSON runs into the report tables and identified the two baseline retrieval misses. | I verified the benchmark report against the saved evidence. |
| Verify my CP1 draft against the source. | Codex checked the five observations and four comparisons, added line citations and tested the probe and input responses. | I reviewed and approved the CP1 annotations and source line citations. |
| Move to CP2 after checking CP1. | Codex ran the Docker exercise, recorded the measurements and HTTP results, and drafted the Dockerfile and service diagram notes. | I reviewed and approved the 85.62% image size reduction, architecture diagram and Nginx responses. |
| Verify CP3 and CP4 after reviewing CP1 and CP2. | Codex ran the local HTTP, budget, shutdown and replica tests, transcribed the outputs and documented the 403 and launcher differences. | I reviewed and approved the HTTP, budget, shutdown and stateless results. |
| Prepare CP5 and CP6. | Codex mapped the runtime contract to acceptance checks, prepared local platform settings and summarized the supplied cloud examples. | I verified the full grading result and the Render deployment. |
| Apply my supplied Part 6 implementation and verify it. | Codex copied the ten supplied files, checked the protected files, and ran the unmodified grader under Ubuntu WSL2 with Docker. | I reviewed the implementation design. Codex verified the full 12/12 result. I verified the four public responses. |
| Fix the image probe and collect Wave 3 evidence. | Codex verified the native Docker probe and full grader, fixed the two development knowledge-base misses, checked the question-length metric, corrected the benchmark container package path, and ran the local Locust and observability checks. | I reviewed and verified Parts 1–7, the Render deployment, all seven screenshots and the final reports. |
