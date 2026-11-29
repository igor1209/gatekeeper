"""SQLite: dedupe (1 DM por pessoa por post) e log de cada comentário."""
import sqlite3
import threading
from datetime import datetime, timezone

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    comment_id TEXT NOT NULL UNIQUE,
    media_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    username TEXT,
    text TEXT,
    status TEXT NOT NULL,           -- processing | sent | error
    error TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_media_user ON events (media_id, user_id);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Database:
    def __init__(self, path: str):
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._lock = threading.Lock()
        with self._lock:
            self._conn.executescript(SCHEMA)
            cols = [r[1] for r in self._conn.execute("PRAGMA table_info(events)")]
            if "stage" not in cols:  # migração simples
                self._conn.execute("ALTER TABLE events ADD COLUMN stage TEXT")

    def claim(self, comment_id, media_id, user_id, username, text) -> bool:
        """Reserva o envio. False se essa pessoa já recebeu (ou está recebendo) neste post."""
        now = _now()
        with self._lock, self._conn:
            row = self._conn.execute(
                "SELECT status FROM events WHERE media_id=? AND user_id=?",
                (media_id, user_id),
            ).fetchone()
            if row is None:
                try:
                    self._conn.execute(
                        "INSERT INTO events (comment_id, media_id, user_id, username, text,"
                        " status, created_at, updated_at) VALUES (?,?,?,?,?,'processing',?,?)",
                        (comment_id, media_id, user_id, username, text, now, now),
                    )
                except sqlite3.IntegrityError:  # mesmo comment_id reentregue
                    return False
                return True
            if row[0] == "error":  # nova tentativa permitida após falha
                try:
                    self._conn.execute(
                        "UPDATE events SET comment_id=?, text=?, status='processing',"
                        " error=NULL, updated_at=? WHERE media_id=? AND user_id=?",
                        (comment_id, text, now, media_id, user_id),
                    )
                except sqlite3.IntegrityError:
                    return False
                return True
            return False

    def mark(self, comment_id: str, status: str, error: str | None = None) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "UPDATE events SET status=?, error=?, updated_at=? WHERE comment_id=?",
                (status, error, _now(), comment_id),
            )

    def status_of(self, comment_id: str) -> str | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT status FROM events WHERE comment_id=?", (comment_id,)
            ).fetchone()
        return row[0] if row else None

    def set_stage(self, comment_id: str, stage: str) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "UPDATE events SET stage=?, updated_at=? WHERE comment_id=?", (stage, _now(), comment_id))

    def lookup(self, media_id: str, user_id: str):
        """Retorna (comment_id, status, stage) da pessoa neste post, ou None."""
        with self._lock:
            return self._conn.execute(
                "SELECT comment_id, status, stage FROM events WHERE media_id=? AND user_id=?",
                (media_id, user_id)).fetchone()
