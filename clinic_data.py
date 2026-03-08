"""
Данные клиники: загрузка CSV в память при старте, поиск по card_id.
Файлы: data/clinic_registry.csv, data/clinic_last_visit.csv.
"""
from __future__ import annotations

import csv
from pathlib import Path
from typing import Optional

DATA_DIR = Path(__file__).resolve().parent / "data"
REGISTRY_PATH = DATA_DIR / "clinic_registry.csv"
LAST_VISIT_PATH = DATA_DIR / "clinic_last_visit.csv"

# После load_clinic_data(): по card_id (нормализованному)
_registry_by_card: dict[str, dict] = {}
_last_visit_by_card: dict[str, dict] = {}
_loaded = False


def _norm_card_id(raw: str) -> str:
    return (raw or "").strip()


def load_clinic_data() -> None:
    """Загрузить оба CSV в память. Вызывать при старте бота."""
    global _loaded, _registry_by_card, _last_visit_by_card
    _registry_by_card.clear()
    _last_visit_by_card.clear()
    if not REGISTRY_PATH.exists():
        _loaded = True  # не вызывать load_clinic_data() в цикл из ensure_loaded()
        return
    with open(REGISTRY_PATH, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            cid = _norm_card_id(row.get("card_id", ""))
            if cid:
                _registry_by_card[cid] = row
    if LAST_VISIT_PATH.exists():
        with open(LAST_VISIT_PATH, encoding="utf-8") as f:
            for row in csv.DictReader(f):
                cid = _norm_card_id(row.get("card_id", ""))
                if cid:
                    _last_visit_by_card[cid] = row
    _loaded = True


def ensure_loaded() -> None:
    if not _loaded:
        load_clinic_data()


def get_registry(card_id: str) -> Optional[dict]:
    ensure_loaded()
    return _registry_by_card.get(_norm_card_id(card_id))


def get_last_visit(card_id: str) -> Optional[dict]:
    ensure_loaded()
    return _last_visit_by_card.get(_norm_card_id(card_id))


def get_card_info(card_id: str) -> Optional[dict]:
    """
    Объединённые данные по карте: registry + last_visit.
    Ключи: clinic_name, pet_name, species, breed, sex, age_years, weight_kg, owner_name,
           last_visit_date, reason, exam_result, treatment_recommendation, protocol_link.
    """
    reg = get_registry(card_id)
    last = get_last_visit(card_id)
    if not reg:
        return None
    out = dict(reg)
    if last:
        out.update(last)
    return out
