"""Development-only HTTP server (loopback), with offline deterministic fixtures."""
import argparse
import hmac
import json
import logging
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit
from .app import MAX_BODY, create_app
from .common import ApiError, Response, principal, parse_json

def serve(app,port,tokens):
    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            super().setup()
            self.connection.settimeout(10)
        def log_message(self,*args): pass
        def respond(self,res):
            data=res.body if isinstance(res.body,bytes) else json.dumps(res.body,ensure_ascii=False).encode()
            self.send_response(res.status)
            self.send_header("Content-Type",res.content_type)
            self.send_header("Cache-Control","no-store")
            self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("Content-Length",str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        def route(self):
            try:
                auth=self.headers.get("Authorization","")
                who=next((who for token,who in tokens.items() if hmac.compare_digest(auth,"Bearer "+token)),None)
                path=urlsplit(self.path).path
                if not who and path!="/health": raise ApiError(401,"authentication_required")
                body=None
                if self.command in {"POST","PUT"}:
                    if self.headers.get("Transfer-Encoding"): raise ApiError(400,"chunked_not_supported")
                    try: n=int(self.headers.get("Content-Length","0"))
                    except ValueError: raise ApiError(400,"invalid_content_length") from None
                    if not 0<=n<=MAX_BODY: raise ApiError(413,"body_too_large")
                    if self.headers.get_content_type()!="application/json": raise ApiError(415,"json_required")
                    body=parse_json(self.rfile.read(n).decode("utf-8"))
                self.respond(app.dispatch(self.command,path,who,body,{k.lower():v for k,v in self.headers.items()}))
            except ApiError as exc:
                self.respond(Response(exc.status,{"error":exc.code}))
            except (UnicodeError,ValueError,TimeoutError):
                self.respond(Response(400,{"error":"invalid_body"}))
        do_GET=do_POST=do_PUT=do_DELETE=route
    with ThreadingHTTPServer(("127.0.0.1",port),Handler) as server:
        print(f"Local demo API listening on http://127.0.0.1:{port}",flush=True)
        server.serve_forever()

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--port",type=int,default=8000)
    p.add_argument("--data",default="./.lab-data")
    a=p.parse_args()
    logging.basicConfig(level=logging.INFO)
    app=create_app("demo",a.data)
    # These demo tokens are never accepted by the AWS handler.
    alice=principal("local-demo","alice"); bob=principal("local-demo","bob")
    if app.store.get(app.reservations.key(alice,"DEMO-1001")) is None:
        app.reservations.seed(alice,"DEMO-1001","2027-01-01","2027-01-03","2027-01-17",3000)
    if app.store.get(app.reservations.key(bob,"DEMO-2001")) is None:
        app.reservations.seed(bob,"DEMO-2001","2027-01-01","2027-01-02","2027-01-12",2500)
    serve(app,a.port,{"demo-alice":alice,"demo-bob":bob})

if __name__=="__main__": main()
