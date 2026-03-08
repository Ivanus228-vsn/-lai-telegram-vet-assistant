"""
Telegram-бот: клиника (карта + кнопки), фото (OCR → план ухода), свободные вопросы → Assistants API.
"""
from __future__ import annotations

import asyncio
import re
from io import BytesIO

from aiogram import Bot, Dispatcher, F
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.filters import Command

from config import Config
from storage import (
    init_db,
    get_thread_id,
    set_thread_id,
    clear_user,
    get_card_id,
    set_card_id,
)
from assistant_client import ask as assistant_ask
from clinic_data import load_clinic_data, get_card_info
from vision_ocr import ocr_image
from speech_to_text import speech_to_text

# Один запрос на пользователя: тред нельзя использовать в двух run одновременно
_user_locks: dict[int, asyncio.Lock] = {}

# Локальная история диалога (последние реплики), чтобы контекст работал даже если API тред не отдаёт историю
_dialog_context: dict[int, list[tuple[str, str]]] = {}
MAX_CONTEXT_PAIRS = 3


def _lock_for(user_id: int) -> asyncio.Lock:
    if user_id not in _user_locks:
        _user_locks[user_id] = asyncio.Lock()
    return _user_locks[user_id]


def _dialog_context_prefix(user_id: int) -> str:
    """Текст «ранее в диалоге» для подмешивания в запрос к ассистенту."""
    pairs = _dialog_context.get(user_id) or []
    if not pairs:
        return ""
    lines = []
    for user_msg, asst_msg in pairs:
        lines.append(f"Пользователь: {user_msg}")
        lines.append(f"Ассистент: {asst_msg}")
    return "Ранее в диалоге:\n" + "\n".join(lines)


def _dialog_context_append(user_id: int, user_msg: str, assistant_msg: str) -> None:
    """Добавить обмен репликами и обрезать до MAX_CONTEXT_PAIRS."""
    if user_id not in _dialog_context:
        _dialog_context[user_id] = []
    _dialog_context[user_id].append((user_msg, assistant_msg))
    _dialog_context[user_id] = _dialog_context[user_id][-MAX_CONTEXT_PAIRS:]


def _dialog_context_clear(user_id: int) -> None:
    """Очистить историю диалога (при /reset)."""
    _dialog_context.pop(user_id, None)


START_TEXT = """Привет! Я LAI - помощник для владельцев питомцев 🐾

Я умею:

1. Подключить амбулаторную карту через сервис«Мой питомец».
Команда: /clinic <номер амбулаторной карты>

2. Принять фото выписки/рекомендаций
Я распознаю текст и составлю понятный план ухода (что делать, что нельзя, красные флаги).

3. Отвечать на вопросы текстом или голосом

Команды:
• /help — подсказка по возможностям
• /clinic — подключение карты
• /reset — сбросить диалог и привязку к клинике"""

HELP_TEXT = (
    "Я помощник с базой знаний. Можно писать текстом, прислать голосовое или фото выписки.\n"
    "Команды: /start, /clinic <номер карты>, /reset или /restart — сбросить диалог."
)

CLINIC_NO_ARGS = (
    "Чтобы подключить карту питомца из клиники, введи номер амбулаторной карты.\n"
    "Пример: /clinic A-10452\n"
    "Номер карты можно взять в клинике или в выписке."
)


def _recommendation_short(text: str, max_lines: int = 4) -> str:
    lines = [s.strip() for s in (text or "").splitlines() if s.strip()]
    return "\n".join(lines[:max_lines]) if lines else "—"


def _format_plan_context(info: dict) -> str:
    """Текст для контекста «план ухода»: питомец, приём, рекомендация врача."""
    return (
        f"Питомец: {info.get('pet_name', '—')}, {info.get('species', '—')}, порода {info.get('breed', '—')}.\n"
        f"Последний приём: {info.get('last_visit_date', '—')}.\n"
        f"Причина визита: {info.get('reason', '—')}.\n"
        f"Итог осмотра: {info.get('exam_result', '—')}.\n"
        f"Рекомендация врача: {info.get('treatment_recommendation', '—')}"
    )


