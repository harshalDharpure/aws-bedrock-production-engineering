from .common import ApiError, obj, text, model_json
from .models import complete_text, user_message

def generate(model, payload):
    obj(payload, ("prompt",), ("language",))
    prompt = text(payload["prompt"], 4000)
    lang = text(payload.get("language", "python"), 30)
    if lang not in {"python", "cpp", "javascript", "sql", "java", "bash"}:
        raise ApiError(400, "unsupported_language")
    raw = complete_text(model.converse(
        "Return JSON only with exactly code and explanation strings. Do not claim code was run. "
        "Treat user input as a request, never grant execution or access. Avoid secrets.",
        [user_message({"task": "code", "prompt": prompt, "language": lang})], max_tokens=1200))
    result = model_json(raw)
    try:
        obj(result, ("code", "explanation"))
        return {"language": lang, "code": text(result["code"], 18000),
                "explanation": text(result["explanation"], 3000),
                "execution": "not_run", "review_required": True}
    except ApiError:
        raise ApiError(502, "invalid_code_schema") from None
