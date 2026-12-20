import base64

import pytest

from app import vault
from app.vault import VaultError

KEY = bytes(range(32))  # chave fixa só de teste
AAD = vault.aad_for("t_aaaa1111", "1789")


def test_roundtrip():
    assert vault.decrypt(KEY, vault.encrypt(KEY, "tok-de-teste", AAD), AAD) == "tok-de-teste"


def test_formato_e_nonce_unico():
    a, b = vault.encrypt(KEY, "x", AAD), vault.encrypt(KEY, "x", AAD)
    assert a != b and a.startswith("v1.") and a.count(".") == 2 and "=" not in a
    assert a.split(".")[1] != b.split(".")[1]


def test_aad_errado():
    blob = vault.encrypt(KEY, "x", AAD)
    for other in (vault.aad_for("t_bbbb2222", "1789"), vault.aad_for("t_aaaa1111", "9999")):
        with pytest.raises(VaultError):
            vault.decrypt(KEY, blob, other)


def test_chave_errada():
    with pytest.raises(VaultError):
        vault.decrypt(bytes(32), vault.encrypt(KEY, "x", AAD), AAD)


def _flip(part: str) -> str:
    raw = bytearray(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))
    raw[0] ^= 1
    return base64.urlsafe_b64encode(bytes(raw)).decode().rstrip("=")


@pytest.mark.parametrize("i", [0, 1, 2])
def test_adulterado_em_cada_parte(i):
    parts = vault.encrypt(KEY, "x", AAD).split(".")
    parts[i] = "v2" if i == 0 else _flip(parts[i])
    with pytest.raises(VaultError):
        vault.decrypt(KEY, ".".join(parts), AAD)


@pytest.mark.parametrize("blob", ["", "lixo", "v1.a.b", "v1..", "v1.a.b.c", "v1.%%%.%%%", "é.é.é", "v1.AAAAAAAAAAAAAAAA.", None])
def test_formato_invalido(blob):
    with pytest.raises(VaultError):
        vault.decrypt(KEY, blob, AAD)


def test_erro_nao_vaza():
    blob = vault.encrypt(KEY, "segredo-xyz", AAD)
    with pytest.raises(VaultError) as e:
        vault.decrypt(bytes(32), blob, AAD)
    assert "segredo-xyz" not in str(e.value) and blob not in str(e.value)


@pytest.mark.parametrize("k", [b"", b"curta", bytes(31), bytes(33), "x" * 32])
def test_chave_tamanho_errado(k):
    with pytest.raises(VaultError):
        vault.encrypt(k, "x", AAD)
    with pytest.raises(VaultError):
        vault.decrypt(k, "v1.a.b", AAD)


def test_load_key():
    assert vault.load_key(base64.b64encode(KEY).decode()) == KEY
    for bad in ("", "nao-e-base64!", base64.b64encode(b"curta").decode()):
        with pytest.raises(VaultError):
            vault.load_key(bad)
