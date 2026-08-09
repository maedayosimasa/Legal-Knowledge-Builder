"""Ontology Builder stage(ルールベース、LLM不使用)。

- 構造由来のクラス階層: Law -isA-> 法令種別、Law -partOf-> 親法令(施行令/施行規則等)
- 建築法規シード概念辞書(`seed_concepts.py`)を条文本文中でキーワード検索し、
  concept_id ⇔ node_id の grounding edge を機械的に付与する。
"""

from __future__ import annotations

from legal_knowledge_builder.models.metadata import LawMetadata
from legal_knowledge_builder.models.ontology import ClassHierarchyEdge, ConceptGroundingEdge, Ontology
from legal_knowledge_builder.models.tree import LawTree, TreeNode
from legal_knowledge_builder.ontology_builder.seed_concepts import SEED_CONCEPTS, SEED_CONCEPTS_BY_ID


def _law_type_class_id(metadata: LawMetadata) -> str:
    return f"LawType:{metadata.law_type.value}"


def _searchable_text(node: TreeNode) -> str:
    return " ".join(part for part in (node.caption, node.title, node.text) if part)


def _build_class_hierarchy(metadata_by_law_id: dict[str, LawMetadata]) -> list[ClassHierarchyEdge]:
    edges: list[ClassHierarchyEdge] = []
    title_to_law_id = {m.law_title: law_id for law_id, m in metadata_by_law_id.items()}

    for law_id, metadata in metadata_by_law_id.items():
        edges.append(ClassHierarchyEdge(child_id=law_id, parent_id=_law_type_class_id(metadata), relation="isA"))
        if metadata.parent_law_title_hint:
            parent_law_id = title_to_law_id.get(metadata.parent_law_title_hint)
            if parent_law_id and parent_law_id != law_id:
                edges.append(ClassHierarchyEdge(child_id=law_id, parent_id=parent_law_id, relation="partOf"))

    return edges


def _build_grounding_edges(trees: dict[str, LawTree]) -> list[ConceptGroundingEdge]:
    edges: list[ConceptGroundingEdge] = []
    for law_id, tree in trees.items():
        for node in tree.nodes.values():
            text = _searchable_text(node)
            if not text:
                continue
            for concept in SEED_CONCEPTS:
                for alias in (concept.label, *concept.aliases):
                    if alias and alias in text:
                        edges.append(
                            ConceptGroundingEdge(
                                concept_id=concept.concept_id,
                                node_id=node.node_id,
                                law_id=law_id,
                                match_text=alias,
                            )
                        )
    return edges


def build_ontology(trees: dict[str, LawTree], metadata_by_law_id: dict[str, LawMetadata]) -> Ontology:
    return Ontology(
        concepts=dict(SEED_CONCEPTS_BY_ID),
        grounding_edges=_build_grounding_edges(trees),
        class_hierarchy_edges=_build_class_hierarchy(metadata_by_law_id),
    )
