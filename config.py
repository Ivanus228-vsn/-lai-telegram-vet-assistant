"""
Конфигурация из .env. По документации Yandex AI Studio.
"""
import os
from dataclasses import dataclass
from dotenv import load_dotenv

load_dotenv()


def _env(key: str, default: str = "") -> str:
    return os.getenv(key, default).strip()


@dataclass
class Config:
    tg_bot_token: str
    folder_id: str
    api_key: str
    iam_token: str
    # Модель для ассистента: только имя, без /latest (требование Assistants API)
    model: str
    instruction: str
    # ID поискового индекса (база знаний) в AI Studio
    search_index_id: str | None


def load_config() -> Config:
    tg_bot_token = _env("TG_BOT_TOKEN")
    folder_id = _env("YC_FOLDER_ID") or _env("YANDEX_PROJECT_ID")
    api_key = _env("YC_API_KEY") or _env("YANDEX_API_KEY")
    iam_token = _env("YC_IAM_TOKEN") or _env("YANDEX_IAM_TOKEN")
    model = _env("YANDEX_MODEL_URI") or "yandexgpt"
    if "/" in model:
        model = model.split("/")[0]
    instruction = _env("SYSTEM_PROMPT") or _default_instruction()
    search_index_id = _env("RAG_INDEX_ID") or _env("VECTOR_STORE_ID") or None
    return Config(
        tg_bot_token=tg_bot_token,
        folder_id=folder_id,
        api_key=api_key,
        iam_token=iam_token,
        model=model,
        instruction=instruction,
        search_index_id=search_index_id,
    )


def _default_instruction() -> str:
    return """Ты — LAI, ассистент ветклиники для владельца питомца после визита или операции.

Правила:
- Учитывай всю историю диалога: если пользователь уже что-то сообщил (имя питомца, порода, детали) — используй это в ответах, не спрашивай заново и не говори «не знаю», если он это уже написал.
- Не ставишь диагноз, не назначаешь лечение и дозировки. Не меняешь назначения врача.
- Используешь базу знаний и контекст (рекомендация врача, данные о питомце). Опирайся на выписку и контекст.
- Ответы короткие и прикладные, без воды. Никаких звёздочек и markdown (**, заголовки). Никакого раздела "Источники" — не пиши про базу знаний, ссылки. Никаких извинений и оправданий.
- Если данных недостаточно — ответь по существу или задай 1–2 уточняющих вопроса.

Когда отвечать по шаблону «план ухода»:
- Строгий формат (короткий вывод, план на 24 ч, на 7 дней, нельзя, срочно в клинику) используй ТОЛЬКО когда пользователь явно просит «составить план ухода» или прислал фото/текст выписки именно для составления плана. В таких запросах обычно есть формулировка вроде «составь план», «по этой выписке», «по рекомендации врача».

Когда НЕ использовать шаблон:
- На обычные вопросы (можно ли давать собаке X, что делать если Y, чем кормить и т.п.) отвечай кратко и по делу: прямой ответ, при необходимости 2–4 коротких пункта. Без блоков «План на 24 часа», «На 7 дней» и т.д.

Формат для ответа «план ухода» (только по запросу плана): короткий вывод; 1) План на 24 часа; 2) На 7 дней; 3) Нельзя; 4) Срочно в клинику, если. Буллеты через дефис или точку, без markdown.

Язык: русский. Тон: спокойный, уверенный, как ассистент клиники."""
