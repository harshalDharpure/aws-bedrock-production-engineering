"""Transport-independent HTTP application. No external dependency in demo mode."""
from __future__ import annotations
import logging
import os
import re
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from . import codegen, meetings, trip
from .common import ApiError, Response, parse_json, principal
from .images import ImageJobs, DemoImage, CanvasImage, LocalArtifacts, S3Artifacts
from .models import DemoModel, BedrockModel, deadline
from .reservations import Reservations
from .search import MemorySearch, FixtureSearch, BraveSearch
from .store import SQLiteStore, DynamoStore, rate_limit
log = logging.getLogger(__name__)
MAX_BODY=100_000

@dataclass
class App:
    store: object
    model: object
    images: ImageJobs
    catalog: trip.Catalog
    search: MemorySearch
    reservations: Reservations
    mode: str
    rpm: int = 30

    def dispatch(self, method, path, who, body=None, headers=None):
        rid=uuid.uuid4().hex
        started=time.monotonic()
        status=500
        ctx=deadline.set(started+25 if self.mode=="aws" else None)
        try:
            if method=="GET" and path=="/health":
                status=200
                return Response(status,{"status":"ok","mode":self.mode})
            if not who:
                raise ApiError(401,"authentication_required")
            rate_limit(self.store,who,self.rpm)
            result=self._route(method,path,who,body,headers or {})
            status=result.status
            return result
        except ApiError as exc:
            status=exc.status
            return Response(status,{"error":exc.code,"request_id":rid})
        except Exception as exc:
            # Never log user prompts, tokens, secrets, provider payloads or stack data.
            log.error("unexpected_error request_id=%s category=%s",rid,type(exc).__name__)
            return Response(500,{"error":"internal_error","request_id":rid})
        finally:
            deadline.reset(ctx)
            log.info("request id=%s method=%s status=%d ms=%d",rid,method,status,int((time.monotonic()-started)*1000))

    def _route(self, method, path, who, body, headers):
        if method=="POST":
            if path=="/v1/code": return Response(200,codegen.generate(self.model,body))
            if path=="/v1/meetings": return Response(200,meetings.summarize(self.model,body))
            if path=="/v1/trips": return Response(200,trip.plan(self.model,self.catalog,body))
            if path=="/v1/search": return Response(200,self.search.ask(who,body))
            if path=="/v1/images":
                key=headers.get("idempotency-key")
                if not key: raise ApiError(400,"idempotency_key_required")
                return Response(202,self.images.submit(who,body,key))
        if path=="/v1/memory":
            if method=="GET": return Response(200,self.search.memory(who))
            if method=="PUT": return Response(200,self.search.set_memory(who,body))
            if method=="DELETE":
                self.search.clear_memory(who)
                return Response(200,{"deleted":True})
        m=re.fullmatch(r"/v1/sessions/([A-Za-z0-9_-]{1,80})",path)
        if m and method=="DELETE":
            self.search.clear_session(who,m[1])
            return Response(200,{"deleted":True})
        m=re.fullmatch(r"/v1/images/([A-Za-z0-9_-]{1,80})(/artifact)?",path)
        if m and method=="GET":
            if not m[2]: return Response(200,self.images.status(who,m[1]))
            artifact=self.images.artifact(who,m[1])
            return Response(200,artifact,"image/png" if isinstance(artifact,bytes) else "application/json")
        m=re.fullmatch(r"/v1/reservations/([A-Za-z0-9_-]{1,80})(/propose|/confirm)?",path)
        if m:
            if method=="GET" and not m[2]: return Response(200,self.reservations.get(who,m[1]))
            if method=="POST" and m[2]=="/propose": return Response(200,self.reservations.propose(who,m[1],body))
            if method=="POST" and m[2]=="/confirm": return Response(200,self.reservations.confirm(who,m[1],body))
        raise ApiError(404,"route_not_found")

class LazySearch:
    def __init__(self, arn, client):
        self.arn,self.client=arn,client
        self._adapter=None
    def search(self, query):
        if not self.arn: raise ApiError(503,"search_not_configured")
        if not self._adapter:
            try:
                secret=self.client.get_secret_value(SecretId=self.arn)["SecretString"]
                self._adapter=BraveSearch(secret)
            except Exception:
                raise ApiError(503,"search_not_configured") from None
        return self._adapter.search(query)

def create_app(mode=None, data_dir=None):
    mode=mode or os.environ.get("LAB_MODE","demo")
    base=Path(__file__).resolve().parents[1]
    catalog=trip.Catalog(os.environ.get("CATALOG_PATH",str(base/"fixtures"/"catalog.csv")))
    if mode=="demo":
        root=Path(data_dir or os.environ.get("LAB_DATA","./.lab-data"))
        store=SQLiteStore(root/"lab.sqlite3")
        model=DemoModel()
        provider,artifacts=DemoImage(),LocalArtifacts(root/"artifacts")
        search=FixtureSearch()
    elif mode=="aws":
        import boto3
        from botocore.config import Config
        # Single layer of bounded retries for transient AWS errors.
        config=Config(connect_timeout=3,read_timeout=6,retries={"mode":"standard","total_max_attempts":1})
        region=os.environ["AWS_REGION"]
        runtime=boto3.client("bedrock-runtime",region_name=region,config=config)
        store=DynamoStore(os.environ["TABLE_NAME"],boto3.client("dynamodb",region_name=region,config=config))
        # Guardrail is required for AWS text calls. Configure an actual published version.
        model=BedrockModel(runtime,os.environ["BEDROCK_MODEL_ID"],
            os.environ["GUARDRAIL_ID"],os.environ["GUARDRAIL_VERSION"])
        # Separate read timeout to let image provider finish; worker Lambda is 120s.
        image_client=boto3.client("bedrock-runtime",region_name=region,
            config=Config(connect_timeout=3,read_timeout=75,retries={"total_max_attempts":1}))
        provider=CanvasImage(image_client,os.environ["IMAGE_MODEL_ID"], os.environ["GUARDRAIL_ID"], os.environ["GUARDRAIL_VERSION"],runtime)
        artifacts=S3Artifacts(os.environ["ARTIFACT_BUCKET"],boto3.client("s3",region_name=region,config=config))
        search=LazySearch(os.environ.get("SEARCH_SECRET_ARN"),boto3.client("secretsmanager",region_name=region,config=config))
    else:
        raise ValueError("LAB_MODE must be demo or aws")
    return App(store,model,ImageJobs(store,provider,artifacts),catalog,MemorySearch(store,model,search),
               Reservations(store),mode,int(os.environ.get("REQUESTS_PER_MINUTE","30")))
