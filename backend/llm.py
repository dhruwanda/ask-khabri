"""All model calls, model choices and generation settings live here."""

from contextlib import contextmanager
from copy import deepcopy
from dataclasses import dataclass, replace
from functools import lru_cache
from hashlib import sha256
import json
import logging
from os import getenv
import re
from threading import Lock
from time import monotonic

from cachetools import TTLCache
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.utils.function_calling import convert_to_openai_tool
from pydantic import ValidationError

logger = logging.getLogger("uvicorn.error.khabri.agent")

# Each purpose can use a different model alias on the same gateway.
# Values here are defaults. The gateway may require temperature to be omitted.
PURPOSES = {
    "chat": {"max_tokens": 850, "temperature": 0.0, "timeout": 20},
    "keyword_extraction": {"max_tokens": 500, "temperature": 0.0, "timeout": 15},
    "reasoning": {"max_tokens": 1400, "temperature": 0.0, "timeout": 30},
}
# OpenAI's GPT-5 and later think before answering. The thinking counts towards the token limit, so
# these limits are far above the visible answer. Any value can still be set in the backend settings.
OPENAI_PURPOSES = {
    "chat": {"max_tokens": 8000, "timeout": 45, "reasoning_effort": "low"},
    "keyword_extraction": {"max_tokens": 4000, "timeout": 30, "reasoning_effort": "low"},
    "reasoning": {"max_tokens": 16000, "timeout": 90, "reasoning_effort": "medium"},
}
MAX_MODEL_CALLS = 4
# A claim missing from the archive can add a web search and one more comparison.
MAX_MODEL_CALLS_WITH_WEB = 6
# OpenAI runs this search itself. Only its own models offer it.
WEB_SEARCH = {"type": "web_search", "search_context_size": "low",
              "user_location": {"type": "approximate", "country": "IN"}}
MAX_TOOL_CALLS = 8
# An unusable structured answer is asked for once more, unless the request is already this old.
RETRY_WITHIN_SECONDS = 100
_CACHE = TTLCache(maxsize=128, ttl=900)
_CACHE_LOCK = Lock()


class ModelUnavailable(RuntimeError):
    pass


class TurnLimit(RuntimeError):
    pass


@dataclass(frozen=True)
class ModelSettings:
    base_url: str
    model: str
    temperature: float | None
    max_tokens: int
    timeout: float
    reasoning_effort: str | None


def openai_reasoning(model):
    """GPT-5 and later by OpenAI's own names. Groq's openai/gpt-oss models are not among them."""
    return re.match(r"gpt-([5-9]|\d\d)(?!.*chat)", model.lower()) is not None


def search_size(purpose):
    """Reports, and passages from each, that the model for this job can take. Groq's base limit is 8,000 tokens a minute."""
    return (7, 3) if openai_reasoning(settings_for(purpose).model) else (4, 2)


def web_search_available():
    """Groq's models do not have OpenAI's tool, so claim checks there use the archive alone."""
    return openai_reasoning(settings_for("keyword_extraction").model)


def images_available():
    """OpenAI's GPT-5 and later read pictures. Groq's GPT-OSS models take text only."""
    return openai_reasoning(settings_for("keyword_extraction").model)


def model_call_limit():
    return MAX_MODEL_CALLS_WITH_WEB if web_search_available() else MAX_MODEL_CALLS


