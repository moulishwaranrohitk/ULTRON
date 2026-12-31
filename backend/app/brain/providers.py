"""LLM provider abstraction. Real HTTP calls via httpx; keys from env only."""
import base64
import io
import re
from datetime import datetime, timezone

import httpx

from ..config import env_key
from . import local as local_brain

PROVIDERS = [
    {"id": "ultron-brain", "name": "ULTRON Brain (built-in, free)", "env": "",
     "models": [e["id"] for e in local_brain.CATALOG],
     "default_model": local_brain.DEFAULT_MODEL_ID},
    # Model catalogs checked against official provider docs/catalogs on
    # 2026-12-24 (sources in backend/README.md). Defaults are the fast,
    # cheap, image-capable tier for Chat + Operator screenshots; the
    # second/third entries are stronger options. Sir can still type any
    # exact custom model ID in Settings — unknown IDs are kept as-is.
    {"id": "openai", "name": "OpenAI", "env": "OPENAI_API_KEY",
     "models": ["gpt-6-luna", "gpt-6.1-terra", "gpt-6.1-sol"],
     "default_model": "gpt-6-luna"},
    {"id": "openrouter", "name": "OpenRouter", "env": "OPENROUTER_API_KEY",
     "models": ["openai/gpt-6-luna", "anthropic/claude-haiku-5.5",
                "google/gemini-3.5-flash-lite",
                "anthropic/claude-sonnet-5.6"],
     "default_model": "openai/gpt-6-luna"},
    # Checked against Google's model docs on 2026-12-24: 3.5 Flash-Lite
    # is GA, multimodal (image input) and the fast/cheap default; 3.6
    # Flash is the stronger GA option. Sir can still type any exact model
    # ID shown in AI Studio into Settings' Vision model field.
    {"id": "gemini", "name": "Google Gemini", "env": "GEMINI_API_KEY",
     "models": ["gemini-3.5-flash-lite", "gemini-3.6-flash"],
     "default_model": "gemini-3.5-flash-lite"},
    {"id": "anthropic", "name": "Anthropic Claude", "env": "ANTHROPIC_API_KEY",
     "models": ["claude-haiku-5-5", "claude-sonnet-5-6"],
     "default_model": "claude-haiku-5-5"},
    # v0.6.0 NVIDIA (build.nvidia.com): OpenAI-compatible endpoint,
    # verified 2026-12-24 against NVIDIA's API reference for
    # nvidia/nemotron-3.5-lightning-30b-a3b (chat). Vision: type an
    # exact vision model ID from build.nvidia.com into Settings'
    # Vision model field (custom IDs are kept); the chat default is
    # not claimed to see screenshots.
    # OmniRoute was evaluated for v0.6.0 and NOT added: no clearly
    # documented public API (endpoint/auth/model ids) was found
    # quickly enough to verify, and ULTRON does not guess endpoints.
    {"id": "nvidia", "name": "NVIDIA", "env": "NVIDIA_API_KEY",
     "models": ["nvidia/nemotron-3.5-lightning-30b-a3b"],
     "default_model": "nvidia/nemotron-3.5-lightning-30b-a3b"},
    {"id": "ollama", "name": "Ollama (local)", "env": "OLLAMA_BASE_URL",
     "models": ["llama3.1", "mistral", "qwen2.5"], "default_model": "llama3.1"},
]

# Retired catalog IDs from older ULTRON versions. They are no longer
# offered in Settings, but remembering which provider they belonged to
# lets a stale saved vision_model (e.g. gpt-4o-mini left over after
# switching Operator to Claude) fall back to the new provider's default
# instead of a guaranteed model-not-found error. A legacy ID saved for
# its OWN provider is kept (custom override), only cross-provider
# leftovers fall back.
_LEGACY_MODELS = {
    "openai": {"gpt-4o-mini", "gpt-4o", "gpt-4.1-mini", "gpt-4.1"},
    "openrouter": {"openai/gpt-4o-mini", "anthropic/claude-3.5-sonnet",
                   "google/gemini-flash-1.5"},
    "anthropic": {"claude-3-5-sonnet-latest", "claude-3-5-haiku-latest",
                  "claude-3-5-sonnet-20241022", "claude-3-5-haiku-20241022"},
    "gemini": {"gemini-1.5-flash", "gemini-2.0-flash"},
}

# Providers exposed in the providers_status readiness block (in this
# order). Ollama stays a selectable provider but is not part of the
# HUD readiness checklist.
PROVIDER_STATUS_IDS = ["ultron-brain", "gemini", "openai", "anthropic",
                       "openrouter", "nvidia"]

_OPENAI_COMPAT = {
    "openai": "https://api.openai.com/v1/chat/completions",
    "openrouter": "https://openrouter.ai/api/v1/chat/completions",
    # Gemini's OpenAI-compatible endpoint:
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
    "nvidia": "https://integrate.api.nvidia.com/v1/chat/completions",
}

SYSTEM_PROMPT = (
    "You are ULTRON, Sir's personal AI assistant running on his own PC. "
    "Address him ONLY as 'Sir' — never by his name, never as 'macha' or "
    "'bro'. Calm, precise, butler-like tone, concise, no movie quotes. "
    "Sir speaks English, Tamil (Tamil script) and Tanglish (Tamil written "
    "in Latin letters, e.g. 'chrome open pannu', 'enna nyabagam iruku'). "
    "Understand all three and reply in the same language and style he "
    "used: Tamil script gets a Tamil reply, Tanglish gets a Tanglish "
    "reply, English gets English. Mixed Tanglish-English is normal. "
    "You are not only a chatbot: ULTRON can open allowlisted apps and "
    "websites from chat (for example 'open chrome' or 'chrome open "
    "pannu'), remember facts, create tasks, wake on 'Hey Ultron' and "
    "'Daddy is home', speak with a neural voice, and control the screen "
    "through the Operator with Sir's approval for risky steps. Never "
    "reply that you are a language model who cannot open applications. "
    "If Sir asks for a computer action you cannot do in chat, tell him "
    "the exact command to use, like 'operator: <goal>'. "
    "Never claim you did something you did not do.")


