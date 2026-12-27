"""
Клиент ИИ-чата сайта. Работает с любым сервисом, совместимым с OpenAI Chat Completions.

По умолчанию — Mistral (бесплатный план Experiment, доступен с сервера в РФ).
Настройки в .env:
    AI_API_KEY   — ключ сервиса (обязательно)
    AI_API_BASE  — адрес API, по умолчанию https://api.mistral.ai/v1
    AI_MODEL     — модель, по умолчанию mistral-small-latest

Чтобы перейти на другой сервис (например, Cloudflare Workers AI), достаточно поменять
эти три переменные и перезапустить бэкенд.
"""
import os

import requests

DEFAULT_BASE = "https://api.mistral.ai/v1"
DEFAULT_MODEL = "mistral-small-latest"
TIMEOUT = 60
# Запас, чтобы короткий ответ не обрывался на полуслове: у Cloudflare без этого всего 256 токенов.
# Саму краткость задаёт системный промпт, а не этот предел.
MAX_TOKENS = 600


class AINotConfigured(Exception):
    pass


class AIServiceError(Exception):
    pass


def ask(system_prompt, user_prompt, temperature=0.3):
    api_key = os.environ.get("AI_API_KEY", "").strip()
    if not api_key:
        raise AINotConfigured("AI_API_KEY не задан")
    base = os.environ.get("AI_API_BASE", "").strip() or DEFAULT_BASE
    model = os.environ.get("AI_MODEL", "").strip() or DEFAULT_MODEL

    resp = requests.post(
        f"{base.rstrip('/')}/chat/completions",
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        json={
            "model": model,
            "temperature": temperature,
            "max_tokens": MAX_TOKENS,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        },
        timeout=TIMEOUT,
    )
    if resp.status_code != 200:
        # В лог — код и начало ответа сервиса, без ключа
        raise AIServiceError(f"{resp.status_code}: {resp.text[:300]}")
    try:
        return resp.json()["choices"][0]["message"]["content"].strip()
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise AIServiceError(f"Неожиданный ответ сервиса: {resp.text[:300]}") from exc
