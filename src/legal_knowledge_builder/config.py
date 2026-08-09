"""環境変数からの設定読み込み。`.env.example`のキーに対応する。

PostgreSQL/Neo4jは未接続でも許容する設計のため、ここでは接続文字列の組み立てのみ行い、
実際の接続可否判定は`storage/`側のwriterが行う。
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
DATA_SOURCE_XML_DIR = PROJECT_ROOT / "data" / "source_xml"
KNOWLEDGE_DIR = PROJECT_ROOT / "knowledge"

DEFAULT_EMBEDDING_MODEL = "intfloat/multilingual-e5-base"


def _load_dotenv_if_present() -> None:
    env_path = PROJECT_ROOT / ".env"
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip()
        os.environ.setdefault(key, value)


_load_dotenv_if_present()


@dataclass(frozen=True)
class Settings:
    postgres_host: str = os.environ.get("POSTGRES_HOST", "localhost")
    postgres_port: int = int(os.environ.get("POSTGRES_PORT", "5432"))
    postgres_user: str = os.environ.get("POSTGRES_USER", "lkb")
    postgres_password: str = os.environ.get("POSTGRES_PASSWORD", "lkb")
    postgres_db: str = os.environ.get("POSTGRES_DB", "legal_knowledge_builder")

    neo4j_uri: str = os.environ.get("NEO4J_URI", "bolt://localhost:7687")
    neo4j_user: str = os.environ.get("NEO4J_USER", "neo4j")
    neo4j_password: str = os.environ.get("NEO4J_PASSWORD", "lkb_password")

    embedding_model: str = os.environ.get("LKB_EMBEDDING_MODEL", DEFAULT_EMBEDDING_MODEL)

    @property
    def postgres_url(self) -> str:
        return (
            f"postgresql+psycopg://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )


SETTINGS = Settings()
