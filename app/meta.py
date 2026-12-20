"""Cliente mínimo da Graph API: mensagens, botões, resposta pública e checagem de follow."""
import hashlib
import hmac
from datetime import datetime

import httpx

from .config import Settings


class MetaError(Exception):
    pass


def app_secret_proof(token: str, app_secret: str) -> str:
    """HMAC-SHA256(token, app_secret): um token vazado não funciona sem o App Secret."""
    return hmac.new(app_secret.encode(), token.encode(), hashlib.sha256).hexdigest()


def postback_button(title: str, payload: str) -> dict:
    return {"type": "postback", "title": title, "payload": payload}


def url_button(title: str, url: str) -> dict:
    return {"type": "web_url", "url": url, "title": title}


def _button_template(text: str, buttons: list[dict]) -> dict:
    return {"attachment": {"type": "template", "payload": {
        "template_type": "button", "text": text, "buttons": buttons}}}


class MetaClient:
    def __init__(self, settings: Settings, client: httpx.Client | None = None):
        self._s = settings
        self._http = client or httpx.Client(timeout=15)

    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self._s.access_token}"}

    def _params(self, extra: dict | None = None) -> dict:
        return {**(extra or {}), "appsecret_proof": app_secret_proof(self._s.access_token, self._s.app_secret)}

    def _check(self, resp: httpx.Response) -> dict:
        if resp.status_code >= 400:
            raise MetaError(f"{resp.status_code}: {resp.text[:300]}")
        return resp.json()

    def _post(self, path: str, body: dict) -> dict:
        return self._check(self._http.post(f"{self._s.graph_base}/{path}", json=body, params=self._params(), headers=self._headers()))

    # --- private reply (1ª mensagem, ligada ao comentário; até 7 dias) ---
    def private_reply(self, comment_id: str, text: str) -> dict:
        return self._post(f"{self._s.ig_id}/messages",
                          {"recipient": {"comment_id": comment_id}, "message": {"text": text}})

    def private_reply_buttons(self, comment_id: str, text: str, buttons: list[dict]) -> dict:
        return self._post(f"{self._s.ig_id}/messages",
                          {"recipient": {"comment_id": comment_id}, "message": _button_template(text, buttons)})

    # --- mensagens normais (depois que a pessoa tocou no botão) ---
    def send_text(self, igsid: str, text: str) -> dict:
        return self._post(f"{self._s.ig_id}/messages", {"recipient": {"id": igsid}, "message": {"text": text}})

    def send_buttons(self, igsid: str, text: str, buttons: list[dict]) -> dict:
        return self._post(f"{self._s.ig_id}/messages",
                          {"recipient": {"id": igsid}, "message": _button_template(text, buttons)})

    def follows_business(self, igsid: str) -> bool:
        resp = self._http.get(f"{self._s.graph_base}/{igsid}",
                              params=self._params({"fields": "is_user_follow_business"}), headers=self._headers())
        return bool(self._check(resp).get("is_user_follow_business"))

    def media_timestamp(self, media_id: str) -> datetime:
        resp = self._http.get(f"{self._s.graph_base}/{media_id}",
                              params=self._params({"fields": "timestamp"}), headers=self._headers())
        return datetime.strptime(self._check(resp)["timestamp"], "%Y-%m-%dT%H:%M:%S%z")

    def reply_to_comment(self, comment_id: str, text: str) -> dict:
        return self._post(f"{comment_id}/replies", {"message": text})
