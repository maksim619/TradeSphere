# ═══════════════════════════════════════════════════════════════
# TradeSphere — провайдеры AI и настройки подключения
#
# Настройки (провайдер, ключ, модель, base URL) хранятся в SQLite
# через settings_store и задаются в разделе «НАСТРОЙКИ» приложения.
# Переменные окружения используются только как fallback.
# ═══════════════════════════════════════════════════════════════

from __future__ import annotations

import os
from typing import Any

import aiohttp

import app.settings_store as settings_store
from app.ai.http_client import get_session

DEFAULT_PROVIDER = "deepseek"
DEFAULT_TIMEOUT = 30


def _m(model_id: str, vision: bool = False, free: bool = False,
       label: str | None = None) -> dict:
    display = label or model_id
    if free and "FREE" not in display:
        display = f"{display} · FREE"
    return {"id": model_id, "label": display, "vision": vision, "free": free}


# Каталог нейросетей. api:
#   openai    — OpenAI-совместимый /chat/completions
#   anthropic — Anthropic Messages API
#   gemini    — Google Generative Language API
PROVIDERS: list[dict] = [
    {
        "id": "deepseek",
        "label": "DeepSeek",
        "api": "openai",
        "base_url": "https://api.deepseek.com/v1",
        "key_env": "DEEPSEEK_API_KEY",
        "key_required": True,
        "docs_url": "https://platform.deepseek.com/api_keys",
        "key_hint": "sk-...",
        "models": [
            # По документации DeepSeek: имя модели deepseek-flash
            # обслуживается DeepSeek-V4.1-Flash-1214 и поддерживает Vision.
            _m("deepseek-flash", vision=True),
            _m("deepseek-v4-pro"),
            _m("deepseek-v4-flash", vision=True),
            _m("deepseek-v4-flash-vision-exp", vision=True),
            _m("deepseek-chat"),
            _m("deepseek-reasoner"),
        ],
    },
    {
        "id": "openai",
        "label": "OpenAI (ChatGPT)",
        "api": "openai",
        "base_url": "https://api.openai.com/v1",
        "key_env": "OPENAI_API_KEY",
        "key_required": True,
        "docs_url": "https://platform.openai.com/api-keys",
        "key_hint": "sk-...",
        "models": [
            _m("gpt-4.1", vision=True),
            _m("gpt-4.1-mini", vision=True),
            _m("gpt-4o", vision=True),
            _m("gpt-4o-mini", vision=True),
            _m("o3"),
            _m("o4-mini"),
        ],
    },
    {
        "id": "anthropic",
        "label": "Anthropic (Claude)",
        "api": "anthropic",
        "base_url": "https://api.anthropic.com",
        "key_env": "ANTHROPIC_API_KEY",
        "key_required": True,
        "docs_url": "https://console.anthropic.com/settings/keys",
        "key_hint": "sk-ant-...",
        "models": [
            _m("claude-sonnet-4-5", vision=True),
            _m("claude-opus-4-1", vision=True),
            _m("claude-3-7-sonnet-latest", vision=True),
            _m("claude-3-5-haiku-latest", vision=True),
        ],
    },
    {
        "id": "google",
        "label": "Google Gemini",
        "api": "gemini",
        "base_url": "https://generativelanguage.googleapis.com/v1beta",
        "key_env": "GEMINI_API_KEY",
        "key_required": True,
        "docs_url": "https://aistudio.google.com/app/apikey",
        "key_hint": "AIza...",
        "models": [
            _m("gemini-2.5-pro", vision=True),
            _m("gemini-2.5-flash", vision=True),
            _m("gemini-2.0-flash", vision=True),
        ],
    },
    {
        "id": "openrouter",
        "label": "OpenRouter (все модели)",
        "api": "openai",
        "base_url": "https://openrouter.ai/api/v1",
        "key_env": "OPENROUTER_API_KEY",
        "key_required": True,
        "docs_url": "https://openrouter.ai/keys",
        "key_hint": "sk-or-...",
        "default_model": "openai/gpt-4o-mini",
        "models": [
            # Основная модель OpenRouter — GPT-4 mini
            _m("openai/gpt-4o-mini", vision=True),
            # Бесплатные vision-модели OpenRouter (тариф :free)
            _m("google/gemma-4-31b-it:free", vision=True, free=True),
            _m("google/gemma-4-26b-a4b-it:free", vision=True, free=True),
            _m("nvidia/nemotron-3.5-super-vl:free", vision=True, free=True),
            _m("nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free", vision=True, free=True),
            _m("particle-ai/particle-1:free", vision=True, free=True),
            _m("openrouter/free", vision=True, free=True),
            # Платные vision-модели OpenRouter
            _m("deepseek/deepseek-v4.1-flash-1214", vision=True),
            _m("openai/gpt-4.1-mini", vision=True),
            _m("openai/gpt-4o", vision=True),
            _m("anthropic/claude-sonnet-4", vision=True),
            _m("google/gemini-2.5-flash", vision=True),
            _m("deepseek/deepseek-chat"),
            _m("meta-llama/llama-3.3-70b-instruct"),
            _m("qwen/qwen-2.5-72b-instruct"),
            _m("mistralai/mistral-large"),
        ],
    },
    {
        "id": "groq",
        "label": "Groq",
        "api": "openai",
        "base_url": "https://api.groq.com/openai/v1",
        "key_env": "GROQ_API_KEY",
        "key_required": True,
        "docs_url": "https://console.groq.com/keys",
        "key_hint": "gsk_...",
        "models": [
            _m("llama-3.3-70b-versatile"),
            _m("llama-3.1-8b-instant"),
            _m("meta-llama/llama-4-scout-17b-16e-instruct", vision=True),
            _m("meta-llama/llama-4-maverick-17b-128e-instruct", vision=True),
            _m("qwen/qwen3-32b"),
            _m("deepseek-r1-distill-llama-70b"),
        ],
    },
    {
        "id": "mistral",
        "label": "Mistral AI",
        "api": "openai",
        "base_url": "https://api.mistral.ai/v1",
        "key_env": "MISTRAL_API_KEY",
        "key_required": True,
        "docs_url": "https://console.mistral.ai/api-keys",
        "key_hint": "...",
        "models": [
            _m("mistral-large-latest"),
            _m("mistral-medium-latest"),
            _m("mistral-small-latest"),
            _m("pixtral-large-latest", vision=True),
            _m("codestral-latest"),
        ],
    },
    {
        "id": "xai",
        "label": "xAI (Grok)",
        "api": "openai",
        "base_url": "https://api.x.ai/v1",
        "key_env": "XAI_API_KEY",
        "key_required": True,
        "docs_url": "https://console.x.ai/",
        "key_hint": "xai-...",
        "models": [
            _m("grok-4", vision=True),
            _m("grok-3"),
            _m("grok-3-mini"),
            _m("grok-2-vision-1212", vision=True),
        ],
    },
    {
        "id": "together",
        "label": "Together AI",
        "api": "openai",
        "base_url": "https://api.together.xyz/v1",
        "key_env": "TOGETHER_API_KEY",
        "key_required": True,
        "docs_url": "https://api.together.ai/settings/api-keys",
        "key_hint": "...",
        "models": [
            _m("meta-llama/Llama-3.3-70B-Instruct-Turbo"),
            _m("Qwen/Qwen2.5-72B-Instruct-Turbo"),
            _m("deepseek-ai/DeepSeek-V3"),
            _m("deepseek-ai/DeepSeek-R1"),
            _m("meta-llama/Llama-4-Scout-17B-16E-Instruct", vision=True),
        ],
    },
    {
        "id": "perplexity",
        "label": "Perplexity",
        "api": "openai",
        "base_url": "https://api.perplexity.ai",
        "key_env": "PERPLEXITY_API_KEY",
        "key_required": True,
        "docs_url": "https://www.perplexity.ai/settings/api",
        "key_hint": "pplx-...",
        "models": [
            _m("sonar"),
            _m("sonar-pro"),
            _m("sonar-reasoning"),
            _m("sonar-reasoning-pro"),
        ],
    },
    {
        "id": "fireworks",
        "label": "Fireworks AI",
        "api": "openai",
        "base_url": "https://api.fireworks.ai/inference/v1",
        "key_env": "FIREWORKS_API_KEY",
        "key_required": True,
        "docs_url": "https://fireworks.ai/account/api-keys",
        "key_hint": "fw_...",
        "models": [
            _m("accounts/fireworks/models/llama-v3p3-70b-instruct"),
            _m("accounts/fireworks/models/deepseek-v3"),
            _m("accounts/fireworks/models/qwen2p5-72b-instruct"),
        ],
    },
    {
        "id": "deepinfra",
        "label": "DeepInfra",
        "api": "openai",
        "base_url": "https://api.deepinfra.com/v1/openai",
        "key_env": "DEEPINFRA_API_KEY",
        "key_required": True,
        "docs_url": "https://deepinfra.com/dash/api_keys",
        "key_hint": "...",
        "models": [
            _m("deepseek-ai/DeepSeek-V3"),
            _m("meta-llama/Llama-3.3-70B-Instruct"),
            _m("Qwen/Qwen2.5-72B-Instruct"),
        ],
    },
    {
        "id": "cerebras",
        "label": "Cerebras",
        "api": "openai",
        "base_url": "https://api.cerebras.ai/v1",
        "key_env": "CEREBRAS_API_KEY",
        "key_required": True,
        "docs_url": "https://cloud.cerebras.ai/",
        "key_hint": "csk-...",
        "models": [
            _m("llama-3.3-70b"),
            _m("llama3.1-8b"),
            _m("qwen-3-32b"),
            _m("gpt-oss-120b"),
        ],
    },
    {
        "id": "sambanova",
        "label": "SambaNova",
        "api": "openai",
        "base_url": "https://api.sambanova.ai/v1",
        "key_env": "SAMBANOVA_API_KEY",
        "key_required": True,
        "docs_url": "https://cloud.sambanova.ai/apis",
        "key_hint": "...",
        "models": [
            _m("Meta-Llama-3.3-70B-Instruct"),
            _m("DeepSeek-R1"),
            _m("Qwen2.5-72B-Instruct"),
        ],
    },
    {
        "id": "nebius",
        "label": "Nebius AI Studio",
        "api": "openai",
        "base_url": "https://api.studio.nebius.ai/v1",
        "key_env": "NEBIUS_API_KEY",
        "key_required": True,
        "docs_url": "https://studio.nebius.ai/",
        "key_hint": "...",
        "models": [
            _m("deepseek-ai/DeepSeek-V3"),
            _m("meta-llama/Llama-3.3-70B-Instruct"),
            _m("Qwen/Qwen2.5-72B-Instruct"),
        ],
    },
    {
        "id": "novita",
        "label": "Novita AI",
        "api": "openai",
        "base_url": "https://api.novita.ai/v3/openai",
        "key_env": "NOVITA_API_KEY",
        "key_required": True,
        "docs_url": "https://novita.ai/settings/key-management",
        "key_hint": "sk_...",
        "models": [
            _m("deepseek/deepseek-v3"),
            _m("meta-llama/llama-3.3-70b-instruct"),
            _m("qwen/qwen-2.5-72b-instruct"),
        ],
    },
    {
        "id": "moonshot",
        "label": "Moonshot (Kimi)",
        "api": "openai",
        "base_url": "https://api.moonshot.ai/v1",
        "key_env": "MOONSHOT_API_KEY",
        "key_required": True,
        "docs_url": "https://platform.moonshot.ai/console/api-keys",
        "key_hint": "sk-...",
        "models": [
            _m("kimi-k2-0711-preview"),
            _m("moonshot-v1-128k"),
            _m("moonshot-v1-32k"),
            _m("moonshot-v1-8k"),
        ],
    },
    {
        "id": "zhipu",
        "label": "Zhipu AI (GLM)",
        "api": "openai",
        "base_url": "https://open.bigmodel.cn/api/paas/v4",
        "key_env": "ZHIPU_API_KEY",
        "key_required": True,
        "docs_url": "https://open.bigmodel.cn/usercenter/apikeys",
        "key_hint": "...",
        "models": [
            _m("glm-4-plus"),
            _m("glm-4-flash"),
            _m("glm-4v-plus", vision=True),
        ],
    },
    {
        "id": "dashscope",
        "label": "Alibaba Qwen (DashScope)",
        "api": "openai",
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "key_env": "DASHSCOPE_API_KEY",
        "key_required": True,
        "docs_url": "https://bailian.console.aliyun.com/",
        "key_hint": "sk-...",
        "models": [
            _m("qwen-max"),
            _m("qwen-plus"),
            _m("qwen-turbo"),
            _m("qwen-vl-max", vision=True),
        ],
    },
    {
        "id": "minimax",
        "label": "MiniMax",
        "api": "openai",
        "base_url": "https://api.minimax.chat/v1",
        "key_env": "MINIMAX_API_KEY",
        "key_required": True,
        "docs_url": "https://platform.minimaxi.com/",
        "key_hint": "...",
        "models": [
            _m("MiniMax-Text-01"),
            _m("MiniMax-M1"),
            _m("abab6.5s-chat"),
        ],
    },
    {
        "id": "siliconflow",
        "label": "SiliconFlow",
        "api": "openai",
        "base_url": "https://api.siliconflow.cn/v1",
        "key_env": "SILICONFLOW_API_KEY",
        "key_required": True,
        "docs_url": "https://cloud.siliconflow.cn/account/ak",
        "key_hint": "sk-...",
        "models": [
            _m("deepseek-ai/DeepSeek-V3"),
            _m("Qwen/Qwen2.5-72B-Instruct"),
            _m("meta-llama/Llama-3.3-70B-Instruct"),
        ],
    },
    {
        "id": "hyperbolic",
        "label": "Hyperbolic",
        "api": "openai",
        "base_url": "https://api.hyperbolic.xyz/v1",
        "key_env": "HYPERBOLIC_API_KEY",
        "key_required": True,
        "docs_url": "https://app.hyperbolic.xyz/settings",
        "key_hint": "...",
        "models": [
            _m("deepseek-ai/DeepSeek-V3"),
            _m("meta-llama/Llama-3.3-70B-Instruct"),
            _m("Qwen/Qwen2.5-72B-Instruct"),
        ],
    },
    {
        "id": "ollama",
        "label": "Ollama (локально)",
        "api": "openai",
        "base_url": "http://localhost:11434/v1",
        "key_env": "",
        "key_required": False,
        "docs_url": "https://ollama.com/",
        "key_hint": "не требуется",
        "models": [
            _m("llama3.3"),
            _m("qwen2.5"),
            _m("deepseek-r1"),
            _m("gemma3", vision=True),
            _m("llava", vision=True),
        ],
    },
    {
        "id": "lmstudio",
        "label": "LM Studio (локально)",
        "api": "openai",
        "base_url": "http://localhost:1234/v1",
        "key_env": "",
        "key_required": False,
        "docs_url": "https://lmstudio.ai/",
        "key_hint": "не требуется",
        "models": [_m("local-model")],
    },
    {
        "id": "custom",
        "label": "Свой сервер (OpenAI-совместимый)",
        "api": "openai",
        "base_url": "",
        "key_env": "AI_API_KEY",
        "key_required": True,
        "docs_url": "",
        "key_hint": "API-ключ",
        "models": [],
    },
]

