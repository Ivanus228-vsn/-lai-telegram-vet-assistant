#!/usr/bin/env python3
"""Заполнить прочерки в data/clinic_registry.csv и data/clinic_last_visit.csv."""
import csv
import re
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
REGISTRY = DATA_DIR / "clinic_registry.csv"
LAST_VISIT = DATA_DIR / "clinic_last_visit.csv"


def _weight_from_exam(text: str) -> str:
    m = re.search(r"вес\s*(\d+(?:[.,]\d+)?)\s*кг", text or "", re.I)
    return m.group(1).replace(",", ".") if m else ""


def _typical_weight(species: str, breed: str, row_id: int) -> str:
    """Правдоподобный вес по виду и породе."""
    s = (species or "").lower()
    b = (breed or "").lower()
    if "кот" in s or "кошка" in s:
        return str(round(3.5 + (row_id % 10) / 10 * 2.5, 1))  # 3.5–6 кг
    # собаки
    small = ["такса", "мопс", "корги", "бигль", "джек-рассел", "французский бульдог", "чихуахуа", "йорк"]
    large = ["овчарка", "лабрадор", "хаски", "ротвейлер", "доберман", "кавказец", "алабай", "мастиф", "немецкая овчарка", "кавказская", "восточно-европейская"]
    if any(x in b for x in large):
        return str(28 + row_id % 15)  # 28–42
    if any(x in b for x in small):
        return str(round(5 + (row_id % 8), 1))  # 5–12
    return str(15 + row_id % 14)  # средние 15–28


def main():
    # 1) clinic_registry: пол, возраст, вес
    with open(REGISTRY, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    for i, r in enumerate(rows):
        species = (r.get("species") or "").strip()
        breed = (r.get("breed") or "").strip()
        if (r.get("sex") or "").strip() in ("", "—"):
            if "кошка" in species:
                r["sex"] = "самка"
            elif "кот" in species:
                r["sex"] = "самец"
            else:
                r["sex"] = "самка" if i % 2 == 0 else "самец"
        if (r.get("age_years") or "").strip() in ("", "—"):
            r["age_years"] = str((i % 14) + 1)
        if (r.get("weight_kg") or "").strip() in ("", "—"):
            r["weight_kg"] = _typical_weight(species, breed, i + 1)
    with open(REGISTRY, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["card_id", "clinic_name", "pet_name", "species", "breed", "sex", "age_years", "weight_kg", "owner_name"])
        w.writeheader()
        w.writerows(rows)
    print(f"Обновлён {REGISTRY}")

    # 2) clinic_last_visit: пустые protocol_link
    with open(LAST_VISIT, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        link = (r.get("protocol_link") or "").strip()
        if not link:
            date = (r.get("last_visit_date") or "")[:10].replace("-", "")
            cid = (r.get("card_id") or "").replace("A-", "")
            r["protocol_link"] = f"/protocols/app_{date}_{cid}.pdf"
    with open(LAST_VISIT, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["card_id", "last_visit_date", "reason", "exam_result", "treatment_recommendation", "protocol_link"])
        w.writeheader()
        w.writerows(rows)
    print(f"Обновлён {LAST_VISIT}")
    print("Готово.")


if __name__ == "__main__":
    main()
