<div align="center">

# AWS Bedrock Production Engineering

**Six practical GenAI systems · architecture-first learning · testable Python · safe deployment**

![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square&logo=python&logoColor=white)
![Projects](https://img.shields.io/badge/Projects-6-059669?style=flat-square)
![Tests](https://img.shields.io/badge/Local_Tests-49_passed-16A34A?style=flat-square)
![Handbook](https://img.shields.io/badge/Handbook-22_chapters-2563EB?style=flat-square)
![Diagrams](https://img.shields.io/badge/Handbook_Diagrams-37-0891B2?style=flat-square)
![AWS status](https://img.shields.io/badge/AWS_Deployment-Unverified-EAB308?style=flat-square)

Learn how production GenAI systems are designed, implemented, tested, secured and operated — not just how to send a prompt.

[**Start in 5 minutes**](#quickstart) · [Six projects](#six-practical-projects) · [Architecture](#architecture) · [Handbook](#handbook) · [AWS deployment](docs/DEPLOYMENT.md) · [Testing](#verification)

</div>

---

## Why this repo?

Most GenAI tutorials stop after their first successful inference call. Production systems must also validate output, protect tenant data, control tools, manage asynchronous work, prevent duplicate writes, and survive failures. This project pairs the original 22-chapter Bedrock engineering handbook with six runnable Python reference systems and an AWS SAM infrastructure template.

**The model proposes. Conventional software authorizes, validates, commits, monitors and recovers.**

The local demo uses deterministic fixtures and SQLite: no AWS account, model download, third-party key or paid API is needed for local tests or HTTP exercises. Cloud mode uses real AWS adapters and is a starting point for deployment verification. It is not an audited production service.

## Table of contents

- [Quickstart](#quickstart)
- [Six practical projects](#six-practical-projects)
- [Architecture](#architecture)
- [Project tree](#project-tree)
- [Handbook](#handbook)
- [Learning roadmap](#learning-roadmap)
- [Deployment and operations](#deployment-and-operations)
- [Verification](#verification)
- [Community roadmap](#community-roadmap)
- [Contributing](#contributing)
- [License and attribution](#license-and-attribution)

## Quickstart

From the repository root, Python 3.11+ (tested on 3.12):

```bash
python -m unittest discover -s tests -v
python scripts/smoke.py
# Terminal 1: loopback development API
python -m bedrock_lab.local
# Terminal 2: background image worker (same directory)
python -m bedrock_lab.worker
```

The server listens at http://127.0.0.1:8000. The development bearer token is `demo-alice`; it is not an AWS token.

```bash
curl -fsS -X POST http://127.0.0.1:8000/v1/code \
  -H 'Authorization: Bearer demo-alice' \
  -H 'Content-Type: application/json' \
  -d '{"prompt":"Implement binary search","language":"python"}'
```

To replay a voice tool call and barge-in logic without audio devices:

```bash
python -m voice.demo
```

Read the [complete six-project walkthrough](docs/PROJECTS.md) for endpoints, sample inputs and expected results. The default dev server is deliberately loopback-only and should not be exposed on the internet.

## Six practical projects

| Project | Working local implementation | Cloud adapter and engineering concepts |
|---|---|---|
| **01. AI code generator** | Returns a deterministic Python binary search fixture, never executes generated text | Bedrock Converse, published Guardrails, JSON contract and error mapping |
| **02. Meeting summarizer** | Extracts actions and decisions, verifies exact line evidence | Chunked model calls, schema validation, grounded extraction |
| **03. Image generation** | Durable async job, worker, PNG artifact, status API and idempotent submit | Nova Canvas, DynamoDB due-time index, lease fencing, private S3 |
| **04. Multi-agent trip planner** | Bounded supervisor invokes hotel, Airbnb and restaurant tools using trusted catalog constraints | Native Converse tool calling; optional Strands supervisor + two collaborator agents and AgentCore |
| **05. Web search + memory** | Fixture search, citation validation, consented durable preferences and scoped session history | Live Brave Search adapter, DynamoDB, Secrets Manager |
| **06. Voice hotel front desk** | Reservation lookup, quote, explicit confirmation and idempotent receipt; voice event replay | Optional Nova Sonic v1 microphone client, read-only model tools, async PCM and interruption control |

**What is real and what is simulated?** All six local HTTP flows execute actual validation, state management and business logic; only the external model/search/image provider is simulated. The optional live voice SDK is implemented but not exercised against a microphone or AWS here. Booking records and hotel catalog are synthetic. No actual reservations, payments or public image publication occur.

## Architecture

### Shared AWS deployment

```mermaid
flowchart TD
    C["Authenticated web / API client"] --> G["API Gateway JWT authorizer"]
    G --> A["Python API Lambda"]
    A --> P["Request policy and per-user budgets"]
    P --> M["Bedrock Converse + Guardrails"]
    P --> D["DynamoDB conditional records"]
    P --> B["Approved search provider"]
    P --> S["Private S3 artifact access"]
    E["Scheduled EventBridge trigger"] --> W["Image worker Lambda"]
    W --> D
    W --> I["Nova Canvas + input Guardrail"]
    W --> S
    V["Authorized voice client"] <--> N["Nova Sonic bidirectional stream"]
    V --> G
    A -.-> L["CloudWatch / monitoring"]
    W -.-> L
```

### Agent policy

```mermaid
sequenceDiagram
    participant U as User
    participant C as Controller
    participant M as Model
    participant T as Approved tool
    U->>C: Request
    C->>M: Bounded task and tools
    M-->>C: Proposed action
    alt Valid tool and budget
        C->>T: Execute scoped read
        T-->>C: Authoritative result
        C->>M: Correlated observation
    else Invalid
        C-->>U: Controlled failure
    end
    C-->>U: Validated result
```

### Async image job and safe mutation

```mermaid
flowchart LR
    A["Idempotent submit"] --> P["Pending"]
    P --> L["Conditional lease"]
    L --> I["Generate and validate PNG"]
    I --> S["Write private artifact"]
    S --> C["CAS publish result"]
    L --> R["Expired lease recovery"]
    R --> L
```

```mermaid
flowchart LR
    U["Authenticated owner"] --> Q["Exact extension quote"]
    Q --> C["Explicit confirmation token"]
    C --> V["Check expiry/version"]
    V --> T["Atomic booking + receipt update"]
    T --> R["Idempotent receipt"]
```

## Project tree

```text
aws-bedrock-production-engineering/
├── README.md
├── bedrock_lab/
│   ├── app.py               # API routing and dependency composition
│   ├── common.py            # Validation, identities and error contracts
│   ├── models.py            # Live Bedrock and offline adapters
│   ├── store.py             # SQLite / DynamoDB CAS and rate limits
│   ├── codegen.py
│   ├── meetings.py
│   ├── images.py            # Durable leases and artifact providers
│   ├── trip.py              # Bounded tool supervisor
│   ├── search.py            # Search and consented memory
│   ├── reservations.py       # Quote and transactional confirmation
│   ├── lambda_api.py         # API Gateway event adapter
│   ├── worker.py            # Local or AWS scheduled worker
│   ├── local.py             # Development-only HTTP server
│   └── admin.py             # Trusted synthetic booking seed CLI
├── voice/
│   ├── protocol.py          # Events, lookup tool and playback gate
│   ├── nova_client.py       # Real SDK transport / microphone client
│   ├── confirm.py           # Explicit human confirmation CLI
│   └── demo.py              # Offline event replay
├── integrations/            # Optional Strands / AgentCore variants
├── fixtures/catalog.csv
├── tests/                   # Unit, protocol, mock contract and fault tests
├── scripts/smoke.py         # All six workflows via actual local HTTP
├── template.yaml            # AWS SAM shared stack
├── requirements*.txt        # Optional cloud / voice / agent SDKs
├── .github/workflows/ci.yml
└── docs/
    ├── AWS-Bedrock-Production-AI-Engineering-Handbook.md
    ├── PROJECTS.md
    ├── API.md
    ├── DEPLOYMENT.md
    ├── SECURITY.md
    └── VALIDATION.md
```

## Handbook

The original full handbook contains 22 chapters, 37 Mermaid diagrams, 22 Python blocks, formulas and 100 interview Q&As. It is included unchanged from the prior learning release.

[**Read the complete handbook**](docs/AWS-Bedrock-Production-AI-Engineering-Handbook.md)

| # | Chapter | What you will learn |
|---:|---|---|
| 01 | [Two-hour roadmap](docs/AWS-Bedrock-Production-AI-Engineering-Handbook.md#1-two-hour-roadmap) | Course coverage and full-stack mental model |
| 02 | [LLM and Bedrock foundations](docs/AWS-Bedrock-Production-AI-Engineering-Handbook.md#2-llm-and-bedrock-foundations) | Transformers, tokens, sampling, KV cache and model selection |
| 03 | [AWS setup, inference and Guardrails](docs/AWS-Bedrock-Production-AI-Engineering-Handbook.md#3-aws-setup-inference-and-guardrails) | Credentials, Converse, streaming and safety |
| 04 | [Serverless architecture and capstones](docs/AWS-Bedrock-Production-AI-Engineering-Handbook.md#4-serverless-architecture-and-three-capstone-projects) | API Gateway, Lambda, code, meeting and image generation |
| 05 | [Tool calling and managed agents](docs/AWS-Bedrock-Production-AI-Engineering-Handbook.md#5-native-tool-calling-and-managed-bedrock-agents) | Bounded tool loops, action groups and collaborators |
| 06 | [Strands and multi-agent orchestration](docs/AWS-Bedrock-Production-AI-Engineering-Handbook.md#6-strands-and-multi-agent-orchestration) | Supervisor, swarm, graph, MCP and A2A |
| 07 | [AgentCore production deployment](docs/AWS-Bedrock-Production-AI-Engineering-Handbook.md#7-agentcore-production-deployment) | Runtime, Gateway, Identity, harness and lifecycle |
| 08 | [Memory and web-search agent](docs/AWS-Bedrock-Production-AI-Engineering-Handbook.md#8-memory-and-web-search-agent) | Events, records, strategies, scopes and hooks |
| 09 | [RAG and document chat](docs/AWS-Bedrock-Production-AI-Engineering-Handbook.md#9-rag-and-document-chat) | Ingestion, retrieval, similarity, citations and evaluation |
| 10 | [Prompt management and optimization](docs/AWS-Bedrock-Production-AI-Engineering-Handbook.md#10-prompt-management-and-optimization) | Versioning, routing and optimization choices |
| 11 | [Evaluation and reinforcement fine-tuning](docs/AWS-Bedrock-Production-AI-Engineering-Handbook.md#11-evaluation-and-reinforcement-fine-tuning) | Metrics, LLM-as-judge, reward design and release gates |
| 12 | [Data Automation, batch and provenance](docs/AWS-Bedrock-Production-AI-Engineering-Handbook.md#12-data-automation-batch-inference-image-provenance) | Multimodal extraction, blueprints and offline processing |
| 13 | [Nova Sonic voice agents](docs/AWS-Bedrock-Production-AI-Engineering-Handbook.md#13-nova-sonic-voice-agents) | Bidirectional audio, asyncio, barge-in and safe updates |
| 14 | [Reliability and scalability](docs/AWS-Bedrock-Production-AI-Engineering-Handbook.md#14-reliability-and-scalability) | Capacity, retry policies, queues and idempotency |
| 15 | [Security and privacy](docs/AWS-Bedrock-Production-AI-Engineering-Handbook.md#15-security-and-privacy) | IAM, threat modeling and tenant boundaries |
| 16 | [Observability, performance and economics](docs/AWS-Bedrock-Production-AI-Engineering-Handbook.md#16-observability-performance-and-economics) | TTFT, throughput, cost, SLOs and incident response |
| 17 | [Testing, GitHub and CI/CD](docs/AWS-Bedrock-Production-AI-Engineering-Handbook.md#17-testing-github-and-cicd) | Tests, infrastructure as code and rollout/rollback |
| 18 | [Six-project acceptance criteria](docs/AWS-Bedrock-Production-AI-Engineering-Handbook.md#18-six-project-acceptance-criteria) | Functional and production gates |
| 19 | [100 interview questions with answers](docs/AWS-Bedrock-Production-AI-Engineering-Handbook.md#19-100-interview-questions-with-answers) | From fundamentals to senior system scenarios |
| 20 | [Formula handbook and glossary](docs/AWS-Bedrock-Production-AI-Engineering-Handbook.md#20-formula-handbook-and-glossary) | Essential math and terminology |
| 21 | [Production readiness and learning plan](docs/AWS-Bedrock-Production-AI-Engineering-Handbook.md#21-production-readiness-and-learning-plan) | Skills checklist and practical sprint |
| 22 | [Official references](docs/AWS-Bedrock-Production-AI-Engineering-Handbook.md#22-official-references) | AWS and framework documentation |


## Learning roadmap

```mermaid
flowchart LR
    A["LLM foundations"] --> B["Serverless APIs"]
    B --> C["Tools and agents"]
    C --> D["AgentCore and memory"]
    D --> E["RAG and evaluation"]
    E --> F["Voice and multimodal"]
    F --> G["Secure, deploy, operate"]
```

| Days | Build / study | Acceptance evidence |
|---|---|---|
| 1–2 | Foundations, Converse, HTTP API | Local first inference; input/error tests |
| 3–4 | Meeting and image workflows | Evidence checks, durable PNG job |
| 5–6 | Agent tool loop and Strands | Malicious tool rejected; catalog constraints |
| 7–8 | AgentCore, memory and search | Session isolation and consent/deletion |
| 9–10 | RAG, prompt versioning and eval | Held-out evidence dataset and baseline |
| 11–12 | Data automation, batch, voice | Frame protocol, barge-in and tool events |
| 13–14 | Security, transactional writes and deployment | Concurrency, tests, IaC review and rollback |

The two-hour orientation, full formula sheet and interview bank are in the handbook. The sprint is a proposed practice plan, not a guarantee of proficiency.

## Deployment and operations

- [Deployment guide](docs/DEPLOYMENT.md): local setup; SAM parameters; OIDC/JWT; AWS model access; AgentCore; Nova Sonic; safe cleanup.
- [API contract](docs/API.md): endpoints, required fields, statuses and retry semantics.
- [Project-by-project labs](docs/PROJECTS.md): reproducible commands and architecture diagrams.
- [Security and operations](docs/SECURITY.md): threat model, permission boundaries, reliability, observability and production gates.
- [Validation report](docs/VALIDATION.md): what was actually executed, what remains unverified.

AWS prerequisites include a compatible model and region, published Guardrail, authorized account, OIDC issuer with required API scope, AWS CLI/SAM CLI and appropriately scoped model ARNs. The image worker uses a scheduled poller with limited throughput; for high scale, replace it with a sharded, event-driven design. Use synthetic data and budget controls until real integration and security tests pass.

## Verification

| Check | Status |
|---|---|
| Python local unit / mocked contract / fault tests | **49 passed** |
| End-to-end local HTTP smoke | **6 project workflows passed** |
| Cross-user access rejection | Tested |
| Image retry, parallel submission, lease recovery and stale worker fencing | Tested |
| Reservation concurrent confirmation and replay | Tested |
| Voice protocol and interruption events | Tested with fake transport |
| AWS SAM YAML | Parsed; selected static assertions passed |
| Actual SAM deployment, AWS IAM validation, Bedrock calls, live search and audio I/O | **Not performed** |

The local tests exercise real application logic, not live provider inference. Optional SDK integrations and infrastructure require deployment-time validation. No claims of cloud performance, real provider quality or audited production readiness are made.

## Community roadmap

- [x] Original learning handbook with chapter navigation
- [x] Six runnable local backend workflows
- [x] AWS model/storage adapters and deployment template
- [x] Unit, HTTP, concurrency and failure tests
- [x] Optional live Nova Sonic and agent-framework entrypoints
- [ ] Pin exact AWS and optional SDK dependencies after cloud integration
- [ ] Publish SAM validation and authenticated cloud smoke results
- [ ] Add output image moderation and model quality evaluation datasets
- [ ] Add horizontal image-worker scaling, strong account-wide budgets and SLO dashboards
- [ ] Validate live audio and agent frameworks with supported models
- [ ] Add reproducible performance, cost and security reports

## Contributing

Open a focused issue, reproduce the problem with synthetic fixtures, add tests and send a pull request. Cite official documentation for changed API contracts; specify SDK versions and avoid unsupported claims. Never commit secrets, company data, real guest information, copied proprietary course materials or fabricated benchmarks.

If this repo helps you learn or implement robust AI systems, consider starring it and contributing a reproducible improvement.

## License and attribution

Independent educational project for **The Inference AI**; not endorsed by AWS or model providers. The repository owner should choose and add an appropriate license before public distribution. No license is asserted here on the owner's behalf.

Official documentation: [AWS Bedrock](https://docs.aws.amazon.com/bedrock/), [AgentCore](https://docs.aws.amazon.com/bedrock-agentcore/), [Strands](https://strandsagents.com/), [Nova Sonic](https://docs.aws.amazon.com/nova/latest/userguide/speech.html), [Nova Canvas](https://docs.aws.amazon.com/nova/latest/userguide/image-gen-access.html), [SAM JWT authorizers](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/serverless-controlling-access-to-apis-oauth2-authorizer.html), [Brave Search API](https://api-dashboard.search.brave.com/documentation/services/web-search).
=======
# aws-bedrock-production-engineering
Complete AWS Bedrock and Agentic AI engineering handbook — 6 projects, 37 architecture diagrams, 100 interview questions, RAG, Strands, AgentCore, Nova Sonic and production best practices.