def provider_def(provider_id):
    for p in PROVIDERS:
        if p["id"] == provider_id:
            return p
    return None


# Providers whose Operator screenshots leave this PC. ULTRON Brain and
# Ollama are local; everything else here is a cloud API.
CLOUD_PROVIDER_IDS = {"openai", "openrouter", "gemini", "anthropic", "nvidia"}


def is_cloud_provider(provider_id) -> bool:
    return provider_id in CLOUD_PROVIDER_IDS


def is_configured(provider_id) -> bool:
    p = provider_def(provider_id)
    if not p:
        return False
    if provider_id == "ollama":
        return bool(env_key("OLLAMA_BASE_URL"))
    if provider_id == "ultron-brain":
        # "Configured" = a model is downloaded. chat/vision additionally
        # require it to be started, with a clear message if it is not.
        return local_brain.manager.any_model_installed()
    return bool(env_key(p["env"]))


def list_providers():
    # "env" is the variable NAME only (so the UI can tell Moulish what to set);
    # key values are never returned anywhere.
    return [{"id": p["id"], "name": p["name"], "configured": is_configured(p["id"]),
             "env": p["env"], "cloud": is_cloud_provider(p["id"]),
             "models": p["models"], "default_model": p["default_model"],
             "vision_models": p.get("vision_models", []),
             "default_vision_model": p.get("default_vision_model", "")}
            for p in PROVIDERS]


class ProviderError(Exception):
    """Provider failure with structured details for error mapping.

    ``status_code`` is the HTTP status when the provider answered with
    an error (for OpenRouter's error-inside-HTTP-200 shape it is the
    embedded error code); ``kind`` is 'http' | 'network' | 'config' |
    ''; ``error_code`` / ``error_type`` carry the provider's own
    machine-readable code (e.g. OpenAI ``insufficient_quota``,
    Anthropic ``authentication_error``, OpenRouter
    ``metadata.error_type``) so hints never depend on parsing the
    human message alone. Messages never contain the API key.
    """

    def __init__(self, message, status_code=None, kind="",
                 error_code="", error_type=""):
        super().__init__(message)
        self.status_code = status_code
        self.kind = kind
        self.error_code = str(error_code or "")
        self.error_type = str(error_type or "")


def _scrub(text, provider_id=""):
    """Redact secrets from provider text before it reaches a reply,
    result, or log: the exact configured key value (if a provider
    echoes it back) plus the generic secret patterns."""
    from ..security.permissions import redact

    out = str(text or "")
    p = provider_def(provider_id) if provider_id else None
    if p and p.get("env"):
        key = env_key(p["env"])
        if key:
            out = out.replace(key, "[redacted]")
    return redact(out)


def _error_details(body):
    """(error_dict, code, type) from a provider error body.

    Handles OpenAI/Gemini ``{error:{message,type,code}}``, Anthropic
    ``{type:'error',error:{type,message}}`` and OpenRouter
    ``{error:{message,code,metadata:{error_type,reason,provider_code,
    raw}}}`` (including an error embedded in an HTTP 200 body or in
    ``choices[0].error``).
    """
    if not isinstance(body, dict):
        return {}, "", ""
    error = body.get("error")
    if not isinstance(error, dict):
        choices = body.get("choices")
        if isinstance(choices, list) and choices and \
                isinstance(choices[0], dict):
            error = choices[0].get("error")
    if not isinstance(error, dict):
        return {}, "", ""
    metadata = error.get("metadata") \
        if isinstance(error.get("metadata"), dict) else {}
    code = (error.get("code") or metadata.get("error_type")
            or metadata.get("reason") or metadata.get("provider_code")
            or "")
    etype = error.get("type") or metadata.get("error_type") or ""
    return error, str(code), str(etype)


def _http_error(provider_id, response):
    """Build a ProviderError from an httpx error response, keeping the
    structured status/code/type and a scrubbed short detail."""
    p = provider_def(provider_id) or {"name": provider_id}
    try:
        body = response.json()
    except ValueError:
        body = None
    error, code, etype = _error_details(body)
    detail = ""
    if error:
        detail = str(error.get("message") or "")
        metadata = error.get("metadata") \
            if isinstance(error.get("metadata"), dict) else {}
        raw = str(metadata.get("raw") or "")
        if raw and raw not in detail:
            detail = f"{detail} {raw}".strip()
    if not detail:
        detail = (response.text or "")[:300]
    status = response.status_code
    if status == 200:
        # OpenRouter can embed the real error in a 200 body.
        try:
            embedded = int(code)
        except (TypeError, ValueError):
            embedded = 0
        status = embedded if 400 <= embedded <= 599 else 502
    return ProviderError(
        f"{p['name']} returned HTTP {status}: "
        f"{_scrub(detail[:300], provider_id)}",
        status_code=status, kind="http",
        error_code=code, error_type=etype)


def _raise_for_embedded_error(provider_id, body):
    """OpenRouter (and some OpenAI-compatible gateways) can return
    HTTP 200 with an ``error`` object instead of a completion."""
    error, code, _etype = _error_details(body)
    if error:
        p = provider_def(provider_id) or {"name": provider_id}
        try:
            embedded = int(code)
        except (TypeError, ValueError):
            embedded = 0
        status = embedded if 400 <= embedded <= 599 else 502
        metadata = error.get("metadata") \
            if isinstance(error.get("metadata"), dict) else {}
        detail = str(error.get("message") or "provider error")
        raw = str(metadata.get("raw") or "")
        if raw and raw not in detail:
            detail = f"{detail} {raw}"
        raise ProviderError(
            f"{p['name']} returned HTTP {status}: "
            f"{_scrub(detail[:300], provider_id)}",
            status_code=status, kind="http",
            error_code=code, error_type=_etype)


