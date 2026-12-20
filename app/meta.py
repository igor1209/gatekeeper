"""Cliente mínimo da Graph API: mensagens, botões, resposta pública e checagem de follow."""
import hashlib
import hmac
import logging
import re
from dataclasses import dataclass
from datetime import datetime
from urllib.parse import urlencode, urlsplit

import httpx

from .config import Settings

# o INFO do httpx imprime a URL inteira; no login o token e o code vão na query
logging.getLogger("httpx").setLevel(logging.WARNING)


class MetaError(Exception):
    def __init__(self, msg: str = "", code: int | None = None):
        super().__init__(msg)
        self.code = code  # código de erro da Meta (190 = token inválido), quando houver


def graph_json(send) -> dict:
    """Roda a chamada HTTP e devolve o JSON; qualquer falha (rede, status, corpo) vira MetaError.
    O texto do erro troca IDs longos (usuário/telefone) por <id> para não ir a log nem ao banco."""
    try:
        resp = send()
        if resp.status_code >= 400:
            raise MetaError(re.sub(r"\d{7,}", "<id>", f"{resp.status_code}: {resp.text[:300]}"))
        return resp.json()
    except httpx.HTTPError as exc:  # a mensagem do httpx inclui a URL (com appsecret_proof): só o tipo
        raise MetaError(type(exc).__name__) from None
    except ValueError:
        raise MetaError("resposta da Meta não é JSON") from None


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


THUMB_HOSTS = (".cdninstagram.com", ".fbcdn.net")


def safe_thumb(url) -> str:
    """Miniatura só se for https de um CDN da Meta. É o único tipo de imagem externa que o painel deixa carregar."""
    try:
        u = urlsplit(str(url or ""))
    except ValueError:
        return ""
    host = (u.hostname or "").lower()
    ok = u.scheme == "https" and not u.username and not u.password and u.port in (None, 443)
    return str(url) if ok and host.endswith(THUMB_HOSTS) and len(str(url)) < 2000 else ""


class MetaClient:
    def __init__(self, settings: Settings, client: httpx.Client | None = None,
                 ig_id: str | None = None, token: str | None = None):
        """Sem ig_id/token usa a conta própria (settings); com eles, a conta de um cliente.
        `client` fica em 2º lugar para não quebrar quem já o passa por posição."""
        self._s = settings
        self._http = client or httpx.Client(timeout=15)
        self._ig_id = ig_id or settings.ig_id
        self._token = token or settings.access_token

    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self._token}"}

    def _params(self, extra: dict | None = None) -> dict:
        return {**(extra or {}), "appsecret_proof": app_secret_proof(self._token, self._s.app_secret)}

    def _post(self, path: str, body: dict) -> dict:
        return graph_json(lambda: self._http.post(
            f"{self._s.graph_base}/{path}", json=body, params=self._params(), headers=self._headers()))

    def _get(self, path: str, fields: str, extra: dict | None = None) -> dict:
        return graph_json(lambda: self._http.get(
            f"{self._s.graph_base}/{path}", params=self._params({"fields": fields, **(extra or {})}), headers=self._headers()))

    # --- private reply (1ª mensagem, ligada ao comentário; até 7 dias) ---
    def private_reply(self, comment_id: str, text: str) -> dict:
        return self._post(f"{self._ig_id}/messages",
                          {"recipient": {"comment_id": comment_id}, "message": {"text": text}})

    def private_reply_buttons(self, comment_id: str, text: str, buttons: list[dict]) -> dict:
        return self._post(f"{self._ig_id}/messages",
                          {"recipient": {"comment_id": comment_id}, "message": _button_template(text, buttons)})

    # --- mensagens normais (depois que a pessoa tocou no botão) ---
    def send_text(self, igsid: str, text: str) -> dict:
        return self._post(f"{self._ig_id}/messages", {"recipient": {"id": igsid}, "message": {"text": text}})

    def send_buttons(self, igsid: str, text: str, buttons: list[dict]) -> dict:
        return self._post(f"{self._ig_id}/messages",
                          {"recipient": {"id": igsid}, "message": _button_template(text, buttons)})

    def follows_business(self, igsid: str) -> bool:
        return bool(self._get(igsid, "is_user_follow_business").get("is_user_follow_business"))

    def media_timestamp(self, media_id: str) -> datetime:
        try:
            return datetime.strptime(self._get(media_id, "timestamp")["timestamp"], "%Y-%m-%dT%H:%M:%S%z")
        except (KeyError, TypeError, ValueError):
            raise MetaError("timestamp ausente ou inválido") from None

    def list_media(self, limit: int = 24) -> list[dict]:
        """Últimos posts da conta, para escolher a campanha. Só id, legenda curta, data, tipo e miniatura."""
        data = self._get(f"{self._ig_id}/media", "id,caption,media_type,permalink,timestamp,media_url,thumbnail_url",
                         {"limit": limit}).get("data")
        out = []
        for m in data if isinstance(data, list) else []:
            if isinstance(m, dict) and str(m.get("id", "")).isdigit():
                out.append({"id": str(m["id"]), "caption": " ".join(str(m.get("caption") or "").split())[:80],
                            "timestamp": str(m.get("timestamp") or "")[:10], "type": str(m.get("media_type") or ""),
                            "thumb": safe_thumb(m.get("thumbnail_url") or m.get("media_url"))})
        return out

    def reply_to_comment(self, comment_id: str, text: str) -> dict:
        return self._post(f"{comment_id}/replies", {"message": text})


