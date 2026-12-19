"""هوش مصنوعی: تبدیل جمله کاربر به برنامه زمان‌بندی‌شده (آنلاین با چند سرویس، یا آفلاین/محلی)."""
import json
import time
from collections import deque

import requests

from automation import AIError, PlanResult, compile_plan, extract_json, make_ctx  # noqa: F401
from local_ai import make_local_plan

TIMEOUT_SEC = 25
MAX_PROMPT_CHARS = 600
RETRIES = 2

PROVIDER_GEMINI = "gemini"
PROVIDER_OPENAI = "openai"
PROVIDER_ANTHROPIC = "anthropic"
PROVIDER_OPENROUTER = "openrouter"
PROVIDER_GROQ = "groq"
PROVIDER_DEEPSEEK = "deepseek"
PROVIDER_MISTRAL = "mistral"
PROVIDER_CUSTOM = "custom"
PROVIDER_LOCAL = "local"

PROVIDERS = [
    PROVIDER_LOCAL, PROVIDER_GEMINI, PROVIDER_OPENAI, PROVIDER_ANTHROPIC, PROVIDER_OPENROUTER,
    PROVIDER_GROQ, PROVIDER_DEEPSEEK, PROVIDER_MISTRAL, PROVIDER_CUSTOM,
]

PROVIDER_NAMES = {
    PROVIDER_LOCAL: "Offline / Local Rule Engine",
    PROVIDER_GEMINI: "Google Gemini",
    PROVIDER_OPENAI: "OpenAI (GPT)",
    PROVIDER_ANTHROPIC: "Anthropic (Claude)",
    PROVIDER_OPENROUTER: "OpenRouter",
    PROVIDER_GROQ: "Groq",
    PROVIDER_DEEPSEEK: "DeepSeek",
    PROVIDER_MISTRAL: "Mistral",
    PROVIDER_CUSTOM: "Custom (OpenAI-compatible)",
}

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
ANTHROPIC_URL = "https://api.anthropic.com/v1/messages"
OPENAI_COMPAT_URLS = {
    PROVIDER_OPENAI: "https://api.openai.com/v1/chat/completions",
    PROVIDER_OPENROUTER: "https://openrouter.ai/api/v1/chat/completions",
    PROVIDER_GROQ: "https://api.groq.com/openai/v1/chat/completions",
    PROVIDER_DEEPSEEK: "https://api.deepseek.com/chat/completions",
    PROVIDER_MISTRAL: "https://api.mistral.ai/v1/chat/completions",
}

DEFAULT_MODELS = {
    PROVIDER_GEMINI: ["gemini-flash-latest", "gemini-2.5-flash"],
    PROVIDER_OPENAI: ["gpt-4.1-mini", "gpt-4o-mini"],
    PROVIDER_ANTHROPIC: ["claude-haiku-5-5", "claude-sonnet-5-5", "claude-haiku-4-5"],
    PROVIDER_OPENROUTER: ["google/gemini-2.5-flash", "openai/gpt-4o-mini"],
    PROVIDER_GROQ: ["llama-3.3-70b-versatile", "llama-3.1-8b-instant"],
    PROVIDER_DEEPSEEK: ["deepseek-chat"],
    PROVIDER_MISTRAL: ["mistral-small-latest"],
    PROVIDER_CUSTOM: ["gpt-4o-mini"],
    PROVIDER_LOCAL: ["local-rules"],
}

SYSTEM_PROMPT = """You are the planner of a small tracked (tank) robot. Convert the user's request (any language,
usually Persian or English) into a JSON plan. Reply with ONE JSON object only, no markdown, no explanations:
{"steps": [ ... ], "note": "<optional short note in the user's language>"}

Allowed steps:
{"do":"drive","dir":"forward|back|left|right|forward_left|forward_right|back_left|back_right","sec":0.1-10}
{"do":"drive","dir":"forward|back","cm":1-1000}        (distance; converted using the calibration below)
{"do":"turn","dir":"left|right","deg":1-3600}          (rotate in place by an exact angle)
{"do":"arc","dir":"left|right","deg":1-3600}           (drive forward along a curve, heading changes by deg; arc 360 = circle)
{"do":"spin"}                                          (one full 360-degree spin in place)
{"do":"spin","dir":"left|right","deg":1-3600}
{"do":"wait","sec":0.1-10}
{"do":"light","value":true|false}
{"do":"horn"}
{"do":"speed","value":0-255}   or   {"do":"speed","percent":0-100}
{"do":"stop"}
{"do":"repeat","times":1-50,"steps":[ ...steps above; one nested repeat level is allowed... ]}

Rules:
- "left"/"right" alone rotate the robot in place; "forward_left" etc. move while turning.
- A drive step stops the robot by itself when it ends. Use "wait" for pauses.
- Prefer "cm" for distances and "turn" for angles (they are calibrated). Square = repeat 4 [forward cm, turn 90].
- Keep the whole plan under 120 seconds in total. Never invent other step types.
- If the request is unrelated, impossible or unsafe, return {"steps": [], "note": "<short reason>"}.
Example: "blink the light 3 times every second" ->
{"steps":[{"do":"repeat","times":3,"steps":[{"do":"light","value":true},{"do":"wait","sec":1},{"do":"light","value":false},{"do":"wait","sec":1}]}]}"""

