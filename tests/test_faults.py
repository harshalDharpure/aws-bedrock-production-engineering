import base64
import json
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from bedrock_lab.app import create_app
from bedrock_lab.common import ApiError
from bedrock_lab.images import ImageJobs, DemoImage, S3Artifacts
from bedrock_lab.models import reply
from bedrock_lab.store import rate_limit
from bedrock_lab.lambda_api import handle
from bedrock_lab.search import BraveSearch

class FaultTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.app=create_app("demo",self.tmp.name)
        self.app.rpm=1000

    def test_parallel_job_submit(self):
        def submit(_): return self.app.images.submit("alice",{"prompt":"x"},"id")
        with ThreadPoolExecutor(max_workers=8) as pool:
            rows=list(pool.map(submit,range(8)))
        self.assertEqual(len({x["job_id"] for x in rows}),1)
        self.assertEqual(len(self.app.store.due_jobs(2**31,100)),1)

    def test_expired_lease_recovery(self):
        now=[1000]
        job=ImageJobs(self.app.store,DemoImage(),self.app.images.artifacts,clock=lambda:now[0],lease=10)
        jid=job.submit("a",{"prompt":"x"},"id")["job_id"]
        key=f"job:a:{jid}"
        old=self.app.store.get(key)
        self.app.store.put(key,{**old.data,"state":"running","attempts":1,"due":1010,"lease_id":"old"},old.version)
        self.assertEqual(job.work(),0)
        now[0]=1011
        self.assertEqual(job.work(),1)
        self.assertEqual(job.status("a",jid)["state"],"succeeded")
        self.assertEqual(job.status("a",jid)["attempts"],2)

    def test_stale_worker_cannot_publish_after_recovery(self):
        now=[1000]
        newer=ImageJobs(self.app.store,DemoImage(),self.app.images.artifacts,clock=lambda:now[0],lease=10)
        class Slow:
            def generate(_,**kw):
                now[0]+=11
                self.assertEqual(newer.work(),1)
                return DemoImage().generate(**kw)
        older=ImageJobs(self.app.store,Slow(),self.app.images.artifacts,clock=lambda:now[0],lease=10)
        jid=older.submit("a",{"prompt":"x"},"id")["job_id"]
        older.work()
        status=older.status("a",jid); self.assertEqual(status["attempts"],2)
        self.assertEqual(status["state"],"succeeded")

    def test_session_deletion_fences_inflight_writer(self):
        class M:
            def converse(_, *args, **kwargs):
                self.app.search.clear_session("alice","session")
                return reply({"answer":"fixture","citations":["s1"]})
        self.app.search.model=M()
        response=self.app.dispatch("POST","/v1/search","alice",{"query":"x","session_id":"session","remember_turn":True})
        self.assertEqual(response.status,409)
        self.assertEqual(self.app.store.get("session:alice:session").data,{"turns":[]})

    def test_rate_limit_window_advance(self):
        rate_limit(self.app.store,"a",1,lambda:0)
        with self.assertRaises(ApiError): rate_limit(self.app.store,"a",1,lambda:59)
        rate_limit(self.app.store,"a",1,lambda:60)

    def test_guardrail_stop_not_retried(self):
        class M:
            def converse(self,*args,**kw): return {"stopReason":"guardrail_intervened"}
        self.app.model=M()
        self.assertEqual(self.app.dispatch("POST","/v1/code","alice",{"prompt":"x"}).status,422)

    def test_s3_presign_scoped(self):
        class C:
            def generate_presigned_url(self,operation,**kwargs):
                self.operation,self.kwargs=operation,kwargs
                return "https://example.invalid/signed"
        c=C(); s=S3Artifacts("bucket",c); out=s.get("abc/def/ghi.png")
        self.assertEqual(c.kwargs["Params"]["Key"],"abc/def/ghi.png")
        self.assertEqual(c.kwargs["ExpiresIn"],120)
        self.assertEqual(out["expires_in"],120)

    def test_wrong_issuer(self):
        evt={"version":"2.0","rawPath":"/v1/memory","requestContext":{"http":{"method":"GET"},
              "authorizer":{"jwt":{"claims":{"iss":"attacker","sub":"alice"}}}}}
        with patch.dict(os.environ,{"JWT_ISSUER":"trusted"}):
            self.assertEqual(handle(evt,self.app)["statusCode"],401)

    def test_search_provider_is_fixed_and_skips_non_https_sources(self):
        import io
        body=json.dumps({"web":{"results":[{"url":"http://bad.invalid","title":"bad","description":"bad"},
            {"url":"https://example.invalid/article","title":"good","description":"snippet"}]}}).encode()
        class O:
            def open(self,req,**kw):
                assert req.full_url.startswith("https://api.search.brave.com/res/v1/web/search?")
                assert req.get_header("X-subscription-token")=="token"
                return io.BytesIO(body)
        with patch("urllib.request.build_opener",return_value=O()):
            results=BraveSearch("token").search("https://malicious.invalid")
        self.assertEqual(len(results),1); self.assertEqual(results[0]["url"],"https://example.invalid/article")

if __name__=="__main__": unittest.main()
