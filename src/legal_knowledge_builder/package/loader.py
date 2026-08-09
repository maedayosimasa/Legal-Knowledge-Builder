"""Knowledge Package(`knowledge/`)を読み込み、Postgres/pgvector/Neo4jへ
投入するための読み込み層(`legal-knowledge-builder load`コマンド用)。

`package/builder.py`が書き出したファイルだけを読む。XML原本の再解析や
埋め込みモデルの再計算はしない — 埋め込みは`vector_index/`(ChromaDB)に
既に保存されているベクトルをそのまま読み出す。これにより、`knowledge/`
フォルダだけを別環境にコピーして`load`を実行すれば、XML原本もネットワーク
接続(埋め込みモデルDL)も無しにPostgreSQL/pgvector/Neo4jを復元できる。
"""

from __future__ import annotations

import logging
from pathlib import Path

from legal_knowledge_builder.api.store import KnowledgeStore
from legal_knowledge_builder.models.metadata import LawMetadata
from legal_knowledge_builder.models.ontology import Ontology
from legal_knowledge_builder.models.reference import ReferenceEdge
from legal_knowledge_builder.models.rule import Rule
from legal_knowledge_builder.models.tree import LawTree
from legal_knowledge_builder.storage.embeddings import EmbeddedChunk

logger = logging.getLogger("legal_knowledge_builder.package.loader")

_COLLECTION_NAME = "legal_articles"


class PackageLoader:
    """`KnowledgeStore`を薄くラップし、build時(pipeline.py)と同じ形
    (`dict[law_id, ...]`等)にデータを揃えて返す。
    """

    def __init__(self, knowledge_dir: Path) -> None:
        # 埋め込みモデル名は`search()`(pgvector検索を含む)を使わない限り
        # 参照されないため、ここでは空文字でよい(実際にロードするのは
        # load_embedded_chunks()でChromaDBから直接読む埋め込みのみ)。
        self.store = KnowledgeStore(knowledge_dir, embedding_model_name="")

    @property
    def knowledge_dir(self) -> Path:
        return self.store.knowledge_dir

    def is_built(self) -> bool:
        return bool(self.store.laws)

    def load_metadata(self) -> dict[str, LawMetadata]:
        return dict(self.store.law_by_id)

    def load_trees(self) -> dict[str, LawTree]:
        trees: dict[str, LawTree] = {}
        for law_id in self.store.law_by_id:
            tree = self.store.get_tree(law_id)
            if tree is not None:
                trees[law_id] = tree
            else:
                logger.warning("legal_tree/%s.json が見つからないためスキップします", law_id)
        return trees

    def load_references(self) -> dict[str, list[ReferenceEdge]]:
        return {law_id: self.store.get_references(law_id) for law_id in self.store.law_by_id}

    def load_rules(self) -> list[Rule]:
        rules: list[Rule] = []
        for law_id in self.store.law_by_id:
            rules.extend(self.store.get_rules(law_id))
        return rules

    def load_ontology(self) -> Ontology:
        return self.store.ontology

    def load_embedded_chunks(self) -> list[EmbeddedChunk]:
        """`vector_index/`(ChromaDB)から埋め込み計算済みのベクトルをそのまま読み出す。

        埋め込みモデルは一切ロードしない(推論を行わない、純粋な読み出し)。
        """
        try:
            import chromadb
        except Exception as exc:  # noqa: BLE001
            logger.warning("chromadbの読み込みに失敗しました: %s", exc)
            return []

        vector_index_dir = self.knowledge_dir / "vector_index"
        try:
            client = chromadb.PersistentClient(path=str(vector_index_dir))
            collection = client.get_collection(_COLLECTION_NAME)
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "vector_index/(ChromaDB)が見つからないため埋め込みの読み込みをスキップします"
                "(先に `build all` を実行済みか確認してください): %s",
                exc,
            )
            return []

        result = collection.get(include=["embeddings", "metadatas", "documents"])
        ids = result.get("ids") or []
        embeddings = result.get("embeddings")
        metadatas = result.get("metadatas") or []
        documents = result.get("documents") or []
        if embeddings is None or len(embeddings) == 0:
            return []

        chunks: list[EmbeddedChunk] = []
        for node_id, embedding, meta, document in zip(ids, embeddings, metadatas, documents):
            meta = meta or {}
            chunks.append(
                EmbeddedChunk(
                    node_id=node_id,
                    law_id=meta.get("law_id", ""),
                    node_type=meta.get("node_type", ""),
                    citation=meta.get("citation", ""),
                    body=meta.get("body", document),
                    text=document,
                    embedding=[float(x) for x in embedding],
                )
            )
        return chunks
