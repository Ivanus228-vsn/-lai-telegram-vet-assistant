#!/usr/bin/env python3
"""
Скрипт один раз: из pets.csv и appointment.csv (из Downloads или data/)
собрать data/clinic_registry.csv и data/clinic_last_visit.csv.
Запуск: из корня проекта: python scripts/build_clinic_csv.py

Пол/возраст/вес: берутся из pets.csv, если есть колонки sex, age_years, weight_kg (или age, weight).
Вес дополнительно извлекается из итога осмотра приёма (например "вес 4.2 кг").
"""
import csv
import re
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
PETS_PATHS = [DATA_DIR / "pets.csv", Path.home() / "Downloads" / "pets.csv"]
APPT_PATHS = [DATA_DIR / "appointment.csv", Path.home() / "Downloads" / "appointment.csv"]


def find_path(paths):
    for p in paths:
        if p.exists():
            return p
    return None


def _weight_from_exam(text: str) -> str:
    """Извлечь вес из текста осмотра, например 'вес 4.2 кг' -> '4.2'."""
    if not text:
        return ""
    m = re.search(r"вес\s*(\d+(?:[.,]\d+)?)\s*кг", text, re.I)
    if m:
        return m.group(1).replace(",", ".")
    return ""


def main():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    pets_path = find_path(PETS_PATHS)
    appt_path = find_path(APPT_PATHS)
    if not pets_path:
        print("Не найден pets.csv (положи в data/ или Downloads)")
        return
    if not appt_path:
        print("Не найден appointment.csv (положи в data/ или Downloads)")
        return

    # Последний приём по pet_id для извлечения веса из осмотра
    with open(appt_path, encoding="utf-8") as f:
        appts = list(csv.DictReader(f))
    weight_by_pet_id = {}
    for a in appts:
        pid = a.get("pet_id")
        if not pid:
            continue
        w = _weight_from_exam(a.get("examination_results", ""))
        if w:
            weight_by_pet_id[pid] = w

    # clinic_registry: card_id, clinic_name, pet_name, species, breed, sex, age_years, weight_kg, owner_name
    registry_path = DATA_DIR / "clinic_registry.csv"
    with open(pets_path, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    with open(registry_path, "w", encoding="utf-8", newline="") as out:
        w = csv.writer(out)
        w.writerow(["card_id", "clinic_name", "pet_name", "species", "breed", "sex", "age_years", "weight_kg", "owner_name"])
        for r in rows:
            card_id = f"A-{r['id']}"
            sex = (r.get("sex") or r.get("gender") or "—").strip() or "—"
            age = (r.get("age_years") or r.get("age") or "—").strip() or "—"
            weight = (r.get("weight_kg") or r.get("weight") or "").strip()
            if not weight and r["id"] in weight_by_pet_id:
                weight = weight_by_pet_id[r["id"]]
            weight = weight or "—"
            w.writerow([
                card_id,
                "Клиника Мой питомец",
                r["name"],
                r["species"],
                r["breed"],
                sex,
                age,
                weight,
                r["owner_name"],
            ])
    print(f"Записано {registry_path}, строк: {len(rows)}")

    # clinic_last_visit: card_id, last_visit_date, reason, exam_result, treatment_recommendation, protocol_link
    last_path = DATA_DIR / "clinic_last_visit.csv"
    with open(last_path, "w", encoding="utf-8", newline="") as out:
        w = csv.writer(out)
        w.writerow(["card_id", "last_visit_date", "reason", "exam_result", "treatment_recommendation", "protocol_link"])
        for r in appts:
            card_id = f"A-{r['pet_id']}"
            w.writerow([
                card_id,
                r["appointment_date"],
                r["reason"],
                r["examination_results"],
                r["recommendations"],
                r.get("protocol_link", ""),
            ])
    print(f"Записано {last_path}, строк: {len(appts)}")
    print("Готово. Запусти бота — данные подхватятся из data/.")


if __name__ == "__main__":
    main()
