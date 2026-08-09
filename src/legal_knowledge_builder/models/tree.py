"""Tree Builder / XML Parser の入出力モデル。

e-Gov標準法令XMLの階層(Law > MainProvision > Chapter > Section > ... > Article >
Paragraph > Item > Subitem1-3、および AppdxTable/SupplProvision)をそのまま
表現する。ノードは`node_id`で一意に識別され、親子関係は`parent_id`/`children_ids`
で持つ(隣接リスト、materialized pathはPostgres書き込み時に別途生成する)。
"""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field


class NodeType(str, Enum):
    LAW = "Law"
    MAIN_PROVISION = "MainProvision"
    PART = "Part"
    CHAPTER = "Chapter"
    SECTION = "Section"
    SUBSECTION = "Subsection"
    DIVISION = "Division"
    ARTICLE = "Article"
    PARAGRAPH = "Paragraph"
    ITEM = "Item"
    SUBITEM1 = "Subitem1"
    SUBITEM2 = "Subitem2"
    SUBITEM3 = "Subitem3"
    APPDX_TABLE = "AppdxTable"
    TABLE_STRUCT = "TableStruct"
    TABLE = "Table"
    TABLE_ROW = "TableRow"
    TABLE_COLUMN = "TableColumn"
    SUPPL_PROVISION = "SupplProvision"


# 引用解決(Reference Builder)の対象になる、条文番号を持つノード種別。
CITABLE_NODE_TYPES = {NodeType.ARTICLE, NodeType.PARAGRAPH, NodeType.ITEM}


class TreeNode(BaseModel):
    node_id: str
    law_id: str
    node_type: NodeType
    num: str | None = None
    """XML上のNum属性の生値(例: "43", "4_2" は「第四十三条の二」を表す)。"""
    title: str | None = None
    """ArticleTitle/ChapterTitle/SectionTitle等の見出し文字列。"""
    caption: str | None = None
    """ArticleCaption等の括弧書き見出し(例: "（敷地等と道路との関係）")。"""
    text: str | None = None
    """Sentence/ItemSentence等を連結した本文テキスト(子ノードの本文は含まない)。"""
    parent_id: str | None = None
    children_ids: list[str] = Field(default_factory=list)
    order: int = 0
    is_repealed: bool = False
    """本文が「削除」のみ(欠番として条番号だけ残された削除済み条項)である場合True。"""

    def full_text(self, tree: "LawTree") -> str:
        """自身と子孫のtextを順序どおり連結した全文を返す。"""
        parts = [self.text] if self.text else []
        for child_id in self.children_ids:
            child = tree.nodes.get(child_id)
            if child is not None:
                parts.append(child.full_text(tree))
        return "".join(p for p in parts if p)


class LawTree(BaseModel):
    law_id: str
    root_id: str
    nodes: dict[str, TreeNode] = Field(default_factory=dict)

    def get(self, node_id: str) -> TreeNode | None:
        return self.nodes.get(node_id)

    def articles(self) -> list[TreeNode]:
        return [n for n in self.nodes.values() if n.node_type is NodeType.ARTICLE]
