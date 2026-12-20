"""Gera o valor de TOKEN_ENC_KEY (32 bytes em base64): python -m scripts.gen_secret > arquivo"""
import base64
import secrets

print(base64.b64encode(secrets.token_bytes(32)).decode())
