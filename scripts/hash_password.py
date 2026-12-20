"""Gera o ADMIN_PASSWORD_HASH sem a senha passar por chat nem histórico: python -m scripts.hash_password"""
import getpass
import sys

from app.admin import WEAK, hash_password

pw = getpass.getpass("Senha do operador (mín. 12 caracteres): ")
if len(pw) < 12 or pw.lower() in WEAK:
    sys.exit("senha fraca: use 12 caracteres ou mais")
if pw != getpass.getpass("Repita: "):
    sys.exit("as senhas não batem")
print(hash_password(pw))