def settings_for(purpose):
    if purpose == "web_search":
        # The keyword model does this job too, with more room to read pages.
        keywords = settings_for("keyword_extraction")
        return replace(keywords, max_tokens=max(keywords.max_tokens, 6000), timeout=max(keywords.timeout, 60))
    prefix = "KHABRI_" + purpose.upper() + "_"
    # Existing deployments may still use the original names for these two jobs.
    old_prefix = {"keyword_extraction": "KHABRI_EXTRACT_", "reasoning": "KHABRI_VERIFY_"}.get(purpose)

    def setting(name, default=None):
        value = getenv(prefix + name)
        if value is None and old_prefix:
            return getenv(old_prefix + name, default)
        return default if value is None else value

    url = getenv("KHABRI_LLM_BASE_URL", "").rstrip("/")
    model = setting("MODEL") or getenv("KHABRI_MODEL", "")
    if not url or not model:
        raise ModelUnavailable("Chat and claim checking need a model endpoint and model name in the backend settings.")
    defaults = PURPOSES[purpose] | (OPENAI_PURPOSES[purpose] if openai_reasoning(model) else {})
    try:
        raw = setting("TEMPERATURE", str(defaults["temperature"]))
        temperature = None if raw.lower() in ("", "omit") else float(raw)
        tokens = int(setting("MAX_TOKENS", str(defaults["max_tokens"])))
        timeout = float(setting("TIMEOUT", str(defaults["timeout"])))
        if tokens < 1 or not 0 < timeout <= 120 or (temperature is not None and not 0 <= temperature <= 2):
            raise ValueError()
    except ValueError:
        raise ModelUnavailable("Check the model parameters in the backend settings.") from None
    return ModelSettings(url, model, temperature, tokens, timeout, setting("REASONING_EFFORT") or defaults.get("reasoning_effort"))


@lru_cache(maxsize=6)
def _client(settings, key):
    # Groq and OmniRoute can receive LangChain tool calls in this API format.
    from langchain_openai import ChatOpenAI

    options = {"reasoning_effort": settings.reasoning_effort} if settings.reasoning_effort else {}
    if openai_reasoning(settings.model):
        # GPT-6 models call tools only through the Responses API and reject a temperature while reasoning.
        # Nothing is stored at OpenAI, so each turn's encrypted reasoning travels back with its tool results.
        return ChatOpenAI(
            base_url=settings.base_url, api_key=key or "local", model=settings.model,
            max_tokens=settings.max_tokens, timeout=settings.timeout, max_retries=0,
            use_responses_api=True, store=False, include=["reasoning.encrypted_content"], **options,
        )
    return ChatOpenAI(
        base_url=settings.base_url, api_key=key or "local", model=settings.model,
        temperature=settings.temperature, max_tokens=settings.max_tokens, timeout=settings.timeout,
        max_retries=0, use_responses_api=False, **options,
    )


def tool_spec(name, description, schema):
    spec = convert_to_openai_tool(schema)
    spec["function"].update(name=name, description=description)
    return spec


def as_json(value):
    return json.dumps(value, default=str, ensure_ascii=False, separators=(",", ":"))


def _pages_read(reply):
    """Pages OpenAI reports having consulted. The model's own list of links is not proof that it read them."""
    actions = [item.get("action") or {} for item in reply.content
               if isinstance(item, dict) and item.get("type") == "web_search_call"]
    pages = [source.get("url") for action in actions for source in action.get("sources") or []]
    pages += [action.get("url") for action in actions]
    return list(dict.fromkeys(page for page in pages if page))


def _shorten(text, limit):
    """Cut at the end of a sentence, or else at a word."""
    kept = text[:limit]
    end = max(kept.rfind(mark) for mark in (". ", "? ", "! "))
    return kept[:end + 1] if end > 0 else kept[:limit - 1].rsplit(" ", 1)[0] + "…"


def _validated(schema, args):
    """The model may write a little too much or add a field. Trim that instead of losing the whole answer."""
    args = deepcopy(args)
    for _ in range(3):
        try:
            return schema.model_validate(args)
        except ValidationError as exc:
            for error in reversed(exc.errors(include_input=False)):
                *path, last = error["loc"] or (None,)
                parent = args
                for step in path:
                    parent = parent[step]
                # A shortened claim could mean something else, so a long "text" is asked for again.
                if error["type"] == "string_too_long" and last != "text":
                    parent[last] = _shorten(parent[last], error["ctx"]["max_length"])
                elif error["type"] == "too_long":
                    parent[last] = parent[last][:error["ctx"]["max_length"]]
                elif error["type"] == "extra_forbidden":
                    del parent[last]
                else:
                    raise
    return schema.model_validate(args)


def _problem(exc, reply):
    """What was wrong with an answer, without repeating any of its text."""
    if isinstance(exc, ValidationError):
        return "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['type']}" for e in exc.errors(include_input=False)[:3])
    details = reply.response_metadata.get("incomplete_details") or {}
    return f"{len(reply.tool_calls)} usable calls instead of 1" + (f", {details['reason']}" if details.get("reason") else "")


