"""Ontology Builder の出力モデル(ルールベース、LLM不使用)。

- 構造由来のクラス階層(Law-isA->Act/CabinetOrder/…、Chapter/Section/Articleのpart-of)
- 建築法規の主要概念をシード辞書として保持し、条文本文中のキーワード出現箇所を
  grounding edgeとして機械的に付与する。
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class BimPropertyRequirement(BaseModel):
    """この概念に関する法規チェックが必要とするBIMプロパティ。

    bim-aiagent01の実データ調査(2026-08-10)に基づく: プロパティ名・単位は
    bim-aiagent01の`properties.archicad_details`に実在する表層形をそのまま使う
    (独自の正規化名は導入しない。例えばDoorの"width"はArchicad由来でメートル単位、
    ジオメトリ座標(mm)とは単位系が異なる点に注意)。
    """

    property: str
    """bim-aiagent01側の実プロパティ名(例: "width")。"""
    unit: str | None = None
    """例: "m"(archicad_details直下の寸法は変換されずメートルのまま)。"""


class BimMapping(BaseModel):
    """概念とbim-aiagent01の実装語彙(Archicad/Tapir由来)との対応。

    bim-aiagent01にはIFC/Revit等の別実装は現時点で存在しないため、
    Canonical概念から複数実装への分岐マッピングは作らず、bim-aiagent01の
    実語彙に直接対応させる(将来IFC対応が必要になった時点で拡張する)。
    38概念のうち物理的なBIM要素に対応するものだけに付与し、手続き・地域地区
    等の概念(建築確認・用途地域等)には付与しない(該当するBIM要素が無いため)。
    """

    bim_entity_types: list[str] = Field(default_factory=list)
    """bim-aiagent01が扱う実際のtype文字列(例: ["Door", "Window"])。
    Archicad Tapir APIの生の値をそのまま使う(bim-aiagent01自身が独自の
    リネームを行わない設計のため、ここでも合わせる)。"""
    required_properties: list[BimPropertyRequirement] = Field(default_factory=list)
    relation_dependent: bool = False
    """この概念のチェックがgraph上の関係(adjacent/connects)を要するか。
    例: 採光(daylighting)はRoom/Zone-Window間の"adjacent"エッジを辿って
    窓面積を集計する必要があり、プロパティ単独では判定できない
    (bim-aiagent01の`engine/code_engine.py`のcheck_daylighting()と同じ構造)。"""
    geometry_required: bool = False
    """床面積等、geometry(polygon)からの計算を要するか。"""
    notes: str | None = None
    """実装上の制約・注意点(例: 「Archicad実データにRoom型は存在せずZoneのみ」)。"""


class ConceptNode(BaseModel):
    concept_id: str
    label: str
    aliases: list[str] = Field(default_factory=list)
    category: str | None = None
    """概念の大分類(例: "構造要素", "規制指標", "地域地区")。"""
    bim_mapping: BimMapping | None = None
    """物理的なBIM要素に対応する概念のみ設定(手続き・地域地区等の概念は対象外)。"""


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
