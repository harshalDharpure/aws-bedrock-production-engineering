"""Live Nova Sonic v1 microphone client; run only with AWS credentials and approval.

Uses official event-stream Python SDK; no audio is stored or transcribed in logs.
"""
import argparse
import asyncio
import json
import os
import urllib.request
import urllib.parse
from .protocol import SonicProtocol, VoiceController

class NovaTransport:
    def __init__(self, stream, chunk_class, payload_class):
        self.stream,self.chunk_class,self.payload_class=stream,chunk_class,payload_class
        self.output=None
    @classmethod
    async def open(cls,region,model):
        from aws_sdk_bedrock_runtime.client import BedrockRuntimeClient, InvokeModelWithBidirectionalStreamOperationInput
        from aws_sdk_bedrock_runtime.models import InvokeModelWithBidirectionalStreamInputChunk, BidirectionalInputPayloadPart
        from aws_sdk_bedrock_runtime.config import Config, HTTPAuthSchemeResolver, SigV4AuthScheme
        from smithy_aws_core.credentials_resolvers.environment import EnvironmentCredentialsResolver
        # Nova v1 guide's environment-resolver API. For SSO export short-lived
        # credentials in the shell, including AWS_SESSION_TOKEN; never save them.
        client=BedrockRuntimeClient(config=Config(
            endpoint_uri=f"https://bedrock-runtime.{region}.amazonaws.com",region=region,
            aws_credentials_identity_resolver=EnvironmentCredentialsResolver(),
            http_auth_scheme_resolver=HTTPAuthSchemeResolver(),
            http_auth_schemes={"aws.auth#sigv4":SigV4AuthScheme()}))
        stream=await asyncio.wait_for(client.invoke_model_with_bidirectional_stream(
            InvokeModelWithBidirectionalStreamOperationInput(model_id=model)),timeout=15)
        return cls(stream,InvokeModelWithBidirectionalStreamInputChunk,BidirectionalInputPayloadPart)
    async def send(self,data):
        payload=self.payload_class(bytes_=json.dumps(data,separators=(",",":")).encode())
        await self.stream.input_stream.send(self.chunk_class(value=payload))
    async def receive(self):
        if self.output is None: self.output=(await self.stream.await_output())[1]
        result=await self.output.receive()
        if result is None: return None
        if not hasattr(result,"value") or not hasattr(result.value,"bytes_"):
            raise RuntimeError("unexpected Nova stream event")
        return json.loads(result.value.bytes_.decode())
    async def close(self):
        await asyncio.wait_for(self.stream.input_stream.close(),timeout=5)

def make_lookup(base,token):
    parsed=urllib.parse.urlparse(base)
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError("invalid API base")
    if parsed.scheme!="https" and not (parsed.scheme=="http" and parsed.hostname=="127.0.0.1"):
        raise ValueError("API must be HTTPS except loopback")
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self,*args,**kwargs): return None
    def lookup(rid):
        from bedrock_lab.common import identifier
        url=base.rstrip("/")+"/v1/reservations/"+identifier(rid)
        req=urllib.request.Request(url,headers={"Authorization":"Bearer "+token})
        with urllib.request.build_opener(NoRedirect).open(req,timeout=5) as r:
            return json.loads(r.read(32_000))
    return lookup

async def run(args):
    import sounddevice as sd
    lookup=make_lookup(args.api,os.environ["LAB_API_TOKEN"])
    transport=await NovaTransport.open(args.region,args.model)
    ctl=VoiceController(SonicProtocol(args.voice),transport,lookup)
    # 32ms input and <=20ms output writes. The device buffer may add latency.
    # No blocking read/write occurs on the asyncio event loop.
    try:
        await ctl.start()
        with sd.RawInputStream(samplerate=16000,channels=1,dtype="int16",blocksize=512) as mic, \
             sd.RawOutputStream(samplerate=24000,channels=1,dtype="int16",blocksize=480) as speaker:
            async def capture():
                while True:
                    frame, over=await asyncio.to_thread(mic.read,512)
                    if over: raise RuntimeError("microphone overflow")
                    await ctl.input(bytes(frame))
            async def receive():
                while True:
                    data=await transport.receive()
                    if data is None: return
                    await ctl.handle(data)
            async def playback():
                while True:
                    gen,pcm=await ctl.playback.queue.get()
                    if gen==ctl.playback.generation:
                        await asyncio.to_thread(speaker.write,pcm)
            tasks=[asyncio.create_task(fn()) for fn in (capture,receive,playback)]
            try:
                print("Speak now. Session will end automatically; Ctrl+C stops sooner.",flush=True)
                done,_=await asyncio.wait(tasks,timeout=args.seconds,return_when=asyncio.FIRST_COMPLETED)
                for task in done: task.result()
            finally:
                for task in tasks: task.cancel()
                await asyncio.gather(*tasks,return_exceptions=True)
    finally:
        await ctl.close()

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--api",required=True,help="Authenticated HTTP API URL")
    p.add_argument("--region",required=True)
    p.add_argument("--model",default="amazon.nova-sonic-v1:0")
    p.add_argument("--voice",default="matthew")
    p.add_argument("--seconds",type=int,default=60)
    a=p.parse_args()
    if not 1<=a.seconds<=180: p.error("seconds must be 1–180")
    asyncio.run(run(a))

if __name__=="__main__": main()
