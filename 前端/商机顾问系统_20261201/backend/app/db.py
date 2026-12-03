import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

DEFAULT_DB = Path(__file__).resolve().parent.parent / "data" / "chat.db"
DB_PATH = Path(os.getenv("CHAT_DB_PATH", str(DEFAULT_DB)))
DB_PATH.parent.mkdir(parents=True, exist_ok=True)


@contextmanager
def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    with db() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS sessions (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                case_id TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                pinned INTEGER NOT NULL DEFAULT 0,
                unread INTEGER NOT NULL DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS messages (
                id TEXT PRIMARY KEY,
                session_id TEXT NOT NULL,
                role TEXT NOT NULL,
                type TEXT NOT NULL,
                content TEXT,
                payload TEXT,
                client_message_id TEXT,
                created_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_messages_session
                ON messages(session_id, created_at);

            CREATE TABLE IF NOT EXISTS opportunities (
                case_id TEXT PRIMARY KEY,
                display_name TEXT NOT NULL,
                customer TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS visits (
                case_id TEXT NOT NULL,
                seq INTEGER NOT NULL,
                after_visit INTEGER NOT NULL,
                date TEXT NOT NULL,
                stage_before TEXT NOT NULL,
                stage_after TEXT NOT NULL,
                stage_changed INTEGER NOT NULL,
                changes TEXT NOT NULL,
                new_facts TEXT NOT NULL,
                cadence TEXT NOT NULL,
                PRIMARY KEY (case_id, seq)
            );

            CREATE TABLE IF NOT EXISTS snapshots (
                case_id TEXT NOT NULL,
                seq INTEGER NOT NULL,
                snapshot TEXT NOT NULL,
                PRIMARY KEY (case_id, seq)
            );

            CREATE TABLE IF NOT EXISTS outcomes (
                case_id TEXT NOT NULL,
                seq INTEGER NOT NULL,
                outcome TEXT NOT NULL,
                strategy TEXT,
                PRIMARY KEY (case_id, seq)
            );
            """
        )
