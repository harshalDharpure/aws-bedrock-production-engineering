"""Optional read-only AgentCore runtime entrypoint (not deployed by SAM).

This uses the same deterministic policy-bound native Converse supervisor. Invoke
the Runtime via authorized IAM principals; never pass external identity in payload.
"""
import os
import boto3
from botocore.config import Config
from bedrock_agentcore.runtime import BedrockAgentCoreApp
from bedrock_lab.trip import Catalog, plan
from bedrock_lab.models import BedrockModel
from bedrock_lab.common import ApiError
from pathlib import Path

app=BedrockAgentCoreApp()
catalog=Catalog(Path(__file__).resolve().parents[1]/"fixtures"/"catalog.csv")
client=boto3.client("bedrock-runtime",config=Config(connect_timeout=3,read_timeout=10,
    retries={"mode":"standard","total_max_attempts":1}))
model=BedrockModel(client,os.environ["BEDROCK_MODEL_ID"],os.environ["GUARDRAIL_ID"],os.environ["GUARDRAIL_VERSION"])

@app.entrypoint
def invoke(payload):
    try:
        if os.environ.get("LAB_AGENT_FRAMEWORK") == "strands":
            from integrations.strands_trip import plan_strands
            return plan_strands(catalog,payload)
        return plan(model,catalog,payload)
    except ApiError as exc:
        return {"error":exc.code,"status":exc.status}

if __name__=="__main__": app.run()
