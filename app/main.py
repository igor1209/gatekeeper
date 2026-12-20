"""Servidor FastAPI: recebe o webhook de comentários e dispara a DM."""
import logging
import os
import threading
import time
from collections import deque
from datetime import UTC, datetime

from fastapi import BackgroundTasks, FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import PlainTextResponse

from .config import Settings, load_settings
from .db import Database
from .matcher import contains_keyword
from .meta import MetaClient, MetaError, postback_button, url_button
from .posts import PostConfig, load_posts, split_message
from .webhook import (
    Comment,
    Postback,
    parse_comments,
    parse_postbacks,
    read_signed_json,
)
from .whatsapp import WhatsAppClient, add_whatsapp_routes

log = logging.getLogger("bot")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)  # o INFO do httpx imprime a URL com o appsecret_proof


class State:
    def __init__(self, settings: Settings, db: Database, meta: MetaClient, posts: dict[str, PostConfig]):
        self.settings, self.db, self.meta, self.posts = settings, db, meta, posts
        self._ts_cache: dict = {}
        self.agent = None  # cliente da Anthropic (agente de WhatsApp, M2); só com ANTHROPIC_API_KEY + AGENT_ID + ambiente
        self.calendar = None
        self.wa = None  # cliente do WhatsApp; só existe se as variáveis WHATSAPP_* estiverem definidas
        self._sent: deque = deque()  # instantes dos envios na última hora
        self._fails = 0  # falhas seguidas da Meta
        self._paused_until = 0.0
        self._lock = threading.Lock()  # as tarefas rodam em threadpool

    def can_send(self) -> bool:
        """Teto por hora + freio: 5 falhas seguidas da Meta pausam os envios por 15 min.
        shortcut: contadores em memória, zeram ao reiniciar; mover para o SQLite se isso virar problema."""
        now = time.monotonic()
        with self._lock:
            while self._sent and now - self._sent[0] > 3600:
                self._sent.popleft()
            if now < self._paused_until or len(self._sent) >= self.settings.max_sends_per_hour:
                return False
            self._sent.append(now)
            return True

    def record(self, ok: bool) -> None:
        with self._lock:
            self._fails = 0 if ok else self._fails + 1
            paused = self._fails >= 5
            if paused:
                self._paused_until = time.monotonic() + 900
        if paused:
            log.error("5 falhas seguidas da Meta: envios pausados por 15 min")

    def post_for(self, media_id: str) -> PostConfig | None:
        """Config do post: por media_id, ou a entrada "*" (posts novos, filtrados pela data de corte)."""
        cfg = self.posts.get(media_id)
        if cfg is not None:
            return cfg
        cfg = self.posts.get("*")
        if cfg is None:
            return None
        if cfg.only_posts_after and not self._published_after(media_id, cfg.only_posts_after):
            return None
        return cfg

    def _published_after(self, media_id: str, cutoff_iso: str) -> bool:
        ts = self._ts_cache.get(media_id)
        if ts is None:
            try:
                ts = self.meta.media_timestamp(media_id)
            except MetaError as exc:  # sem a data, não arrisca: ignora
                log.error("não consegui ler a data do post %s: %s", media_id, exc)
                return False
            if len(self._ts_cache) >= 2048:  # limite: o dicionário não cresce sem fim
                self._ts_cache.clear()
            self._ts_cache[media_id] = ts
        cutoff = datetime.fromisoformat(cutoff_iso)
        if cutoff.tzinfo is None:  # data sem fuso no YAML: assume UTC em vez de estourar TypeError
            cutoff = cutoff.replace(tzinfo=UTC)
        return ts > cutoff


def handle_comment(c: Comment, st: State) -> None:
    if c.is_reply or c.user_id == st.settings.ig_id:
        return
    post = st.post_for(c.media_id)
    if post is None:
        log.info("ignorado: post %s sem config (usuário %s)", c.media_id, st.db.tag(c.user_id))
        return
    if not contains_keyword(c.text, post.keyword):
        return
    if post.expired():
        log.info("ignorado: campanha %s encerrada", post.name)
        return
    if not st.can_send():
        log.warning("envio bloqueado (teto por hora ou freio ativo): comentário %s", c.comment_id)
        return
    if not st.db.claim(c.comment_id, c.media_id, c.user_id):
        log.info("duplicado: usuário %s já recebeu no post %s", st.db.tag(c.user_id), c.media_id)
        return
    try:
        if post.gate:  # 1ª mensagem: só o botão; os links saem depois do follow
            st.meta.private_reply_buttons(
                c.comment_id, post.gate_text, [postback_button(post.gate_button, f"get:{c.media_id}")])
        else:
            st.meta.private_reply(c.comment_id, post.render_dm())
    except Exception as exc:  # noqa: BLE001 - MetaError ou erro inesperado: sem isso a linha ficaria em "processing" e a pessoa nunca mais receberia
        st.record(False)
        st.db.mark(c.comment_id, "error", f"{type(exc).__name__}: {exc}"[:300])
        log.error("falha na DM para %s: %s", st.db.tag(c.user_id), type(exc).__name__)
        return
    st.record(True)
    st.db.mark(c.comment_id, "sent")
    st.db.set_stage(c.comment_id, "gate_sent" if post.gate else "delivered")
    log.info("DM enviada para %s (post %s, gate=%s)", st.db.tag(c.user_id), c.media_id, post.gate)
    try:
        st.meta.reply_to_comment(c.comment_id, post.public_reply)
    except Exception as exc:  # noqa: BLE001 - a DM já foi: só registra
        st.db.mark(c.comment_id, "sent", f"resposta pública falhou: {type(exc).__name__}")
        log.warning("resposta pública falhou para %s: %s", st.db.tag(c.user_id), type(exc).__name__)


