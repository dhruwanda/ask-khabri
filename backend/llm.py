"""All model calls, model choices and generation settings live here."""

from contextlib import contextmanager
from dataclasses import dataclass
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
MAX_TOOL_CALLS = 8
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


def settings_for(purpose):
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


class ModelRun:
    """One budget for the whole request, including calls made inside check_claim."""

    def __init__(self, scope=""):
        self.scope = scope
        self.started = monotonic()
        self.calls = []
        self.tools = []
        self.cache_hits = 0

    def invoke(self, purpose, messages, specs, *, choose=None):
        if len(self.calls) >= MAX_MODEL_CALLS:
            raise TurnLimit("The model-call limit for this request was reached.")
        settings = settings_for(purpose)
        event = {"purpose": purpose, "model": settings.model}
        self.calls.append(event)
        started = monotonic()
        try:
            client = _client(settings, getenv("KHABRI_LLM_API_KEY", ""))
            response = client.bind_tools(specs, tool_choice=choose).invoke(messages)
            event["tokens"] = (response.usage_metadata or {}).get("total_tokens")
            event["status"] = "ok"
            return response
        except Exception as exc:
            # Provider exceptions can contain request text or headers. Log only the type.
            event["status"] = type(exc).__name__
            raise ModelUnavailable("The model endpoint could not complete this request. Check its configuration and quota.") from None
        finally:
            event["ms"] = round((monotonic() - started) * 1000)

    def structured(self, purpose, schema, instruction, payload):
        # Include the actual dated passages and model settings in comparison cache keys.
        # A new correction, source, or revised passage causes a fresh assessment.
        body = as_json(payload)
        key = sha256(as_json([self.scope, str(settings_for(purpose)), instruction, schema.__name__, body]).encode()).digest()
        with _CACHE_LOCK:
            cached = _CACHE.get(key)
        if cached is not None:
            self.cache_hits += 1
            return schema.model_validate_json(cached)
        name = schema.__name__
        reply = self.invoke(purpose, [SystemMessage(instruction), HumanMessage(body)],
                            [tool_spec(name, schema.__doc__ or name, schema)], choose=name)
        try:
            if len(reply.tool_calls) != 1 or reply.tool_calls[0]["name"] != name:
                raise ValueError()
            result = schema.model_validate(reply.tool_calls[0]["args"])
        except (ValidationError, ValueError, KeyError, TypeError):
            raise ModelUnavailable("The model returned an incomplete structured answer. Please try again.") from None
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

