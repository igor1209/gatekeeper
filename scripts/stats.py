"""Métricas por post a partir do banco (sem dados pessoais): python -m scripts.stats [caminho_do_db]"""
import os
import sqlite3
import sys

path = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("DB_PATH", "data/bot.db")
q = """SELECT media_id, count(*) AS comentarios,
       sum(stage IN ('gate_sent','delivered')) AS dm_enviadas,
       sum(stage = 'delivered') AS entregues,
       sum(status = 'error') AS erros
       FROM events GROUP BY media_id ORDER BY max(created_at) DESC"""
print(f"{'post':<20}{'comentários':>12}{'DMs':>6}{'entregues':>11}{'erros':>7}")
for media, total, dms, delivered, errors in sqlite3.connect(path).execute(q):
    print(f"{media:<20}{total:>12}{dms or 0:>6}{delivered or 0:>11}{errors or 0:>7}")
