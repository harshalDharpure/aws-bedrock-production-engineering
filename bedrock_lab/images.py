"""Durable image jobs: submit, lease, generate, publish, recover.

An expired lease is retried with bounded attempts. Provider billing is at-least-once;
the publicly visible artifact is selected by a conditional state transition.
"""
from __future__ import annotations
import base64
import hashlib
import json
import logging
import os
import secrets
import struct
import time
import zlib
from pathlib import Path
from .common import ApiError, canonical, digest, identifier, integer, obj, text
from .store import Conflict

log = logging.getLogger(__name__)
MAX_IMAGE_BYTES = 12_000_000
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"

def validate_png(data, width, height):
    """Bounded structural validation and CRC verification; no unsafe image decoder."""
    if not isinstance(data, bytes) or len(data) > MAX_IMAGE_BYTES or not data.startswith(PNG_SIGNATURE):
        raise ApiError(502, "invalid_image")
    pos, seen_header, seen_data = 8, False, False
    while pos + 12 <= len(data):
        n = struct.unpack_from(">I", data, pos)[0]
        if n > MAX_IMAGE_BYTES or pos + n + 12 > len(data):
            break
        tag = data[pos+4:pos+8]
        body = data[pos+8:pos+8+n]
        crc = struct.unpack_from(">I", data, pos+8+n)[0]
        if zlib.crc32(tag + body) & 0xffffffff != crc:
            break
        if not seen_header:
            if tag != b"IHDR" or n != 13 or struct.unpack_from(">II", body) != (width, height):
                break
            seen_header = True
        elif tag == b"IHDR":
            break
        if tag == b"IDAT":
            seen_data = True
        pos += n+12
        if tag == b"IEND":
            if n == 0 and seen_header and seen_data and pos == len(data):
                return data
            break
    raise ApiError(502, "invalid_image")

def chunk(tag, data):
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag+data)&0xffffffff)

class DemoImage:
    def generate(self, prompt, width, height, seed):
        # A deterministic abstract test PNG, not model-generated artwork.
        h = hashlib.sha256(f"{prompt}:{seed}".encode()).digest()
        rows = []
        for y in range(height):
            row = bytearray([0])
            for x in range(width):
                row.extend(((h[0]+x//4+y//8)%256, (h[1]+y//3)%256, (h[2]+x//5)%256))
            rows.append(row)
        return PNG_SIGNATURE + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(b"".join(rows))) + chunk(b"IEND", b"")

class CanvasImage:
    def __init__(self, client, model_id, guardrail_id=None, guardrail_version=None, guardrail_client=None):
        self.client, self.model_id = client, model_id
        self.guardrail_id, self.guardrail_version = guardrail_id, guardrail_version
        self.guardrail_client=guardrail_client or client
    def generate(self, prompt, width, height, seed):
        req = {"taskType": "TEXT_IMAGE", "textToImageParams": {"text": prompt},
               "imageGenerationConfig": {"numberOfImages": 1, "quality": "standard",
                    "width": width, "height": height, "seed": seed, "cfgScale": 6.5}}
        try:
            if self.guardrail_id:
                verdict = self.guardrail_client.apply_guardrail(guardrailIdentifier=self.guardrail_id,
                    guardrailVersion=self.guardrail_version, source="INPUT",
                    content=[{"text":{"text":prompt}}])
                if verdict.get("action") != "NONE":
                    raise ApiError(422,"image_prompt_policy_intervention")
            response = self.client.invoke_model(modelId=self.model_id, body=canonical(req),
                contentType="application/json", accept="application/json")
            with response["body"] as body:
                result = json.loads(body.read(MAX_IMAGE_BYTES*2))
            if result.get("error") or len(result.get("images", [])) != 1:
                raise ApiError(422, "image_rejected_or_unavailable")
            return base64.b64decode(result["images"][0], validate=True)
        except ApiError:
            raise
        except Exception:
            raise ApiError(503, "image_provider_failed") from None

class LocalArtifacts:
    def __init__(self, root):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
    def _path(self, key):
        # generated internally; reject traversal even if called incorrectly
        if not all(part and part.isalnum() for part in key.removesuffix(".png").split("/")) or not key.endswith(".png"):
            raise ValueError("unsafe artifact key")
        return self.root / key
    def put(self, key, data):
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + "." + secrets.token_hex(8) + ".tmp")
        try:
            with open(tmp, "xb") as out:
                out.write(data); out.flush(); os.fsync(out.fileno())
            os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)
    def get(self, key):
        try:
            return self._path(key).read_bytes()
        except FileNotFoundError:
            raise ApiError(404, "artifact_not_found") from None

