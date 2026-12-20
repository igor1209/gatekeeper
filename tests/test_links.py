import time

import pytest

from app import links

K = links.derive_key("segredo-de-teste", "connect-link")


def test_connect_ida_e_volta():
    t = links.make_connect_token(K, "t_abc12345")
    tenant, nonce = links.read_connect_token(K, t)
    assert tenant == "t_abc12345" and nonce


def test_nonce_diferente_a_cada_chamada():
    a, b = links.make_connect_token(K, "t_1"), links.make_connect_token(K, "t_1")
    assert a != b and links.read_connect_token(K, a)[1] != links.read_connect_token(K, b)[1]


def test_expirado():
    assert links.read_connect_token(K, links.make_connect_token(K, "t_1", ttl_s=-1)) is None
    assert links.read_oauth_state(K, links.make_oauth_state(K, "t_1", "n1", ttl_s=-1)) is None


def test_validade_corre(monkeypatch):
    t = links.make_connect_token(K, "t_1", ttl_s=60)
    now = time.time()
    monkeypatch.setattr(links.time, "time", lambda: now + 120)
    assert links.read_connect_token(K, t) is None


def test_assinatura_adulterada():
    p, s = links.make_connect_token(K, "t_1").split(".")
    assert links.read_connect_token(K, f"{p}.{s[:-2]}AA") is None
    assert links.read_connect_token(K, f"{p}.") is None


def test_tenant_trocado():
    import base64
    p, s = links.make_connect_token(K, "t_1").split(".")
    raw = base64.urlsafe_b64decode(p + "=" * (-len(p) % 4)).decode().replace("t_1", "t_2")
    forged = base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")
    assert links.read_connect_token(K, f"{forged}.{s}") is None


def test_outro_proposito_de_chave():
    other = links.derive_key("segredo-de-teste", "oauth-state")
    assert other != K
    assert links.read_connect_token(other, links.make_connect_token(K, "t_1")) is None
    assert links.read_oauth_state(K, links.make_oauth_state(other, "t_1", "n")) is None


def test_outro_segredo():
    assert links.read_connect_token(links.derive_key("outro", "connect-link"), links.make_connect_token(K, "t_1")) is None


@pytest.mark.parametrize("bad", ["", "lixo", ".", "a.b.c", "é.é", "%%.%%", None, 123])
def test_formato_lixo(bad):
    assert links.read_connect_token(K, bad) is None
    assert links.read_oauth_state(K, bad) is None


def test_state_ida_e_volta():
    s = links.make_oauth_state(K, "t_1", "nonce-x")
    assert links.read_oauth_state(K, s) == ("t_1", "nonce-x")


def test_ids_com_separador_recusados():
    with pytest.raises(ValueError):
        links.make_oauth_state(K, "t|1", "n")
    with pytest.raises(ValueError):
        links.make_connect_token(K, "")
