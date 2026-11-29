"""Configuração: segredos vêm só de variáveis de ambiente (.env)."""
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

    @property
    def graph_base(self) -> str:
        return f"https://{self.graph_host}/{self.graph_version}"


def load_settings() -> Settings:
    load_dotenv()
    env = os.environ.get
    return Settings(
        ig_id=env("IG_ID", ""),
        access_token=env("IG_ACCESS_TOKEN", ""),
        app_secret=env("APP_SECRET", ""),
        verify_token=env("VERIFY_TOKEN", ""),
        graph_host=env("GRAPH_HOST", "graph.facebook.com"),
        graph_version=env("GRAPH_VERSION", "v27.0"),
        db_path=env("DB_PATH", "data/bot.db"),
        posts_file=env("POSTS_FILE", "posts.yaml"),
    )
