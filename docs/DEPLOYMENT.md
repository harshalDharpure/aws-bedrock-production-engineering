# Deployment: local to AWS

## 1. Local, no AWS account or third-party API

Use Python 3.11+ from the repository root. The local implementation uses the standard library only. **Do not expose the development server publicly.** It binds to loopback and uses fixed demo credentials and synthetic data. These tokens are intentionally not accepted by the production Lambda adapter.

```bash
python -m unittest discover -s tests -v
python scripts/smoke.py
# Terminal 1
python -m bedrock_lab.local
# Terminal 2 (same working directory)
python -m bedrock_lab.worker
```

Local state is stored in `.lab-data/lab.sqlite3` and image artifacts in `.lab-data/artifacts/`. The server seeds two guests on first launch, Alice (DEMO-1001) and Bob (DEMO-2001). The default authorization header is `Authorization: Bearer demo-alice`. Delete the local data directory only when no processes use it and you intentionally want to reset demo state.

## 2. Cloud architecture and prerequisites

```mermaid
flowchart TD
    JWT["Trusted OIDC access token"] --> GW["API Gateway HTTP API JWT authorizer"]
    GW --> A["API Lambda: request limits and project routes"]
    A --> M["Bedrock Converse and Guardrails"]
    A --> DB["DynamoDB: conditional state writes"]
    A --> Search["Brave Search via Secrets Manager"]
    A --> S3["Private S3: short signed download"]
    EB["EventBridge scheduled trigger"] --> W["Image worker Lambda"]
    W --> DB
    W --> I["Nova Canvas / input Guardrail"]
    W --> S3
    A -.-> Logs["CloudWatch logs and alarms"]
    W -.-> Logs
    Voice["Authorized microphone client"] <--> Sonic["Nova Sonic bidirectional inference"]
    Voice --> GW
```

The SAM template provisions the same shared backend for all six projects, not six separate stacks. Project 6's voice transport runs on a microphone-equipped client, while its reservations API runs in AWS. The optional AgentCore Runtime and Strands variant deploy separately.

### Preflight

- AWS CLI v2, AWS SAM CLI, Python 3.12 and an authorized sandbox AWS account.
- Configure short-lived credentials with IAM Identity Center or an approved federated role. No hard-coded access keys.
- Select a region with the chosen Converse/tool-capable text model, Nova Canvas and (if testing voice) Nova Sonic v1.
- Use a published Bedrock Guardrail version. Choose policies appropriate to your organization, test them in a development account, and record its identifier, ARN and numeric version.
- A trusted OIDC issuer such as Cognito or your enterprise provider. Configure an **access-token audience** and a required resource-server scope such as `lab/access`. For Cognito, create an app client, hosted/managed login and resource server/scope according to your identity design. Obtain a real access token through the approved OAuth flow; this repo does not create a user pool or collect passwords.
- If using Brave live search, get an API credential through your approved plan and provision a Secrets Manager secret containing only the raw key. Confirm terms, retention and cost for using snippets as model context. Otherwise leave it unset: the AWS search route returns a controlled 503 rather than silently pretending to search.
- Verify AWS Budgets/billing notifications, quotas, acceptable data classification/regions and model data handling. The cloud stack creates billable resources and the worker runs every minute.

```bash
aws configure sso
aws sts get-caller-identity
aws bedrock list-foundation-models --region YOUR_REGION
sam --version
sam validate --lint --template-file template.yaml
sam build --template-file template.yaml
sam deploy --guided
```

Use the deployment wizard to create a *development* stack. Acknowledge IAM capabilities only after reviewing the proposed roles and change set. The CloudFormation parameters are required explicitly where account-specific; don't copy placeholder ARNs.

| SAM parameter | Description |
|---|---|
| JwtIssuer | Exact HTTPS issuer matching tokens' iss claim |
| JwtAudience | Access-token audience/client audience accepted by issuer/API Gateway |
| ApiScope | Required access-token scope, default lab/access |
| TextModelId | Supported Converse/tool-capable model ID or inference profile |
| TextModelResourceArns | Comma-separated authorized profile/model ARNs, including required destination resources for cross-region inference |
| ImageModelId | Canvas-compatible text-to-image model ID |
| ImageModelResourceArn | Approved model ARN in the selected region |
| GuardrailId / GuardrailVersion / GuardrailArn | Published policy and ARN, matching model use |
| SearchSecretArn | Optional raw-key Secrets Manager ARN |
| ApiConcurrency | Reserved Lambda concurrency, default five |

