"""
Распознавание речи (голосовое сообщение → текст) через Yandex SpeechKit.
Используется синхронный v1 API (stt:recognize): принимает сырые байты в теле запроса.
longRunningRecognize v2 принимает только URI из Yandex Object Storage.
Формат Telegram voice: OGG Opus — поддерживается (oggopus). Лимит v1: 30 сек, 1 МБ.
"""
from __future__ import annotations

import json
import logging
import urllib.error
import urllib.parse
import urllib.request
from typing import Optional

STT_V1_URL = "https://stt.api.cloud.yandex.net/speech/v1/stt:recognize"
MAX_AUDIO_SIZE_BYTES = 1 * 1024 * 1024  # 1 MB

log = logging.getLogger(__name__)


def speech_to_text(
    audio_bytes: bytes,
    *,
    api_key: str,
    folder_id: str,
    language_code: str = "ru-RU",
) -> Optional[str]:
    """
    Распознать речь из аудио OGG Opus (сырые байты). Синхронный v1 API.
    """
    if not api_key or not folder_id or not audio_bytes:
        return None
    if len(audio_bytes) > MAX_AUDIO_SIZE_BYTES:
        log.warning("SpeechKit v1: audio too large (%s bytes), max 1 MB", len(audio_bytes))
        return None

    params = urllib.parse.urlencode({
        "folderId": folder_id,
        "lang": language_code,
        "format": "oggopus",
    })
    url = f"{STT_V1_URL}?{params}"
    req = urllib.request.Request(
        url,
        data=audio_bytes,
        headers={
            "Authorization": f"Api-Key {api_key}",
            "Content-Type": "application/octet-stream",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        log.warning("SpeechKit stt:recognize HTTP %s: %s", e.code, body)
        return None
    except Exception as e:
        log.warning("SpeechKit stt:recognize failed: %s", e)
        return None

    # v1 ответ: {"result": "распознанный текст"}
    text = (data.get("result") or "").strip()
    return text or None
