"""GraphRAG(graph_index)の構築。

tree containment(親子構造)+ reference_graph(条文引用)+ ontology(概念grounding・
法令クラス階層)を1つのNetworkX MultiDiGraphに統合し、node-link JSON + GraphMLで
書き出す。GraphRAGのサブグラフ検索・部分グラフ抽出の土台になる。
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

import networkx as nx

from legal_knowledge_builder.models.ontology import Ontology
from legal_knowledge_builder.models.reference import ReferenceEdge
from legal_knowledge_builder.models.tree import LawTree

logger = logging.getLogger("legal_knowledge_builder.storage.graph_index")


def build_graph_index(
    trees: dict[str, LawTree],
    references_by_law: dict[str, list[ReferenceEdge]],
    ontology: Ontology,
) -> nx.MultiDiGraph:
    graph: nx.MultiDiGraph = nx.MultiDiGraph()

    for tree in trees.values():
        for node in tree.nodes.values():
            graph.add_node(
                node.node_id,
                law_id=node.law_id,
                node_type=node.node_type.value,
                num=node.num or "",
                title=node.title or "",
                caption=node.caption or "",
            )
            if node.parent_id:
                graph.add_edge(node.parent_id, node.node_id, edge_type="contains")

    for edges in references_by_law.values():
        for edge in edges:
            if edge.resolved and edge.to_node_id:
                graph.add_edge(
                    edge.from_node_id,
                    edge.to_node_id,
                    edge_type="reference",
                    ref_type=edge.ref_type.value,
                    raw_text=edge.raw_text,
                )

    for concept in ontology.concepts.values():
        graph.add_node(
            f"concept:{concept.concept_id}",
            node_type="Concept",
            label=concept.label,
            category=concept.category or "",
        )
    for grounding in ontology.grounding_edges:
        graph.add_edge(
            grounding.node_id,
            f"concept:{grounding.concept_id}",
            edge_type="mentions",
            match_text=grounding.match_text,
        )
    for class_edge in ontology.class_hierarchy_edges:
        graph.add_edge(class_edge.child_id, class_edge.parent_id, edge_type=class_edge.relation)

    return graph


def write_graph_index(graph: nx.MultiDiGraph, output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    data = nx.node_link_data(graph)
    (output_dir / "graph.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    try:
        nx.write_graphml(graph, output_dir / "graph.graphml")
    except Exception as exc:  # noqa: BLE001 - GraphML出力は補助的なものなので失敗してもJSON出力は活かす
        logger.warning("GraphML書き出しに失敗しました(node-link JSONは正常に出力されています): %s", exc)
