"""pgvector拡張を使った埋め込みの追加インデックス(任意)。

ChromaDBに書き込むのと同じ埋め込み(`storage/embeddings.py`で1回だけ計算)を、
既存のPostgreSQL(`storage/postgres.py`のlaws/tree_nodes/rules/reference_edges
と同じDB)にも書き込む。構造化データと同じDBに置くことで、「意味検索で
ヒットした条文に紐づくルール・引用関係」を1回のSQL(JOIN)で取得できる
(`api/store.py`の`search_pgvector()`参照)。

ChromaDBを置き換えるものではない。ファイルベースのChromaDBは「DBサーバー
未接続でも検索できる」という設計上の利点があるため、既定の検索先はChromaDBの
ままにしてある。pgvectorはPostgreSQLに接続できる環境向けの追加オプション
(`/search?backend=pgvector`で明示的に選んだ場合のみ使う)。

pgvector拡張が入っていないPostgreSQL(公式`postgres:16`イメージ等)に接続した
場合は、警告を出してスキップする。`docker-compose.yml`では拡張同梱の
`pgvector/pgvector:pg16`イメージを使っている。
"""

from __future__ import annotations

import logging

from pgvector.sqlalchemy import Vector
from sqlalchemy import String, Text, create_engine, delete, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

from legal_knowledge_builder.storage.embeddings import EmbeddedChunk

logger = logging.getLogger("legal_knowledge_builder.storage.pgvector_writer")

# intfloat/multilingual-e5-base の埋め込み次元数。埋め込みモデルを変更する場合は
# ここも合わせて変更し、テーブルを作り直す必要がある(pgvectorの列次元は固定)。
EMBEDDING_DIMENSION = 768


class Base(DeclarativeBase):
    pass


class TreeNodeEmbeddingRow(Base):
    __tablename__ = "tree_node_embeddings"

    node_id: Mapped[str] = mapped_column(String(512), primary_key=True)
    law_id: Mapped[str] = mapped_column(String(64), index=True)
    node_type: Mapped[str] = mapped_column(String(32))
    citation: Mapped[str] = mapped_column(Text)
    body: Mapped[str] = mapped_column(Text)
    """本文(citationを含まない)。検索結果表示用。"""
    text: Mapped[str] = mapped_column(Text)
    """埋め込み対象の全文(citation + 本文)。"""
    embedding: Mapped[list[float]] = mapped_column(Vector(EMBEDDING_DIMENSION))


class PgVectorWriter:
    def __init__(self, url: str, connect_timeout: int = 5) -> None:
        self.url = url
        self.connect_timeout = connect_timeout
        self.engine = None

    def connect(self) -> bool:
        try:
            self.engine = create_engine(self.url, connect_args={"connect_timeout": self.connect_timeout})
            with self.engine.connect() as conn:
                conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
                conn.commit()
            Base.metadata.create_all(self.engine)
            return True
        except SQLAlchemyError as exc:
            logger.warning(
                "pgvector拡張の準備に失敗したためスキップします"
                "(postgres:16の代わりにpgvector/pgvector:pg16イメージを使っているか確認してください): %s",
                exc,
            )
            self.engine = None
            return False

    def write_chunks(self, chunks: list[EmbeddedChunk]) -> bool:
        if self.engine is None:
            return False
        try:
            with Session(self.engine) as session:
                session.execute(delete(TreeNodeEmbeddingRow))
                for chunk in chunks:
                    session.add(
                        TreeNodeEmbeddingRow(
                            node_id=chunk.node_id,
                            law_id=chunk.law_id,
                            node_type=chunk.node_type,
                            citation=chunk.citation,
                            body=chunk.body,
                            text=chunk.text,
                            embedding=chunk.embedding,
                        )
                    )
                session.commit()
            logger.info("pgvectorインデックスを構築しました(%d件)", len(chunks))
            return True
        except SQLAlchemyError as exc:
            logger.warning("pgvectorへの書き込みに失敗しました: %s", exc)
            return False

    def search(self, query_embedding: list[float], top_k: int = 5, law_id: str | None = None) -> list[dict]:
        """コサイン距離によるベクトル検索。構造化データとのJOINはapi/store.py側で行う。"""
        if self.engine is None:
            return []
        try:
            distance = TreeNodeEmbeddingRow.embedding.cosine_distance(query_embedding).label("distance")
            stmt = select(TreeNodeEmbeddingRow, distance).order_by(distance)
            if law_id:
                stmt = stmt.where(TreeNodeEmbeddingRow.law_id == law_id)
            stmt = stmt.limit(top_k)

            with Session(self.engine) as session:
                rows = session.execute(stmt).all()

            return [
                {
                    "node_id": entity.node_id,
                    "law_id": entity.law_id,
                    "citation": entity.citation,
                    "text": entity.body,
                    "distance": float(distance_value),
                }
                for entity, distance_value in rows
            ]
        except SQLAlchemyError as exc:
            logger.warning("pgvector検索に失敗しました: %s", exc)
            return []