PROVIDERS_BY_ID = {p["id"]: p for p in PROVIDERS}

_SETTING_KEYS = {
    "provider": "ai_provider",
    "api_key": "ai_api_key",
    "base_url": "ai_base_url",
    "model": "ai_model",
    "vision_model": "ai_vision_model",
    "vision_provider": "ai_vision_provider",
    "vision_api_key": "ai_vision_api_key",
    "vision_base_url": "ai_vision_base_url",
}


def get_provider(provider_id: str | None) -> dict:
    pid = (provider_id or "").strip().lower()
    return PROVIDERS_BY_ID.get(pid) or PROVIDERS_BY_ID[DEFAULT_PROVIDER]


def _setting(name: str) -> str:
    try:
        return (settings_store.get_setting(_SETTING_KEYS[name], "") or "").strip()
    except Exception:
        return ""


def _save_setting(name: str, value: str) -> None:
    settings_store.set_setting(_SETTING_KEYS[name], (value or "").strip())


def _default_model(provider: dict) -> str:
    models = provider.get("models") or []
    preferred = str(provider.get("default_model") or "").strip()
    ids = {m["id"] for m in models}
    if preferred and preferred in ids:
        return preferred
    if models:
        return models[0]["id"]
    return ""


def _env_key(provider: dict) -> str:
    candidates = [provider.get("key_env") or "", "AI_API_KEY"]
    if provider["id"] == DEFAULT_PROVIDER:
        candidates.append("DEEPSEEK_API_KEY")
    for env in candidates:
        if env:
            value = os.getenv(env, "").strip()
            if value:
                return value
    return ""