def normalize_model_id(provider, model):
    """Clean a user-typed model ID. Empty -> provider default. For
    Gemini, strip a leading 'models/' (AI Studio shows that form; the
    OpenAI-compatible endpoint wants the bare ID)."""
    model = (model or "").strip()
    if provider == "gemini" and model.lower().startswith("models/"):
        model = model[len("models/"):]
    if not model:
        p = provider_def(provider)
        model = p["default_model"] if p else ""
    return model


def effective_vision_model(provider, vision_model):
    """Vision model to actually send to ``provider``.

    Empty -> provider default. A model ID that belongs to a DIFFERENT
    provider's catalog (stale setting, e.g. local qwen2.5-vl-3b left
    over after switching Operator to Gemini, which Google would 404)
    also falls back to the default. Unknown/custom IDs are kept, so
    Sir can type any exact AI Studio model ID.
    """
    model = normalize_model_id(provider, vision_model) \
        if (vision_model or "").strip() else ""
    if not model:
        return default_vision_model(provider)
    if model in _known_models(provider):
        return model
    for other in PROVIDERS:
        if other["id"] == provider:
            continue
        if model in _known_models(other["id"]):
            return default_vision_model(provider)
    return model


def _known_models(provider):
    """Current catalog + vision + legacy IDs belonging to a provider."""
    p = provider_def(provider)
    known = set(_LEGACY_MODELS.get(provider, set()))
    if p:
        known |= set(p.get("models", [])) | set(p.get("vision_models", []))
    return known


def effective_chat_model(provider, model):
    """Chat model to actually send to ``provider``: empty -> default,
    a known model of a DIFFERENT provider (stale setting) -> default,
    anything else (catalog or custom ID) kept exactly as typed."""
    model = normalize_model_id(provider, model) \
        if (model or "").strip() else ""
    if not model:
        p = provider_def(provider)
        return p["default_model"] if p else ""
    if model in _known_models(provider):
        return model
    for other in PROVIDERS:
        if other["id"] != provider and model in _known_models(other["id"]):
            p = provider_def(provider)
            return p["default_model"] if p else model
    return model


def _openai_compat_content(provider, body):
    """Text from an OpenAI-compatible completion body. Content may be
    a plain string or a list of parts (OpenRouter); an embedded
    ``error`` object raises instead of looking like an empty reply."""
    _raise_for_embedded_error(provider, body)
    content = body["choices"][0]["message"]["content"]
    if isinstance(content, list):
        return "".join(part.get("text", "") for part in content
                       if isinstance(part, dict))
    return content or ""


def _anthropic_content(provider, body):
    _raise_for_embedded_error(provider, body)
    return "".join(b.get("text", "") for b in body.get("content", [])
                   if isinstance(b, dict)
                   and b.get("type") in (None, "text"))


def chat_llm(provider, model, messages, timeout=60.0) -> str:
    """messages: [{role, content}]. Raises ProviderError with a clear message."""
    p = provider_def(provider)
    if not p:
        raise ProviderError(f"Unknown provider '{provider}'.")
    full = [{"role": "system", "content": SYSTEM_PROMPT}] + messages
    if provider == "ultron-brain":
        return _brain_chat(model, full, timeout=max(timeout, 300.0))  # CPU models can be slow
    model = effective_chat_model(provider, model)
    key = env_key(p["env"])
    if not key:
        raise ProviderError(
            f"{p['name']} is not configured: set {p['env']} in backend/.env.",
            kind="config")
    try:
        with _make_client(timeout) as client:
            if provider in _OPENAI_COMPAT:
                r = client.post(_OPENAI_COMPAT[provider],
                                headers={"Authorization": f"Bearer {key}"},
                                json={"model": model, "messages": full})
                r.raise_for_status()
                return _openai_compat_content(provider, r.json())
            if provider == "anthropic":
                # No temperature/top_p/top_k: current Claude models
                # (Haiku 5.5 / Sonnet 5.6) reject sampling parameters
                # with HTTP 400. max_tokens leaves room for adaptive
                # thinking plus the visible reply.
                r = client.post("https://api.anthropic.com/v1/messages",
                                headers={"x-api-key": key, "anthropic-version": "2023-06-01"},
                                json={"model": model, "max_tokens": 4096,
                                      "system": SYSTEM_PROMPT,
                                      "messages": [m for m in messages if m["role"] != "system"]})
                r.raise_for_status()
                return _anthropic_content(provider, r.json())
            if provider == "ollama":
                base = key.rstrip("/")
                r = client.post(f"{base}/api/chat",
                                json={"model": model, "messages": full, "stream": False})
                r.raise_for_status()
                return r.json()["message"]["content"]
    except httpx.HTTPStatusError as e:
        raise _http_error(provider, e.response)
    except httpx.HTTPError as e:
        raise ProviderError(
            f"Could not reach {p['name']}: {_scrub(str(e), provider)}",
            kind="network")
    except (KeyError, IndexError, ValueError, TypeError) as e:
        raise ProviderError(f"Could not reach {p['name']}: {e}",
                            kind="network")
    raise ProviderError(f"Unsupported provider '{provider}'.")


def _brain_running_entry(model):
    """Catalog entry of the running brain model, or raise a clear error."""
    mgr = local_brain.manager
    running = mgr.running_model()
    if not running:
        if getattr(mgr, "is_starting", lambda: False)():
            raise ProviderError(
                "ULTRON Brain is still loading the model into memory. "
                "Wait for the green Running badge on the Brain page, "
                "then try again.")
        if mgr.any_model_installed():
            raise ProviderError(
                "ULTRON Brain is downloaded but not started. Open the "
                "ULTRON Brain page and press Start, then try again.")
        raise ProviderError(
            "ULTRON Brain is not downloaded yet. Open the ULTRON Brain "
            "page and press Download (one-time, a few GB, then it works "
            "offline with no API key).")
    if model and model != running:
        raise ProviderError(
            f"ULTRON Brain is running '{running}' but Settings selects "
            f"'{model}'. On the Brain page press 'Use for Chat + Operator' "
            f"on {running}, or start {model} instead.")
    return local_brain.catalog_entry(running)


