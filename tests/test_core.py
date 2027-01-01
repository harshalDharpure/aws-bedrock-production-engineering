import asyncio
import base64
import io
import json
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
from bedrock_lab.app import create_app
from bedrock_lab.common import ApiError, principal, parse_json
from bedrock_lab.images import DemoImage, validate_png, CanvasImage, ImageJobs
from bedrock_lab.lambda_api import handle
from bedrock_lab.models import BedrockModel, reply, DemoModel
from bedrock_lab.store import SQLiteStore, Conflict, rate_limit, DynamoStore
from voice.protocol import SonicProtocol, Playback, VoiceController

class AppTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.app=create_app("demo",self.tmp.name)
        self.a=principal("demo","alice"); self.b=principal("demo","bob")
        self.app.rpm=1000
        self.app.reservations.seed(self.a,"r1","2027-01-01","2027-01-03","2027-01-15",3000)
    def call(self,method,path,payload=None,who="alice",headers=None):
        return self.app.dispatch(method,path,self.a if who=="alice" else self.b if who=="bob" else None,payload,headers)
    def test_auth_required(self): self.assertEqual(self.call("GET","/v1/memory",who=None).status,401)
    def test_health(self): self.assertEqual(self.call("GET","/health",who=None).status,200)
    def test_codegen(self):
        r=self.call("POST","/v1/code",{"prompt":"binary search"})
        self.assertEqual(r.status,200); self.assertIn("def binary_search",r.body["code"])
        self.assertEqual(r.body["execution"],"not_run")
    def test_codegen_never_executes(self):
        class M:
            def converse(self,*a,**kw): return reply({"code":"raise RuntimeError('never')","explanation":"code"})
        self.app.model=M()
        self.assertEqual(self.call("POST","/v1/code",{"prompt":"x"}).status,200)
    def test_codegen_invalid(self):
        self.assertEqual(self.call("POST","/v1/code",{"prompt":"x","language":"unknown"}).status,400)
    def test_codegen_model_malformed(self):
        class M:
            def converse(self,*a,**kw): return reply({"unexpected":"x"})
        self.app.model=M()
        self.assertEqual(self.call("POST","/v1/code",{"prompt":"x"}).status,502)
    def test_meeting_grounding(self):
        r=self.call("POST","/v1/meetings",{"transcript":"We decided to use AWS.\nAction: prepare CI."})
        self.assertEqual(r.status,200); self.assertEqual(len(r.body["decisions"]),1)
        self.assertEqual(r.body["action_items"][0]["line"],2)
        self.assertIsNone(r.body["action_items"][0]["owner"])
    def test_meeting_hallucination_rejected(self):
        class M:
            def converse(self,*a,**kw):
                return reply({"decisions":[{"line":1,"text":"invented"}],"actions":[]})
        self.app.model=M()
        self.assertEqual(self.call("POST","/v1/meetings",{"transcript":"actual text"}).status,502)
    def test_meeting_multichunk(self):
        lines=["We decided "+str(i)+"."+("z"*1300) for i in range(6)]
        r=self.call("POST","/v1/meetings",{"transcript":"\n".join(lines)})
        self.assertEqual(r.status,200); self.assertEqual(r.body["chunks_processed"],2)
        self.assertEqual(len(r.body["decisions"]),6)
    def test_trip(self):
        r=self.call("POST","/v1/trips",{"city":"Bengaluru","nightly_budget_inr":4000,"meal_budget_inr":500,"vegetarian":True})
        self.assertEqual(r.status,200)
        self.assertFalse(r.body["booking_created"])
        self.assertEqual([x["id"] for x in r.body["recommendations"]["hotel"]],["h1"])
        self.assertEqual([x["id"] for x in r.body["recommendations"]["restaurant"]],["r1"])
    def test_trip_rejects_tool_injection(self):
        class Model:
            def converse(self,*a,**kw):
                return {"stopReason":"tool_use","output":{"message":{"role":"assistant",
                  "content":[{"toolUse":{"toolUseId":"attack","name":"shell","input":{}}}]}}}
        self.app.model=Model()
        r=self.call("POST","/v1/trips",{"city":"Bengaluru","nightly_budget_inr":4000,"meal_budget_inr":500})
        self.assertEqual(r.status,502)
    def test_image_job_lifecycle(self):
        r=self.call("POST","/v1/images",{"prompt":"abstract test"},headers={"idempotency-key":"x"})
        self.assertEqual(r.status,202); job=r.body["job_id"]
        self.assertEqual(self.call("GET",f"/v1/images/{job}").body["state"],"pending")
        self.assertEqual(self.app.images.work(),1)
        self.assertEqual(self.call("GET",f"/v1/images/{job}").body["state"],"succeeded")
        artifact=self.call("GET",f"/v1/images/{job}/artifact")
        self.assertEqual(artifact.content_type,"image/png")
        validate_png(artifact.body,512,512)
        self.assertEqual(self.call("GET",f"/v1/images/{job}/artifact",who="bob").status,404)
    def test_image_idempotency(self):
        h={"idempotency-key":"same"}
        a=self.call("POST","/v1/images",{"prompt":"A"},headers=h)
        b=self.call("POST","/v1/images",{"prompt":"A"},headers=h)
        self.assertEqual(a.body["job_id"],b.body["job_id"])
        self.assertEqual(self.call("POST","/v1/images",{"prompt":"B"},headers=h).status,409)
        self.assertEqual(self.call("POST","/v1/images",{"prompt":"x"}).status,400)
    def test_image_invalid_dimensions(self):
        self.assertEqual(self.call("POST","/v1/images",{"prompt":"x","width":513},headers={"idempotency-key":"z"}).status,400)
    def test_memory_isolation_consent_and_delete(self):
        self.assertEqual(self.call("PUT","/v1/memory",{"preferences":{"language":"English"},"consent":False}).status,400)
        self.assertEqual(self.call("PUT","/v1/memory",{"preferences":{"language":"English"},"consent":True}).status,200)
        self.assertEqual(self.call("GET","/v1/memory",who="bob").body,{"preferences":{}})
        self.assertTrue(self.call("DELETE","/v1/memory").body["deleted"])
        self.assertEqual(self.call("GET","/v1/memory").body,{"preferences":{}})
    def test_search_sessions(self):
        r=self.call("POST","/v1/search",{"query":"Bedrock","session_id":"s1","remember_turn":True})
        self.assertEqual(r.status,200); self.assertTrue(r.body["history_saved"])
        self.assertFalse(r.body["verified"])
        self.assertIsNotNone(self.app.store.get(f"session:{self.a}:s1"))
        self.assertIsNone(self.app.store.get(f"session:{self.b}:s1"))
        self.call("DELETE","/v1/sessions/s1")
        self.assertEqual(self.app.store.get(f"session:{self.a}:s1").data,{"turns":[]})
    def test_search_no_persistence_by_default(self):
        self.call("POST","/v1/search",{"query":"Bedrock","session_id":"s2"})
        self.assertIsNone(self.app.store.get(f"session:{self.a}:s2"))
    def test_invalid_citation(self):
        class M:
            def converse(self,*a,**kw): return reply({"answer":"x","citations":["fake"]})
        self.app.search.model=M()
        self.assertEqual(self.call("POST","/v1/search",{"query":"x","session_id":"s"}).status,502)
    def test_reservation_isolation(self):
        self.assertEqual(self.call("GET","/v1/reservations/r1",who="bob").status,404)
        self.assertEqual(self.call("GET","/v1/reservations/r1").body["check_out"],"2027-01-03")
    def test_reservation_confirm_idempotent(self):
        q=self.call("POST","/v1/reservations/r1/propose",{"new_check_out":"2027-01-05"}).body
        self.assertEqual(q["additional_inr"],6000)
        body={"confirmation_token":q["confirmation_token"],"confirm":True}
        self.assertEqual(self.call("POST","/v1/reservations/r1/confirm",body,who="bob").status,404)
        self.assertEqual(self.call("POST","/v1/reservations/r1/confirm",{**body,"confirm":False}).status,400)
        a=self.call("POST","/v1/reservations/r1/confirm",body)
        b=self.call("POST","/v1/reservations/r1/confirm",body)
        self.assertEqual(a.body,b.body); self.assertTrue(a.body["committed"])
        self.assertEqual(self.call("GET","/v1/reservations/r1").body["check_out"],"2027-01-05")
    def test_reservation_conflicting_quote(self):
        q=self.call("POST","/v1/reservations/r1/propose",{"new_check_out":"2027-01-05"}).body
        self.call("POST","/v1/reservations/r1/propose",{"new_check_out":"2027-01-06"})
        self.assertEqual(self.call("POST","/v1/reservations/r1/confirm",{"confirm":True,"confirmation_token":q["confirmation_token"]}).status,409)
    def test_reservation_expiry(self):
        current=[1000]
        self.app.reservations.clock=lambda:current[0]
        q=self.call("POST","/v1/reservations/r1/propose",{"new_check_out":"2027-01-04"}).body
        current[0]=1400
        self.assertEqual(self.call("POST","/v1/reservations/r1/confirm",{"confirm":True,"confirmation_token":q["confirmation_token"]}).status,409)
    def test_reservation_no_inventory(self):
        self.assertEqual(self.call("POST","/v1/reservations/r1/propose",{"new_check_out":"2027-01-20"}).status,409)
    def test_reservation_parallel_confirm(self):
        q=self.app.reservations.propose(self.a,"r1",{"new_check_out":"2027-01-07"})
        body={"confirm":True,"confirmation_token":q["confirmation_token"]}
        with ThreadPoolExecutor(max_workers=8) as pool:
            results=list(pool.map(lambda _:self.app.reservations.confirm(self.a,"r1",body),range(8)))
        self.assertEqual(len({x["receipt_id"] for x in results}),1)
        self.assertEqual(len(self.app.store.get(self.app.reservations.key(self.a,"r1")).data["receipts"]),1)
    def test_rate_limit(self):
        self.app.rpm=1
        self.assertEqual(self.call("GET","/v1/memory").status,200)
        self.assertEqual(self.call("GET","/v1/memory").status,429)
        self.assertEqual(self.call("GET","/v1/memory",who="bob").status,200)
    def test_invalid_json(self):
        with self.assertRaises(ApiError): parse_json('{"a":1,"a":2}')
        with self.assertRaises(ApiError): parse_json('{"a":NaN}')
    def test_lambda_jwt(self):
        event={"version":"2.0","rawPath":"/v1/memory","requestContext":{
            "http":{"method":"GET"},"authorizer":{"jwt":{"claims":{"iss":"demo","sub":"alice"}}}}}
        with patch.dict(os.environ,{"JWT_ISSUER":"demo"}):
            self.assertEqual(handle(event,self.app)["statusCode"],200)
            event["requestContext"]["authorizer"]={}
            self.assertEqual(handle(event,self.app)["statusCode"],401)
    def test_lambda_rejects_spoofed_header(self):
        event={"version":"2.0","rawPath":"/v1/memory","requestContext":{"http":{"method":"GET"}},
               "headers":{"x-user":"alice","authorization":"Bearer demo-alice"}}
        with patch.dict(os.environ,{"JWT_ISSUER":"demo"}):
            self.assertEqual(handle(event,self.app)["statusCode"],401)
    def test_lambda_accepts_base64(self):
        body=base64.b64encode(b'{"prompt":"binary search"}').decode()
        event={"version":"2.0","rawPath":"/v1/code","isBase64Encoded":True,"body":body,
            "headers":{"content-type":"application/json"},
            "requestContext":{"http":{"method":"POST"},"authorizer":{"jwt":{"claims":{"iss":"demo","sub":"alice"}}}}}
        with patch.dict(os.environ,{"JWT_ISSUER":"demo"}):
            self.assertEqual(handle(event,self.app)["statusCode"],200)