def _format_card(info: dict) -> str:
    rec = (info.get("treatment_recommendation") or "").strip()
    short = _recommendation_short(rec, 4)
    sex = (info.get("sex") or "").strip() or "—"
    age = (info.get("age_years") or "").strip() or "—"
    weight = (info.get("weight_kg") or "").strip() or "—"
    if sex == "—" and age == "—" and weight == "—":
        sex_age_weight_line = "Пол/Возраст/Вес: не указаны в карте"
    else:
        sex_age_weight_line = f"Пол/Возраст/Вес: {sex}, {age} лет, {weight} кг"
    return (
        "✅ Клиника подключена: {clinic_name}\n"
        "Питомец: {pet_name}, {species}, {breed}\n"
        "{sex_age_weight_line}\n"
        "Владелец: {owner_name}\n"
        "Последний приём: {last_visit_date}\n"
        "Причина: {reason}\n"
        "Итог осмотра: {exam_result}\n"
        "Рекомендация врача (кратко):\n{short_rec}\n"
        "Protocol: {protocol_link}"
    ).format(
        clinic_name=info.get("clinic_name", "—"),
        pet_name=info.get("pet_name", "—"),
        species=info.get("species", "—"),
        breed=info.get("breed", "—"),
        sex_age_weight_line=sex_age_weight_line,
        owner_name=info.get("owner_name", "—"),
        last_visit_date=info.get("last_visit_date", "—"),
        reason=info.get("reason", "—"),
        exam_result=(info.get("exam_result") or "—")[:500],
        short_rec=short or "—",
        protocol_link=info.get("protocol_link") or "—",
    )


def _clinic_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="Составить план ухода", callback_data="plan"),
            InlineKeyboardButton(text="Поставить напоминания", callback_data="reminders"),
        ],
        [InlineKeyboardButton(text="Показать рекомендации врача полностью", callback_data="full_rec")],
    ])


