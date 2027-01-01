"""Offline replay of tool events and interruption; no audio generation or SDK."""
import asyncio
import base64
import json
from .protocol import SonicProtocol,VoiceController

class Replay:
    def __init__(self): self.sent=[]
    async def send(self,item): self.sent.append(item)
    async def close(self): pass

async def main():
    t=Replay()
    c=VoiceController(SonicProtocol(),t,lambda rid:{"reservation_id":rid,"check_out":"2027-01-03","synthetic":True})
    await c.start()
    await c.handle({"event":{"toolUse":{"toolUseId":"offline-read","toolName":"get_reservation",
        "content":json.dumps({"reservation_id":"DEMO-1001"})}}})
    result=[x["event"]["toolResult"] for x in t.sent if "toolResult" in x["event"]][0]
    print("Read-only lookup result:",result["content"])
    await c.handle({"event":{"audioOutput":{"completionId":"turn1","content":base64.b64encode(bytes(960)).decode()}}})
    print("Queued silent test frames:",c.playback.queue.qsize())
    await c.handle({"event":{"textOutput":{"completionId":"turn1","content":'{"interrupted":true}'}}})
    print("After interruption:",c.playback.queue.qsize())
    await c.close()
    print("Offline event replay complete. No microphone, model or cloud service called.")

if __name__=="__main__": asyncio.run(main())
