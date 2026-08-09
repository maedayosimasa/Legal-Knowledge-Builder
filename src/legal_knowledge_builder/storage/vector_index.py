"""VectorRAG(vector_index)の構築。

Article/Paragraph/Item/Subitem/TableColumn単位のテキストチャンク(見出しをprefix)を
ローカルの多言語埋め込みモデル(`sentence-transformers`)でベクトル化し、ChromaDBの
PersistentClientで`knowledge/vector_index/`配下に永続化する(サーバ不要、APIキー不要)。

埋め込みモデルは初回実行時にHugging Faceからダウンロードが必要(ネットワーク接続前提)。
失敗した場合は警告を出してスキップし、パイプライン全体は継続する。
"""

from __future__ import annotations

import logging
from pathlib import Path

from legal_knowledge_builder.models.metadata import LawMetadata
from legal_knowledge_builder.models.tree import LawTree, NodeType
from legal_knowledge_builder.tree_builder.navigate import nearest_ancestor_of_type

logger = logging.getLogger("legal_knowledge_builder.storage.vector_index")

_CHUNK_NODE_TYPES = {
    NodeType.PARAGRAPH,
    NodeType.ITEM,
    NodeType.SUBITEM1,
    NodeType.SUBITEM2,
    NodeType.SUBITEM3,
    NodeType.TABLE_COLUMN,
}
_UPSERT_BATCH_SIZE = 1000
_COLLECTION_NAME = "legal_articles"


def format_citation(tree: LawTree, node, law_title: str) -> str:
    article = nearest_ancestor_of_type(tree, node.node_id, NodeType.ARTICLE)
    parts = [law_title]
    if article is not None and article.title:
        parts.append(article.title)
    if node.node_type is NodeType.PARAGRAPH and node.num:
        parts.append(f"第{node.num}項")
    elif node.node_type is NodeType.ITEM and node.title:
        parts.append(f"第{node.title}号")
    if node.caption:
        parts.append(f"({node.caption})")
    return " ".join(parts)


def _build_chunks(
    trees: dict[str, LawTree], metadata_by_law_id: dict[str, LawMetadata]
) -> list[tuple[str, str, dict]]:
    chunks: list[tuple[str, str, dict]] = []
    for law_id, tree in trees.items():
        law_title = metadata_by_law_id[law_id].law_title if law_id in metadata_by_law_id else law_id
        for node in tree.nodes.values():
            if node.node_type not in _CHUNK_NODE_TYPES:
                continue
            if not node.text or not node.text.strip():
                continue
            citation = format_citation(tree, node, law_title)
            chunk_text = f"{citation}\n{node.text}"
            chunks.append(
                (
                    node.node_id,
                    chunk_text,
                    {"law_id": law_id, "node_type": node.node_type.value, "citation": citation},
                )
            )
    return chunks


class VectorIndexWriter:
    def __init__(self, persist_dir: Path, model_name: str) -> None:
        self.persist_dir = persist_dir
        self.model_name = model_name
        self._model = None

    def _get_model(self):
        if self._model is None:
            from sentence_transformers import SentenceTransformer

            self._model = SentenceTransformer(self.model_name)
        return self._model

    def build(self, trees: dict[str, LawTree], metadata_by_law_id: dict[str, LawMetadata]) -> bool:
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

        chunks = _build_chunks(trees, metadata_by_law_id)
        if not chunks:
            logger.info("埋め込み対象のチャンクがありません")
            return True

        try:
            model = self._get_model()
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "埋め込みモデル(%s)の読み込みに失敗しました(初回はネットワーク接続が必要です): %s",
                self.model_name,
                exc,
            )
            return False

        ids = [c[0] for c in chunks]
        texts = [c[1] for c in chunks]
        metadatas = [c[2] for c in chunks]
        # multilingual-e5系は検索文書側に "passage: " プレフィックスを付けるのが推奨。
        embeddings = model.encode([f"passage: {t}" for t in texts], show_progress_bar=False, batch_size=32).tolist()

        for i in range(0, len(ids), _UPSERT_BATCH_SIZE):
            collection.upsert(
                ids=ids[i : i + _UPSERT_BATCH_SIZE],
                embeddings=embeddings[i : i + _UPSERT_BATCH_SIZE],
                documents=texts[i : i + _UPSERT_BATCH_SIZE],
                metadatas=metadatas[i : i + _UPSERT_BATCH_SIZE],
            )

        logger.info("VectorRAGインデックスを構築しました(%d件)", len(ids))
        return True