_HISTORY = deque(maxlen=3)


def default_models(provider):
    return list(DEFAULT_MODELS.get(provider, []))


def _system_prompt(ctx):
    return (SYSTEM_PROMPT + f"\n\nRobot calibration: about {ctx['cm_per_sec']:.0f} cm/s and "
            f"{ctx['deg_per_sec']:.0f} deg/s at full speed 255. Current speed setting: {ctx['speed']}.")


def _user_text(text):
    if not _HISTORY:
        return text
    prev = "; ".join(f"«{u}» -> {p}" for u, p in _HISTORY)
    return f"(Previous requests for context only: {prev})\n\nNew request: {text}"


def _error_text(resp):
    try:
        data = resp.json()
        if isinstance(data, dict):
            err = data.get("error")
            if isinstance(err, dict):
                return str(err.get("message", ""))[:100]
            if err:
                return str(err)[:100]
    except Exception:
        pass
    return resp.text[:120]


def _post(url, headers, body, timeout):
    try:
        from droid import internet_scope
    except Exception:
        internet_scope = None
    last = None
    for attempt in range(RETRIES + 1):
        try:
            if internet_scope:
                with internet_scope():
                    resp = requests.post(url, headers=headers, json=body, timeout=timeout)
            else:
                resp = requests.post(url, headers=headers, json=body, timeout=timeout)
        except requests.exceptions.Timeout:
            last = AIError("AI: timeout")
        except requests.exceptions.RequestException:
            last = AIError("AI: no internet connection")
        else:
            if resp.status_code in (429, 500, 502, 503, 504) and attempt < RETRIES:
                time.sleep(1.2 * (attempt + 1))
                last = AIError("AI: server busy, retry")
                continue
            return resp
        if attempt < RETRIES:
            time.sleep(0.8 * (attempt + 1))
    raise last or AIError("AI: no internet connection")


def _http_check(resp):
    code = resp.status_code
    if code == 404:
        raise AIError("AI: model not found (check the model name)")
    if code in (400, 401, 403):
        message = _error_text(resp)
        low = message.lower()
        if code in (401, 403) or "api key" in low or "authentication" in low or "api_key" in low:
            raise AIError("AI: API key rejected")
        raise AIError(f"AI: {message[:80]}")
    if code == 429:
        raise AIError("AI: rate limit, wait a bit")
    if code >= 500:
        raise AIError("AI: server busy, retry")
    if code != 200:
        raise AIError(f"AI: error {code}")


def _need(text):
    if not str(text).strip():
        raise AIError("AI: empty answer")
    return str(text)


def _ask_gemini(api_key, model, user_text, timeout, ctx):
    body = {
        "system_instruction": {"parts": [{"text": _system_prompt(ctx)}]},
        "contents": [{"role": "user", "parts": [{"text": user_text}]}],
        "generationConfig": {"temperature": 0, "responseMimeType": "application/json"},
    }
    headers = {"x-goog-api-key": api_key, "Content-Type": "application/json"}
    resp = _post(GEMINI_URL.format(model=model), headers, body, timeout)
    _http_check(resp)
    try:
        candidates = resp.json().get("candidates") or []
        parts = (candidates[0].get("content") or {}).get("parts") or []
        text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
    except Exception:
        raise AIError("AI: could not read the answer")
    return _need(text)


def _ask_openai_compat(url, api_key, model, user_text, timeout, ctx, extra_headers=None, json_mode=True):
    body = {
        "model": model,
        "messages": [
            {"role": "system", "content": _system_prompt(ctx)},
            {"role": "user", "content": user_text},
        ],
        "temperature": 0,
    }
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    if extra_headers:
        headers.update(extra_headers)
    resp = _post(url, headers, body, timeout)
    if resp.status_code == 400 and json_mode and "response_format" in resp.text:
        return _ask_openai_compat(url, api_key, model, user_text, timeout, ctx, extra_headers, False)
    _http_check(resp)
    try:
        text = resp.json()["choices"][0]["message"]["content"]
    except Exception:
        raise AIError("AI: could not read the answer")
    return _need(text)