def get_ai_config() -> dict:
    """Текущая конфигурация AI: провайдер, ключ, модель, base URL."""
    provider_id = _setting("provider") or os.getenv("AI_PROVIDER", "").strip().lower()
    provider = get_provider(provider_id)
    api_key = _setting("api_key")
    key_source = "settings" if api_key else ""
    if not api_key:
        api_key = _env_key(provider)
        if api_key:
            key_source = "env"

    base_url = _setting("base_url")
    if not base_url:
        if provider["id"] == DEFAULT_PROVIDER:
            base_url = (
                os.getenv("DEEPSEEK_BASE_URL", "").strip()
                or os.getenv("AI_BASE_URL", "").strip()
                or provider["base_url"]
            )
        else:
            base_url = os.getenv("AI_BASE_URL", "").strip() or provider["base_url"]

    model = _setting("model")
    if not model:
        if provider["id"] == DEFAULT_PROVIDER:
            model = (
                os.getenv("DEEPSEEK_DIRECT_MODEL", "").strip()
                or os.getenv("DEEPSEEK_MODEL", "").strip()
                or _default_model(provider)
            )
        else:
            model = os.getenv("AI_MODEL", "").strip() or _default_model(provider)
    if "/" in model and provider["id"] == DEFAULT_PROVIDER:
        model = _default_model(provider)

    vision_model = _setting("vision_model")
    if provider["id"] == "deepseek":
        # Официальные vision-имена DeepSeek (V4.1 Flash 1214):
        # deepseek-flash и legacy deepseek-v4-flash / deepseek-v4-flash-vision-exp.
        # Любое другое/пустое значение заменяем на deepseek-flash,
        # иначе API вернёт ошибку «model not found».
        known_vision = {
            "deepseek-flash", "deepseek-v4-flash", "deepseek-v4-flash-vision-exp",
        }
        if vision_model not in known_vision:
            vision_model = (
                os.getenv("DEEPSEEK_VISION_MODEL", "").strip()
                or "deepseek-flash"
            )
            if vision_model not in known_vision:
                vision_model = "deepseek-flash"
    elif not vision_model:
        vision_model = os.getenv("AI_VISION_MODEL", "").strip() or model

    configured = bool(api_key) or not provider.get("key_required", True)
    configured = configured and bool(base_url) and bool(model)
    effort = os.getenv("DEEPSEEK_EFFORT", "").strip().lower()
    return {
        "provider": provider["id"],
        "label": provider["label"],
        "api": provider["api"],
        "base_url": base_url.rstrip("/"),
        "api_key": api_key,
        "key_source": key_source,
        "model": model,
        "vision_model": vision_model,
        "effort": effort if effort in ("low", "high", "max") else "",
        "configured": configured,
    }


