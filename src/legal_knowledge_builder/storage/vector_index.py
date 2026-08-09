"""VectorRAG(vector_index)の構築。

`embeddings.py`で構築したチャンク+埋め込みをChromaDBのPersistentClientで
`knowledge/vector_index/`配下に永続化する(サーバ不要、APIキー不要)。

埋め込みモデルは初回実行時にHugging Faceからダウンロードが必要(ネットワーク接続前提)。
失敗した場合は警告を出してスキップし、パイプライン全体は継続する。
"""

from __future__ import annotations

import logging
from pathlib import Path

from legal_knowledge_builder.models.metadata import LawMetadata
from legal_knowledge_builder.models.tree import LawTree
from legal_knowledge_builder.storage.embeddings import EmbeddedChunk, EmbeddingModel, compute_embedded_chunks, format_citation

logger = logging.getLogger("legal_knowledge_builder.storage.vector_index")

_UPSERT_BATCH_SIZE = 1000
_COLLECTION_NAME = "legal_articles"

__all__ = ["VectorIndexWriter", "format_citation"]


class VectorIndexWriter:
    def __init__(self, persist_dir: Path, model_name: str) -> None:
        self.persist_dir = persist_dir
        self.model_name = model_name

    def write_chunks(self, chunks: list[EmbeddedChunk]) -> bool:
        """既に計算済みの埋め込み(`compute_embedded_chunks()`の結果)をChromaDBへ書き込む。"""
        try:
            import chromadb
        except Exception as exc:  # noqa: BLE001
            logger.warning("chromadbの読み込みに失敗しました: %s", exc)
            return False

        try:
            self.persist_dir.mkdir(parents=True, exist_ok=True)
            client = chromadb.PersistentClient(path=str(self.persist_dir))
            collection = client.get_or_create_collection(_COLLECTION_NAME)
        except Exception as exc:  # noqa: BLE001
            logger.warning("ChromaDBの初期化に失敗しました: %s", exc)
            return False

        existing = collection.get()
        if existing["ids"]:
            collection.delete(ids=existing["ids"])

        if not chunks:
            logger.info("埋め込み対象のチャンクがありません")
            return True

        ids = [c.node_id for c in chunks]
        texts = [c.text for c in chunks]
        embeddings = [c.embedding for c in chunks]
        metadatas = [
            {"law_id": c.law_id, "node_type": c.node_type, "citation": c.citation, "body": c.body} for c in chunks
        ]

        for i in range(0, len(ids), _UPSERT_BATCH_SIZE):
            collection.upsert(
                ids=ids[i : i + _UPSERT_BATCH_SIZE],
                embeddings=embeddings[i : i + _UPSERT_BATCH_SIZE],
                documents=texts[i : i + _UPSERT_BATCH_SIZE],
                metadatas=metadatas[i : i + _UPSERT_BATCH_SIZE],
            )

        logger.info("VectorRAGインデックス(ChromaDB)を構築しました(%d件)", len(ids))
        return True

    def build(self, trees: dict[str, LawTree], metadata_by_law_id: dict[str, LawMetadata]) -> bool:
        """後方互換用: 埋め込み計算から一括で行う(単体利用・テスト向け)。

        pipeline.py本体は埋め込みを1回だけ計算してChromaDB/pgvector両方に
        使い回すため、`compute_embedded_chunks()` + `write_chunks()` を直接呼ぶ。
        """
        try:
            embedding_model = EmbeddingModel(self.model_name)
            chunks = compute_embedded_chunks(trees, metadata_by_law_id, embedding_model)
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "埋め込みモデル(%s)の読み込みに失敗しました(初回はネットワーク接続が必要です): %s",
                self.model_name,
                exc,
            )
            return False
        return self.write_chunks(chunks)