class S3Artifacts:
    def __init__(self, bucket, client):
        self.bucket, self.client = bucket, client
    def put(self, key, data):
        self.client.put_object(Bucket=self.bucket, Key=key, Body=data,
            ContentType="image/png", ServerSideEncryption="AES256",
            CacheControl="private, no-store")
    def get(self, key):
        # A short-lived signed URL, returned only after ownership check.
        return {"download_url": self.client.generate_presigned_url("get_object",
            Params={"Bucket": self.bucket, "Key": key}, ExpiresIn=120), "expires_in": 120}

class ImageJobs:
    def __init__(self, store, provider, artifacts, *, clock=time.time, max_attempts=3, lease=180):
        self.store, self.provider, self.artifacts = store, provider, artifacts
        self.clock, self.max_attempts, self.lease = clock, max_attempts, lease

    def submit(self, who, body, idem):
        obj(body, ("prompt",), ("width", "height", "seed"))
        prompt = text(body["prompt"], 850)
        w, h = integer(body.get("width", 512), 512, 1024), integer(body.get("height", 512), 512, 1024)
        if w not in {512, 768, 1024} or h not in {512, 768, 1024}:
            raise ApiError(400, "unsupported_dimensions")
        seed = integer(body.get("seed", 42), 0, 858993459)
        job_id = digest(identifier(idem))[:32]
        key = f"job:{who}:{job_id}"
        req = {"prompt": prompt, "width": w, "height": h, "seed": seed}
        fingerprint = digest(canonical(req))
        old = self.store.get(key)
        if not old:
            try:
                old = self.store.put(key, {"job_id": job_id, "owner": who, "fingerprint": fingerprint,
                    "request": req, "state": "pending", "attempts": 0, "due": int(self.clock())}, None)
            except Conflict:
                old = self.store.get(key)
        if old is None or old.data["fingerprint"] != fingerprint:
            raise ApiError(409, "idempotency_conflict")
        return self.public(old.data)

    @staticmethod
    def public(data):
        return {k: data[k] for k in ("job_id","state","attempts","error") if k in data}

    def status(self, who, job_id):
        record = self.store.get(f"job:{who}:{identifier(job_id)}")
        if not record:
            raise ApiError(404, "job_not_found")
        result = self.public(record.data)
        if record.data["state"] == "succeeded":
            result["artifact"] = f"/v1/images/{job_id}/artifact"
        return result

    def artifact(self, who, job_id):
        record = self.store.get(f"job:{who}:{identifier(job_id)}")
        if not record or record.data["state"] != "succeeded":
            raise ApiError(404, "artifact_not_found")
        return self.artifacts.get(record.data["artifact"])

    def work(self, limit=1):
        count = 0
        for key in self.store.due_jobs(int(self.clock()), limit):
            if self.process(key):
                count += 1
        return count

    def process(self, key):
        old = self.store.get(key)
        now = int(self.clock())
        if old is None or old.data["state"] not in {"pending","running"} or old.data["due"] > now:
            return False
        data = dict(old.data)
        if data["attempts"] >= self.max_attempts:
            data.update(state="failed", error="attempts_exhausted")
            data.pop("request", None)
            try: self.store.put(key, data, old.version)
            except Conflict: return False
            return True
        lease_id = secrets.token_hex(16)
        data.update(state="running", due=now+self.lease, attempts=data["attempts"]+1, lease_id=lease_id)
        try:
            claimed = self.store.put(key, data, old.version)
        except Conflict:
            return False
        try:
            req = data["request"]
            image = validate_png(self.provider.generate(**req), req["width"], req["height"])
            artifact = f"{data['owner']}/{data['job_id']}/{lease_id}.png"
            self.artifacts.put(artifact, image)
            data.update(state="succeeded", artifact=artifact)
            data.pop("request", None)
        except Exception as exc:
            log.warning("image_attempt_failed type=%s", type(exc).__name__)
            permanent = isinstance(exc, ApiError) and exc.status in {400,422}
            if permanent or data["attempts"] >= self.max_attempts:
                data.update(state="failed", error="image_job_failed")
                data.pop("request", None)
            else:
                data.update(state="pending", due=int(self.clock())+min(60,2**data["attempts"]))
        try:
            self.store.put(key, data, claimed.version)
        except Conflict:
            # A different lease recovered; do not publish the old worker's artifact.
            log.warning("image_lease_lost")
        return True
