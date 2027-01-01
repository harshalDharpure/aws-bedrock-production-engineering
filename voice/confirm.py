"""Explicit terminal confirmation, separate from the model's tool interface."""
import argparse
import json
import os
import urllib.request
import urllib.parse
from bedrock_lab.common import identifier

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--api",required=True)
    p.add_argument("--reservation",required=True)
    p.add_argument("--new-check-out",required=True)
    a=p.parse_args()
    token=os.environ["LAB_API_TOKEN"]
    base=urllib.parse.urlparse(a.api)
    if base.username or base.password or base.query or base.fragment or (base.scheme!="https" and not(base.scheme=="http" and base.hostname=="127.0.0.1")):
        p.error("HTTPS required except loopback")
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self,*args,**kwargs): return None
    opener=urllib.request.build_opener(NoRedirect)
    def send(operation,data):
        url=a.api.rstrip("/")+"/v1/reservations/"+identifier(a.reservation)+"/"+operation
        req=urllib.request.Request(url,data=json.dumps(data).encode(),method="POST",
            headers={"Authorization":"Bearer "+token,"Content-Type":"application/json"})
        with opener.open(req,timeout=10) as res: return json.loads(res.read(32_000))
    quote=send("propose",{"new_check_out":a.new_check_out})
    print(json.dumps({k:v for k,v in quote.items() if k!="confirmation_token"},indent=2))
    if input("Type CONFIRM to commit this exact reservation change: ")!="CONFIRM":
        print("No reservation change committed."); return
    print(json.dumps(send("confirm",{"confirm":True,"confirmation_token":quote["confirmation_token"]}),indent=2))

if __name__=="__main__": main()