The template uses API Gateway JWT scope validation; the handler derives identity only from the verified issuer and subject, never user headers or model output. **Do not grant unrelated principals lambda:InvokeFunction** on the API function: trusted authorizer event fields are only meaningful when the invocation is from API Gateway. The application-level opaque identity is a hash of issuer and subject. It implements per-user isolation, not organization-wide sharing/RBAC.

### Verify the deployed backend

Retrieve stack outputs from your authorized AWS account:

```bash
aws cloudformation describe-stacks --stack-name YOUR_STACK \
  --query 'Stacks[0].Outputs' --output table
```

Set `API_URL` to the ApiUrl output and `ACCESS_TOKEN` to a short-lived token obtained via your actual login flow. Do not put tokens in shell history, Git history or screenshots. Test with two independent subjects and the required scope. A missing or wrong-scope token should be rejected by API Gateway before the Lambda executes.

```bash
curl -fSs "$API_URL/health" -H "Authorization: Bearer $ACCESS_TOKEN"
curl -fSs -X POST "$API_URL/v1/code" \
    -H "Authorization: Bearer $ACCESS_TOKEN" -H 'Content-Type: application/json' \
    -d '{"prompt":"Implement binary search with edge case explanation","language":"python"}'
```

Use [PROJECTS.md](PROJECTS.md) for all request examples. In AWS image mode, the artifact endpoint returns a short-lived presigned URL (not the PNG bytes). Private S3 bucket disables public access; the signed recipient is authorized only at issuance and can share the URL until it expires. An image may take one or more polling intervals. Do not poll faster than the limit; the API applies a 30 requests/minute per-user limit and Gateway also throttles.

AWS IAM note: text calls use bedrock:InvokeModel and bedrock:ApplyGuardrail where required. If you use an inference profile, inspect the applicable foundation-model ARNs, profile resources, and allowed region policies. The worker role can write image objects, while the API can issue signed reads. If a customer-managed encryption key protects the Secrets Manager secret, add narrowly scoped KMS permission.

### Seed a synthetic reservation

The API has no public admin/seed endpoint. If you need a demo reservation, use the trusted operator identity, configure environment variables from stack outputs and parameters, and seed a synthetic booking with the matching JWT issuer and subject. The operator must have the correct DynamoDB permission. These dates are examples; choose the desired future dates.

```bash
python -m pip install -r requirements.txt
export LAB_MODE=aws
# Set AWS_REGION, TABLE_NAME, ARTIFACT_BUCKET, BEDROCK_MODEL_ID,
# IMAGE_MODEL_ID, GUARDRAIL_ID, GUARDRAIL_VERSION, JWT_ISSUER.
python -m bedrock_lab.admin --mode aws --issuer "$JWT_ISSUER" \
  --subject "$SYNTHETIC_TEST_SUBJECT" --id DEMO-1001 \
  --check-in 2027-01-01 --check-out 2027-01-03 \
  --available-until 2027-01-17 --nightly-inr 3000
```

Only synthetic allocated inventory is modeled. A real hotel/PMS needs transactional room inventory, pricing/tax, access roles, cancellation, payments, reconciliation, integration tests and legal/privacy review.

## 3. Optional AgentCore and Strands

The deployed API uses a **bounded native Converse supervisor** with three deterministic specialist tools. This makes tool policy and budgets explicit. The repo also supplies an optional AgentCore Runtime entrypoint and a Strands comparison implementation in `integrations/`.

Install SDKs in a separate environment, select region/model, verify hook and adapter signatures against the installed version, and pin exact tested dependencies. Use [AgentCore Runtime CLI quickstart](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-get-started-cli.html) to scaffold a code-based project, include the repository's `bedrock_lab/`, `integrations/` and `fixtures/` packages, register `integrations/agentcore_trip.py` as the runtime entrypoint, and configure the documented dependency packaging. The entrypoint accepts only city, budgets and vegetarian flag and uses no personal state.

```bash
python -m pip install -r requirements-agentcore.txt
export BEDROCK_MODEL_ID=YOUR_MODEL
export GUARDRAIL_ID=YOUR_GUARDRAIL
export GUARDRAIL_VERSION=YOUR_VERSION
python -m integrations.agentcore_trip
```

