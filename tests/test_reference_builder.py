from __future__ import annotations

from legal_knowledge_builder.models.reference import ReferenceType
from legal_knowledge_builder.reference_builder.builder import build_reference_graph


def _edges_from(edges, node_id_suffix):
    return [e for e in edges if e.from_node_id.endswith(node_id_suffix)]


def test_relative_reference_previous_article_resolves(trees):
    law_a = trees["999TEST0000000001"]
    law_title_to_id = {"テスト建築基準法": "999TEST0000000001", "テスト建築士法": "999TEST0000000003"}
    edges = build_reference_graph(law_a, trees, law_title_to_id)

    art2_2 = next(n for n in law_a.articles() if n.num == "2_2")
    para1 = law_a.get(art2_2.children_ids[0])
    relative_edges = [e for e in edges if e.from_node_id == para1.node_id and e.raw_text == "前条"]
    assert len(relative_edges) == 1
    assert relative_edges[0].resolved
    target = law_a.get(relative_edges[0].to_node_id)
    assert target.num == "2"


def test_external_law_citation_with_paren_annotation_resolves(trees):
    law_a = trees["999TEST0000000001"]
    law_b = trees["999TEST0000000003"]
    law_title_to_id = {"テスト建築基準法": "999TEST0000000001", "テスト建築士法": "999TEST0000000003"}
    edges = build_reference_graph(law_a, trees, law_title_to_id)

    art2_2 = next(n for n in law_a.articles() if n.num == "2_2")
    para1 = law_a.get(art2_2.children_ids[0])
    external_edges = [
        e for e in edges if e.from_node_id == para1.node_id and e.ref_type is ReferenceType.EXTERNAL_LAW
    ]
    assert len(external_edges) == 1
    edge = external_edges[0]
    assert edge.to_law_id == "999TEST0000000003"
    assert edge.resolved
    target = law_b.get(edge.to_node_id)
    assert target.node_type.value == "Paragraph"
    assert target.parent_id == f"{law_b.law_id}:Law:MP#1:Ch1:Art1"


def test_unresolved_external_law_when_not_ingested(trees):
    law_a = trees["999TEST0000000001"]
    # テスト建築士法を除いた状態(未取込)で解決を試みる。
    edges = build_reference_graph(law_a, {law_a.law_id: law_a}, {"テスト建築基準法": law_a.law_id})
    art2_2 = next(n for n in law_a.articles() if n.num == "2_2")
    para1 = law_a.get(art2_2.children_ids[0])
    external_edges = [
        e for e in edges if e.from_node_id == para1.node_id and e.ref_type is ReferenceType.EXTERNAL_LAW
    ]
    assert len(external_edges) == 1
    assert external_edges[0].resolved is False
    assert external_edges[0].unresolved_reason is not None
