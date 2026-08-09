"""条文チャンクの構築とローカル埋め込み計算(VectorRAG/pgvectorで共有)。

埋め込みモデル(`sentence-transformers`)の読み込みと推論は重い処理なので、
1回計算した結果を`vector_index.py`(ChromaDB)と`pgvector_writer.py`
(PostgreSQL、任意)の両方の書き込み先で使い回す。
"""

from __future__ import annotations

from dataclasses import dataclass

from legal_knowledge_builder.models.metadata import LawMetadata
from legal_knowledge_builder.models.tree import LawTree, NodeType
from legal_knowledge_builder.tree_builder.navigate import nearest_ancestor_of_type

CHUNK_NODE_TYPES = {
    NodeType.PARAGRAPH,
    NodeType.ITEM,
    NodeType.SUBITEM1,
    NodeType.SUBITEM2,
    NodeType.SUBITEM3,
    NodeType.TABLE_COLUMN,
}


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


@dataclass
class TextChunk:
    node_id: str
    law_id: str
    node_type: str
    citation: str
    text: str
    """埋め込み対象の全文(citation + 本文)。"""


@dataclass
class EmbeddedChunk(TextChunk):
    embedding: list[float]


def build_chunks(trees: dict[str, LawTree], metadata_by_law_id: dict[str, LawMetadata]) -> list[TextChunk]:
    chunks: list[TextChunk] = []
    for law_id, tree in trees.items():
        law_title = metadata_by_law_id[law_id].law_title if law_id in metadata_by_law_id else law_id
        for node in tree.nodes.values():
            if node.node_type not in CHUNK_NODE_TYPES:
                continue
            if not node.text or not node.text.strip():
                continue
            citation = format_citation(tree, node, law_title)
            chunks.append(
                TextChunk(
                    node_id=node.node_id,
                    law_id=law_id,
                    node_type=node.node_type.value,
                    citation=citation,
                    text=f"{citation}\n{node.text}",
                )
            )
    return chunks


class EmbeddingModel:
    """`sentence-transformers`モデルの遅延ロード付きラッパー。

    multilingual-e5系の規約に従い、文書側には"passage: "、クエリ側には
    "query: "のプレフィックスを付ける。
    """

    def __init__(self, model_name: str) -> None:
        self.model_name = model_name
        self._model = None

    def _get(self):
        if self._model is None:
            from sentence_transformers import SentenceTransformer

            self._model = SentenceTransformer(self.model_name)
        return self._model

    @property
    def dimension(self) -> int:
        model = self._get()
        return model.get_sentence_embedding_dimension()

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        model = self._get()
        return model.encode([f"passage: {t}" for t in texts], show_progress_bar=False, batch_size=32).tolist()

    def embed_query(self, text: str) -> list[float]:
        model = self._get()
        return model.encode([f"query: {text}"]).tolist()[0]


def compute_embedded_chunks(
    trees: dict[str, LawTree], metadata_by_law_id: dict[str, LawMetadata], embedding_model: EmbeddingModel
) -> list[EmbeddedChunk]:
    chunks = build_chunks(trees, metadata_by_law_id)
    if not chunks:
        return []
    embeddings = embedding_model.embed_documents([c.text for c in chunks])
    return [
        EmbeddedChunk(
            node_id=c.node_id,
            law_id=c.law_id,
            node_type=c.node_type,
            citation=c.citation,
            text=c.text,
            embedding=embedding,
        )
        for c, embedding in zip(chunks, embeddings)
    ]