# --- Login do Instagram (Business Login for Instagram): conexão da conta do cliente ---
AUTH_URL = "https://www.instagram.com/oauth/authorize"
TOKEN_URL = "https://api.instagram.com/oauth/access_token"  # nosec B105 - é uma URL, não senha
IG_GRAPH = "https://graph.instagram.com"
SCOPES = ("instagram_business_basic", "instagram_business_manage_messages", "instagram_business_manage_comments")
INVALID_TOKEN_CODES = {102, 190}


@dataclass(frozen=True)
class Profile:
    user_id: str
    username: str
    account_type: str


@dataclass(frozen=True)
class Token:
    access_token: str
    expires_in: int
    user_id: str = ""


def redirect_uri(settings) -> str:
    return f"{settings.public_base_url.rstrip('/')}/connect/callback"


def _secret(settings) -> str:
    return settings.ig_app_secret or settings.app_secret


def _oauth_json(send) -> dict:
    """Como graph_json, mas a mensagem só leva status e código: o corpo pode ecoar token ou code."""
    try:
        resp = send()
        if resp.status_code >= 400:
            code = None
            try:
                err = resp.json()
                err = err.get("error", err) if isinstance(err, dict) else {}
                code = err.get("code") if isinstance(err.get("code"), int) else None
            except ValueError:
                pass
            raise MetaError(f"HTTP {resp.status_code}" + (f", código {code}" if code else ""), code)
        data = resp.json()
        if not isinstance(data, dict):
            raise MetaError("resposta da Meta não é JSON")
        return data
    except httpx.HTTPError as exc:  # a mensagem do httpx inclui a URL (com token e code): só o tipo
        raise MetaError(type(exc).__name__) from None
    except ValueError:
        raise MetaError("resposta da Meta não é JSON") from None


def _token_from(data: dict) -> Token:
    if isinstance(data.get("data"), list) and data["data"]:  # a troca do código devolve {"data": [{...}]}
        data = data["data"][0]
    try:
        return Token(str(data["access_token"]), int(data.get("expires_in") or 0), str(data.get("user_id", "")))
    except (KeyError, TypeError, ValueError):
        raise MetaError("resposta da Meta sem token") from None


def authorize_url(settings, state: str) -> str:
    # fonte: https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-instagram-login/business-login
    q = {"client_id": settings.ig_app_id, "redirect_uri": redirect_uri(settings), "response_type": "code",
         "scope": ",".join(SCOPES), "state": state}
    return f"{AUTH_URL}?{urlencode(q)}"


def exchange_code(settings, code: str, client: httpx.Client | None = None) -> Token:
    """Token curto (1 hora). O código vale 1 hora e é de uso único."""
    # fonte: https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-instagram-login/business-login
    form = {"client_id": settings.ig_app_id, "client_secret": _secret(settings), "grant_type": "authorization_code",
            "redirect_uri": redirect_uri(settings), "code": code}
    http = client or httpx.Client(timeout=15)
    return _token_from(_oauth_json(lambda: http.post(TOKEN_URL, data=form)))


def long_lived(settings, short_token: str, client: httpx.Client | None = None) -> Token:
    """Token de 60 dias; tem de rodar no servidor, por causa do App Secret."""
    # fonte: https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-instagram-login/business-login
    params = {"grant_type": "ig_exchange_token", "client_secret": _secret(settings), "access_token": short_token}
    http = client or httpx.Client(timeout=15)
    return _token_from(_oauth_json(lambda: http.get(f"{IG_GRAPH}/access_token", params=params)))


def refresh_token(settings, token: str, client: httpx.Client | None = None) -> Token:
    """Renova o token longo: precisa ter 24 horas ou mais e não estar vencido."""
    # fonte: https://developers.facebook.com/docs/instagram-platform/reference/refresh_access_token/
    params = {"grant_type": "ig_refresh_token", "access_token": token}
    http = client or httpx.Client(timeout=15)
    return _token_from(_oauth_json(lambda: http.get(f"{IG_GRAPH}/refresh_access_token", params=params)))


def profile(settings, token: str, client: httpx.Client | None = None) -> Profile:
    # fonte: https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-instagram-login/get-started
    # NÃO VERIFICADO: se /me recusa conta pessoal ou devolve account_type de pessoal; o código rejeita tudo
    # que não seja BUSINESS ou MEDIA_CREATOR. Também NÃO VERIFICADO: user_id == entry[].id do webhook.
    http = client or httpx.Client(timeout=15)
    params = {"fields": "user_id,username,account_type", "access_token": token}
    data = _oauth_json(lambda: http.get(f"{IG_GRAPH}/{settings.graph_version}/me", params=params))
    uid = data.get("user_id") or data.get("id")
    if not uid:
        raise MetaError("perfil sem user_id")
    return Profile(str(uid), str(data.get("username", "")), str(data.get("account_type", "")))


def subscribe_webhooks(settings, ig_id: str, token: str, fields=("comments", "messages", "messaging_postbacks"),
                       client: httpx.Client | None = None) -> None:
    """Assina os campos do webhook para a conta (com o token dela)."""
    # fonte: https://developers.facebook.com/documentation/instagram-platform/webhooks/setup
    # fonte dos nomes dos campos: https://developers.facebook.com/documentation/instagram-platform/webhooks/fields
    http = client or httpx.Client(timeout=15)
    params = {"subscribed_fields": ",".join(fields), "access_token": token}
    data = _oauth_json(lambda: http.post(f"{IG_GRAPH}/{settings.graph_version}/{ig_id}/subscribed_apps", params=params))
    if data.get("success") is not True:
        raise MetaError("assinatura do webhook não confirmada")
