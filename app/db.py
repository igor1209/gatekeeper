"""SQLite: dedupe (1 DM por pessoa por post) e log de cada comentário."""
import hashlib
import hmac
import json
import logging
import secrets
import sqlite3
import threading
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

log = logging.getLogger("bot")
DEFAULT_TENANT = "own"


@dataclass(frozen=True)
class Tenant:
    id: str
    name: str
    status: str  # active | paused
    created_at: str


@dataclass(frozen=True)
class Account:
    tenant_id: str
    ig_id: str
    username: str
    token_enc: str
    expires_at: str
    status: str  # ok | reconnect
    updated_at: str


SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant_id TEXT NOT NULL DEFAULT 'own',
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
CREATE TABLE IF NOT EXISTS wa_sessions (
    contact TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    last_active TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS wa_usage (
    contact TEXT NOT NULL,
    day TEXT NOT NULL,
    n INTEGER NOT NULL,
    PRIMARY KEY (contact, day)
);
CREATE TABLE IF NOT EXISTS wa_messages (
    wamid TEXT PRIMARY KEY,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tenants (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ig_accounts (
    tenant_id TEXT PRIMARY KEY,
    ig_id TEXT NOT NULL UNIQUE,
    username TEXT NOT NULL,
    token_enc TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'ok',
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS campaigns (
    tenant_id TEXT NOT NULL,
    media_id TEXT NOT NULL,
    config TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (tenant_id, media_id)
);
CREATE TABLE IF NOT EXISTS connect_nonces (
    nonce TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    used_at TEXT NOT NULL
);
"""


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class Database:
    """Minimização de dados (LGPD): guarda só o HMAC do ID da pessoa (sem @ nem texto do comentário)
    e apaga registros com mais de `retention_days` dias."""

    def __init__(self, path: str, pii_key: str = "", retention_days: int = 90):
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._lock = threading.Lock()
        self._key, self._days, self._last_purge = pii_key.encode(), retention_days, float("-inf")
        self._tkeys: dict[str, bytes] = {}
        with self._lock:
            self._conn.executescript(SCHEMA)
            cols = [r[1] for r in self._conn.execute("PRAGMA table_info(events)")]
            if "stage" not in cols:  # migração simples
                self._conn.execute("ALTER TABLE events ADD COLUMN stage TEXT")
            if "tenant_id" not in cols:  # banco antigo: tudo vira o cliente "own"
                self._conn.execute("ALTER TABLE events ADD COLUMN tenant_id TEXT NOT NULL DEFAULT 'own'")
            self._conn.execute("DROP INDEX IF EXISTS idx_media_user")
            self._conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_tenant_media_user"
                               " ON events (tenant_id, media_id, user_id)")
            self._conn.execute("INSERT OR IGNORE INTO tenants (id, name, status, created_at) VALUES (?,?,?,?)",
                               (DEFAULT_TENANT, DEFAULT_TENANT, "active", _now()))
            self._scrub_legacy()

    def _tenant_key(self, tenant_id: str) -> bytes:
        """"own" usa a chave mestra (preserva os hashes já gravados); os outros, uma chave derivada."""
        if tenant_id == DEFAULT_TENANT:
            return self._key
        key = self._tkeys.get(tenant_id)
        if key is None:
            key = self._tkeys[tenant_id] = hmac.new(self._key, b"tenant:" + tenant_id.encode(), hashlib.sha256).digest()
        return key

    def _hash(self, user_id: str, tenant_id: str = DEFAULT_TENANT) -> str:
        return hmac.new(self._tenant_key(tenant_id), user_id.encode(), hashlib.sha256).hexdigest()[:32]

    def tag(self, user_id: str, tenant_id: str = DEFAULT_TENANT) -> str:
        """Identificador curto e irreversível para logs (nunca o @ nem o ID real)."""
        return self._hash(user_id, tenant_id)[:8]

    def _scrub_legacy(self) -> None:
        """Migração: remove @/texto antigos e troca IDs numéricos crus pelo hash."""
        with self._conn:
            self._conn.execute("UPDATE events SET username=NULL, text=NULL WHERE username IS NOT NULL OR text IS NOT NULL")
            for rid, uid in self._conn.execute("SELECT id, user_id FROM events WHERE tenant_id=?",
                                               (DEFAULT_TENANT,)).fetchall():
                if uid.isdigit() and len(uid) != 32:  # um hash de 32 hex todo numérico não pode ser re-hasheado
                    self._conn.execute("UPDATE events SET user_id=? WHERE id=?", (self._hash(uid), rid))

    def _maybe_purge(self) -> None:
        if time.monotonic() - self._last_purge < 3600:
            return
        self._last_purge = time.monotonic()
        cutoff = (datetime.now(UTC) - timedelta(days=self._days)).isoformat(timespec="seconds")
        self._conn.execute("DELETE FROM events WHERE created_at < ?", (cutoff,))
        self._conn.execute("DELETE FROM wa_messages WHERE created_at < ?", (cutoff,))
        self._conn.execute("DELETE FROM wa_usage WHERE day < ?", (cutoff[:10],))
        self._conn.execute("DELETE FROM connect_nonces WHERE used_at < ?", (cutoff,))

    def claim(self, comment_id, media_id, user_id, tenant_id=DEFAULT_TENANT) -> bool:
        """Reserva o envio. False se essa pessoa já recebeu (ou está recebendo) neste post."""
        now, user_id = _now(), self._hash(user_id, tenant_id)
        with self._lock, self._conn:
            self._maybe_purge()
            row = self._conn.execute(
                "SELECT status FROM events WHERE tenant_id=? AND media_id=? AND user_id=?",
                (tenant_id, media_id, user_id),
            ).fetchone()
            if row is None:
                try:
                    self._conn.execute(
                        "INSERT INTO events (comment_id, media_id, user_id,"
                        " status, created_at, updated_at, tenant_id) VALUES (?,?,?,'processing',?,?,?)",
                        (comment_id, media_id, user_id, now, now, tenant_id),
                    )
                except sqlite3.IntegrityError:  # mesmo comment_id reentregue
                    return False
                return True
            if row[0] == "error":  # nova tentativa permitida após falha
                try:
                    self._conn.execute(
                        "UPDATE events SET comment_id=?, status='processing',"
                        " error=NULL, updated_at=? WHERE tenant_id=? AND media_id=? AND user_id=?",
                        (comment_id, now, tenant_id, media_id, user_id),
                    )
                except sqlite3.IntegrityError:
                    return False
                return True
            return False

    def contact(self, wa_id: str) -> str:
        """Chave do contato no banco: só o HMAC do telefone, nunca o número."""
        return self._hash(wa_id)

    def get_session(self, contact: str) -> str | None:
        with self._lock:
            row = self._conn.execute("SELECT session_id FROM wa_sessions WHERE contact=?", (contact,)).fetchone()
        return row[0] if row else None

    def set_session(self, contact: str, session_id: str) -> None:
        with self._lock, self._conn:
            self._conn.execute("INSERT OR REPLACE INTO wa_sessions (contact, session_id, last_active) VALUES (?, ?, ?)",
                               (contact, session_id, _now()))

    def touch_session(self, contact: str) -> None:
        with self._lock, self._conn:
            self._conn.execute("UPDATE wa_sessions SET last_active=? WHERE contact=?", (_now(), contact))

    def drop_session(self, contact: str) -> None:
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM wa_sessions WHERE contact=?", (contact,))

    def stale_sessions(self, days: int) -> list[tuple[str, str]]:
        cutoff = (datetime.now(UTC) - timedelta(days=days)).isoformat(timespec="seconds")
        with self._lock:
            return self._conn.execute("SELECT contact, session_id FROM wa_sessions WHERE last_active < ?", (cutoff,)).fetchall()

    def bump_usage(self, contact: str) -> int:
        """Conta mensagens do contato no dia (UTC) e devolve o total, para o teto diário."""
        day = datetime.now(UTC).date().isoformat()
        with self._lock, self._conn:
            self._conn.execute("INSERT INTO wa_usage (contact, day, n) VALUES (?, ?, 1) "
                               "ON CONFLICT(contact, day) DO UPDATE SET n = n + 1", (contact, day))
            return self._conn.execute("SELECT n FROM wa_usage WHERE contact=? AND day=?", (contact, day)).fetchone()[0]

    def claim_wamid(self, wamid: str) -> bool:
        """True na primeira vez que vê esta mensagem do WhatsApp; a Meta reenvia webhooks, então o resto é duplicata."""
        with self._lock, self._conn:
            self._maybe_purge()
            try:
                self._conn.execute("INSERT INTO wa_messages (wamid, created_at) VALUES (?, ?)", (wamid, _now()))
            except sqlite3.IntegrityError:
                return False
            return True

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

    def lookup(self, media_id: str, user_id: str, tenant_id: str = DEFAULT_TENANT):
        """Retorna (comment_id, status, stage) da pessoa neste post, ou None."""
        with self._lock:
            return self._conn.execute(
                "SELECT comment_id, status, stage FROM events WHERE tenant_id=? AND media_id=? AND user_id=?",
                (tenant_id, media_id, self._hash(user_id, tenant_id))).fetchone()

    def stats(self, tenant_id: str | None = None):
        """Contagens por post, sem dados pessoais: (media_id, comentários, DMs, entregues, erros).
        tenant_id=None soma todos os clientes por post."""
        sel = ("SELECT media_id, count(*), coalesce(sum(stage IN ('gate_sent','delivered')),0),"
               " coalesce(sum(stage='delivered'),0), coalesce(sum(status='error'),0) FROM events ")
        order = "GROUP BY media_id ORDER BY max(created_at) DESC"
        with self._lock:
            if tenant_id is None:
                return self._conn.execute(sel + order).fetchall()
            return self._conn.execute(sel + "WHERE tenant_id=? " + order, (tenant_id,)).fetchall()

    # --- clientes ---
    def create_tenant(self, name: str) -> str:
        tid = "t_" + secrets.token_hex(4)
        with self._lock, self._conn:
            self._conn.execute("INSERT INTO tenants (id, name, status, created_at) VALUES (?,?,'active',?)",
                               (tid, name, _now()))
        return tid

    def get_tenant(self, tenant_id: str) -> Tenant | None:
        with self._lock:
            row = self._conn.execute("SELECT id, name, status, created_at FROM tenants WHERE id=?",
                                     (tenant_id,)).fetchone()
        return Tenant(*row) if row else None

    def list_tenants(self) -> list[Tenant]:
        with self._lock:
            rows = self._conn.execute("SELECT id, name, status, created_at FROM tenants ORDER BY created_at, id").fetchall()
        return [Tenant(*r) for r in rows]

    def set_tenant_status(self, tenant_id: str, status: str) -> None:
        if status not in ("active", "paused"):
            raise ValueError("status inválido")
        with self._lock, self._conn:
            self._conn.execute("UPDATE tenants SET status=? WHERE id=?", (status, tenant_id))

    def delete_tenant_data(self, tenant_id: str) -> None:
        """Apaga eventos, campanhas, conta e o cliente. Recusa "own"."""
        if tenant_id == DEFAULT_TENANT:
            raise ValueError("o cliente own não pode ser apagado")
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM events WHERE tenant_id=?", (tenant_id,))
            self._conn.execute("DELETE FROM campaigns WHERE tenant_id=?", (tenant_id,))
            self._conn.execute("DELETE FROM ig_accounts WHERE tenant_id=?", (tenant_id,))
            self._conn.execute("DELETE FROM connect_nonces WHERE tenant_id=?", (tenant_id,))
            self._conn.execute("DELETE FROM tenants WHERE id=?", (tenant_id,))

    # --- contas do Instagram ---
    def upsert_account(self, tenant_id, ig_id, username, token_enc, expires_at, status="ok") -> None:
        """sqlite3.IntegrityError se o ig_id já pertence a outro cliente."""
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO ig_accounts (tenant_id, ig_id, username, token_enc, expires_at, status, updated_at) VALUES (?,?,?,?,?,?,?)"
                " ON CONFLICT(tenant_id) DO UPDATE SET ig_id=excluded.ig_id, username=excluded.username,"
                " token_enc=excluded.token_enc, expires_at=excluded.expires_at, status=excluded.status,"
                " updated_at=excluded.updated_at",
                (tenant_id, ig_id, username, token_enc, expires_at, status, _now()))

    def get_account(self, tenant_id: str) -> Account | None:
        with self._lock:
            row = self._conn.execute("SELECT tenant_id, ig_id, username, token_enc, expires_at, status, updated_at FROM ig_accounts WHERE tenant_id=?", (tenant_id,)).fetchone()
        return Account(*row) if row else None

    def get_account_by_ig(self, ig_id: str) -> Account | None:
        with self._lock:
            row = self._conn.execute("SELECT tenant_id, ig_id, username, token_enc, expires_at, status, updated_at FROM ig_accounts WHERE ig_id=?", (ig_id,)).fetchone()
        return Account(*row) if row else None

    def set_account_status(self, tenant_id: str, status: str) -> None:
        with self._lock, self._conn:
            self._conn.execute("UPDATE ig_accounts SET status=?, updated_at=? WHERE tenant_id=?",
                               (status, _now(), tenant_id))

    def update_token(self, tenant_id: str, token_enc: str, expires_at: str) -> None:
        with self._lock, self._conn:
            self._conn.execute("UPDATE ig_accounts SET token_enc=?, expires_at=?, updated_at=? WHERE tenant_id=?",
                               (token_enc, expires_at, _now(), tenant_id))

    def accounts_to_refresh(self, before_iso: str) -> list[Account]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT tenant_id, ig_id, username, token_enc, expires_at, status, updated_at FROM ig_accounts WHERE status='ok' AND expires_at <= ?",
                (before_iso,)).fetchall()
        return [Account(*r) for r in rows]

    # --- links de conexão (uso único) ---
    def consume_connect_nonce(self, nonce: str, tenant_id: str) -> bool:
        with self._lock, self._conn:
            try:
                self._conn.execute("INSERT INTO connect_nonces (nonce, tenant_id, used_at) VALUES (?,?,?)",
                                   (nonce, tenant_id, _now()))
            except sqlite3.IntegrityError:
                return False
            return True

    # --- campanhas ---
    def save_campaign(self, tenant_id: str, media_id: str, config: dict) -> None:
        from .tenancy import config_from_dict
        config_from_dict(media_id, config)  # valida (ValueError) antes de gravar
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO campaigns (tenant_id, media_id, config, updated_at) VALUES (?,?,?,?)"
                " ON CONFLICT(tenant_id, media_id) DO UPDATE SET config=excluded.config, updated_at=excluded.updated_at",
                (tenant_id, media_id, json.dumps(config, ensure_ascii=False), _now()))

    def campaigns(self, tenant_id: str) -> dict:
        from .tenancy import config_from_dict
        with self._lock:
            rows = self._conn.execute("SELECT media_id, config FROM campaigns WHERE tenant_id=?", (tenant_id,)).fetchall()
        out = {}
        for media_id, raw in rows:
            try:
                out[media_id] = config_from_dict(media_id, json.loads(raw))
            except (ValueError, TypeError):  # campanha inválida não derruba as outras
                log.error("campanha inválida ignorada: cliente %s, post %s", tenant_id, media_id)
        return out

    def set_campaign_paused(self, tenant_id: str, media_id: str, paused: bool) -> bool:
        """Pausa ou retoma. False se a campanha não existe (do cliente certo)."""
        with self._lock, self._conn:
            row = self._conn.execute("SELECT config FROM campaigns WHERE tenant_id=? AND media_id=?", (tenant_id, media_id)).fetchone()
            if row is None:
                return False
            cfg = json.loads(row[0])
            cfg["paused"] = paused
            self._conn.execute("UPDATE campaigns SET config=?, updated_at=? WHERE tenant_id=? AND media_id=?",
                               (json.dumps(cfg, ensure_ascii=False), _now(), tenant_id, media_id))
            return True

    def delete_campaign(self, tenant_id: str, media_id: str) -> None:
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM campaigns WHERE tenant_id=? AND media_id=?", (tenant_id, media_id))
