"""Хранение thread_id и clinic_card_id для каждого пользователя."""
import sqlite3
from pathlib import Path
from typing import Optional

DB_PATH = Path(__file__).with_name("bot_state.sqlite3")


def init_db() -> None:
    with sqlite3.connect(DB_PATH) as con:
        con.execute(
            """
            CREATE TABLE IF NOT EXISTS user_state (
                user_id INTEGER PRIMARY KEY,
                assistant_thread_id TEXT,
                clinic_card_id TEXT
            )
            """
        )
        con.commit()
        # Миграция: добавить колонку, если её ещё нет
        try:
            con.execute("ALTER TABLE user_state ADD COLUMN clinic_card_id TEXT")
            con.commit()
        except sqlite3.OperationalError:
            pass


def get_thread_id(user_id: int) -> Optional[str]:
    with sqlite3.connect(DB_PATH) as con:
        cur = con.execute(
            "SELECT assistant_thread_id FROM user_state WHERE user_id = ?",
            (user_id,),
        )
        row = cur.fetchone()
    return row[0] if row and row[0] else None


def set_thread_id(user_id: int, thread_id: str) -> None:
    with sqlite3.connect(DB_PATH) as con:
        con.execute(
            """
            INSERT INTO user_state (user_id, assistant_thread_id, clinic_card_id)
            VALUES (?, ?, NULL)
            ON CONFLICT(user_id) DO UPDATE SET assistant_thread_id = excluded.assistant_thread_id
            """,
            (user_id, thread_id),
        )
        con.commit()


def get_card_id(user_id: int) -> Optional[str]:
    with sqlite3.connect(DB_PATH) as con:
        cur = con.execute(
            "SELECT clinic_card_id FROM user_state WHERE user_id = ?",
            (user_id,),
        )
        row = cur.fetchone()
    return row[0] if row and row[0] else None


def set_card_id(user_id: int, card_id: str) -> None:
    with sqlite3.connect(DB_PATH) as con:
        cur = con.execute(
            "UPDATE user_state SET clinic_card_id = ? WHERE user_id = ?",
            (card_id, user_id),
        )
        if cur.rowcount == 0:
            con.execute(
                "INSERT INTO user_state (user_id, assistant_thread_id, clinic_card_id) VALUES (?, NULL, ?)",
                (user_id, card_id),
            )
        con.commit()


def clear_user(user_id: int) -> None:
    with sqlite3.connect(DB_PATH) as con:
        con.execute("DELETE FROM user_state WHERE user_id = ?", (user_id,))
        con.commit()
