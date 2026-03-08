import asyncio
from config import load_config
from tg_bot import run_bot
from assistant_client import resolve_search_index_id


def main():
    cfg = load_config()
    token = (cfg.tg_bot_token or "").strip()
    if not token:
        raise SystemExit("Задай TG_BOT_TOKEN в .env")
    if ":" not in token or len(token) < 40:
        raise SystemExit("TG_BOT_TOKEN неверный. Получи токен у @BotFather.")
    if not cfg.folder_id:
        raise SystemExit("Задай YC_FOLDER_ID в .env")
    if not cfg.iam_token and not cfg.api_key:
        raise SystemExit("Задай YC_API_KEY или YC_IAM_TOKEN в .env")

    # База знаний: из .env или первый индекс в каталоге
    if not cfg.search_index_id:
        cfg.search_index_id = resolve_search_index_id(cfg)
    if not cfg.search_index_id:
        print("Предупреждение: RAG_INDEX_ID не задан и в каталоге нет индексов. Бот будет без базы знаний.")

    asyncio.run(run_bot(cfg))


if __name__ == "__main__":
    main()
