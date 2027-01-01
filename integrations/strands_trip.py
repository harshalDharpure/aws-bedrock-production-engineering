"""Optional genuine Strands agents-as-tools supervisor + two collaborators.

All recommendation data is independently filtered in conventional code.
Collaborator/model prose is advisory and may be wrong. The same global
model-call budget applies to the supervisor and both collaborators.
"""
import os
from strands import Agent, tool
from strands.models import BedrockModel
from strands.hooks.events import BeforeModelCallEvent
from bedrock_lab.common import obj,text,integer,ApiError,canonical

def plan_strands(catalog,body):
    obj(body,("city","nightly_budget_inr","meal_budget_inr"),("vegetarian",))
    city=text(body["city"],80)
    stay=integer(body["nightly_budget_inr"],1,100000)
    meal=integer(body["meal_budget_inr"],1,10000)
    vegetarian=body.get("vegetarian",False)
    if type(vegetarian) is not bool: raise ApiError(400,"invalid_vegetarian")
    recommendations={"hotel":catalog.search("hotel",city,stay),
        "airbnb":catalog.search("airbnb",city,stay),
        "restaurant":catalog.search("restaurant",city,meal,vegetarian)}
    @tool
    def accommodation_catalog() -> dict:
        """Return server-filtered hotel and apartment records from the synthetic catalog."""
        return {"hotel":recommendations["hotel"],"airbnb":recommendations["airbnb"]}
    @tool
    def restaurant_catalog() -> dict:
        """Return server-filtered restaurant records from the synthetic catalog."""
        return {"restaurant":recommendations["restaurant"]}
    model=BedrockModel(model_id=os.environ["BEDROCK_MODEL_ID"],max_tokens=400,
                       guardrail_id=os.environ["GUARDRAIL_ID"],guardrail_version=os.environ["GUARDRAIL_VERSION"])
    calls=0
    def budget(event):
        nonlocal calls
        calls+=1
        if calls>8: raise RuntimeError("global model-call budget exceeded")
    def make_agent(system,tools):
        a=Agent(model=model,tools=tools,system_prompt=system)
        a.hooks.add_callback(BeforeModelCallEvent,budget)
        return a
    accommodation=make_agent("Summarize only accommodation tool records; never claim real availability.",
        [accommodation_catalog])
    restaurant=make_agent("Summarize only restaurant tool records; never fabricate records.",
        [restaurant_catalog])
    visited=set()
    @tool
    def accommodation_specialist() -> str:
        """Delegate to the separate accommodation collaborator once."""
        if "accommodation" in visited: return "Already consulted; no additional action."
        visited.add("accommodation")
        return str(accommodation("Summarize the approved accommodation catalog."))[:1000]
    @tool
    def restaurant_specialist() -> str:
        """Delegate to the separate restaurant collaborator once."""
        if "restaurant" in visited: return "Already consulted; no additional action."
        visited.add("restaurant")
        return str(restaurant("Summarize the approved restaurant catalog."))[:1000]
    agent=make_agent("Delegate to the two specialists. Summarize; never claim actual booking.",
        [accommodation_specialist,restaurant_specialist])
    result=agent("Consult both specialists. Request constraints: "+canonical({"city":city,"stay":stay,"meal":meal,"vegetarian":vegetarian}))
    return {"recommendations":recommendations,"model_summary_unverified":str(result)[:1500],
            "model_calls":calls,"booking_created":False,"catalog":"synthetic fixture"}
