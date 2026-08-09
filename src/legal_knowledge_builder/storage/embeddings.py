"""条文チャンクの構築とローカル埋め込み計算(VectorRAG/pgvectorで共有)。

埋め込みモデル(`sentence-transformers`)の読み込みと推論は重い処理なので、
1回計算した結果を`vector_index.py`(ChromaDB)と`pgvector_writer.py`
(PostgreSQL、任意)の両方の書き込み先で使い回す。
"""

from __future__ import annotations

from dataclasses import dataclass

from legal_knowledge_builder.models.metadata import LawMetadata
from legal_knowledge_builder.models.tree import LawTree, NodeType, TreeNode
from legal_knowledge_builder.tree_builder.navigate import nearest_ancestor_of_type

# 条(Article)配下ではなく、Paragraph/Item等の単純な入れ子のみでチャンク化する
# ノード種別。別表(TableRow)は_table_row_chunks()で別途、行単位にまとめて扱う
# (セル単体では意味が通らないため。詳細はbuild_chunks()参照)。
CHUNK_NODE_TYPES = {
    NodeType.PARAGRAPH,
    NodeType.ITEM,
    NodeType.SUBITEM1,
    NodeType.SUBITEM2,
    NodeType.SUBITEM3,
}


def format_citation(tree: LawTree, node: TreeNode, law_title: str) -> str:
    """条文引用の見出しを作る。

    別表(AppdxTable)・附則(SupplProvision)はいずれもLawBody直下の要素で、
    条(Article)の子ではない。そのため「祖先に条があるか」だけを見ると、
    別表内のセルは法令名しか出せず、附則内の項は条番号が付かないまま
    「第1項」とだけ表示され、あたかも本則のどこかの条の項であるかのように
    誤解を招く(2026-08-10、実データで確認・修正)。
    優先順位: 条 → 附則 → 別表 → (どれでもなければ法令名のみ)。
    """
    article = nearest_ancestor_of_type(tree, node.node_id, NodeType.ARTICLE)
    if article is not None:
        parts = [law_title]
        if article.title:
            parts.append(article.title)
        if node.node_type is NodeType.PARAGRAPH and node.num:
            parts.append(f"第{node.num}項")
        elif node.node_type is NodeType.ITEM and node.title:
            parts.append(f"第{node.title}号")
        if node.caption:
            parts.append(f"({node.caption})")
        return " ".join(parts)

    suppl = nearest_ancestor_of_type(tree, node.node_id, NodeType.SUPPL_PROVISION)
    if suppl is not None:
        parts = [law_title, suppl.title or "附則"]
        if node.node_type is NodeType.PARAGRAPH and node.num:
            parts.append(f"第{node.num}項")
        elif node.node_type is NodeType.ITEM and node.title:
            parts.append(f"第{node.title}号")
        if node.caption:
            parts.append(f"({node.caption})")
        return " ".join(parts)

    appdx_table = nearest_ancestor_of_type(tree, node.node_id, NodeType.APPDX_TABLE)
    if appdx_table is not None:
        parts = [law_title]
        if appdx_table.title:
            parts.append(appdx_table.title)
        if appdx_table.caption:
            parts.append(f"({appdx_table.caption.strip()})")
        return " ".join(parts)

    parts = [law_title]
    if node.caption:
        parts.append(f"({node.caption})")
    return " ".join(parts)


@dataclass
class TextChunk:
    node_id: str
    law_id: str
    node_type: str
    citation: str
    body: str
    """本文(citationを含まない)。検索結果表示や再構成に使う。"""
    text: str
    """埋め込み対象の全文(citation + "\\n" + body)。"""


@dataclass
class EmbeddedChunk(TextChunk):
    embedding: list[float]


def _table_row_body(tree: LawTree, row_node: TreeNode) -> str:
    """TableRowの子(TableColumn)のテキストを列の並び順で連結する。

    セル単体(例:「二百平方メートル以上」)は何の基準か分からないため、
    行単位でまとめることで「用途 | 床面積の合計 | 二百平方メートル以上」の
    ように同じ行の他列と一緒に検索・表示できるようにする。
    """
    columns = [tree.get(cid) for cid in row_node.children_ids]
    cell_texts = [c.text.strip() for c in columns if c is not None and c.text and c.text.strip()]
    return " | ".join(cell_texts)


def _table_row_chunks(law_id: str, tree: LawTree, law_title: str) -> list[TextChunk]:
    chunks: list[TextChunk] = []
    for node in tree.nodes.values():
        if node.node_type is not NodeType.TABLE_ROW:
            continue
        row_body = _table_row_body(tree, node)
        if not row_body:
            continue

        # 表の先頭行はしばしば見出し行(「（い）（ろ）（は）（に）」等)。
        # 先頭行以外の行には、その見出し行の内容を文脈として添える
        # (先頭行自体には添えない=見出しが自分自身と重複するのを避ける)。
        table_parent = tree.get(node.parent_id) if node.parent_id else None
        header_body = None
        if table_parent is not None and table_parent.children_ids:
            first_row_id = table_parent.children_ids[0]
            if first_row_id != node.node_id:
                header_row = tree.get(first_row_id)
                if header_row is not None:
                    header_body = _table_row_body(tree, header_row)

        body = f"見出し: {header_body}\nデータ: {row_body}" if header_body and header_body != row_body else row_body
        citation = format_citation(tree, node, law_title)
        chunks.append(
            TextChunk(
                node_id=node.node_id,
                law_id=law_id,
                node_type=node.node_type.value,
                citation=citation,
                body=body,
                text=f"{citation}\n{body}",
            )
        )
    return chunks


def build_chunks(trees: dict[str, LawTree], metadata_by_law_id: dict[str, LawMetadata]) -> list[TextChunk]:
    chunks: list[TextChunk] = []
    for law_id, tree in trees.items():
        law_title = metadata_by_law_id[law_id].law_title if law_id in metadata_by_law_id else law_id

        chunks.extend(_table_row_chunks(law_id, tree, law_title))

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
                    body=node.text,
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
            body=c.body,
            text=c.text,
            embedding=embedding,
        )
        for c, embedding in zip(chunks, embeddings)
    ]