def register_handlers(dp: Dispatcher, cfg: Config) -> None:
    @dp.message(Command("start"))
    async def cmd_start(message: Message) -> None:
        await message.answer(START_TEXT)

    @dp.message(Command("help"))
    async def cmd_help(message: Message) -> None:
        await message.answer(HELP_TEXT)

    @dp.message(Command("reset"))
    @dp.message(Command("restart"))
    async def cmd_reset(message: Message) -> None:
        if message.from_user:
            user_id = message.from_user.id
            clear_user(user_id)
            _dialog_context_clear(user_id)
            await message.answer("Диалог и привязка к клинике сброшены.")

    @dp.message(Command("clinic"))
    async def cmd_clinic(message: Message) -> None:
        if not message.from_user:
            return
        text = (message.text or "").strip()
        parts = text.split(maxsplit=1)
        card_id = parts[1].strip() if len(parts) > 1 else ""
        if not card_id:
            await message.answer(CLINIC_NO_ARGS)
            return
        card_id = card_id.strip()
        load_clinic_data()  # перечитываем CSV при каждом /clinic
        info = get_card_info(card_id)
        if not info:
            await message.answer("Карта не найдена.")
            return
        set_card_id(message.from_user.id, card_id)
        await message.answer(_format_card(info), reply_markup=_clinic_keyboard())

    @dp.callback_query(F.data == "plan")
    async def cb_plan(callback: CallbackQuery) -> None:
        await callback.answer()
        if not callback.from_user or not callback.message:
            return
        user_id = callback.from_user.id
        card_id = get_card_id(user_id)
        if not card_id:
            await callback.message.answer("Сначала подключите карту: /clinic <номер карты>")
            return
        info = get_card_info(card_id)
        if not info:
            await callback.message.answer("Данные карты не найдены.")
            return
        rec = (info.get("treatment_recommendation") or "").strip()
        if not rec:
            await callback.message.answer("Рекомендации врача для этой карты не найдены.")
            return
        context = _format_plan_context(info)
        prompt = (
            "Задача: составить план ухода на 7 дней именно для этого питомца и этого приёма. "
            "Опирайся ТОЛЬКО на данные ниже (питомец, причина приёма, итог осмотра, рекомендация врача). "
            "Не подменяй их общими советами по уходу за животными. Если в базе знаний есть материалы по этой теме — используй их как дополнение к рекомендации врача, не заменяя её.\n\n"
            "--- Данные о питомце и приёме ---\n"
            f"{context}\n\n"
            "--- Конец данных ---\n\n"
            "Составь план ухода на 7 дней: что делать по дням; чего избегать; красные флаги (когда срочно к врачу); что является нормой. Упор на рекомендацию врача выше."
        )
        await callback.message.bot.send_chat_action(chat_id=callback.message.chat.id, action="typing")
        try:
            answer = await asyncio.to_thread(
                assistant_ask,
                cfg,
                user_id,
                prompt,
                get_thread_id,
                set_thread_id,
            )
        except Exception as e:
            await callback.message.answer(f"Ошибка: {e!r}")
            return
        await callback.message.answer(answer or "Не удалось получить ответ.")

    @dp.callback_query(F.data == "reminders")
    async def cb_reminders(callback: CallbackQuery) -> None:
        await callback.answer()
        if not callback.from_user or not callback.message:
            return
        user_id = callback.from_user.id
        card_id = get_card_id(user_id)
        if not card_id:
            await callback.message.answer("Сначала подключите карту: /clinic <номер карты>")
            return
        info = get_card_info(card_id)
        rec = (info.get("treatment_recommendation") or "").strip() if info else ""
        reminders = _parse_reminders_from_recommendation(rec)
        if not reminders:
            reminders = [
                "Утро/вечер: контроль шва (если была операция)",
                "Воротник не снимать до снятия швов",
                "Контрольный осмотр в клинике по назначению врача",
            ]
        # Сохраняем демо-напоминания (в память; при перезапуске пропадут — по ТЗ достаточно демо)
        _reminders_storage[user_id] = reminders
        lines = "\n".join(f"• {r}" for r in reminders)
        await callback.message.answer(f"✅ Напоминания созданы:\n\n{lines}")

    @dp.callback_query(F.data == "full_rec")
    async def cb_full_rec(callback: CallbackQuery) -> None:
        await callback.answer()
        if not callback.from_user or not callback.message:
            return
        card_id = get_card_id(callback.from_user.id)
        if not card_id:
            await callback.message.answer("Сначала подключите карту: /clinic <номер карты>")
            return
        info = get_card_info(card_id)
        rec = (info.get("treatment_recommendation") or "").strip() if info else ""
        if not rec:
            await callback.message.answer("Рекомендации врача для этой карты не найдены.")
            return
        await callback.message.answer("Рекомендация врача (полностью):\n\n" + rec)

    @dp.message(F.photo)
    async def handle_photo(message: Message) -> None:
        """Фото → OCR (Yandex Vision) → текст → ассистент «составь план ухода»."""
        if not message.from_user:
            return
        user_id = message.from_user.id
        photo = message.photo[-1]
        await message.bot.send_chat_action(chat_id=message.chat.id, action="typing")
        try:
            file = await message.bot.get_file(photo.file_id)
            buf = BytesIO()
            await message.bot.download_file(file.file_path, destination=buf)
            image_bytes = buf.getvalue()
        except Exception as e:
            await message.answer(f"Не удалось загрузить фото: {e!r}")
            return
        if not cfg.api_key:
            await message.answer("OCR недоступен: не задан YC_API_KEY (нужен для Yandex Vision).")
            return
        ocr_text = await asyncio.to_thread(ocr_image, image_bytes, cfg.api_key)
        if not (ocr_text and ocr_text.strip()):
            await message.answer(
                "Не удалось распознать текст на фото. Попробуйте другое фото (чёткое, с текстом) или отправьте текст выписки."
            )
            return
        prompt = (
            "Пользователь прислал фото. Текст, распознанный с изображения:\n\n"
            f"{ocr_text.strip()}\n\n"
            "Составь план ухода по этому тексту (как по выписке/рекомендации врача). "
            "Формат: короткий вывод, план на 24 ч, на 7 дней, нельзя, срочно в клинику."
        )
        lock = _lock_for(user_id)
        async with lock:
            try:
                answer = await asyncio.to_thread(
                    assistant_ask,
                    cfg,
                    user_id,
                    prompt,
                    get_thread_id,
                    set_thread_id,
                )
            except Exception as e:
                await message.answer(f"Ошибка: {e!r}")
                return
        await message.answer(answer or "Не удалось получить ответ.")

    @dp.message(F.voice)
    async def handle_voice(message: Message) -> None:
        """Голосовое → SpeechKit STT v1 (аудио в теле запроса) → текст → ассистент."""
        if not message.from_user:
            return
        user_id = message.from_user.id
        voice = message.voice
        await message.bot.send_chat_action(chat_id=message.chat.id, action="typing")
        try:
            file = await message.bot.get_file(voice.file_id)
            buf = BytesIO()
            await message.bot.download_file(file.file_path, destination=buf)
            audio_bytes = buf.getvalue()
        except Exception as e:
            await message.answer(f"Не удалось загрузить голосовое: {e!r}")
            return
        if not cfg.api_key or not cfg.folder_id:
            await message.answer("Распознавание голоса недоступно: задайте YC_API_KEY и YC_FOLDER_ID в .env")
            return
        text = await asyncio.to_thread(
            speech_to_text,
            audio_bytes,
            api_key=cfg.api_key,
            folder_id=cfg.folder_id,
        )
        if not (text and text.strip()):
            await message.answer("Не удалось распознать речь. Попробуйте ещё раз или напишите текстом.")
            return
        user_text = text.strip()
        prefix = _dialog_context_prefix(user_id)
        text_to_send = (prefix + "\n\nТекущий вопрос пользователя: " + user_text) if prefix else user_text
        lock = _lock_for(user_id)
        async with lock:
            await message.bot.send_chat_action(chat_id=message.chat.id, action="typing")
            try:
                answer = await asyncio.to_thread(
                    assistant_ask,
                    cfg,
                    user_id,
                    text_to_send,
                    get_thread_id,
                    set_thread_id,
                )
            except Exception as e:
                await message.answer(f"Ошибка: {e!r}")
                return
        answer_str = answer or "Нет ответа."
        await message.answer(answer_str)
        if answer and answer.strip():
            _dialog_context_append(user_id, user_text, answer.strip())

    @dp.message(F.text)
    async def handle_text(message: Message) -> None:
        if not message.from_user:
            return
        user_id = message.from_user.id
        text = (message.text or "").strip()
        if not text:
            return
        # Не обрабатываем как вопрос к ассистенту команды
        if text.startswith("/"):
            return
        # Подмешиваем последние реплики диалога, чтобы ассистент «помнил» контекст
        prefix = _dialog_context_prefix(user_id)
        text_to_send = (prefix + "\n\nТекущий вопрос пользователя: " + text) if prefix else text
        lock = _lock_for(user_id)
        async with lock:
            await message.bot.send_chat_action(chat_id=message.chat.id, action="typing")
            try:
                answer = await asyncio.to_thread(
                    assistant_ask,
                    cfg,
                    user_id,
                    text_to_send,
                    get_thread_id,
                    set_thread_id,
                )
            except Exception as e:
                await message.answer(f"Ошибка: {e!r}")
                return
            answer_str = answer or "Нет ответа."
            await message.answer(answer_str)
            if answer and answer.strip():
                _dialog_context_append(user_id, text, answer.strip())


# Демо: напоминания в памяти (по ТЗ реальная отправка по времени не обязательна)
_reminders_storage: dict[int, list[str]] = {}


def _parse_reminders_from_recommendation(rec: str) -> list[str]:
    """Вытащить из текста рекомендаций упоминания про приём/частоту или вернуть пустой список."""
    if not rec:
        return []
    out = []
    # Ищем паттерны вроде "N раз в день", "каждые N дней", "N дней подряд"
    for m in re.finditer(r"(\d+)\s*раз\s*(?:в\s*день|в\s*неделю)|(\d+)\s*дн(?:ей|я)\s*(?:подряд|каждый)|каждые\s*(\d+)\s*дн", rec, re.I):
        g = m.group(0)
        if g and g not in out:
            out.append(g.strip())
    # Первая строка часто — главная рекомендация
    first_line = (rec.split("\n")[0] or "").strip()
    if first_line and len(first_line) < 120 and first_line not in out:
        out.insert(0, first_line)
    return out[:5]


async def run_bot(cfg: Config) -> None:
    init_db()
    load_clinic_data()
    bot = Bot(token=cfg.tg_bot_token)
    dp = Dispatcher()
    register_handlers(dp, cfg)
    await dp.start_polling(bot)
