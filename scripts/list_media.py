"""Lista os últimos posts da conta com seus media_id (para colar no posts.yaml).
Uso: .venv/bin/python scripts/list_media.py
"""
import httpx

from app.config import load_settings

s = load_settings()
r = httpx.get(
    f"{s.graph_base}/{s.ig_id}/media",
    params={"fields": "id,caption,permalink,timestamp", "limit": 5},
    headers={"Authorization": f"Bearer {s.access_token}"},
    timeout=15,
)
print("HTTP", r.status_code)
data = r.json()
if r.status_code >= 400:
    print(data.get("error", data))
else:
    items = data.get("data", [])
    if not items:
        print("Nenhum post ainda.")
    for m in items:
        print(m["id"], m.get("timestamp", ""), (m.get("caption") or "")[:50].replace("\n", " "), m.get("permalink", ""))
