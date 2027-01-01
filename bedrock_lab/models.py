"""Live Bedrock runtime adapter and deterministic offline model."""
from __future__ import annotations
import json
import contextvars
import logging
import time
from .common import ApiError, canonical
log = logging.getLogger(__name__)
deadline = contextvars.ContextVar("request_deadline",default=None)

class BedrockModel:
    def __init__(self, client, model_id, guardrail_id=None, guardrail_version=None):
        self.client, self.model_id = client, model_id
        self.guardrail_id, self.guardrail_version = guardrail_id, guardrail_version

    def converse(self, system, messages, tools=None, max_tokens=700):
        limit = deadline.get()
        if limit is not None and time.monotonic() + 8 > limit:
            raise ApiError(504, "request_deadline")
        args = {"modelId": self.model_id, "system": [{"text": system}],
                "messages": messages, "inferenceConfig": {"maxTokens": max_tokens, "temperature": 0.2}}
        if tools:
            args["toolConfig"] = {"tools": tools}
        if self.guardrail_id:
            args["guardrailConfig"] = {"guardrailIdentifier": self.guardrail_id,
                                       "guardrailVersion": self.guardrail_version}
        start = time.monotonic()
        try:
            out = self.client.converse(**args)
        except Exception as exc:
            code = getattr(exc, "response", {}).get("Error", {}).get("Code", "")
            log.warning("model_failure category=%s", code or type(exc).__name__)
            if code in {"ThrottlingException", "ServiceQuotaExceededException"}:
                raise ApiError(429, "provider_capacity") from None
            raise ApiError(503, "model_unavailable") from None
        log.info("model_call model=%s ms=%d input=%s output=%s stop=%s",
                 self.model_id, int((time.monotonic()-start)*1000),
                 out.get("usage", {}).get("inputTokens"), out.get("usage", {}).get("outputTokens"),
                 out.get("stopReason"))
        return out

def user_message(content):
    return {"role": "user", "content": [{"text": canonical(content)}]}

def complete_text(result):
    reason = result.get("stopReason")
    if reason in {"guardrail_intervened", "content_filtered"}:
        raise ApiError(422, "policy_intervention")
    if reason not in {"end_turn", "stop_sequence"}:
        raise ApiError(502, "incomplete_model_output")
    try:
        text = "".join(b["text"] for b in result["output"]["message"]["content"] if "text" in b)
    except (TypeError, KeyError):
        raise ApiError(502, "invalid_model_output") from None
    if not text.strip() or len(text) > 30_000:
        raise ApiError(502, "invalid_model_output")
    return text

def reply(payload):
    return {"stopReason": "end_turn", "output": {"message": {"role": "assistant",
        "content": [{"text": payload if isinstance(payload, str) else canonical(payload)}]}},
        "usage": {"inputTokens": 0, "outputTokens": 0}}

class DemoModel:
    """Predictable fixtures, explicitly not an LLM."""
    def converse(self, system, messages, tools=None, max_tokens=700):
        first = json.loads(messages[0]["content"][0]["text"])
        task = first.get("task")
        if task == "code":
            if first["language"]=="python" and "binary search" in first["prompt"].casefold():
                code = "def binary_search(a, x):\n    lo, hi = 0, len(a)\n    while lo < hi:\n        mid = (lo + hi) // 2\n        if a[mid] < x: lo = mid + 1\n        else: hi = mid\n    return lo if lo < len(a) and a[lo] == x else -1"
                return reply({"code": code, "explanation": "Offline deterministic binary-search example."})
            return reply({"code": "# Offline fixture: configure Bedrock for arbitrary code generation.",
                          "explanation": "Demo mode does not synthesize code."})
        if task == "meeting":
            lines = first["lines"]
            decisions = [{"text": row["text"], "line": row["line"]} for row in lines
                         if "decided" in row["text"].casefold()]
            actions = [{"task": row["text"], "owner": None, "deadline": None, "line": row["line"]}
                       for row in lines if "action:" in row["text"].casefold()]
            return reply({"decisions": decisions[:12], "actions": actions[:12]})
        if task == "trip":
            if len(messages) == 1:
                return {"stopReason": "tool_use", "output": {"message": {"role": "assistant", "content":
                    [{"toolUse": {"toolUseId": f"demo{n}", "name": tool["toolSpec"]["name"], "input": {}}}
                     for n, tool in enumerate(tools or [])]}}}
            return reply({"summary": "Offline catalog matches are listed below."})
        if task == "search":
            sources = first["sources"]
            return reply({"answer": ("Offline evidence: " + sources[0]["snippet"]) if sources else "No evidence.",
                          "citations": [sources[0]["id"]] if sources else []})
        raise ApiError(502, "unknown_demo_task")
