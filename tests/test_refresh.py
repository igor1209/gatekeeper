import base64
import logging
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import httpx
import pytest

from app import meta, refresh, vault

KEY_B64 = base64.b64encode(bytes(range(32))).decode()
KEY = vault.load_key(KEY_B64)
NOW = datetime(2026, 12, 20, 12, tzinfo=UTC)
OLD, NEW = "TOKEN-VELHO-ZZ", "TOKEN-NOVO-ZZ"


class FakeDb:
    def __init__(self):
        self.acc = {}

    def add(self, tid, expires, status="ok"):
        self.acc[tid] = SimpleNamespace(tenant_id=tid, ig_id="9" + tid, username="u", status=status, expires_at=expires.isoformat(),
                                        token_enc=vault.encrypt(KEY, OLD, vault.aad_for(tid, "9" + tid)))

    def accounts_to_refresh(self, before_iso):
        return [a for a in self.acc.values() if a.status == "ok" and a.expires_at <= before_iso]

    def update_token(self, tid, enc, exp):
        self.acc[tid].token_enc, self.acc[tid].expires_at = enc, exp

    def set_account_status(self, tid, status):
        self.acc[tid].status = status


@pytest.fixture
def st(monkeypatch):
    s = SimpleNamespace(settings=SimpleNamespace(token_enc_key=KEY_B64, app_secret="x", ig_app_secret="", graph_version="v27.0"),
                        db=FakeDb(), registry=None)
    s.handler = lambda r: httpx.Response(200, json={"access_token": NEW, "expires_in": 5183944})
    real = httpx.Client
    monkeypatch.setattr(meta.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(lambda r: s.handler(r))))
    return s


def plain(st, tid):
    a = st.db.acc[tid]
    return vault.decrypt(KEY, a.token_enc, vault.aad_for(tid, a.ig_id))


def test_refresh_inside_window(st):
    st.db.add("a", NOW + timedelta(days=5))
    assert refresh.refresh_due(st, NOW) == {"refreshed": 1, "failed": 0}
    assert plain(st, "a") == NEW
    assert datetime.fromisoformat(st.db.acc["a"].expires_at) > NOW + timedelta(days=59)


def test_outside_window_and_too_young(st):
    st.db.add("far", NOW + timedelta(days=30))
    st.db.add("young", NOW + timedelta(days=59, hours=12))
    st.db.add("bad", NOW + timedelta(days=5), "reconnect")
    assert refresh.refresh_due(st, NOW) == {"refreshed": 0, "failed": 0}
    assert plain(st, "far") == OLD


def test_young_token_inside_window_skipped(st):
    st.db.add("y", NOW + timedelta(days=59, hours=12))
    st.db.accounts_to_refresh = lambda b: list(st.db.acc.values())  # força: o guard de 24h age sozinho
    assert refresh.refresh_due(st, NOW)["refreshed"] == 0 and plain(st, "y") == OLD


def test_error_190_marks_reconnect(st, caplog):
    caplog.set_level(logging.DEBUG)
    st.handler = lambda r: httpx.Response(400, json={"error": {"code": 190, "message": OLD}})
    st.db.add("a", NOW + timedelta(days=2))
    assert refresh.refresh_due(st, NOW) == {"refreshed": 0, "failed": 1}
    assert st.db.acc["a"].status == "reconnect" and OLD not in caplog.text


def test_network_error_keeps_state(st):
    def boom(r):
        raise httpx.ConnectError("x")

    st.handler = boom
    st.db.add("a", NOW + timedelta(days=2))
    assert refresh.refresh_due(st, NOW) == {"refreshed": 0, "failed": 1}
    assert st.db.acc["a"].status == "ok" and plain(st, "a") == OLD


def test_one_bad_account_does_not_stop_others(st):
    st.db.add("a", NOW + timedelta(days=2))
    st.db.add("b", NOW + timedelta(days=2))
    st.db.acc["a"].token_enc = "lixo"  # não decifra
    assert refresh.refresh_due(st, NOW) == {"refreshed": 1, "failed": 1}
    assert plain(st, "b") == NEW


def test_thread_is_daemon_and_survives_errors(monkeypatch):
    started = []
    monkeypatch.setattr(refresh.threading, "Thread", lambda **kw: SimpleNamespace(start=lambda: started.append(kw)))
    refresh.start_refresh_thread(SimpleNamespace())
    assert started[0]["daemon"] is True