This starts the SDK's local runtime server; verify the endpoint with the inspector or current SDK. For managed deployment, scaffold and follow the current CLI's build/deploy/invoke instructions and restrict Runtime invoke permissions to intended principals. Give its execution role only the selected model/guardrail resources. Do not pass a payload user ID as authorization.

The optional `plan_strands` can be compared with the native supervisor using the same fixtures. It is not the main API path; its live SDK compatibility and quality are not verified locally. The default native path uses deterministic specialist tools. The optional Strands path uses a supervisor and two distinct model-driven collaborator instances, each with scoped catalog tools and a shared model-call budget. Set LAB_AGENT_FRAMEWORK=strands before running the AgentCore entrypoint. These collaborators are in-process rather than separately deployed services.

## 4. Voice client: real Nova Sonic v1 protocol

On a microphone-equipped machine, install optional dependencies in a fresh Python environment. Your OS may need PortAudio. Verify SDK version/signatures against the [official v1 speech-to-speech guide](https://docs.aws.amazon.com/nova/latest/userguide/s2s-example.html). Nova 2 Sonic has its own guide and may require changes; do not change just the model ID and assume identical events.

```bash
python -m pip install -r requirements-voice.txt
# Obtain short-lived AWS credentials via your approved mechanism.
# The v1 transport uses EnvironmentCredentialsResolver: export temporary
# AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY and AWS_SESSION_TOKEN in your shell.
# Use LAB_API_TOKEN for the authenticated reservations API.
python -m voice.nova_client --api "$API_URL" --region YOUR_REGION --seconds 60
```

In a safe local test you can point `--api http://127.0.0.1:8000` and use demo-alice, but **the voice model still calls paid AWS inference**. Speak only after consent and avoid private real guest details. The model receives a read-only lookup tool; it cannot commit bookings. To commit an actual synthetic extension, use the separate CLI and type explicit confirmation:

```bash
python -m voice.confirm --api "$API_URL" --reservation DEMO-1001 --new-check-out 2027-01-05
```

Read the exact price, dates and expiry before confirming. This keeps the financial/business action outside probabilistic speech recognition. The client caps session duration, tool calls, audio buffers and input frame size, serializes stream writes and discards older completion audio on interruption. Device latency, live SDK, stream lifecycle, accents, network jitter and barge-in must be verified on actual hardware before suggesting a latency guarantee.

## 5. Operational checks and cleanup

- Review CloudWatch API and ImageWorker log groups, errors, duration, throttles and timeout counts. Logs contain request IDs, status, timing and usage metadata, not prompts.
- The included alarms track platform Lambda errors, not all app-level HTTP failures; wire your alert destination and instrument application metrics before production.
- Image jobs use a sparse DynamoDB due-time index and one scheduled worker. This bounds throughput to roughly one attempted job per minute with this configuration. Add a queue/stream-driven scalable dispatcher and sharded work index if demand exceeds it. Duplicate provider billing can occur after an interrupted/expired lease even though published result is fenced.
- API Gateway HTTP API has a finite request timeout. The app has an approximate 25s request budget and short model I/O timeout; longer inference/multiple meeting chunks should migrate to a durable asynchronous path.
- Artifact S3 lifecycle expires objects after seven days; job metadata is retained for operator cleanup. Memory has explicit clear operations with versioned empty records. Establish data retention, deletion including backups, export, quota and lifecycle policy before accepting real user data.
- Review billing/usage for Bedrock, Guardrails, Lambda, DynamoDB, EventBridge, S3, Secrets Manager, CloudWatch and search provider.
- Run cloud smoke tests in a separate environment and store redacted results. Add automated integration tests and load/fault testing before production.

To remove the lab, stop local processes and scaled workloads first. Delete the stack with `sam delete --stack-name YOUR_STACK` only when authorized. S3/DynamoDB resources are intentionally retained (DeletionPolicy Retain). Check stack outputs before deletion, review retained buckets/tables and backups, and delete them explicitly only after confirming data/retention requirements. Remove test Guardrails, unused Secrets Manager secrets, subscriptions and optional AgentCore resources according to policy. Verify billing afterward.

## Verification boundaries

The package passed local tests, including mocked SDK call-shapes, but AWS CLI/SAM CLI and live AWS credentials were not available during authoring. Run `sam validate --lint`, `sam build`, deploy and verify against your chosen models before production. CloudFormation transform semantics, model/API compatibility, IAM behavior and billing/latency have not been cloud-tested.