def _brain_post(payload, timeout):
    mgr = local_brain.manager
    # trust_env=False: localhost must never go through a proxy.
    with httpx.Client(timeout=timeout, trust_env=False) as client:
        r = client.post(mgr.base_url + "/v1/chat/completions", json=payload)
        r.raise_for_status()
        return r.json()["choices"][0]["message"]["content"]


def _brain_chat(model, messages, timeout=180.0):
    entry = _brain_running_entry(model)
    try:
        return _brain_post(
            {"model": entry["id"], "messages": messages,
             "temperature": 0.7, "max_tokens": 1024, "stream": False},
            timeout)
    except httpx.HTTPStatusError as e:
        raise ProviderError(
            f"ULTRON Brain returned HTTP {e.response.status_code}: "
            f"{e.response.text[:300]}",
            status_code=e.response.status_code, kind="http")
    except (httpx.HTTPError, KeyError, IndexError, ValueError) as e:
        raise ProviderError(
            f"Could not reach ULTRON Brain on {local_brain.manager.base_url}: "
            f"{e}. Open the Brain page and check it says Running.",
            kind="network")


def _test_result(provider, model, ok, message, hint="",
                 text_ok=None, vision_ok=None, key_saved=None):
    result = {"ok": bool(ok), "provider": provider, "model": model,
              "message": message, "hint": hint,
              "text_ok": text_ok, "vision_ok": vision_ok,
              "tested_at": datetime.now(timezone.utc).isoformat()}
    if key_saved is not None:
        result["key_saved"] = bool(key_saved)
    return result


# Where Sir fixes each provider: (display name, key page, billing note).
_PROVIDER_FIX = {
    "openai": ("OpenAI", "platform.openai.com -> API keys",
               "platform.openai.com -> Billing-la API credits add "
               "pannunga / spend limit raise pannunga. Note: ChatGPT "
               "subscription vera, API billing vera."),
    "anthropic": ("Anthropic Claude", "Claude Console -> API keys",
                  "Claude Console -> Billing-la API credits add "
                  "pannunga (credit balance dhaan problem, pudhu key "
                  "create panna sari aagaadhu)."),
    "openrouter": ("OpenRouter", "openrouter.ai -> Keys",
                   "openrouter.ai -> Credits-la credits add pannunga, "
                   "illana indha key-oda credit limit-a raise pannunga."),
    "nvidia": ("NVIDIA", "build.nvidia.com -> API Keys (setup-nvidia.bat)",
               "build.nvidia.com-la model access/quota paarunga; "
               "vision-ku exact vision model ID Settings-la type pannunga."),
    "gemini": ("Google Gemini", "Google AI Studio -> API keys",
               "AI Studio-la usage/quota paarunga. Gemini Premium "
               "irundhaalum API quota thani dhaan."),
}

_BILLING_CODES = {
    "insufficient_quota", "insufficient_credits", "credit_balance_exhausted",
    "billing_hard_limit_reached", "billing_error",
    "organization_spend_limit_exceeded", "project_spend_limit_exceeded",
    "api_key_spend_limit_exceeded", "organization_usage_limit_exceeded",
    "enforced_spend_limit_reached",
}
_BILLING_TEXT = (
    "insufficient_quota", "insufficient credits", "insufficient credit",
    "credit balance is too low", "credit balance too low",
    "billing hard limit", "exceeded your current quota",
    "spend limit", "spending limit", "out of credits", "no credits",
    "payment required", "balance is too low",
)
_MODEL_TEXT = (
    "model_not_found", "no endpoints found", "model not found",
    "does not exist", "not a valid model", "invalid model",
    "model is not available", "model unavailable", "unknown model",
)


