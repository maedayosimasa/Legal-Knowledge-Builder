"""Ontology Builder の出力モデル(ルールベース、LLM不使用)。

- 構造由来のクラス階層(Law-isA->Act/CabinetOrder/…、Chapter/Section/Articleのpart-of)
- 建築法規の主要概念をシード辞書として保持し、条文本文中のキーワード出現箇所を
  grounding edgeとして機械的に付与する。
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class ConceptNode(BaseModel):
    concept_id: str
    label: str
    aliases: list[str] = Field(default_factory=list)
    category: str | None = None
    """概念の大分類(例: "構造要素", "規制指標", "地域地区")。"""


class ConceptGroundingEdge(BaseModel):
    concept_id: str
    node_id: str
    law_id: str
    match_text: str
    """マッチしたキーワードの表層形(alias含む)。"""


class ClassHierarchyEdge(BaseModel):
    child_id: str
    parent_id: str
    relation: str = "isA"
    """"isA"(法令種別の分類) または "partOf"(章節条の包含構造)。"""


class Ontology(BaseModel):
    concepts: dict[str, ConceptNode] = Field(default_factory=dict)
    grounding_edges: list[ConceptGroundingEdge] = Field(default_factory=list)
    class_hierarchy_edges: list[ClassHierarchyEdge] = Field(default_factory=list)