def _send_long(user_id: str, text: str, st: "State") -> None:
    for chunk in split_message(text):
        st.meta.send_text(user_id, chunk)


def _deliver_links(user_id: str, post: PostConfig, st: State) -> None:
    if post.links_mode == "text":  # tudo em uma única mensagem
        _send_long(user_id, post.links_message(), st)
        return
    try:
        for i, group in enumerate(post.link_groups()):
            text = post.links_text if i == 0 else post.links_more_text
            st.meta.send_buttons(user_id, text, [url_button(t, u) for t, u in group])
    except MetaError as exc:  # botões falharam: manda os links em texto
        log.warning("botões de links falharam (%s); enviando texto", exc)
        _send_long(user_id, post.links_message(), st)


def handle_postback(pb: Postback, st: State) -> None:
    action, _, media_id = pb.payload.partition(":")
    post = st.post_for(media_id)
    if action not in ("get", "chk") or post is None or pb.user_id == st.settings.ig_id:
        return
    row = st.db.lookup(media_id, pb.user_id)
    if row is None:
        log.info("postback sem comentário prévio (user %s, post %s)", st.db.tag(pb.user_id), media_id)
        return
    comment_id, _status, stage = row
    if stage == "delivered":
        log.info("postback repetido: user %s já recebeu os links", st.db.tag(pb.user_id))
        return
    try:
        follows = st.meta.follows_business(pb.user_id)
    except MetaError as exc:
        log.error("não consegui checar follow de %s: %s", st.db.tag(pb.user_id), exc)
        follows = False
    try:
        if follows:
            _deliver_links(pb.user_id, post, st)
            st.db.set_stage(comment_id, "delivered")
            log.info("links entregues para user %s (post %s)", st.db.tag(pb.user_id), media_id)
        else:
            text = post.follow_text if action == "get" else post.not_following_text
            st.meta.send_buttons(pb.user_id, post.fmt(text), [
                postback_button(post.follow_check_button, f"chk:{media_id}"),
                url_button(post.fmt(post.follow_button), f"https://instagram.com/{post.account}"),
            ])
            log.info("follow pendente para user %s (post %s)", st.db.tag(pb.user_id), media_id)
    except MetaError as exc:
        st.db.mark(comment_id, "error", str(exc))
        log.error("falha ao responder postback de %s: %s", st.db.tag(pb.user_id), exc)


def build_state(settings: Settings) -> State:
    os.makedirs(os.path.dirname(settings.db_path) or ".", exist_ok=True)
    st = State(settings, Database(settings.db_path, settings.pii_key, settings.retention_days), MetaClient(settings), load_posts(settings.posts_file))
    if settings.whatsapp_enabled:
        st.wa = WhatsAppClient(settings)
    if settings.agent_enabled:
        if not settings.agent_demo_calendar:  # sem agenda real, o agente "confirmaria" reservas que não existem
            raise RuntimeError("agente ligado sem agenda real: a agenda do Google chega na M3; "
                               "use AGENT_DEMO_CALENDAR=true apenas em demonstração")
        import anthropic  # só quando o agente está ligado

        from .agent.calendar import InMemoryCalendar
        st.agent = anthropic.Anthropic(api_key=settings.anthropic_api_key)
        st.calendar = InMemoryCalendar()
    return st


def create_app(state: State | None = None) -> FastAPI:
    app = FastAPI(title="Comment-to-DM bot")
    app.state.bot = state or build_state(load_settings())

    @app.get("/health")
    def health():
        return {"ok": True}

    @app.get("/webhook")
    def verify(
        mode: str = Query("", alias="hub.mode"),
        token: str = Query("", alias="hub.verify_token"),
        challenge: str = Query("", alias="hub.challenge"),
    ):
        expected = app.state.bot.settings.verify_token
        if mode == "subscribe" and expected and token == expected:
            return PlainTextResponse(challenge)
        raise HTTPException(status_code=403, detail="verify token inválido")

    @app.post("/webhook")
    async def receive(request: Request, background: BackgroundTasks):
        st: State = app.state.bot
        body = await read_signed_json(request, st.settings.app_secret)
        if not st.settings.bot_enabled:  # interruptor de emergência
            log.warning("BOT_ENABLED=false: evento descartado")
            return Response(status_code=200)
        for comment in parse_comments(body):
            log.info("comentário de %s no post %s", st.db.tag(comment.user_id), comment.media_id)
            background.add_task(handle_comment, comment, st)
        for pb in parse_postbacks(body):
            log.info("toque em botão de user %s: %s", st.db.tag(pb.user_id), pb.payload)
            background.add_task(handle_postback, pb, st)
        return Response(status_code=200)  # responder rápido; a Meta reenvia se demorar

    if app.state.bot.settings.whatsapp_enabled:
        add_whatsapp_routes(app, app.state.bot)
        if app.state.bot.agent is not None:
            from .agent.service import start_cleanup_thread
            start_cleanup_thread(app.state.bot)
    return app


def _lazy_app():  # uvicorn app.main:app
    return create_app()


app = _lazy_app() if os.environ.get("BOT_NO_AUTOSTART") != "1" else None