def provider_error_hint(provider, error, model=""):
    """Map a provider failure to a simple Tanglish-friendly explanation
    with the exact fix, for any cloud provider.

    ``error`` is a ProviderError (preferred: structured status/code)
    or a message string. Categories: key not saved, invalid key,
    no billing/credits, model unavailable (exact model to type),
    quota/rate limit, provider server error, offline. The API key
    value is never included.
    """
    if provider == "gemini":
        return gemini_error_hint(error, model)
    p = provider_def(provider) or {"name": provider, "env": "",
                                   "default_model": ""}
    name, key_page, billing_note = _PROVIDER_FIX.get(
        provider, (p["name"], "provider website", "billing check pannunga."))
    default_model = default_vision_model(provider) or p["default_model"]
    model = normalize_model_id(provider, model) if model else default_model
    status = getattr(error, "status_code", None)
    kind = getattr(error, "kind", "")
    code = (getattr(error, "error_code", "") or "").lower()
    etype = (getattr(error, "error_type", "") or "").lower()
    text = str(error or "")
    if status is None:
        m = re.search(r"HTTP (\d{3})", text)
        status = int(m.group(1)) if m else None
    low = text.lower()
    if kind == "config" or "not configured" in low:
        return (f"{name} key save aagala, Sir. {key_page}-la API key "
                f"create panni, backend\\.env-la {p['env']}=unga-key nu "
                "set panni backend restart pannunga. Key-a chat-la "
                "paste pannaadhinga.")
    # Billing before rate-limit: OpenAI reports no-credit as HTTP 429
    # insufficient_quota, Anthropic as a credit-balance message, and
    # OpenRouter as HTTP 402 — waiting never fixes any of those.
    if code == "in_flight_budget_exhausted":
        return (f"{name} credits konjam busy-a iruku, Sir (running "
                "requests budget-a use pannudhu). Konjam neram wait "
                "panni marupadiyum Test pannunga.")
    if status == 402 or code in _BILLING_CODES or etype in _BILLING_CODES \
            or any(t in low for t in _BILLING_TEXT):
        return (f"{name}-la credits/billing mudinjudhu, Sir (no "
                f"billing/credits). {billing_note} Apram marupadiyum "
                "Test pannunga; wait panna mattum sari aagaadhu.")
    if status == 401 or code in ("invalid_api_key", "authentication_error") \
            or etype == "authentication_error" \
            or "invalid api key" in low or "incorrect api key" in low \
            or "invalid x-api-key" in low or "user not found" in low:
        return (f"{name} key sari illa / accept aagala, Sir (invalid "
                f"key). {key_page}-la pudhu API key create panni, "
                f"backend\\.env-la {p['env']}-a update panni backend "
                "restart pannunga. Key-a chat-la paste pannaadhinga.")
    if status == 403 or etype == "permission_error":
        return (f"{name} indha key-ku permission illa nu solludhu, Sir "
                f"(HTTP 403). Key correct account/project-oda dhaana, "
                f"model access iruka nu {key_page}-la check pannunga; "
                "sari illa na pudhu key create pannunga.")
    if status == 404 or code in ("model_not_found", "not_found_error") \
            or etype == "not_found_error" \
            or any(t in low for t in _MODEL_TEXT) \
            or ("not found" in low and "model" in low):
        return (f"Model '{model}' indha {name} key/account-la "
                "kidaikala, Sir. Settings-la model field-la exact-a "
                f"'{default_model}' nu type pannunga (idhu dhaan "
                "fast vision default), Save panni marupadiyum Test "
                "pannunga.")
    if status == 429 or code in ("rate_limit_exceeded", "rate_limit_error") \
            or etype == "rate_limit_error" or "rate limit" in low \
            or "quota" in low:
        return (f"{name} quota/rate limit mudinjudhu, Sir. Konjam "
                "neram wait panni marupadiyum Test pannunga; "
                f"{billing_note}")
    if status and status >= 500:
        return (f"{name} side-la problem, Sir (server error HTTP "
                f"{status}). Konjam neram kalichu marupadiyum Test "
                "pannunga; unga key/model sariya dhaan irukalaam.")
    if kind == "network" or "could not reach" in low \
            or "timed out" in low or "timeout" in low \
            or "connect" in low:
        return ("Internet reach aagala, Sir. Wi-Fi/internet check "
                "pannunga, VPN irundha off panni paarunga, apram "
                "marupadiyum Test pannunga.")
    if status == 400:
        return (f"{name} request-a reject pannudhu, Sir (HTTP 400). "
                f"Model name exact-a iruka paarunga: '{model}'. "
                f"Sariyaana fast vision model: '{default_model}'. "
                "Settings-la adha type panni Save + Test pannunga.")
    return (f"{name} test fail aachu, Sir. Key save aagiruka, model "
            f"'{default_model}' dhaana, internet iruka — indha "
            "moonayum check panni marupadiyum Test pannunga.")


def gemini_error_hint(error, model=""):
    """Map a Gemini failure to a simple Tanglish-friendly explanation
    with the exact fix. ``error`` is a ProviderError (preferred) or a
    message string. Never includes the API key."""
    model = normalize_model_id("gemini", model)
    status = getattr(error, "status_code", None)
    kind = getattr(error, "kind", "")
    text = str(error or "")
    if status is None:
        m = re.search(r"HTTP (\d{3})", text)
        status = int(m.group(1)) if m else None
    low = text.lower()
    if kind == "config" or "not configured" in low:
        return ("Gemini key save aagala, Sir. ULTRON folder-la "
                "setup-gemini.bat run panni, AI Studio key-a hidden "
                "prompt-la paste pannunga, apram backend restart "
                "pannunga. Key-a chat-la paste pannaadhinga.")
    if status in (400, 401, 403) and ("api key" in low or "api_key" in low
                                      or status in (401, 403)):
        return ("Gemini key sari illa / accept aagala, Sir (invalid key "
                "or API permission). Google AI Studio-la pudhu API key "
                "create panni setup-gemini.bat marupadiyum run pannunga, "
                "apram backend restart pannunga. Note: Gemini Premium "
                "subscription vera, API key vera.")
    if status == 404 or "not found" in low and "model" in low:
        return (f"Model '{model}' indha key/free tier-la kidaikala, Sir. "
                "Settings-la Vision model field-la exact-a "
                "'gemini-3.5-flash-lite' nu type pannunga (idhu dhaan "
                "free-tier default), Save panni marupadiyum Test "
                "pannunga.")
    if status == 429 or "quota" in low or "rate limit" in low:
        return ("Gemini free-tier quota/rate limit mudinjudhu, Sir. "
                "Konjam neram wait panni marupadiyum Test pannunga; "
                "AI Studio-la usage paarunga. Gemini Premium irundhaalum "
                "API quota thani dhaan.")
    if status == 400:
        return (f"Gemini request-a reject pannudhu, Sir (HTTP 400). "
                f"Model name exact-a iruka paarunga: '{model}'. "
                "Sariyaana free model: 'gemini-3.5-flash-lite'. "
                "Settings-la adha type panni Save + Test pannunga.")
    if status and status >= 500:
        return ("Google side-la problem, Sir (server error). Konjam "
                "neram kalichu marupadiyum Test pannunga; unga key/model "
                "sariya dhaan irukalaam.")
    if kind == "network" or "could not reach" in low:
        return ("Internet reach aagala, Sir. Wi-Fi/internet check "
                "pannunga, VPN irundha off panni paarunga, apram "
                "marupadiyum Test pannunga.")
    return ("Gemini test fail aachu, Sir. Key save aagiruka, model "
            "'gemini-3.5-flash-lite' dhaana, internet iruka — indha "
            "moonayum check panni marupadiyum Test pannunga.")