class InfrastructureTests(unittest.TestCase):
    def test_store_cas(self):
        with tempfile.TemporaryDirectory() as root:
            s=SQLiteStore(Path(root)/"db")
            r=s.put("a",{"first":True},None)
            with self.assertRaises(Conflict): s.put("a",{"first":False},None)
            self.assertEqual(s.put("a",{"first":False},r.version).version,2)
            with self.assertRaises(Conflict): s.delete("a",1)
            s.delete("a",2); self.assertIsNone(s.get("a"))
    def test_image_retry_and_expired_lease(self):
        class Bad:
            def generate(self,**kw): raise RuntimeError("fail")
        with tempfile.TemporaryDirectory() as root:
            app=create_app("demo",root); now=[1]
            job=ImageJobs(app.store,Bad(),app.images.artifacts,clock=lambda:now[0],max_attempts=2)
            result=job.submit("a",{"prompt":"x"},"key"); jid=result["job_id"]
            job.work(); self.assertEqual(job.status("a",jid)["state"],"pending")
            now[0]=100; job.work(); self.assertEqual(job.status("a",jid)["state"],"failed")
    def test_png_corruption(self):
        data=DemoImage().generate("x",512,512,1)
        with self.assertRaises(ApiError): validate_png(data[:-1],512,512)
        with self.assertRaises(ApiError): validate_png(data,1024,512)
    def test_canvas_contract(self):
        class C:
            def apply_guardrail(self,**kw): return {"action":"NONE"}
            def invoke_model(self,**kw):
                req=json.loads(kw["body"]); self.req=req
                data=DemoImage().generate("x",512,512,1)
                return {"body":io.BytesIO(json.dumps({"images":[base64.b64encode(data).decode()]}).encode())}
        c=C(); image=CanvasImage(c,"model","guard","1").generate("x",512,512,1)
        self.assertEqual(c.req["taskType"],"TEXT_IMAGE")
        validate_png(image,512,512)
    def test_canvas_policy(self):
        class C:
            def apply_guardrail(self,**kw): return {"action":"GUARDRAIL_INTERVENED"}
            def invoke_model(self,**kw): raise AssertionError("must not invoke")
        with self.assertRaises(ApiError) as exc:
            CanvasImage(C(),"model","guard","1").generate("x",512,512,1)
        self.assertEqual(exc.exception.status,422)
    def test_converse_contract(self):
        class C:
            def converse(self,**kw): self.args=kw; return reply("hello")
        c=C(); BedrockModel(c,"model","guard","1").converse("system",[{"role":"user","content":[{"text":"x"}]}])
        self.assertEqual(c.args["guardrailConfig"]["guardrailIdentifier"],"guard")
    def test_dynamodb_conditional_contract(self):
        class D:
            def put_item(self,**args): self.args=args
        d=D(); s=DynamoStore("table",d); s.put("job:a:x",{"state":"pending","due":100},None)
        self.assertEqual(d.args["ConditionExpression"],"attribute_not_exists(pk)")
        self.assertEqual(d.args["Item"]["work"],{"S":"image"})
        s.put("job:a:x",{"state":"succeeded"},1)
        self.assertEqual(d.args["ConditionExpression"],"#v = :v")
        self.assertNotIn("work",d.args["Item"])

