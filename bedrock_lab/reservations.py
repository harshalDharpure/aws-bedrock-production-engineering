"""Synthetic per-booking inventory and explicit confirmation.

Each demo booking has its own allocated room and availability window.
A single CAS commits the change and receipt. No model-facing commit tool.
"""
from datetime import date, timedelta
import secrets
import time
from .common import ApiError, digest, identifier, obj, text, integer
from .store import Conflict

def parse_date(value):
    try:
        value = text(value,10)
        day = date.fromisoformat(value)
        if day.isoformat() != value: raise ValueError()
        return day
    except (ValueError,ApiError):
        raise ApiError(400,"invalid_date") from None

class Reservations:
    def __init__(self, store, clock=time.time):
        self.store,self.clock=store,clock
    def key(self, who, rid):
        return f"reservation:{who}:{identifier(rid)}"
    def seed(self, who, rid, check_in, check_out, available_until, nightly_inr):
        a,b,c=map(parse_date,(check_in,check_out,available_until))
        if not a < b <= c: raise ApiError(400,"invalid_inventory")
        try:
            self.store.put(self.key(who,rid),{"reservation_id":rid,"check_in":a.isoformat(),
                "check_out":b.isoformat(),"available_until":c.isoformat(),
                "nightly_inr":integer(nightly_inr,1,100000),"pending":None,
                "receipts":{}, "kind":"synthetic allocated inventory"},None)
        except Conflict:
            raise ApiError(409,"reservation_already_exists") from None
    def _read(self, who, rid):
        record=self.store.get(self.key(who,rid))
        if not record: raise ApiError(404,"reservation_not_found")
        return record
    def get(self, who, rid):
        r=self._read(who,rid)
        return {k:v for k,v in r.data.items() if k not in {"pending","receipts"}}
    def propose(self, who, rid, body):
        obj(body,("new_check_out",))
        new=parse_date(body["new_check_out"])
        r=self._read(who,rid)
        d=dict(r.data)
        old=parse_date(d["check_out"])
        if not old < new <= parse_date(d["available_until"]) or (new-old).days>14:
            raise ApiError(409,"extension_unavailable")
        key=secrets.token_urlsafe(24)
        quote={"new_check_out":new.isoformat(),"old_check_out":old.isoformat(),
               "additional_nights":(new-old).days,"additional_inr":(new-old).days*d["nightly_inr"],
               "expires_at":int(self.clock())+300}
        d["pending"]={**quote,"token_hash":digest(key)}
        try: self.store.put(self.key(who,rid),d,r.version)
        except Conflict: raise ApiError(409,"reservation_changed") from None
        return {**quote,"confirmation_token":key,"reservation_id":rid,"committed":False}
    def confirm(self, who, rid, body):
        obj(body,("confirmation_token","confirm"))
        if body["confirm"] is not True: raise ApiError(400,"explicit_confirmation_required")
        token_hash=digest(text(body["confirmation_token"],128))
        for _ in range(6):
            r=self._read(who,rid)
            d=dict(r.data)
            prior=d["receipts"].get(token_hash)
            if prior: return prior
            p=d["pending"]
            if not p or p["token_hash"]!=token_hash or p["expires_at"] < int(self.clock()):
                raise ApiError(409,"confirmation_invalid_or_expired")
            if p["old_check_out"]!=d["check_out"] or parse_date(p["new_check_out"])>parse_date(d["available_until"]):
                raise ApiError(409,"reservation_changed")
            if len(d["receipts"])>=100:
                raise ApiError(409,"receipt_capacity_reached")
            receipt={"reservation_id":rid,"new_check_out":p["new_check_out"],
                     "additional_inr":p["additional_inr"],"committed":True,
                     "receipt_id":token_hash[:24]}
            d.update(check_out=p["new_check_out"],pending=None,
                     receipts={**d["receipts"],token_hash:receipt})
            try:
                self.store.put(self.key(who,rid),d,r.version)
                return receipt
            except Conflict: continue
        raise ApiError(409,"concurrent_update")
