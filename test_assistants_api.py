#!/usr/bin/env python3
"""
Проверка доступа к Assistants API через терминал.
Запуск: python test_assistants_api.py
Читает .env (YC_FOLDER_ID, YC_API_KEY или YC_IAM_TOKEN).
"""
import os
import sys
from dotenv import load_dotenv

load_dotenv()

def main():
    folder_id = os.getenv("YC_FOLDER_ID") or os.getenv("YANDEX_PROJECT_ID", "").strip()
    api_key = os.getenv("YC_API_KEY") or os.getenv("YANDEX_API_KEY", "").strip()
    iam_token = os.getenv("YC_IAM_TOKEN") or os.getenv("YANDEX_IAM_TOKEN", "").strip()
    auth = iam_token or api_key

    if not folder_id:
        print("Ошибка: задай YC_FOLDER_ID (или YANDEX_PROJECT_ID) в .env")
        sys.exit(1)
    if not auth:
        print("Ошибка: задай YC_API_KEY или YC_IAM_TOKEN (или YANDEX_*) в .env")
        sys.exit(1)

    print("Подключение к Yandex AI Studio (folder_id, auth из .env)...")
    print("Проверяем Assistants API (агенты, треды)...\n")

    try:
        from yandex_ai_studio_sdk import AIStudio
    except ImportError:
        print("Ошибка: установи SDK: pip install yandex-ai-studio-sdk")
        sys.exit(1)

    sdk = AIStudio(folder_id=folder_id, auth=auth)

    # 1) Список ассистентов — обращается к Assistants API
    print("1. Вызов sdk.assistants.list() ...")
    try:
        assistants = list(sdk.assistants.list(page_size=5))
        print(f"   OK. Найдено ассистентов: {len(assistants)}")
        for a in assistants[:3]:
            print(f"   — id: {a.id}, name: {getattr(a, 'name', '')}")
    except Exception as e:
        print(f"   Ошибка: {type(e).__name__}: {e}")
        # Часто 404 приходит обёрнутым в gRPC/HTTP
        if "404" in str(e) or "Not Found" in str(e) or "responses" in str(e).lower():
            print("   Похоже на 404: Assistants API недоступен для этого каталога или endpoint не найден.")

    # 2) Создание треда — тоже Assistants API
    print("\n2. Вызов sdk.threads.create() ...")
    try:
        thread = sdk.threads.create()
        print(f"   OK. Создан тред id: {thread.id}")
    except Exception as e:
        print(f"   Ошибка: {type(e).__name__}: {e}")

    # 3) Для сравнения — chat completions (должен работать)
    print("\n3. Вызов sdk.chat.completions (проверка, что чат доступен) ...")
    try:
        model_uri = os.getenv("YANDEX_MODEL_URI") or os.getenv("YC_MODEL_URI") or "yandexgpt/latest"
        model = sdk.chat.completions(model_uri).configure(max_tokens=10)
        result = model.run("Скажи одно слово: привет", timeout=15)
        text = result.choices[0].content if result.choices else ""
        print(f"   OK. Ответ модели: {text[:50]!r}...")
    except Exception as e:
        print(f"   Ошибка: {type(e).__name__}: {e}")

    # 4) Полный цикл: ассистент без инструментов → тред → сообщение → run
    print("\n4. Полный цикл: создать ассистента (без базы знаний), тред, написать сообщение, run() ...")
    try:
        # Assistants API жёстко требует формат: gpt://folder/model/version — без дублирования version
        model_name = "yandexgpt"  # без /latest, SDK сам подставит version
        assistant = sdk.assistants.create(
            model=model_name,
            instruction="Ты помощник. Отвечай одним словом.",
            temperature=0.1,
            max_tokens=20,
        )
        thread = sdk.threads.create()
        thread.write("Скажи привет")
        run = assistant.run(thread, timeout=60)
        run.wait(timeout=60)
        result = run.get_result(timeout=30)
        if result.is_failed:
            print(f"   Run завершился с ошибкой: {result.error}")
        else:
            print(f"   OK. Ответ ассистента: {result.text[:80]!r}...")
    except Exception as e:
        print(f"   Ошибка: {type(e).__name__}: {e}")
        if "404" in str(e) or "Not Found" in str(e):
            print("   Это 404 — возможно, run() ходит на другой endpoint (например /v1/responses), который недоступен.")

    # 5) База знаний: список индексов + ассистент с search_index и один запрос
    print("\n5. База знаний (Search Index) ...")
    index_id = (
        os.getenv("RAG_INDEX_ID") or os.getenv("VECTOR_STORE_ID") or os.getenv("SEARCH_INDEX_ID", "")
    ).strip()

    try:
        indexes_list = list(sdk.search_indexes.list(page_size=10))
        print(f"   Найдено поисковых индексов в каталоге: {len(indexes_list)}")
        if indexes_list:
            for idx in indexes_list[:3]:
                print(f"   — id: {idx.id}, name: {getattr(idx, 'name', '')}")
            if not index_id:
                index_id = indexes_list[0].id
                print(f"   Для теста берём первый индекс: {index_id}")
    except Exception as e:
        print(f"   Ошибка при списке индексов: {type(e).__name__}: {e}")
        indexes_list = []

    if index_id:
        print(f"\n   Создаём ассистента с базой знаний (index_id={index_id}), задаём вопрос, run() ...")
        try:
            tool = sdk.tools.search_index(indexes=[index_id], max_num_results=5)
            assistant = sdk.assistants.create(
                model="yandexgpt",
                instruction="Отвечай на вопрос, опираясь только на базу знаний. Если в базе нет ответа — скажи «В базе нет информации».",
                temperature=0.2,
                max_tokens=200,
                tools=[tool],
            )
            thread = sdk.threads.create()
            test_question = os.getenv("TEST_KB_QUESTION", "Что ты знаешь по теме этой базы? Кратко.")
            thread.write(test_question)
            run = assistant.run(thread, timeout=90)
            run.wait(timeout=90)
            result = run.get_result(timeout=30)
            if result.is_failed:
                print(f"   Ошибка run: {result.error}")
            else:
                print(f"   Вопрос: {test_question}")
                print(f"   Ответ (база знаний): {result.text[:300]!r}...")
                print("   Подключение к базе знаний через Assistants API работает.")
        except Exception as e:
            print(f"   Ошибка: {type(e).__name__}: {e}")
    else:
        print("   Чтобы проверить базу знаний: создай поисковый индекс в AI Studio (база знаний),")
        print("   положи в .env RAG_INDEX_ID=<id индекса> и перезапусти скрипт.")

    print("\nГотово.")

if __name__ == "__main__":
    main()