def is_configured() -> bool:
    return bool(get_ai_config()["configured"])


def mask_key(key: str) -> str:
    key = key or ""
    if not key:
        return ""
    if len(key) <= 8:
        return "*" * len(key)
    return key[:4] + "*" * (len(key) - 8) + key[-4:]


def providers_catalog() -> list[dict]:
    catalog = []
    for p in PROVIDERS:
        catalog.append({
            "id": p["id"],
            "label": p["label"],
            "api": p["api"],
            "base_url": p["base_url"],
            "key_required": p["key_required"],
            "docs_url": p["docs_url"],
            "key_hint": p["key_hint"],
            "models": list(p["models"]),
        })
    return catalog


def ai_settings_state() -> dict:
    config = get_ai_config()
    provider = get_provider(config["provider"])
    return {
        "provider": config["provider"],
        "provider_label": config["label"],
        "api_key": "",
        "has_key": bool(config["api_key"]),
        "api_key_masked": mask_key(config["api_key"]),
        "key_source": config["key_source"],
        "base_url": config["base_url"],
        "default_base_url": provider["base_url"],
        "model": config["model"],
        "vision_model": config["vision_model"],
        "configured": config["configured"],
        "key_required": provider["key_required"],
        "docs_url": provider["docs_url"],
        "key_hint": provider["key_hint"],
        "providers": providers_catalog(),
    }


