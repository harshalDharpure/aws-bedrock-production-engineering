"""API Gateway HTTP API v2 event adapter. JWT identity only from trusted authorizer."""
import base64
import binascii
import json
import logging
import os
from .app import create_app, MAX_BODY
from .common import ApiError, Response, parse_json, principal

logging.getLogger().setLevel(logging.INFO)
_app=None

def serialize(response):
    if isinstance(response.body,bytes):
        body=base64.b64encode(response.body).decode("ascii"); binary=True
    else:
        body=json.dumps(response.body,ensure_ascii=False,allow_nan=False); binary=False
    return {"statusCode":response.status,"headers":{
        "content-type":response.content_type,"cache-control":"no-store",
        "x-content-type-options":"nosniff"},"body":body,"isBase64Encoded":binary}

def handle(event, app):
    try:
        if event.get("version")!="2.0": raise ApiError(400,"unsupported_event")
        context=event.get("requestContext",{})
        method=context.get("http",{}).get("method")
        path=event.get("rawPath")
        if not isinstance(method,str) or not isinstance(path,str):
            raise ApiError(400,"invalid_event")
        claims=context.get("authorizer",{}).get("jwt",{}).get("claims",{})
        issuer=claims.get("iss")
        subject=claims.get("sub")
        if not isinstance(issuer,str) or issuer!=os.environ.get("JWT_ISSUER") or not isinstance(subject,str):
            raise ApiError(401,"authentication_required")
        who=principal(issuer,subject)
        headers={k.lower():v for k,v in (event.get("headers") or {}).items()}
        raw=event.get("body") or ""
        if not isinstance(raw,str) or len(raw)>MAX_BODY*2: raise ApiError(413,"body_too_large")
        if event.get("isBase64Encoded"):
            raw=base64.b64decode(raw,validate=True).decode()
        if len(raw.encode())>MAX_BODY: raise ApiError(413,"body_too_large")
        body=None
        if raw:
            if headers.get("content-type","").split(";")[0].strip().lower()!="application/json":
                raise ApiError(415,"json_required")
            body=parse_json(raw)
        return serialize(app.dispatch(method,path,who,body,headers))
    except (UnicodeError,binascii.Error):
        return serialize(Response(400,{"error":"invalid_body"}))
    except ApiError as exc:
        return serialize(Response(exc.status,{"error":exc.code}))
    except Exception:
        return serialize(Response(400,{"error":"invalid_event"}))

def handler(event,context):
    global _app
    if _app is None: _app=create_app("aws")
    return handle(event,_app)
