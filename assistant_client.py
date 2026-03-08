"""
Работа с Assistants API и базой знаний (Search Index).
По документации Yandex AI Studio и выводам из test_assistants_api.py.
"""
from __future__ import annotations

import time
from typing import Optional

from config import Config

# Повторы при сбоях со стороны API (таймаут, 5xx, временная недоступность)
MAX_ATTEMPTS = 3
RETRY_DELAY_SEC = 2


def _sdk(cfg: Config):
    from yandex_ai_studio_sdk import AIStudio
    auth = cfg.iam_token or cfg.api_key
    if not auth or not cfg.folder_id:
        raise ValueError("Нужны YC_FOLDER_ID и YC_API_KEY или YC_IAM_TOKEN")
    return AIStudio(folder_id=cfg.folder_id, auth=auth)


_assistant_cache: dict = {}  # (folder_id, index_id or "") -> assistant


def _is_likely_transient(error_message: str) -> bool:
    """Ошибки, которые часто проходят при повторе (Яндекс, сеть)."""
    s = (error_message or "").lower()
    return (
        "locked" in s
        or "timeout" in s
        or "timed out" in s
        or "unavailable" in s
        or "503" in s
        or "502" in s
        or "429" in s
        or "connection" in s
        or "reset" in s
    )


def _get_or_create_assistant(cfg: Config, sdk):
    """Один ассистент с базой знаний (search_index). Создаётся один раз, кэшируется."""
    key = (cfg.folder_id, cfg.search_index_id or "")
    if key not in _assistant_cache:
        tools = []
        if cfg.search_index_id:
            tools.append(sdk.tools.search_index(indexes=[cfg.search_index_id], max_num_results=5))
        _assistant_cache[key] = sdk.assistants.create(
            model=cfg.model,
            instruction=cfg.instruction,
            temperature=0.2,
            max_tokens=1200,
            tools=tools if tools else None,
        )
    return _assistant_cache[key]


def ask(
    cfg: Config,
    user_id: int,
    user_text: str,
    get_thread_id,
    set_thread_id,
) -> str:
    """
    Отправить сообщение ассистенту в треде пользователя, вернуть ответ.
    История хранится в треде на стороне API.
    """
    sdk = _sdk(cfg)
    assistant = _get_or_create_assistant(cfg, sdk)
    thread_id = get_thread_id(user_id)
    if not thread_id:
        thread = sdk.threads.create()
        set_thread_id(user_id, thread.id)
        thread_id = thread.id
    else:
        try:
            thread = sdk.threads.get(thread_id)
        except Exception:
            # Тред удалён или недоступен на стороне API — создаём новый и сохраняем
            thread = sdk.threads.create()
            set_thread_id(user_id, thread.id)
            thread_id = thread.id
    thread.write(user_text)
    last_error: Optional[str] = None
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            run = assistant.run(thread, timeout=90)
            run.wait(timeout=90)
            result = run.get_result(timeout=30)
            if result.is_failed:
                last_error = result.error or "неизвестная"
                # Повторяем при ошибках, похожих на временные (locked, timeout, unavailable)
                if attempt < MAX_ATTEMPTS and _is_likely_transient(last_error):
                    time.sleep(RETRY_DELAY_SEC * attempt)
                    continue
                return f"Ошибка: {last_error}"
            return (result.text or "").strip() or "Не удалось получить ответ."
        except Exception as e:
            last_error = str(e)
            if attempt < MAX_ATTEMPTS and _is_likely_transient(last_error):
                time.sleep(RETRY_DELAY_SEC * attempt)
                continue
            raise
    return f"Ошибка: {last_error or 'неизвестная'}"


def resolve_search_index_id(cfg: Config) -> Optional[str]:
    """Если search_index_id не задан в .env — взять первый индекс из каталога."""
    if cfg.search_index_id:
        return cfg.search_index_id
    try:
        sdk = _sdk(cfg)
        indexes = list(sdk.search_indexes.list(page_size=1))
        return indexes[0].id if indexes else None
    except Exception:
        return None