def update_ai_settings(payload: dict[str, Any]) -> dict:
    """Сохраняет настройки AI из запроса (пустые поля не затирают ключ)."""
    current = get_ai_config()
    provider_id = str(payload.get("provider") or current["provider"]).strip().lower()
    if provider_id not in PROVIDERS_BY_ID:
        raise ValueError("Неизвестный провайдер AI: " + provider_id)
    provider = PROVIDERS_BY_ID[provider_id]
    provider_changed = provider_id != current["provider"]

    if provider_changed:
        _save_setting("provider", provider_id)

    if "base_url" in payload and payload.get("base_url") is not None:
        base_url = str(payload["base_url"]).strip().rstrip("/")
    else:
        base_url = "" if provider_changed else current["base_url"]

    if provider["id"] == "custom":
        if not base_url:
            raise ValueError("Укажите base URL для своего сервера")
        if not base_url.startswith(("http://", "https://")):
            raise ValueError("Base URL должен начинаться с http:// или https://")
    if base_url:
        _save_setting("base_url", base_url)
    elif provider_changed:
        _save_setting("base_url", "")

    new_key_saved = False
    if payload.get("clear_api_key"):
        _save_setting("api_key", "")
    elif "api_key" in payload and payload.get("api_key") is not None:
        raw_key = str(payload["api_key"]).strip().strip('"\'')
        # Ключи из буфера обмена могут содержать пробелы и переносы строк.
        raw_key = "".join(raw_key.split())
        masked = mask_key(current["api_key"])
        if raw_key and raw_key != masked and "*" * 4 not in raw_key:
            _save_setting("api_key", raw_key)
            new_key_saved = True
    if provider_changed and not new_key_saved and not payload.get("clear_api_key"):
        # Ключ прошлого провайдера не подходит новому.
        _save_setting("api_key", "")

    model = str(payload.get("model") or "").strip()
    if not model:
        model = "" if provider_changed else current["model"]
    if not model:
        model = _default_model(provider)
    if provider["id"] == "custom" and not model:
        raise ValueError("Укажите модель для своего сервера")
    _save_setting("model", model)

    vision_model = str(payload.get("vision_model") or "").strip()
    if not vision_model:
        vision_model = "" if provider_changed else current["vision_model"]
    if not vision_model:
        vision_model = model
    _save_setting("vision_model", vision_model)

    return ai_settings_state()


