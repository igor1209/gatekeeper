"""Configuração: segredos vêm só de variáveis de ambiente (.env)."""
import dataclasses
import os
from dataclasses import dataclass

from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    ig_id: str
    access_token: str
    app_secret: str
    verify_token: str
    graph_host: str = "graph.facebook.com"
    graph_version: str = "v27.0"
    db_path: str = "data/bot.db"
    posts_file: str = "posts.yaml"
    bot_enabled: bool = True  # interruptor de emergência: BOT_ENABLED=false pausa tudo
    max_sends_per_hour: int = 120  # teto de DMs/hora, abaixo do limite da Meta
    whatsapp_token: str = ""  # canal WhatsApp: só liga se os três WHATSAPP_* existirem
    whatsapp_phone_id: str = ""
    whatsapp_verify_token: str = ""
    anthropic_api_key: str = ""  # agente de WhatsApp (M2): só liga com chave + IDs do agente e do ambiente
    agent_id: str = ""
    agent_environment_id: str = ""
    agent_model_budget_cents: int = 50  # teto de gasto por sessão, em centavos de dólar
    agent_max_msgs_per_day: int = 30  # mensagens por contato por dia
    agent_demo_calendar: bool = False  # AGENT_DEMO_CALENDAR=true: agenda em memória, só demonstração
    agent_session_days: int = 7  # sessões inativas há mais que isso são apagadas na Anthropic
    pii_key: str = ""  # chave do HMAC dos IDs guardados no banco
    retention_days: int = 90  # registros mais antigos são apagados

    @property
    def whatsapp_enabled(self) -> bool:
        return bool(self.whatsapp_token and self.whatsapp_phone_id and self.whatsapp_verify_token)

    @property
    def agent_enabled(self) -> bool:
        return bool(self.whatsapp_enabled and self.anthropic_api_key and self.agent_id and self.agent_environment_id)

    @property
    def graph_base(self) -> str:
        return f"https://{self.graph_host}/{self.graph_version}"


def load_settings() -> Settings:
    load_dotenv()
    env = os.environ.get
    s = Settings(
        ig_id=env("IG_ID", ""),
        access_token=env("IG_ACCESS_TOKEN", ""),
        app_secret=env("APP_SECRET", ""),
        verify_token=env("VERIFY_TOKEN", ""),
        graph_host=env("GRAPH_HOST", "graph.facebook.com"),
        graph_version=env("GRAPH_VERSION", "v27.0"),
        db_path=env("DB_PATH", "data/bot.db"),
        posts_file=env("POSTS_FILE", "posts.yaml"),
        bot_enabled=env("BOT_ENABLED", "true").lower() != "false",
        max_sends_per_hour=int(env("MAX_SENDS_PER_HOUR", "120")),
        whatsapp_token=env("WHATSAPP_TOKEN", ""),
        whatsapp_phone_id=env("WHATSAPP_PHONE_ID", ""),
        whatsapp_verify_token=env("WHATSAPP_VERIFY_TOKEN", ""),
        anthropic_api_key=env("ANTHROPIC_API_KEY", ""),
        agent_id=env("AGENT_ID", ""),
        agent_environment_id=env("AGENT_ENVIRONMENT_ID", ""),
        agent_model_budget_cents=int(env("AGENT_BUDGET_CENTS", "50")),
        agent_max_msgs_per_day=int(env("AGENT_MAX_MSGS_PER_DAY", "30")),
        agent_demo_calendar=env("AGENT_DEMO_CALENDAR", "false").lower() == "true",
        agent_session_days=int(env("AGENT_SESSION_DAYS", "7")),
        pii_key=env("PII_HASH_KEY", ""),
        retention_days=int(env("RETENTION_DAYS", "90")),
    )
    if not s.pii_key:  # sem chave própria, usa o App Secret (trocá-lo muda os hashes: dedupe recomeça)
        s = dataclasses.replace(s, pii_key=s.app_secret)
    missing = [n for n, v in (("IG_ID", s.ig_id), ("IG_ACCESS_TOKEN", s.access_token),
                              ("APP_SECRET", s.app_secret), ("VERIFY_TOKEN", s.verify_token)) if not v]
    if missing:  # falha cedo: sem segredo o webhook ficaria aberto ou quebrado
        raise RuntimeError(f"variáveis obrigatórias ausentes: {', '.join(missing)}")
    return s