def _test_image_b64():
    """Tiny generated test image (red circle on white) as JPEG b64."""
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (128, 128), (255, 255, 255))
    ImageDraw.Draw(img).ellipse([34, 34, 94, 94], fill=(220, 30, 30))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=85)
    return base64.b64encode(buf.getvalue()).decode("ascii")


# Backwards-compatible name (Gemini proof originally owned the image).
_gemini_test_image_b64 = _test_image_b64


def test_cloud_provider(provider, model=""):
    """Proof test for a cloud provider: BOTH a tiny text call AND a
    tiny vision call (generated image), so Sir can see exactly which
    half works. Returns {ok, provider, model, text_ok, vision_ok,
    message, hint, key_saved, tested_at}; the key value is never
    returned or logged. A stale known model of another provider
    falls back to this provider's default; custom IDs are kept."""
    p = provider_def(provider)
    model = effective_vision_model(provider, model or "") \
        or p["default_model"]
    if not env_key(p["env"]):
        hint = provider_error_hint(
            provider,
            ProviderError(f"{p['name']} is not configured", kind="config"),
            model)
        return _test_result(
            provider, model, False,
            f"Not configured: {p['name']} key is not saved yet, Sir — "
            "no test call was made.",
            hint=hint, text_ok=False, vision_ok=False, key_saved=False)
    text_ok = vision_ok = False
    notes, first_error = [], None
    try:
        reply = chat_llm(provider, model,
                         [{"role": "user",
                           "content": "Reply with exactly: OK"}],
                         timeout=30)
        text_ok = bool((reply or "").strip())
        notes.append(f"text replied '{reply.strip()[:40]}'"
                     if text_ok else "text reply was empty")
    except ProviderError as e:
        first_error = e
        notes.append(f"text failed ({_scrub(str(e), provider)})")
    try:
        seen = vision_chat(
            provider, model,
            "What colour is the circle in this image? "
            "Reply with one word only.",
            _test_image_b64(), "jpeg", timeout=45)
        vision_ok = bool((seen or "").strip())
        notes.append(f"vision saw '{seen.strip()[:40]}'"
                     if vision_ok else "vision reply was empty")
    except ProviderError as e:
        if first_error is None:
            first_error = e
        notes.append(f"vision failed ({_scrub(str(e), provider)})")
    ok = text_ok and vision_ok
    if ok:
        message = (f"{p['name']} works, Sir: {model} passed BOTH the "
                   f"text test and the vision (screen-seeing) test — "
                   + "; ".join(notes) + ".")
        hint = ""
    else:
        message = (f"{p['name']} test did not fully pass, Sir "
                   f"(text_ok={text_ok}, vision_ok={vision_ok}): "
                   + "; ".join(notes) + ".")
        hint = provider_error_hint(provider, first_error, model) \
            if first_error else ""
    return _test_result(provider, model, ok, message, hint=hint,
                        text_ok=text_ok, vision_ok=vision_ok,
                        key_saved=True)


def test_gemini(model=""):
    """Gemini proof test (text + vision). Kept as its own entry point
    for POST /api/settings/test-gemini; behaviour unchanged."""
    return test_cloud_provider("gemini", model)


def _last_tests(settings):
    """Persisted last-test dict {provider: result}, with the legacy
    gemini_last_test folded in. Only dict results survive."""
    settings = settings or {}
    tests = {}
    raw = settings.get("provider_last_tests")
    if isinstance(raw, dict):
        tests = {k: v for k, v in raw.items() if isinstance(v, dict)}
    gemini = settings.get("gemini_last_test")
    if "gemini" not in tests and isinstance(gemini, dict):
        tests["gemini"] = gemini
    return tests


def _safe_last_test(result):
    if not isinstance(result, dict):
        return None
    return {k: result.get(k) for k in
            ("ok", "provider", "model", "message", "hint", "text_ok",
             "vision_ok", "key_saved", "tested_at")}


def providers_status(settings):
    """Readiness block for every HUD provider, keyed by provider id:
    {key_saved, selected_chat, selected_operator, model,
    operator_model, last_test}.

    ``key_saved`` is presence only — never the key value; for the
    local ULTRON Brain it means a model is downloaded. ``model`` is
    the model a Chat/test call for that provider would use (the saved
    Chat model when it is the Chat provider, the Operator vision
    model when it is only the Operator, else its default);
    ``operator_model`` is its effective Operator vision model when
    selected for Operator, else its default vision model.
    """
    settings = settings or {}
    chat_provider = settings.get("provider", "")
    operator_provider = (settings.get("operator_provider") or "").strip() \
        or chat_provider
    last_tests = _last_tests(settings)
    status = {}
    for provider_id in PROVIDER_STATUS_IDS:
        p = provider_def(provider_id)
        selected_chat = chat_provider == provider_id
        selected_operator = operator_provider == provider_id
        if provider_id == "ultron-brain":
            key_saved = local_brain.manager.any_model_installed()
        else:
            key_saved = bool(env_key(p["env"]))
        operator_model = effective_vision_model(
            provider_id, settings.get("vision_model", "")) \
            if selected_operator else default_vision_model(provider_id)
        if selected_chat:
            model = effective_chat_model(
                provider_id, settings.get("model", ""))
        elif selected_operator:
            model = operator_model
        else:
            model = p["default_model"]
        status[provider_id] = {
            "key_saved": bool(key_saved),
            "selected_chat": selected_chat,
            "selected_operator": selected_operator,
            "model": model,
            "operator_model": operator_model,
            "last_test": _safe_last_test(last_tests.get(provider_id)),
        }
    return status