def _openai_chat_url(base_url: str) -> str:
    base = (base_url or "").strip().rstrip("/")
    if base.endswith("/chat/completions"):
        return base
    if base == "https://api.deepseek.com":
        base += "/v1"
    return base + "/chat/completions"


def _openai_models_url(base_url: str) -> str:
    base = (base_url or "").strip().rstrip("/")
    if base.endswith("/chat/completions"):
        base = base[: -len("/chat/completions")]
    if base == "https://api.deepseek.com":
        base += "/v1"
    return base + "/models"


def auth_headers(config: dict) -> dict:
    headers = {"Content-Type": "application/json"}
    key = config.get("api_key") or ""
    if key:
        headers["Authorization"] = f"Bearer {key}"
    if config.get("provider") == "openrouter":
        headers["HTTP-Referer"] = os.getenv("APP_URL", "http://localhost:8000")
        headers["X-Title"] = "TradeSphere"
    return headers


def _models_url(config: dict) -> tuple[str, dict]:
    api = config.get("api") or "openai"
    base = (config.get("base_url") or "").rstrip("/")
    key = config.get("api_key") or ""
    if api == "anthropic":
        return base + "/v1/models", {
            "x-api-key": key,
            "anthropic-version": "2023-06-01",
        }
    if api == "gemini":
        return f"{base}/models?key={key}", {}
    return _openai_models_url(base), auth_headers(config)


