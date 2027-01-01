# AWS Bedrock Production Engineering

Six runnable Python projects for building AI systems with Amazon Bedrock. Start with the offline lab, then trace how each workflow handles authentication, model output, tool permissions, or durable state.

[![CI](https://github.com/harshalDharpure/aws-bedrock-production-engineering/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/harshalDharpure/aws-bedrock-production-engineering/actions/workflows/ci.yml)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![MIT license](https://img.shields.io/badge/license-MIT-2EA043)](LICENSE)

[Quickstart](#quickstart) · [Six projects](#six-projects) · [Architecture](#architecture) · [Handbook](#handbook) · [Contributing](CONTRIBUTING.md)

![Animated request flow. An authenticated request passes through the API, reaches an offline fixture or Bedrock, then returns a validated result or queues an image job.](docs/assets/request-flow.gif)

## Quickstart

You need Git and Python 3.11 or newer. The local lab uses the Python standard library, SQLite, and synthetic data. It runs without an AWS account, API keys, or a microphone.

```bash
git clone https://github.com/harshalDharpure/aws-bedrock-production-engineering.git
cd aws-bedrock-production-engineering
python scripts/smoke.py
```

The smoke script starts the loopback API, exercises all six HTTP workflows, runs the image worker, and cleans up its temporary data. Look for six `PASS` lines and `HTTP smoke checks passed`.

To make your own request, start the API in one terminal.

```bash
python -m bedrock_lab.local
```

Then send the demo request from another terminal.

```bash
curl -fsS http://127.0.0.1:8000/v1/code \
  -H 'Authorization: Bearer demo-alice' \
  -H 'Content-Type: application/json' \
  -d '{"prompt":"Implement binary search","language":"python"}'
```

<details>
<summary>PowerShell example</summary>

```powershell
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/v1/code `
  -Headers @{ Authorization = 'Bearer demo-alice' } `
  -ContentType 'application/json' `
  -Body (@{ prompt = 'Implement binary search'; language = 'python' } | ConvertTo-Json)
```

</details>

The response contains a deterministic binary-search example and a review flag. For interactive image jobs, run `python -m bedrock_lab.worker` from the same directory in another terminal. For a voice protocol replay, run `python -m voice.demo`. Keep the development API on loopback.

## Six projects

| Lab | What you can run locally | What to study |
| --- | --- | --- |
| [AI code generator](docs/PROJECTS.md#1-ai-code-generator) | Request Python code as text | Converse, Guardrails, strict response schemas |
| [Meeting summarizer](docs/PROJECTS.md#2-meeting-notes-and-decision-extraction) | Extract decisions and actions with verbatim evidence | Chunking, evidence checks, human review |
| [Image generation](docs/PROJECTS.md#3-asynchronous-image-generation) | Queue a job and retrieve a PNG with a separate worker | Idempotency keys, leases, Nova Canvas, private S3 |
| [Multi-agent trip planner](docs/PROJECTS.md#4-multi-agent-trip-planner) | Filter a synthetic travel catalog through scoped tools | Bounded tool loops, Strands, AgentCore |
| [Web search and memory](docs/PROJECTS.md#5-web-search--short-and-long-term-memory) | Validate citation IDs, save preferences with consent, and delete history | Scoped memory, Brave Search adapter, DynamoDB |
| [Voice hotel front desk](docs/PROJECTS.md#6-real-time-hotel-front-desk-and-safe-reservation-update) | Replay an interruption and confirm a synthetic booking change | Nova Sonic, read-only model tools, explicit confirmation, replay-safe receipts |

## Architecture

The same workflow logic runs with deterministic local adapters and AWS adapters. The API validates input and applies per-user policy before it invokes a model, runs a scoped tool, or writes state.

```mermaid
flowchart LR
    C["Client"] --> A["Authenticated Python API"]
    A --> M["Model and response validation"]
    A --> T["Scoped tools and state"]
    A --> J["Durable image job"]
    J --> W["Background worker"]
    W --> I["Artifact and job status"]
    M --> R["API response"]
    T --> R
    J --> R
```

Locally, the API uses demo tokens and SQLite. The AWS SAM template pairs API Gateway JWT authorization and Lambda with DynamoDB and private S3. EventBridge schedules the cloud image worker, which generates and validates PNGs before publishing their job results. [Deployment guide](docs/DEPLOYMENT.md) · [API reference](docs/API.md) · [Security design](docs/SECURITY.md)

## Handbook

The 22-chapter handbook includes 37 Mermaid diagrams and 100 interview questions with answers. It covers topics beyond the six runnable labs, including RAG, prompt management, evaluation, observability, and cloud cost. [Read the handbook](docs/AWS-Bedrock-Production-AI-Engineering-Handbook.md)

- **New to Bedrock?** Start with the two-hour roadmap and Bedrock foundations. [Chapters 1–2](docs/AWS-Bedrock-Production-AI-Engineering-Handbook.md#1-two-hour-roadmap)
- **Building an agent?** Read the tool-calling chapter, then run the trip planner. [Chapter 5](docs/AWS-Bedrock-Production-AI-Engineering-Handbook.md#5-native-tool-calling-and-managed-bedrock-agents) · [Trip planner](docs/PROJECTS.md#4-multi-agent-trip-planner)
- **Preparing for interviews?** Work through questions on inference, agents, and production trade-offs. [Chapter 19](docs/AWS-Bedrock-Production-AI-Engineering-Handbook.md#19-100-interview-questions-with-answers)

## Verification

```bash
python -m unittest discover -s tests -v
python scripts/smoke.py
```

GitHub Actions runs the suite and local HTTP smoke checks on Python 3.11 and 3.12. Live Bedrock, SAM deployment, external search, and microphone I/O still need verification in an authorized AWS environment. [Validation report](docs/VALIDATION.md)

## Community

Reproduce a bug, improve a lab walkthrough, or document a cloud verification result with SDK versions and synthetic inputs. See the [contribution guide](CONTRIBUTING.md), [project roadmap](docs/ROADMAP.md), and [private vulnerability reporting policy](SECURITY.md).

If a lab helped you, [star the repository](https://github.com/harshalDharpure/aws-bedrock-production-engineering) or [follow Harshal Dharpure](https://github.com/harshalDharpure) for future projects.

The code and documentation are available under the [MIT License](LICENSE). This is an independent educational project from The Inference AI.