def _ask_anthropic(api_key, model, user_text, timeout, ctx):
    body = {
        "model": model,
        "max_tokens": 2000,
        "temperature": 0,
        "system": _system_prompt(ctx),
        "messages": [{"role": "user", "content": user_text}],
    }
    headers = {"x-api-key": api_key, "anthropic-version": "2023-06-01", "Content-Type": "application/json"}
    resp = _post(ANTHROPIC_URL, headers, body, timeout)
    _http_check(resp)
    try:
        blocks = resp.json().get("content") or []
        text = "".join(b.get("text", "") for b in blocks if isinstance(b, dict))
    except Exception:
        raise AIError("AI: could not read the answer")
    return _need(text)


def ask(provider, api_key, model, text, timeout=TIMEOUT_SEC, custom_url="", ctx=None):
    ctx = ctx or make_ctx()
    if provider == PROVIDER_GEMINI:
        return _ask_gemini(api_key, model, text, timeout, ctx)
    if provider == PROVIDER_ANTHROPIC:
        return _ask_anthropic(api_key, model, text, timeout, ctx)
    if provider in OPENAI_COMPAT_URLS:
        extra = None
        if provider == PROVIDER_OPENROUTER:
            extra = {"HTTP-Referer": "https://tank-controller.local", "X-Title": "Tank Controller"}
        return _ask_openai_compat(OPENAI_COMPAT_URLS[provider], api_key, model, text, timeout, ctx, extra)
    if provider == PROVIDER_CUSTOM:
        url = (custom_url or "").strip()
        if not url:
            raise AIError("AI: enter the custom API URL")
        return _ask_openai_compat(url, api_key, model, text, timeout, ctx)
    raise AIError("AI: unknown provider")


def request_plan(api_key, text, provider=PROVIDER_GEMINI, model="", custom_url="", timeout=TIMEOUT_SEC, ctx=None):
    if not api_key:
        raise AIError("AI: enter API key")
    text = text.strip()[:MAX_PROMPT_CHARS]
    if not text:
        raise AIError("AI: empty request")
    if not model:
        model = (default_models(provider) or ["gpt-4o-mini"])[0]

    last = "AI: model not found"
    models = [model] + [m for m in default_models(provider) if m != model]
    for m in models:
        try:
            raw = ask(provider, api_key, m, _user_text(text), timeout, custom_url, ctx)
            try:
                plan = extract_json(raw)
            except ValueError:
                raise AIError("AI: answer was not valid JSON, rephrase")
            if isinstance(plan, list):
                plan = {"steps": plan}
            if not isinstance(plan, dict) or not isinstance(plan.get("steps", []), list):
                raise AIError("AI: bad plan format")
            return plan
        except AIError as exc:
            message = str(exc)
            if "model not found" in message or "not allowed" in message:
                last = message
                continue
            raise
    raise AIError(last)


def make_plan(api_key, text, provider=PROVIDER_GEMINI, model="", custom_url="",
              allow_local_fallback=True, ctx=None):
    ctx = ctx or make_ctx()
    if provider == PROVIDER_LOCAL:
        return make_local_plan(text, ctx)
    try:
        plan = request_plan(api_key, text, provider, model, custom_url, ctx=ctx)
        note = str(plan.get("note", ""))[:160]
        events, warnings = compile_plan(plan, ctx)
        if not events and not note and allow_local_fallback:
            local = make_local_plan(text, ctx)
            if local.events or local.action:
                return PlanResult(local.events, ["AI gave empty plan; used offline engine"] + list(local.warnings),
                                  local.note, local.action)
        if events:
            _HISTORY.append((text.strip()[:80], json.dumps(plan.get("steps"), ensure_ascii=False)[:160]))
        return PlanResult(events, warnings, note)
    except AIError as exc:
        reason = str(exc)
        recoverable = ("no internet" in reason or "timeout" in reason or "busy" in reason
                       or "rate limit" in reason or "valid JSON" in reason or "bad plan" in reason
                       or not (api_key or "").strip())
        if allow_local_fallback and recoverable:
            local = make_local_plan(text, ctx)
            if local.events or local.action:
                return PlanResult(local.events, [f"fallback offline ({reason})"] + list(local.warnings),
                                  local.note, local.action)
        raise
