"""Polling worker for local development, and scheduled Lambda for AWS."""
import argparse
import logging
import time
from .app import create_app
log=logging.getLogger(__name__)
_app=None

def handler(event, context):
    global _app
    if _app is None: _app=create_app("aws")
    # One image per invocation to bound provider time and concurrency.
    count=_app.images.work(1)
    log.info("image_jobs_processed=%d",count)
    return {"processed":count}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--data",default="./.lab-data")
    p.add_argument("--once",action="store_true")
    a=p.parse_args()
    logging.basicConfig(level=logging.INFO)
    app=create_app("demo",a.data)
    while True:
        worked=app.images.work(2)
        if a.once:
            print(f"processed={worked}"); break
        if not worked: time.sleep(0.5)

if __name__=="__main__": main()