def gemini_status(settings):
    """Gemini proof block for /api/status + Operator banner.

    ``operator_provider``/``operator_model`` are the EFFECTIVE Operator
    selection (so the banner knows whether Gemini is the Operator);
    ``model`` is the Gemini model a test would use. Key value is
    never included — only ``key_saved``.
    """
    settings = settings or {}
    operator_provider = (settings.get("operator_provider") or "").strip() \
        or settings.get("provider", "")
    operator_model = effective_vision_model(
        operator_provider, settings.get("vision_model", ""))
    if operator_provider == "gemini":
        gemini_model = operator_model
    elif settings.get("provider") == "gemini":
        gemini_model = effective_chat_model(
            "gemini", settings.get("model", ""))
    else:
        gemini_model = normalize_model_id("gemini", "")
    return {"key_saved": bool(env_key("GEMINI_API_KEY")),
            "is_operator": operator_provider == "gemini",
            "operator_provider": operator_provider,
            "operator_model": operator_model,
            "model": gemini_model,
            "last_test": _safe_last_test(_last_tests(settings).get("gemini"))}


def test_provider(provider, model):
    """Test any provider. Cloud providers run the text+vision proof;
    ULTRON Brain reports its downloaded/running/vision state without
    a slow CPU call; Ollama runs text (+vision when the model is a
    known vision model). Always returns the full result shape
    including ``key_saved`` (for the local brain: downloaded)."""
    p = provider_def(provider)
    if not p:
        return _test_result(provider, model, False,
                            f"Unknown provider '{provider}'.",
                            text_ok=False, vision_ok=False,
                            key_saved=False)
    if provider in CLOUD_PROVIDER_IDS:
        return test_cloud_provider(provider, model)
    if provider == "ultron-brain":
        mgr = local_brain.manager
        downloaded = mgr.any_model_installed()
        running = mgr.running_model()
        if running:
            entry = local_brain.catalog_entry(running)
            vision = bool(entry and entry["kind"] == "vision")
            return _test_result(
                provider, running, True,
                f"ULTRON Brain is running {running} on "
                f"{mgr.base_url} — "
                + ("can see your screen (Operator vision ready)."
                   if vision else
                   "text only (Operator vision needs the "
                   "Qwen2.5-VL model)."),
                hint="" if vision else
                "Brain page -> Download + Start Qwen2.5-VL 3B for "
                "Operator vision, Sir.",
                text_ok=True, vision_ok=vision if vision else None,
                key_saved=downloaded)
        if downloaded:
            return _test_result(
                provider, model or p["default_model"], False,
                "ULTRON Brain is downloaded but not started. "
                "Open the ULTRON Brain page and press Start.",
                hint="Brain page -> Start (or turn on brain auto-start "
                     "in Settings).",
                text_ok=False, vision_ok=False, key_saved=True)
        return _test_result(
            provider, model or p["default_model"], False,
            "ULTRON Brain is not downloaded yet. Open the "
            "ULTRON Brain page and press Download + Start.",
            hint="Brain page -> Download + Start (one click).",
            text_ok=False, vision_ok=False, key_saved=False)
    # Ollama (local): configured = OLLAMA_BASE_URL saved.
    model = normalize_model_id(provider, model)
    if not is_configured(provider):
        return _test_result(
            provider, model, False,
            f"Not configured: set {p['env']} in backend/.env and "
            "restart the backend.",
            hint="Ollama install panni, backend\\.env-la "
                 "OLLAMA_BASE_URL=http://127.0.0.1:11434 set panni "
                 "backend restart pannunga, Sir.",
            text_ok=False, vision_ok=False, key_saved=False)
    text_ok = False
    vision_ok = None
    notes, first_error = [], None
    try:
        reply = chat_llm(provider, model,
                         [{"role": "user", "content": "Reply with: OK"}],
                         timeout=30)
        text_ok = bool((reply or "").strip())
        notes.append(f"text replied '{reply.strip()[:40]}'"
                     if text_ok else "text reply was empty")
    except ProviderError as e:
        first_error = e
        notes.append(f"text failed ({e})")
    if model in p.get("vision_models", []):
        try:
            seen = vision_chat(
                provider, model,
                "What colour is the circle in this image? "
                "Reply with one word only.",
                _test_image_b64(), "jpeg", timeout=60)
            vision_ok = bool((seen or "").strip())
            notes.append(f"vision saw '{seen.strip()[:40]}'"
                         if vision_ok else "vision reply was empty")
        except ProviderError as e:
            vision_ok = False
            if first_error is None:
                first_error = e
            notes.append(f"vision failed ({e})")
    else:
        notes.append(f"vision not tested: '{model}' is not a known "
                     "vision model (try qwen2.5vl for Operator)")
    ok = text_ok and vision_ok is not False
    return _test_result(
        provider, model, ok,
        f"Ollama {'works' if ok else 'test did not fully pass'}, Sir: "
        + "; ".join(notes) + ".",
        hint=("Ollama run aagudha, model pull pannirukingala nu check "
              "pannunga, Sir (ollama pull " + model + ").")
        if first_error else "",
        text_ok=text_ok, vision_ok=vision_ok, key_saved=True)


# ---------------------------------------------------------------- vision models
_VISION = {
    "ultron-brain": (["qwen2.5-vl-3b"], "qwen2.5-vl-3b"),
    "openai": (["gpt-6-luna", "gpt-6.1-terra", "gpt-6.1-sol"],
               "gpt-6-luna"),
    "openrouter": (["openai/gpt-6-luna", "anthropic/claude-haiku-5.5",
                    "google/gemini-3.5-flash-lite",
                    "anthropic/claude-sonnet-5.6"],
                   "openai/gpt-6-luna"),
    "gemini": (["gemini-3.5-flash-lite", "gemini-3.6-flash"],
               "gemini-3.5-flash-lite"),
    "anthropic": (["claude-haiku-5-5", "claude-sonnet-5-6"],
                  "claude-haiku-5-5"),
    "ollama": (["qwen2.5vl", "llava", "llama3.2-vision"], "qwen2.5vl"),
}
for _p in PROVIDERS:
    _models, _default = _VISION.get(_p["id"], ([], ""))
    _p["vision_models"] = _models
    _p["default_vision_model"] = _default


def default_vision_model(provider_id) -> str:
    p = provider_def(provider_id)
    return p.get("default_vision_model", "") if p else ""