class ModelRun:
    """One budget for the whole request, including calls made inside check_claim."""

    def __init__(self, scope=""):
        self.scope = scope
        self.started = monotonic()
        self.calls = []
        self.tools = []
        self.cache_hits = 0

    def invoke(self, purpose, messages, specs, *, choose=None, **options):
        if len(self.calls) >= model_call_limit():
            raise TurnLimit("The model-call limit for this request was reached.")
        settings = settings_for(purpose)
        event = {"purpose": purpose, "model": settings.model}
        self.calls.append(event)
        started = monotonic()
        try:
            client = _client(settings, getenv("KHABRI_LLM_API_KEY", ""))
            response = client.bind_tools(specs, tool_choice=choose, **options).invoke(messages)
            event["tokens"] = (response.usage_metadata or {}).get("total_tokens")
            event["status"] = "ok"
            return response
        except Exception as exc:
            # Provider exceptions can contain request text or headers. Log only the type.
            event["status"] = type(exc).__name__
            raise ModelUnavailable("The model endpoint could not complete this request. Check its configuration and quota.") from None
        finally:
            event["ms"] = round((monotonic() - started) * 1000)

    def structured(self, purpose, schema, instruction, payload, *, web=False, image=None):
        """One validated answer. An image is a data URL shown beside the payload. With web, the model may search first, and pages_read lists what it consulted."""
        # Include the actual dated passages and model settings in comparison cache keys.
        # A new correction, source, or revised passage causes a fresh assessment.
        body = as_json(payload)
        key = sha256(as_json([self.scope, str(settings_for(purpose)), instruction, schema.__name__, body, image]).encode()).digest()
        with _CACHE_LOCK:
            cached = _CACHE.get(key)
        if cached is not None:
            self.cache_hits += 1
            return schema.model_validate_json(cached)
        name = schema.__name__
        specs = [tool_spec(name, schema.__doc__ or name, schema)]
        # Forcing the answer tool would skip the search, so with web the instruction asks for it instead.
        options = ({"choose": "auto", "max_tool_calls": 3, "include": ["web_search_call.action.sources"]}
                   if web else {"choose": name})
        content = body if image is None else [
            {"type": "text", "text": body}, {"type": "image_url", "image_url": {"url": image, "detail": "high"}}]
        note = ""
        while True:
            reply = self.invoke(purpose, [SystemMessage(instruction + note), HumanMessage(content)],
                                [WEB_SEARCH, *specs] if web else specs, **options)
            try:
                if len(reply.tool_calls) != 1 or reply.tool_calls[0]["name"] != name:
                    raise ValueError()
                args = reply.tool_calls[0]["args"]
                result = _validated(schema, args | {"pages_read": _pages_read(reply)} if web else args)
                break
            except (ValidationError, ValueError, LookupError, TypeError) as exc:
                problem = _problem(exc, reply)
                self.calls[-1]["status"] = "unusable answer"
                logger.warning("Unusable %s answer (%s)", name, problem)
            if note or web or len(self.calls) >= model_call_limit() or monotonic() - self.started > RETRY_WITHIN_SECONDS:
                raise ModelUnavailable("The model returned an incomplete structured answer. Please try again.")
            note = f"\n\nYour last answer could not be used ({problem}). Call {name} exactly once, within its limits."
        with _CACHE_LOCK:
            _CACHE[key] = result.model_dump_json()
        return result

    @contextmanager
    def tool(self, name):
        if len(self.tools) >= MAX_TOOL_CALLS:
            raise TurnLimit("The tool-call limit for this request was reached.")
        event = {"name": name, "status": "ok"}
        self.tools.append(event)
        started = monotonic()
        try:
            yield event
        except Exception:
            event["status"] = "error"
            raise
        finally:
            event["ms"] = round((monotonic() - started) * 1000)

    def finish(self):
        trace = {"model_calls": len(self.calls), "models": self.calls, "tools": self.tools,
                 "cache_hits": self.cache_hits, "latency_ms": round((monotonic() - self.started) * 1000)}
        logger.info("news_agent %s", as_json(trace))
        return trace

