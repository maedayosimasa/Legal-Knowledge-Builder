"""Reference Builder の出力モデル。

e-Gov XMLには構造化された引用タグが無いため、条文本文の自由文から
正規表現で引用表現を検出し、Tree Builderが割り当てたnode_idへ解決する。
"""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel


class ReferenceType(str, Enum):
    ARTICLE_CITATION = "article_citation"
    """「第四十三条」「第四十三条第一項」「第四十三条第一項第一号」等の直接引用。"""
    RELATIVE = "relative"
    """「前条」「前項」「前二項」「次条」「同項」「同条」等の相対参照。"""
    EXTERNAL_LAW = "external_law"
    """他法令名を伴う引用(例: 「都市計画法第十二条の十一」)。"""
    APPLY_MUTATIS_MUTANDIS = "apply_mutatis_mutandis"
    """「準用する」を伴う引用。"""
    DEEMED_READING = "deemed_reading"
    """「みなす」「読み替える」を伴う引用。"""
    DELEGATES_TO = "delegates_to"
    """「政令で定める」「省令で定める」等、条番号を伴わない下位法令への委任。
    to_node_idは持たず(委任先の具体的な条が本文に書かれていないため)、
    to_law_id/to_law_titleは法令命名パターン(parent_law_title_hint)から
    一意に絞り込めた場合のみ設定する。"""


class ReferenceEdge(BaseModel):
    from_node_id: str
    to_node_id: str | None = None
    to_law_id: str | None = None
    """外部法令引用の場合の引用先law_id(解決できた場合のみ)。"""
    to_law_title: str | None = None
    """外部法令引用の場合の法令名(生テキストから抽出)。"""
    ref_type: ReferenceType
    raw_text: str
    resolved: bool = True
    unresolved_reason: str | None = None
