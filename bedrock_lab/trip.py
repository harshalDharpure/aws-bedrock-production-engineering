"""Supervisor with bounded native tools. All final recommendations come from catalog."""
import csv
from pathlib import Path
from .common import ApiError, obj, text, integer, model_json, canonical
from .models import user_message, complete_text

class Catalog:
    def __init__(self, path):
        with Path(path).open(newline="", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        self.rows = []
        for r in rows:
            price = int(r["price_inr"])
            if price < 0 or r["kind"] not in {"hotel","restaurant","airbnb"}:
                raise ValueError("invalid catalog")
            self.rows.append({**r, "price_inr": price})
        if len({r["id"] for r in self.rows}) != len(self.rows):
            raise ValueError("duplicate catalog IDs")
    def search(self, kind, city, budget, vegetarian=False):
        matches = [r for r in self.rows if r["kind"] == kind and r["city"].casefold() == city.casefold()
                   and r["price_inr"] <= budget and
                   (kind != "restaurant" or not vegetarian or r["vegetarian"] == "yes")]
        return sorted(matches, key=lambda r: (r["price_inr"],r["id"]))[:5]

def tool_spec(name, description):
    return {"toolSpec": {"name": name, "description": description,
        "inputSchema": {"json": {"type":"object","properties":{},"additionalProperties":False}}}}

def plan(model, catalog, body):
    obj(body, ("city","nightly_budget_inr","meal_budget_inr"), ("vegetarian",))
    city = text(body["city"], 80)
    stay = integer(body["nightly_budget_inr"], 1, 100000)
    meal = integer(body["meal_budget_inr"], 1, 10000)
    veg = body.get("vegetarian", False)
    if type(veg) is not bool:
        raise ApiError(400, "invalid_vegetarian")
    tools = {f"search_{kind}": (lambda kind=kind: catalog.search(kind,city,
                  meal if kind=="restaurant" else stay,veg)) for kind in ["hotel","airbnb","restaurant"]}
    specs = [tool_spec(name, "Find synthetic catalog records with the server-validated constraints.")
             for name in tools]
    messages = [user_message({"task":"trip","city":city,"nightly_budget_inr":stay,
                              "meal_budget_inr":meal,"vegetarian":veg})]
    seen, results = set(), {}
    summary = None
    for _ in range(4):
        r = model.converse("Supervisor: call catalog specialists. Tool arguments are empty because the server "
            'already validated constraints. Return JSON {"summary":"short explanation"} only. '
            "Never claim a booking or invent records.", messages, specs, max_tokens=500)
        if r["stopReason"] != "tool_use":
            out = model_json(complete_text(r))
            try:
                obj(out, ("summary",)); summary = text(out["summary"], 1500)
            except ApiError:
                raise ApiError(502,"invalid_trip_schema") from None
            break
        try:
            message = r["output"]["message"]
            uses = [b["toolUse"] for b in message["content"] if "toolUse" in b]
        except (TypeError, KeyError):
            raise ApiError(502, "invalid_tool_request") from None
        if not 1 <= len(uses) <= 3:
            raise ApiError(502,"tool_budget_exceeded")
        messages.append(message)
        responses = []
        for tool in uses:
            name, tid = tool.get("name"), tool.get("toolUseId")
            if not isinstance(name,str) or not isinstance(tid,str) or tid in seen or name not in tools or tool.get("input") != {} or name in results:
                raise ApiError(502,"invalid_or_repeated_tool")
            seen.add(tid)
            results[name] = tools[name]()
            responses.append({"toolResult":{"toolUseId":tid,"content":[{"json":{"records":results[name]}}]}})
        messages.append({"role":"user","content":responses})
    if summary is None:
        raise ApiError(502,"agent_budget_exhausted")
    # Required specialists are completed deterministically if the model chose poorly.
    for name, callback in tools.items():
        if name not in results:
            results[name] = callback()
    return {"city":city,"recommendations":{k.removeprefix("search_"):v for k,v in results.items()},
            "model_summary_unverified":summary,"catalog":"synthetic fixture; not real-time availability",
            "booking_created":False}
