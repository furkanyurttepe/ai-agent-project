"""Shared native chat-model setup; retrieval and agent logic stay in the notebooks."""

import os
from pathlib import Path
from typing import Any

import httpx
from dotenv import load_dotenv
from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import BaseMessage
from pydantic import SecretStr

load_dotenv(Path(__file__).resolve().parents[2] / ".env")

PROVIDERS = {
    "groq": ("groq", "openai/gpt-oss-20b"),
    "mistral": ("mistralai", "ministral-14b-latest"),
    "openrouter": ("openrouter", "google/gemma-4-26b-a4b-it:free"),
    "google": ("google_genai", "gemma-4-26b-a4b-it"),
}


# Parameter counts from the gpt-oss model card: mixture of experts, so only part runs per token.
GROQ_MODELS = {"openai/gpt-oss-120b": "117B params (5.1B active)", "openai/gpt-oss-20b": "21B params (3.6B active)"}


def ollama_url() -> str:
    return os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")


def ollama_models() -> dict[str, str]:
    """Local Ollama models and their size; empty when Ollama is not running (e.g. in Docker)."""
    try:
        response = httpx.get(f"{ollama_url()}/api/tags", timeout=1)
        response.raise_for_status()
        models = {}
        for m in sorted(response.json().get("models", []), key=lambda m: m["name"]):
            size = m.get("details", {}).get("parameter_size") or m["name"].rpartition(":")[2].upper()
            models[m["name"]] = f"{size} params"  # Ollama leaves some sizes blank; the tag (e.g. 2b) says it
        return models
    except (httpx.HTTPError, ValueError, KeyError):
        return {}


def create_chat_model(
    *,
    temperature: float = 0,
    max_tokens: int = 1024,
    provider: str | None = None,
    model_name: str | None = None,
) -> BaseChatModel:
    """Select only the requested provider and its own key, without API calls.

    provider and model_name override LLM_PROVIDER and <PROVIDER>_MODEL for one call,
    e.g. a choice made in the interface. "ollama" runs on this computer and needs no key.
    """
    name = (provider or os.getenv("LLM_PROVIDER", "groq")).strip().lower()
    if name == "ollama":
        return init_chat_model(
            model=model_name or os.getenv("OLLAMA_MODEL", "llama3.2:3b"),
            model_provider="ollama",
            base_url=ollama_url(),
            temperature=temperature,
            num_predict=max_tokens,
        )
    if name not in PROVIDERS:
        raise ValueError(f"LLM_PROVIDER must be one of: {', '.join(PROVIDERS)}")
    key = os.getenv(f"{name.upper()}_API_KEY", "").strip()
    if not key:
        raise ValueError(f"Set {name.upper()}_API_KEY in .env for LLM_PROVIDER={name}")
    adapter, default = PROVIDERS[name]
    model = model_name or os.getenv(f"{name.upper()}_MODEL", default)
    options: dict[str, Any] = {}
    if name == "openrouter":
        fallback = os.getenv("OPENROUTER_FALLBACK_MODEL", "openrouter/free").strip()
        options = {
            "model_kwargs": {
                "retries": None,
                "models": [model, fallback] if fallback else None,
            },
            "openrouter_provider": {"require_parameters": True},
        }
    elif name == "google":
        options = {"vertexai": False}
    return init_chat_model(
        model=model,
        model_provider=adapter,
        api_key=SecretStr(key),
        temperature=temperature,
        max_tokens=max_tokens,
        timeout=30000 if name == "openrouter" else 30,
        max_retries=0,
        **options,
    )


def validate_response(message: BaseMessage) -> BaseMessage:
    """Reject incomplete or empty final answers before parsing away metadata."""
    metadata = message.response_metadata  # Ollama reports "done_reason" instead of "finish_reason"
    reason = metadata.get("finish_reason", metadata.get("done_reason"))
    if str(reason).lower() != "stop":
        raise ValueError(f"Incomplete provider response: {reason}")
    if not message.text.strip():
        raise ValueError("The provider returned no answer text")
    return message


def response_text(message: BaseMessage) -> str:
    """Return only visible answer text, never reasoning or other content blocks."""
    return validate_response(message).text
