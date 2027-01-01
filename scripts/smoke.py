"""Fully offline smoke test through actual loopback HTTP, worker and durable DB."""
import base64
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
import urllib.error
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]

def main():
    with tempfile.TemporaryDirectory() as root:
        with socket.socket() as s:
            s.bind(("127.0.0.1",0)); port=s.getsockname()[1]
        base=f"http://127.0.0.1:{port}"
        server=subprocess.Popen([sys.executable,"-m","bedrock_lab.local","--port",str(port),"--data",root],
            cwd=ROOT,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        def call(method,path,data=None,token="demo-alice",headers=None,expect=200):
            h={"Content-Type":"application/json",**({"Authorization":f"Bearer {token}"} if token else {}),**(headers or {})}
            r=urllib.request.Request(base+path,data=json.dumps(data).encode() if data is not None else None,headers=h,method=method)
            try:
                response=urllib.request.urlopen(r,timeout=4)
            except urllib.error.HTTPError as exc: response=exc
            with response:
                assert response.status==expect,(path,response.status,response.read())
                raw=response.read()
                return raw if response.headers.get_content_type()=="image/png" else json.loads(raw)
        try:
            for _ in range(50):
                try: call("GET","/health",token=None); break
                except (OSError,urllib.error.URLError): time.sleep(.1)
            else: raise RuntimeError("server not ready")
            call("GET","/v1/memory",token=None,expect=401)
            assert "def binary_search" in call("POST","/v1/code",{"prompt":"binary search"})["code"]
            print("PASS 1 - code generation")
            m=call("POST","/v1/meetings",{"transcript":"We decided to ship.\nAction: prepare tests."})
            assert m["action_items"][0]["line"]==2
            print("PASS 2 - evidence-backed meeting summary")
            job=call("POST","/v1/images",{"prompt":"test image"},headers={"Idempotency-Key":"smoke"},expect=202)["job_id"]
            subprocess.run([sys.executable,"-m","bedrock_lab.worker","--once","--data",root],cwd=ROOT,check=True,capture_output=True)
            assert call("GET",f"/v1/images/{job}")["state"]=="succeeded"
            assert call("GET",f"/v1/images/{job}/artifact").startswith(b"\x89PNG")
            call("GET",f"/v1/images/{job}/artifact",token="demo-bob",expect=404)
            print("PASS 3 - durable async image job and scoped artifact")
            trip=call("POST","/v1/trips",{"city":"Bengaluru","nightly_budget_inr":4000,"meal_budget_inr":500,"vegetarian":True})
            assert [a["id"] for a in trip["recommendations"]["restaurant"]]==["r1"]
            print("PASS 4 - bounded specialist tools")
            call("PUT","/v1/memory",{"consent":True,"preferences":{"language":"English"}})
            assert call("GET","/v1/memory",token="demo-bob")["preferences"]=={}
            result=call("POST","/v1/search",{"query":"Bedrock","session_id":"smoke","remember_turn":True})
            assert result["sources"] and result["history_saved"]
            call("DELETE","/v1/sessions/smoke"); call("DELETE","/v1/memory")
            print("PASS 5 - search and scoped consented memory")
            r=call("GET","/v1/reservations/DEMO-1001")
            assert r["check_out"]=="2027-01-03"
            call("GET","/v1/reservations/DEMO-1001",token="demo-bob",expect=404)
            q=call("POST","/v1/reservations/DEMO-1001/propose",{"new_check_out":"2027-01-05"})
            confirm={"confirmation_token":q["confirmation_token"],"confirm":True}
            a=call("POST","/v1/reservations/DEMO-1001/confirm",confirm)
            b=call("POST","/v1/reservations/DEMO-1001/confirm",confirm)
            assert a==b and a["committed"]
            print("PASS 6 - front desk HTTP transaction (audio protocol tested separately)")
        finally:
            server.terminate()
            try: server.wait(timeout=5)
            except subprocess.TimeoutExpired: server.kill(); server.wait()
    print("HTTP smoke checks passed; no external services called.")

if __name__=="__main__": main()