class VoiceTests(unittest.IsolatedAsyncioTestCase):
    async def test_protocol_and_frames(self):
        p=SonicProtocol()
        names=[next(iter(x["event"])) for x in p.start()]
        self.assertEqual(names,["sessionStart","promptStart","contentStart","textInput","contentEnd","contentStart"])
        self.assertEqual(base64.b64decode(p.audio_frame(b"\0"*1024)["event"]["audioInput"]["content"]),b"\0"*1024)
        self.assertEqual(next(iter(p.end()[-1]["event"])),"sessionEnd")
    async def test_barge_in_drops_late_frames(self):
        p=Playback(); p.append(b"\0"*960,"a"); p.interrupt("a"); p.append(b"\0"*960,"a")
        self.assertTrue(p.queue.empty())
        p.append(b"\0"*960,"b"); self.assertEqual(p.queue.qsize(),1)
    async def test_tool_result_lookup_only(self):
        class T:
            def __init__(self): self.sent=[]
            async def send(self,value): self.sent.append(value)
            async def close(self): pass
        t=T(); calls=[]; ctl=VoiceController(SonicProtocol(),t,lambda rid: calls.append(rid) or {"id":rid})
        request={"event":{"toolUse":{"toolUseId":"t","toolName":"get_reservation","content":'{"reservation_id":"r1"}'}}}
        await ctl.handle(request); await ctl.handle(request)
        self.assertEqual(calls,["r1"]); self.assertEqual(len(t.sent),3)
        self.assertEqual(t.sent[0]["event"]["contentStart"]["toolResultInputConfiguration"]["toolUseId"],"t")
        await ctl.handle({"event":{"toolUse":{"toolUseId":"evil","toolName":"confirm","content":"{}"}}})
        self.assertEqual(len(calls),1)
        self.assertIn("error",json.loads(t.sent[-2]["event"]["toolResult"]["content"]))
    async def test_interrupt_event(self):
        class T: pass
        c=VoiceController(SonicProtocol(),T(),lambda _: {})
        await c.handle({"event":{"audioOutput":{"completionId":"a","content":base64.b64encode(b"\0"*960).decode()}}})
        await c.handle({"event":{"textOutput":{"completionId":"a","content":'{ "interrupted": true }'}}})
        self.assertTrue(c.playback.queue.empty())

if __name__=="__main__": unittest.main()