async def fetch_provider_models(config: dict | None = None) -> list[str]:
    config = config or get_ai_config()
    provider = get_provider(config.get("provider"))
    key_required = provider.get("key_required", True)
    if key_required and not config.get("api_key"):
        raise ValueError(
            f"Не указан API-ключ для {config.get('label') or provider['label']}. "
            "Добавьте ключ в разделе «НАСТРОЙКИ»."
        )
    base = config.get("base_url") or provider.get("base_url")
    if not base:
        raise ValueError("Не указан base URL провайдера")
    if not config.get("api"):
        config = {**config, "api": provider.get("api", "openai")}
    url, headers = _models_url({**config, "base_url": base})
    session = get_session()
    async with session.get(
        url,
        headers=headers,
        timeout=aiohttp.ClientTimeout(total=DEFAULT_TIMEOUT),
    ) as resp:
        text = await resp.text()
        if resp.status != 200:
            raise ConnectionError(
                f"{config.get('label') or provider['label']} вернул {resp.status}: "
                f"{text[:200]}"
            )
        data = await resp.json()

    items = data.get("data") or data.get("models") or []
    ids: list[str] = []
    for item in items:
        if isinstance(item, dict):
            model_id = item.get("id") or item.get("name") or ""
            if model_id.startswith("models/"):
                model_id = model_id[len("models/"):]
        else:
            model_id = str(item)
        if model_id:
            ids.append(model_id)
    return sorted(set(ids))


async def test_connection(config: dict | None = None) -> dict:
    """Проверка подключения к выбранной нейросети (запрос списка моделей)."""
    config = config or get_ai_config()
    provider = get_provider(config.get("provider"))
    if not config.get("api_key") and provider.get("key_required", True):
        raise ValueError(
            f"Не указан API-ключ для {provider['label']}. "
            "Введите ключ в разделе «НАСТРОЙКИ» и сохраните."
        )
    base = config.get("base_url") or provider.get("base_url")
    if not base:
        raise ValueError("Не указан base URL провайдера")
    full_config = {
        **config,
        "label": config.get("label") or provider["label"],
        "api": config.get("api") or provider.get("api", "openai"),
        "base_url": base,
    }
    models = await fetch_provider_models(full_config)
    return {
        "ok": True,
        "provider": provider["id"],
        "provider_label": provider["label"],
        "model": config.get("model") or "",
        "models_count": len(models),
        "models": models[:200],
        "message": f"Подключение к {provider['label']} установлено. Доступно моделей: {len(models)}.",
    }



# ═══════════════════════════════════════════════════════════════
# VISION — отдельные настройки для анализа скриншотов
# Только модели, поддерживающие изображения (включая бесплатные
# vision-модели OpenRouter с суффиксом :free).
# ═══════════════════════════════════════════════════════════════

def _vision_models(provider: dict) -> list[dict]:
    return [m for m in (provider.get("models") or []) if m.get("vision")]


def vision_providers_catalog() -> list[dict]:
    catalog = []
    for p in PROVIDERS:
        vmodels = _vision_models(p)
        if not vmodels:
            continue
        catalog.append({
            "id": p["id"],
            "label": p["label"],
            "api": p["api"],
            "base_url": p["base_url"],
            "key_required": p["key_required"],
            "docs_url": p["docs_url"],
            "key_hint": p["key_hint"],
            "models": [dict(m) for m in vmodels],
        })
    return catalog


VISION_PROVIDERS_BY_ID = {p["id"]: p for p in vision_providers_catalog()}


def _default_vision_model(provider: dict) -> str:
    vmodels = _vision_models(provider)
    if not vmodels:
        return ""
    for m in vmodels:
        if m.get("free"):
            return m["id"]
    return vmodels[0]["id"]


def get_vision_config() -> dict:
    """Конфигурация отдельного раздела VISION (анализ скриншотов)."""
    main = get_ai_config()
    vp_id = _setting("vision_provider").strip().lower()
    provider = VISION_PROVIDERS_BY_ID.get(vp_id)
    if provider is None:
        main_provider = get_provider(main["provider"])
        if _vision_models(main_provider):
            provider = VISION_PROVIDERS_BY_ID[main_provider["id"]]
        else:
            provider = VISION_PROVIDERS_BY_ID["openrouter"]

    vmodels = _vision_models(provider)
    valid_ids = {m["id"] for m in vmodels}
    model = _setting("vision_model")
    if provider["id"] != main["provider"] and model == main.get("model"):
        model = ""
    if model not in valid_ids:
        model = _default_vision_model(provider)
    model_info = next((m for m in vmodels if m["id"] == model), None) or {}

    vkey = _setting("vision_api_key")
    key_source = "vision" if vkey else ""
    if not vkey:
        if provider["id"] == main["provider"]:
            if main.get("api_key"):
                vkey = main["api_key"]
                key_source = "main"
        else:
            vkey = _env_key(provider)
            if vkey:
                key_source = "env"

    base_url = _setting("vision_base_url")
    if not base_url:
        if provider["id"] == main["provider"] and main.get("base_url"):
            base_url = main["base_url"]
        else:
            base_url = provider["base_url"]

    configured = bool(vkey) or not provider.get("key_required", True)
    configured = bool(configured and base_url and model)
    return {
        "provider": provider["id"],
        "label": provider["label"],
        "api": provider["api"],
        "base_url": (base_url or "").rstrip("/"),
        "api_key": vkey,
        "key_source": key_source,
        "model": model,
        "model_label": model_info.get("label", model),
        "vision_model": model,
        "vision": True,
        "free": bool(model_info.get("free")),
        "effort": main.get("effort", ""),
        "configured": configured,
    }