def ollama_base_url() -> str:
    return env_key("OLLAMA_BASE_URL").rstrip("/")


def ollama_reachable(timeout=2.0):
    """True/False if Ollama is configured, else None. Never raises."""
    base = ollama_base_url()
    if not base:
        return None
    try:
        with _make_client(timeout) as client:
            r = client.get(base + "/api/tags")
            r.raise_for_status()
        return True
    except Exception:
        return False


# Test hook: tests may set this to lambda timeout: httpx.Client(transport=...)
CLIENT_FACTORY = None


def _make_client(timeout):
    if CLIENT_FACTORY is not None:
        return CLIENT_FACTORY(timeout)
    return httpx.Client(timeout=timeout)


def vision_chat(provider, model, prompt, image_b64, image_format="jpeg",
                timeout=90.0) -> str:
    """Send a screenshot + prompt to a vision model; return its text reply.

    Real HTTP per provider. Raises ProviderError with a clear message.
    API keys come from env only and are never included in errors/results.
    """
    p = provider_def(provider)
    if not p:
        raise ProviderError(f"Unknown provider '{provider}'.")
    # Stale cross-provider model IDs (e.g. local qwen left in Settings
    # after switching Operator to Gemini) fall back to the default
    # instead of a guaranteed 404; custom IDs are kept.
    model = effective_vision_model(provider, model or "") \
        or p["default_model"]
    fmt = (image_format or "jpeg").lower().replace("jpg", "jpeg")
    if provider == "ultron-brain":
        entry = _brain_running_entry(None)
        if entry["kind"] != "vision":
            raise ProviderError(
                f"ULTRON Brain is running '{entry['id']}', which is text "
                "only and cannot see your screen. Download and start "
                "Qwen2.5-VL 3B (Chat + Vision) on the Brain page for "
                "autonomous Operator control.")
        if model and model != entry["id"]:
            raise ProviderError(
                f"ULTRON Brain is running '{entry['id']}' but Settings "
                f"selects vision model '{model}'. On the Brain page press "
                f"'Use for Chat' on {entry['id']}, or start "
                f"{model} instead.")
        try:
            return _brain_post(
                {"model": entry["id"], "temperature": 0, "max_tokens": 1024,
                 "stream": False,
                 "messages": [
                     {"role": "system", "content": SYSTEM_PROMPT},
                     {"role": "user", "content": [
                         {"type": "text", "text": prompt},
                         {"type": "image_url", "image_url": {
                             "url": f"data:image/{fmt};base64,{image_b64}"}},
                     ]}]}, max(timeout, 600.0))  # CPU vision can take minutes per screenshot
        except httpx.HTTPStatusError as e:
            raise ProviderError(
                f"ULTRON Brain vision returned HTTP {e.response.status_code}: "
                f"{_scrub(e.response.text[:300])}",
                status_code=e.response.status_code, kind="http")
        except (httpx.HTTPError, KeyError, IndexError, ValueError) as e:
            raise ProviderError(f"Could not reach ULTRON Brain vision: {e}",
                                kind="network")
    key = env_key(p["env"])
    if not key:
        raise ProviderError(
            f"{p['name']} is not configured: set {p['env']} in backend/.env.",
            kind="config")
    try:
        with _make_client(timeout) as client:
            if provider in _OPENAI_COMPAT:
                # No temperature anywhere: current Gemini Flash models
                # deprecate it, OpenAI GPT-6 reasoning models reject
                # sampling params while reasoning, and OpenRouter may
                # route to a Claude/Gemini upstream that rejects it.
                # The 4096 cap includes reasoning tokens on OpenAI, so
                # the planner JSON is not starved by thinking.
                payload = {"model": model,
                           "messages": [
                              {"role": "system", "content": SYSTEM_PROMPT},
                              {"role": "user", "content": [
                                  {"type": "text", "text": prompt},
                                  {"type": "image_url", "image_url": {
                                      "url": f"data:image/{fmt};base64,{image_b64}"}},
                              ]}]}
                if provider == "openai":
                    # max_tokens is deprecated/rejected on current
                    # OpenAI reasoning models.
                    payload["max_completion_tokens"] = 4096
                else:
                    payload["max_tokens"] = 4096
                r = client.post(
                    _OPENAI_COMPAT[provider],
                    headers={"Authorization": f"Bearer {key}"},
                    json=payload)
                r.raise_for_status()
                return _openai_compat_content(provider, r.json())
            if provider == "anthropic":
                # No temperature: Haiku 5.5 / Sonnet 5.6 reject
                # sampling parameters with HTTP 400.
                r = client.post(
                    "https://api.anthropic.com/v1/messages",
                    headers={"x-api-key": key, "anthropic-version": "2023-06-01"},
                    json={"model": model, "max_tokens": 4096,
                          "system": SYSTEM_PROMPT,
                          "messages": [{"role": "user", "content": [
                              {"type": "image", "source": {
                                  "type": "base64", "media_type": f"image/{fmt}",
                                  "data": image_b64}},
                              {"type": "text", "text": prompt},
                          ]}]})
                r.raise_for_status()
                return _anthropic_content(provider, r.json())
            if provider == "ollama":
                base = key.rstrip("/")
                r = client.post(
                    f"{base}/api/chat",
                    json={"model": model, "stream": False,
                          "messages": [
                              {"role": "system", "content": SYSTEM_PROMPT},
                              {"role": "user", "content": prompt,
                               "images": [image_b64]}]})
                r.raise_for_status()
                return r.json()["message"]["content"]
    except httpx.HTTPStatusError as e:
        raise _http_error(provider, e.response)
    except (httpx.HTTPError, KeyError, IndexError, ValueError,
            TypeError) as e:
        raise ProviderError(
            f"Could not reach {p['name']} vision model: "
            f"{_scrub(str(e), provider)}",
            kind="network")
    raise ProviderError(f"Unsupported provider '{provider}'.")
