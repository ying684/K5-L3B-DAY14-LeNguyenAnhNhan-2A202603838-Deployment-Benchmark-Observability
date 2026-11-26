# Render deployment

The Free Render Web Service uses Render Key Value (Redis, Free plan). [Live agent](https://k5-l3b-day14-lenguyenanhnhan-2a202603838.onrender.com)

| Setting | Deployed configuration |
|---|---|
| Commit on main | `12b8ed07708f96b7240db04a7362fc6688c8adac` |
| Root directory | `06-lab-complete` |
| Dockerfile | `./Dockerfile` |
| Health check | `/health` |

Configured environment variables: `PORT`, `ENVIRONMENT`, `AGENT_API_KEY`, `REDIS_URL`, `RATE_LIMIT_PER_MINUTE`, `DAILY_BUDGET_USD`, `LOG_LEVEL`. The API key and Redis connection are both `<REDACTED>`.

## Public checks

| Request | HTTP | Captured response |
|---|---:|---|
| GET /health | 200 | `{"status":"ok","environment":"production","uptime_seconds":442.13}` |
| GET /ready | 200 | `{"status":"ready","ready":true,"redis":"connected"}` |
| POST /ask without a key, JSON body `{"question":"Hello"}` | 401 | `{"detail":"Invalid or missing API key. Provide a valid X-API-Key header."}` |
| POST /ask with `X-API-Key: $AGENT_API_KEY`, JSON body `{"question":"What is deployment?"}` | 200 | JSON containing the question and deployment answer. |

[Deployment dashboard](screenshots/dashboard.png) · [Running service logs](screenshots/running.png) · [Four public HTTP checks](screenshots/test.png)
