# API contract (v1)

All project routes require a verified identity. In local mode only, use demo-alice or demo-bob. AWS mode derives the principal from API Gateway's trusted JWT issuer/subject; appropriate access scope is required. Client-provided identity or tenant fields are never accepted. The health endpoint is unauthenticated only in the local server; cloud requests are subject to the JWT boundary.

JSON request bodies use Content-Type: application/json; unknown fields and duplicate JSON keys are rejected. Body cap 100,000 bytes. Local API rate limits 30 requests per minute per authenticated principal by default. AWS also applies route throttling/reserved concurrency. Error body: `{"error":"machine_readable_code","request_id":"opaque-id"}` (transport-level errors may omit request ID). Preserve errors instead of displaying provider stack traces.

| Method | Route | Required JSON / headers | Success |
|---|---|---|---|
| GET | /health | — | 200 |
| POST | /v1/code | prompt; optional language (python, cpp, javascript, sql, java, bash) | 200 code/explanation, review required |
| POST | /v1/meetings | transcript | 200 evidence-addressed decisions/actions |
| POST | /v1/images | prompt; optional width, height, seed; Idempotency-Key header | 202 job |
| GET | /v1/images/{job_id} | — | 200 pending/running/succeeded/failed |
| GET | /v1/images/{job_id}/artifact | — | 200 PNG locally or signed URL JSON in AWS |
| POST | /v1/trips | city, nightly_budget_inr, meal_budget_inr; optional vegetarian | 200 authoritative fixture recommendations |
| POST | /v1/search | query, session_id; optional remember_turn | 200 answer, valid source references, not verified pages |
| GET | /v1/memory | — | 200 preferences |
| PUT | /v1/memory | preferences object, consent=true | 200 replacement consented preferences |
| DELETE | /v1/memory | — | 200 cleared |
| DELETE | /v1/sessions/{session_id} | — | 200 cleared |
| GET | /v1/reservations/{id} | — | 200 authorized synthetic reservation |
| POST | /v1/reservations/{id}/propose | new_check_out (YYYY-MM-DD) | 200 quote and expiring confirmation token |
| POST | /v1/reservations/{id}/confirm | confirmation_token, confirm=true | 200 committed or prior idempotent receipt |

IDs use ASCII letters, digits, underscore and hyphen (1–80 chars). Image sizes are 512/768/1024 in each dimension. Seed is 0–858993459. Reservation proposal is restricted to a 14-night extension within the allocated availability window, expires after five minutes, and replaces a prior uncommitted quote. The same confirmation token is idempotent. Only the authenticated owner can access a resource even if another party knows its ID.

## Status and retry

| HTTP | Meaning |
|---:|---|
| 400 | Invalid fields, schema or input |
| 401/403 | Missing or rejected authentication / scope |
| 404 | Missing or unauthorized scoped resource |
| 409 | Stale version, idempotency mismatch, unavailable extension or expired confirmation |
| 413 | Request or persisted data exceeds configured bound |
| 415 | Unsupported body content type |
| 422 | Policy intervention |
| 429 | Rate or provider quota limit |
| 502 | Incomplete/invalid upstream model output |
| 503 | Provider or integration unavailable |
| 504 | Request budget reached |

Retry safe reads and approved transient errors within a total deadline. For image submit and reservation confirm, reuse the exact idempotency data. Directly replaying a new reservation *proposal* creates another token and invalidates the preceding quote. No generic retry for a side effect with unknown outcome.

Examples and project-level constraints: [PROJECTS.md](PROJECTS.md).