def vision_settings_state() -> dict:
    config = get_vision_config()
    provider = VISION_PROVIDERS_BY_ID.get(config["provider"]) or {}
    main = get_ai_config()
    return {
        "provider": config["provider"],
        "provider_label": config["label"],
        "model": config["model"],
        "model_label": config.get("model_label", config["model"]),
        "api_key": "",
        "has_key": bool(config["api_key"]),
        "api_key_masked": mask_key(config["api_key"]),
        "key_source": config["key_source"],
        "key_required": provider.get("key_required", True),
        "docs_url": provider.get("docs_url", ""),
        "key_hint": provider.get("key_hint", "API-ключ"),
        "base_url": config["base_url"],
        "free": config.get("free", False),
        "configured": config["configured"],
        "same_as_main_provider": config["provider"] == main["provider"],
        "providers": vision_providers_catalog(),
    }


def update_vision_settings(payload: dict[str, Any]) -> dict:
    current = get_vision_config()
    provider_id = str(payload.get("provider") or current["provider"]).strip().lower()
    if provider_id not in VISION_PROVIDERS_BY_ID:
        raise ValueError("Провайдер не поддерживает анализ изображений: " + provider_id)
    provider = VISION_PROVIDERS_BY_ID[provider_id]
    provider_changed = provider_id != current["provider"]
    if payload.get("provider") is not None:
        _save_setting("vision_provider", provider_id)

    valid_models = {m["id"] for m in _vision_models(provider)}
    raw_model = str(payload.get("model") or "").strip()
    if raw_model:
        raw_model = raw_model.replace(" · FREE", "").strip()
        if raw_model in valid_models:
            model = raw_model
        else:
            model = next(
                (m["id"] for m in _vision_models(provider) if m.get("label") == raw_model),
                "",
            )
            if not model:
                raise ValueError(
                    "Модель не поддерживает анализ изображений: " + raw_model
                )
    else:
        model = _default_vision_model(provider)
    _save_setting("vision_model", model)

    new_key_saved = False
    if payload.get("clear_api_key"):
        _save_setting("vision_api_key", "")
    elif "api_key" in payload and payload.get("api_key") is not None:
        raw_key = str(payload["api_key"]).strip().strip("\"'")
        raw_key = "".join(raw_key.split())
        masked = mask_key(current["api_key"])
        if raw_key and raw_key != masked and "****" not in raw_key:
            _save_setting("vision_api_key", raw_key)
            new_key_saved = True
    if provider_changed and not new_key_saved and not payload.get("clear_api_key"):
        _save_setting("vision_api_key", "")
    if "base_url" in payload and payload.get("base_url") is not None:
        _save_setting("vision_base_url", str(payload["base_url"]).strip())
    return vision_settings_state()


async def test_vision_connection() -> dict:
    config = get_vision_config()
    provider = VISION_PROVIDERS_BY_ID.get(config["provider"]) or get_provider(config["provider"])
    if not config.get("api_key") and provider.get("key_required", True):
        raise ValueError(
            f"Не указан API-ключ для Vision ({provider['label']}). "
            "Откройте НАСТРОЙКИ → VISION · АНАЛИЗ СКРИНШОТОВ и сохраните ключ."
        )
    models = await fetch_provider_models(config)
    return {
        "ok": True,
        "provider": provider["id"],
        "provider_label": provider["label"],
        "model": config["model"],
        "models_count": len(models),
        "message": (
            f"Vision-подключение к {provider['label']} установлено. "
            f"Модель: {config['model']}. Доступно моделей: {len(models)}."
        ),
    }
