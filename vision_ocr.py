"""
OCR по изображению через Yandex Cloud Vision API (batchAnalyze, TEXT_DETECTION).
Документация: https://cloud.yandex.ru/docs/vision/concepts/ocr/
Авторизация: Api-Key (тот же YC_API_KEY, что и для AI Studio).
"""
from __future__ import annotations

import base64
import json
from typing import Optional

VISION_URL = "https://vision.api.cloud.yandex.net/vision/v1/batchAnalyze"


def ocr_image(image_bytes: bytes, api_key: str) -> Optional[str]:
    """
    Распознать текст на изображении. Возвращает объединённый текст или None при ошибке.
    """
    if not api_key or not image_bytes:
        return None
    payload = {
        "analyze_specs": [
            {
                "content": base64.b64encode(image_bytes).decode("ascii"),
                "features": [
                    {
                        "type": "TEXT_DETECTION",
                        "text_detection_config": {"language_codes": ["ru", "en"]},
                    }
                ],
            }
        ]
    }
    try:
        import urllib.request

        req = urllib.request.Request(
            VISION_URL,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Api-Key {api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode())
    except Exception:
        return None
    return _extract_text_from_vision_response(data)


def _extract_text_from_vision_response(data: dict) -> Optional[str]:
    """Достать весь распознанный текст из ответа batchAnalyze."""
    try:
        results = data.get("results") or []
        if not results:
            return None
        first = results[0].get("results") or []
        if not first:
            return None
        td = first[0].get("textDetection") or {}
        pages = td.get("pages") or []
        parts = []
        for page in pages:
            for block in page.get("blocks") or []:
                for line in block.get("lines") or []:
                    for word in line.get("words") or []:
                        t = word.get("text") or ""
                        if t:
                            parts.append(t)
        return " ".join(parts).strip() or None
    except (KeyError, IndexError, TypeError):
        return None
