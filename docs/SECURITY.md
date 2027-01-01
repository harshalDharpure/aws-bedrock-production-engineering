# Security, operations and release gates

This repository is a production-oriented **reference**, not audited or certified for real customer traffic. The cloud stack must be integrated, tested and reviewed in an authorized development account.

## Trust boundaries

| Boundary | Implemented control | Remaining production work |
|---|---|---|
| Client → API | API Gateway JWT issuer/audience/scope, app uses authorizer claims; local tokens only on loopback | Identity provider configuration, threat modeling, direct Lambda invocation restriction, organization RBAC |
| API → state | User key hash from issuer+subject, conditional writes and per-user rate counters | Data lifecycle, encryption key policy, tenant org sharing, access reviews |
| Model → tools | Closed tool names, validated args, read-only catalog and voice lookup, bounded iterations | Guardrail quality eval, adversarial eval, trace sampling/alerts |
| Code generation | Text only, no execution | Sandboxed tests if execution is ever added |
| Meetings | JSON and exact substring evidence checks | Semantic attribution eval and human QA |
| Image provider | Input guardrail, bounded seed/dimensions, CRC checks, S3 private artifacts | Output image moderation, semantic/rights review; no automatic public sharing |
| Search | Fixed HTTPS host, redirects blocked, no page fetching | Provider terms, egress controls, factual/citation eval, personal data policy |
| Memory | Explicit consent, whitelist, bounded history, scope and deletion tombstones | Automated retention, backup deletion/export, enterprise memory extraction tests |
| Booking | Verified owner, quote expiry, separate confirmation and atomic CAS receipt | PMS integration, multi-room inventory transactions, real pricing/tax/payments, audit and reconciliation |
| Voice | Read-only tool, finite session, bounded playback and turn invalidation | Live SDK/hardware/latency validation, consent/privacy review and audio output moderation |
| Cloud infrastructure | Scoped IAM resources, private S3, encrypted service storage, retention, concurrency limits | SAM deployment validation, actual policy simulator/integration tests, alarms notification, budget limits, DR |
| CI | Compile, tests, HTTP smoke | Pin action SHAs, dependency lock/scan, secrets scan, IaC validation, OIDC deploy gating |

The model cannot grant permissions, choose arbitrary SQL/shell commands, retrieve another user's key or commit a reservation. Tool results and memory are treated as untrusted data. Output schema/identifier validation is not equivalent to factual grounding; the UI must display the relevant review/verification fields.

## Failure and cost model

- The image worker leases jobs for 180s. An expired lease permits recovery; a prior worker's CAS fails if another worker already claimed the item. The old artifact may be orphaned and expires through lifecycle. Model billing can repeat; the application guarantees only a single selected artifact.
- The DynamoDB GSI is eventually consistent. Conditional get/put is the source of truth. Do not infer a job is absent from a missing index value.
- A reservation commit and receipt are in one conditional item update. Idempotency is scoped to the confirmation token; old receipts are retained up to an explicit count, after which additional commits are blocked. For a real service, design a separate durable transaction ledger with retention policy.
- Store state in DynamoDB for AWS. SQLite is development-only, not a distributed shared filesystem store.
- AWS text calls have a short timeout and no nested retries. An approximate request deadline refuses additional model calls near timeout; Lambda/API Gateway deadlines remain hard external constraints.
- Fixed per-minute rate limiting allows boundary bursts. It does not fully guarantee total cost. Restrict model tokens, worker concurrency and session duration; configure account-level quotas and budget alerts. For sustained traffic add stronger admission/budget controls.
- No user queries/transcripts are logged by application code. Optional cloud provider invocation logging settings and CloudTrail must be reviewed separately.

## Suggested production validation

1. Run local tests and HTTP smoke.
2. Pin dependencies (current SDK versions verified against AWS test environment).
3. Run SAM lint/build and review CloudFormation changes/permissions.
4. Deploy isolated test stack with synthetic data and observe metrics.
5. Exercise positive and negative JWT tests with two subjects and wrong scope.
6. Invoke chosen text model, guardrail, Canvas, search provider and optional voice transport.
7. Verify DynamoDB conditional behavior and lease recovery under fault injection.
8. Verify S3 object policy, signed URL expiration and retention.
9. Test meaningful quality metrics: extraction faithfulness, tool argument accuracy, retrieval relevance, code security, voice tool success and interruption delay.
10. Set SLOs, measure p50/p95/p99, TTFT/TTFA, task success, quota and cost. Configure alarm notifications.
11. Secure deployment via short-lived OIDC role, protected environment, immutable artifacts and canary/rollback.
12. Establish privacy assessment, retention/deletion, backup restoration, audit and on-call ownership.
13. Review payment, booking and guest data flows separately before any real hotel use.

## Incident response

Triage by opaque request ID, deployment/model version, dependency error and latency metadata. Restrict or disable unsafe tools, stop runaway jobs, enforce admission control, roll back the version, preserve required audit records, and review affected requests. Do not copy sensitive prompts, tokens or transcripts into issues. Add a regression test for the root cause. Report suspected vulnerabilities privately to the repository owner instead of publishing exploitable details.
