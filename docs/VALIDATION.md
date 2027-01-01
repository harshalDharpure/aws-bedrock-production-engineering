# Verification report

## Scope and environment

Local verification used Python 3.12.16, temporary SQLite databases, synthetic hotel and search fixtures, an offline model adapter, a generated demonstration PNG, mocked AWS calls and an in-process loopback API. It did not use AWS credentials, real guest data, microphones, paid models or external search requests.

## Reproduce

From the repository root:

```bash
python -m compileall -q bedrock_lab voice integrations tests scripts
python -m unittest discover -s tests -v
python scripts/smoke.py
python -m voice.demo
```

All 49 local tests passed. The six-workflow HTTP smoke program starts the API and image worker, checks persisted results and shuts down its processes:

```text
PASS 1 - code generation
PASS 2 - evidence-backed meeting summary
PASS 3 - durable async image job and scoped artifact
PASS 4 - bounded specialist tools
PASS 5 - search and scoped consented memory
PASS 6 - front desk HTTP transaction (audio protocol tested separately)
HTTP smoke checks passed; no external services called.
```

The offline voice replay produced a synthetic reservation lookup, queued one silent test frame and dropped it on interruption.

| Scope | Evidence |
|---|---|
| API validation, identity and storage | Local unit and contract tests |
| Image worker retry/lease behavior | Concurrent and fault-injection tests |
| Reservation updates | Expired quote, explicit confirmation, replay and concurrent confirmation tests |
| Model/tool safety | Bounded calls, invalid tool handling, evidence validation and mocked provider contracts |
| Memory isolation and deletion | Per-principal state, consent and compare-and-swap tests |
| AWS infrastructure | YAML parse and selected static configuration checks, not cloud validation |
| Documentation | Original handbook preserved byte-for-byte; README relative links checked |

## Unverified items and release gates

- Run `sam validate --lint`, build and deploy in an isolated authorized AWS account; verify IAM, API Gateway JWT and actual model/Guardrail compatibility.
- Pin and test exact AWS, Strands/AgentCore and voice SDK versions; run real provider smoke tests, quality and safety evaluation, quotas, load testing and cost measurement.
- Test actual Nova Sonic audio devices, supported region and end-to-end turn/interruption behavior; the offline replay tests application protocol handling only.
- The optional agent-framework entrypoints are implemented but are not live-tested. Default planning uses a bounded native controller; memory is application-owned DynamoDB rather than AgentCore Memory.
- Search uses Brave Search rather than a DuckDuckGo scraper. Real search requires an authorized API key. The booking/catalog data is synthetic, not connected to a real hotel or payment system.
- Implement production monitoring dashboards and incident procedures, full output image moderation, stronger global budget limits, tenancy review, dependency audit and appropriate worker scaling.
- Select the repository license, complete privacy/security reviews and validate operational ownership before public distribution or processing real data.

No cloud deployment, performance benchmark, security certification or live provider quality claim is made. The code is a production-oriented reference implementation, not a certified or audited production service.
